#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-12: Multi-Active, Static Stability, Cells & Write Conflicts.

Covers three quantitative models cited in book/12-multi-active-cells.md:
  1. Static stability overprovisioning across r AZs, under-provision overload & budget burn vs blast radius (§1.2, §3.2, §3.5, §10).
  2. Active-passive RTO breakdown, exponential cell wave rollout & shuffle sharding combinations (§2.4, §6.1–6.2).
  3. Multi-active Poisson write-conflict frequency, LWW balance loss & Jepsen Kafka loss (§7.3, §8.2–8.3, §8.5).

Standard library only. Usage:
  python3 calc/12.py
  python3 calc/12.py --selftest
  python3 calc/12.py --json
"""

from __future__ import annotations

import json
import math
import sys
from typing import Any, Dict, List


def static_stability_and_blast_radius() -> Dict[str, Any]:
    """Model 1: Static stability overprovisioning, under-provisioning overload & budget impact (§1.2, §3, §10)."""
    az_rows: List[Dict[str, Any]] = []
    for r in (2, 3, 4, 5, 6):
        overprov_pct = (1.0 / (r - 1)) * 100.0
        normal_util_pct = ((r - 1) / r) * 100.0
        blast_pct = (1.0 / r) * 100.0
        az_rows.append(
            {
                "az_count": r,
                "overprovision_pct": round(overprov_pct, 2),
                "normal_peak_util_pct": round(normal_util_pct, 2),
                "blast_radius_pct": round(blast_pct, 2),
            }
        )

    # §3.5 Under-provision trap: 3 AZs with 25% overprovision (total 125)
    remaining_cap = 125.0 * (2.0 / 3.0)
    overload_ratio_pct = (100.0 / remaining_cap) * 100.0

    # §10.1 Stateless cell failover: 10 cells @ 70% normal -> 9 remaining
    stateless_cell_post_loss_pct = 70.0 * (10.0 / 9.0)

    # §10.3 Error budget burn on 99.99% annual (52.56 min) for a 2.5 min event
    annual_budget_9999_min = 52.56
    az_drain_equiv_min = 2.5 * (1.0 / 3.0)
    auth_outage_equiv_min = 2.5 * 1.0

    return {
        "az_rows": az_rows,
        "underprovision_3az_25pct": {
            "remaining_cap": round(remaining_cap, 2),
            "post_loss_load_pct": round(overload_ratio_pct, 1),
            "overload_pct": round(overload_ratio_pct - 100.0, 1),
        },
        "stateless_10cell_post_loss_util_pct": round(stateless_cell_post_loss_pct, 2),
        "budget_burn_9999_annual": {
            "az_drain_2m30s_equiv_min": round(az_drain_equiv_min, 3),
            "az_drains_per_year": round(annual_budget_9999_min / az_drain_equiv_min, 2),
            "shared_auth_2m30s_equiv_min": auth_outage_equiv_min,
            "shared_auth_events_per_year": round(annual_budget_9999_min / auth_outage_equiv_min, 2),
        },
    }


def failover_rto_cell_waves_and_shuffle() -> Dict[str, Any]:
    """Model 2: Active-passive RTO sum, linear vs exponential cell rollout & shuffle sharding (§2.4, §6)."""
    # §2.4 Active-passive RTO breakdown
    rto_parts = {"detect_s": 30, "confirm_s": 15, "elect_s": 60, "reconnect_s": 10}
    rto_total_s = sum(rto_parts.values())

    # §6.1 50 cells @ 1h/wave: linear vs exponential (1, 2, 4, 8, 16, 19)
    total_cells = 50
    exp_waves = math.ceil(math.log2(total_cells + 1))

    # §6.2 Shuffle sharding
    c_8_2 = math.comb(8, 2)
    c_2048_4 = math.comb(2048, 4)

    return {
        "active_passive_rto": {**rto_parts, "total_s": rto_total_s},
        "cell_rollout_50": {
            "linear_hours": total_cells,
            "exponential_waves_hours": exp_waves,
        },
        "shuffle_sharding": {
            "fixed_4shard_blast_pct": 25.0,
            "c_8_2": c_8_2,
            "exact_collision_pct": round(1.0 / c_8_2 * 100.0, 2),
            "improvement_factor": round(0.25 / (1.0 / c_8_2), 2),
            "route53_c_2048_4": c_2048_4,
        },
    }


def multi_active_write_conflicts_and_jepsen() -> Dict[str, Any]:
    """Model 3: Poisson write-conflict model (L=1s), LWW balance error & Jepsen Kafka (§7.3, §8.2–8.5)."""
    lag_s = 1.0
    conflict_rows: List[Dict[str, Any]] = []
    for rate in (0.001, 0.01, 0.1):
        writes_per_h = rate * 3_600.0
        p_conflict = 1.0 - math.exp(-rate * lag_s)
        conflicts_per_h = writes_per_h * p_conflict
        mean_interval_h = 1.0 / conflicts_per_h
        conflict_rows.append(
            {
                "rate_per_s": rate,
                "writes_per_h": round(writes_per_h, 1),
                "p_conflict_pct": round(p_conflict * 100.0, 2),
                "conflicts_per_h": round(conflicts_per_h, 4),
                "mean_interval_h": round(mean_interval_h, 2),
                "mean_interval_min": round(mean_interval_h * 60.0, 2),
            }
        )

    # §8.2 LWW balance loss: 100 - 50 - 30 = 20 true, LWW keeps 70 -> 50 lost
    lww_true_balance = 100 - 50 - 30
    lww_kept_balance = 70

    # §8.5 Jepsen Kafka 0.8: 520 / 987 lost
    jepsen_loss_pct = (520.0 / 987.0) * 100.0
    cosmos_99999_annual_min = 365.0 * 24.0 * 60.0 * (1.0 - 0.99999)

    return {
        "poisson_conflicts_1s_lag": conflict_rows,
        "lww_balance_example": {
            "true_balance": lww_true_balance,
            "lww_kept_balance": lww_kept_balance,
            "silently_lost_debit": lww_kept_balance - lww_true_balance,
        },
        "jepsen_kafka_08_loss_pct": round(jepsen_loss_pct, 2),
        "cosmos_99999_annual_downtime_min": round(cosmos_99999_annual_min, 2),
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-12",
        "models": {
            "static_stability_and_blast_radius": static_stability_and_blast_radius(),
            "failover_rto_cell_waves_and_shuffle": failover_rto_cell_waves_and_shuffle(),
            "multi_active_write_conflicts_and_jepsen": multi_active_write_conflicts_and_jepsen(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["static_stability_and_blast_radius"]
    az = {r["az_count"]: r for r in m1["az_rows"]}
    assert az[2]["overprovision_pct"] == 100.0 and az[2]["normal_peak_util_pct"] == 50.0
    assert az[3]["overprovision_pct"] == 50.0 and abs(az[3]["normal_peak_util_pct"] - 66.67) < 0.05
    assert abs(az[4]["overprovision_pct"] - 33.33) < 0.05 and az[4]["normal_peak_util_pct"] == 75.0
    assert az[5]["overprovision_pct"] == 25.0 and az[6]["overprovision_pct"] == 20.0
    assert m1["underprovision_3az_25pct"]["overload_pct"] == 20.0
    assert abs(m1["stateless_10cell_post_loss_util_pct"] - 77.78) < 0.05  # book rounds 77.8%
    bb = m1["budget_burn_9999_annual"]
    assert abs(bb["az_drain_2m30s_equiv_min"] - 0.833) < 0.005  # book rounds 0.83 min
    assert abs(bb["az_drains_per_year"] - 63.07) < 0.1  # book prints 63
    assert abs(bb["shared_auth_events_per_year"] - 21.02) < 0.1  # book prints 21

    m2 = data["models"]["failover_rto_cell_waves_and_shuffle"]
    assert m2["active_passive_rto"]["total_s"] == 115
    assert m2["cell_rollout_50"]["linear_hours"] == 50 and m2["cell_rollout_50"]["exponential_waves_hours"] == 6
    ss = m2["shuffle_sharding"]
    assert ss["c_8_2"] == 28 and abs(ss["exact_collision_pct"] - 3.57) < 0.05  # book rounds 3.6%
    assert ss["improvement_factor"] == 7.0
    assert ss["route53_c_2048_4"] == 730_862_190_080

    m3 = data["models"]["multi_active_write_conflicts_and_jepsen"]
    cr = {r["rate_per_s"]: r for r in m3["poisson_conflicts_1s_lag"]}
    assert abs(cr[0.001]["p_conflict_pct"] - 0.10) < 0.01
    assert abs(cr[0.001]["mean_interval_h"] - 277.9) < 0.5  # book prints ~278 h
    assert abs(cr[0.01]["p_conflict_pct"] - 1.00) < 0.01
    assert abs(cr[0.01]["mean_interval_h"] - 2.79) < 0.05   # book prints ~2.8 h
    assert abs(cr[0.1]["p_conflict_pct"] - 9.52) < 0.01
    assert abs(cr[0.1]["conflicts_per_h"] - 34.26) < 0.1    # book rounds 34
    assert abs(cr[0.1]["mean_interval_min"] - 1.75) < 0.05  # book prints ~1.8 min
    assert m3["lww_balance_example"]["silently_lost_debit"] == 50
    assert abs(m3["jepsen_kafka_08_loss_pct"] - 52.68) < 0.05
    assert abs(m3["cosmos_99999_annual_downtime_min"] - 5.26) < 0.01

    print("SELFTEST PASS: SRE-12 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["static_stability_and_blast_radius"]
    print("=== Model 1: Static Stability & Error-Budget Burn vs Blast Radius (§1.2, §3, §10) ===")
    for r in m1["az_rows"]:
        print(
            f"  r={r['az_count']} AZs: overprov={r['overprovision_pct']:6.2f}%, "
            f"normal_util={r['normal_peak_util_pct']:5.2f}%, blast={r['blast_radius_pct']:5.2f}%"
        )
    bb = m1["budget_burn_9999_annual"]
    print(
        f"  99.99% annual (52.56m): 2.5m AZ drain={bb['az_drain_2m30s_equiv_min']}m ({bb['az_drains_per_year']:.0f}/yr) vs "
        f"shared auth={bb['shared_auth_2m30s_equiv_min']}m ({bb['shared_auth_events_per_year']:.0f}/yr)"
    )

    m2 = data["models"]["failover_rto_cell_waves_and_shuffle"]
    print("\n=== Model 2: Active-Passive RTO, Cell Waves & Shuffle Sharding (§2.4, §6) ===")
    print(
        f"  Active-passive RTO={m2['active_passive_rto']['total_s']}s | "
        f"50 cells: linear={m2['cell_rollout_50']['linear_hours']}h vs exp={m2['cell_rollout_50']['exponential_waves_hours']}h"
    )
    ss = m2["shuffle_sharding"]
    print(
        f"  Shuffle C(8,2)={ss['c_8_2']} ({ss['exact_collision_pct']}%, {ss['improvement_factor']}x vs 4-shard) | "
        f"Route53 C(2048,4)={ss['route53_c_2048_4']:,}"
    )

    m3 = data["models"]["multi_active_write_conflicts_and_jepsen"]
    print("\n=== Model 3: Multi-Active Write Conflicts (L=1s) & Jepsen (§8) ===")
    for r in m3["poisson_conflicts_1s_lag"]:
        print(
            f"  λ={r['rate_per_s']:5.3f}/s ({r['writes_per_h']:5.1f}/h): P={r['p_conflict_pct']:5.2f}%, "
            f"conflicts/h={r['conflicts_per_h']:7.4f}, interval={r['mean_interval_h']:.2f}h ({r['mean_interval_min']:.2f}m)"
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
