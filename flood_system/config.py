from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RegionConfig:
    """Configuration for the synthetic study area."""

    rows: int = 90
    cols: int = 90
    cell_size_m: float = 100.0
    seed: int = 42
    name: str = "Sample Basin"


@dataclass(frozen=True)
class RainfallConfig:
    """Configuration for spatially heterogeneous rainfall generation."""

    scenario: str = "extreme"
    duration_h: float = 6.0
    seed: int = 2026
    storm_cells: int = 4


@dataclass(frozen=True)
class SimulationConfig:
    """Parameters for simplified rainfall-runoff and inundation simulation."""

    antecedent_moisture: float = 0.65
    river_capacity_factor: float = 0.58
    drainage_reliability: float = 0.82
    max_depth_m: float = 5.0


@dataclass(frozen=True)
class OutputConfig:
    """Output paths and serialization options."""

    output_dir: Path = Path("outputs/demo")
    write_npz: bool = True
    write_png: bool = True


@dataclass(frozen=True)
class PipelineConfig:
    """Top-level pipeline configuration."""

    region: RegionConfig = RegionConfig()
    rainfall: RainfallConfig = RainfallConfig()
    simulation: SimulationConfig = SimulationConfig()
    output: OutputConfig = OutputConfig()

