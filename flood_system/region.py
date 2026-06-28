from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.ndimage import binary_dilation, distance_transform_edt, gaussian_filter

from .config import RegionConfig
from .models import Region


LAND_USE_CODES = {
    0: "water",
    1: "urban_core",
    2: "residential",
    3: "industry",
    4: "cropland",
    5: "forest",
    6: "wetland",
}


def _coordinate_grid(rows: int, cols: int) -> tuple[np.ndarray, np.ndarray]:
    y = np.linspace(0.0, 1.0, rows)
    x = np.linspace(0.0, 1.0, cols)
    return np.meshgrid(x, y)


def _main_river_col(x: np.ndarray) -> np.ndarray:
    return 0.48 + 0.10 * np.sin(2.4 * np.pi * x + 0.4) + 0.03 * np.sin(7.0 * np.pi * x)


def _build_dem(rows: int, cols: int, rng: np.random.Generator) -> np.ndarray:
    xx, yy = _coordinate_grid(rows, cols)

    regional_gradient = 74.0 - 30.0 * yy + 5.0 * (1.0 - xx)
    river_center = _main_river_col(yy)
    main_valley = -13.5 * np.exp(-((xx - river_center) ** 2) / 0.0028)

    trib_a = -5.2 * np.exp(-((yy - (0.35 + 0.18 * xx)) ** 2) / 0.0018) * (xx < 0.55)
    trib_b = -4.6 * np.exp(-((yy - (0.78 - 0.25 * xx)) ** 2) / 0.0024) * (xx > 0.38)

    hills = (
        8.0 * np.exp(-(((xx - 0.18) ** 2) / 0.015 + ((yy - 0.20) ** 2) / 0.030))
        + 7.5 * np.exp(-(((xx - 0.82) ** 2) / 0.020 + ((yy - 0.42) ** 2) / 0.018))
        + 5.0 * np.exp(-(((xx - 0.30) ** 2) / 0.028 + ((yy - 0.82) ** 2) / 0.020))
    )

    micro_relief = gaussian_filter(rng.normal(0.0, 1.0, size=(rows, cols)), sigma=3.0) * 1.8
    dem = regional_gradient + main_valley + trib_a + trib_b + hills + micro_relief
    dem = gaussian_filter(dem, sigma=0.7)
    dem -= dem.min() - 8.0
    return dem


def compute_slope(dem: np.ndarray, cell_size_m: float) -> np.ndarray:
    gy, gx = np.gradient(dem, cell_size_m, cell_size_m)
    return np.sqrt(gx**2 + gy**2)


def compute_d8_flow(dem: np.ndarray, cell_size_m: float) -> np.ndarray:
    """Return a flat destination index for D8 downslope routing.

    Cells without a lower neighbor route to themselves. The synthetic DEM is
    smoothed enough that this creates a stable directed acyclic drainage graph
    for most cells, while local pits remain realistic ponding locations.
    """

    rows, cols = dem.shape
    flow_to = np.arange(rows * cols, dtype=np.int64).reshape(rows, cols)
    offsets = [
        (-1, -1, np.sqrt(2.0) * cell_size_m),
        (-1, 0, cell_size_m),
        (-1, 1, np.sqrt(2.0) * cell_size_m),
        (0, -1, cell_size_m),
        (0, 1, cell_size_m),
        (1, -1, np.sqrt(2.0) * cell_size_m),
        (1, 0, cell_size_m),
        (1, 1, np.sqrt(2.0) * cell_size_m),
    ]

    for r in range(rows):
        r0 = max(0, r - 1)
        r1 = min(rows, r + 2)
        for c in range(cols):
            c0 = max(0, c - 1)
            c1 = min(cols, c + 2)
            best_drop = 0.0
            best = (r, c)
            for dr, dc, dist in offsets:
                nr, nc = r + dr, c + dc
                if r0 <= nr < r1 and c0 <= nc < c1:
                    drop = (dem[r, c] - dem[nr, nc]) / dist
                    if drop > best_drop:
                        best_drop = drop
                        best = (nr, nc)
            flow_to[r, c] = best[0] * cols + best[1]
    return flow_to


