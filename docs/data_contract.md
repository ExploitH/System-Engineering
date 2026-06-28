# Data Contract For Web/Map Integration

The modeling backend writes all standard outputs to the configured output
directory, defaulting to `outputs/demo`.

## summary.json

Top-level dashboard metrics.

Important fields:

- `rainfall.mean_mm`, `rainfall.max_mm`, `rainfall.duration_h`
- `flood.flooded_cells`, `flood.severe_cells`, `flood.max_depth_m`
- `impact.flooded_area_km2`, `impact.affected_people`,
  `impact.estimated_loss_kusd`
- `impact.top_priority_zones`
- `allocation.resources`
- `storm_cells`

Recommended web usage:

- dashboard cards;
- scenario overview;
- high-priority zone list;
- resource shortage summary.

## grid_cells.csv

One row per grid cell. This is the main map layer table.

Key columns:

- `row`, `col`, `x_m`, `y_m`
- `elevation_m`, `slope`, `hand_m`, `river_distance_m`
- `land_use_code`, `land_use`
- `rainfall_mm`
- `depth_m`
- `hazard_index`
- `hazard_class`
- `population`
- `affected_people`
- `estimated_loss_kusd`
- `local_excess_mm`
- `routed_excess_mm`

Recommended web usage:

- raster-like map rendering;
- rainfall layer;
- flood depth layer;
- hazard layer;
- exposure/loss layer.

## scenario_arrays.npz

Compressed NumPy arrays for faster map rendering.

Arrays:

- `dem`
- `land_use`
- `rainfall_mm`
- `depth_m`
- `hazard_index`
- `hazard_class`
- `hand_m`
- `flow_accumulation`
- `river_mask`

Recommended web usage:

- convert arrays to tiles or image overlays;
- avoid loading large CSV files for dense map views.

## risk_zones.csv

Aggregated decision zones.

Key columns:

- `zone_id`
- `x_m`, `y_m`
- `mean_rainfall_mm`
- `max_depth_m`, `mean_depth_m`
- `flooded_cells`, `severe_cells`
- `population`, `affected_people`
- `estimated_loss_kusd`
- `priority_score`
- `risk_level`

Recommended web usage:

- ranked side panel;
- zone polygon/grid overlay;
- click-to-detail summary.

## facility_status.csv

Critical facility status.

Key columns:

- `facility_id`
- `type`
- `x_m`, `y_m`
- `capacity`
- `depth_m`
- `hazard_index`
- `status`

Possible statuses:

- `normal`
- `watch`
- `limited`
- `offline`

## depot_status.csv

Emergency resource depot status after flood impact.

Key columns:

- `depot_id`
- `x_m`, `y_m`
- original resource columns: `rescue_team`, `relief_pack`, `pump`
- available resource columns: `available_rescue_team`,
  `available_relief_pack`, `available_pump`
- `depth_m`
- `status`

## resource_allocations.csv

Optimization result from depots to priority zones.

Key columns:

- `resource`
- `depot_id`
- `depot_status`
- `zone_id`
- `risk_level`
- `quantity`
- `distance_km`
- `priority_score`

## dispatch_orders.csv

Operational task list generated from the allocation plan.

Key columns:

- `order_id`
- `batch_no`, `batch_total`
- `resource`
- `mission_type`
- `depot_id`, `depot_status`
- `zone_id`, `risk_level`
- `priority_score`
- `quantity`
- `departure_min`
- `eta_min`
- `travel_time_min`
- `route_distance_km`
- `route_max_depth_m`
- `route_mean_hazard`
- `status`
- `routing_status`
- `decision_note`

Recommended web usage:

- dispatch task table;
- command queue;
- color-coded status and ETA cards.

## dispatch_route_segments.csv

Route point geometry for each dispatch order.

Key columns:

- `order_id`
- `seq`
- `row`, `col`
- `x_m`, `y_m`
- `depth_m`
- `hazard_index`

Recommended web usage:

- render routes on map;
- route exposure tooltips;
- compare planned dispatch paths with flood depth.

## dispatch_timeline.csv

Depot-level dispatch schedule summary.

Key columns:

- `depot_id`
- `resource`
- `orders`
- `total_quantity`
- `first_departure_min`
- `last_eta_min`
- `total_route_km`
- `blocked_orders`

## unmet_demand.csv

Resource shortages after optimization.

Key columns:

- `resource`
- `zone_id`
- `risk_level`
- `priority_score`
- `unmet_quantity`

## shelter_plan.csv

Evacuation shelter assignment suggestions.

Key columns:

- `zone_id`
- `shelter_id`
- `evacuation_people`
- `distance_km`
- `zone_priority_score`
- `shelter_status`
- `available_capacity_people`

## decision_matrix.csv

Strategy alternatives and weighted scores.

Key columns:

- `strategy`
- `label`
- `life_safety`
- `flood_control`
- `logistics_feasibility`
- `economic_protection`
- `speed`
- `weighted_score`

## priority_actions.csv

Recommended action list for emergency command.

Key columns:

- `action_id`
- `phase`
- `owner`
- `action_type`
- `target`
- `rationale`
- `trigger`
- `strategy`
- `status`

## decision_triggers.csv

Escalation and shortage trigger state.

Key columns:

- `trigger`
- `condition`
- `current_value`
- `recommendation`
- `active`

## decision_summary.json

Machine-readable decision summary.

Important fields:

- `response_level`
- `recommended_strategy`
- `recommended_strategy_label`
- `weighted_score`
- `key_indicators`
- `top_action_count`
- `trigger_count`

## decision_brief.md

Human-readable emergency decision brief. This file is suitable for course
reports, command-center panels, or quick export to a document.
