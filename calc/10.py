#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-10: Capacity Watermarks, Queueing Theory, Overload & Autoscaling.

Covers four quantitative models cited in book/10-capacity-overload.md:
  1. Resource-based capacity table, overcommitted quotas, load imbalance & weighted request mix (§1.4, §2, §12).
  2. Queueing theory: Little's Law, M/M/1 response curve & bounded queue wait (§3, §6.3).
  3. Redundancy watermarks (N+2, (r-1)/r), retry amplification & monthly capacity report (§4, §5.4, §10.2).
  4. Adaptive client throttling, Kubernetes HPA desiredReplicas & Autopilot slack (§7.1–7.2, §8.1–8.2).

Standard library only. Usage:
  python3 calc/10.py
  python3 calc/10.py --selftest
  python3 calc/10.py --json
"""

from __future__ import annotations

import json
import math
import sys
from typing import Any, Dict, List


def capacity_table_and_quotas() -> Dict[str, Any]:
    """Model 1: Capacity table, resource quotas, imbalance waste & weighted mix (§1.4, §2, §12)."""
    # §1.4 Three-region capacity table
    regions = [
        ("A", 50_000, 10_000),
        ("B", 30_000, 5_000),
        ("C", 100_000, 20_000),
    ]
    unit_qps_per_core = 1_000
    total_organic = sum(r[1] for r in regions)
    total_inorganic = sum(r[2] for r in regions)
    total_peak = total_organic + total_inorganic
    needed_cores = total_peak // unit_qps_per_core
    deployed_cores = needed_cores * 2  # 2 AZs each full peak
    peak_util_pct = (needed_cores / deployed_cores) * 100.0

    # §2.1 Overcommitted resource quotas
    global_cpus = 10_000
    top4_quota_sum = 4_000 + 4_000 + 3_000 + 2_000  # 13,000
    oversub_pct = (top4_quota_sum / global_cpus) * 100.0

    # §2.2 Load imbalance waste
    reserved_cpus = 1_000
    usable_cpus = 700
    wasted_pct = ((reserved_cpus - usable_cpus) / reserved_cpus) * 100.0

    # §12 Runbook weighted request mix & 2%/mo organic growth
    avg_cpu_ms = 0.8 * 10.0 + 0.2 * 50.0  # 18.0 ms
    qps_per_core = 1_000.0 / avg_cpu_ms
    qps_100_cores = 100.0 * qps_per_core
    growth_12m_2pct = 1.02 ** 12

    return {
        "capacity_table": {
            "total_organic_qps": total_organic,
            "total_inorganic_qps": total_inorganic,
            "total_peak_qps": total_peak,
            "needed_cores": needed_cores,
            "deployed_cores": deployed_cores,
            "peak_util_pct": round(peak_util_pct, 1),
        },
        "quota_oversubscription": {
            "global_cpus": global_cpus,
            "top4_quota_sum": top4_quota_sum,
            "oversub_pct": round(oversub_pct, 1),
        },
        "imbalance_waste_pct": round(wasted_pct, 1),
        "weighted_request_mix": {
            "avg_cpu_ms": round(avg_cpu_ms, 2),
            "qps_per_core": round(qps_per_core, 2),
            "qps_100_cores": round(qps_100_cores, 2),
            "organic_growth_12m_at_2pct_mo": round(growth_12m_2pct, 4),
        },
    }


def queueing_little_and_mm1() -> Dict[str, Any]:
    """Model 2: Little's Law, M/M/1 response curve & bounded queue wait (§3.1–3.2, §6.3)."""
    # §3.1 Little's Law
    inflight_normal = 1_000 * 0.2
    inflight_slow = 1_000 * 2.0

    # §3.2 Textbook M/M/1 (lambda=0.8, mu=0.9)
    textbook_sojourn = 1.0 / (0.9 - 0.8)

    # §3.2 M/M/1 table with S = 10 ms
    s_ms = 10.0
    mm1_rows = [
        {"rho_pct": int(round(rho * 100)), "response_ms": round(s_ms / (1.0 - rho), 2)}
        for rho in (0.50, 0.70, 0.80, 0.90, 0.95, 0.99)
    ]

    # §6.3 Queue wait: c = 100 threads, S = 10 ms
    queue_50_wait_ms = (50.0 / 100.0) * 10.0
    queue_1000_wait_ms = (1_000.0 / 100.0) * 10.0

    return {
        "little_law": {
            "inflight_0_2s": int(inflight_normal),
            "inflight_2_0s": int(inflight_slow),
        },
        "mm1_textbook_sojourn": round(textbook_sojourn, 2),
        "mm1_s10ms_rows": mm1_rows,
        "queue_wait_c100_s10ms": {
            "q50_wait_ms": round(queue_50_wait_ms, 2),
            "q1000_wait_ms": round(queue_1000_wait_ms, 2),
        },
    }


