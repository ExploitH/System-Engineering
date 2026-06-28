from __future__ import annotations

import numpy as np
from scipy.ndimage import gaussian_filter

from .config import RainfallConfig
from .models import RainfallScenario, Region


SCENARIO_BANDS = {
    "moderate": (35.0, 75.0),
    "heavy": (65.0, 130.0),
    "extreme": (95.0, 210.0),
    "typhoon": (120.0, 260.0),
}


def generate_rainfall(region: Region, config: RainfallConfig) -> RainfallScenario:
    if config.scenario not in SCENARIO_BANDS:
        valid = ", ".join(sorted(SCENARIO_BANDS))
        raise ValueError(f"Unknown rainfall scenario '{config.scenario}'. Valid: {valid}")

    rng = np.random.default_rng(config.seed)
    rows, cols = region.dem.shape
    yy, xx = np.meshgrid(np.linspace(0.0, 1.0, rows), np.linspace(0.0, 1.0, cols), indexing="ij")
    low, high = SCENARIO_BANDS[config.scenario]

    background = rng.uniform(low * 0.25, low * 0.45)
    rainfall = np.full((rows, cols), background, dtype=float)
    storm_cells: list[dict[str, float]] = []

    for idx in range(config.storm_cells):
        cx = rng.uniform(0.12, 0.88)
        cy = rng.uniform(0.12, 0.88)
        radius_x = rng.uniform(0.07, 0.20)
        radius_y = rng.uniform(0.06, 0.18)
        peak = rng.uniform(low, high)
        angle = rng.uniform(0.0, np.pi)

        x0 = xx - cx
        y0 = yy - cy
        xr = np.cos(angle) * x0 + np.sin(angle) * y0
        yr = -np.sin(angle) * x0 + np.cos(angle) * y0
        storm = peak * np.exp(-0.5 * ((xr / radius_x) ** 2 + (yr / radius_y) ** 2))
        rainfall += storm
        storm_cells.append(
            {
                "cell": float(idx + 1),
                "x_norm": float(cx),
                "y_norm": float(cy),
                "peak_mm": float(peak),
                "radius_x_norm": float(radius_x),
                "radius_y_norm": float(radius_y),
            }
        )

    texture = gaussian_filter(rng.normal(0.0, 1.0, size=(rows, cols)), sigma=5.0)
    texture = (texture - texture.min()) / (texture.max() - texture.min() + 1e-9)
    rainfall *= 0.90 + 0.24 * texture

    rainfall = gaussian_filter(rainfall, sigma=1.2)
    rainfall = np.clip(rainfall, 0.0, high * 1.18)

    return RainfallScenario(
        rainfall_mm=rainfall,
        duration_h=config.duration_h,
        scenario=config.scenario,
        storm_cells=storm_cells,
        metadata={
            "mean_mm": float(rainfall.mean()),
            "max_mm": float(rainfall.max()),
            "duration_h": float(config.duration_h),
            "scenario": config.scenario,
        },
    )

