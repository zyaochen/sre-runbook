#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-15: Dependency Governance (Timeouts, Retries, Bulkheads & Metastability).

Covers three quantitative models cited in book/15-dependency-governance.md:
  1. Little's Law in-flight concurrency, timeout margin & deadline propagation waste (§1.2, §2.1–2.2).
  2. Retry amplification, gRPC token-bucket throttling, Envoy budgets & jittered backoff (§3–4).
  3. Circuit-breaker window sizing, bulkhead isolation & metastable incident statistics (§6, §8–9).

Standard library only. Usage:
  python3 calc/15.py
  python3 calc/15.py --selftest
  python3 calc/15.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def littles_law_and_deadlines() -> Dict[str, Any]:
    """Model 1: Slow-dependency concurrency explosion, timeout sizing & deadline waste (§1.2, §2.1–2.2)."""
    qps = 1_000.0
    inflight_rows: List[Dict[str, Any]] = []
    for lat_ms in (10.0, 100.0, 1_000.0):
        l_val = qps * (lat_ms / 1000.0)
        inflight_rows.append(
            {
                "latency_ms": lat_ms,
                "in_flight": round(l_val),
                "vs_10ms_x": round(lat_ms / 10.0),
            }
        )

    # §2.1 Timeout = p99.9 * (1 + 20% margin)
    timeout_examples = [
        {"service": "order_db", "p99_ms": 120, "p999_ms": 300, "timeout_ms": round(300 * 1.2)},
        {"service": "reco_svc", "p99_ms": 80, "p999_ms": 200, "timeout_ms": round(200 * 1.2)},
    ]

    # §2.2 Hardcoded deadline waste: A deadline 10s, B starts at 8s, B calls C with 20s hardcoded
    a_deadline_s = 10.0
    b_elapsed_s = 8.0
    propagated_c_s = a_deadline_s - b_elapsed_s  # 2.0 s
    hardcoded_c_s = 20.0
    c_finish_s = b_elapsed_s + hardcoded_c_s     # 28.0 s
    wasted_work_s = c_finish_s - a_deadline_s    # 18.0 s

    return {
        "qps": qps,
        "inflight_rows": inflight_rows,
        "timeout_examples": timeout_examples,
        "deadline_propagation": {
            "a_deadline_s": a_deadline_s,
            "b_elapsed_s": b_elapsed_s,
            "propagated_c_timeout_s": propagated_c_s,
            "hardcoded_c_timeout_s": hardcoded_c_s,
            "hardcoded_c_finish_s": c_finish_s,
            "wasted_work_s": wasted_work_s,
        },
    }


def retry_budgets_and_backoff() -> Dict[str, Any]:
    """Model 2: Multi-layer retry amplification, gRPC token bucket, Envoy budget & backoff (§3–4)."""
    # §3.1–3.2 Amplification & server-wide cap
    three_layer_attempts = (1 + 3) ** 3  # 64
    server_rps = 200
    server_rpm = server_rps * 60         # 12,000
    server_retry_cap_per_min = 60
    server_retry_share_pct = (server_retry_cap_per_min / server_rpm) * 100.0  # 0.5%

    # §3.3 gRPC retry throttling: maxTokens=10, tokenRatio=0.1, pause below 5
    max_tokens = 10.0
    token_ratio = 0.1
    threshold_tokens = max_tokens / 2.0  # 5.0
    critical_fail_rate = token_ratio / (1.0 + token_ratio)  # 0.1/1.1 ≈ 9.09%
    token_rows: List[Dict[str, Any]] = []
    for fail_pct in (1.0, 5.0, 9.0, 20.0, 50.0):
        p = fail_pct / 100.0
        delta = (1.0 - p) * token_ratio - p
        rpcs_to_pause = None if delta >= 0 else round((max_tokens - threshold_tokens) / abs(delta))
        token_rows.append(
            {
                "fail_rate_pct": fail_pct,
                "expected_delta_per_rpc": round(delta, 3),
                "paused": delta < 0,
                "rpcs_to_pause": rpcs_to_pause,
            }
        )

    # §3.4 Envoy retry budget: budget_percent=20%, min_retry_concurrency=3
    envoy_rows = [
        {
            "active_and_pending": n,
            "max_concurrent_retries": max(3, round(n * 0.20)),
        }
        for n in (10, 100, 1_000)
    ]

    # §4.1–4.3 Capped exponential backoff (base=100ms, mult=2, cap=10000ms, 9 retries)
    base_ms = 100
    cap_ms = 10_000
    det_delays = [min(cap_ms, base_ms * (2 ** i)) for i in range(9)]
    full_jitter_exp = [d / 2.0 for d in det_delays]
    grpc_jitter_1s = [1.0 * 0.8, 1.0 * 1.2]

    return {
        "three_layer_attempts": three_layer_attempts,
        "per_request_cap_x": 3.0,
        "per_client_10pct_x": 1.1,
        "server_rpm": server_rpm,
        "server_retry_share_pct": round(server_retry_share_pct, 2),
        "grpc_token_bucket": {
            "max_tokens": max_tokens,
            "token_ratio": token_ratio,
            "pause_threshold": threshold_tokens,
            "critical_fail_rate_pct": round(critical_fail_rate * 100.0, 2),
            "rows": token_rows,
        },
        "envoy_budget_rows": envoy_rows,
        "backoff": {
            "deterministic_ms": det_delays,
            "full_jitter_expected_ms": full_jitter_exp,
            "grpc_1s_jitter_range_s": grpc_jitter_1s,
        },
    }


