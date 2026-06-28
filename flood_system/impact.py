from __future__ import annotations

import numpy as np
import pandas as pd

from .hydrology import HAZARD_CLASS_LABELS
from .models import FloodResult, ImpactResult, RainfallScenario, Region
from .region import LAND_USE_CODES


def _damage_ratio(depth_m: np.ndarray) -> np.ndarray:
    return np.clip(1.0 - np.exp(-1.45 * np.maximum(depth_m - 0.03, 0.0)), 0.0, 0.92)


def _people_affected_ratio(depth_m: np.ndarray) -> np.ndarray:
    return np.select(
        [
            depth_m < 0.05,
            (depth_m >= 0.05) & (depth_m < 0.30),
            (depth_m >= 0.30) & (depth_m < 1.00),
            (depth_m >= 1.00) & (depth_m < 2.00),
            depth_m >= 2.00,
        ],
        [0.0, 0.08, 0.35, 0.68, 0.90],
        default=0.0,
    )


def assess_impact(
    region: Region,
    rainfall: RainfallScenario,
    flood: FloodResult,
    zone_rows: int = 6,
    zone_cols: int = 6,
) -> ImpactResult:
    rows, cols = region.dem.shape
    rr, cc = np.indices((rows, cols))
    damage_ratio = _damage_ratio(flood.depth_m)
    affected_ratio = _people_affected_ratio(flood.depth_m)
    affected_people = region.population * affected_ratio
    loss_kusd = region.asset_value_kusd * damage_ratio

    grid = pd.DataFrame(
        {
            "row": rr.ravel(),
            "col": cc.ravel(),
            "x_m": (cc.ravel() * region.cell_size_m).astype(float),
            "y_m": (rr.ravel() * region.cell_size_m).astype(float),
            "elevation_m": region.dem.ravel(),
            "slope": region.slope.ravel(),
            "hand_m": region.hand_m.ravel(),
            "river_distance_m": region.river_distance_m.ravel(),
            "land_use_code": region.land_use.ravel(),
            "land_use": [LAND_USE_CODES[int(v)] for v in region.land_use.ravel()],
            "rainfall_mm": rainfall.rainfall_mm.ravel(),
            "depth_m": flood.depth_m.ravel(),
            "hazard_index": flood.hazard_index.ravel(),
            "hazard_class_code": flood.hazard_class.ravel(),
            "hazard_class": [HAZARD_CLASS_LABELS[int(v)] for v in flood.hazard_class.ravel()],
            "population": region.population.ravel(),
            "affected_people": affected_people.ravel(),
            "asset_value_kusd": region.asset_value_kusd.ravel(),
            "estimated_loss_kusd": loss_kusd.ravel(),
            "local_excess_mm": flood.local_excess_mm.ravel(),
            "routed_excess_mm": flood.routed_excess_mm.ravel(),
        }
    )

    zones = _aggregate_zones(grid, rows, cols, zone_rows, zone_cols)
    facilities = _assess_facilities(region, flood)
    summary = _build_summary(region, rainfall, flood, affected_people, loss_kusd, zones, facilities)
    return ImpactResult(grid=grid, zones=zones, facilities=facilities, summary=summary)


