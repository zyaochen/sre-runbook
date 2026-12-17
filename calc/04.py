#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-04: Troubleshooting with USE/RED, Profiling & Root-Cause Analysis.

Covers three quantitative models cited in book/04-troubleshooting.md:
  1. Tail latency fan-out amplification & cross-instance p99 averaging trap (§7.1, §7.5).
  2. Coordinated omission: closed-loop benchmark vs wrk2 scheduled-send correction (§8.3).
  3. Container CFS CPU throttling wall-clock stretch & CrashLoopBackOff backoff table (§10.2, §10.4–10.5).

Standard library only. Usage:
  python3 calc/04.py
  python3 calc/04.py --selftest
  python3 calc/04.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def _upper_rank_percentile(sorted_vals: List[float], pct: float) -> float:
    """Zero-based rank index int(pct/100 * n), matching the book's wrk2 table."""
    idx = max(0, min(len(sorted_vals) - 1, int(pct / 100.0 * len(sorted_vals))))
    return sorted_vals[idx]


def tail_fanout_and_percentile_trap() -> Dict[str, Any]:
    """Model 1: Tail latency fan-out amplification & p99 averaging trap (§7.1, §7.5)."""
    fanout_cases = [
        ("fanout_100_1pct", 100, 0.01),
        ("fanout_2000_0.01pct", 2000, 1e-4),
        ("fanout_50_1pct", 50, 0.01),
    ]
    fanout_rows: List[Dict[str, Any]] = []
    for key, n, p in fanout_cases:
        p_slow = (1.0 - (1.0 - p) ** n) * 100.0
        fanout_rows.append(
            {"key": key, "fanout": n, "leaf_slow_pct": p * 100.0, "req_slow_pct": round(p_slow, 2)}
        )

    # §7.5: Instance A (900 req @ 20 ms, p99=20 ms) + Instance B (80 @ 20 ms, 20 @ 1000 ms, p99=1000 ms)
    inst_a = [20.0] * 900
    inst_b = [20.0] * 80 + [1000.0] * 20
    p99_a = _upper_rank_percentile(sorted(inst_a), 99.0)
    p99_b = _upper_rank_percentile(sorted(inst_b), 99.0)
    naive_mean_p99 = (p99_a + p99_b) / 2.0
    merged = sorted(inst_a + inst_b)
    true_merged_p99 = _upper_rank_percentile(merged, 99.0)

    return {
        "fanout_rows": fanout_rows,
        "percentile_trap": {
            "p99_a_ms": p99_a,
            "p99_b_ms": p99_b,
            "naive_avg_p99_ms": naive_mean_p99,
            "true_merged_p99_ms": true_merged_p99,
            "error_factor": round(true_merged_p99 / naive_mean_p99, 3),
        },
    }


def coordinated_omission_comparison() -> Dict[str, Any]:
    """Model 2: 100s @ 10ms interval with 1s stall — closed-loop vs wrk2 (§8.3)."""
    # Closed-loop: 9,900 samples at 10ms + 1 stalled sample at 1,000ms = 9,901 samples
    closed = sorted([10.0] * 9900 + [1000.0])
    closed_gt100_pct = sum(1 for x in closed if x > 100.0) / len(closed) * 100.0

    # wrk2 corrected: 9,900 at 10ms + 100 stalled samples from 1,000ms down to 10ms step -10ms
    stalled = [1000.0 - 10.0 * i for i in range(100)]
    wrk2 = sorted([10.0] * 9900 + stalled)
    wrk2_gt100_count = sum(1 for x in wrk2 if x > 100.0)
    wrk2_gt100_pct = wrk2_gt100_count / len(wrk2) * 100.0

    return {
        "closed_loop": {
            "samples": len(closed),
            "p99_ms": _upper_rank_percentile(closed, 99.0),
            "p999_ms": _upper_rank_percentile(closed, 99.9),
            "gt_100ms_pct": round(closed_gt100_pct, 4),
        },
        "wrk2_corrected": {
            "samples": len(wrk2),
            "p99_ms": _upper_rank_percentile(wrk2, 99.0),
            "p995_ms": _upper_rank_percentile(wrk2, 99.5),
            "p999_ms": _upper_rank_percentile(wrk2, 99.9),
            "gt_100ms_count": wrk2_gt100_count,
            "gt_100ms_pct": round(wrk2_gt100_pct, 4),
        },
    }


