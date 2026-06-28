from __future__ import annotations

import heapq
import math
from itertools import count
from typing import Iterable

import numpy as np
import pandas as pd

from .allocation import RESOURCE_TYPES
from .models import AllocationResult, DispatchResult, FloodResult, ImpactResult, Region


DISPATCH_RULES = {
    "rescue_team": {
        "batch_capacity": 4.0,
        "base_speed_kmh": 30.0,
        "max_route_depth_m": 1.20,
        "prep_min": 8.0,
        "load_min": 6.0,
        "mission_type": "life_safety",
    },
    "relief_pack": {
        "batch_capacity": 8.0,
        "base_speed_kmh": 34.0,
        "max_route_depth_m": 0.65,
        "prep_min": 14.0,
        "load_min": 9.0,
        "mission_type": "relief_supply",
    },
    "pump": {
        "batch_capacity": 2.0,
        "base_speed_kmh": 24.0,
        "max_route_depth_m": 0.75,
        "prep_min": 18.0,
        "load_min": 12.0,
        "mission_type": "drainage_control",
    },
}

RISK_RANK = {"critical": 1, "urgent": 2, "elevated": 3, "watch": 4}


def build_dispatch_plan(
    region: Region,
    flood: FloodResult,
    impact: ImpactResult,
    allocation: AllocationResult,
) -> DispatchResult:
    """Convert optimized allocations into operational dispatch orders.

    The allocation layer answers "how much should move from each depot to each
    zone". This layer answers "how should it move, in what sequence, and with
    what expected arrival time".
    """

    if allocation.allocations.empty:
        return DispatchResult(pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), _empty_summary())

    orders: list[dict] = []
    segments: list[dict] = []
    depot_clock: dict[tuple[str, str], float] = {}
    serial = count(1)

    allocations = _enrich_allocations(allocation.allocations, allocation.depot_status, impact.zones)
    allocations = allocations.sort_values(["priority_score", "resource"], ascending=[False, True]).reset_index(drop=True)

    for _, row in allocations.iterrows():
        resource = str(row["resource"])
        if resource not in RESOURCE_TYPES:
            continue
        rules = DISPATCH_RULES[resource]
        remaining = float(row["quantity"])
        batch_capacity = float(rules["batch_capacity"])
        batch_total = max(1, int(math.ceil(remaining / batch_capacity)))
        batch_no = 0

        while remaining > 1e-6:
            batch_no += 1
            batch_qty = min(batch_capacity, remaining)
            remaining -= batch_qty

            order_no = next(serial)
            order_id = f"O{order_no:04d}"
            start = (int(row["depot_row"]), int(row["depot_col"]))
            target = _snap_target(region, flood, resource, float(row["zone_x_m"]), float(row["zone_y_m"]))
            route = _astar_route(region, flood, resource, start, target)

            queue_key = (str(row["depot_id"]), resource)
            departure_min = depot_clock.get(queue_key, 0.0) + float(rules["prep_min"])
            depot_clock[queue_key] = departure_min + float(rules["load_min"])

            if route["status"] == "routed":
                eta_min = departure_min + route["travel_time_min"]
                status = "scheduled"
            else:
                eta_min = np.nan
                status = "needs_manual_routing"

            order = {
                "order_id": order_id,
                "batch_no": batch_no,
                "batch_total": batch_total,
                "resource": resource,
                "mission_type": rules["mission_type"],
                "depot_id": row["depot_id"],
                "depot_status": row["depot_status"],
                "zone_id": row["zone_id"],
                "risk_level": str(row["risk_level"]),
                "priority_score": float(row["priority_score"]),
                "quantity": float(batch_qty),
                "departure_min": float(departure_min),
                "eta_min": float(eta_min) if not np.isnan(eta_min) else np.nan,
                "travel_time_min": float(route["travel_time_min"]) if route["status"] == "routed" else np.nan,
                "route_distance_km": float(route["distance_km"]),
                "route_max_depth_m": float(route["max_depth_m"]),
                "route_mean_hazard": float(route["mean_hazard"]),
                "status": status,
                "routing_status": route["status"],
                "target_row": int(target[0]),
                "target_col": int(target[1]),
                "decision_note": _order_note(resource, row, route),
            }
            orders.append(order)
            segments.extend(_route_segments(order_id, route["path"], region, flood))

    orders_df = pd.DataFrame(orders)
    segments_df = pd.DataFrame(segments)
    timeline = _build_timeline(orders_df)
    return DispatchResult(
        orders=orders_df,
        route_segments=segments_df,
        resource_timeline=timeline,
        summary=_build_summary(orders_df, timeline),
    )