def _aggregate_zones(grid: pd.DataFrame, rows: int, cols: int, zone_rows: int, zone_cols: int) -> pd.DataFrame:
    row_block = np.floor(grid["row"] / max(rows / zone_rows, 1)).astype(int).clip(0, zone_rows - 1)
    col_block = np.floor(grid["col"] / max(cols / zone_cols, 1)).astype(int).clip(0, zone_cols - 1)
    zone_id = row_block.astype(str).str.zfill(2) + "-" + col_block.astype(str).str.zfill(2)
    work = grid.copy()
    work["zone_id"] = zone_id
    work["flooded"] = work["depth_m"] >= 0.05
    work["severe"] = work["depth_m"] >= 1.0

    grouped = work.groupby("zone_id", as_index=False).agg(
        row_min=("row", "min"),
        row_max=("row", "max"),
        col_min=("col", "min"),
        col_max=("col", "max"),
        x_m=("x_m", "mean"),
        y_m=("y_m", "mean"),
        mean_rainfall_mm=("rainfall_mm", "mean"),
        max_depth_m=("depth_m", "max"),
        mean_depth_m=("depth_m", "mean"),
        mean_hazard_index=("hazard_index", "mean"),
        flooded_cells=("flooded", "sum"),
        severe_cells=("severe", "sum"),
        population=("population", "sum"),
        affected_people=("affected_people", "sum"),
        estimated_loss_kusd=("estimated_loss_kusd", "sum"),
    )
    grouped["priority_score"] = (
        0.45 * _normalize(grouped["affected_people"])
        + 0.28 * _normalize(grouped["max_depth_m"])
        + 0.17 * _normalize(grouped["estimated_loss_kusd"])
        + 0.10 * _normalize(grouped["severe_cells"])
    )
    grouped["risk_level"] = pd.cut(
        grouped["priority_score"],
        bins=[-0.01, 0.20, 0.45, 0.70, 1.01],
        labels=["watch", "elevated", "urgent", "critical"],
    )
    return grouped.sort_values(["priority_score", "affected_people"], ascending=False).reset_index(drop=True)


def _normalize(series: pd.Series) -> pd.Series:
    high = float(series.max())
    low = float(series.min())
    if abs(high - low) < 1e-12:
        return pd.Series(np.zeros(len(series)), index=series.index)
    return (series - low) / (high - low)


def _assess_facilities(region: Region, flood: FloodResult) -> pd.DataFrame:
    if region.facilities.empty:
        return region.facilities.copy()
    rows = []
    for item in region.facilities.to_dict(orient="records"):
        r, c = int(item["row"]), int(item["col"])
        depth = float(flood.depth_m[r, c])
        status = "normal"
        if depth >= 1.0:
            status = "offline"
        elif depth >= 0.30:
            status = "limited"
        elif depth >= 0.05:
            status = "watch"
        item["depth_m"] = depth
        item["hazard_index"] = float(flood.hazard_index[r, c])
        item["status"] = status
        rows.append(item)
    return pd.DataFrame(rows)


def _build_summary(
    region: Region,
    rainfall: RainfallScenario,
    flood: FloodResult,
    affected_people: np.ndarray,
    loss_kusd: np.ndarray,
    zones: pd.DataFrame,
    facilities: pd.DataFrame,
) -> dict:
    cell_area_km2 = region.metadata["cell_area_km2"]
    flooded_area_km2 = float((flood.depth_m >= 0.05).sum() * cell_area_km2)
    severe_area_km2 = float((flood.depth_m >= 1.0).sum() * cell_area_km2)
    offline_facilities = int((facilities.get("status", pd.Series(dtype=str)) == "offline").sum())
    limited_facilities = int((facilities.get("status", pd.Series(dtype=str)) == "limited").sum())
    top_zones = zones.head(5)[
        ["zone_id", "risk_level", "affected_people", "max_depth_m", "estimated_loss_kusd", "priority_score"]
    ].to_dict(orient="records")
    return {
        "region_name": region.name,
        "scenario": rainfall.scenario,
        "rainfall_mean_mm": float(rainfall.rainfall_mm.mean()),
        "rainfall_max_mm": float(rainfall.rainfall_mm.max()),
        "duration_h": float(rainfall.duration_h),
        "flooded_area_km2": flooded_area_km2,
        "severe_flooded_area_km2": severe_area_km2,
        "max_depth_m": float(flood.depth_m.max()),
        "mean_depth_m": float(flood.depth_m.mean()),
        "affected_people": float(affected_people.sum()),
        "estimated_loss_kusd": float(loss_kusd.sum()),
        "offline_facilities": offline_facilities,
        "limited_facilities": limited_facilities,
        "top_priority_zones": top_zones,
    }