def accumulate_downstream(flow_to: np.ndarray, weights: np.ndarray | None = None) -> np.ndarray:
    rows, cols = flow_to.shape
    total = rows * cols
    flat_dest = flow_to.ravel()
    if weights is None:
        acc = np.ones(total, dtype=float)
    else:
        acc = weights.astype(float, copy=True).ravel()

    indegree = np.zeros(total, dtype=np.int32)
    for idx, dest in enumerate(flat_dest):
        if dest != idx:
            indegree[dest] += 1

    queue = [idx for idx in range(total) if indegree[idx] == 0]
    head = 0
    while head < len(queue):
        idx = queue[head]
        head += 1
        dest = flat_dest[idx]
        if dest != idx:
            acc[dest] += acc[idx]
            indegree[dest] -= 1
            if indegree[dest] == 0:
                queue.append(dest)

    return acc.reshape(rows, cols)


def _build_river_mask(flow_acc: np.ndarray, rows: int, cols: int) -> np.ndarray:
    xx, yy = _coordinate_grid(rows, cols)
    river_center = _main_river_col(yy)
    designed_channel = np.abs(xx - river_center) < 0.012
    high_acc = flow_acc >= np.quantile(flow_acc, 0.982)
    river = high_acc | designed_channel
    return binary_dilation(river, iterations=1)


def _build_land_use(
    dem: np.ndarray,
    slope: np.ndarray,
    river_mask: np.ndarray,
    river_distance_m: np.ndarray,
    rng: np.random.Generator,
) -> np.ndarray:
    rows, cols = dem.shape
    xx, yy = _coordinate_grid(rows, cols)
    land = np.full((rows, cols), 4, dtype=np.int8)

    low_slope = slope < np.quantile(slope, 0.45)
    valley = river_distance_m < 900.0
    urban_center = (((xx - 0.64) / 0.18) ** 2 + ((yy - 0.58) / 0.15) ** 2) < 1.0
    sub_center = (((xx - 0.36) / 0.16) ** 2 + ((yy - 0.37) / 0.11) ** 2) < 1.0
    industry = (np.abs(xx - 0.58) < 0.07) & (yy > 0.64) & (yy < 0.86) & valley
    wetland = valley & (dem < np.quantile(dem, 0.35)) & (yy > 0.68)
    forest = (dem > np.quantile(dem, 0.72)) | (slope > np.quantile(slope, 0.75))

    land[forest] = 5
    land[wetland] = 6
    land[(urban_center | sub_center) & low_slope] = 2
    land[urban_center & (river_distance_m > 600.0)] = 1
    land[industry] = 3
    land[river_mask] = 0

    speckle = gaussian_filter(rng.random((rows, cols)), sigma=1.5)
    land[(speckle > 0.72) & (land == 4) & (river_distance_m < 1400)] = 2
    return land