def _enrich_allocations(allocations: pd.DataFrame, depots: pd.DataFrame, zones: pd.DataFrame) -> pd.DataFrame:
    base = allocations.drop(columns=["depot_status"], errors="ignore")
    depot_cols = depots[
        [
            "depot_id",
            "row",
            "col",
            "x_m",
            "y_m",
            "status",
            "depth_m",
        ]
    ].rename(
        columns={
            "row": "depot_row",
            "col": "depot_col",
            "x_m": "depot_x_m",
            "y_m": "depot_y_m",
            "status": "depot_status",
            "depth_m": "depot_depth_m",
        }
    )
    zone_cols = zones[
        [
            "zone_id",
            "x_m",
            "y_m",
            "row_min",
            "row_max",
            "col_min",
            "col_max",
            "affected_people",
            "max_depth_m",
            "mean_depth_m",
            "estimated_loss_kusd",
        ]
    ].rename(
        columns={
            "x_m": "zone_x_m",
            "y_m": "zone_y_m",
            "row_min": "zone_row_min",
            "row_max": "zone_row_max",
            "col_min": "zone_col_min",
            "col_max": "zone_col_max",
            "max_depth_m": "zone_max_depth_m",
            "mean_depth_m": "zone_mean_depth_m",
        }
    )
    return base.merge(depot_cols, on="depot_id", how="left").merge(zone_cols, on="zone_id", how="left")


def _snap_target(region: Region, flood: FloodResult, resource: str, x_m: float, y_m: float) -> tuple[int, int]:
    row = int(round(y_m / region.cell_size_m))
    col = int(round(x_m / region.cell_size_m))
    rows, cols = flood.depth_m.shape
    row = int(np.clip(row, 0, rows - 1))
    col = int(np.clip(col, 0, cols - 1))
    if _passable(region, flood, resource, row, col):
        return row, col

    best: tuple[int, int] | None = None
    best_score = float("inf")
    for radius in range(1, 12):
        for rr in range(max(0, row - radius), min(rows, row + radius + 1)):
            for cc in range(max(0, col - radius), min(cols, col + radius + 1)):
                if not _passable(region, flood, resource, rr, cc):
                    continue
                score = abs(rr - row) + abs(cc - col) + 3.0 * flood.depth_m[rr, cc]
                if score < best_score:
                    best = (rr, cc)
                    best_score = score
        if best is not None:
            return best
    return row, col


def _astar_route(
    region: Region,
    flood: FloodResult,
    resource: str,
    start: tuple[int, int],
    goal: tuple[int, int],
) -> dict:
    rows, cols = flood.depth_m.shape
    base_speed = float(DISPATCH_RULES[resource]["base_speed_kmh"])
    open_set: list[tuple[float, float, tuple[int, int]]] = []
    heapq.heappush(open_set, (_heuristic_min(start, goal, region.cell_size_m, base_speed), 0.0, start))
    came_from: dict[tuple[int, int], tuple[int, int]] = {}
    best_time = {start: 0.0}
    visited: set[tuple[int, int]] = set()

    while open_set:
        _, current_time, current = heapq.heappop(open_set)
        if current in visited:
            continue
        visited.add(current)
        if current == goal:
            path = _reconstruct_path(came_from, current)
            stats = _path_stats(region, flood, resource, path, current_time)
            stats["status"] = "routed"
            return stats

        for nbr, dist_m in _neighbors(current, rows, cols, region.cell_size_m):
            if nbr != goal and not _passable(region, flood, resource, nbr[0], nbr[1]):
                continue
            step_time = _edge_time_min(region, flood, resource, current, nbr, dist_m)
            if not math.isfinite(step_time):
                continue
            tentative = current_time + step_time
            if tentative < best_time.get(nbr, float("inf")):
                best_time[nbr] = tentative
                came_from[nbr] = current
                priority = tentative + _heuristic_min(nbr, goal, region.cell_size_m, base_speed)
                heapq.heappush(open_set, (priority, tentative, nbr))

    direct_km = math.hypot(goal[0] - start[0], goal[1] - start[1]) * region.cell_size_m / 1000.0
    return {
        "status": "blocked",
        "path": [start, goal],
        "distance_km": float(direct_km),
        "travel_time_min": np.nan,
        "max_depth_m": float(max(flood.depth_m[start], flood.depth_m[goal])),
        "mean_hazard": float(np.mean([flood.hazard_index[start], flood.hazard_index[goal]])),
    }


def _neighbors(cell: tuple[int, int], rows: int, cols: int, cell_size_m: float) -> Iterable[tuple[tuple[int, int], float]]:
    r, c = cell
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols:
                dist = cell_size_m * (math.sqrt(2.0) if dr and dc else 1.0)
                yield (nr, nc), dist


def _passable(region: Region, flood: FloodResult, resource: str, row: int, col: int) -> bool:
    max_depth = float(DISPATCH_RULES[resource]["max_route_depth_m"])
    depth = float(flood.depth_m[row, col])
    if depth > max_depth:
        return False
    if region.land_use[row, col] == 0 and depth > max_depth * 0.85:
        return False
    return True


