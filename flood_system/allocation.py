from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.optimize import linprog

from .models import AllocationResult, FloodResult, ImpactResult, Region


RESOURCE_TYPES = ("rescue_team", "relief_pack", "pump")


def allocate_resources(region: Region, flood: FloodResult, impact: ImpactResult) -> AllocationResult:
    demand_zones = _build_demands(impact.zones)
    depot_status = _assess_depots(region, flood)
    allocations = []
    unmet_tables = []

    for resource in RESOURCE_TYPES:
        resource_alloc, resource_unmet = _solve_transport(resource, demand_zones, depot_status, flood, region)
        allocations.append(resource_alloc)
        unmet_tables.append(resource_unmet)

    allocation_df = pd.concat(allocations, ignore_index=True) if allocations else pd.DataFrame()
    unmet_df = pd.concat(unmet_tables, ignore_index=True) if unmet_tables else pd.DataFrame()
    shelter_plan = _plan_shelters(region, flood, demand_zones)

    summary = {
        "resources": {
            res: {
                "total_demand": float(demand_zones[f"demand_{res}"].sum()),
                "total_allocated": float(allocation_df.loc[allocation_df["resource"] == res, "quantity"].sum())
                if not allocation_df.empty
                else 0.0,
                "total_unmet": float(unmet_df.loc[unmet_df["resource"] == res, "unmet_quantity"].sum())
                if not unmet_df.empty
                else 0.0,
            }
            for res in RESOURCE_TYPES
        },
        "safe_shelter_capacity_people": int(shelter_plan["available_capacity_people"].sum())
        if not shelter_plan.empty
        else 0,
    }
    return AllocationResult(
        allocations=allocation_df,
        unmet_demand=unmet_df,
        depot_status=depot_status,
        shelter_plan=shelter_plan,
        summary=summary,
    )


def _build_demands(zones: pd.DataFrame) -> pd.DataFrame:
    work = zones[zones["affected_people"] > 1.0].copy()
    if work.empty:
        return work

    work["demand_rescue_team"] = np.ceil(work["affected_people"] / 850.0 + work["severe_cells"] / 20.0)
    work["demand_relief_pack"] = np.ceil(work["affected_people"] / 100.0)
    work["demand_pump"] = np.ceil((work["flooded_cells"] * (work["mean_depth_m"] > 0.18)) / 16.0)

    for col in ["demand_rescue_team", "demand_relief_pack", "demand_pump"]:
        work[col] = work[col].clip(lower=0).astype(float)

    return work[
        [
            "zone_id",
            "x_m",
            "y_m",
            "priority_score",
            "risk_level",
            "affected_people",
            "max_depth_m",
            "demand_rescue_team",
            "demand_relief_pack",
            "demand_pump",
        ]
    ].reset_index(drop=True)


def _assess_depots(region: Region, flood: FloodResult) -> pd.DataFrame:
    rows = []
    for item in region.depots.to_dict(orient="records"):
        r, c = int(item["row"]), int(item["col"])
        depth = float(flood.depth_m[r, c])
        reliability = 1.0
        status = "available"
        if depth >= 0.75:
            reliability = 0.0
            status = "offline"
        elif depth >= 0.30:
            reliability = 0.45
            status = "limited"
        elif depth >= 0.05:
            reliability = 0.75
            status = "watch"
        for resource in RESOURCE_TYPES:
            item[f"available_{resource}"] = math.floor(float(item[resource]) * reliability)
        item["depth_m"] = depth
        item["status"] = status
        rows.append(item)
    return pd.DataFrame(rows)


