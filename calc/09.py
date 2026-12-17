#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-09: Change Management, Canary Statistics & Safe Rollouts.

Covers three quantitative models cited in book/09-change-management.md:
  1. Change failure triggers, canary budget blast radius & phased rollout waves (§1.1, §3.2, §4).
  2. Canary statistical detection: Poisson z-scores, two-proportion z-test & NIST sample size (§3.5–3.6).
  3. Gandalf automation metrics, DORA CFR & global config-push incident timelines (§2.2, §5, §8, §10).

Standard library only. Usage:
  python3 calc/09.py
  python3 calc/09.py --selftest
  python3 calc/09.py --json
"""

from __future__ import annotations

import json
import math
import sys
from statistics import NormalDist
from typing import Any, Dict, List


def change_triggers_and_canary_blast() -> Dict[str, Any]:
    """Model 1: Google 2010–2017 triggers, canary error-budget blast radius & 4-wave rollout (§1.1, §3.2, §4)."""
    # §1.1 Google 2010–2017 outage triggers & top-5 root causes
    triggers = {
        "binary_push": 37,
        "config_push": 31,
        "user_behavior": 9,
        "pipeline": 6,
        "vendor_change": 5,
        "perf_decay": 5,
        "capacity": 5,
        "hardware": 2,
    }
    push_total_pct = triggers["binary_push"] + triggers["config_push"]
    top5_root_causes_pct = 41.35 + 20.23 + 16.90 + 6.74 + 2.75

    # §3.2 Canary blast radius on 99.9% SLO (43.2 min/30d)
    budget_min = 43.2
    canary_share = 0.05
    canary_err = 0.20
    overall_err = canary_share * canary_err
    canary_full_min = overall_err * 30.0  # 0.30 min
    full_push_min = 10.0

    # §4 Phased rollout arithmetic
    one_pct_100x_overall = 0.01 * 100.0 + 0.99 * 1.0  # 1.99x
    rolling_33pct_half_cap_loss = 0.33 * 0.50         # 16.5%
    rolling_remaining_cap = 1.0 - rolling_33pct_half_cap_loss  # 83.5%

    waves = [
        ("wave1_onebox", 1, 30),
        ("wave2_az1", 30, 60),
        ("wave3_az2", 60, 60),
        ("wave4_az3", 90, 60),
    ]
    wave_rows = [
        {
            "wave": name,
            "cum_hosts": hosts,
            "cum_traffic_pct": round(hosts / 90.0 * 100.0, 2),
            "bake_min": bake_m,
        }
        for name, hosts, bake_m in waves
    ]

    return {
        "google_triggers_sum_pct": sum(triggers.values()),
        "google_push_share_pct": push_total_pct,
        "google_top5_root_causes_pct": round(top5_root_causes_pct, 2),
        "canary_blast": {
            "overall_err_pct": round(overall_err * 100.0, 2),
            "canary_30m_full_min": round(canary_full_min, 2),
            "canary_budget_share_pct": round(canary_full_min / budget_min * 100.0, 2),
            "full_push_10m_budget_share_pct": round(full_push_min / budget_min * 100.0, 2),
            "risk_ratio": round(full_push_min / canary_full_min, 2),
        },
        "phased_rollout": {
            "one_pct_100x_err_multiplier": round(one_pct_100x_overall, 2),
            "rolling_33pct_cap_loss_pct": round(rolling_33pct_half_cap_loss * 100.0, 2),
            "rolling_33pct_remaining_cap_pct": round(rolling_remaining_cap * 100.0, 2),
            "total_bake_hours": round(sum(w[2] for w in waves) / 60.0, 2),
            "waves": wave_rows,
        },
    }


def canary_poisson_and_power() -> Dict[str, Any]:
    """Model 2: Poisson z-scores, two-proportion z-test & NIST minimum sample size (§3.5–3.6)."""
    canary_qps = 100.0  # 1% of 10,000 QPS
    p0 = 0.001

    # §3.5 Poisson approximation table (1m, 10m, 30m)
    poisson_rows: List[Dict[str, Any]] = []
    for p1 in (0.005, 0.002):
        row: Dict[str, Any] = {"new_err_pct": round(p1 * 100.0, 2), "multiplier": round(p1 / p0, 1)}
        for mins in (1, 10, 30):
            n = canary_qps * 60.0 * mins
            exp = n * p0
            obs = n * p1
            z = (obs - exp) / math.sqrt(exp)
            row[f"z_{mins}m"] = round(z, 2)
        poisson_rows.append(row)

    # §3.6 Two-proportion pooled z-test for p1=0.2%, p2=0.1%
    def _pooled_z(n1: float, n2: float, p1: float, p2: float) -> float:
        x1, x2 = n1 * p1, n2 * p2
        p_hat = (x1 + x2) / (n1 + n2)
        return (p1 - p2) / math.sqrt(p_hat * (1.0 - p_hat) * (1.0 / n1 + 1.0 / n2))

    z_99_control_1m = _pooled_z(6_000.0, 594_000.0, 0.002, 0.001)
    z_eq_1m = _pooled_z(6_000.0, 6_000.0, 0.002, 0.001)
    z_eq_10m = _pooled_z(60_000.0, 60_000.0, 0.002, 0.001)
    z_eq_30m = _pooled_z(180_000.0, 180_000.0, 0.002, 0.001)
    poisson_1m_2x = (12.0 - 6.0) / math.sqrt(6.0)
    equal_control_time_factor = (poisson_1m_2x / z_eq_1m) ** 2

    # §3.6 NIST minimum sample size (alpha=0.00135 -> z≈3.0, power=90% -> z≈1.2816, matching tools/arith.py)
    z_dist = NormalDist()
    z_alpha = z_dist.inv_cdf(1.0 - 0.00135)
    z_beta = z_dist.inv_cdf(0.90)
    power_rows: List[Dict[str, Any]] = []
    for p1 in (0.005, 0.002, 0.0015):
        delta = p1 - p0
        num = z_alpha * math.sqrt(p0 * (1.0 - p0)) + z_beta * math.sqrt(p1 * (1.0 - p1))
        n_min = round((num / delta) ** 2)
        power_rows.append(
            {
                "target_err_pct": round(p1 * 100.0, 3),
                "multiplier": round(p1 / p0, 2),
                "min_requests": n_min,
                "min_at_1pct_100qps": round(n_min / (100.0 * 60.0), 2),
                "min_at_5pct_500qps": round(n_min / (500.0 * 60.0), 2),
            }
        )

    return {
        "poisson_rows": poisson_rows,
        "two_proportion_z": {
            "control_99pct_1m": round(z_99_control_1m, 2),
            "control_equal_1m": round(z_eq_1m, 2),
            "control_equal_10m": round(z_eq_10m, 2),
            "control_equal_30m": round(z_eq_30m, 2),
            "equal_control_time_multiplier": round(equal_control_time_factor, 2),
        },
        "nist_power_rows": power_rows,
    }


def gandalf_dora_and_incidents() -> Dict[str, Any]:
    """Model 3: Gandalf precision/recall, DORA CFR & global config-push incidents (§2.2, §5, §8, §10)."""
    # §5 Gandalf
    data_plane_prec = 92.4
    data_plane_fp = 100.0 - data_plane_prec

    # §8 Cloudflare 2025-11-18: 11:20 -> 14:30 core, 17:06 full
    cf_2025_core_min = (14 * 60 + 30) - (11 * 60 + 20)  # 190 min
    cf_2025_full_min = (17 * 60 + 6) - (11 * 60 + 20)   # 346 min (5h46m)

    # §8 CrowdStrike 2024-07-19: 04:09 -> 05:27
    cs_rollback_min = (5 * 60 + 27) - (4 * 60 + 9)  # 78 min

    # §10 DORA CFR example: 6 failed / 200 deploys
    dora_cfr_pct = (6.0 / 200.0) * 100.0

    return {
        "gandalf": {
            "data_plane_precision_pct": data_plane_prec,
            "data_plane_false_positive_pct": round(data_plane_fp, 1),
            "data_plane_recall_pct": 100.0,
            "severe_incidents_caught": 155,
            "control_plane_precision_pct": 94.9,
            "control_plane_recall_pct": 99.8,
        },
        "incidents": {
            "cloudflare_2025_core_min": cf_2025_core_min,
            "cloudflare_2025_full_min": cf_2025_full_min,
            "crowdstrike_2024_rollback_min": cs_rollback_min,
            "gcp_2025_red_button_push_min": 40,
        },
        "dora_example": {
            "monthly_deploys": 200,
            "failed_deploys": 6,
            "cfr_pct": round(dora_cfr_pct, 2),
            "avg_restore_min": 15,
        },
        "amazon_historical_lead_days": 16,
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-09",
        "models": {
            "change_triggers_and_canary_blast": change_triggers_and_canary_blast(),
            "canary_poisson_and_power": canary_poisson_and_power(),
            "gandalf_dora_and_incidents": gandalf_dora_and_incidents(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["change_triggers_and_canary_blast"]
    assert m1["google_triggers_sum_pct"] == 100
    assert m1["google_push_share_pct"] == 68
    assert abs(m1["google_top5_root_causes_pct"] - 87.97) < 1e-6
    cb = m1["canary_blast"]
    assert abs(cb["overall_err_pct"] - 1.0) < 1e-6
    assert abs(cb["canary_30m_full_min"] - 0.30) < 1e-6
    assert abs(cb["canary_budget_share_pct"] - 0.69) < 0.05  # book prints 0.7%
    assert abs(cb["full_push_10m_budget_share_pct"] - 23.15) < 0.05  # book prints 23%
    assert abs(cb["risk_ratio"] - 33.33) < 0.1  # book prints ~30x
    pr = m1["phased_rollout"]
    assert abs(pr["one_pct_100x_err_multiplier"] - 1.99) < 1e-6
    assert abs(pr["rolling_33pct_cap_loss_pct"] - 16.5) < 1e-6
    assert abs(pr["rolling_33pct_remaining_cap_pct"] - 83.5) < 1e-6
    assert abs(pr["total_bake_hours"] - 3.5) < 1e-6

    m2 = data["models"]["canary_poisson_and_power"]
    p_by = {r["new_err_pct"]: r for r in m2["poisson_rows"]}
    assert abs(p_by[0.5]["z_1m"] - 9.80) < 0.05
    assert abs(p_by[0.5]["z_10m"] - 30.98) < 0.05  # book rounds 31.0
    assert abs(p_by[0.5]["z_30m"] - 53.67) < 0.05  # book rounds 53.7
    assert abs(p_by[0.2]["z_1m"] - 2.45) < 0.05    # book prints 2.4
    assert abs(p_by[0.2]["z_10m"] - 7.75) < 0.05   # book prints 7.7
    assert abs(p_by[0.2]["z_30m"] - 13.42) < 0.05  # book prints 13.4

    tp = m2["two_proportion_z"]
    assert abs(tp["control_99pct_1m"] - 2.43) < 0.02
    assert abs(tp["control_equal_1m"] - 1.42) < 0.02
    assert abs(tp["control_equal_10m"] - 4.48) < 0.02
    assert abs(tp["control_equal_30m"] - 7.75) < 0.02
    assert abs(tp["equal_control_time_multiplier"] - 3.0) < 0.05

    pw = {r["target_err_pct"]: r for r in m2["nist_power_rows"]}
    assert pw[0.5]["min_requests"] == 2144
    assert pw[0.2]["min_requests"] == 23127
    assert pw[0.15]["min_requests"] == 83425
    assert abs(pw[0.2]["min_at_1pct_100qps"] - 3.85) < 0.05  # book rounds 3.9 min
    assert abs(pw[0.15]["min_at_1pct_100qps"] - 13.90) < 0.05

    m3 = data["models"]["gandalf_dora_and_incidents"]
    assert abs(m3["gandalf"]["data_plane_false_positive_pct"] - 7.6) < 1e-6
    assert m3["incidents"]["cloudflare_2025_full_min"] == 346
    assert m3["incidents"]["crowdstrike_2024_rollback_min"] == 78
    assert abs(m3["dora_example"]["cfr_pct"] - 3.0) < 1e-6

    print("SELFTEST PASS: SRE-09 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["change_triggers_and_canary_blast"]
    print("=== Model 1: Change Triggers, Canary Blast & Phased Rollout (§1.1, §3.2, §4) ===")
    print(f"  Google push triggers={m1['google_push_share_pct']}% | Top-5 root causes={m1['google_top5_root_causes_pct']}%")
    cb = m1["canary_blast"]
    print(
        f"  Canary 5%×20% for 30m={cb['canary_30m_full_min']}m ({cb['canary_budget_share_pct']}% budget) vs "
        f"Full 10m ({cb['full_push_10m_budget_share_pct']}% budget) -> {cb['risk_ratio']}x"
    )
    print(
        f"  4-wave bake={m1['phased_rollout']['total_bake_hours']}h | "
        f"33% batch @ 50% perf drop leaves {m1['phased_rollout']['rolling_33pct_remaining_cap_pct']}% capacity"
    )

    m2 = data["models"]["canary_poisson_and_power"]
    print("\n=== Model 2: Canary Poisson z-Scores & NIST Power Sample Sizes (§3.5–3.6) ===")
    for r in m2["poisson_rows"]:
        print(f"  err={r['new_err_pct']}% ({r['multiplier']}x): z(1m)={r['z_1m']}, z(10m)={r['z_10m']}, z(30m)={r['z_30m']}")
    for r in m2["nist_power_rows"]:
        print(
            f"  NIST 90% power @ err={r['target_err_pct']}%: N>={r['min_requests']:,} "
            f"(1%: {r['min_at_1pct_100qps']}m, 5%: {r['min_at_5pct_500qps']}m)"
        )

    m3 = data["models"]["gandalf_dora_and_incidents"]
    print("\n=== Model 3: Gandalf, DORA CFR & Global Config Incidents (§5, §8, §10) ===")
    print(
        f"  Gandalf data plane: prec={m3['gandalf']['data_plane_precision_pct']}% (FP={m3['gandalf']['data_plane_false_positive_pct']}%), "
        f"recall={m3['gandalf']['data_plane_recall_pct']}% ({m3['gandalf']['severe_incidents_caught']} caught)"
    )
    print(
        f"  Cloudflare 2025={m3['incidents']['cloudflare_2025_full_min']}m (5h46m) | "
        f"CrowdStrike 2024={m3['incidents']['crowdstrike_2024_rollback_min']}m | "
        f"DORA CFR={m3['dora_example']['cfr_pct']}%"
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
