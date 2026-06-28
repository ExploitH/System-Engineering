from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib import font_manager
import numpy as np
import pandas as pd

from .models import AllocationResult, DecisionResult, DispatchResult, FloodResult, ImpactResult, RainfallScenario, Region
from .region import LAND_USE_CODES

SCENARIO_LABELS = {"moderate": "中等降雨", "heavy": "强降雨", "extreme": "极端暴雨", "typhoon": "台风暴雨"}


def _configure_chinese_font() -> None:
    candidates = ["Noto Sans CJK SC", "Noto Sans CJK JP", "WenQuanYi Zen Hei", "Droid Sans Fallback", "DejaVu Sans"]
    available = {font.name for font in font_manager.fontManager.ttflist}
    for name in candidates:
        if name in available:
            plt.rcParams["font.sans-serif"] = [name, "DejaVu Sans"]
            break
    plt.rcParams["axes.unicode_minus"] = False


def write_outputs(
    output_dir: Path,
    region: Region,
    rainfall: RainfallScenario,
    flood: FloodResult,
    impact: ImpactResult,
    allocation: AllocationResult,
    dispatch: DispatchResult,
    decision: DecisionResult,
    write_npz: bool = True,
    write_png: bool = True,
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    paths["grid_cells"] = output_dir / "grid_cells.csv"
    paths["zones"] = output_dir / "risk_zones.csv"
    paths["facilities"] = output_dir / "facility_status.csv"
    paths["depots"] = output_dir / "depot_status.csv"
    paths["allocations"] = output_dir / "resource_allocations.csv"
    paths["unmet"] = output_dir / "unmet_demand.csv"
    paths["shelters"] = output_dir / "shelter_plan.csv"
    paths["dispatch_orders"] = output_dir / "dispatch_orders.csv"
    paths["dispatch_routes"] = output_dir / "dispatch_route_segments.csv"
    paths["dispatch_timeline"] = output_dir / "dispatch_timeline.csv"
    paths["decision_matrix"] = output_dir / "decision_matrix.csv"
    paths["priority_actions"] = output_dir / "priority_actions.csv"
    paths["decision_triggers"] = output_dir / "decision_triggers.csv"
    paths["decision_summary"] = output_dir / "decision_summary.json"
    paths["decision_report"] = output_dir / "decision_brief.md"
    paths["summary"] = output_dir / "summary.json"

    impact.grid.to_csv(paths["grid_cells"], index=False, encoding="utf-8")
    impact.zones.to_csv(paths["zones"], index=False, encoding="utf-8")
    impact.facilities.to_csv(paths["facilities"], index=False, encoding="utf-8")
    allocation.depot_status.to_csv(paths["depots"], index=False, encoding="utf-8")
    allocation.allocations.to_csv(paths["allocations"], index=False, encoding="utf-8")
    allocation.unmet_demand.to_csv(paths["unmet"], index=False, encoding="utf-8")
    allocation.shelter_plan.to_csv(paths["shelters"], index=False, encoding="utf-8")
    dispatch.orders.to_csv(paths["dispatch_orders"], index=False, encoding="utf-8")
    dispatch.route_segments.to_csv(paths["dispatch_routes"], index=False, encoding="utf-8")
    dispatch.resource_timeline.to_csv(paths["dispatch_timeline"], index=False, encoding="utf-8")
    decision.decision_matrix.to_csv(paths["decision_matrix"], index=False, encoding="utf-8")
    decision.priority_actions.to_csv(paths["priority_actions"], index=False, encoding="utf-8")
    decision.trigger_table.to_csv(paths["decision_triggers"], index=False, encoding="utf-8")
    paths["decision_summary"].write_text(json.dumps(_json_safe(decision.summary), indent=2), encoding="utf-8")
    paths["decision_report"].write_text(decision.report_markdown, encoding="utf-8")

    summary = {
        "region": region.metadata,
        "rainfall": rainfall.metadata,
        "flood": flood.metadata,
        "impact": impact.summary,
        "allocation": allocation.summary,
        "dispatch": dispatch.summary,
        "decision": decision.summary,
        "storm_cells": rainfall.storm_cells,
        "land_use_codes": LAND_USE_CODES,
    }
    paths["summary"].write_text(json.dumps(_json_safe(summary), indent=2), encoding="utf-8")

    if write_npz:
        paths["arrays"] = output_dir / "scenario_arrays.npz"
        np.savez_compressed(
            paths["arrays"],
            dem=region.dem,
            land_use=region.land_use,
            rainfall_mm=rainfall.rainfall_mm,
            depth_m=flood.depth_m,
            hazard_index=flood.hazard_index,
            hazard_class=flood.hazard_class,
            hand_m=region.hand_m,
            flow_accumulation=region.flow_accumulation,
            river_mask=region.river_mask.astype(np.uint8),
        )

    if write_png:
        paths["map_png"] = output_dir / "scenario_maps.png"
        plot_scenario_maps(paths["map_png"], region, rainfall, flood, impact, allocation)

    return paths


def plot_scenario_maps(
    output_path: Path,
    region: Region,
    rainfall: RainfallScenario,
    flood: FloodResult,
    impact: ImpactResult,
    allocation: AllocationResult,
) -> None:
    _configure_chinese_font()
    fig, axes = plt.subplots(2, 3, figsize=(16, 10), constrained_layout=True)
    extent = [0, region.dem.shape[1] * region.cell_size_m / 1000, region.dem.shape[0] * region.cell_size_m / 1000, 0]

    im0 = axes[0, 0].imshow(region.dem, cmap="terrain", extent=extent)
    axes[0, 0].contour(region.river_mask, levels=[0.5], colors="navy", linewidths=0.7, extent=extent)
    axes[0, 0].set_title("地形与河网")
    fig.colorbar(im0, ax=axes[0, 0], label="高程（m）")

    im1 = axes[0, 1].imshow(rainfall.rainfall_mm, cmap="Blues", extent=extent)
    axes[0, 1].set_title("模拟降雨")
    fig.colorbar(im1, ax=axes[0, 1], label="降雨量（mm）")

    im2 = axes[0, 2].imshow(region.hand_m, cmap="viridis", extent=extent)
    axes[0, 2].contour(region.river_mask, levels=[0.5], colors="white", linewidths=0.7, extent=extent)
    axes[0, 2].set_title("HAND 相对高程")
    fig.colorbar(im2, ax=axes[0, 2], label="HAND（m）")

    depth_masked = np.ma.masked_where(flood.depth_m < 0.03, flood.depth_m)
    im3 = axes[1, 0].imshow(depth_masked, cmap="YlGnBu", vmin=0, vmax=max(1.0, flood.depth_m.max()), extent=extent)
    axes[1, 0].contour(region.river_mask, levels=[0.5], colors="navy", linewidths=0.6, extent=extent)
    axes[1, 0].set_title("洪水水深")
    fig.colorbar(im3, ax=axes[1, 0], label="水深（m）")

    im4 = axes[1, 1].imshow(flood.hazard_index, cmap="magma_r", vmin=0, vmax=1, extent=extent)
    axes[1, 1].set_title("综合危险度指数")
    fig.colorbar(im4, ax=axes[1, 1], label="0-1")

    axes[1, 2].imshow(flood.depth_m, cmap="Greys", alpha=0.25, extent=extent)
    _plot_points(axes[1, 2], region.depots, "depot_id", marker="s", color="#1f77b4", label="应急仓库")
    _plot_points(axes[1, 2], region.shelters, "shelter_id", marker="^", color="#2ca02c", label="避难所")
    if not impact.zones.empty:
        top = impact.zones.head(8)
        axes[1, 2].scatter(top["x_m"] / 1000, top["y_m"] / 1000, s=70 + top["priority_score"] * 160, c="#d62728", alpha=0.75, label="重点风险区")
        for _, row in top.head(5).iterrows():
            axes[1, 2].text(row["x_m"] / 1000, row["y_m"] / 1000, row["zone_id"], fontsize=8, color="black")
    axes[1, 2].set_title("决策支持目标")
    axes[1, 2].legend(loc="upper right", fontsize=8)

    for ax in axes.ravel():
        ax.set_xlabel("X（km）")
        ax.set_ylabel("Y（km）")

    scenario_label = SCENARIO_LABELS.get(rainfall.scenario, rainfall.scenario)
    region_label = "示例流域" if region.name == "Sample Basin" else region.name
    fig.suptitle(f"{region_label} - {scenario_label}情景", fontsize=14)
    fig.savefig(output_path, dpi=180)
    plt.close(fig)


def _plot_points(ax: Axes, data: pd.DataFrame, id_col: str, marker: str, color: str, label: str) -> None:
    if data.empty:
        return
    ax.scatter(data["x_m"] / 1000, data["y_m"] / 1000, marker=marker, s=70, color=color, edgecolor="white", label=label)
    for _, row in data.iterrows():
        ax.text(row["x_m"] / 1000, row["y_m"] / 1000, str(row[id_col]), fontsize=8, color=color)


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, tuple):
        return [_json_safe(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    return value