def _solve_transport(
    resource: str,
    zones: pd.DataFrame,
    depots: pd.DataFrame,
    flood: FloodResult,
    region: Region,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if zones.empty or depots.empty:
        return pd.DataFrame(), pd.DataFrame()

    demand_col = f"demand_{resource}"
    supply_col = f"available_{resource}"
    demand = zones[demand_col].to_numpy(dtype=float)
    supply = depots[supply_col].to_numpy(dtype=float)
    active_zone_idx = np.where(demand > 0)[0]
    active_depot_idx = np.where(supply > 0)[0]
    if len(active_zone_idx) == 0:
        return pd.DataFrame(), pd.DataFrame()
    if len(active_depot_idx) == 0:
        unmet = zones.loc[active_zone_idx, ["zone_id", "risk_level", "priority_score", demand_col]].copy()
        unmet["resource"] = resource
        unmet["unmet_quantity"] = unmet[demand_col]
        return pd.DataFrame(), unmet.drop(columns=[demand_col])

    zones_a = zones.iloc[active_zone_idx].reset_index(drop=True)
    depots_a = depots.iloc[active_depot_idx].reset_index(drop=True)
    demand_a = demand[active_zone_idx]
    supply_a = supply[active_depot_idx]
    nd, nz = len(depots_a), len(zones_a)

    costs = np.zeros((nd, nz), dtype=float)
    for i, depot in depots_a.iterrows():
        for j, zone in zones_a.iterrows():
            dist_km = math.hypot(float(depot["x_m"]) - float(zone["x_m"]), float(depot["y_m"]) - float(zone["y_m"])) / 1000.0
            flood_penalty = _route_penalty(region, flood, float(depot["x_m"]), float(depot["y_m"]), float(zone["x_m"]), float(zone["y_m"]))
            priority_discount = 1.0 - 0.35 * float(zone["priority_score"])
            costs[i, j] = (dist_km * flood_penalty + 0.15) * priority_discount

    unmet_penalty = 80.0 + 120.0 * zones_a["priority_score"].to_numpy(dtype=float)
    c = np.concatenate([costs.ravel(), unmet_penalty])

    a_eq = np.zeros((nz, nd * nz + nz), dtype=float)
    b_eq = demand_a.copy()
    for j in range(nz):
        for i in range(nd):
            a_eq[j, i * nz + j] = 1.0
        a_eq[j, nd * nz + j] = 1.0

    a_ub = np.zeros((nd, nd * nz + nz), dtype=float)
    b_ub = supply_a.copy()
    for i in range(nd):
        a_ub[i, i * nz : (i + 1) * nz] = 1.0

    result = linprog(c, A_ub=a_ub, b_ub=b_ub, A_eq=a_eq, b_eq=b_eq, bounds=(0.0, None), method="highs")
    if not result.success:
        raise RuntimeError(f"Resource allocation failed for {resource}: {result.message}")

    x = result.x[: nd * nz].reshape(nd, nz)
    unmet = result.x[nd * nz :]
    rows = []
    for i, depot in depots_a.iterrows():
        for j, zone in zones_a.iterrows():
            quantity = float(x[i, j])
            if quantity <= 1e-6:
                continue
            rows.append(
                {
                    "resource": resource,
                    "depot_id": depot["depot_id"],
                    "depot_status": depot["status"],
                    "zone_id": zone["zone_id"],
                    "risk_level": zone["risk_level"],
                    "quantity": quantity,
                    "distance_km": math.hypot(
                        float(depot["x_m"]) - float(zone["x_m"]),
                        float(depot["y_m"]) - float(zone["y_m"]),
                    )
                    / 1000.0,
                    "priority_score": float(zone["priority_score"]),
                }
            )

    unmet_rows = []
    for j, zone in zones_a.iterrows():
        if unmet[j] <= 1e-6:
            continue
        unmet_rows.append(
            {
                "resource": resource,
                "zone_id": zone["zone_id"],
                "risk_level": zone["risk_level"],
                "priority_score": float(zone["priority_score"]),
                "unmet_quantity": float(unmet[j]),
            }
        )
    return pd.DataFrame(rows), pd.DataFrame(unmet_rows)


def _route_penalty(region: Region, flood: FloodResult, x0: float, y0: float, x1: float, y1: float) -> float:
    samples = 20
    xs = np.linspace(x0, x1, samples)
    ys = np.linspace(y0, y1, samples)
    cols = np.clip((xs / region.cell_size_m).round().astype(int), 0, flood.depth_m.shape[1] - 1)
    rows = np.clip((ys / region.cell_size_m).round().astype(int), 0, flood.depth_m.shape[0] - 1)
    max_depth = float(flood.depth_m[rows, cols].max())
    mean_depth = float(flood.depth_m[rows, cols].mean())
    return 1.0 + 1.8 * max_depth + 1.2 * mean_depth


def _plan_shelters(region: Region, flood: FloodResult, zones: pd.DataFrame) -> pd.DataFrame:
    if region.shelters.empty or zones.empty:
        return pd.DataFrame()

    shelter_rows = []
    for shelter in region.shelters.to_dict(orient="records"):
        r, c = int(shelter["row"]), int(shelter["col"])
        depth = float(flood.depth_m[r, c])
        safe = depth < 0.30
        shelter_rows.append(
            {
                **shelter,
                "depth_m": depth,
                "status": "available" if safe else "unsafe",
                "available_capacity_people": int(shelter["capacity_people"] if safe else 0),
            }
        )
    shelters = pd.DataFrame(shelter_rows)

    assignments = []
    for _, zone in zones.iterrows():
        affected = float(zone["affected_people"])
        if affected <= 0:
            continue
        available = shelters[shelters["available_capacity_people"] > 0].copy()
        if available.empty:
            continue
        available["distance_km"] = np.hypot(available["x_m"] - zone["x_m"], available["y_m"] - zone["y_m"]) / 1000.0
        chosen = available.sort_values("distance_km").iloc[0]
        evac_people = min(affected, float(chosen["available_capacity_people"]))
        assignments.append(
            {
                "zone_id": zone["zone_id"],
                "shelter_id": chosen["shelter_id"],
                "evacuation_people": evac_people,
                "distance_km": float(chosen["distance_km"]),
                "zone_priority_score": float(zone["priority_score"]),
                "shelter_status": chosen["status"],
                "available_capacity_people": int(chosen["available_capacity_people"]),
            }
        )
        shelters.loc[shelters["shelter_id"] == chosen["shelter_id"], "available_capacity_people"] -= int(
            math.ceil(evac_people)
        )

    return pd.DataFrame(assignments)

