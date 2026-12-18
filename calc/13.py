#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-13: Traffic Scheduling & Failover (DNS, Anycast, L4/L7).

Covers three quantitative models cited in book/13-traffic-failover.md:
  1. DNS failover upper bound (detect + TTL) & authoritative QPS load across TTLs (§2).
  2. L4 consistent hashing vs modulo remap, DSR MTU overhead, L7 subsetting & graceful drain (§4–6).
  3. Health-check quorum, AZ evacuation headroom & entry-layer public incident timelines (§7–9).

Standard library only. Usage:
  python3 calc/13.py
  python3 calc/13.py --selftest
  python3 calc/13.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def dns_failover_and_qps() -> Dict[str, Any]:
    """Model 1: DNS failover latency upper bound & resolver refresh QPS (§2)."""
    failover_cases = [
        ("std_hc_300s_ttl", 30, 3, 300),
        ("std_hc_60s_ttl", 30, 3, 60),
        ("fast_hc_60s_ttl", 10, 3, 60),
    ]
    failover_rows: List[Dict[str, Any]] = []
    for key, hc_interval_s, fail_thresh, ttl_s in failover_cases:
        detect_s = hc_interval_s * fail_thresh
        total_s = detect_s + ttl_s
        failover_rows.append(
            {
                "key": key,
                "hc_interval_s": hc_interval_s,
                "fail_threshold": fail_thresh,
                "detect_max_s": detect_s,
                "ttl_s": ttl_s,
                "compliant_upper_s": total_s,
                "compliant_upper_min": round(total_s / 60.0, 2),
            }
        )

    resolvers = 100_000
    qps_rows: List[Dict[str, Any]] = []
    for ttl_s in (3600, 300, 60, 30):
        qps = resolvers / float(ttl_s)
        qps_rows.append(
            {
                "ttl_s": ttl_s,
                "resolvers": resolvers,
                "authoritative_qps": round(qps, 2),
                "authoritative_qps_rounded": round(qps),
            }
        )

    return {
        "rfc1035_udp_limit_bytes": 512,
        "failover_rows": failover_rows,
        "qps_rows": qps_rows,
    }


def l4_l7_hashing_subset_and_drain() -> Dict[str, Any]:
    """Model 2: Modulo vs consistent hashing remap, DSR MTU, L7 subsetting & Pod drain (§4–6)."""
    # Removing 1 backend from N: for coprime N and N-1, k mod N == k mod (N-1) holds on 1/N of keys
    hash_rows: List[Dict[str, Any]] = []
    for n in (10, 20, 50):
        mod_remap_pct = ((n - 1) / float(n)) * 100.0
        ch_remap_pct = (1.0 / float(n)) * 100.0
        hash_rows.append(
            {
                "backends_n": n,
                "mod_remap_pct": round(mod_remap_pct, 2),
                "consistent_hash_ideal_pct": round(ch_remap_pct, 2),
                "wasted_mod_moves_pct": round(mod_remap_pct - ch_remap_pct, 2),
            }
        )

    # DSR IPv4 + GRE outer encapsulation overhead
    mtu_bytes = 1500
    dsr_overhead_bytes = 24
    inner_mtu_bytes = mtu_bytes - dsr_overhead_bytes

    # L7 deterministic subsetting (§5): 300 clients, 300 backends across 3 AZs, subset=10
    clients = 300
    backends = 300
    subset_size = 10
    az_count = 3
    total_conns = clients * subset_size
    conns_per_backend = total_conns / backends
    evacuated_backends = backends // az_count
    remaining_backends = backends - evacuated_backends
    remaining_subset_avg = subset_size * (remaining_backends / backends)
    load_multiplier = backends / remaining_backends
    rebuilt_conns = total_conns * (evacuated_backends / backends)

    # Graceful drain constraint (§6.4): preStop + app drain < terminationGracePeriodSeconds
    prestop_s = 10
    app_drain_max_s = 15
    required_min_s = prestop_s + app_drain_max_s
    k8s_default_grace_s = 30
    recommended_grace_s = 40

    return {
        "hash_rows": hash_rows,
        "maglev_line_rate_gbps": 10,
        "native_linux_stack_max_share_pct": 30,
        "dsr": {
            "mtu_bytes": mtu_bytes,
            "ipv4_gre_overhead_bytes": dsr_overhead_bytes,
            "inner_mtu_bytes": inner_mtu_bytes,
        },
        "l7_subsetting": {
            "clients": clients,
            "backends": backends,
            "subset_size": subset_size,
            "total_connections": total_conns,
            "conns_per_backend": conns_per_backend,
            "evacuated_backends": evacuated_backends,
            "remaining_subset_avg": round(remaining_subset_avg, 2),
            "remaining_load_multiplier": round(load_multiplier, 2),
            "rebuilt_connections": round(rebuilt_conns),
        },
        "graceful_drain": {
            "prestop_s": prestop_s,
            "app_drain_max_s": app_drain_max_s,
            "required_min_s": required_min_s,
            "k8s_default_grace_s": k8s_default_grace_s,
            "recommended_grace_s": recommended_grace_s,
            "safety_margin_s": recommended_grace_s - required_min_s,
        },
    }


