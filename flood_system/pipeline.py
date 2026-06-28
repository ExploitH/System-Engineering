from __future__ import annotations

from pathlib import Path
from typing import Any

from .allocation import allocate_resources
from .config import OutputConfig, PipelineConfig, RainfallConfig, RegionConfig, SimulationConfig
from .decision import analyze_decisions
from .dispatch import build_dispatch_plan
from .hydrology import simulate_flood
from .impact import assess_impact
from .rainfall import generate_rainfall
from .region import generate_region
from .reporting import write_outputs


def run_pipeline(config: PipelineConfig) -> dict[str, Any]:
    region = generate_region(config.region)
    rainfall = generate_rainfall(region, config.rainfall)
    flood = simulate_flood(region, rainfall, config.simulation)
    impact = assess_impact(region, rainfall, flood)
    allocation = allocate_resources(region, flood, impact)
    dispatch = build_dispatch_plan(region, flood, impact, allocation)
    decision = analyze_decisions(region, rainfall, flood, impact, allocation, dispatch)
    paths = write_outputs(
        config.output.output_dir,
        region,
        rainfall,
        flood,
        impact,
        allocation,
        dispatch,
        decision,
        write_npz=config.output.write_npz,
        write_png=config.output.write_png,
    )
    return {
        "region": region,
        "rainfall": rainfall,
        "flood": flood,
        "impact": impact,
        "allocation": allocation,
        "dispatch": dispatch,
        "decision": decision,
        "paths": paths,
    }


def build_config(
    scenario: str = "extreme",
    seed: int = 42,
    rainfall_seed: int = 2026,
    rows: int = 90,
    cols: int = 90,
    cell_size_m: float = 100.0,
    duration_h: float = 6.0,
    output_dir: str | Path = "outputs/demo",
    write_png: bool = True,
    write_npz: bool = True,
) -> PipelineConfig:
    return PipelineConfig(
        region=RegionConfig(rows=rows, cols=cols, cell_size_m=cell_size_m, seed=seed),
        rainfall=RainfallConfig(scenario=scenario, duration_h=duration_h, seed=rainfall_seed),
        simulation=SimulationConfig(),
        output=OutputConfig(output_dir=Path(output_dir), write_png=write_png, write_npz=write_npz),
    )
