#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-16: Chaos Engineering, Game Days & Continuous Verification.

Covers three quantitative models cited in book/16-chaos-drills.md:
  1. Experiment blast radius, 30-day error-budget burn, FIS PERCENT(n) & stop-condition exposure (§3–4).
  2. Monocle criticality scoring, continuous verification cadence & drill coverage horizon (§5, §8, §10).
  3. OSDI 2014 error-handling fault study & Jepsen etcd 3.4.3 correctness findings (§9).

Standard library only. Usage:
  python3 calc/16.py
  python3 calc/16.py --selftest
  python3 calc/16.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def blast_radius_and_stop_conditions() -> Dict[str, Any]:
    """Model 1: Experiment error-budget burn, stop-condition reduction & FIS PERCENT(n) (§3.2–3.3, §4.3)."""
    monthly_budget_min = 30 * 24 * 60 * 0.001  # 43.2 min (99.9% SLO)
    burn_cases = [
        ("1pct_30m", 0.01, 30.0),
        ("1pct_120m", 0.01, 120.0),
        ("5pct_30m", 0.05, 30.0),
        ("100pct_5m", 1.00, 5.0),
    ]
    burn_rows: List[Dict[str, Any]] = []
    for key, share, dur_min in burn_cases:
        equiv_min = share * dur_min
        budget_pct = (equiv_min / monthly_budget_min) * 100.0
        burn_rows.append(
            {
                "key": key,
                "user_share_pct": share * 100.0,
                "duration_min": dur_min,
                "full_equiv_min": round(equiv_min, 3),
                "monthly_budget_pct": round(budget_pct, 2),
            }
        )

    # §4.3 Automatic stop (60s * 3 points = 3 min) vs manual detection (30 min) at 1% users
    auto_stop_min = (60.0 * 3) / 60.0  # 3.0 min
    manual_detect_min = 30.0
    auto_equiv_min = 0.01 * auto_stop_min      # 0.03 min
    manual_equiv_min = 0.01 * manual_detect_min  # 0.30 min

    # §3.2 AWS FIS PERCENT(n) target counts (must select >= 1 resource)
    fis_rows: List[Dict[str, Any]] = []
    for total, pct in ((8, 25), (8, 50), (40, 25), (8, 10)):
        selected = total * (pct / 100.0)
        fis_rows.append(
            {
                "total_targets": total,
                "percent": pct,
                "selected_raw": round(selected, 2),
                "allowed": selected >= 1.0,
            }
        )

    return {
        "monthly_budget_min": round(monthly_budget_min, 2),
        "burn_rows": burn_rows,
        "stop_condition": {
            "auto_stop_min": auto_stop_min,
            "manual_detect_min": manual_detect_min,
            "auto_equiv_min": round(auto_equiv_min, 3),
            "manual_equiv_min": round(manual_equiv_min, 3),
            "auto_budget_pct": round((auto_equiv_min / monthly_budget_min) * 100.0, 3),
            "manual_budget_pct": round((manual_equiv_min / monthly_budget_min) * 100.0, 3),
            "exposure_reduction_x": round(manual_equiv_min / auto_equiv_min, 1),
        },
        "fis_percent_rows": fis_rows,
        "chap_cluster_inferred_hosts": round(2 / 0.01),
    }