def health_quorum_evacuation_and_incidents() -> Dict[str, Any]:
    """Model 3: Route 53 quorum, AZ evacuation utilization & public entry-layer incidents (§7–9)."""
    r53_healthy_threshold_pct = 18.0
    r53_unhealthy_min_fail_pct = 100.0 - r53_healthy_threshold_pct

    evac_rows: List[Dict[str, Any]] = []
    for zones, init_u_pct in ((3, 60.0), (3, 70.0), (3, 66.67), (4, 75.0)):
        post_u_pct = init_u_pct * zones / float(zones - 1)
        steady_cap_pct = (zones - 1) / float(zones) * 100.0
        evac_rows.append(
            {
                "zones": zones,
                "initial_util_pct": init_u_pct,
                "post_evac_util_pct": round(post_u_pct, 2),
                "steady_cap_pct": round(steady_cap_pct, 2),
                "overloaded": post_u_pct > 100.0 + 1e-6,
            }
        )

    # AWS static stability 3 AZs: 50% capacity per AZ -> 150% total (50% over-provisioning)
    aws_3az_total_cap_pct = 3 * 50.0
    aws_3az_overprovision_pct = aws_3az_total_cap_pct - 100.0

    # Public incident timelines (§3, §9)
    cf_2020_core_min = (21 * 60 + 39) - (21 * 60 + 12)  # 27 min
    cf_2020_edge_min = (21 * 60 + 47) - (21 * 60 + 12)  # 35 min
    cf_2020_full_min = (22 * 60 + 10) - (21 * 60 + 12)  # 58 min
    aws_2021_r53_api_min = (14 * 60 + 30) - (7 * 60 + 30)  # 420 min (7h)
    aws_2021_net_rec_min = (14 * 60 + 22) - (7 * 60 + 30)  # 412 min (6.87h)

    return {
        "route53": {
            "healthy_threshold_pct": r53_healthy_threshold_pct,
            "unhealthy_min_fail_pct": r53_unhealthy_min_fail_pct,
            "max_child_checks": 255,
            "http_tcp_timeout_s": 4,
            "tcp_timeout_s": 10,
        },
        "az_evacuation_rows": evac_rows,
        "aws_3az_overprovision_pct": aws_3az_overprovision_pct,
        "slack_az_evac_target_min": 5,
        "public_incidents": {
            "meta_2021_dns_query_multiplier": 30,
            "cloudflare_2020_core_min": cf_2020_core_min,
            "cloudflare_2020_edge_min": cf_2020_edge_min,
            "cloudflare_2020_full_min": cf_2020_full_min,
            "cloudflare_2020_traffic_drop_pct": 50,
            "aws_2021_r53_api_hours": round(aws_2021_r53_api_min / 60.0, 2),
            "aws_2021_network_recovery_hours": round(aws_2021_net_rec_min / 60.0, 2),
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-13",
        "models": {
            "dns_failover_and_qps": dns_failover_and_qps(),
            "l4_l7_hashing_subset_and_drain": l4_l7_hashing_subset_and_drain(),
            "health_quorum_evacuation_and_incidents": health_quorum_evacuation_and_incidents(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["dns_failover_and_qps"]
    f_by = {r["key"]: r for r in m1["failover_rows"]}
    assert f_by["std_hc_300s_ttl"]["compliant_upper_s"] == 390
    assert f_by["std_hc_60s_ttl"]["compliant_upper_s"] == 150
    assert f_by["fast_hc_60s_ttl"]["compliant_upper_s"] == 90
    q_by = {r["ttl_s"]: r["authoritative_qps_rounded"] for r in m1["qps_rows"]}
    assert q_by[3600] == 28
    assert q_by[300] == 333
    assert q_by[60] == 1667
    assert q_by[30] == 3333

    m2 = data["models"]["l4_l7_hashing_subset_and_drain"]
    h_by = {r["backends_n"]: r for r in m2["hash_rows"]}
    assert h_by[10]["mod_remap_pct"] == 90.0 and h_by[10]["consistent_hash_ideal_pct"] == 10.0
    assert h_by[20]["mod_remap_pct"] == 95.0 and h_by[20]["consistent_hash_ideal_pct"] == 5.0
    assert h_by[50]["mod_remap_pct"] == 98.0 and h_by[50]["consistent_hash_ideal_pct"] == 2.0
    assert m2["dsr"]["inner_mtu_bytes"] == 1476
    sub = m2["l7_subsetting"]
    assert sub["total_connections"] == 3000 and sub["conns_per_backend"] == 10.0
    assert abs(sub["remaining_subset_avg"] - 6.67) < 0.02  # book prints ~6.7
    assert abs(sub["remaining_load_multiplier"] - 1.5) < 1e-6
    assert sub["rebuilt_connections"] == 1000
    assert m2["graceful_drain"]["required_min_s"] == 25

    m3 = data["models"]["health_quorum_evacuation_and_incidents"]
    assert m3["route53"]["unhealthy_min_fail_pct"] == 82.0
    ev = {(r["zones"], r["initial_util_pct"]): r for r in m3["az_evacuation_rows"]}
    assert ev[(3, 60.0)]["post_evac_util_pct"] == 90.0 and not ev[(3, 60.0)]["overloaded"]
    assert ev[(3, 70.0)]["post_evac_util_pct"] == 105.0 and ev[(3, 70.0)]["overloaded"]
    assert abs(ev[(3, 60.0)]["steady_cap_pct"] - 66.67) < 0.02
    assert ev[(4, 75.0)]["steady_cap_pct"] == 75.0
    inc = m3["public_incidents"]
    assert inc["cloudflare_2020_core_min"] == 27
    assert inc["aws_2021_r53_api_hours"] == 7.0
    assert abs(inc["aws_2021_network_recovery_hours"] - 6.87) < 0.01

    print("SELFTEST PASS: SRE-13 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["dns_failover_and_qps"]
    print("=== Model 1: DNS Failover Upper Bound & Authoritative QPS (§2) ===")
    for r in m1["failover_rows"]:
        print(
            f"  {r['key']:<18} detect={r['detect_max_s']}s + TTL={r['ttl_s']}s = "
            f"{r['compliant_upper_s']}s ({r['compliant_upper_min']}m)"
        )
    for r in m1["qps_rows"]:
        print(f"  100k resolvers @ TTL={r['ttl_s']:4d}s -> ~{r['authoritative_qps_rounded']:,} QPS")

    m2 = data["models"]["l4_l7_hashing_subset_and_drain"]
    print("\n=== Model 2: L4 Hashing Remap, DSR MTU & L7 Subsetting (§4–6) ===")
    for r in m2["hash_rows"]:
        print(
            f"  N={r['backends_n']:2d} (-1): mod remap={r['mod_remap_pct']:.0f}% vs "
            f"consistent hash={r['consistent_hash_ideal_pct']:.0f}%"
        )
    sub = m2["l7_subsetting"]
    print(
        f"  DSR inner MTU={m2['dsr']['inner_mtu_bytes']}B | "
        f"L7 300x10 evac 1/3 AZ -> subset={sub['remaining_subset_avg']}, "
        f"load={sub['remaining_load_multiplier']}x, rebuild={sub['rebuilt_connections']:,} conns"
    )

    m3 = data["models"]["health_quorum_evacuation_and_incidents"]
    print("\n=== Model 3: Route 53 Quorum, AZ Evacuation & Public Incidents (§7–9) ===")
    print(f"  Route 53: >{m3['route53']['healthy_threshold_pct']:.0f}% healthy (>={m3['route53']['unhealthy_min_fail_pct']:.0f}% fail to eject)")
    for r in m3["az_evacuation_rows"]:
        print(
            f"  {r['zones']} AZs @ {r['initial_util_pct']}% -> post-evac={r['post_evac_util_pct']}% "
            f"(cap={r['steady_cap_pct']}%, overload={r['overloaded']})"
        )
    inc = m3["public_incidents"]
    print(
        f"  Incidents: Meta DNS {inc['meta_2021_dns_query_multiplier']}x | "
        f"CF 2020={inc['cloudflare_2020_core_min']}m | "
        f"AWS 2021 R53 API={inc['aws_2021_r53_api_hours']}h (net={inc['aws_2021_network_recovery_hours']}h)"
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
