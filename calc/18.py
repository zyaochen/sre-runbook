#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-18: Kubernetes SRE (Control Loops, Lifecycle & Control-Plane Limits).

Covers three quantitative models cited in book/18-kubernetes-sre.md:
  1. Deployment rolling-update watermark, probe detection & CrashLoopBackOff schedule (§3.1, §4.2–4.3, §11.2).
  2. PDB budget accounting, Karpenter 10% node budget & HPA scaling/rate-limit math (§7–8).
  3. Control-plane scalability thresholds, etcd quorum table & Datadog 2023-03-08 timeline (§9–10).

Standard library only. Usage:
  python3 calc/18.py
  python3 calc/18.py --selftest
  python3 calc/18.py --json
"""

from __future__ import annotations

import json
import math
import sys
from typing import Any, Dict, List


def rollout_probes_and_backoff() -> Dict[str, Any]:
    """Model 1: Default 25%/25% rolling update watermark, probes & CrashLoopBackOff (§3.1, §4.2–4.3)."""
    replicas = 8
    max_unavail = math.floor(replicas * 0.25)  # 2
    max_surge = math.ceil(replicas * 0.25)     # 2
    min_avail = replicas - max_unavail         # 6
    max_total = replicas + max_surge           # 10
    steady_util_pct = 80.0
    rollout_util_pct = steady_util_pct * replicas / min_avail  # 106.67%

    # §4.2 Probe defaults: period=10s, failureThreshold=3 -> 30s; startup example: 30 * 10 = 300s
    liveness_detect_s = 10 * 3
    startup_budget_s = 30 * 10

    # §4.3 CrashLoopBackOff: 1st immediate (0s), then 10, 20, 40, 80, 160, capped at 300s
    waits = [0, 10, 20, 40, 80, 160, 300]
    backoff_rows: List[Dict[str, int]] = []
    cum = 0
    for idx, w in enumerate(waits, start=1):
        cum += w
        backoff_rows.append({"restart_num": idx, "wait_s": w, "cum_wait_s": cum})

    return {
        "rolling_update": {
            "replicas": replicas,
            "min_available": min_avail,
            "max_total": max_total,
            "steady_util_pct": steady_util_pct,
            "rollout_util_pct": round(rollout_util_pct, 2),
            "overloaded": rollout_util_pct > 100.0,
            "progress_deadline_s": 600,
            "revision_history_limit": 10,
        },
        "probes": {
            "default_period_s": 10,
            "default_failure_threshold": 3,
            "liveness_restart_s": liveness_detect_s,
            "startup_example_s": startup_budget_s,
            "prestop_plus_drain_s": 5 + 20,
            "default_grace_period_s": 30,
        },
        "crashloop_backoff": backoff_rows,
    }


def pdb_karpenter_and_hpa() -> Dict[str, Any]:
    """Model 2: PDB accounting, Karpenter 10% node budget & HPA scaling formulas (§7.2, §7.4, §8.1–8.2)."""
    # §7.2 PDB: 10 replicas, minAvailable=8 -> total budget 2; minus involuntary outages
    pdb_rows = []
    for invol_down in (0, 1, 2):
        allowed_drain = max(0, (10 - 8) - invol_down)
        pdb_rows.append({"involuntary_down": invol_down, "allowed_voluntary_drain": allowed_drain})

    # §7.4 Karpenter default 10% NodePool disruption budget on 200 nodes
    karpenter_200_max_nodes = round(200 * 0.10)

    # §8.1 HPA desired = ceil(current * currentMetric / desiredMetric), tolerance=0.1
    cur_rep = 10
    target_cpu = 60.0
    tol = 0.1
    hpa_rows: List[Dict[str, Any]] = []
    for cur_cpu in (90.0, 70.0, 63.0, 30.0):
        ratio = cur_cpu / target_cpu
        in_tol = abs(ratio - 1.0) <= tol + 1e-12
        desired = cur_rep if in_tol else math.ceil(cur_rep * ratio)
        hpa_rows.append(
            {
                "current_cpu_pct": cur_cpu,
                "ratio": round(ratio, 3),
                "within_tolerance": in_tol,
                "desired_replicas": desired,
            }
        )

    # §8.2 HPA scale-up pace every 15s: max(+4 pods, +100%), starting at 2 replicas
    scaleup_seq = [2]
    for _ in range(3):
        prev = scaleup_seq[-1]
        scaleup_seq.append(prev + max(4, prev))

    return {
        "pdb_10_min8_rows": pdb_rows,
        "karpenter_200_nodes_10pct": karpenter_200_max_nodes,
        "hpa": {
            "sync_period_s": 15,
            "tolerance": tol,
            "scale_down_stabilization_s": 300,
            "rows": hpa_rows,
            "scaleup_3_cycles_from_2": scaleup_seq,
            "scaleup_3_cycles_elapsed_s": 3 * 15,
        },
    }


def control_plane_limits_and_datadog() -> Dict[str, Any]:
    """Model 3: SIG Scalability thresholds, etcd quorums & Datadog 2023-03-08 timeline (§9–10)."""
    max_nodes = 5_000
    max_pods = 150_000
    pod_cap_8core = min(110, 10 * 8)
    pod_cap_16core = min(110, 10 * 16)
    max_nodes_times_110 = max_nodes * 110
    over_cluster_cap_x = max_nodes_times_110 / float(max_pods)
    avg_pods_per_node_at_5k = max_pods / float(max_nodes)
    example_36k_pod_share_pct = (36_000 / float(max_pods)) * 100.0

    # §9.2 etcd quorum table
    etcd_rows = [
        {"members": n, "quorum": n // 2 + 1, "tolerate_faults": (n - 1) // 2}
        for n in (3, 4, 5)
    ]

    # §10.1 Datadog 2023-03-08: 06:00 update -> 06:31 visible (31m); 06:03 start -> next day 08:58 (26h55m)
    dd_to_visible_min = 31
    dd_total_min = (24 * 60 - (6 * 60 + 3)) + (8 * 60 + 58)  # 1,615 min = 26h 55m

    return {
        "scalability": {
            "max_nodes": max_nodes,
            "max_pods": max_pods,
            "pod_cap_8core": pod_cap_8core,
            "pod_cap_16core": pod_cap_16core,
            "nodes_times_110": max_nodes_times_110,
            "over_cluster_pod_cap_x": round(over_cluster_cap_x, 2),
            "avg_pods_per_node_at_5k": avg_pods_per_node_at_5k,
            "example_36k_pods_share_pct": round(example_36k_pod_share_pct, 1),
        },
        "etcd": {
            "default_quota_gib": 2,
            "recommended_max_quota_gib": 8,
            "max_request_mib": 1.5,
            "heartbeat_ms": 100,
            "election_timeout_ms": 1_000,
            "quorum_rows": etcd_rows,
        },
        "datadog_2023": {
            "regions_affected": 5,
            "update_to_customer_visible_min": dd_to_visible_min,
            "total_duration_min": dd_total_min,
            "total_duration_hours_and_min": [dd_total_min // 60, dd_total_min % 60],
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-18",
        "models": {
            "rollout_probes_and_backoff": rollout_probes_and_backoff(),
            "pdb_karpenter_and_hpa": pdb_karpenter_and_hpa(),
            "control_plane_limits_and_datadog": control_plane_limits_and_datadog(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["rollout_probes_and_backoff"]
    ru = m1["rolling_update"]
    assert ru["min_available"] == 6 and ru["max_total"] == 10
    assert abs(ru["rollout_util_pct"] - 106.67) < 0.05 and ru["overloaded"]
    assert m1["probes"]["liveness_restart_s"] == 30 and m1["probes"]["startup_example_s"] == 300
    cums = [r["cum_wait_s"] for r in m1["crashloop_backoff"]]
    assert cums == [0, 10, 30, 70, 150, 310, 610]

    m2 = data["models"]["pdb_karpenter_and_hpa"]
    pdb = {r["involuntary_down"]: r["allowed_voluntary_drain"] for r in m2["pdb_10_min8_rows"]}
    assert pdb[0] == 2 and pdb[1] == 1 and pdb[2] == 0
    assert m2["karpenter_200_nodes_10pct"] == 20
    h_by = {r["current_cpu_pct"]: r for r in m2["hpa"]["rows"]}
    assert h_by[90.0]["desired_replicas"] == 15
    assert h_by[70.0]["desired_replicas"] == 12
    assert h_by[63.0]["desired_replicas"] == 10 and h_by[63.0]["within_tolerance"]
    assert h_by[30.0]["desired_replicas"] == 5
    assert m2["hpa"]["scaleup_3_cycles_from_2"] == [2, 6, 12, 24]
    assert m2["hpa"]["scaleup_3_cycles_elapsed_s"] == 45

    m3 = data["models"]["control_plane_limits_and_datadog"]
    sc = m3["scalability"]
    assert sc["pod_cap_8core"] == 80 and sc["pod_cap_16core"] == 110
    assert sc["nodes_times_110"] == 550000 and abs(sc["over_cluster_pod_cap_x"] - 3.67) < 0.05
    assert sc["avg_pods_per_node_at_5k"] == 30.0
    assert sc["example_36k_pods_share_pct"] == 24.0
    eq = {r["members"]: (r["quorum"], r["tolerate_faults"]) for r in m3["etcd"]["quorum_rows"]}
    assert eq[3] == (2, 1) and eq[4] == (3, 1) and eq[5] == (3, 2)
    dd = m3["datadog_2023"]
    assert dd["update_to_customer_visible_min"] == 31
    assert dd["total_duration_hours_and_min"] == [26, 55]

    print("SELFTEST PASS: SRE-18 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["rollout_probes_and_backoff"]
    ru = m1["rolling_update"]
    print("=== Model 1: Rolling Update, Probes & CrashLoopBackOff (§3.1, §4.2–4.3) ===")
    print(
        f"  8 pods (25%/25%): {ru['min_available']}–{ru['max_total']} running; "
        f"80% steady -> {ru['rollout_util_pct']}% during rollout"
    )
    print(
        f"  Default liveness restart={m1['probes']['liveness_restart_s']}s | "
        f"CrashLoopBackOff cum waits={[r['cum_wait_s'] for r in m1['crashloop_backoff']]}s"
    )

    m2 = data["models"]["pdb_karpenter_and_hpa"]
    print("\n=== Model 2: PDB, Karpenter & HPA Scaling (§7–8) ===")
    for r in m2["hpa"]["rows"]:
        print(
            f"  HPA 10 pods @ {r['current_cpu_pct']:4.0f}%/60% (ratio={r['ratio']}): "
            f"desired={r['desired_replicas']} (in_tol={r['within_tolerance']})"
        )
    print(
        f"  HPA scale-up from 2: {m2['hpa']['scaleup_3_cycles_from_2']} in {m2['hpa']['scaleup_3_cycles_elapsed_s']}s | "
        f"Karpenter 10% of 200={m2['karpenter_200_nodes_10pct']} nodes"
    )

    m3 = data["models"]["control_plane_limits_and_datadog"]
    sc = m3["scalability"]
    dd = m3["datadog_2023"]
    print("\n=== Model 3: Control-Plane Thresholds & Datadog 2023-03-08 (§9–10) ===")
    print(
        f"  5k nodes × 110={sc['nodes_times_110']:,} ({sc['over_cluster_pod_cap_x']}x of 150k cap); "
        f"avg={sc['avg_pods_per_node_at_5k']:.0f} pods/node | 36k pods={sc['example_36k_pods_share_pct']}%"
    )
    h, m = dd["total_duration_hours_and_min"]
    print(f"  Datadog 2023-03-08 (5 regions): visible in {dd['update_to_customer_visible_min']}m, full recovery={h}h{m}m")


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
