#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-08: Blameless Postmortems, Action-Item Closure & Empirical Studies.

Covers three quantitative models cited in book/08-postmortem.md:
  1. Action-item backlog linear growth under sub-100% closure & 12-month clearance rate (§8).
  2. Empirical distributions: Yuan et al. (OSDI'14), Google triggers & Microsoft Teams (SoCC'22) (§5.2, §10–11).
  3. Postmortem trigger budget threshold & public incident duration reconciliation (§1.3, §2.1, §10).

Standard library only. Usage:
  python3 calc/08.py
  python3 calc/08.py --selftest
  python3 calc/08.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def action_item_backlog() -> Dict[str, Any]:
    """Model 1: Monthly action-item backlog dynamics (40 opened, 30 closed -> +10/mo, §8)."""
    opened_per_mo = 10 * 4  # 40
    closed_per_mo = 30
    closure_rate_pct = (closed_per_mo / opened_per_mo) * 100.0
    net_per_mo = opened_per_mo - closed_per_mo

    milestones: List[Dict[str, int]] = []
    for m in (1, 2, 3, 6, 9, 12):
        milestones.append({"month": m, "backlog": net_per_mo * m})

    backlog_12m = net_per_mo * 12
    monthly_close_to_clear_12m = opened_per_mo + backlog_12m / 12.0
    clearance_rate_pct = (monthly_close_to_clear_12m / opened_per_mo) * 100.0

    return {
        "opened_per_mo": opened_per_mo,
        "closed_per_mo": closed_per_mo,
        "closure_rate_pct": round(closure_rate_pct, 1),
        "net_per_mo": net_per_mo,
        "milestones": milestones,
        "backlog_at_12m": backlog_12m,
        "monthly_close_to_clear_in_12m": round(monthly_close_to_clear_12m, 1),
        "required_clearance_rate_pct": round(clearance_rate_pct, 1),
    }


def empirical_failure_distributions() -> Dict[str, Any]:
    """Model 2: Yuan et al. OSDI'14, Google 2010–2017 triggers & Teams SoCC'22 (§5.2, §10–11)."""
    # Yuan et al. OSDI 2014
    yuan_event_dist = {"1_event": 23, "2_events": 50, "3_events": 17, "4_events": 5, "gt4_events": 5}
    yuan_multi_event_pct = sum(v for k, v in yuan_event_dist.items() if k != "1_event")
    yuan_unit_repro_pct = (153.0 / 198.0) * 100.0
    yuan_trivial_err_handling_pct = 25 + 8 + 2  # 35%
    yuan_preventable_simple_pct = yuan_trivial_err_handling_pct + 23  # 58%

    # Google 2010–2017 triggers
    google_change_triggers_pct = 37 + 31  # 68%

    # Microsoft Teams SoCC 2022 (152 SEV 0–2 incidents)
    teams_code_config_count = round(152 * 0.40)  # ~61
    teams_non_code_mitigation_pct = 22.4 + 21.1 + 15.8 + 11.8 + 7.9  # 79.0%
    teams_rollback_plus_infra_pct = 22.4 + 21.1  # 43.5%
    teams_detect_problem_pct = 100.0 - 52.0      # 48.0%
    teams_mitigate_problem_pct = 100.0 - 27.6    # 72.4%

    return {
        "yuan_osdi14": {
            "event_dist_pct": yuan_event_dist,
            "multi_event_pct": yuan_multi_event_pct,
            "unit_test_reproducible_pct": round(yuan_unit_repro_pct, 2),
            "trivial_error_handling_pct": yuan_trivial_err_handling_pct,
            "preventable_with_simple_tests_pct": yuan_preventable_simple_pct,
        },
        "google_2010_2017_change_triggers_pct": google_change_triggers_pct,
        "teams_socc22": {
            "total_incidents": 152,
            "code_or_config_count": teams_code_config_count,
            "non_code_config_mitigation_pct": round(teams_non_code_mitigation_pct, 1),
            "rollback_plus_infra_pct": round(teams_rollback_plus_infra_pct, 1),
            "detection_problem_pct": round(teams_detect_problem_pct, 1),
            "mitigation_problem_pct": round(teams_mitigate_problem_pct, 1),
        },
    }


