from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class Region:
    name: str
    dem: np.ndarray
    slope: np.ndarray
    flow_to: np.ndarray
    flow_accumulation: np.ndarray
    river_mask: np.ndarray
    river_distance_m: np.ndarray
    hand_m: np.ndarray
    land_use: np.ndarray
    runoff_coeff: np.ndarray
    drainage_capacity_mm_h: np.ndarray
    population: np.ndarray
    asset_value_kusd: np.ndarray
    facilities: pd.DataFrame
    depots: pd.DataFrame
    shelters: pd.DataFrame
    cell_size_m: float
    metadata: dict[str, Any]


@dataclass
class RainfallScenario:
    rainfall_mm: np.ndarray
    duration_h: float
    scenario: str
    storm_cells: list[dict[str, float]]
    metadata: dict[str, Any]


@dataclass
class FloodResult:
    depth_m: np.ndarray
    hazard_index: np.ndarray
    hazard_class: np.ndarray
    local_excess_mm: np.ndarray
    routed_excess_mm: np.ndarray
    fluvial_depth_m: np.ndarray
    pluvial_depth_m: np.ndarray
    river_stage_m: np.ndarray
    metadata: dict[str, Any]


@dataclass
class ImpactResult:
    grid: pd.DataFrame
    zones: pd.DataFrame
    facilities: pd.DataFrame
    summary: dict[str, Any]


@dataclass
class AllocationResult:
    allocations: pd.DataFrame
    unmet_demand: pd.DataFrame
    depot_status: pd.DataFrame
    shelter_plan: pd.DataFrame
    summary: dict[str, Any]


@dataclass
class DispatchResult:
    orders: pd.DataFrame
    route_segments: pd.DataFrame
    resource_timeline: pd.DataFrame
    summary: dict[str, Any]


@dataclass
class DecisionResult:
    decision_matrix: pd.DataFrame
    priority_actions: pd.DataFrame
    trigger_table: pd.DataFrame
    summary: dict[str, Any]
    report_markdown: str
