#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-05: Observability Signals, Cardinality, Sampling & Freshness.

Covers four quantitative models cited in book/05-observability.md:
  1. Label cardinality explosion, Prometheus storage & Gorilla/Monarch compression (§3, §9).
  2. Latency mean vs p99, native histogram bucket counts & cross-instance p99 trap (§4).
  3. Log/trace volume, OTel tail-sampling throughput, Horvitz-Thompson RSE & profiling (§5–8).
  4. Alerting pipeline freshness delay & error-budget share (§10.2–10.3).

Standard library only. Usage:
  python3 calc/05.py
  python3 calc/05.py --selftest
  python3 calc/05.py --json
"""

from __future__ import annotations

import json
import math
import sys
from typing import Any, Dict, List


def cardinality_and_storage() -> Dict[str, Any]:
    """Model 1: Label cardinality, 15-day Prometheus storage & Gorilla/Monarch ratios (§3, §9)."""
    per_pod = 50 * 5 * 10  # 2,500
    base_series = per_pod * 200  # 500,000
    series_10k_users = base_series * 10_000    # 5e9
    series_100k_users = base_series * 100_000  # 5e10

    retention_s = 15 * 86_400  # 1,296,000 s
    scrape_s = 15.0

    def _storage_gb(series: int, bytes_per_sample: float) -> float:
        samples_per_s = series / scrape_s
        return (retention_s * samples_per_s * bytes_per_sample) / 1e9

    gorilla_ratio = 16.0 / 1.37
    monarch_raw = 10_000 * 100
    monarch_agg = 100

    return {
        "per_pod_series": per_pod,
        "base_series": base_series,
        "series_10k_users": series_10k_users,
        "series_100k_users": series_100k_users,
        "base_samples_per_s": round(base_series / scrape_s, 2),
        "base_storage_gb_range": [round(_storage_gb(base_series, 1.0), 2), round(_storage_gb(base_series, 2.0), 2)],
        "users_10k_storage_tb_range": [round(_storage_gb(series_10k_users, 1.0) / 1e3, 2), round(_storage_gb(series_10k_users, 2.0) / 1e3, 2)],
        "users_100k_storage_pb_range": [round(_storage_gb(series_100k_users, 1.0) / 1e6, 2), round(_storage_gb(series_100k_users, 2.0) / 1e6, 2)],
        "gorilla_compression_ratio": round(gorilla_ratio, 2),
        "monarch_preagg_reduction": monarch_raw // monarch_agg,
    }


def latency_histograms_and_p99() -> Dict[str, Any]:
    """Model 2: Mean vs p99, native histogram buckets & cross-instance p99 merge (§4.1, §4.3–4.4)."""
    # §4.1: 989 * 10ms + 11 * 2000ms
    vals = [10.0] * 989 + [2000.0] * 11
    mean_ms = sum(vals) / len(vals)
    p99_ms = sorted(vals)[(len(vals) * 99 + 99) // 100 - 1]

    # §4.3: Native histogram bucket counts across 4 decades (1ms..10s)
    b_per_dec_109 = math.log(10.0) / math.log(1.09)
    b_4dec_109 = b_per_dec_109 * 4.0
    factor_schema3 = 2.0 ** (1.0 / 8.0)
    b_per_dec_s3 = math.log(10.0) / math.log(factor_schema3)
    b_4dec_s3 = b_per_dec_s3 * 4.0

    # §4.4: Instance A ([10]*985 + [1000]*15) & Instance B ([20]*100)
    a = [10.0] * 985 + [1000.0] * 15
    b = [20.0] * 100

    def _p99(xs: List[float]) -> float:
        return sorted(xs)[(len(xs) * 99 + 99) // 100 - 1]

    p99_a, p99_b = _p99(a), _p99(b)
    naive_avg = (p99_a + p99_b) / 2.0
    merged_p99 = _p99(a + b)

    return {
        "mean_vs_p99": {"mean_ms": round(mean_ms, 2), "p99_ms": p99_ms},
        "native_histogram": {
            "factor_1_09_per_decade": round(b_per_dec_109, 2),
            "factor_1_09_4decades": round(b_4dec_109, 1),
            "schema3_factor": round(factor_schema3, 4),
            "schema3_per_decade": round(b_per_dec_s3, 2),
            "schema3_4decades": round(b_4dec_s3, 1),
        },
        "two_instance_p99": {
            "p99_a_ms": p99_a,
            "p99_b_ms": p99_b,
            "naive_avg_ms": naive_avg,
            "merged_p99_ms": merged_p99,
            "slow_share_pct": round(15.0 / 1100.0 * 100.0, 2),
        },
    }


def logs_traces_sampling_and_profiling() -> Dict[str, Any]:
    """Model 3: Log/trace volume, OTel tail sampling, Horvitz-Thompson RSE & profiling (§5–8)."""
    # §5.4 Logs: 5,000 req/s * 500 B
    log_gb_day = (5_000 * 500 * 86_400) / 1e9
    log_tb_7d = log_gb_day * 7.0 / 1e3
    log_tb_30d = log_gb_day * 30.0 / 1e3

    # §6.3 Traces: 100 spans * 426 B = 42.6 KB/trace; 10,000 req/s
    trace_kb = (100 * 426) / 1e3
    trace_mb_s = (10_000 * 100 * 426) / 1e6
    trace_tb_day = (trace_mb_s * 86_400) / 1e6

    # §7.2 Tail sampling: 50,000 traces / 30 s
    collector_cap_tps = 50_000.0 / 30.0
    full_100k_collectors = 100_000.0 / collector_cap_tps
    head_1024_tps = 100_000.0 / 1024.0

    # §7.4 Horvitz-Thompson RSE: p=1%, N=1000 -> k=10
    rse_1pct_1000 = math.sqrt((1.0 - 0.01) / (0.01 * 1000.0)) * 100.0
    # §8.2 Continuous profiling: 99 Hz * 60s = 5,940 samples
    prof_samples = 99 * 60
    prof_30pct = prof_samples * 0.30
    prof_0_1pct = prof_samples * 0.001
    prof_0_1pct_rse = math.sqrt((1.0 - 0.001) / prof_0_1pct) * 100.0

    return {
        "logs_5k_rps": {
            "gb_per_day": round(log_gb_day, 2),
            "tb_7d": round(log_tb_7d, 3),
            "tb_30d": round(log_tb_30d, 2),
        },
        "traces_10k_rps": {
            "kb_per_trace": round(trace_kb, 2),
            "mb_per_s": round(trace_mb_s, 2),
            "tb_per_day": round(trace_tb_day, 2),
        },
        "tail_sampling": {
            "collector_cap_tps": round(collector_cap_tps, 2),
            "collectors_for_100k_rps": round(full_100k_collectors, 1),
            "after_head_1_1024_tps": round(head_1024_tps, 2),
        },
        "sampling_rse_1pct_1000_pct": round(rse_1pct_1000, 2),
        "profiling_99hz_60s": {
            "total_samples": prof_samples,
            "samples_at_30pct": round(prof_30pct, 1),
            "samples_at_0_1pct": round(prof_0_1pct, 2),
            "rse_at_0_1pct_pct": round(prof_0_1pct_rse, 1),
        },
    }


def alert_freshness_delay() -> Dict[str, Any]:
    """Model 4: Worst-case alert pipeline latency & 99.9% budget share (§10.2–10.3)."""
    budget_min = 43.2
    configs = [
        ("common", 15, 15, 120),
        ("cost_saving", 60, 60, 120),
        ("fast", 15, 15, 0),
    ]
    rows: List[Dict[str, Any]] = []
    for key, scrape_s, eval_s, for_s in configs:
        total_s = scrape_s + eval_s + for_s
        total_min = total_s / 60.0
        rows.append(
            {
                "key": key,
                "scrape_s": scrape_s,
                "eval_s": eval_s,
                "for_s": for_s,
                "worst_delay_s": total_s,
                "worst_delay_min": round(total_min, 2),
                "budget_share_999_pct": round((total_min / budget_min) * 100.0, 2),
            }
        )
    return {"budget_999_min": budget_min, "rows": rows}


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-05",
        "models": {
            "cardinality_and_storage": cardinality_and_storage(),
            "latency_histograms_and_p99": latency_histograms_and_p99(),
            "logs_traces_sampling_and_profiling": logs_traces_sampling_and_profiling(),
            "alert_freshness_delay": alert_freshness_delay(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["cardinality_and_storage"]
    assert m1["per_pod_series"] == 2_500
    assert m1["base_series"] == 500_000
    assert m1["series_100k_users"] == 50_000_000_000
    assert m1["base_storage_gb_range"] == [43.2, 86.4]
    assert m1["users_10k_storage_tb_range"] == [432.0, 864.0]
    assert m1["users_100k_storage_pb_range"] == [4.32, 8.64]
    assert abs(m1["gorilla_compression_ratio"] - 11.68) < 0.05  # book prints ~11.7 / 12x
    assert m1["monarch_preagg_reduction"] == 10_000

    m2 = data["models"]["latency_histograms_and_p99"]
    assert abs(m2["mean_vs_p99"]["mean_ms"] - 31.89) < 0.01
    assert m2["mean_vs_p99"]["p99_ms"] == 2000.0
    assert abs(m2["native_histogram"]["factor_1_09_4decades"] - 106.9) < 0.5  # book rounds ~107
    assert abs(m2["native_histogram"]["schema3_4decades"] - 106.3) < 0.5     # book rounds ~106
    t2 = m2["two_instance_p99"]
    assert t2["naive_avg_ms"] == 510.0 and t2["merged_p99_ms"] == 1000.0

    m3 = data["models"]["logs_traces_sampling_and_profiling"]
    assert abs(m3["logs_5k_rps"]["gb_per_day"] - 216.0) < 1e-6
    assert abs(m3["logs_5k_rps"]["tb_7d"] - 1.512) < 0.005  # book prints ~1.5 TB
    assert abs(m3["logs_5k_rps"]["tb_30d"] - 6.48) < 0.01   # book prints ~6.5 TB
    assert abs(m3["traces_10k_rps"]["tb_per_day"] - 36.81) < 0.05  # book prints ~36.8 TB
    assert abs(m3["tail_sampling"]["collector_cap_tps"] - 1666.67) < 0.1
    assert abs(m3["tail_sampling"]["collectors_for_100k_rps"] - 60.0) < 0.1
    assert abs(m3["tail_sampling"]["after_head_1_1024_tps"] - 97.66) < 0.1  # book prints ~97.7
    assert abs(m3["sampling_rse_1pct_1000_pct"] - 31.46) < 0.1  # book rounds ~32%
    assert m3["profiling_99hz_60s"]["total_samples"] == 5940
    assert abs(m3["profiling_99hz_60s"]["samples_at_30pct"] - 1782.0) < 1e-6

    m4 = {r["key"]: r for r in data["models"]["alert_freshness_delay"]["rows"]}
    assert m4["common"]["worst_delay_s"] == 150
    assert abs(m4["common"]["budget_share_999_pct"] - 5.79) < 0.05  # book prints ~5.8%
    assert m4["cost_saving"]["worst_delay_s"] == 240
    assert m4["fast"]["worst_delay_s"] == 30

    print("SELFTEST PASS: SRE-05 all 4 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["cardinality_and_storage"]
    print("=== Model 1: Cardinality & Prometheus Storage (§3, §9) ===")
    print(
        f"  Base={m1['base_series']:,} series -> {m1['base_storage_gb_range']} GB/15d | "
        f"+100k user_id={m1['series_100k_users']:,} -> {m1['users_100k_storage_pb_range']} PB/15d"
    )
    print(
        f"  Gorilla={m1['gorilla_compression_ratio']}x compression | "
        f"Monarch drop-pod={m1['monarch_preagg_reduction']:,}x reduction"
    )

    m2 = data["models"]["latency_histograms_and_p99"]
    print("\n=== Model 2: Latency Histograms & p99 Merging (§4) ===")
    print(
        f"  Mean={m2['mean_vs_p99']['mean_ms']}ms vs p99={m2['mean_vs_p99']['p99_ms']}ms | "
        f"Two-instance naive={m2['two_instance_p99']['naive_avg_ms']}ms vs merged={m2['two_instance_p99']['merged_p99_ms']}ms"
    )

    m3 = data["models"]["logs_traces_sampling_and_profiling"]
    print("\n=== Model 3: Logs, Traces, Tail Sampling & Profiling (§5–8) ===")
    print(
        f"  Logs={m3['logs_5k_rps']['gb_per_day']} GB/d (30d={m3['logs_5k_rps']['tb_30d']} TB) | "
        f"Traces={m3['traces_10k_rps']['tb_per_day']} TB/d"
    )
    print(
        f"  Tail sampling cap={m3['tail_sampling']['collector_cap_tps']}/s (~{m3['tail_sampling']['collectors_for_100k_rps']} collectors @ 100k rps) | "
        f"RSE(1%,1000)={m3['sampling_rse_1pct_1000_pct']}%"
    )

    m4 = data["models"]["alert_freshness_delay"]
    print("\n=== Model 4: Alert Freshness Pipeline Delay (§10.2–10.3) ===")
    for r in m4["rows"]:
        print(
            f"  {r['key']:<12}: {r['worst_delay_s']:3d}s ({r['worst_delay_min']:.2f}m) = "
            f"{r['budget_share_999_pct']:.2f}% of 99.9% monthly budget"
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