def container_throttling_and_backoff() -> Dict[str, Any]:
    """Model 3: CFS 0.5-core throttling timeline & CrashLoopBackOff schedule (§10.2, §10.4–10.5)."""
    period_ms = 100.0
    limit_cores = 0.5
    quota_ms = period_ms * limit_cores  # 50 ms
    threads = 4
    run_wall_4t_ms = quota_ms / threads              # 12.5 ms
    wait_wall_4t_ms = period_ms - run_wall_4t_ms     # 87.5 ms

    # Single thread requiring 60 ms CPU: 50ms run + 50ms wait + 10ms run = 110ms
    single_need_ms = 60.0
    single_wait_ms = period_ms - quota_ms
    single_wall_ms = single_need_ms + single_wait_ms

    # Host CPU illusion on 32-core host
    host_cores = 32
    host_cpu_pct = (limit_cores / host_cores) * 100.0

    # CrashLoopBackOff restarts 1..7 (§10.4)
    delays = [0, 10, 20, 40, 80, 160, 300]
    backoff_rows: List[Dict[str, int]] = []
    cum = 0
    for idx, d in enumerate(delays, start=1):
        cum += d
        backoff_rows.append({"restart": idx, "wait_s": d, "cumulative_s": cum})

    return {
        "cfs_throttling": {
            "period_ms": period_ms,
            "limit_cores": limit_cores,
            "quota_ms": quota_ms,
            "four_threads_run_ms": run_wall_4t_ms,
            "four_threads_wait_ms": wait_wall_4t_ms,
            "single_60ms_wall_ms": single_wall_ms,
            "host_32c_util_pct": round(host_cpu_pct, 2),
            "example_throttle_ratio_pct": round(60.0 / 100.0 * 100.0, 1),
        },
        "crashloop_backoff": backoff_rows,
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-04",
        "models": {
            "tail_fanout_and_percentile_trap": tail_fanout_and_percentile_trap(),
            "coordinated_omission_comparison": coordinated_omission_comparison(),
            "container_throttling_and_backoff": container_throttling_and_backoff(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["tail_fanout_and_percentile_trap"]
    fo = {r["key"]: r["req_slow_pct"] for r in m1["fanout_rows"]}
    assert abs(fo["fanout_100_1pct"] - 63.40) < 0.02
    assert abs(fo["fanout_2000_0.01pct"] - 18.13) < 0.05  # book rounds 18.1%
    assert abs(fo["fanout_50_1pct"] - 39.50) < 0.02
    pt = m1["percentile_trap"]
    assert pt["naive_avg_p99_ms"] == 510.0
    assert pt["true_merged_p99_ms"] == 1000.0

    m2 = data["models"]["coordinated_omission_comparison"]
    cl, w2 = m2["closed_loop"], m2["wrk2_corrected"]
    assert cl["samples"] == 9901 and cl["p999_ms"] == 10.0
    assert abs(cl["gt_100ms_pct"] - 0.0101) < 0.001  # book rounds 0.01%
    assert w2["samples"] == 10000 and w2["p99_ms"] == 10.0
    assert w2["p995_ms"] == 510.0 and w2["p999_ms"] == 910.0
    assert w2["gt_100ms_count"] == 90 and abs(w2["gt_100ms_pct"] - 0.90) < 1e-6

    m3 = data["models"]["container_throttling_and_backoff"]
    cfs = m3["cfs_throttling"]
    assert cfs["four_threads_run_ms"] == 12.5 and cfs["four_threads_wait_ms"] == 87.5
    assert cfs["single_60ms_wall_ms"] == 110.0
    assert abs(cfs["host_32c_util_pct"] - 1.56) < 0.05  # book rounds ~1.6%
    bk = m3["crashloop_backoff"]
    assert [r["cumulative_s"] for r in bk] == [0, 10, 30, 70, 150, 310, 610]

    print("SELFTEST PASS: SRE-04 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["tail_fanout_and_percentile_trap"]
    print("=== Model 1: Fan-out Amplification & p99 Averaging Trap (§7.1, §7.5) ===")
    for r in m1["fanout_rows"]:
        print(f"  {r['key']:<20}: N={r['fanout']:4d}, p={r['leaf_slow_pct']:5.2f}% -> {r['req_slow_pct']:5.2f}% slow")
    pt = m1["percentile_trap"]
    print(f"  p99 trap: naive_avg={pt['naive_avg_p99_ms']:.0f}ms vs true_merged={pt['true_merged_p99_ms']:.0f}ms")

    m2 = data["models"]["coordinated_omission_comparison"]
    print("\n=== Model 2: Coordinated Omission (100s @ 10ms, 1s stall, §8.3) ===")
    cl, w2 = m2["closed_loop"], m2["wrk2_corrected"]
    print(
        f"  Closed-loop: n={cl['samples']}, p99={cl['p99_ms']:.0f}ms, p99.9={cl['p999_ms']:.0f}ms, >100ms={cl['gt_100ms_pct']:.4f}%"
    )
    print(
        f"  wrk2       : n={w2['samples']}, p99={w2['p99_ms']:.0f}ms, p99.5={w2['p995_ms']:.0f}ms, "
        f"p99.9={w2['p999_ms']:.0f}ms, >100ms={w2['gt_100ms_pct']:.2f}%"
    )

    m3 = data["models"]["container_throttling_and_backoff"]
    cfs = m3["cfs_throttling"]
    print("\n=== Model 3: CFS CPU Throttling & CrashLoopBackOff (§10.2, §10.4) ===")
    print(
        f"  0.5c limit (50ms/100ms): 4 threads run {cfs['four_threads_run_ms']}ms / wait {cfs['four_threads_wait_ms']}ms | "
        f"60ms req -> {cfs['single_60ms_wall_ms']}ms wall | 32c host shows {cfs['host_32c_util_pct']}%"
    )
    print("  CrashLoopBackOff cumulative seconds:", [r["cumulative_s"] for r in m3["crashloop_backoff"]])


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