def trigger_and_case_timelines() -> Dict[str, Any]:
    """Model 3: Postmortem trigger threshold & public case durations (§1.3, §2.1, §10.1–10.4)."""
    budget_999_min = 43.2
    trigger_5pct_min = budget_999_min * 0.05  # 2.16 min

    # §1.3 Google satellite recovery: 36h + 12h = 48h
    google_sat_total_h = 36 + 12

    # §10.1 AWS S3 2017: 09:37 -> 13:18 index, 13:54 placement
    s3_index_min = (13 * 60 + 18) - (9 * 60 + 37)      # 221 min
    s3_placement_gap_min = (13 * 60 + 54) - (13 * 60 + 18)  # 36 min
    s3_total_min = (13 * 60 + 54) - (9 * 60 + 37)      # 257 min = 4h17m

    # §10.2 GitHub 2018: 43s -> 24h11m
    gh_degraded_s = 24 * 3600 + 11 * 60
    gh_amp = gh_degraded_s / 43.0

    # §10.4 Atlassian 2022: 07:38–08:01 = 23 min, 883 sites / 775 customers
    atlassian_del_min = (8 * 60 + 1) - (7 * 60 + 38)

    return {
        "trigger_5pct_of_999_min": round(trigger_5pct_min, 2),
        "google_satellite_rebuild_h": google_sat_total_h,
        "aws_s3_2017": {
            "index_recover_min": s3_index_min,
            "placement_extra_min": s3_placement_gap_min,
            "total_min": s3_total_min,
        },
        "github_2018_amp": round(gh_amp, 2),
        "atlassian_2022": {
            "deletion_window_min": atlassian_del_min,
            "sites_deleted": 883,
            "customers_impacted": 775,
            "sites_per_customer": round(883.0 / 775.0, 2),
            "max_outage_days": 14,
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-08",
        "models": {
            "action_item_backlog": action_item_backlog(),
            "empirical_failure_distributions": empirical_failure_distributions(),
            "trigger_and_case_timelines": trigger_and_case_timelines(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["action_item_backlog"]
    assert m1["closure_rate_pct"] == 75.0
    assert m1["backlog_at_12m"] == 120
    assert m1["monthly_close_to_clear_in_12m"] == 50.0
    assert m1["required_clearance_rate_pct"] == 125.0

    m2 = data["models"]["empirical_failure_distributions"]
    y = m2["yuan_osdi14"]
    assert y["multi_event_pct"] == 77
    assert abs(y["unit_test_reproducible_pct"] - 77.27) < 0.05  # book rounds 77%
    assert y["trivial_error_handling_pct"] == 35 and y["preventable_with_simple_tests_pct"] == 58
    assert m2["google_2010_2017_change_triggers_pct"] == 68
    t = m2["teams_socc22"]
    assert t["code_or_config_count"] == 61
    assert abs(t["non_code_config_mitigation_pct"] - 79.0) < 0.1  # book says 近 80%
    assert abs(t["rollback_plus_infra_pct"] - 43.5) < 0.1
    assert abs(t["detection_problem_pct"] - 48.0) < 0.1
    assert abs(t["mitigation_problem_pct"] - 72.4) < 0.1  # book rounds ~72%

    m3 = data["models"]["trigger_and_case_timelines"]
    assert abs(m3["trigger_5pct_of_999_min"] - 2.16) < 1e-6
    assert m3["google_satellite_rebuild_h"] == 48
    assert m3["aws_s3_2017"]["total_min"] == 257 and m3["aws_s3_2017"]["placement_extra_min"] == 36
    assert abs(m3["github_2018_amp"] - 2024.65) < 0.1
    assert m3["atlassian_2022"]["deletion_window_min"] == 23

    print("SELFTEST PASS: SRE-08 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["action_item_backlog"]
    print("=== Model 1: Action-Item Backlog Linear Growth (§8) ===")
    print(
        f"  Open={m1['opened_per_mo']}/mo, Close={m1['closed_per_mo']}/mo ({m1['closure_rate_pct']:.0f}%) -> "
        f"+{m1['net_per_mo']}/mo -> 12m backlog={m1['backlog_at_12m']}; "
        f"to clear in 12m needs {m1['monthly_close_to_clear_in_12m']:.0f}/mo ({m1['required_clearance_rate_pct']:.0f}%)"
    )

    m2 = data["models"]["empirical_failure_distributions"]
    y, t = m2["yuan_osdi14"], m2["teams_socc22"]
    print("\n=== Model 2: Empirical Failure & Mitigation Distributions (§5.2, §10–11) ===")
    print(
        f"  Yuan OSDI'14: multi-event={y['multi_event_pct']}%, unit-repro={y['unit_test_reproducible_pct']}%, "
        f"simple-test preventable={y['preventable_with_simple_tests_pct']}%"
    )
    print(
        f"  Google change triggers={m2['google_2010_2017_change_triggers_pct']}% | "
        f"Teams non-code mitigation={t['non_code_config_mitigation_pct']}% (rollback+infra={t['rollback_plus_infra_pct']}%)"
    )

    m3 = data["models"]["trigger_and_case_timelines"]
    print("\n=== Model 3: Trigger Threshold & Public Case Timelines (§1.3, §2.1, §10) ===")
    print(
        f"  5% of 99.9% budget={m3['trigger_5pct_of_999_min']}m | "
        f"AWS S3 2017={m3['aws_s3_2017']['total_min']}m (4h17m) | "
        f"GitHub 2018={m3['github_2018_amp']:.1f}x | Atlassian 2022={m3['atlassian_2022']['deletion_window_min']}m delete"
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
