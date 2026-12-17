#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-24: From AIOps to Agents (Benchmarks, Error Cost & Human Oversight).

Covers three quantitative models cited in book/24-aiops-to-agents.md:
  1. Anomaly detection benchmark fragility (Yahoo) & base-rate false-positive explosion (§2.1, §2.4, §10.2).
  2. Triage expected mitigation time (DeepTriage) & RCA subsystem rank-reversal audit (§3.1, §3.3, §4.3).
  3. Auto-remediation leverage/cadence (FBAR/Google) & METR 2025 perception-vs-reality gap (§5, §7–8).

Standard library only. Usage:
  python3 calc/24.py
  python3 calc/24.py --selftest
  python3 calc/24.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def anomaly_benchmarks_and_base_rate() -> Dict[str, Any]:
    """Model 1: Yahoo one-liner solvability & daily alert base-rate explosion (§2.1, §2.4, §10.2)."""
    yahoo_all_pct = (316 / 367.0) * 100.0
    yahoo_a1_pct = (44 / 67.0) * 100.0
    yahoo_a2_pct = (97 / 100.0) * 100.0

    # §2.4 1,000 metrics × 1,440 checks/day = 1,440,000 checks/day; 5 true anomalies × 90% = 4.5 TP/day
    metrics = 1_000
    checks_per_metric_day = 24 * 60
    total_checks_day = metrics * checks_per_metric_day
    true_positives_day = 5 * 0.90  # 4.5

    fpr_rows: List[Dict[str, Any]] = []
    for fpr in (0.001, 0.0001):
        fp_day = total_checks_day * fpr
        precision_pct = (true_positives_day / (true_positives_day + fp_day)) * 100.0
        fpr_rows.append(
            {
                "fpr_pct": round(fpr * 100.0, 3),
                "false_positives_per_day": round(fp_day),
                "true_positives_per_day": true_positives_day,
                "true_alert_share_pct": round(precision_pct, 2),
            }
        )

    return {
        "yahoo_benchmark": {
            "total_series": 367,
            "one_liner_solved": 316,
            "one_liner_pct": round(yahoo_all_pct, 1),
            "a1_solved_pct": round(yahoo_a1_pct, 1),
            "a2_solved_pct": round(yahoo_a2_pct, 1),
        },
        "base_rate": {
            "total_checks_per_day": total_checks_day,
            "fpr_rows": fpr_rows,
        },
    }


def triage_expected_cost_and_rca_audit() -> Dict[str, Any]:
    """Model 2: DeepTriage expected mitigation time & RCA benchmark rank-reversal audit (§3.1, §3.3, §4.3)."""
    misroute_penalty = 10.0
    triage_rows: List[Dict[str, Any]] = []
    for p in (0.83, 0.90, 0.95, 0.99):
        exp_t = p * 1.0 + (1.0 - p) * misroute_penalty
        triage_rows.append(
            {
                "p_correct": p,
                "expected_mitigation_units": round(exp_t, 2),
            }
        )

    # §3.3 On-call shift capacity: 12h shift / 6h avg per incident = 2 incidents/shift
    shift_max_incidents = 12 // 6

    # §4.3 RCA audit (arXiv:2606.29159)
    rca_audit = {
        "margin_gt_dispersion_consistent": 14,
        "margin_gt_dispersion_total": 15,
        "margin_gt_dispersion_pct": round((14 / 15.0) * 100.0, 1),
        "margin_lt_dispersion_reversed": 6,
        "margin_lt_dispersion_total": 8,
        "margin_lt_dispersion_reversed_pct": round((6 / 8.0) * 100.0, 1),
        "v2_direction_changed_pct": round((1 / 3.0) * 100.0, 1),
    }

    return {
        "deeptriage_f1_pct": 82.9,
        "triage_rows": triage_rows,
        "shift_12h_max_incidents": shift_max_incidents,
        "rca_audit": rca_audit,
    }