def _land_parameters(land: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    runoff = np.select(
        [land == 0, land == 1, land == 2, land == 3, land == 4, land == 5, land == 6],
        [0.98, 0.82, 0.68, 0.76, 0.45, 0.30, 0.55],
        default=0.50,
    )
    drainage = np.select(
        [land == 0, land == 1, land == 2, land == 3, land == 4, land == 5, land == 6],
        [2.0, 38.0, 25.0, 32.0, 13.0, 18.0, 8.0],
        default=15.0,
    )
    pop_density = np.select(
        [land == 0, land == 1, land == 2, land == 3, land == 4, land == 5, land == 6],
        [0.0, 9200.0, 4800.0, 1100.0, 420.0, 80.0, 50.0],
        default=200.0,
    )
    asset_density_kusd_ha = np.select(
        [land == 0, land == 1, land == 2, land == 3, land == 4, land == 5, land == 6],
        [0.0, 8200.0, 3100.0, 6200.0, 560.0, 120.0, 90.0],
        default=300.0,
    )
    return runoff, drainage, pop_density, asset_density_kusd_ha


def _sample_safe_cells(
    mask: np.ndarray,
    score: np.ndarray,
    count: int,
    min_distance: int = 8,
) -> list[tuple[int, int]]:
    rows, cols = mask.shape
    candidates = np.argwhere(mask)
    if len(candidates) == 0:
        return []
    order = np.argsort(score[mask])[::-1]
    selected: list[tuple[int, int]] = []
    for pos in candidates[order]:
        r, c = int(pos[0]), int(pos[1])
        if all(abs(r - sr) + abs(c - sc) >= min_distance for sr, sc in selected):
            selected.append((r, c))
        if len(selected) >= count:
            break
    return selected


def _build_facilities(
    land: np.ndarray,
    dem: np.ndarray,
    river_distance_m: np.ndarray,
    cell_size_m: float,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rows, cols = land.shape
    xx, yy = _coordinate_grid(rows, cols)
    score = dem + river_distance_m / 60.0
    urban = (land == 1) | (land == 2) | (land == 3)
    depot_cells = _sample_safe_cells(urban & (river_distance_m > 900), score, count=3, min_distance=22)
    shelter_cells = _sample_safe_cells((land == 1) | (land == 2) | (land == 4), score, count=6, min_distance=14)
    hospital_cells = _sample_safe_cells((land == 1) | (land == 2), score, count=3, min_distance=18)
    pump_cells = _sample_safe_cells((land == 1) | (land == 3), -river_distance_m, count=4, min_distance=12)

    def to_xy(cell: tuple[int, int]) -> tuple[float, float]:
        r, c = cell
        return c * cell_size_m, r * cell_size_m

    facility_rows = []
    for idx, cell in enumerate(hospital_cells, start=1):
        x_m, y_m = to_xy(cell)
        facility_rows.append(
            {
                "facility_id": f"H{idx:02d}",
                "type": "hospital",
                "row": cell[0],
                "col": cell[1],
                "x_m": x_m,
                "y_m": y_m,
                "capacity": 180 + 40 * idx,
            }
        )
    for idx, cell in enumerate(pump_cells, start=1):
        x_m, y_m = to_xy(cell)
        facility_rows.append(
            {
                "facility_id": f"P{idx:02d}",
                "type": "pump_station",
                "row": cell[0],
                "col": cell[1],
                "x_m": x_m,
                "y_m": y_m,
                "capacity": 45 + 10 * idx,
            }
        )

    depot_rows = []
    for idx, cell in enumerate(depot_cells, start=1):
        x_m, y_m = to_xy(cell)
        depot_rows.append(
            {
                "depot_id": f"D{idx:02d}",
                "row": cell[0],
                "col": cell[1],
                "x_m": x_m,
                "y_m": y_m,
                "rescue_team": 8 + idx * 2,
                "relief_pack": 90 + idx * 25,
                "pump": 5 + idx,
            }
        )

    shelter_rows = []
    for idx, cell in enumerate(shelter_cells, start=1):
        x_m, y_m = to_xy(cell)
        shelter_rows.append(
            {
                "shelter_id": f"S{idx:02d}",
                "row": cell[0],
                "col": cell[1],
                "x_m": x_m,
                "y_m": y_m,
                "capacity_people": 650 + idx * 120,
            }
        )

    return pd.DataFrame(facility_rows), pd.DataFrame(depot_rows), pd.DataFrame(shelter_rows)


def generate_region(config: RegionConfig) -> Region:
    rng = np.random.default_rng(config.seed)
    rows, cols = config.rows, config.cols
    dem = _build_dem(rows, cols, rng)
    slope = compute_slope(dem, config.cell_size_m)
    flow_to = compute_d8_flow(dem, config.cell_size_m)
    flow_acc = accumulate_downstream(flow_to)
    river_mask = _build_river_mask(flow_acc, rows, cols)

    distance_cells, indices = distance_transform_edt(~river_mask, return_indices=True)
    river_distance_m = distance_cells * config.cell_size_m
    nearest_river_elev = dem[indices[0], indices[1]]
    hand_m = np.maximum(dem - nearest_river_elev, 0.0)

    land = _build_land_use(dem, slope, river_mask, river_distance_m, rng)
    runoff, drainage, pop_density, asset_density_kusd_ha = _land_parameters(land)

    cell_area_km2 = (config.cell_size_m**2) / 1_000_000.0
    cell_area_ha = (config.cell_size_m**2) / 10_000.0
    population = pop_density * cell_area_km2
    asset_value_kusd = asset_density_kusd_ha * cell_area_ha

    facilities, depots, shelters = _build_facilities(land, dem, river_distance_m, config.cell_size_m)

    metadata = {
        "rows": rows,
        "cols": cols,
        "cell_size_m": config.cell_size_m,
        "cell_area_km2": cell_area_km2,
        "land_use_codes": LAND_USE_CODES,
        "total_population": float(population.sum()),
        "total_asset_value_kusd": float(asset_value_kusd.sum()),
    }
    return Region(
        name=config.name,
        dem=dem,
        slope=slope,
        flow_to=flow_to,
        flow_accumulation=flow_acc,
        river_mask=river_mask,
        river_distance_m=river_distance_m,
        hand_m=hand_m,
        land_use=land,
        runoff_coeff=runoff,
        drainage_capacity_mm_h=drainage,
        population=population,
        asset_value_kusd=asset_value_kusd,
        facilities=facilities,
        depots=depots,
        shelters=shelters,
        cell_size_m=config.cell_size_m,
        metadata=metadata,
    )

