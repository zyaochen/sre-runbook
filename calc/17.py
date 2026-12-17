#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-17: Reliability Metrics (Caliber, Windows, Granularity & MTTR).

Covers three quantitative models cited in book/17-reliability-metrics.md:
  1. Caliber & window distortions: heavy-vs-light user bias, worst-window MCR & synthetic probe (§2–5).
  2. Aggregation & granularity pitfalls: latency ratio sum, regional dilution & error budget (§6–7, §10–11).
  3. MTTR statistical noise: two-group normal-approximation CI & insensitivity to incident count (§9).

Standard library only. Usage:
  python3 calc/17.py
  python3 calc/17.py --selftest
  python3 calc/17.py --json
"""

from __future__ import annotations

import json
import math
import sys
from statistics import NormalDist
from typing import Any, Dict, List


def caliber_window_and_probe() -> Dict[str, Any]:
    """Model 1: Request vs user bias, 4-hour outage worst-window scan & probe detection (§2.2, §3.1, §5.2)."""
    # §2.2 10 heavy users (1,000 req/d each) + 1,000 light users (10 req/d each)
    total_reqs = 10 * 1_000 + 1_000 * 10  # 20,000
    total_users = 10 + 1_000              # 1,010
    fault_a_failed_reqs = 200 * 10        # 2,000
    fault_b_failed_reqs = 1 * 1_000       # 1,000
    fault_a = {
        "failed_reqs": fault_a_failed_reqs,
        "req_avail_pct": round((1.0 - fault_a_failed_reqs / total_reqs) * 100.0, 2),
        "unaffected_users_pct": round(((total_users - 200) / total_users) * 100.0, 2),
    }
    fault_b = {
        "failed_reqs": fault_b_failed_reqs,
        "req_avail_pct": round((1.0 - fault_b_failed_reqs / total_reqs) * 100.0, 2),
        "unaffected_users_pct": round(((total_users - 1) / total_users) * 100.0, 2),
    }

    # §3.1 4-hour (240 min) outage scanned across window lengths in a 30-day month
    outage_min = 240.0
    window_rows: List[Dict[str, Any]] = []
    for label, win_min in (
        ("1h", 60.0),
        ("4h", 240.0),
        ("1d", 1_440.0),
        ("7d", 10_080.0),
        ("30d", 43_200.0),
    ):
        down_in_win = min(outage_min, win_min)
        avail = (1.0 - down_in_win / win_min) * 100.0
        window_rows.append(
            {
                "window": label,
                "window_min": win_min,
                "worst_avail_pct": round(avail, 2),
            }
        )

    # §5.2 Synthetic probe period T=60s: 30s outage (1 vs 3 probes >=2 fail) & 90s outage
    p_single_30 = 30.0 / 60.0
    p_3of2_30 = 3.0 * (p_single_30 ** 2) * (1.0 - p_single_30) + (p_single_30 ** 3)
    p_single_90 = min(1.0, 90.0 / 60.0)

    return {
        "user_vs_request": {
            "total_reqs": total_reqs,
            "total_users": total_users,
            "fault_a_200_light": fault_a,
            "fault_b_1_heavy": fault_b,
            "affected_user_ratio_a_to_b": 200.0,
        },
        "worst_window_rows": window_rows,
        "synthetic_probe_60s": {
            "outage_30s_1probe_pct": round(p_single_30 * 100.0, 2),
            "outage_30s_3probes_2fail_pct": round(p_3of2_30 * 100.0, 2),
            "outage_90s_1probe_pct": round(p_single_90 * 100.0, 2),
        },
    }


def aggregation_granularity_and_budget() -> Dict[str, Any]:
    """Model 2: Latency ratio sum, regional dilution & 4-week error-budget policy (§6.3, §7.2, §10–11)."""
    # §6.3 Latency threshold ratio (300ms): A=995/1000, B=80/100
    proper_ratio_pct = ((995 + 80) / (1_000 + 100)) * 100.0
    naive_avg_pct = ((995 / 1_000) + (80 / 100)) / 2.0 * 100.0

    # §7.2 & §11.2 Two regions under 99.9% SLO (0.1% budget)
    slo_budget = 0.001
    reg_a_req, reg_a_err = 9_000_000, 900
    reg_b_req, reg_b_err = 1_000_000, 5_000
    glob_req = reg_a_req + reg_b_req
    glob_err = reg_a_err + reg_b_err
    reg_a_avail = (1.0 - reg_a_err / reg_a_req) * 100.0
    reg_b_avail = (1.0 - reg_b_err / reg_b_req) * 100.0
    glob_avail = (1.0 - glob_err / glob_req) * 100.0

    # §10.1–10.2 Workbook examples
    wb_reqs = 3_000_000
    wb_budget_errs = round(wb_reqs * slo_budget)
    wb_postmortem_20pct = round(wb_budget_errs * 0.20)
    api_total = 3_663_253
    api_good = 3_557_865
    api_failed = api_total - api_good
    api_avail_pct = (api_good / api_total) * 100.0

    return {
        "latency_ratio": {
            "proper_sum_pct": round(proper_ratio_pct, 2),
            "wrong_mean_pct": round(naive_avg_pct, 2),
        },
        "regional_dilution": {
            "region_a_avail_pct": round(reg_a_avail, 3),
            "region_a_budget_burn_pct": round((reg_a_err / reg_a_req) / slo_budget * 100.0, 1),
            "region_b_avail_pct": round(reg_b_avail, 3),
            "region_b_budget_burn_pct": round((reg_b_err / reg_b_req) / slo_budget * 100.0, 1),
            "global_avail_pct": round(glob_avail, 3),
            "global_budget_burn_pct": round((glob_err / glob_req) / slo_budget * 100.0, 1),
        },
        "workbook_budget": {
            "budget_errors_at_3m": wb_budget_errs,
            "postmortem_20pct_errors": wb_postmortem_20pct,
            "api_failed_reqs": api_failed,
            "api_avail_pct": round(api_avail_pct, 3),
        },
    }


def mttr_statistical_noise() -> Dict[str, Any]:
    """Model 3: Davidovič Org A normal-approx 90% CI half-width & count insensitivity (§9.1–9.4)."""
    mean_min = 146.0  # 2h 26m
    std_min = 316.0   # 5h 16m
    cv = std_min / mean_min
    target_10pct_min = mean_min * 0.10  # 14.6 min
    z_90 = NormalDist().inv_cdf(0.95)   # ~1.64485

    ci_rows: List[Dict[str, Any]] = []
    for n in (100, 173, 1_000):
        diff_std = std_min * math.sqrt(2.0 / n)
        half_width = z_90 * diff_std
        ci_rows.append(
            {
                "n_per_group": n,
                "diff_std_min": round(diff_std, 1),
                "ci90_half_width_min": round(half_width, 1),
                "half_width_over_target_x": round(half_width / target_10pct_min, 2),
                "detectable_10pct": half_width < target_10pct_min,
            }
        )

    # §9.4 Incident count doubling leaves MTTR unchanged
    hours_100 = (100 * mean_min) / 60.0
    hours_200 = (200 * mean_min) / 60.0

    return {
        "org_a_mean_min": mean_min,
        "org_a_std_min": std_min,
        "org_a_cv": round(cv, 2),
        "target_10pct_min": target_10pct_min,
        "ci_rows": ci_rows,
        "count_doubling": {
            "total_hours_100_incidents": round(hours_100, 1),
            "total_hours_200_incidents": round(hours_200, 1),
            "mttr_both_min": mean_min,
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-17",
        "models": {
            "caliber_window_and_probe": caliber_window_and_probe(),
            "aggregation_granularity_and_budget": aggregation_granularity_and_budget(),
            "mttr_statistical_noise": mttr_statistical_noise(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["caliber_window_and_probe"]
    uv = m1["user_vs_request"]
    assert uv["fault_a_200_light"]["req_avail_pct"] == 90.0
    assert abs(uv["fault_a_200_light"]["unaffected_users_pct"] - 80.20) < 0.02
    assert uv["fault_b_1_heavy"]["req_avail_pct"] == 95.0
    assert abs(uv["fault_b_1_heavy"]["unaffected_users_pct"] - 99.90) < 0.02
    w_by = {r["window"]: r["worst_avail_pct"] for r in m1["worst_window_rows"]}
    assert w_by["1h"] == 0.0 and w_by["4h"] == 0.0
    assert w_by["1d"] == 83.33 and w_by["7d"] == 97.62 and w_by["30d"] == 99.44
    sp = m1["synthetic_probe_60s"]
    assert sp["outage_30s_1probe_pct"] == 50.0 and sp["outage_30s_3probes_2fail_pct"] == 50.0
    assert sp["outage_90s_1probe_pct"] == 100.0

    m2 = data["models"]["aggregation_granularity_and_budget"]
    assert m2["latency_ratio"]["proper_sum_pct"] == 97.73
    assert m2["latency_ratio"]["wrong_mean_pct"] == 89.75
    rd = m2["regional_dilution"]
    assert rd["global_avail_pct"] == 99.941
    assert rd["region_a_budget_burn_pct"] == 10.0
    assert rd["region_b_budget_burn_pct"] == 500.0
    assert rd["global_budget_burn_pct"] == 59.0
    wb = m2["workbook_budget"]
    assert wb["budget_errors_at_3m"] == 3000 and wb["postmortem_20pct_errors"] == 600
    assert wb["api_failed_reqs"] == 105388 and wb["api_avail_pct"] == 97.123

    m3 = data["models"]["mttr_statistical_noise"]
    assert m3["org_a_cv"] == 2.16
    ci = {r["n_per_group"]: r for r in m3["ci_rows"]}
    assert ci[100]["diff_std_min"] == 44.7 and ci[100]["ci90_half_width_min"] == 73.5
    assert ci[173]["diff_std_min"] == 34.0 and ci[173]["ci90_half_width_min"] == 55.9
    assert ci[1000]["diff_std_min"] == 14.1 and ci[1000]["ci90_half_width_min"] == 23.2
    assert not any(r["detectable_10pct"] for r in m3["ci_rows"])
    assert m3["count_doubling"]["total_hours_100_incidents"] == 243.3
    assert m3["count_doubling"]["total_hours_200_incidents"] == 486.7

    print("SELFTEST PASS: SRE-17 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["caliber_window_and_probe"]
    print("=== Model 1: Caliber, Worst-Window & Synthetic Probe (§2.2, §3.1, §5.2) ===")
    uv = m1["user_vs_request"]
    print(
        f"  Fault A (200 light): req={uv['fault_a_200_light']['req_avail_pct']}%, "
        f"user={uv['fault_a_200_light']['unaffected_users_pct']}% | "
        f"Fault B (1 heavy): req={uv['fault_b_1_heavy']['req_avail_pct']}%, "
        f"user={uv['fault_b_1_heavy']['unaffected_users_pct']}%"
    )
    print(
        "  4h outage worst windows: "
        + ", ".join(f"{r['window']}={r['worst_avail_pct']}%" for r in m1["worst_window_rows"])
    )

    m2 = data["models"]["aggregation_granularity_and_budget"]
    print("\n=== Model 2: Aggregation, Regional Dilution & Budget (§6.3, §7.2, §10–11) ===")
    print(
        f"  Latency ratio: sum={m2['latency_ratio']['proper_sum_pct']}% vs wrong mean={m2['latency_ratio']['wrong_mean_pct']}%"
    )
    rd = m2["regional_dilution"]
    print(
        f"  Regional dilution: A={rd['region_a_avail_pct']}% ({rd['region_a_budget_burn_pct']}% EB), "
        f"B={rd['region_b_avail_pct']}% ({rd['region_b_budget_burn_pct']}% EB), "
        f"Global={rd['global_avail_pct']}% ({rd['global_budget_burn_pct']}% EB)"
    )

    m3 = data["models"]["mttr_statistical_noise"]
    print("\n=== Model 3: MTTR Statistical Noise (Org A: mean=146m, std=316m) (§9) ===")
    for r in m3["ci_rows"]:
        print(
            f"  N={r['n_per_group']:4d}/grp: diff_std={r['diff_std_min']:4.1f}m, "
            f"90% half-width={r['ci90_half_width_min']:4.1f}m ({r['half_width_over_target_x']}x target 14.6m)"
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
