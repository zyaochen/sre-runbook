#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-03: Failure Domains, Correlated Failures & Blast Radius.

Covers four quantitative models cited in book/03-failure-domains.md:
  1. Serial hard dependencies, parallel redundancy & k-of-n quorum availability (§1.2, §2.1, §2.4).
  2. Common-cause discount, correlated 3-replica MTTF & recovery-window quadratic leverage (§2.2, §3.1–3.4).
  3. Hardware DRAM failure scale & gray-failure probability across N switches (§4.3, §5.2).
  4. Blast radius via Cell architecture, Shuffle Sharding (including Route 53) & Static Stability (§7–8).

Standard library only. Usage:
  python3 calc/03.py
  python3 calc/03.py --selftest
  python3 calc/03.py --json
"""

from __future__ import annotations

import json
import math
import sys
from typing import Any, Dict, List


def _k_of_n(n: int, k: int, a: float) -> float:
    return sum(math.comb(n, i) * (a ** i) * ((1.0 - a) ** (n - i)) for i in range(k, n + 1))


def serial_parallel_quorum() -> Dict[str, Any]:
    """Model 1: Serial multiplication vs parallel & k-of-n quorum (§1.2, §2.1, §2.4)."""
    serial_cases = [
        ("5x99.95%", 5, 0.9995),
        ("10x99.9%", 10, 0.999),
        ("10x99.99%", 10, 0.9999),
        ("3x99%_sync_write", 3, 0.99),
    ]
    serial_rows: List[Dict[str, Any]] = []
    for key, n, a in serial_cases:
        prod = a ** n
        serial_rows.append(
            {
                "key": key,
                "n": n,
                "each_pct": a * 100.0,
                "avail_pct": round(prod * 100.0, 4),
                "month_down_min": round((1.0 - prod) * 43_200.0, 2),
            }
        )

    quorum_cases = [(1, 3), (2, 3), (3, 4), (3, 5)]
    quorum_rows: List[Dict[str, Any]] = []
    for k, n in quorum_cases:
        avail = _k_of_n(n, k, 0.99)
        quorum_rows.append(
            {
                "config": f"{k}-of-{n}",
                "k": k,
                "n": n,
                "replica_avail_pct": 99.0,
                "avail_pct": round(avail * 100.0, 4),
            }
        )

    return {
        "serial_rows": serial_rows,
        "parallel_2x99_pct": round((1.0 - 0.01 ** 2) * 100.0, 4),
        "quorum_rows": quorum_rows,
    }


def common_cause_and_correlation() -> Dict[str, Any]:
    """Model 2: Common-cause unavailability, OSDI'10 198x MTTF gap & recovery leverage (§2.2, §3)."""
    u = 0.01
    c = 0.005
    q = (u - c) / (1.0 - c)
    cc_rows: List[Dict[str, Any]] = []
    for n in (1, 2, 3, 5):
        unavail = c + (1.0 - c) * (q ** n)
        cc_rows.append(
            {
                "replicas": n,
                "unavail_pct": round(unavail * 100.0, 5),
                "avail_pct": round((1.0 - unavail) * 100.0, 5),
            }
        )

    # Ford et al. OSDI 2010: correlated 6.82e6 d vs independent 1.35e9 d
    mttf_corr_days = 6.82e6
    mttf_indep_days = 1.35e9
    mttf_ratio = mttf_indep_days / mttf_corr_days

    # Recovery window quadratic leverage (§3.4): 360 min -> 10 min => 36x => 36^2 = 1296x
    mu = 360.0 / 10.0
    mttf_gain = mu ** 2

    # 100-rack cluster with rack MTTF = 10.2 yr (§3.1, §6.4)
    racks = 100
    rack_mttf_yr = 10.2
    rack_failures_per_yr = racks / rack_mttf_yr
    rack_failures_per_mo = racks / (rack_mttf_yr * 12.0)

    return {
        "q_independent": round(q, 6),
        "cc_rows": cc_rows,
        "cc_2_vs_indep_ratio": round(cc_rows[1]["unavail_pct"] / 0.01, 2),
        "ford_osdi10_mttf_ratio": round(mttf_ratio, 2),
        "recovery_mu": mu,
        "recovery_quadratic_gain": mttf_gain,
        "cluster_100_racks_per_year": round(rack_failures_per_yr, 2),
        "cluster_100_racks_per_month": round(rack_failures_per_mo, 2),
    }


