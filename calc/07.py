#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-07: Incident Command, Mitigate-First & MTTR Limits.

Covers three quantitative models cited in book/07-incident-management.md:
  1. Mitigate-first vs fix-first request loss & public incident timelines (§4.1, §4.3, §7.1, §8.1).
  2. Heavy-tailed incident duration: mean vs median sensitivity to one outlier (§9.3).
  3. Segmented timeline diagnostics vs aggregate MTTR & Davidovic CI benchmarks (§8.3, §9.1–9.2).

Standard library only. Usage:
  python3 calc/07.py
  python3 calc/07.py --selftest
  python3 calc/07.py --json
"""

from __future__ import annotations

import json
import statistics
import sys
from typing import Any, Dict


def mitigate_first_and_timelines() -> Dict[str, Any]:
    """Model 1: Mitigate-first loss savings & Cloudflare/GitHub/Fastly timelines (§4, §7.1, §8.1)."""
    # §4.1: 120 min @ 100 failed req/min vs 10 min mitigate + 110 min degraded
    fix_first_failed = 120 * 100
    mitigate_first_failed = 10 * 100
    saved_failed = fix_first_failed - mitigate_first_failed

    # §4.3 Cloudflare 2019-07-02
    cf_outage_min = (14 * 60 + 9) - (13 * 60 + 42)          # 27 min
    cf_alert_to_term_min = (14 * 60 + 7) - (13 * 60 + 45)   # 22 min
    cf_term_to_recover_min = (14 * 60 + 9) - (14 * 60 + 7)  # 2 min
    cf_recover_to_fix_min = (14 * 60 + 52) - (14 * 60 + 9)  # 43 min
    cf_total_min = (14 * 60 + 52) - (13 * 60 + 42)          # 70 min

    # §7.1 GitHub 2018-10-21: 43s partition -> 24h11m degraded
    gh_degraded_s = (24 * 3600) + (11 * 60)  # 87,060 s
    gh_amp = gh_degraded_s / 43.0

    # §8.1 Fastly 2021-06-08: 09:47 UTC start
    def _m(h: int, m: int) -> int:
        return (h * 60 + m) - (9 * 60 + 47)

    fastly = {
        "detect_min": _m(9, 48),             # 1
        "first_status_min": _m(9, 58),       # 11
        "root_cause_min": _m(10, 27),        # 40
        "recovery_start_min": _m(10, 36),    # 49
        "majority_recovered_min": _m(11, 0), # 73
        "mitigated_min": _m(12, 35),         # 168 (2h48m)
        "tail_to_mitigate_min": _m(12, 35) - _m(11, 0),  # 95
    }

    return {
        "mitigate_vs_fix": {
            "fix_first_failed_reqs": fix_first_failed,
            "mitigate_first_failed_reqs": mitigate_first_failed,
            "saved_failed_reqs": saved_failed,
            "reduction_pct": round(saved_failed / fix_first_failed * 100.0, 2),
        },
        "cloudflare_2019": {
            "outage_min": cf_outage_min,
            "alert_to_terminate_min": cf_alert_to_term_min,
            "terminate_to_recover_min": cf_term_to_recover_min,
            "recover_to_waf_fix_min": cf_recover_to_fix_min,
            "total_min": cf_total_min,
        },
        "github_2018": {
            "trigger_s": 43,
            "degraded_s": gh_degraded_s,
            "amplification": round(gh_amp, 2),
        },
        "fastly_2021": fastly,
    }


def mttr_outlier_sensitivity() -> Dict[str, Any]:
    """Model 2: 10-incident right-skewed distribution — mean vs median (§9.3)."""
    before = [5, 8, 12, 15, 20, 30, 45, 60, 240, 600]
    after = [5, 8, 12, 15, 20, 30, 45, 60, 240, 60]

    mean_before = statistics.mean(before)
    median_before = statistics.median(before)
    mean_after = statistics.mean(after)
    median_after = statistics.median(after)
    mean_drop_pct = (mean_before - mean_after) / mean_before * 100.0

    return {
        "before": {
            "sum_min": sum(before),
            "mean_min": mean_before,
            "median_min": median_before,
        },
        "after_tail_cut": {
            "sum_min": sum(after),
            "mean_min": mean_after,
            "median_min": median_after,
        },
        "mean_reduction_pct": round(mean_drop_pct, 2),
        "median_change_min": median_after - median_before,
    }


def segmented_mttr_and_ci_benchmarks() -> Dict[str, Any]:
    """Model 3: Segmented 30-min MTTR comparison & Davidovic 2021 CI benchmarks (§8.3, §9.1–9.2)."""
    team_a = {"detect": 2, "locate": 5, "mitigate": 3, "recover": 20}
    team_b = {"detect": 20, "locate": 5, "mitigate": 2, "recover": 3}

    return {
        "team_a": {
            **team_a,
            "total_min": sum(team_a.values()),
            "bottleneck": "recover",
            "bottleneck_share_pct": round(team_a["recover"] / sum(team_a.values()) * 100.0, 2),
        },
        "team_b": {
            **team_b,
            "total_min": sum(team_b.values()),
            "bottleneck": "detect",
            "bottleneck_share_pct": round(team_b["detect"] / sum(team_b.values()) * 100.0, 2),
        },
        "davidovic_2021_benchmarks": {
            "quarterly_severe_ci_pct": 35.0,
            "quarterly_important_ci_pct": 11.0,
            "annual_important_ci_range_pct": [-5.3, 5.4],
            "false_30m_improvement_prob_pct": [19.0, 23.0, 10.0],
            "true_10pct_gain_looks_worse_prob_pct": [38.0, 40.0, 20.0],
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-07",
        "models": {
            "mitigate_first_and_timelines": mitigate_first_and_timelines(),
            "mttr_outlier_sensitivity": mttr_outlier_sensitivity(),
            "segmented_mttr_and_ci_benchmarks": segmented_mttr_and_ci_benchmarks(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["mitigate_first_and_timelines"]
    assert m1["mitigate_vs_fix"]["fix_first_failed_reqs"] == 12_000
    assert m1["mitigate_vs_fix"]["mitigate_first_failed_reqs"] == 1_000
    cf = m1["cloudflare_2019"]
    assert cf["outage_min"] == 27 and cf["alert_to_terminate_min"] == 22
    assert cf["recover_to_waf_fix_min"] == 43 and cf["total_min"] == 70
    gh = m1["github_2018"]
    assert gh["degraded_s"] == 87_060 and abs(gh["amplification"] - 2024.65) < 0.1  # book prints ~2,025 / ~2,000
    fs = m1["fastly_2021"]
    assert fs["detect_min"] == 1 and fs["root_cause_min"] == 40
    assert fs["mitigated_min"] == 168 and fs["tail_to_mitigate_min"] == 95

    m2 = data["models"]["mttr_outlier_sensitivity"]
    assert m2["before"]["sum_min"] == 1035 and abs(m2["before"]["mean_min"] - 103.5) < 1e-6
    assert abs(m2["before"]["median_min"] - 25.0) < 1e-6
    assert m2["after_tail_cut"]["sum_min"] == 495 and abs(m2["after_tail_cut"]["mean_min"] - 49.5) < 1e-6
    assert abs(m2["mean_reduction_pct"] - 52.17) < 0.05  # book prints 52%
    assert m2["median_change_min"] == 0.0

    m3 = data["models"]["segmented_mttr_and_ci_benchmarks"]
    assert m3["team_a"]["total_min"] == 30 and m3["team_b"]["total_min"] == 30
    assert abs(m3["team_a"]["bottleneck_share_pct"] - 66.67) < 0.05
    assert abs(m3["team_b"]["bottleneck_share_pct"] - 66.67) < 0.05

    print("SELFTEST PASS: SRE-07 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["mitigate_first_and_timelines"]
    print("=== Model 1: Mitigate-First & Public Incident Timelines (§4, §7.1, §8.1) ===")
    mvf = m1["mitigate_vs_fix"]
    print(
        f"  Mitigate-first: {mvf['mitigate_first_failed_reqs']:,} vs {mvf['fix_first_failed_reqs']:,} failed reqs "
        f"(-{mvf['reduction_pct']:.1f}%)"
    )
    cf = m1["cloudflare_2019"]
    print(
        f"  Cloudflare 2019: outage={cf['outage_min']}m, fix=+{cf['recover_to_waf_fix_min']}m (total {cf['total_min']}m)"
    )
    gh = m1["github_2018"]
    print(f"  GitHub 2018: {gh['trigger_s']}s partition -> {gh['degraded_s']:,}s degraded ({gh['amplification']:.1f}x)")
    fs = m1["fastly_2021"]
    print(
        f"  Fastly 2021: detect={fs['detect_min']}m, root_cause={fs['root_cause_min']}m, "
        f"mitigated={fs['mitigated_min']}m (tail={fs['tail_to_mitigate_min']}m)"
    )

    m2 = data["models"]["mttr_outlier_sensitivity"]
    print("\n=== Model 2: MTTR Skewness — Mean vs Median (§9.3) ===")
    print(
        f"  Before: mean={m2['before']['mean_min']}m, median={m2['before']['median_min']}m | "
        f"After cutting 600m->60m: mean={m2['after_tail_cut']['mean_min']}m (-{m2['mean_reduction_pct']:.1f}%), "
        f"median={m2['after_tail_cut']['median_min']}m"
    )

    m3 = data["models"]["segmented_mttr_and_ci_benchmarks"]
    print("\n=== Model 3: Segmented MTTR & Davidovic CI Benchmarks (§8.3, §9.1–9.2) ===")
    print(
        f"  Team A (30m): recover={m3['team_a']['recover']}m ({m3['team_a']['bottleneck_share_pct']:.1f}%) | "
        f"Team B (30m): detect={m3['team_b']['detect']}m ({m3['team_b']['bottleneck_share_pct']:.1f}%)"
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