def automation_leverage_and_perception_gap() -> Dict[str, Any]:
    """Model 3: FBAR leverage, idempotent cadence, FixItFlow & METR perception-vs-reality gap (§5, §7–8)."""
    fbar_leverage_per_eng = 200 // 2        # 100 sysadmins / engineer
    idempotent_runs_per_day = (24 * 60) // 15  # 96 runs/day
    fixitflow_speedup = 2.3
    fixitflow_time_reduction_pct = (1.0 - 1.0 / fixitflow_speedup) * 100.0

    # §8.1–8.2 METR 2025 RCT: measured +19% time; post-study self-estimate -20%; pre-study -24%
    measured_pct = 19.0
    post_estimate_pct = -20.0
    pre_forecast_pct = -24.0
    perception_gap_pp = measured_pct - post_estimate_pct  # 39 percentage points

    return {
        "fbar_sysadmins_per_engineer": fbar_leverage_per_eng,
        "idempotent_15m_runs_per_day": idempotent_runs_per_day,
        "fixitflow": {
            "clarity_positive_pct": 61.5,
            "mitigation_factor": fixitflow_speedup,
            "time_reduction_pct": round(fixitflow_time_reduction_pct, 1),
        },
        "metr_2025": {
            "developers": 16,
            "tasks": 246,
            "pre_forecast_pct": pre_forecast_pct,
            "post_self_estimate_pct": post_estimate_pct,
            "measured_delta_pct": measured_pct,
            "perception_gap_pp": perception_gap_pp,
            "econ_expert_forecast_pct": -39.0,
            "ml_expert_forecast_pct": -38.0,
        },
        "human_oversight": {
            "first_failure_commission_error_pct_range": [20, 50],
            "dora_2024_high_trust_ai_code_pct": 24,
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-24",
        "models": {
            "anomaly_benchmarks_and_base_rate": anomaly_benchmarks_and_base_rate(),
            "triage_expected_cost_and_rca_audit": triage_expected_cost_and_rca_audit(),
            "automation_leverage_and_perception_gap": automation_leverage_and_perception_gap(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["anomaly_benchmarks_and_base_rate"]
    assert m1["yahoo_benchmark"]["one_liner_pct"] == 86.1
    assert m1["yahoo_benchmark"]["a1_solved_pct"] == 65.7
    assert m1["base_rate"]["total_checks_per_day"] == 1_440_000
    fp = {r["fpr_pct"]: r for r in m1["base_rate"]["fpr_rows"]}
    assert fp[0.1]["false_positives_per_day"] == 1440 and fp[0.1]["true_alert_share_pct"] == 0.31
    assert fp[0.01]["false_positives_per_day"] == 144 and fp[0.01]["true_alert_share_pct"] == 3.03

    m2 = data["models"]["triage_expected_cost_and_rca_audit"]
    tr = {r["p_correct"]: r["expected_mitigation_units"] for r in m2["triage_rows"]}
    assert tr[0.83] == 2.53 and tr[0.90] == 1.90 and tr[0.95] == 1.45 and tr[0.99] == 1.09
    assert m2["shift_12h_max_incidents"] == 2
    assert m2["rca_audit"]["margin_lt_dispersion_reversed_pct"] == 75.0
    assert m2["rca_audit"]["margin_gt_dispersion_pct"] == 93.3

    m3 = data["models"]["automation_leverage_and_perception_gap"]
    assert m3["fbar_sysadmins_per_engineer"] == 100
    assert m3["idempotent_15m_runs_per_day"] == 96
    assert m3["metr_2025"]["perception_gap_pp"] == 39.0
    assert m3["human_oversight"]["dora_2024_high_trust_ai_code_pct"] == 24

    print("SELFTEST PASS: SRE-24 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["anomaly_benchmarks_and_base_rate"]
    print("=== Model 1: Anomaly Detection Benchmarks & Base-Rate Explosion (§2.1, §2.4) ===")
    print(f"  Yahoo one-liner solved: {m1['yahoo_benchmark']['one_liner_solved']}/367 ({m1['yahoo_benchmark']['one_liner_pct']}%)")
    for r in m1["base_rate"]["fpr_rows"]:
        print(
            f"  FPR={r['fpr_pct']:5.2f}% on 1.44M checks/d -> {r['false_positives_per_day']:4d} FP/d, "
            f"true alert share={r['true_alert_share_pct']}%"
        )

    m2 = data["models"]["triage_expected_cost_and_rca_audit"]
    print("\n=== Model 2: DeepTriage Expected Mitigation & RCA Audit (§3.1, §4.3) ===")
    print("  Expected T (10x misroute): " + ", ".join(f"p={r['p_correct']:.2f}->{r['expected_mitigation_units']}" for r in m2["triage_rows"]))
    ra = m2["rca_audit"]
    print(
        f"  RCA audit: margin>disp consistent={ra['margin_gt_dispersion_consistent']}/{ra['margin_gt_dispersion_total']} "
        f"({ra['margin_gt_dispersion_pct']}%), margin<disp reversed={ra['margin_lt_dispersion_reversed']}/{ra['margin_lt_dispersion_total']} "
        f"({ra['margin_lt_dispersion_reversed_pct']}%)"
    )

    m3 = data["models"]["automation_leverage_and_perception_gap"]
    mt = m3["metr_2025"]
    print("\n=== Model 3: Auto-Remediation Leverage & METR Perception Gap (§5, §8) ===")
    print(
        f"  FBAR={m3['fbar_sysadmins_per_engineer']} sysadmins/eng | "
        f"15m idempotent={m3['idempotent_15m_runs_per_day']} runs/d | "
        f"METR: measured {mt['measured_delta_pct']:+.0f}% vs perceived {mt['post_self_estimate_pct']:+.0f}% "
        f"(gap={mt['perception_gap_pp']:.0f} pp)"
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