def _edge_time_min(
    region: Region,
    flood: FloodResult,
    resource: str,
    a: tuple[int, int],
    b: tuple[int, int],
    dist_m: float,
) -> float:
    base_speed = float(DISPATCH_RULES[resource]["base_speed_kmh"])
    depth = float((flood.depth_m[a] + flood.depth_m[b]) / 2.0)
    hazard = float((flood.hazard_index[a] + flood.hazard_index[b]) / 2.0)
    slope = float((region.slope[a] + region.slope[b]) / 2.0)
    land = int(region.land_use[b])
    land_factor = {0: 0.35, 1: 0.95, 2: 0.90, 3: 0.85, 4: 0.72, 5: 0.58, 6: 0.45}.get(land, 0.70)
    speed_kmh = base_speed * land_factor / (1.0 + 2.8 * depth + 1.6 * hazard + 5.0 * slope)
    speed_kmh = max(speed_kmh, 3.5)
    return (dist_m / 1000.0) / speed_kmh * 60.0


def _heuristic_min(a: tuple[int, int], b: tuple[int, int], cell_size_m: float, speed_kmh: float) -> float:
    dist_km = math.hypot(a[0] - b[0], a[1] - b[1]) * cell_size_m / 1000.0
    return dist_km / max(speed_kmh, 1e-6) * 60.0


def _reconstruct_path(came_from: dict[tuple[int, int], tuple[int, int]], current: tuple[int, int]) -> list[tuple[int, int]]:
    path = [current]
    while current in came_from:
        current = came_from[current]
        path.append(current)
    path.reverse()
    return path


def _path_stats(
    region: Region,
    flood: FloodResult,
    resource: str,
    path: list[tuple[int, int]],
    travel_time_min: float,
) -> dict:
    distance_m = 0.0
    for a, b in zip(path[:-1], path[1:]):
        dr = abs(a[0] - b[0])
        dc = abs(a[1] - b[1])
        distance_m += region.cell_size_m * (math.sqrt(2.0) if dr and dc else 1.0)
    rows = [p[0] for p in path]
    cols = [p[1] for p in path]
    return {
        "path": path,
        "distance_km": distance_m / 1000.0,
        "travel_time_min": travel_time_min,
        "max_depth_m": float(flood.depth_m[rows, cols].max()),
        "mean_hazard": float(flood.hazard_index[rows, cols].mean()),
    }


def _route_segments(order_id: str, path: list[tuple[int, int]], region: Region, flood: FloodResult) -> list[dict]:
    rows = []
    for seq, (r, c) in enumerate(path):
        rows.append(
            {
                "order_id": order_id,
                "seq": seq,
                "row": int(r),
                "col": int(c),
                "x_m": float(c * region.cell_size_m),
                "y_m": float(r * region.cell_size_m),
                "depth_m": float(flood.depth_m[r, c]),
                "hazard_index": float(flood.hazard_index[r, c]),
            }
        )
    return rows


def _order_note(resource: str, row: pd.Series, route: dict) -> str:
    if route["status"] != "routed":
        return "Route blocked by flood depth; field commander should confirm detour or request local staging."
    if resource == "rescue_team":
        return "Prioritize search, evacuation assistance, and first-aid handoff."
    if resource == "pump":
        return "Deploy to local drainage control point and coordinate with pump-station inspection."
    return "Deliver relief packages to zone staging point and register remaining unmet need."


def _build_timeline(orders: pd.DataFrame) -> pd.DataFrame:
    if orders.empty:
        return pd.DataFrame()
    grouped = orders.groupby(["depot_id", "resource"], as_index=False).agg(
        orders=("order_id", "count"),
        total_quantity=("quantity", "sum"),
        first_departure_min=("departure_min", "min"),
        last_eta_min=("eta_min", "max"),
        total_route_km=("route_distance_km", "sum"),
        blocked_orders=("status", lambda s: int((s == "needs_manual_routing").sum())),
    )
    return grouped.sort_values(["first_departure_min", "depot_id", "resource"]).reset_index(drop=True)


def _build_summary(orders: pd.DataFrame, timeline: pd.DataFrame) -> dict:
    if orders.empty:
        return _empty_summary()
    scheduled = orders[orders["status"] == "scheduled"]
    return {
        "total_orders": int(len(orders)),
        "scheduled_orders": int(len(scheduled)),
        "manual_routing_orders": int((orders["status"] == "needs_manual_routing").sum()),
        "critical_orders": int((orders["risk_level"].astype(str) == "critical").sum()),
        "mean_eta_min": float(scheduled["eta_min"].mean()) if not scheduled.empty else None,
        "max_eta_min": float(scheduled["eta_min"].max()) if not scheduled.empty else None,
        "total_route_km": float(orders["route_distance_km"].sum()),
        "orders_by_resource": orders.groupby("resource")["order_id"].count().to_dict(),
        "timeline_rows": int(len(timeline)),
    }


def _empty_summary() -> dict:
    return {
        "total_orders": 0,
        "scheduled_orders": 0,
        "manual_routing_orders": 0,
        "critical_orders": 0,
        "mean_eta_min": None,
        "max_eta_min": None,
        "total_route_km": 0.0,
        "orders_by_resource": {},
        "timeline_rows": 0,
    }