def redundancy_watermarks_and_monthly_report() -> Dict[str, Any]:
    """Model 3: N+2, (r-1)/r watermarks, retry amplification & monthly report (§4, §5.4, §10.2)."""
    # §4.1 N+2
    n_plus_2_util_pct = (10_000.0 / ((10 + 2) * 1_000.0)) * 100.0

    # §4.2 Multi-region hard limits (r-1)/r & target with 90% post-failover cap
    region_rows = [
        {
            "regions": r,
            "hard_limit_pct": round(((r - 1) / r) * 100.0, 2),
            "target_for_90pct_post_failover": round(90.0 * (r - 1) / r, 2),
        }
        for r in (2, 3, 4)
    ]

    # §5.4 3-layer retry amplification (3 retries = 4 attempts per layer)
    retry_attempts = 4 ** 3

    # §10.2 Monthly capacity report (3 regions, multiplier = 1.5)
    report_regions = [
        {"domain": "east_fe", "peak_pct": 60.0, "post_loss_pct": round(60.0 * 1.5, 2)},
        {"domain": "west_fe", "peak_pct": 61.0, "post_loss_pct": round(61.0 * 1.5, 2)},
        {"domain": "north_fe", "peak_pct": 59.0, "post_loss_pct": round(59.0 * 1.5, 2)},
    ]
    db_conn_util_pct = (2_800.0 / 3_000.0) * 100.0
    db_headroom_pct = ((3_000.0 - 2_800.0) / 2_800.0) * 100.0

    return {
        "n_plus_2_peak_util_pct": round(n_plus_2_util_pct, 2),
        "region_watermarks": region_rows,
        "retry_3layers_attempts": retry_attempts,
        "retry_extra_load": retry_attempts - 1,
        "monthly_report": {
            "regions": report_regions,
            "db_conn_util_pct": round(db_conn_util_pct, 2),
            "db_conn_headroom_growth_pct": round(db_headroom_pct, 2),
        },
    }


