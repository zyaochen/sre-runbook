#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-19: Traffic Governance Offloading (Service Mesh & Gateway API).

Covers three quantitative models cited in book/19-traffic-mesh-gateway.md:
  1. Retry timeout chain, multi-layer multiplication & Linkerd retry budget (§5.1, §6.2–6.4).
  2. Envoy circuit breaking, outlier ejection backoff & panic threshold (§7.1–7.4).
  3. Sidecar vs ambient data-plane CPU/memory overhead, EndpointSlices & timelines (§4.3, §9–10).

Standard library only. Usage:
  python3 calc/19.py
  python3 calc/19.py --selftest
  python3 calc/19.py --json
"""

from __future__ import annotations

import datetime
import json
import math
import sys
from typing import Any, Dict, List


def retries_timeouts_and_budgets() -> Dict[str, Any]:
    """Model 1: Effective attempts under timeout chain, layer multiplication & Linkerd budget (§6.2–6.4)."""
    # §6.2 Effective attempts = min(1 + retries, floor(overall_timeout / per_try_timeout))
    timeout_cases = [
        ("istio_10s_2s_r3", 3, 2.0, 10.0),
        ("truncated_5s_2s_r3", 3, 2.0, 5.0),
        ("checkout_2_5s_0_5s", 4, 0.5, 2.5),
    ]
    timeout_rows: List[Dict[str, Any]] = []
    for key, retries, per_try_s, overall_s in timeout_cases:
        eff_attempts = min(1 + retries, math.floor(overall_s / per_try_s + 1e-9))
        timeout_rows.append(
            {
                "key": key,
                "configured_retries": retries,
                "per_try_s": per_try_s,
                "overall_s": overall_s,
                "effective_attempts": eff_attempts,
                "effective_complete_retries": max(0, eff_attempts - 1),
            }
        )

    # §6.3 Multi-layer worst-case attempts
    layer_rows = [
        {"config": "no_retry", "worst_attempts": 1},
        {"config": "app_3", "worst_attempts": 4},
        {"config": "app_3_plus_mesh_3", "worst_attempts": 4 ** 2},
        {"config": "gw_3_plus_mesh_3_plus_app_3", "worst_attempts": 4 ** 3},
    ]

    # §6.4 Linkerd default retry budget: +20% + 10 free retries/s
    linkerd_rows: List[Dict[str, Any]] = []
    for rps in (10, 100, 1_000):
        retry_cap = 0.20 * rps + 10.0
        total_mult = (rps + retry_cap) / float(rps)
        linkerd_rows.append(
            {
                "origin_rps": rps,
                "retry_cap_rps": round(retry_cap, 1),
                "total_load_multiplier": round(total_mult, 2),
            }
        )

    return {
        "timeout_rows": timeout_rows,
        "layer_rows": layer_rows,
        "linkerd_budget_rows": linkerd_rows,
    }


def circuit_breaking_outlier_and_panic() -> Dict[str, Any]:
    """Model 2: Istio circuit-breaking example, outlier ejection backoff & panic threshold (§7.1–7.4)."""
    # §7.1 Istio example (maxConnections=1, http1MaxPendingRequests=1)
    cb_c2 = {"concurrency": 2, "requests": 20, "ok": 17, "ok_pct": round(17 / 20 * 100.0, 1), "err_503_pct": round(3 / 20 * 100.0, 1)}
    cb_c3 = {"concurrency": 3, "requests": 30, "ok": 11, "ok_pct": round(11 / 30 * 100.0, 1), "err_503_pct": round(19 / 30 * 100.0, 1)}

    # §7.2 Outlier ejection duration = min(max_ejection_time, base * consecutive_ejections)
    base_min = 3
    envoy_default_max_min = 5  # 300 s
    ejection_uncapped_min = [base_min * k for k in range(1, 5)]
    ejection_default_capped_min = [min(envoy_default_max_min, base_min * k) for k in range(1, 5)]

    # §7.4 Panic threshold (default 50%) on 10 hosts
    panic_threshold_pct = 50.0
    panic_rows: List[Dict[str, Any]] = []
    for ejected in (3, 5, 6):
        healthy_pct = ((10 - ejected) / 10.0) * 100.0
        panic_rows.append(
            {
                "ejected_of_10": ejected,
                "healthy_pct": healthy_pct,
                "panic_mode": healthy_pct < panic_threshold_pct,
            }
        )

    return {
        "envoy_default_max_connections": 1024,
        "istio_cb_examples": [cb_c2, cb_c3],
        "outlier_ejection": {
            "base_min": base_min,
            "default_max_min": envoy_default_max_min,
            "uncapped_schedule_min": ejection_uncapped_min,
            "default_capped_schedule_min": ejection_default_capped_min,
        },
        "panic_rows": panic_rows,
    }


def dataplane_overhead_and_timelines() -> Dict[str, Any]:
    """Model 3: Istio 1.24 sidecar vs ambient CPU/memory, EndpointSlices & ecosystem spans (§4.3, §9–10)."""
    # §9.2 Per-1000-RPS single proxy: sidecar 0.20 vCPU / 60 MB; waypoint 0.25 / 60 MB; ztunnel 0.06 / 12 MB
    sidecar_path_cpu = 2 * 0.20          # 0.40 vCPU
    ambient_l4_cpu = 2 * 0.06            # 0.12 vCPU
    ambient_l7_cpu = 2 * 0.06 + 0.25     # 0.37 vCPU
    cluster_krps = 30.0                  # 30,000 RPS

    mem_sidecar_200_pods_mb = 200 * 60   # 12,000 MB
    mem_ztunnel_20_nodes_mb = 20 * 12    # 240 MB

    # §10.2 EndpointSlices default 100 endpoints/slice -> 1,000 Pods = 10 slices
    endpoint_slices_1000_pods = math.ceil(1_000 / 100)

    # §4.3 CVE-2025-1974 (2025-03-24) -> ingress-nginx retirement announcement (2025-11-11)
    cve_to_retire_days = (datetime.date(2025, 11, 11) - datetime.date(2025, 3, 24)).days  # 232 days
    # §9.1 Ambient announced 2022-09 -> GA 2024-11 = 26 months
    ambient_ga_months = (2024 - 2022) * 12 + (11 - 9)

    return {
        "cpu_per_1k_rps": {
            "sidecar_vcpu": round(sidecar_path_cpu, 2),
            "ambient_l4_vcpu": round(ambient_l4_cpu, 2),
            "ambient_l7_vcpu": round(ambient_l7_cpu, 2),
            "sidecar_over_ambient_l4_x": round(sidecar_path_cpu / ambient_l4_cpu, 2),
            "sidecar_minus_ambient_l7_vcpu": round(sidecar_path_cpu - ambient_l7_cpu, 2),
        },
        "cluster_30k_rps_vcpu": {
            "sidecar": round(sidecar_path_cpu * cluster_krps, 1),
            "ambient_l4": round(ambient_l4_cpu * cluster_krps, 1),
            "ambient_l7": round(ambient_l7_cpu * cluster_krps, 1),
        },
        "memory_comparison_mb": {
            "sidecar_200_pods": mem_sidecar_200_pods_mb,
            "ztunnel_20_nodes": mem_ztunnel_20_nodes_mb,
            "ratio_x": round(mem_sidecar_200_pods_mb / mem_ztunnel_20_nodes_mb, 1),
        },
        "endpoint_slices_1000_pods": endpoint_slices_1000_pods,
        "cve_to_retirement_days": cve_to_retire_days,
        "ambient_to_ga_months": ambient_ga_months,
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-19",
        "models": {
            "retries_timeouts_and_budgets": retries_timeouts_and_budgets(),
            "circuit_breaking_outlier_and_panic": circuit_breaking_outlier_and_panic(),
            "dataplane_overhead_and_timelines": dataplane_overhead_and_timelines(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["retries_timeouts_and_budgets"]
    t_by = {r["key"]: r for r in m1["timeout_rows"]}
    assert t_by["istio_10s_2s_r3"]["effective_attempts"] == 4
    assert t_by["truncated_5s_2s_r3"]["effective_attempts"] == 2 and t_by["truncated_5s_2s_r3"]["effective_complete_retries"] == 1
    assert t_by["checkout_2_5s_0_5s"]["effective_attempts"] == 5
    l_by = {r["config"]: r["worst_attempts"] for r in m1["layer_rows"]}
    assert l_by["app_3_plus_mesh_3"] == 16 and l_by["gw_3_plus_mesh_3_plus_app_3"] == 64
    lk = {r["origin_rps"]: r for r in m1["linkerd_budget_rows"]}
    assert lk[10]["retry_cap_rps"] == 12.0 and lk[10]["total_load_multiplier"] == 2.2
    assert lk[100]["retry_cap_rps"] == 30.0 and lk[100]["total_load_multiplier"] == 1.3
    assert lk[1000]["retry_cap_rps"] == 210.0 and lk[1000]["total_load_multiplier"] == 1.21

    m2 = data["models"]["circuit_breaking_outlier_and_panic"]
    assert m2["istio_cb_examples"][0]["ok_pct"] == 85.0 and m2["istio_cb_examples"][1]["ok_pct"] == 36.7
    assert m2["outlier_ejection"]["uncapped_schedule_min"] == [3, 6, 9, 12]
    assert m2["outlier_ejection"]["default_capped_schedule_min"] == [3, 5, 5, 5]
    p_by = {r["ejected_of_10"]: r for r in m2["panic_rows"]}
    assert not p_by[3]["panic_mode"] and not p_by[5]["panic_mode"] and p_by[6]["panic_mode"]

    m3 = data["models"]["dataplane_overhead_and_timelines"]
    c = m3["cpu_per_1k_rps"]
    assert c["sidecar_vcpu"] == 0.40 and c["ambient_l4_vcpu"] == 0.12 and c["ambient_l7_vcpu"] == 0.37
    assert abs(c["sidecar_over_ambient_l4_x"] - 3.33) < 0.01
    c30 = m3["cluster_30k_rps_vcpu"]
    assert c30["sidecar"] == 12.0 and c30["ambient_l4"] == 3.6 and c30["ambient_l7"] == 11.1
    assert m3["memory_comparison_mb"]["sidecar_200_pods"] == 12000
    assert m3["memory_comparison_mb"]["ztunnel_20_nodes"] == 240
    assert m3["endpoint_slices_1000_pods"] == 10
    assert m3["cve_to_retirement_days"] == 232
    assert m3["ambient_to_ga_months"] == 26

    print("SELFTEST PASS: SRE-19 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["retries_timeouts_and_budgets"]
    print("=== Model 1: Timeout Chain, Retry Multiplication & Linkerd Budget (§6) ===")
    for r in m1["timeout_rows"]:
        print(f"  {r['key']:<20} overall={r['overall_s']}s / per_try={r['per_try_s']}s -> {r['effective_attempts']} attempts")
    for r in m1["linkerd_budget_rows"]:
        print(f"  Linkerd @ {r['origin_rps']:4d} rps -> +{r['retry_cap_rps']:5.1f} retries/s = {r['total_load_multiplier']}x load")

    m2 = data["models"]["circuit_breaking_outlier_and_panic"]
    print("\n=== Model 2: Circuit Breaking, Outlier Ejection & Panic Threshold (§7) ===")
    print(
        f"  Outlier (base 3m): uncapped={m2['outlier_ejection']['uncapped_schedule_min']}m, "
        f"Envoy 5m cap={m2['outlier_ejection']['default_capped_schedule_min']}m"
    )
    for r in m2["panic_rows"]:
        print(f"  Ejected {r['ejected_of_10']}/10 -> healthy={r['healthy_pct']:.0f}% (panic={r['panic_mode']})")

    m3 = data["models"]["dataplane_overhead_and_timelines"]
    c = m3["cpu_per_1k_rps"]
    c30 = m3["cluster_30k_rps_vcpu"]
    print("\n=== Model 3: Sidecar vs Ambient Overhead & Timelines (§4.3, §9–10) ===")
    print(
        f"  Per 1k RPS: sidecar={c['sidecar_vcpu']} vCPU ({c['sidecar_over_ambient_l4_x']}x L4), "
        f"ambient L4={c['ambient_l4_vcpu']}, L7={c['ambient_l7_vcpu']} | "
        f"30k RPS: {c30['sidecar']} / {c30['ambient_l4']} / {c30['ambient_l7']} vCPU"
    )
    print(
        f"  Mem: 200 sidecars={m3['memory_comparison_mb']['sidecar_200_pods']:,}MB vs "
        f"20 ztunnels={m3['memory_comparison_mb']['ztunnel_20_nodes']}MB | "
        f"CVE->retire={m3['cve_to_retirement_days']}d | Ambient->GA={m3['ambient_to_ga_months']}mo"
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
