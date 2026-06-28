from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .allocation import RESOURCE_TYPES
from .models import AllocationResult, DecisionResult, DispatchResult, FloodResult, ImpactResult, RainfallScenario, Region


def analyze_decisions(
    region: Region,
    rainfall: RainfallScenario,
    flood: FloodResult,
    impact: ImpactResult,
    allocation: AllocationResult,
    dispatch: DispatchResult,
) -> DecisionResult:
    indicators = _compute_indicators(region, rainfall, flood, impact, allocation, dispatch)
    response_level = _response_level(indicators)
    decision_matrix = _decision_matrix(indicators)
    recommended = decision_matrix.sort_values("weighted_score", ascending=False).iloc[0].to_dict()
    actions = _priority_actions(indicators, impact, allocation, dispatch, recommended)
    triggers = _trigger_table(indicators)
    summary = {
        "response_level": response_level,
        "recommended_strategy": recommended["strategy"],
        "recommended_strategy_label": recommended["label"],
        "weighted_score": float(recommended["weighted_score"]),
        "key_indicators": indicators,
        "top_action_count": int(len(actions)),
        "trigger_count": int(len(triggers)),
    }
    report = _build_report(region, rainfall, impact, allocation, dispatch, summary, decision_matrix, actions)
    return DecisionResult(
        decision_matrix=decision_matrix,
        priority_actions=actions,
        trigger_table=triggers,
        summary=summary,
        report_markdown=report,
    )


def _compute_indicators(
    region: Region,
    rainfall: RainfallScenario,
    flood: FloodResult,
    impact: ImpactResult,
    allocation: AllocationResult,
    dispatch: DispatchResult,
) -> dict:
    affected = float(impact.summary["affected_people"])
    loss_musd = float(impact.summary["estimated_loss_kusd"]) / 1000.0
    flooded_area = float(impact.summary["flooded_area_km2"])
    severe_area = float(impact.summary["severe_flooded_area_km2"])
    max_depth = float(impact.summary["max_depth_m"])
    mean_rain = float(rainfall.rainfall_mm.mean())
    max_rain = float(rainfall.rainfall_mm.max())
    offline_facilities = int(impact.summary["offline_facilities"])
    limited_facilities = int(impact.summary["limited_facilities"])

    total_unmet = 0.0
    unmet_by_resource = {}
    for resource in RESOURCE_TYPES:
        stats = allocation.summary["resources"][resource]
        unmet_by_resource[resource] = float(stats["total_unmet"])
        total_unmet += float(stats["total_unmet"])

    manual_routes = int(dispatch.summary.get("manual_routing_orders", 0))
    max_eta = dispatch.summary.get("max_eta_min")
    max_eta = float(max_eta) if max_eta is not None and not pd.isna(max_eta) else 0.0
    priority_zone_count = int((impact.zones["priority_score"] >= 0.45).sum()) if not impact.zones.empty else 0

    life_safety = _score(affected, [(100, 35), (500, 65), (1500, 85), (3000, 100)])
    hazard = max(
        _score(flooded_area, [(5, 25), (15, 55), (30, 75), (50, 100)]),
        _score(severe_area, [(0.5, 35), (2.0, 65), (5.0, 85), (10.0, 100)]),
        _score(max_depth, [(0.5, 25), (1.5, 60), (3.0, 85), (4.5, 100)]),
    )
    infrastructure = min(100.0, 18.0 * offline_facilities + 9.0 * limited_facilities + _score(loss_musd, [(10, 25), (50, 55), (150, 80), (300, 100)]))
    logistics_gap = min(100.0, 9.0 * total_unmet + 12.0 * manual_routes + _score(max_eta, [(30, 20), (90, 45), (180, 75), (360, 100)]))
    uncertainty = min(100.0, 0.20 * max_rain + 0.25 * mean_rain + 2.5 * priority_zone_count)

    return {
        "affected_people": affected,
        "estimated_loss_musd": loss_musd,
        "flooded_area_km2": flooded_area,
        "severe_flooded_area_km2": severe_area,
        "max_depth_m": max_depth,
        "mean_rainfall_mm": mean_rain,
        "max_rainfall_mm": max_rain,
        "offline_facilities": offline_facilities,
        "limited_facilities": limited_facilities,
        "total_unmet_resources": total_unmet,
        "unmet_by_resource": unmet_by_resource,
        "manual_routing_orders": manual_routes,
        "max_eta_min": max_eta,
        "priority_zone_count": priority_zone_count,
        "life_safety_score": float(life_safety),
        "hazard_score": float(hazard),
        "infrastructure_score": float(infrastructure),
        "logistics_gap_score": float(logistics_gap),
        "uncertainty_score": float(uncertainty),
    }


def _score(value: float, breakpoints: list[tuple[float, float]]) -> float:
    if value <= 0:
        return 0.0
    previous_x, previous_y = 0.0, 0.0
    for x, y in breakpoints:
        if value <= x:
            span = max(x - previous_x, 1e-9)
            return previous_y + (value - previous_x) / span * (y - previous_y)
        previous_x, previous_y = x, y
    return float(breakpoints[-1][1])


