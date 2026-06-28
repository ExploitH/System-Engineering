# Model Design

This backend follows a systems-engineering decomposition instead of trying to
be a full industrial hydrodynamic platform.

## Subsystems

1. Environment subsystem
   - Synthetic DEM.
   - D8 flow direction and flow accumulation.
   - HAND-like relative elevation to river cells.
   - Land use, drainage capacity, population, and asset values.

2. Hazard subsystem
   - Multi-center spatial rainfall.
   - Land-use dependent runoff.
   - Drainage-capacity reduction.
   - Routed runoff convergence.
   - Fluvial and pluvial flood-depth estimation.

3. Exposure subsystem
   - Affected population.
   - Asset loss.
   - Facility status.
   - Zone-level risk ranking.

4. Response subsystem
   - Depot capacity after local flood impact.
   - Multi-resource demand estimation.
   - Linear-programming transportation allocation.
   - Shelter assignment.

5. Dispatch subsystem
   - Batch each resource allocation into operational orders.
   - Search flood-aware routes across the synthetic grid.
   - Estimate travel time, ETA, route distance, and route exposure.
   - Produce depot/resource timelines for field command.

6. Decision subsystem
   - Classify emergency response level.
   - Score response strategies with a weighted decision matrix.
   - Generate priority actions, escalation triggers, and a decision brief.

## Why This Is Course-Appropriate

The design borrows the main ideas from mature projects:

- PySheds-style terrain routing.
- WhiteboxTools-style terrain and hydrologic indicators.
- HAND/FIM-style relative floodplain susceptibility.
- SWMM-style urban drainage capacity.
- OR-Tools-style constrained logistics.

At the same time, it avoids fragile dependencies and keeps every algorithm
inspectable in plain Python. This makes the project easier to explain in a
course report and easier to connect to a separate web system.

## Main Assumptions

- The study area is synthetic but internally consistent.
- Rainfall is stochastic and spatially heterogeneous.
- Flood depth is a simplified indicator, not a validated hydraulic result.
- Drainage capacity is represented as an equivalent mm/hour removal capacity.
- Resource allocation uses straight-line distance with a flood penalty, not a
  fully modeled road network.
- Dispatch routing uses a synthetic grid-cost surface rather than a surveyed
  road graph.

## Extension Points

- Replace the synthetic DEM with a real DEM.
- Replace generated land use with a classified raster.
- Replace straight-line transport costs with road-network shortest paths.
- Replace synthetic dispatch routes with OSM or local road-network paths.
- Calibrate runoff coefficients and drainage capacities from local data.
- Export arrays as map tiles for the partner web system.