def hardware_and_gray_failure() -> Dict[str, Any]:
    """Model 3: DRAM DIMM failure scale & 5-switch gray-failure amplification (§4.3, §5.2)."""
    servers = 10_000
    dimms_per_server = 8
    annual_dimm_err_rate = 0.08
    affected_dimms_per_yr = int(round(servers * dimms_per_server * annual_dimm_err_rate))

    p_gray = 0.001
    n_switches = 5
    p_any_gray = 1.0 - ((1.0 - p_gray) ** n_switches)

    return {
        "dram_10k_servers": {
            "total_dimms": servers * dimms_per_server,
            "annual_err_rate_pct": annual_dimm_err_rate * 100.0,
            "affected_dimms_per_yr": affected_dimms_per_yr,
        },
        "gray_failure_5_switches": {
            "single_p_pct": p_gray * 100.0,
            "n_switches": n_switches,
            "any_gray_pct": round(p_any_gray * 100.0, 4),
            "amplification": round(p_any_gray / p_gray, 2),
        },
    }


def blast_radius_and_static_stability() -> Dict[str, Any]:
    """Model 4: Cell radius, Shuffle Sharding & multi-AZ static stability (§7.1–7.3, §8.1)."""
    cell_rows = [
        {"cells": n, "blast_radius_pct": round(100.0 / n, 2)} for n in (4, 10, 50)
    ]

    # Shuffle sharding: 8 workers, 2 per customer
    combos_8_2 = math.comb(8, 2)  # 28
    exact_overlap_pct = (1.0 / combos_8_2) * 100.0
    partial_1_overlap_pct = (math.comb(2, 1) * math.comb(6, 1) / combos_8_2) * 100.0
    expected_exact_peers_100 = 99.0 / combos_8_2
    improvement_vs_4shards = (1.0 / 4.0) / (1.0 / combos_8_2)
    route53_combos = math.comb(2048, 4)

    # Static stability across N AZs
    az_rows: List[Dict[str, Any]] = []
    for n in (2, 3, 4, 5):
        util_cap_pct = ((n - 1) / n) * 100.0
        overprov_pct = (1.0 / (n - 1)) * 100.0
        az_rows.append(
            {
                "az_count": n,
                "util_cap_pct": round(util_cap_pct, 2),
                "overprovision_pct": round(overprov_pct, 2),
            }
        )

    return {
        "cell_rows": cell_rows,
        "shuffle_sharding": {
            "combos_8_2": combos_8_2,
            "exact_overlap_pct": round(exact_overlap_pct, 2),
            "partial_1_overlap_pct": round(partial_1_overlap_pct, 2),
            "expected_exact_peers_of_100": round(expected_exact_peers_100, 2),
            "improvement_vs_4shards": round(improvement_vs_4shards, 2),
            "route53_combos_2048_4": route53_combos,
        },
        "static_stability_azs": az_rows,
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-03",
        "models": {
            "serial_parallel_quorum": serial_parallel_quorum(),
            "common_cause_and_correlation": common_cause_and_correlation(),
            "hardware_and_gray_failure": hardware_and_gray_failure(),
            "blast_radius_and_static_stability": blast_radius_and_static_stability(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["serial_parallel_quorum"]
    ser = {r["key"]: r for r in m1["serial_rows"]}
    assert abs(ser["5x99.95%"]["avail_pct"] - 99.7502) < 0.001
    assert abs(ser["10x99.9%"]["avail_pct"] - 99.0045) < 0.001
    assert abs(ser["3x99%_sync_write"]["avail_pct"] - 97.0299) < 0.001  # book prints ~97.03%
    q = {r["config"]: r["avail_pct"] for r in m1["quorum_rows"]}
    assert abs(q["1-of-3"] - 99.9999) < 0.0001
    assert abs(q["2-of-3"] - 99.9702) < 0.0001
    assert abs(q["3-of-4"] - 99.9408) < 0.0001
    assert abs(q["3-of-5"] - 99.9990) < 0.0001

    m2 = data["models"]["common_cause_and_correlation"]
    cc = {r["replicas"]: r for r in m2["cc_rows"]}
    assert abs(cc[2]["unavail_pct"] - 0.50251) < 0.0001
    assert abs(cc[2]["avail_pct"] - 99.49749) < 0.0001
    assert abs(cc[3]["avail_pct"] - 99.49999) < 0.0001
    assert abs(cc[5]["avail_pct"] - 99.50000) < 0.0001
    assert abs(m2["cc_2_vs_indep_ratio"] - 50.25) < 0.05
    assert abs(m2["ford_osdi10_mttf_ratio"] - 197.95) < 0.1  # book prints ~198x
    assert abs(m2["recovery_quadratic_gain"] - 1296.0) < 1e-6
    assert abs(m2["cluster_100_racks_per_year"] - 9.80) < 0.05
    assert abs(m2["cluster_100_racks_per_month"] - 0.82) < 0.01

    m3 = data["models"]["hardware_and_gray_failure"]
    assert m3["dram_10k_servers"]["affected_dimms_per_yr"] == 6_400
    assert abs(m3["gray_failure_5_switches"]["any_gray_pct"] - 0.499) < 0.002  # book prints ~0.5%

    m4 = data["models"]["blast_radius_and_static_stability"]
    ss = m4["shuffle_sharding"]
    assert ss["combos_8_2"] == 28
    assert abs(ss["exact_overlap_pct"] - 3.57) < 0.05  # book rounds ~3.6%
    assert abs(ss["partial_1_overlap_pct"] - 42.86) < 0.05  # book rounds ~42.9%
    assert abs(ss["expected_exact_peers_of_100"] - 3.54) < 0.05  # book rounds ~3.5
    assert abs(ss["improvement_vs_4shards"] - 7.0) < 1e-6
    assert ss["route53_combos_2048_4"] == 730_862_190_080
    az = {r["az_count"]: r for r in m4["static_stability_azs"]}
    assert abs(az[3]["util_cap_pct"] - 66.67) < 0.05
    assert abs(az[3]["overprovision_pct"] - 50.0) < 1e-6

    print("SELFTEST PASS: SRE-03 all 4 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["serial_parallel_quorum"]
    print("=== Model 1: Serial vs k-of-n Quorum (§1.2, §2.1, §2.4) ===")
    for r in m1["serial_rows"]:
        print(f"  Serial {r['key']:<18}: {r['avail_pct']:.4f}% ({r['month_down_min']:.2f}m/mo)")
    for r in m1["quorum_rows"]:
        print(f"  Quorum {r['config']:<18}: {r['avail_pct']:.4f}%")

    m2 = data["models"]["common_cause_and_correlation"]
    print("\n=== Model 2: Common-Cause & Correlated Failures (§2.2, §3) ===")
    for r in m2["cc_rows"]:
        print(f"  n={r['replicas']}: U={r['unavail_pct']:.5f}%, A={r['avail_pct']:.5f}%")
    print(
        f"  OSDI'10 3-replica MTTF gap={m2['ford_osdi10_mttf_ratio']:.2f}x | "
        f"Recovery 36x -> {m2['recovery_quadratic_gain']:.0f}x | "
        f"100 racks -> {m2['cluster_100_racks_per_year']:.2f}/yr ({m2['cluster_100_racks_per_month']:.2f}/mo)"
    )

    m3 = data["models"]["hardware_and_gray_failure"]
    print("\n=== Model 3: Hardware & Gray Failure (§4.3, §5.2) ===")
    print(
        f"  DRAM: {m3['dram_10k_servers']['affected_dimms_per_yr']:,} DIMMs/yr | "
        f"5 switches gray risk: {m3['gray_failure_5_switches']['any_gray_pct']:.4f}%"
    )

    m4 = data["models"]["blast_radius_and_static_stability"]
    ss = m4["shuffle_sharding"]
    print("\n=== Model 4: Blast Radius & Static Stability (§7–8) ===")
    print(
        f"  Shuffle C(8,2)={ss['combos_8_2']}, exact={ss['exact_overlap_pct']:.2f}% "
        f"({ss['improvement_vs_4shards']:.0f}x vs 4-shard), Route 53 C(2048,4)={ss['route53_combos_2048_4']:,}"
    )
    for r in m4["static_stability_azs"]:
        print(
            f"  {r['az_count']} AZs: util_cap={r['util_cap_pct']:.2f}%, overprov=+{r['overprovision_pct']:.2f}%"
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