def _response_level(indicators: dict) -> str:
    composite = (
        0.32 * indicators["life_safety_score"]
        + 0.28 * indicators["hazard_score"]
        + 0.20 * indicators["infrastructure_score"]
        + 0.14 * indicators["logistics_gap_score"]
        + 0.06 * indicators["uncertainty_score"]
    )
    if composite >= 80:
        return "Level I - full emergency response"
    if composite >= 60:
        return "Level II - major emergency response"
    if composite >= 38:
        return "Level III - enhanced response"
    return "Level IV - monitoring and targeted response"


def _decision_matrix(indicators: dict) -> pd.DataFrame:
    alternatives = [
        {
            "strategy": "life_safety_first",
            "label": "Life safety first",
            "life_safety": 94,
            "flood_control": 62,
            "logistics_feasibility": 76 - 0.15 * indicators["logistics_gap_score"],
            "economic_protection": 58,
            "speed": 86 - 0.10 * indicators["manual_routing_orders"],
        },
        {
            "strategy": "drainage_stabilization",
            "label": "Drainage stabilization",
            "life_safety": 68,
            "flood_control": 92,
            "logistics_feasibility": 70 - 0.10 * indicators["logistics_gap_score"],
            "economic_protection": 82,
            "speed": 62,
        },
        {
            "strategy": "balanced_response",
            "label": "Balanced response",
            "life_safety": 82,
            "flood_control": 78,
            "logistics_feasibility": 82 - 0.08 * indicators["logistics_gap_score"],
            "economic_protection": 76,
            "speed": 74,
        },
        {
            "strategy": "external_aid_escalation",
            "label": "External aid escalation",
            "life_safety": 76,
            "flood_control": 86,
            "logistics_feasibility": 52 + 0.25 * indicators["total_unmet_resources"],
            "economic_protection": 80,
            "speed": 48,
        },
    ]
    weights = {
        "life_safety": 0.34,
        "flood_control": 0.24,
        "logistics_feasibility": 0.18,
        "economic_protection": 0.14,
        "speed": 0.10,
    }
    rows = []
    for alt in alternatives:
        row = alt.copy()
        row["weighted_score"] = sum(max(0.0, min(100.0, row[k])) * w for k, w in weights.items())
        rows.append(row)
    return pd.DataFrame(rows).sort_values("weighted_score", ascending=False).reset_index(drop=True)


def _priority_actions(
    indicators: dict,
    impact: ImpactResult,
    allocation: AllocationResult,
    dispatch: DispatchResult,
    recommended: dict,
) -> pd.DataFrame:
    actions: list[dict] = []
    serial = 1

    def add(phase: str, owner: str, action_type: str, target: str, rationale: str, trigger: str) -> None:
        nonlocal serial
        actions.append(
            {
                "action_id": f"A{serial:03d}",
                "phase": phase,
                "owner": owner,
                "action_type": action_type,
                "target": target,
                "rationale": rationale,
                "trigger": trigger,
                "strategy": recommended["strategy"],
                "status": "recommended",
            }
        )
        serial += 1

    add(
        "0-1h",
        "Emergency command",
        "activate_response",
        "Incident command post",
        f"Recommended strategy is {recommended['label']} with response level driven by hazard and logistics indicators.",
        "Pipeline run completed",
    )

    top_zones = impact.zones.head(5)
    for _, zone in top_zones.iterrows():
        add(
            "0-2h",
            "Field operations",
            "zone_intervention",
            str(zone["zone_id"]),
            f"Priority score {float(zone['priority_score']):.2f}, affected people {float(zone['affected_people']):.0f}, max depth {float(zone['max_depth_m']):.2f} m.",
            "Top risk zone",
        )

    if not dispatch.orders.empty:
        critical_orders = dispatch.orders.sort_values(["priority_score", "eta_min"], ascending=[False, True]).head(5)
        for _, order in critical_orders.iterrows():
            add(
                "0-3h",
                "Logistics group",
                "dispatch_order",
                str(order["order_id"]),
                f"Send {float(order['quantity']):.1f} {order['resource']} from {order['depot_id']} to zone {order['zone_id']}; ETA {float(order['eta_min']):.1f} min if routed.",
                "Scheduled dispatch order",
            )

    for resource, unmet in indicators["unmet_by_resource"].items():
        if unmet > 0:
            add(
                "0-4h",
                "Resource coordination",
                "request_external_support",
                resource,
                f"Unmet demand remains {unmet:.1f}; request mutual aid or re-stage reserves.",
                "Resource shortage",
            )

    if indicators["manual_routing_orders"] > 0:
        add(
            "0-2h",
            "Traffic and reconnaissance",
            "route_recon",
            "Blocked dispatch routes",
            f"{indicators['manual_routing_orders']} orders need manual routing due to flood-depth blockage.",
            "Route blockage",
        )

    if allocation.shelter_plan.empty:
        add(
            "0-6h",
            "Evacuation group",
            "shelter_check",
            "All shelters",
            "No shelter plan was generated; verify shelter capacities and safe access.",
            "Shelter plan missing",
        )
    else:
        evac_people = float(allocation.shelter_plan["evacuation_people"].sum())
        add(
            "0-6h",
            "Evacuation group",
            "shelter_activation",
            "Assigned shelters",
            f"Open assigned shelters for approximately {evac_people:.0f} evacuees and monitor remaining capacity.",
            "Shelter assignment generated",
        )

    return pd.DataFrame(actions)


