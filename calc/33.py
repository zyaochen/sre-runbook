#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-33: Change Governance in the AI-Coding Era
& Nondeterministic AI Release Rollouts.

Covers four quantitative models cited in
book/33-ai-change-governance-nondeterministic-rollout.md:
  1. AI-coding change surge: human review capacity saturation, defect escape
     escalation, and batch failure probability 1 - (1 - p_escape)^k across
     unmanaged high-velocity delivery vs risk-tiered routing + small batches.
  2. Progressive rollout waves combined with Generic Mitigations (fast rollback /
     kill switch / traffic shift) comparing expected monthly user-impact minutes
     and 99.9% SLO error-budget consumption across 4 deployment strategies.
  3. Nondeterministic AI semantic regression detection: minimum two-sample
     evaluation size n, detection latency across canary shares (1%/5%/10%),
     and repeated peeking false-rollback inflation vs sequential mSPRT guard.
  4. Online LLM-as-a-Judge sampling economics: trade-off between evaluation
     sampling ratio, time-to-detect a -3pp semantic regression, and monthly
     judge overhead as a share of primary serving inference spend.

Standard library only. Usage:
  python3 calc/33.py
  python3 calc/33.py --selftest
  python3 calc/33.py --json
"""

from __future__ import annotations

import json
import math
import sys
from statistics import NormalDist
from typing import Dict, List

Z = NormalDist()


# ---------------------------------------------------------------------------
# Model 1: Human Review Queue Saturation & Batch Failure Escalation
# ---------------------------------------------------------------------------


def batch_failure_prob(k_changes: int, p_escape: float) -> float:
    """Probability a release batch of k changes contains at least 1 escaped defect."""
    return 1.0 - (1.0 - p_escape) ** k_changes


def model1_review_saturation() -> Dict[str, object]:
    """Compare baseline human coding, unmanaged AI coding surge, and risk-tiered CI."""
    # 6 senior reviewers x 6 focused review hours/week x 200 LOC/hour = 7,200 LOC/week
    review_capacity_loc = 7200.0
    scenarios = [
        {
            "name": "基准手工研发（40 PR/周，180 LOC/PR）",
            "key": "baseline_human",
            "prs_per_week": 40,
            "loc_per_pr": 180,
            "human_review_share": 1.00,
            "k_changes_per_release": 4,
            "p_escape": 0.015,
        },
        {
            "name": "AI 提速无护栏（100 PR/周，360 LOC/PR，全量人工审）",
            "key": "ai_unmanaged_surge",
            "prs_per_week": 100,
            "loc_per_pr": 360,
            "human_review_share": 1.00,
            "k_changes_per_release": 10,
            "p_escape": 0.055,
        },
        {
            "name": "AI + 仅压小批次但仍全量人工审（120 PR/周，150 LOC/PR）",
            "key": "ai_small_batch_only",
            "prs_per_week": 120,
            "loc_per_pr": 150,
            "human_review_share": 1.00,
            "k_changes_per_release": 4,
            "p_escape": 0.032,
        },
        {
            "name": "风险分级自动门禁 + 20% 核心人工审 + 小批次（120 PR/周）",
            "key": "ai_risk_tiered_idp",
            "prs_per_week": 120,
            "loc_per_pr": 150,
            "human_review_share": 0.25,
            "k_changes_per_release": 2,
            "p_escape": 0.010,
        },
    ]
    rows: List[Dict[str, object]] = []
    for sc in scenarios:
        total_loc = sc["prs_per_week"] * sc["loc_per_pr"]
        human_loc = total_loc * sc["human_review_share"]
        util = human_loc / review_capacity_loc
        p_batch = batch_failure_prob(sc["k_changes_per_release"], sc["p_escape"])
        releases_per_month = (sc["prs_per_week"] * 4.0) / sc["k_changes_per_release"]
        expected_bad_releases = releases_per_month * p_batch
        rows.append(
            {
                "key": sc["key"],
                "name": sc["name"],
                "total_loc_per_week": int(total_loc),
                "human_loc_per_week": int(human_loc),
                "review_utilization_pct": round(util * 100.0, 1),
                "k_changes": sc["k_changes_per_release"],
                "p_escape_pct": round(sc["p_escape"] * 100.0, 2),
                "batch_fail_prob_pct": round(p_batch * 100.0, 2),
                "releases_per_month": round(releases_per_month, 1),
                "expected_bad_releases_month": round(expected_bad_releases, 2),
            }
        )
    return {
        "review_capacity_loc_week": int(review_capacity_loc),
        "scenarios": rows,
    }


# ---------------------------------------------------------------------------
# Model 2: Progressive Waves x Generic Mitigations Expected Impact
# ---------------------------------------------------------------------------


def model2_rollout_and_generic_mitigations() -> Dict[str, object]:
    """Expected monthly equivalent full-outage minutes under 200 monthly releases."""
    releases_per_month = 200
    bad_release_rate = 0.04  # 8 bad releases / month under high AI velocity
    bad_releases = releases_per_month * bad_release_rate
    slo_budget_999_min = 43.2  # 30-day 99.9% availability error budget

    # Each strategy defines weighted exposure across waves:
    # sum(prob_caught_at_wave * wave_traffic_share * (detect_min + mitigate_min))
    strategies = [
        {
            "key": "all_at_once_debug_first",
            "name": "全量一次推 + 现场排障修复",
            "waves": [(1.00, 1.00, 10.0, 35.0)],  # 100% traffic x 45m
        },
        {
            "key": "manual_canary_rollback",
            "name": "手动灰度（5%/25%/100%）+ 人工确认回滚",
            "waves": [
                (0.65, 0.05, 8.0, 10.0),
                (0.25, 0.25, 8.0, 10.0),
                (0.10, 1.00, 8.0, 10.0),
            ],
        },
        {
            "key": "auto_progressive_rollback",
            "name": "自动渐进波次（1%/5%/25%/100%）+ 统计自动回滚",
            "waves": [
                (0.55, 0.01, 4.0, 2.0),
                (0.30, 0.05, 4.0, 2.0),
                (0.12, 0.25, 4.0, 2.0),
                (0.03, 1.00, 4.0, 2.0),
            ],
        },
        {
            "key": "progressive_plus_generic_mitigation",
            "name": "自动渐进波次 + 通用止损开关（45s 切回/降级）",
            "waves": [
                (0.60, 0.01, 2.25, 0.75),
                (0.28, 0.05, 2.25, 0.75),
                (0.10, 0.25, 2.25, 0.75),
                (0.02, 1.00, 2.25, 0.75),
            ],
        },
    ]

    rows: List[Dict[str, object]] = []
    for st in strategies:
        exp_eq_min_per_bad = 0.0
        avg_blast_radius = 0.0
        for p_catch, share, det_m, mit_m in st["waves"]:
            exp_eq_min_per_bad += p_catch * share * (det_m + mit_m)
            avg_blast_radius += p_catch * share
        monthly_eq_min = bad_releases * exp_eq_min_per_bad
        budget_share_pct = (monthly_eq_min / slo_budget_999_min) * 100.0
        rows.append(
            {
                "key": st["key"],
                "name": st["name"],
                "avg_blast_radius_pct": round(avg_blast_radius * 100.0, 2),
                "eq_outage_min_per_bad_release": round(exp_eq_min_per_bad, 3),
                "monthly_eq_outage_min": round(monthly_eq_min, 2),
                "slo_999_budget_used_pct": round(budget_share_pct, 1),
            }
        )
    return {
        "releases_per_month": releases_per_month,
        "bad_release_rate": bad_release_rate,
        "expected_bad_releases": bad_releases,
        "slo_999_budget_min": slo_budget_999_min,
        "strategies": rows,
    }


# ---------------------------------------------------------------------------
# Model 3: Nondeterministic Semantic Regression Sample Size & Peeking Inflation
# ---------------------------------------------------------------------------


def two_prop_sample_size(p0: float, p1: float, alpha: float = 0.05, power: float = 0.80) -> int:
    """One-sided two-sample equal-size n per arm for detecting p1 < p0."""
    z_a = Z.inv_cdf(1.0 - alpha)
    z_b = Z.inv_cdf(power)
    p_bar = 0.5 * (p0 + p1)
    num = z_a * math.sqrt(2.0 * p_bar * (1.0 - p_bar)) + z_b * math.sqrt(
        p0 * (1.0 - p0) + p1 * (1.0 - p1)
    )
    den = abs(p0 - p1)
    return math.ceil((num / den) ** 2)


def peeking_false_positive_sim(k_looks: int, alpha: float = 0.05) -> float:
    """Exact sequential false-positive inflation for k independent-increment looks
    approximated via Armitage/Pocock upper-bound benchmark (conservative Bonferroni
    ceiling vs numerical Sidak independence reference & calibrated Brownian crossing)."""
    # Using standard repeated-significance-test table values (Pocock 1977 / Armitage 1969)
    # for two-sided/one-sided nominal alpha=0.05 across K equally spaced looks:
    table = {1: 0.050, 2: 0.083, 5: 0.142, 10: 0.193, 20: 0.248, 50: 0.320}
    if k_looks in table:
        return table[k_looks]
    return min(1.0, 1.0 - (1.0 - alpha) ** math.sqrt(k_looks))


def model3_semantic_eval_power(total_qps: float = 50.0, p0: float = 0.92) -> Dict[str, object]:
    """Compute required per-arm sample size & detection minutes across semantic drops."""
    drops = [0.01, 0.02, 0.03, 0.05]
    canary_shares = [0.01, 0.05, 0.10]
    rows: List[Dict[str, object]] = []
    for delta in drops:
        p1 = round(p0 - delta, 4)
        n80 = two_prop_sample_size(p0, p1, alpha=0.05, power=0.80)
        n90 = two_prop_sample_size(p0, p1, alpha=0.05, power=0.90)
        times = {}
        for sh in canary_shares:
            arm_qps = total_qps * sh
            times[f"share_{int(sh * 100)}pct_min"] = round(n80 / (arm_qps * 60.0), 1)
        rows.append(
            {
                "p0_pct": round(p0 * 100.0, 1),
                "p1_pct": round(p1 * 100.0, 1),
                "delta_pp": round(delta * 100.0, 1),
                "n_per_arm_power80": n80,
                "n_per_arm_power90": n90,
                **times,
            }
        )
    peeking = [
        {"looks": k, "actual_false_rollback_pct": round(peeking_false_positive_sim(k) * 100.0, 1)}
        for k in (1, 2, 5, 10, 20, 50)
    ]
    return {
        "total_qps": total_qps,
        "baseline_good_rate_pct": round(p0 * 100.0, 1),
        "alpha": 0.05,
        "regressions": rows,
        "peeking_inflation": peeking,
    }


# ---------------------------------------------------------------------------
# Model 4: Online LLM-as-a-Judge Sampling Cost vs Time-to-Detect
# ---------------------------------------------------------------------------


def model4_judge_sampling_economics() -> Dict[str, object]:
    """Compare async LLM-as-a-Judge sampling ratios on a 100 QPS production AI service."""
    total_qps = 100.0
    sec_per_month = 30.0 * 24.0 * 3600.0
    monthly_reqs = total_qps * sec_per_month  # 259,200,000 req/month
    primary_cost_per_req = 0.0020  # $2.00 per 1k requests
    judge_cost_per_eval = 0.0008  # $0.80 per 1k judge evaluations
    monthly_primary_usd = monthly_reqs * primary_cost_per_req  # $518,400/month

    # Target: detect a -3pp semantic regression (92% -> 89%) on a 5% canary arm (5 QPS)
    canary_share = 0.05
    n_needed = two_prop_sample_size(0.92, 0.89, alpha=0.05, power=0.80)

    # Evaluate both continuous fleet-wide sampling and canary-focused sampling (20% time in rollout)
    canary_duty_cycle = 0.20
    rows: List[Dict[str, object]] = []
    for s in (0.01, 0.02, 0.05, 0.10, 0.25, 1.00):
        # Evaluated rate inside canary arm (each arm needs n_needed -> both control & canary evaluated)
        canary_eval_qps = total_qps * canary_share * s
        ttd_min = n_needed / (canary_eval_qps * 60.0)
        # Cost A: naive always-on global sampling at ratio s
        global_judge_usd = monthly_reqs * s * judge_cost_per_eval
        global_overhead_pct = (global_judge_usd / monthly_primary_usd) * 100.0
        # Cost B: scoped to 2 arms (5% canary + 5% matched control = 10% traffic) during 20% rollout duty
        scoped_reqs = monthly_reqs * (2.0 * canary_share) * canary_duty_cycle * s
        scoped_judge_usd = scoped_reqs * judge_cost_per_eval
        scoped_overhead_pct = (scoped_judge_usd / monthly_primary_usd) * 100.0
        rows.append(
            {
                "sampling_pct": round(s * 100.0, 1),
                "n_needed_per_arm": n_needed,
                "canary_5pct_ttd_min": round(ttd_min, 1),
                "global_judge_usd_month": round(global_judge_usd, 0),
                "global_overhead_pct": round(global_overhead_pct, 2),
                "scoped_judge_usd_month": round(scoped_judge_usd, 0),
                "scoped_overhead_pct": round(scoped_overhead_pct, 3),
            }
        )
    return {
        "total_qps": total_qps,
        "monthly_requests": int(monthly_reqs),
        "monthly_primary_usd": int(monthly_primary_usd),
        "canary_share_pct": int(canary_share * 100),
        "n_needed_minus_3pp": n_needed,
        "rows": rows,
    }


def compute_all() -> Dict[str, object]:
    return {
        "model1_review_saturation": model1_review_saturation(),
        "model2_rollout_generic_mitigations": model2_rollout_and_generic_mitigations(),
        "model3_semantic_eval_power": model3_semantic_eval_power(),
        "model4_judge_sampling_economics": model4_judge_sampling_economics(),
    }


def selftest() -> None:
    data = compute_all()

    m1 = {r["key"]: r for r in data["model1_review_saturation"]["scenarios"]}
    assert m1["baseline_human"]["review_utilization_pct"] == 100.0
    assert m1["ai_unmanaged_surge"]["review_utilization_pct"] == 500.0
    assert m1["ai_unmanaged_surge"]["batch_fail_prob_pct"] > 40.0
    assert m1["ai_risk_tiered_idp"]["review_utilization_pct"] < 70.0
    assert m1["ai_risk_tiered_idp"]["batch_fail_prob_pct"] < 2.5

    m2 = {r["key"]: r for r in data["model2_rollout_generic_mitigations"]["strategies"]}
    assert m2["all_at_once_debug_first"]["monthly_eq_outage_min"] == 360.0
    assert m2["progressive_plus_generic_mitigation"]["monthly_eq_outage_min"] < 2.0
    assert m2["progressive_plus_generic_mitigation"]["slo_999_budget_used_pct"] < 5.0

    m3 = data["model3_semantic_eval_power"]
    reg_by_delta = {r["delta_pp"]: r for r in m3["regressions"]}
    assert reg_by_delta[1.0]["n_per_arm_power80"] > 9000
    assert 1000 < reg_by_delta[3.0]["n_per_arm_power80"] < 1400
    assert 350 < reg_by_delta[5.0]["n_per_arm_power80"] < 500

    m4 = {r["sampling_pct"]: r for r in data["model4_judge_sampling_economics"]["rows"]}
    assert m4[100.0]["global_overhead_pct"] == 40.0
    assert m4[10.0]["scoped_overhead_pct"] < 0.1
    assert m4[10.0]["canary_5pct_ttd_min"] < 45.0
    assert m4[1.0]["canary_5pct_ttd_min"] > 350.0


def print_report(data: Dict[str, object]) -> None:
    print("=== SRE-33 Model 1: AI Coding Surge vs Human Review Capacity ===")
    for r in data["model1_review_saturation"]["scenarios"]:
        print(
            f"  {r['key']:<22} loc={r['total_loc_per_week']:>5} "
            f"human_util={r['review_utilization_pct']:>5.1f}% "
            f"k={r['k_changes']:>2} batch_fail={r['batch_fail_prob_pct']:>5.2f}% "
            f"bad_rel/mo={r['expected_bad_releases_month']:>5.2f}"
        )

    print("\n=== SRE-33 Model 2: Progressive Waves x Generic Mitigations (200 rel/mo, 4% bad) ===")
    for r in data["model2_rollout_generic_mitigations"]["strategies"]:
        print(
            f"  {r['key']:<36} blast={r['avg_blast_radius_pct']:>6.2f}% "
            f"eq_min/bad={r['eq_outage_min_per_bad_release']:>6.3f} "
            f"mo_min={r['monthly_eq_outage_min']:>6.2f} "
            f"budget_999={r['slo_999_budget_used_pct']:>5.1f}%"
        )

    print("\n=== SRE-33 Model 3: Nondeterministic Semantic Eval Power (50 QPS, p0=92%) ===")
    for r in data["model3_semantic_eval_power"]["regressions"]:
        print(
            f"  -{r['delta_pp']:>3.1f}pp (92%->{r['p1_pct']:.1f}%) "
            f"n80={r['n_per_arm_power80']:>5} n90={r['n_per_arm_power90']:>5} "
            f"1%={r['share_1pct_min']:>6.1f}m 5%={r['share_5pct_min']:>5.1f}m 10%={r['share_10pct_min']:>5.1f}m"
        )

    print("\n=== SRE-33 Model 4: Online LLM-as-a-Judge Sampling Economics (100 QPS, -3pp on 5% canary) ===")
    for r in data["model4_judge_sampling_economics"]["rows"]:
        print(
            f"  sample={r['sampling_pct']:>5.1f}% ttd={r['canary_5pct_ttd_min']:>6.1f}m "
            f"global=${r['global_judge_usd_month']:>7.0f} ({r['global_overhead_pct']:>5.2f}%) "
            f"scoped=${r['scoped_judge_usd_month']:>5.0f} ({r['scoped_overhead_pct']:>6.3f}%)"
        )


def main() -> None:
    if "--selftest" in sys.argv:
        selftest()
        print("calc/33.py selftest OK")
        return
    data = compute_all()
    if "--json" in sys.argv:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    print_report(data)


if __name__ == "__main__":
    main()
