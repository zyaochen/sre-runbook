#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-01: Division of Labor from Ops & DevOps to SRE.

Covers three quantitative models cited in book/01-history.md:
  1. On-call rotation toil lower bound & 50% toil-cap remediation options (§4.3, §4.4).
  2. Error budget release-count gating & dual-tier SLA/SLO buffer (§5.1, §5.4, §7.3).
  3. Linear ops headcount scaling, playbook MTTR improvement & incident timelines (§1.2, §6.2, §10).

Standard library only. Usage:
  python3 calc/01.py
  python3 calc/01.py --selftest
  python3 calc/01.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def toil_rotation_and_cap() -> Dict[str, Any]:
    """Model 1: Rotation toil lower bound (2 weeks/cycle) & 6-person team 50% cap (§4.3, §4.4)."""
    rotation_rows: List[Dict[str, Any]] = []
    for n in (4, 6, 8):
        floor_pct = (2.0 / n) * 100.0
        rotation_rows.append(
            {
                "rotation_size": n,
                "oncall_weeks_per_cycle": 2,
                "toil_floor_pct": round(floor_pct, 2),
            }
        )

    team_size = 6
    hours_per_person = 40.0
    total_hours = team_size * hours_per_person  # 240 h/week
    cap_hours = total_hours * 0.50              # 120 h/week
    ticket_hours = 90.0
    oncall_hours = 2 * 40.0                     # 80 h/week
    baseline_toil_hours = ticket_hours + oncall_hours  # 170 h/week
    baseline_share_pct = (baseline_toil_hours / total_hours) * 100.0
    over_points = baseline_share_pct - 50.0
    over_hours = baseline_toil_hours - cap_hours

    options = [
        ("hand_50h_tickets_to_dev", "把 50 小时工单转回开发", 6, 40.0, 80.0),
        ("hire_to_9", "扩到 9 人（360 小时）", 9, 90.0, 80.0),
        ("single_oncall", "每周只排一人值班", 6, 90.0, 40.0),
        ("hand_45h_and_hire_to_7", "转回 45 小时工单并扩到 7 人", 7, 45.0, 80.0),
    ]
    option_rows: List[Dict[str, Any]] = []
    for key, label, headcount, t_hrs, oc_hrs in options:
        tot = headcount * hours_per_person
        toil = t_hrs + oc_hrs
        share = (toil / tot) * 100.0
        option_rows.append(
            {
                "key": key,
                "label": label,
                "headcount": headcount,
                "total_hours": tot,
                "toil_hours": toil,
                "toil_share_pct": round(share, 2),
                "within_cap": share <= 50.0 + 1e-9,
            }
        )

    return {
        "rotation_rows": rotation_rows,
        "baseline": {
            "team_size": team_size,
            "total_hours": total_hours,
            "cap_hours": cap_hours,
            "ticket_hours": ticket_hours,
            "oncall_hours": oncall_hours,
            "toil_hours": baseline_toil_hours,
            "toil_share_pct": round(baseline_share_pct, 2),
            "over_cap_points": round(over_points, 2),
            "over_cap_hours": round(over_hours, 2),
        },
        "remediation_options": option_rows,
    }