def _trigger_table(indicators: dict) -> pd.DataFrame:
    rows = [
        {
            "trigger": "Life safety escalation",
            "condition": "Affected people > 500 or max depth > 2.0 m",
            "current_value": f"{indicators['affected_people']:.0f} people, {indicators['max_depth_m']:.2f} m",
            "recommendation": "Prioritize rescue teams and shelter activation.",
            "active": bool(indicators["affected_people"] > 500 or indicators["max_depth_m"] > 2.0),
        },
        {
            "trigger": "Drainage shortage",
            "condition": "Unmet pump demand > 0",
            "current_value": f"{indicators['unmet_by_resource'].get('pump', 0.0):.1f}",
            "recommendation": "Request additional mobile pumps and protect pump stations.",
            "active": bool(indicators["unmet_by_resource"].get("pump", 0.0) > 0),
        },
        {
            "trigger": "Logistics blockage",
            "condition": "Manual routing orders > 0",
            "current_value": f"{indicators['manual_routing_orders']}",
            "recommendation": "Send road reconnaissance and update route costs.",
            "active": bool(indicators["manual_routing_orders"] > 0),
        },
        {
            "trigger": "Critical infrastructure impact",
            "condition": "Offline or limited facilities > 0",
            "current_value": f"{indicators['offline_facilities']} offline, {indicators['limited_facilities']} limited",
            "recommendation": "Inspect hospitals, pump stations, power supply, and backup access.",
            "active": bool(indicators["offline_facilities"] + indicators["limited_facilities"] > 0),
        },
    ]
    return pd.DataFrame(rows)


def _build_report(
    region: Region,
    rainfall: RainfallScenario,
    impact: ImpactResult,
    allocation: AllocationResult,
    dispatch: DispatchResult,
    summary: dict,
    decision_matrix: pd.DataFrame,
    actions: pd.DataFrame,
) -> str:
    top_strategy = summary["recommended_strategy_label"]
    resources = allocation.summary["resources"]
    top_zones = impact.zones.head(3)

    lines = [
        "# Flood Emergency Decision Brief",
        "",
        f"Region: {region.name}",
        f"Scenario: {rainfall.scenario}, duration {rainfall.duration_h:.1f} h",
        f"Response level: {summary['response_level']}",
        f"Recommended strategy: {top_strategy}",
        "",
        "## Situation",
        "",
        f"- Flooded area: {impact.summary['flooded_area_km2']:.2f} km^2",
        f"- Severe flooded area: {impact.summary['severe_flooded_area_km2']:.2f} km^2",
        f"- Affected people: {impact.summary['affected_people']:.0f}",
        f"- Estimated asset loss: {impact.summary['estimated_loss_kusd'] / 1000:.2f} million USD",
        f"- Max flood depth: {impact.summary['max_depth_m']:.2f} m",
        "",
        "## Priority Zones",
        "",
    ]
    for _, zone in top_zones.iterrows():
        lines.append(
            f"- Zone {zone['zone_id']}: risk {zone['risk_level']}, affected {float(zone['affected_people']):.0f}, max depth {float(zone['max_depth_m']):.2f} m"
        )

    lines.extend(["", "## Resource Status", ""])
    for resource, stats in resources.items():
        lines.append(
            f"- {resource}: demand {stats['total_demand']:.1f}, allocated {stats['total_allocated']:.1f}, unmet {stats['total_unmet']:.1f}"
        )

    lines.extend(
        [
            "",
            "## Dispatch Status",
            "",
            f"- Total dispatch orders: {dispatch.summary['total_orders']}",
            f"- Scheduled orders: {dispatch.summary['scheduled_orders']}",
            f"- Manual routing orders: {dispatch.summary['manual_routing_orders']}",
            f"- Max ETA: {dispatch.summary['max_eta_min'] if dispatch.summary['max_eta_min'] is not None else 'N/A'} min",
            "",
            "## Decision Matrix",
            "",
        ]
    )
    for _, row in decision_matrix.iterrows():
        lines.append(f"- {row['label']}: score {float(row['weighted_score']):.1f}")

    lines.extend(["", "## Immediate Actions", ""])
    for _, action in actions.head(10).iterrows():
        lines.append(f"- [{action['phase']}] {action['owner']} - {action['action_type']} - {action['target']}")

    return "\n".join(lines) + "\n"