def monocle_scoring_and_cadence() -> Dict[str, Any]:
    """Model 2: Monocle criticality priority, Chaos Monkey window, WoM cadence & coverage (§5, §8, §10)."""
    def _traffic_tier(pct: float) -> int:
        if pct < 0.1:
            return 0
        if pct < 1.0:
            return 10
        if pct < 10.0:
            return 100
        return 1000

    # §5.4 Monocle criticality = dep_type * traffic_tier * (1 + retries) * interactions
    deps = [
        ("dep_A_hystrix_30pct", 100, 30.0, 2, 2, 1),
        ("dep_B_rpc_5pct", 1, 5.0, 0, 1, 1),
        ("dep_C_cold_0_05pct", 1, 0.05, 0, 1, 1),
    ]
    monocle_rows: List[Dict[str, Any]] = []
    for name, type_w, traffic_pct, retries, interactions, safety in deps:
        tier = _traffic_tier(traffic_pct)
        crit = type_w * tier * (1 + retries) * interactions
        prio_fail = crit * safety * 3
        prio_lat = crit * safety * 2
        monocle_rows.append(
            {
                "name": name,
                "criticality": crit,
                "priority_failure": prio_fail,
                "priority_latency": prio_lat,
                "eligible": prio_fail > 0,
            }
        )

    # §5.1–5.2 Chaos Monkey window & Chaos Kong annual frequency
    business_hours_per_week = 8 * 5  # 40h / 168h
    week_hours = 24 * 7

    # §8.2–8.3 Playbook 3x MTTR & Wheel of Misfortune cadence (8 engineers, weekly)
    wom_two_players_per_yr = (52 * 2) / 8.0   # 13 times/person/yr
    wom_one_player_per_yr = (52 * 1) / 8.0    # 6.5 times/person/yr

    # §10.3 Coverage horizon: 40 deps @ 4 drills/quarter (16/yr)
    total_deps = 40
    critical_deps = 10
    drills_per_quarter = 4
    full_coverage_years = total_deps / (drills_per_quarter * 4.0)      # 2.5 yr
    critical_coverage_quarters = critical_deps / float(drills_per_quarter)  # 2.5 quarters

    return {
        "monocle_rows": monocle_rows,
        "chaos_monkey": {
            "business_hours_per_week": business_hours_per_week,
            "week_hours": week_hours,
            "active_share_pct": round((business_hours_per_week / week_hours) * 100.0, 2),
            "chaos_kong_per_year": 12,
        },
        "wheel_of_misfortune": {
            "team_size": 8,
            "two_players_sessions_per_yr": wom_two_players_per_yr,
            "one_player_sessions_per_yr": wom_one_player_per_yr,
            "annual_hours_range_two_players": [wom_two_players_per_yr * 0.5, wom_two_players_per_yr * 1.0],
            "playbook_mttr_factor": 3.0,
            "example_60m_to_min": 60.0 / 3.0,
            "example_90m_to_min": 90.0 / 3.0,
        },
        "coverage": {
            "total_deps": total_deps,
            "critical_deps": critical_deps,
            "drills_per_quarter": drills_per_quarter,
            "full_coverage_years": full_coverage_years,
            "critical_coverage_quarters": critical_coverage_quarters,
        },
    }