def adaptive_throttling_and_hpa() -> Dict[str, Any]:
    """Model 4: Client adaptive throttling, Kubernetes HPA formula & Autopilot slack (§7.1–7.2, §8.1–8.2)."""
    # §7.1–7.2 Adaptive throttling: requests=1000, K=2
    requests = 1_000
    k = 2.0
    throttle_rows: List[Dict[str, Any]] = []
    for accepts in (600, 500, 400, 300):
        p_rej = max(0.0, (requests - k * accepts) / (requests + 1.0))
        throttle_rows.append(
            {
                "accepts": accepts,
                "accept_rate_pct": round(accepts / requests * 100.0, 1),
                "p_reject_pct": round(p_rej * 100.0, 2),
            }
        )

    # §8.1 HPA desiredReplicas with 0.1 tolerance (current=4, target=60%)
    def _hpa(current: int, val: float, target: float, tol: float = 0.1) -> Dict[str, Any]:
        ratio = val / target
        skipped = abs(ratio - 1.0) <= tol
        desired = current if skipped else math.ceil(current * ratio)
        return {
            "current_util_pct": val,
            "ratio": round(ratio, 3),
            "skipped_by_tolerance": skipped,
            "desired_replicas": desired,
        }

    hpa_rows = [_hpa(4, v, 60.0) for v in (90.0, 64.0, 59.0, 50.0, 45.0)]

    return {
        "adaptive_throttling": throttle_rows,
        "hpa_scenarios": hpa_rows,
        "autopilot_slack_pct": {"manual": 46, "autopilot": 23, "oom_reduction_factor": 10},
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-10",
        "models": {
            "capacity_table_and_quotas": capacity_table_and_quotas(),
            "queueing_little_and_mm1": queueing_little_and_mm1(),
            "redundancy_watermarks_and_monthly_report": redundancy_watermarks_and_monthly_report(),
            "adaptive_throttling_and_hpa": adaptive_throttling_and_hpa(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["capacity_table_and_quotas"]
    ct = m1["capacity_table"]
    assert ct["total_peak_qps"] == 215_000 and ct["needed_cores"] == 215 and ct["deployed_cores"] == 430
    assert m1["quota_oversubscription"]["top4_quota_sum"] == 13_000
    assert m1["imbalance_waste_pct"] == 30.0
    wm = m1["weighted_request_mix"]
    assert wm["avg_cpu_ms"] == 18.0
    assert abs(wm["qps_100_cores"] - 5555.56) < 0.05  # book prints 5,556
    assert abs(wm["organic_growth_12m_at_2pct_mo"] - 1.2682) < 0.001  # book rounds 1.27x

    m2 = data["models"]["queueing_little_and_mm1"]
    assert m2["little_law"]["inflight_0_2s"] == 200 and m2["little_law"]["inflight_2_0s"] == 2_000
    assert abs(m2["mm1_textbook_sojourn"] - 10.0) < 1e-6
    mm = {r["rho_pct"]: r["response_ms"] for r in m2["mm1_s10ms_rows"]}
    assert mm[50] == 20.0 and abs(mm[70] - 33.33) < 0.05  # book rounds 33 ms
    assert mm[80] == 50.0 and mm[90] == 100.0 and mm[95] == 200.0 and mm[99] == 1000.0
    assert m2["queue_wait_c100_s10ms"]["q50_wait_ms"] == 5.0
    assert m2["queue_wait_c100_s10ms"]["q1000_wait_ms"] == 100.0

    m3 = data["models"]["redundancy_watermarks_and_monthly_report"]
    assert abs(m3["n_plus_2_peak_util_pct"] - 83.33) < 0.05  # book prints 83.3%
    rw = {r["regions"]: r for r in m3["region_watermarks"]}
    assert rw[2]["hard_limit_pct"] == 50.0
    assert abs(rw[3]["hard_limit_pct"] - 66.67) < 0.05  # book prints 66.7%
    assert rw[3]["target_for_90pct_post_failover"] == 60.0
    assert rw[4]["hard_limit_pct"] == 75.0
    assert m3["retry_3layers_attempts"] == 64
    mr = m3["monthly_report"]
    assert [r["post_loss_pct"] for r in mr["regions"]] == [90.0, 91.5, 88.5]
    assert abs(mr["db_conn_util_pct"] - 93.33) < 0.05  # book prints 93.3%

    m4 = data["models"]["adaptive_throttling_and_hpa"]
    th = {r["accepts"]: r["p_reject_pct"] for r in m4["adaptive_throttling"]}
    assert th[600] == 0.0 and th[500] == 0.0
    assert abs(th[400] - 19.98) < 0.05  # book prints ≈20%
    assert abs(th[300] - 39.96) < 0.05  # book prints ≈40%
    hpa = {r["current_util_pct"]: r for r in m4["hpa_scenarios"]}
    assert hpa[90.0]["desired_replicas"] == 6
    assert hpa[64.0]["desired_replicas"] == 4 and hpa[64.0]["skipped_by_tolerance"]
    assert hpa[59.0]["desired_replicas"] == 4 and hpa[59.0]["skipped_by_tolerance"]
    assert hpa[50.0]["desired_replicas"] == 4 and not hpa[50.0]["skipped_by_tolerance"]
    assert hpa[45.0]["desired_replicas"] == 3

    print("SELFTEST PASS: SRE-10 all 4 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["capacity_table_and_quotas"]
    print("=== Model 1: Capacity Table, Quotas & Weighted Mix (§1.4, §2, §12) ===")
    ct = m1["capacity_table"]
    print(
        f"  3-region peak={ct['total_peak_qps']:,} QPS -> {ct['needed_cores']} needed / {ct['deployed_cores']} deployed ({ct['peak_util_pct']}%) | "
        f"Top-4 quota={m1['quota_oversubscription']['top4_quota_sum']:,}/{m1['quota_oversubscription']['global_cpus']:,}"
    )

    m2 = data["models"]["queueing_little_and_mm1"]
    print("\n=== Model 2: Little's Law & M/M/1 Response Curve (S=10ms, §3) ===")
    print(
        f"  Little: 0.2s->{m2['little_law']['inflight_0_2s']} in-flight, 2.0s->{m2['little_law']['inflight_2_0s']} | "
        f"M/M/1 (λ=0.8,μ=0.9)={m2['mm1_textbook_sojourn']}"
    )
    print("  M/M/1 R(ms):", [(r["rho_pct"], r["response_ms"]) for r in m2["mm1_s10ms_rows"]])

    m3 = data["models"]["redundancy_watermarks_and_monthly_report"]
    print("\n=== Model 3: Redundancy Watermarks & Monthly Report (§4, §5.4, §10.2) ===")
    print(
        f"  N+2 util={m3['n_plus_2_peak_util_pct']}% | Retry 4^3={m3['retry_3layers_attempts']} | "
        f"DB conns={m3['monthly_report']['db_conn_util_pct']}%"
    )
    for r in m3["region_watermarks"]:
        print(f"  r={r['regions']}: hard_limit={r['hard_limit_pct']}%, target(90% post-loss)={r['target_for_90pct_post_failover']}%")

    m4 = data["models"]["adaptive_throttling_and_hpa"]
    print("\n=== Model 4: Adaptive Throttling & Kubernetes HPA (§7.1–7.2, §8.1) ===")
    for r in m4["adaptive_throttling"]:
        print(f"  accepts={r['accepts']}/1000 (K=2) -> P_reject={r['p_reject_pct']:.2f}%")
    for r in m4["hpa_scenarios"]:
        print(
            f"  HPA util={r['current_util_pct']:4.1f}%/60% (ratio={r['ratio']:.3f}) -> "
            f"desired={r['desired_replicas']} (skipped={r['skipped_by_tolerance']})"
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
