#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-14: Data Plane High Availability (Replicas, Quorums & Cache).

Covers three quantitative models cited in book/14-data-plane-ha.md:
  1. Quorum commit RTT latency, Raft timing ratios & binomial quorum-loss probability (§2.3, §3.2–3.3).
  2. Async replication RPO upper bound, Aurora 4/3 & Cassandra R+W>N quorum matrices (§4–7).
  3. Cache stampede load amplification, Memcache lease/Gutter & public incident timelines (§8, §10).

Standard library only. Usage:
  python3 calc/14.py
  python3 calc/14.py --selftest
  python3 calc/14.py --json
"""

from __future__ import annotations

import json
import math
import sys
from typing import Any, Dict, List


def quorum_latency_and_availability() -> Dict[str, Any]:
    """Model 1: Quorum commit RTT, Raft timing margins & binomial quorum loss (§2.3, §3.2–3.3)."""
    # §2.3 Commit latency = floor(N/2)-th fastest follower RTT (+ disk fsync where local)
    local_rtt_ms = 1.0
    local_fsync_ms = 10.0
    local_commit_ms = local_rtt_ms + local_fsync_ms  # 11 ms
    disk_ops_per_s_cap = 1000.0 / local_fsync_ms     # ~100 ops/s

    # 3 replicas: NY (leader, 0), US-West (45ms), London (70ms) -> need 1 follower -> 45ms
    r3_rtts = sorted([45.0, 70.0])
    r3_commit_ms = r3_rtts[0]
    # 5 replicas: 2 US-East (leader + 1ms), 2 US-West (45ms, 45ms), 1 London (70ms) -> need 2 followers -> 45ms
    r5_rtts = sorted([1.0, 45.0, 45.0, 70.0])
    r5_commit_ms = r5_rtts[1]

    # §3.2 Raft election timeout (150-300 ms) vs broadcast time (0.5-20 ms)
    raft_min_ratio = 150.0 / 20.0   # 7.5x
    raft_max_ratio = 300.0 / 0.5    # 600x

    # §3.3 Binomial quorum loss at single-member unavailability p = 1%
    p_down = 0.01
    p_up = 1.0 - p_down
    quorum_rows: List[Dict[str, Any]] = []
    for n in (3, 4, 5, 7):
        quorum = n // 2 + 1
        tolerate = (n - 1) // 2
        p_avail = sum(
            math.comb(n, j) * (p_up ** j) * (p_down ** (n - j))
            for j in range(quorum, n + 1)
        )
        p_loss = 1.0 - p_avail
        quorum_rows.append(
            {
                "members": n,
                "quorum": quorum,
                "tolerate_faults": tolerate,
                "p_majority_lost": p_loss,
                "p_majority_lost_ppm": round(p_loss * 1e6, 3),
            }
        )

    return {
        "commit_latency": {
            "intra_region_with_fsync_ms": local_commit_ms,
            "single_disk_consensus_ops_per_s": disk_ops_per_s_cap,
            "geo_3_replica_commit_ms": r3_commit_ms,
            "geo_5_replica_commit_ms": r5_commit_ms,
        },
        "raft_timing": {
            "broadcast_ms_range": [0.5, 20.0],
            "election_timeout_ms_range": [150.0, 300.0],
            "ratio_min": raft_min_ratio,
            "ratio_max": raft_max_ratio,
        },
        "binomial_quorum_p_1pct": quorum_rows,
    }


def replication_rpo_and_quorum_matrices() -> Dict[str, Any]:
    """Model 2: Async RPO window, Aurora 6-copy 4/3 quorum & Cassandra N=3 matrix (§4–7)."""
    # §4 & §7.3 Async RPO = write_rate * lag
    write_rate = 5_000
    rpo_rows: List[Dict[str, Any]] = []
    for lag_s in (0.1, 1.0, 10.0):
        rpo_rows.append(
            {
                "write_rate_per_s": write_rate,
                "lag_s": lag_s,
                "max_lost_writes": round(write_rate * lag_s),
            }
        )

    # §5 Aurora: V=6 (3 AZs x 2 copies), Vw=4, Vr=3
    v_total, v_w, v_r = 6, 4, 3
    aurora_cases = [
        ("lose_1_node", 1),
        ("lose_1_az", 2),
        ("lose_1_az_plus_1_node", 3),
        ("lose_2_azs", 4),
    ]
    aurora_rows: List[Dict[str, Any]] = []
    for name, lost in aurora_cases:
        rem = v_total - lost
        aurora_rows.append(
            {
                "scenario": name,
                "remaining": rem,
                "writable": rem >= v_w,
                "readable": rem >= v_r,
            }
        )

    # §6 Cassandra N=3 (ONE=1, QUORUM=2, ALL=3): R + W > N
    n_rf = 3
    levels = (("ONE", 1), ("QUORUM", 2), ("ALL", 3))
    cass_matrix: List[Dict[str, Any]] = []
    strict_count = 0
    for w_name, w_val in levels:
        for r_name, r_val in levels:
            intersects = (w_val + r_val) > n_rf
            if intersects:
                strict_count += 1
            cass_matrix.append(
                {
                    "write": w_name,
                    "read": r_name,
                    "sum": w_val + r_val,
                    "sees_latest": intersects,
                }
            )

    # §7 Jepsen 2013 historical findings
    kafka_2013_acked = 987
    kafka_2013_lost = 520
    kafka_2013_loss_pct = (kafka_2013_lost / kafka_2013_acked) * 100.0

    return {
        "async_rpo_rows": rpo_rows,
        "aurora": {
            "v_total": v_total,
            "v_w": v_w,
            "v_r": v_r,
            "rw_sum": v_r + v_w,
            "ww_sum": 2 * v_w,
            "scenarios": aurora_rows,
        },
        "cassandra_n3": {
            "rf": n_rf,
            "strict_combos": strict_count,
            "total_combos": len(cass_matrix),
            "matrix": cass_matrix,
        },
        "jepsen_2013": {
            "redis_loss_pct": 56.0,
            "kafka_acked": kafka_2013_acked,
            "kafka_lost": kafka_2013_lost,
            "kafka_loss_pct": round(kafka_2013_loss_pct, 2),
        },
    }


def cache_stampede_and_incidents() -> Dict[str, Any]:
    """Model 3: Cache cold-start DB load amplification, lease/Gutter & incident timelines (§8, §10)."""
    total_reads_per_s = 100_000
    cache_rows: List[Dict[str, Any]] = []
    base_db_at_95 = total_reads_per_s * (1.0 - 0.95)  # 5,000/s
    for hit_pct in (99.0, 95.0, 80.0, 0.0):
        db_qps = total_reads_per_s * (1.0 - hit_pct / 100.0)
        cache_rows.append(
            {
                "hit_rate_pct": hit_pct,
                "db_qps": round(db_qps),
                "vs_95pct_baseline_x": round(db_qps / base_db_at_95, 2),
            }
        )

    # §8.2 Facebook Memcache lease
    lease_before_qps = 17_000.0
    lease_after_qps = 1_300.0
    lease_factor = lease_before_qps / lease_after_qps
    lease_drop_pct = (1.0 - lease_after_qps / lease_before_qps) * 100.0

    # §1.1, §5, §10 Public incident durations
    github_2018_min = 24 * 60 + 11  # 1,451 min
    spanner_2023_min = (24 * 60 - (16 * 60 + 46)) + (12 * 60 + 47)  # 1,201 min (20.02h)
    dynamo_2015_min = (7 * 60 + 10) - (2 * 60 + 37)  # 273 min
    # DynamoDB 2025: 19th 23:48 -> 20th 02:25 (DNS), 02:32 (replicas), 02:40 (clients), 14:20 (full)
    dynamo_2025_dns_min = 12 + (2 * 60 + 25)        # 157 min
    dynamo_2025_replica_min = 12 + (2 * 60 + 32)    # 164 min
    dynamo_2025_client_min = 12 + (2 * 60 + 40)     # 172 min
    dynamo_2025_cache_tail_min = dynamo_2025_client_min - dynamo_2025_dns_min  # 15 min
    dynamo_2025_full_min = 12 + (14 * 60 + 20)      # 872 min (14.53h)

    return {
        "cache_rows": cache_rows,
        "memcache_lease": {
            "before_qps": lease_before_qps,
            "after_qps": lease_after_qps,
            "reduction_factor": round(lease_factor, 2),
            "reduction_pct": round(lease_drop_pct, 2),
            "gutter_pool_pct": 1.0,
        },
        "incidents": {
            "github_2018_partition_s": 43,
            "github_2018_degraded_min": github_2018_min,
            "gcp_spanner_2023_hours": round(spanner_2023_min / 60.0, 2),
            "dynamodb_2015_min": dynamo_2015_min,
            "dynamodb_2015_error_rate_pct": 55.0,
            "dynamodb_2025_dns_fix_min": dynamo_2025_dns_min,
            "dynamodb_2025_replica_catchup_min": dynamo_2025_replica_min,
            "dynamodb_2025_client_recovery_min": dynamo_2025_client_min,
            "dynamodb_2025_cache_tail_min": dynamo_2025_cache_tail_min,
            "dynamodb_2025_total_hours": round(dynamo_2025_full_min / 60.0, 2),
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-14",
        "models": {
            "quorum_latency_and_availability": quorum_latency_and_availability(),
            "replication_rpo_and_quorum_matrices": replication_rpo_and_quorum_matrices(),
            "cache_stampede_and_incidents": cache_stampede_and_incidents(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["quorum_latency_and_availability"]
    cl = m1["commit_latency"]
    assert cl["intra_region_with_fsync_ms"] == 11.0
    assert cl["single_disk_consensus_ops_per_s"] == 100.0
    assert cl["geo_3_replica_commit_ms"] == 45.0
    assert cl["geo_5_replica_commit_ms"] == 45.0
    assert m1["raft_timing"]["ratio_min"] == 7.5 and m1["raft_timing"]["ratio_max"] == 600.0

    q_by = {r["members"]: r for r in m1["binomial_quorum_p_1pct"]}
    assert abs(q_by[3]["p_majority_lost_ppm"] - 298.0) < 0.5
    assert abs(q_by[4]["p_majority_lost_ppm"] - 592.03) < 0.5
    assert abs(q_by[5]["p_majority_lost_ppm"] - 9.851) < 0.05
    assert abs(q_by[7]["p_majority_lost_ppm"] - 0.342) < 0.01
    assert q_by[4]["p_majority_lost"] > q_by[3]["p_majority_lost"]

    m2 = data["models"]["replication_rpo_and_quorum_matrices"]
    rpo_by = {r["lag_s"]: r["max_lost_writes"] for r in m2["async_rpo_rows"]}
    assert rpo_by[0.1] == 500 and rpo_by[1.0] == 5000 and rpo_by[10.0] == 50000
    au = {r["scenario"]: r for r in m2["aurora"]["scenarios"]}
    assert au["lose_1_az"]["writable"] and au["lose_1_az"]["readable"]
    assert (not au["lose_1_az_plus_1_node"]["writable"]) and au["lose_1_az_plus_1_node"]["readable"]
    assert (not au["lose_2_azs"]["writable"]) and (not au["lose_2_azs"]["readable"])
    assert m2["cassandra_n3"]["strict_combos"] == 6
    assert abs(m2["jepsen_2013"]["kafka_loss_pct"] - 52.68) < 0.05

    m3 = data["models"]["cache_stampede_and_incidents"]
    c_by = {r["hit_rate_pct"]: r for r in m3["cache_rows"]}
    assert c_by[99.0]["db_qps"] == 1000
    assert c_by[95.0]["db_qps"] == 5000
    assert c_by[80.0]["db_qps"] == 20000
    assert c_by[0.0]["db_qps"] == 100000 and c_by[0.0]["vs_95pct_baseline_x"] == 20.0
    ml = m3["memcache_lease"]
    assert abs(ml["reduction_factor"] - 13.08) < 0.05  # book prints ~13.1x
    assert abs(ml["reduction_pct"] - 92.35) < 0.1     # book prints 92.4%
    inc = m3["incidents"]
    assert abs(inc["gcp_spanner_2023_hours"] - 20.02) < 0.01
    assert inc["dynamodb_2015_min"] == 273
    assert inc["dynamodb_2025_dns_fix_min"] == 157
    assert inc["dynamodb_2025_replica_catchup_min"] == 164
    assert inc["dynamodb_2025_client_recovery_min"] == 172
    assert inc["dynamodb_2025_cache_tail_min"] == 15
    assert abs(inc["dynamodb_2025_total_hours"] - 14.53) < 0.01

    print("SELFTEST PASS: SRE-14 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["quorum_latency_and_availability"]
    print("=== Model 1: Quorum Commit Latency & Binomial Availability (§2.3, §3.2–3.3) ===")
    cl = m1["commit_latency"]
    print(
        f"  Commit: intra-region={cl['intra_region_with_fsync_ms']:.0f}ms, "
        f"geo-3={cl['geo_3_replica_commit_ms']:.0f}ms, geo-5={cl['geo_5_replica_commit_ms']:.0f}ms | "
        f"Raft timeout/broadcast={m1['raft_timing']['ratio_min']}x–{m1['raft_timing']['ratio_max']:.0f}x"
    )
    for r in m1["binomial_quorum_p_1pct"]:
        print(
            f"  n={r['members']} (tol={r['tolerate_faults']}): "
            f"P(quorum lost @ p=1%) = {r['p_majority_lost']:.3e} ({r['p_majority_lost_ppm']} ppm)"
        )

    m2 = data["models"]["replication_rpo_and_quorum_matrices"]
    print("\n=== Model 2: Async RPO, Aurora 4/3 & Cassandra N=3 (§4–7) ===")
    for r in m2["async_rpo_rows"]:
        print(f"  {r['write_rate_per_s']:,} w/s × {r['lag_s']}s lag -> <= {r['max_lost_writes']:,} lost writes")
    print(
        f"  Aurora 6-copy (4W/3R): 1AZ+1node -> rem=3 (R=True, W=False) | "
        f"Cassandra N=3: {m2['cassandra_n3']['strict_combos']}/9 pairs satisfy R+W>N"
    )

    m3 = data["models"]["cache_stampede_and_incidents"]
    print("\n=== Model 3: Cache Stampede, Lease & Incident Timelines (§8, §10) ===")
    for r in m3["cache_rows"]:
        print(f"  hit={r['hit_rate_pct']:4.0f}% -> DB={r['db_qps']:>7,}/s ({r['vs_95pct_baseline_x']:.2f}x vs 95% hit)")
    ml = m3["memcache_lease"]
    inc = m3["incidents"]
    print(
        f"  Memcache lease: 17k->1.3k/s ({ml['reduction_factor']}x, -{ml['reduction_pct']}%) | "
        f"Spanner 2023={inc['gcp_spanner_2023_hours']}h | DynamoDB 2015={inc['dynamodb_2015_min']}m | "
        f"DynamoDB 2025: DNS={inc['dynamodb_2025_dns_fix_min']}m, clients={inc['dynamodb_2025_client_recovery_min']}m ({inc['dynamodb_2025_total_hours']}h total)"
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