def circuit_breaker_bulkhead_and_metastable() -> Dict[str, Any]:
    """Model 3: resilience4j windows, bulkhead isolation & metastable incident data (§6, §8–9)."""
    # §6.2 resilience4j defaults: window=100 calls, open=60s
    cb_window = 100
    cb_open_s = 60.0
    cb_rows: List[Dict[str, Any]] = []
    for rps in (5.0, 50.0, 500.0):
        cb_rows.append(
            {
                "rps": rps,
                "window_fill_s": round(cb_window / rps, 2),
                "blocked_during_60s_open": round(rps * cb_open_s),
            }
        )

    # §6.3 Bulkhead: 100 threads, 1000 req/s (100 to X, 900 other @ 20ms)
    pool_size = 100
    x_rps = 100.0
    other_threads = 900.0 * 0.02  # 18
    x_fast_threads = x_rps * 0.01  # 1
    x_slow_need = x_rps * 1.0      # 100
    bulkhead_cap = 20.0
    x_rejected_pct = (1.0 - bulkhead_cap / x_slow_need) * 100.0

    # §8.2 & §9 Metastable statistics & public incidents
    aws_metastable_share_pct = (4.0 / 15.0) * 100.0
    slack_fail_mult = 0.01 / 0.00001  # 99% vs 99.999% -> 1,000x
    slack_provision_min = (8 * 60 + 15) - (6 * 60 + 57)   # 78 min
    slack_degraded_min = (9 * 60 + 15) - (6 * 60 + 57)    # 138 min
    slack_full_min = (10 * 60 + 40) - (6 * 60 + 57)       # 223 min (3.72h)

    return {
        "resilience4j_rows": cb_rows,
        "bulkhead": {
            "pool_size": pool_size,
            "normal_total_threads": round(x_fast_threads + other_threads),
            "slow_no_bulkhead_needed": round(x_slow_need + other_threads),
            "bulkhead_cap": round(bulkhead_cap),
            "remaining_for_others": round(pool_size - bulkhead_cap),
            "other_threads_needed": round(other_threads),
            "x_fast_rejected_pct": round(x_rejected_pct, 1),
        },
        "metastable_and_incidents": {
            "osdi22_incidents": 22,
            "osdi22_orgs": 11,
            "aws_decade_metastable_pct": round(aws_metastable_share_pct, 2),
            "slack_2021_fail_rate_multiplier": round(slack_fail_mult),
            "slack_2021_provision_rec_min": slack_provision_min,
            "slack_2021_degraded_min": slack_degraded_min,
            "slack_2021_full_rec_min": slack_full_min,
            "slack_2021_full_rec_hours": round(slack_full_min / 60.0, 2),
            "roblox_2021_hours": 73,
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-15",
        "models": {
            "littles_law_and_deadlines": littles_law_and_deadlines(),
            "retry_budgets_and_backoff": retry_budgets_and_backoff(),
            "circuit_breaker_bulkhead_and_metastable": circuit_breaker_bulkhead_and_metastable(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["littles_law_and_deadlines"]
    inf = {r["latency_ms"]: r["in_flight"] for r in m1["inflight_rows"]}
    assert inf[10.0] == 10 and inf[100.0] == 100 and inf[1000.0] == 1000
    assert m1["timeout_examples"][0]["timeout_ms"] == 360
    assert m1["timeout_examples"][1]["timeout_ms"] == 240
    dp = m1["deadline_propagation"]
    assert dp["propagated_c_timeout_s"] == 2.0
    assert dp["hardcoded_c_finish_s"] == 28.0
    assert dp["wasted_work_s"] == 18.0

    m2 = data["models"]["retry_budgets_and_backoff"]
    assert m2["three_layer_attempts"] == 64
    assert m2["server_retry_share_pct"] == 0.5
    tb = m2["grpc_token_bucket"]
    assert abs(tb["critical_fail_rate_pct"] - 9.09) < 0.01
    t_by = {r["fail_rate_pct"]: r for r in tb["rows"]}
    assert abs(t_by[1.0]["expected_delta_per_rpc"] - 0.089) < 1e-6
    assert abs(t_by[5.0]["expected_delta_per_rpc"] - 0.045) < 1e-6
    assert abs(t_by[9.0]["expected_delta_per_rpc"] - 0.001) < 1e-6
    assert abs(t_by[20.0]["expected_delta_per_rpc"] - (-0.120)) < 1e-6 and t_by[20.0]["rpcs_to_pause"] == 42
    assert abs(t_by[50.0]["expected_delta_per_rpc"] - (-0.450)) < 1e-6 and t_by[50.0]["rpcs_to_pause"] == 11
    e_by = {r["active_and_pending"]: r["max_concurrent_retries"] for r in m2["envoy_budget_rows"]}
    assert e_by[10] == 3 and e_by[100] == 20 and e_by[1000] == 200
    assert m2["backoff"]["deterministic_ms"] == [100, 200, 400, 800, 1600, 3200, 6400, 10000, 10000]
    assert m2["backoff"]["full_jitter_expected_ms"] == [50, 100, 200, 400, 800, 1600, 3200, 5000, 5000]

    m3 = data["models"]["circuit_breaker_bulkhead_and_metastable"]
    cb_by = {r["rps"]: r for r in m3["resilience4j_rows"]}
    assert cb_by[5.0]["window_fill_s"] == 20.0 and cb_by[5.0]["blocked_during_60s_open"] == 300
    assert cb_by[50.0]["window_fill_s"] == 2.0 and cb_by[50.0]["blocked_during_60s_open"] == 3000
    assert cb_by[500.0]["window_fill_s"] == 0.2 and cb_by[500.0]["blocked_during_60s_open"] == 30000
    bh = m3["bulkhead"]
    assert bh["normal_total_threads"] == 19
    assert bh["slow_no_bulkhead_needed"] == 118
    assert bh["x_fast_rejected_pct"] == 80.0
    mi = m3["metastable_and_incidents"]
    assert abs(mi["aws_decade_metastable_pct"] - 26.67) < 0.05  # book prints ~27%
    assert mi["slack_2021_fail_rate_multiplier"] == 1000
    assert mi["slack_2021_provision_rec_min"] == 78
    assert mi["slack_2021_degraded_min"] == 138
    assert mi["slack_2021_full_rec_min"] == 223 and abs(mi["slack_2021_full_rec_hours"] - 3.72) < 0.01

    print("SELFTEST PASS: SRE-15 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["littles_law_and_deadlines"]
    print("=== Model 1: Little's Law & Deadline Propagation (§1.2, §2.1–2.2) ===")
    for r in m1["inflight_rows"]:
        print(f"  1,000 req/s @ {r['latency_ms']:6.0f}ms -> L={r['in_flight']:4d} ({r['vs_10ms_x']}x)")
    dp = m1["deadline_propagation"]
    print(
        f"  Deadline waste: A={dp['a_deadline_s']:.0f}s, B elapsed={dp['b_elapsed_s']:.0f}s, "
        f"hardcoded C=20s -> finishes @ {dp['hardcoded_c_finish_s']:.0f}s (wasted {dp['wasted_work_s']:.0f}s)"
    )

    m2 = data["models"]["retry_budgets_and_backoff"]
    print("\n=== Model 2: Retry Amplification, Token Bucket & Backoff (§3–4) ===")
    tb = m2["grpc_token_bucket"]
    print(
        f"  3-layer retries={m2['three_layer_attempts']}x | "
        f"gRPC token bucket critical p*={tb['critical_fail_rate_pct']}%"
    )
    for r in tb["rows"]:
        pause_txt = f"pause in ~{r['rpcs_to_pause']} RPCs" if r["paused"] else "active"
        print(f"    fail={r['fail_rate_pct']:4.0f}% -> delta={r['expected_delta_per_rpc']:+.3f}/RPC ({pause_txt})")

    m3 = data["models"]["circuit_breaker_bulkhead_and_metastable"]
    print("\n=== Model 3: Circuit Breaker, Bulkhead & Metastable Incidents (§6, §8–9) ===")
    for r in m3["resilience4j_rows"]:
        print(f"  resilience4j @ {r['rps']:5.0f} rps: fill={r['window_fill_s']:4.1f}s, 60s open blocks {r['blocked_during_60s_open']:,}")
    bh = m3["bulkhead"]
    mi = m3["metastable_and_incidents"]
    print(
        f"  Bulkhead: 100 pool, X slow needs 118 (exhausted) -> cap 20 rejects {bh['x_fast_rejected_pct']:.0f}% of X, saves 90% others"
    )
    print(
        f"  OSDI 2022 AWS metastable={mi['aws_decade_metastable_pct']}% | "
        f"Slack 2021={mi['slack_2021_full_rec_min']}m ({mi['slack_2021_full_rec_hours']}h) | Roblox={mi['roblox_2021_hours']}h"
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
