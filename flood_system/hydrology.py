from __future__ import annotations

import numpy as np

from .config import SimulationConfig
from .models import FloodResult, RainfallScenario, Region
from .region import accumulate_downstream


HAZARD_CLASS_LABELS = {
    0: "none",
    1: "low",
    2: "moderate",
    3: "high",
    4: "extreme",
}


def _classify_depth(depth_m: np.ndarray) -> np.ndarray:
    return np.select(
        [
            depth_m < 0.05,
            (depth_m >= 0.05) & (depth_m < 0.30),
            (depth_m >= 0.30) & (depth_m < 1.00),
            (depth_m >= 1.00) & (depth_m < 2.00),
            depth_m >= 2.00,
        ],
        [0, 1, 2, 3, 4],
        default=0,
    ).astype(np.int8)


def simulate_flood(region: Region, rainfall: RainfallScenario, config: SimulationConfig) -> FloodResult:
    rain = rainfall.rainfall_mm
    duration_h = rainfall.duration_h

    moisture_boost = 0.72 + 0.42 * np.clip(config.antecedent_moisture, 0.0, 1.0)
    runoff_coeff = np.clip(region.runoff_coeff * moisture_boost, 0.05, 0.96)
    gross_runoff_mm = rain * runoff_coeff

    drainage_mm = (
        region.drainage_capacity_mm_h
        * duration_h
        * config.drainage_reliability
        * (1.0 - 0.25 * (region.river_distance_m < 500.0))
    )
    local_excess_mm = np.maximum(gross_runoff_mm - drainage_mm, 0.0)

    routed_excess_mm = accumulate_downstream(region.flow_to, local_excess_mm)
    routed_norm = np.log1p(routed_excess_mm)
    routed_norm = routed_norm / (np.nanmax(routed_norm) + 1e-9)

    river_load = routed_excess_mm[region.river_mask]
    load_threshold = np.quantile(river_load, config.river_capacity_factor) if river_load.size else 0.0
    river_exceedance = np.maximum(routed_excess_mm - load_threshold, 0.0)
    river_exceedance_norm = river_exceedance / (np.nanmax(river_exceedance) + 1e-9)
    river_stage_on_cell = np.where(
        region.river_mask,
        0.25 + 3.2 * river_exceedance_norm + 0.35 * routed_norm,
        0.0,
    )

    nearest_indices = _nearest_river_indices(region.river_mask)
    nearest_stage = river_stage_on_cell[nearest_indices[0], nearest_indices[1]]
    floodplain_decay = np.exp(-region.river_distance_m / 850.0)
    fluvial_depth_m = np.maximum(nearest_stage - region.hand_m, 0.0) * floodplain_decay

    ponding = np.exp(-region.hand_m / 5.5) * (0.45 + 1.65 * routed_norm)
    drainage_stress = 1.0 + 0.7 * (region.drainage_capacity_mm_h < 16.0) + 0.35 * (
        (region.land_use == 1) | (region.land_use == 3)
    )
    pluvial_depth_m = (local_excess_mm / 1000.0) * ponding * drainage_stress
    pluvial_depth_m += np.maximum(rain - np.quantile(rain, 0.82), 0.0) / 1000.0 * np.exp(-region.hand_m / 7.5)

    depth_m = np.clip(fluvial_depth_m + pluvial_depth_m, 0.0, config.max_depth_m)
    hazard_index = np.clip(
        0.42 * np.tanh(depth_m / 1.5)
        + 0.25 * routed_norm
        + 0.18 * np.exp(-region.hand_m / 4.0)
        + 0.15 * (rain / (np.nanmax(rain) + 1e-9)),
        0.0,
        1.0,
    )
    hazard_class = _classify_depth(depth_m)

    return FloodResult(
        depth_m=depth_m,
        hazard_index=hazard_index,
        hazard_class=hazard_class,
        local_excess_mm=local_excess_mm,
        routed_excess_mm=routed_excess_mm,
        fluvial_depth_m=fluvial_depth_m,
        pluvial_depth_m=pluvial_depth_m,
        river_stage_m=river_stage_on_cell,
        metadata={
            "mean_depth_m": float(depth_m.mean()),
            "max_depth_m": float(depth_m.max()),
            "flooded_cells": int((depth_m >= 0.05).sum()),
            "severe_cells": int((depth_m >= 1.0).sum()),
            "mean_local_excess_mm": float(local_excess_mm.mean()),
            "max_routed_excess_mm": float(routed_excess_mm.max()),
        },
    )


def _nearest_river_indices(river_mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    from scipy.ndimage import distance_transform_edt

    _, indices = distance_transform_edt(~river_mask, return_indices=True)
    return indices[0], indices[1]

