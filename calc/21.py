#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-21: Cloud-Native Observability (OTel, eBPF & Telemetry Cost).

Covers three quantitative models cited in book/21-cloud-native-observability.md:
  1. Tail-sampling Collector steady-state throughput, instance sizing & buffer memory (§3.2, §10.2).
  2. Prometheus storage multiplication (retention × rate × bytes) & label cardinality explosion (§7.1–7.2, §10.2).
  3. Prometheus remote_write throughput ceiling vs RTT & Dapper sampling latency overhead (§7.4, §8.1, §10.2).

Standard library only. Usage:
  python3 calc/21.py
  python3 calc/21.py --selftest
  python3 calc/21.py --json
"""

from __future__ import annotations

import json
import math
import sys
from typing import Any, Dict, List


def tail_sampling_capacity() -> Dict[str, Any]:
    """Model 1: Tail-sampling processor steady-state throughput, instance sizing & memory (§3.2, §10.2)."""
    num_traces = 50_000
    decision_wait_s = 30.0
    cap_per_instance = num_traces / decision_wait_s  # 1,666.67 traces/s

    sizing_cases = [
        ("1k_no_head", 1_000.0, 1.0),
        ("10k_no_head", 10_000.0, 1.0),
        ("10k_head_10pct", 10_000.0, 0.10),
    ]
    sizing_rows: List[Dict[str, Any]] = []
    for key, raw_tps, head_rate in sizing_cases:
        eff_tps = raw_tps * head_rate
        instances = math.ceil(eff_tps / cap_per_instance - 1e-12)
        sizing_rows.append(
            {
                "key": key,
                "raw_traces_per_s": raw_tps,
                "head_sample_rate": head_rate,
                "effective_traces_per_s": eff_tps,
                "min_instances": instances,
            }
        )

    # §3.2 Buffer memory per instance: 20 spans/trace × 500 bytes = 10 KB × 50,000 = 500 MB
    bytes_per_trace = 20 * 500
    buffer_mb_per_instance = (num_traces * bytes_per_trace) / 1e6

    # §10.2 Example: 3 instances @ 4,000 traces/s -> capacity 5,000 traces/s, watermark 80%
    ex_instances = 3
    ex_rate = 4_000.0
    ex_capacity = ex_instances * cap_per_instance
    ex_watermark_pct = (ex_rate / ex_capacity) * 100.0

    return {
        "defaults": {
            "num_traces": num_traces,
            "decision_wait_s": decision_wait_s,
            "capacity_per_instance_tps": round(cap_per_instance, 2),
            "bytes_per_trace_example": bytes_per_trace,
            "buffer_mb_per_instance": round(buffer_mb_per_instance, 1),
        },
        "sizing_rows": sizing_rows,
        "example_3_instances": {
            "instances": ex_instances,
            "capacity_tps": round(ex_capacity, 1),
            "load_tps": ex_rate,
            "watermark_pct": round(ex_watermark_pct, 1),
        },
    }


def prometheus_storage_and_cardinality() -> Dict[str, Any]:
    """Model 2: Prometheus storage three-factor formula & label cardinality explosion (§7.1–7.2, §10.2)."""
    active_series = 1_000_000
    retention_days = 15
    retention_s = retention_days * 24 * 3600  # 1,296,000 s

    scrape_rows: List[Dict[str, Any]] = []
    for scrape_s in (60, 15):
        samples_per_s = active_series / float(scrape_s)
        disk_1b_gb = (retention_s * samples_per_s * 1.0) / 1e9
        disk_2b_gb = (retention_s * samples_per_s * 2.0) / 1e9
        scrape_rows.append(
            {
                "scrape_interval_s": scrape_s,
                "samples_per_s": round(samples_per_s),
                "disk_low_gb": round(disk_1b_gb, 1),
                "disk_high_gb": round(disk_2b_gb, 1),
            }
        )

    # §7.2 Cardinality: 200 pods × 10 status × 50 paths = 100,000; + 10,000 user_id = 1,000,000,000
    base_series = 200 * 10 * 50
    with_user_id_series = base_series * 10_000

    return {
        "active_series": active_series,
        "retention_days": retention_days,
        "scrape_rows": scrape_rows,
        "scrape_15s_over_60s_x": round(scrape_rows[1]["disk_low_gb"] / scrape_rows[0]["disk_low_gb"], 1),
        "cardinality": {
            "base_pod_status_path_series": base_series,
            "with_10k_user_id_series": with_user_id_series,
            "explosion_factor_x": with_user_id_series // base_series,
        },
    }


def remote_write_and_dapper_overhead() -> Dict[str, Any]:
    """Model 3: Prometheus remote_write throughput ceiling & Dapper sampling latency overhead (§7.4, §8.1)."""
    max_shards = 50
    max_samples_per_send = 2_000
    batch_capacity = max_shards * max_samples_per_send  # 100,000 samples / RTT
    demand_15s_sps = 1_000_000 / 15.0  # 66,666.67 samples/s

    rw_rows: List[Dict[str, Any]] = []
    for rtt_s in (0.1, 1.0):
        ceiling_sps = batch_capacity / rtt_s
        watermark_pct = (demand_15s_sps / ceiling_sps) * 100.0
        rw_rows.append(
            {
                "rtt_s": rtt_s,
                "ceiling_samples_per_s": round(ceiling_sps),
                "watermark_at_15s_1m_series_pct": round(watermark_pct, 1),
            }
        )

    # §8.1 Dapper (2010) Web search cluster sampling latency impact
    dapper_rows = [
        {"sample_rate": "1/1", "latency_delta_pct": 16.30},
        {"sample_rate": "1/2", "latency_delta_pct": 9.40},
        {"sample_rate": "1/16", "latency_delta_pct": 2.12},
        {"sample_rate": "1/1024", "latency_delta_pct": -0.20},
    ]

    return {
        "remote_write": {
            "max_shards": max_shards,
            "max_samples_per_send": max_samples_per_send,
            "demand_15s_1m_series_sps": round(demand_15s_sps),
            "rows": rw_rows,
        },
        "dapper_2010_latency_rows": dapper_rows,
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-21",
        "models": {
            "tail_sampling_capacity": tail_sampling_capacity(),
            "prometheus_storage_and_cardinality": prometheus_storage_and_cardinality(),
            "remote_write_and_dapper_overhead": remote_write_and_dapper_overhead(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["tail_sampling_capacity"]
    assert abs(m1["defaults"]["capacity_per_instance_tps"] - 1666.67) < 0.05  # book prints ~1,667
    assert m1["defaults"]["buffer_mb_per_instance"] == 500.0
    s_by = {r["key"]: r["min_instances"] for r in m1["sizing_rows"]}
    assert s_by["1k_no_head"] == 1 and s_by["10k_no_head"] == 6 and s_by["10k_head_10pct"] == 1
    assert m1["example_3_instances"]["capacity_tps"] == 5000.0
    assert m1["example_3_instances"]["watermark_pct"] == 80.0

    m2 = data["models"]["prometheus_storage_and_cardinality"]
    sc = {r["scrape_interval_s"]: r for r in m2["scrape_rows"]}
    assert sc[60]["samples_per_s"] == 16667 and sc[60]["disk_low_gb"] == 21.6 and sc[60]["disk_high_gb"] == 43.2
    assert sc[15]["samples_per_s"] == 66667 and sc[15]["disk_low_gb"] == 86.4 and sc[15]["disk_high_gb"] == 172.8
    assert m2["scrape_15s_over_60s_x"] == 4.0
    assert m2["cardinality"]["base_pod_status_path_series"] == 100_000
    assert m2["cardinality"]["with_10k_user_id_series"] == 1_000_000_000

    m3 = data["models"]["remote_write_and_dapper_overhead"]
    rw = {r["rtt_s"]: r for r in m3["remote_write"]["rows"]}
    assert rw[0.1]["ceiling_samples_per_s"] == 1_000_000
    assert rw[1.0]["ceiling_samples_per_s"] == 100_000
    assert rw[1.0]["watermark_at_15s_1m_series_pct"] == 66.7
    dp = {r["sample_rate"]: r["latency_delta_pct"] for r in m3["dapper_2010_latency_rows"]}
    assert dp["1/1"] == 16.30 and dp["1/1024"] == -0.20

    print("SELFTEST PASS: SRE-21 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["tail_sampling_capacity"]
    d = m1["defaults"]
    print("=== Model 1: Collector Tail-Sampling Capacity & Buffer Memory (§3.2, §10.2) ===")
    print(
        f"  Default ({d['num_traces']:,} traces / {d['decision_wait_s']:.0f}s): "
        f"{d['capacity_per_instance_tps']:.1f} traces/s/instance, buffer={d['buffer_mb_per_instance']:.0f}MB"
    )
    for r in m1["sizing_rows"]:
        print(f"  {r['key']:<16} eff={r['effective_traces_per_s']:7.0f} tps -> {r['min_instances']} instance(s)")

    m2 = data["models"]["prometheus_storage_and_cardinality"]
    print("\n=== Model 2: Prometheus Storage & Label Cardinality (§7.1–7.2) ===")
    for r in m2["scrape_rows"]:
        print(
            f"  1M series @ {r['scrape_interval_s']:2d}s: {r['samples_per_s']:>6,} samples/s -> "
            f"{r['disk_low_gb']:.1f}–{r['disk_high_gb']:.1f} GB (15d)"
        )
    c = m2["cardinality"]
    print(
        f"  Cardinality: base={c['base_pod_status_path_series']:,} -> "
        f"+10k user_id={c['with_10k_user_id_series']:,} ({c['explosion_factor_x']:,}x)"
    )

    m3 = data["models"]["remote_write_and_dapper_overhead"]
    print("\n=== Model 3: remote_write Ceiling & Dapper Overhead (§7.4, §8.1) ===")
    for r in m3["remote_write"]["rows"]:
        print(
            f"  RTT={r['rtt_s']:3.1f}s -> ceiling={r['ceiling_samples_per_s']:>9,} samples/s "
            f"(15s/1M watermark={r['watermark_at_15s_1m_series_pct']}%)"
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
