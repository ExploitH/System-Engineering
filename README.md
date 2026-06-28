# Flood Disaster Intelligence Core

This project is a course-scale, non-web flood disaster analysis system. It is
designed to provide a professional modeling and decision-support backend that a
separate web/map frontend can consume.

## What It Implements

- Synthetic study-area generation with DEM, river network, land use, drainage
  capacity, population, assets, depots, shelters, hospitals, and pump stations.
- Spatially heterogeneous rainfall simulation with multiple storm centers.
- A simplified but explainable hydrology model inspired by PySheds,
  WhiteboxTools, HAND/FIM workflows, and SWMM-style drainage capacity.
- Flood depth, hazard index, affected population, asset loss, facility status,
  and zone-level risk ranking.
- Resource allocation using a linear programming transportation model through
  `scipy.optimize.linprog`, inspired by OR-Tools-style emergency logistics.
- Operational dispatch planning with route search, dispatch batches, ETA,
  route flood exposure, and depot-resource timelines.
- Decision analysis with response-level classification, strategy scoring,
  trigger rules, priority actions, and a Markdown emergency decision brief.
- Standardized CSV, JSON, NPZ, and static PNG outputs for downstream web
  integration.

## Inspiration From Existing Open Source Projects

- `pysheds/pysheds`: D8 flow routing, flow accumulation, basin-scale terrain
  reasoning.
- `opengeos/whitebox-python`: terrain and hydrologic GIS toolbox concepts.
- `NOAA-OWP/inundation-mapping`: HAND-like relative elevation and flood
  inundation mapping workflow.
- `pyswmm/pyswmm`: drainage capacity and urban runoff modeling concepts.
- `google/or-tools`: resource allocation and emergency logistics optimization
  pattern.

This code does not vendor or copy those projects. It implements a compact,
course-appropriate model with similar system ideas.

## Quick Start

```powershell
python run_demo.py --scenario extreme --output-dir outputs/demo
```

## 交互式可视化驾驶舱

先生成示例数据，再启动本地可视化服务：

```powershell
python run_demo.py --scenario extreme --output-dir outputs/demo
python serve_dashboard.py --host 0.0.0.0 --port 8765 --output-dir outputs/demo
```

随后在浏览器打开 `http://localhost:8765`。驾驶舱会把仓库输出文件封装成轻量 API，并通过在线 ECharts CDN 呈现交互式热力图、风险排行、资源保障、调度时间线、设施状态、策略评分、路线空间关系、避难安置和指挥行动清单。

Useful alternatives:

```powershell
python run_demo.py --scenario heavy --seed 7 --rainfall-seed 1201
python run_demo.py --scenario typhoon --rows 110 --cols 110 --duration-h 8
python run_demo.py --scenario moderate --no-png
```

## Outputs

The default run writes to `outputs/demo`:

- `summary.json`: top-level scenario, hazard, impact, and allocation metrics.
- `grid_cells.csv`: cell-level DEM, rainfall, depth, hazard, exposure, and loss.
- `risk_zones.csv`: aggregated decision zones ranked by priority.
- `facility_status.csv`: hospitals and pump stations with flood status.
- `depot_status.csv`: available emergency supplies after depot flood impact.
- `resource_allocations.csv`: depot-to-zone allocation plan.
- `unmet_demand.csv`: shortages by resource and risk zone.
- `shelter_plan.csv`: evacuation shelter recommendations.
- `dispatch_orders.csv`: scheduled dispatch tasks with routes and ETA.
- `dispatch_route_segments.csv`: route point geometry for map rendering.
- `dispatch_timeline.csv`: depot/resource dispatch time window summary.
- `decision_matrix.csv`: strategy alternatives and weighted scores.
- `priority_actions.csv`: recommended command actions by response phase.
- `decision_triggers.csv`: active escalation and shortage trigger rules.
- `decision_summary.json`: response level and recommended strategy.
- `decision_brief.md`: human-readable emergency decision report.
- `scenario_arrays.npz`: compressed arrays for partner-side map rendering.
- `scenario_maps.png`: static diagnostic map for model verification.

## Documentation

- `docs/project_report.md`: detailed course project report.
- `docs/model_design.md`: model structure and subsystem design.
- `docs/data_contract.md`: output data contract for Web/map integration.
- `docs/evaluation_and_system_engineering.md`: evaluation system, scoring logic,
  and systems-engineering methods used in the project.

## Suggested Division With A Web Partner

This repository should own:

- model parameters and scenario generation;
- flood and impact algorithms;
- resource allocation logic;
- output data contracts.

The web project can read:

- `summary.json` for dashboard cards;
- `grid_cells.csv` or `scenario_arrays.npz` for map layers;
- `risk_zones.csv` for ranking panels;
- `resource_allocations.csv` and `shelter_plan.csv` for decision-support views.
- `dispatch_orders.csv` and `dispatch_route_segments.csv` for route/task views.
- `decision_summary.json`, `priority_actions.csv`, and `decision_brief.md` for
  command-panel and report views.

## Model Notes

The model is intentionally not a full industrial hydrodynamic solver. It uses a
transparent systems-engineering approach:

1. Build environmental subsystem: terrain, river, drainage, land use.
2. Build hazard subsystem: rainfall, runoff, routing, HAND-like inundation.
3. Build exposure subsystem: people, assets, critical facilities.
4. Build response subsystem: depots, shelters, resource constraints.
5. Build dispatch subsystem: route feasibility, batch tasks, ETA.
6. Build decision subsystem: response level, strategy evaluation, actions.
7. Couple subsystems through standard outputs and scenario metrics.

This gives enough realism for a final course project while staying explainable
and runnable on a normal laptop.