def error_budget_release_decision() -> Dict[str, Any]:
    """Model 2: 30-day error budget deploy count & Dropbox SLA/SLO buffer (§5.1, §5.4, §7.3)."""
    window_minutes = 30 * 24 * 60  # 43,200 min
    slo = 0.999
    monthly_budget_min = (1.0 - slo) * window_minutes  # 43.2 min
    consumed_min = 30.0
    remaining_min = monthly_budget_min - consumed_min  # 13.2 min
    cost_per_deploy_min = 5.0
    max_deploys = int(remaining_min // cost_per_deploy_min)
    leftover_min = remaining_min - max_deploys * cost_per_deploy_min

    # §5.1 risk comparison: 3 min error spike + 5 min triage/rollback = 8 min
    risky_deploy_cost_min = 3.0 + 5.0

    # §7.3 Dropbox contract SLA 99.9% vs internal SLO 99.95%
    dropbox_sla_min = (1.0 - 0.999) * window_minutes
    dropbox_slo_min = (1.0 - 0.9995) * window_minutes
    dropbox_buffer_min = dropbox_sla_min - dropbox_slo_min

    return {
        "window_minutes": window_minutes,
        "slo_pct": slo * 100.0,
        "monthly_budget_min": round(monthly_budget_min, 4),
        "consumed_min": consumed_min,
        "remaining_min": round(remaining_min, 4),
        "cost_per_deploy_min": cost_per_deploy_min,
        "raw_deploy_ratio": round(remaining_min / cost_per_deploy_min, 4),
        "max_deploys": max_deploys,
        "leftover_min": round(leftover_min, 4),
        "risky_deploy_cost_min": risky_deploy_cost_min,
        "dropbox_dual_tier": {
            "contract_sla_pct": 99.9,
            "contract_sla_min": round(dropbox_sla_min, 2),
            "internal_slo_pct": 99.95,
            "internal_slo_min": round(dropbox_slo_min, 2),
            "reaction_buffer_min": round(dropbox_buffer_min, 2),
        },
    }


def ops_scaling_and_incident_baselines() -> Dict[str, Any]:
    """Model 3: Linear ops headcount scaling, playbook MTTR & public incidents (§1.2, §6.2, §10)."""
    # §1.2: 10x scale, 10 -> 100 deploys/day, 5 -> 50 ops staff
    scale_factor = 10
    base_deploys_per_day = 10
    base_ops_headcount = 5

    # §6.2: Playbook improves MTTR by ~3x
    mttr_factor = 3.0
    baseline_mttr_min = 60.0
    playbook_mttr_min = baseline_mttr_min / mttr_factor

    # §10: Public incident duration reconciliation
    crowdstrike_min = (5 * 60 + 27) - (4 * 60 + 9)    # 04:09 -> 05:27 UTC = 78 min
    gcp_total_min = (13 * 60 + 49) - (10 * 60 + 49)   # 10:49 -> 13:49 PDT = 180 min (3h)
    gcp_most_regions_min = (12 * 60 + 48) - (10 * 60 + 49)  # 119 min

    return {
        "linear_scaling": {
            "scale_factor": scale_factor,
            "base_deploys_per_day": base_deploys_per_day,
            "scaled_deploys_per_day": base_deploys_per_day * scale_factor,
            "base_ops_headcount": base_ops_headcount,
            "scaled_ops_headcount": base_ops_headcount * scale_factor,
        },
        "playbook_mttr": {
            "improvement_factor": mttr_factor,
            "example_baseline_min": baseline_mttr_min,
            "example_playbook_min": playbook_mttr_min,
            "max_incidents_per_shift": 2,
        },
        "public_incidents": {
            "knight_capital_2012_min": 45,
            "knight_ignored_emails": 97,
            "crowdstrike_2024_min": crowdstrike_min,
            "crowdstrike_windows_devices_m": 8.5,
            "gcp_2025_total_min": gcp_total_min,
            "gcp_2025_red_button_deployed_min": 40,
            "gcp_2025_most_regions_mitigated_min": gcp_most_regions_min,
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-01",
        "models": {
            "toil_rotation_and_cap": toil_rotation_and_cap(),
            "error_budget_release_decision": error_budget_release_decision(),
            "ops_scaling_and_incident_baselines": ops_scaling_and_incident_baselines(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["toil_rotation_and_cap"]
    rot = {r["rotation_size"]: r["toil_floor_pct"] for r in m1["rotation_rows"]}
    assert abs(rot[4] - 50.0) < 1e-6
    assert abs(rot[6] - 33.33) < 0.01  # book prints 33%
    assert abs(rot[8] - 25.0) < 1e-6

    base = m1["baseline"]
    assert base["total_hours"] == 240.0
    assert base["toil_hours"] == 170.0
    assert abs(base["toil_share_pct"] - 70.83) < 0.01  # book rounds to 70.8%
    assert abs(base["over_cap_hours"] - 50.0) < 1e-6

    opts = {r["key"]: r for r in m1["remediation_options"]}
    assert abs(opts["hand_50h_tickets_to_dev"]["toil_share_pct"] - 50.0) < 1e-6
    assert abs(opts["hire_to_9"]["toil_share_pct"] - 47.22) < 0.01  # book prints 47.2%
    assert abs(opts["single_oncall"]["toil_share_pct"] - 54.17) < 0.01  # book prints 54.2%
    assert abs(opts["hand_45h_and_hire_to_7"]["toil_share_pct"] - 44.64) < 0.01  # book prints 44.6%

    m2 = data["models"]["error_budget_release_decision"]
    assert abs(m2["monthly_budget_min"] - 43.2) < 1e-6
    assert abs(m2["remaining_min"] - 13.2) < 1e-6
    assert abs(m2["raw_deploy_ratio"] - 2.64) < 1e-6
    assert m2["max_deploys"] == 2
    assert abs(m2["leftover_min"] - 3.2) < 1e-6
    assert abs(m2["risky_deploy_cost_min"] - 8.0) < 1e-6
    assert abs(m2["dropbox_dual_tier"]["contract_sla_min"] - 43.2) < 1e-6
    assert abs(m2["dropbox_dual_tier"]["internal_slo_min"] - 21.6) < 1e-6

    m3 = data["models"]["ops_scaling_and_incident_baselines"]
    assert m3["linear_scaling"]["scaled_ops_headcount"] == 50
    assert abs(m3["playbook_mttr"]["example_playbook_min"] - 20.0) < 1e-6
    assert m3["public_incidents"]["crowdstrike_2024_min"] == 78
    assert m3["public_incidents"]["gcp_2025_total_min"] == 180

    print("SELFTEST PASS: SRE-01 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["toil_rotation_and_cap"]
    print("=== Model 1: Rotation Toil Floor & 6-Person Team 50% Cap (§4.3–4.4) ===")
    for r in m1["rotation_rows"]:
        print(f"  N={r['rotation_size']} rotation: 2/{r['rotation_size']} = {r['toil_floor_pct']:.2f}% floor")
    b = m1["baseline"]
    print(
        f"  Baseline (6 SREs, {b['total_hours']:.0f}h): toil={b['toil_hours']:.0f}h "
        f"({b['toil_share_pct']:.2f}%, over by {b['over_cap_points']:.2f}pp = {b['over_cap_hours']:.0f}h/wk)"
    )
    for o in m1["remediation_options"]:
        print(
            f"    - {o['key']:<24} {o['toil_hours']:5.0f}/{o['total_hours']:5.0f}h = "
            f"{o['toil_share_pct']:5.2f}% (within_cap={o['within_cap']})"
        )

    m2 = data["models"]["error_budget_release_decision"]
    print("\n=== Model 2: Error Budget Release Gating (§5.1, §5.4, §7.3) ===")
    print(
        f"  SLO={m2['slo_pct']:.1f}% -> {m2['monthly_budget_min']:.1f}m/mo; "
        f"consumed={m2['consumed_min']:.1f}m -> rem={m2['remaining_min']:.1f}m -> "
        f"{m2['max_deploys']} deploys @ {m2['cost_per_deploy_min']:.0f}m, {m2['leftover_min']:.1f}m left"
    )
    db = m2["dropbox_dual_tier"]
    print(
        f"  Dropbox: SLA {db['contract_sla_pct']}% ({db['contract_sla_min']}m) vs "
        f"internal SLO {db['internal_slo_pct']}% ({db['internal_slo_min']}m), buffer={db['reaction_buffer_min']}m"
    )

    m3 = data["models"]["ops_scaling_and_incident_baselines"]
    print("\n=== Model 3: Linear Scaling, Playbook MTTR & Incident Timelines (§1.2, §6.2, §10) ===")
    ls = m3["linear_scaling"]
    print(
        f"  10x scale: deploys {ls['base_deploys_per_day']}->{ls['scaled_deploys_per_day']}/day, "
        f"ops {ls['base_ops_headcount']}->{ls['scaled_ops_headcount']} FTE"
    )
    inc = m3["public_incidents"]
    print(
        f"  Public incidents: Knight={inc['knight_capital_2012_min']}m (97 emails), "
        f"CrowdStrike={inc['crowdstrike_2024_min']}m (8.5M devices), "
        f"GCP 2025={inc['gcp_2025_total_min']}m (red button {inc['gcp_2025_red_button_deployed_min']}m)"
    )


def main() -> None:
    data = run_all()
    if "--selftest" in sys.argv:
        selftest(data)
        return
    if "--json" in sys.argv:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    print_report(data)


if __name__ == "__main__":
    main()