def error_handling_and_jepsen_findings() -> Dict[str, Any]:
    """Model 3: OSDI 2014 distributed-system failure study & Jepsen etcd 3.4.3 (§9)."""
    total_failures = 198
    catastrophic = 48
    unit_repro = 153
    unit_repro_pct = (unit_repro / total_failures) * 100.0
    single_event_pct = 23.0
    multi_event_pct = 100.0 - single_event_pct

    return {
        "osdi14": {
            "systems_studied": 5,
            "total_failures": total_failures,
            "catastrophic_failures": catastrophic,
            "catastrophic_share_pct": round((catastrophic / total_failures) * 100.0, 2),
            "bad_error_handling_pct": 92.0,
            "simple_test_preventable_pct": 58.0,
            "trivial_error_handling_pct": 35.0,
            "deterministic_pct": 74.0,
            "unit_test_repro_count": unit_repro,
            "unit_test_repro_pct": round(unit_repro_pct, 2),
            "single_event_pct": single_event_pct,
            "multi_event_pct": multi_event_pct,
            "order_sensitive_pct": 88.0,
            "max_nodes_to_reproduce": 3,
            "aspirator_bugs_found": 143,
            "aspirator_systems": 9,
        },
        "jepsen_etcd_343": {
            "lease_ttl_s": 2,
            "concurrent_processes": 5,
            "pause_interval_s": 5,
            "lost_acked_updates_pct": 18.0,
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-16",
        "models": {
            "blast_radius_and_stop_conditions": blast_radius_and_stop_conditions(),
            "monocle_scoring_and_cadence": monocle_scoring_and_cadence(),
            "error_handling_and_jepsen_findings": error_handling_and_jepsen_findings(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["blast_radius_and_stop_conditions"]
    assert m1["monthly_budget_min"] == 43.2
    b_by = {r["key"]: r for r in m1["burn_rows"]}
    assert b_by["1pct_30m"]["full_equiv_min"] == 0.3 and abs(b_by["1pct_30m"]["monthly_budget_pct"] - 0.69) < 0.05
    assert b_by["1pct_120m"]["full_equiv_min"] == 1.2 and abs(b_by["1pct_120m"]["monthly_budget_pct"] - 2.78) < 0.05
    assert b_by["5pct_30m"]["full_equiv_min"] == 1.5 and abs(b_by["5pct_30m"]["monthly_budget_pct"] - 3.47) < 0.05
    assert b_by["100pct_5m"]["full_equiv_min"] == 5.0 and abs(b_by["100pct_5m"]["monthly_budget_pct"] - 11.57) < 0.05
    sc = m1["stop_condition"]
    assert sc["auto_equiv_min"] == 0.03 and sc["manual_equiv_min"] == 0.30
    assert sc["exposure_reduction_x"] == 10.0
    fis = {(r["total_targets"], r["percent"]): r for r in m1["fis_percent_rows"]}
    assert fis[(8, 25)]["selected_raw"] == 2.0 and fis[(8, 25)]["allowed"]
    assert fis[(8, 10)]["selected_raw"] == 0.8 and not fis[(8, 10)]["allowed"]
    assert m1["chap_cluster_inferred_hosts"] == 200

    m2 = data["models"]["monocle_scoring_and_cadence"]
    mc = {r["name"]: r for r in m2["monocle_rows"]}
    assert mc["dep_A_hystrix_30pct"]["criticality"] == 600_000
    assert mc["dep_A_hystrix_30pct"]["priority_failure"] == 1_800_000
    assert mc["dep_A_hystrix_30pct"]["priority_latency"] == 1_200_000
    assert mc["dep_B_rpc_5pct"]["criticality"] == 100 and mc["dep_B_rpc_5pct"]["priority_failure"] == 300
    assert mc["dep_C_cold_0_05pct"]["criticality"] == 0 and not mc["dep_C_cold_0_05pct"]["eligible"]
    assert m2["chaos_monkey"]["active_share_pct"] < 25.0
    assert m2["wheel_of_misfortune"]["two_players_sessions_per_yr"] == 13.0
    assert m2["wheel_of_misfortune"]["one_player_sessions_per_yr"] == 6.5
    assert m2["coverage"]["full_coverage_years"] == 2.5
    assert m2["coverage"]["critical_coverage_quarters"] == 2.5

    m3 = data["models"]["error_handling_and_jepsen_findings"]
    assert abs(m3["osdi14"]["unit_test_repro_pct"] - 77.27) < 0.05  # book prints 77%
    assert m3["osdi14"]["multi_event_pct"] == 77.0
    assert m3["jepsen_etcd_343"]["lost_acked_updates_pct"] == 18.0

    print("SELFTEST PASS: SRE-16 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["blast_radius_and_stop_conditions"]
    print("=== Model 1: Blast Radius, Error Budget & Stop Conditions (§3–4) ===")
    for r in m1["burn_rows"]:
        print(
            f"  {r['key']:<10} -> {r['full_equiv_min']:4.1f}m equiv ({r['monthly_budget_pct']:5.2f}% of 43.2m budget)"
        )
    sc = m1["stop_condition"]
    print(
        f"  Stop condition: auto {sc['auto_stop_min']:.0f}m ({sc['auto_equiv_min']}m) vs "
        f"manual {sc['manual_detect_min']:.0f}m ({sc['manual_equiv_min']}m) -> {sc['exposure_reduction_x']:.0f}x less exposure"
    )

    m2 = data["models"]["monocle_scoring_and_cadence"]
    print("\n=== Model 2: Monocle Scoring, Cadence & Coverage (§5, §8, §10) ===")
    for r in m2["monocle_rows"]:
        print(
            f"  {r['name']:<22} crit={r['criticality']:>7,}, fail_prio={r['priority_failure']:>9,}, "
            f"lat_prio={r['priority_latency']:>9,} (run={r['eligible']})"
        )
    cov = m2["coverage"]
    wom = m2["wheel_of_misfortune"]
    print(
        f"  WoM(8 eng): {wom['two_players_sessions_per_yr']:.0f}/yr (2-player) | "
        f"Coverage: 40 deps={cov['full_coverage_years']}y, top-10={cov['critical_coverage_quarters']} quarters"
    )

    m3 = data["models"]["error_handling_and_jepsen_findings"]
    o = m3["osdi14"]
    print("\n=== Model 3: OSDI 2014 Error-Handling Study & Jepsen etcd 3.4.3 (§9) ===")
    print(
        f"  OSDI14 (198 failures, {o['catastrophic_failures']} catastrophic): "
        f"92% bad error handling, 58% simple-test preventable, "
        f"unit-repro={o['unit_test_repro_count']}/{o['total_failures']} ({o['unit_test_repro_pct']}%)"
    )
    print(f"  Jepsen etcd 3.4.3 locks: ~{m3['jepsen_etcd_343']['lost_acked_updates_pct']:.0f}% acked updates lost")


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
