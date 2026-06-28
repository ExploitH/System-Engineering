from __future__ import annotations

import argparse
from pathlib import Path

from flood_system.pipeline import build_config, run_pipeline


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the flood disaster intelligence demo pipeline.")
    parser.add_argument("--scenario", default="extreme", choices=["moderate", "heavy", "extreme", "typhoon"])
    parser.add_argument("--seed", type=int, default=42, help="Synthetic region seed.")
    parser.add_argument("--rainfall-seed", type=int, default=2026, help="Rainfall storm seed.")
    parser.add_argument("--rows", type=int, default=90)
    parser.add_argument("--cols", type=int, default=90)
    parser.add_argument("--cell-size-m", type=float, default=100.0)
    parser.add_argument("--duration-h", type=float, default=6.0)
    parser.add_argument("--output-dir", default="outputs/demo")
    parser.add_argument("--no-png", action="store_true", help="Skip static PNG map generation.")
    parser.add_argument("--no-npz", action="store_true", help="Skip compressed array output.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = build_config(
        scenario=args.scenario,
        seed=args.seed,
        rainfall_seed=args.rainfall_seed,
        rows=args.rows,
        cols=args.cols,
        cell_size_m=args.cell_size_m,
        duration_h=args.duration_h,
        output_dir=Path(args.output_dir),
        write_png=not args.no_png,
        write_npz=not args.no_npz,
    )
    result = run_pipeline(config)
    summary = result["impact"].summary
    allocation = result["allocation"].summary
    dispatch = result["dispatch"].summary
    decision = result["decision"].summary
    print("Flood disaster intelligence demo completed.")
    print(f"Output directory: {Path(args.output_dir).resolve()}")
    print(f"Scenario: {summary['scenario']} ({summary['duration_h']:.1f} h)")
    print(f"Rainfall mean/max: {summary['rainfall_mean_mm']:.1f}/{summary['rainfall_max_mm']:.1f} mm")
    print(f"Flooded/severe area: {summary['flooded_area_km2']:.2f}/{summary['severe_flooded_area_km2']:.2f} km^2")
    print(f"Affected people: {summary['affected_people']:.0f}")
    print(f"Estimated loss: {summary['estimated_loss_kusd'] / 1000:.2f} million USD")
    print("Resource allocation:")
    for resource, stats in allocation["resources"].items():
        print(
            f"  {resource}: demand={stats['total_demand']:.1f}, "
            f"allocated={stats['total_allocated']:.1f}, unmet={stats['total_unmet']:.1f}"
        )
    print("Dispatch:")
    print(
        f"  orders={dispatch['total_orders']}, scheduled={dispatch['scheduled_orders']}, "
        f"manual_routing={dispatch['manual_routing_orders']}, max_eta_min={dispatch['max_eta_min']}"
    )
    print("Decision analysis:")
    print(f"  response_level={decision['response_level']}")
    print(f"  recommended_strategy={decision['recommended_strategy_label']}")


if __name__ == "__main__":
    main()
