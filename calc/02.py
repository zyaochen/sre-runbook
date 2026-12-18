#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-02: SLI, SLO & Error Budget Math.

Covers four quantitative models cited in book/02-slo-math.md:
  1. Time-based vs request-based availability caliber & error budget counts (§3, §7.1–7.2).
  2. Availability table ("Rule of Nines"), maintenance window absorption & SLA/SLO buffer (§4.1, §8.4, §10).
  3. Serial dependency multiplication, reverse Extra-9 rule, fan-out & hedged requests (§5.1–5.4, §6.5, §10.4).
  4. Burn rate, budget exhaustion time & multi-window alerting reset tail (§9.1–9.6, §11.3).

Standard library only. Usage:
  python3 calc/02.py
  python3 calc/02.py --selftest
  python3 calc/02.py --json
"""

from __future__ import annotations

import json
import math
import sys
from typing import Any, Dict, List


def availability_calibers_and_budgets() -> Dict[str, Any]:
    """Model 1: Time vs request availability caliber & request-budget calculations (§3, §7.1–7.2)."""
    month_min = 30 * 24 * 60  # 43,200 min
    outage_min = 10.0
    peak_mult = 3.0
    trough_mult = 0.3

    time_loss_pct = (outage_min / month_min) * 100.0
    time_avail_pct = 100.0 - time_loss_pct

    req_peak_loss_pct = ((outage_min * peak_mult) / month_min) * 100.0
    req_peak_avail_pct = 100.0 - req_peak_loss_pct

    req_trough_loss_pct = ((outage_min * trough_mult) / month_min) * 100.0
    req_trough_avail_pct = 100.0 - req_trough_loss_pct

    # Daily peak/trough example (§3): 1M peak + 0.1M trough, 0.5M failed in 2h (1/12 day)
    day_req_avail_pct = ((1_100_000 - 500_000) / 1_100_000) * 100.0
    day_time_avail_pct = (11.0 / 12.0) * 100.0

    # Request budgets (§7.1–7.2)
    req_budget_workbook = int(round(3_000_000 * 0.001))     # 3,000
    req_budget_28d = int(round(28 * 10_000_000 * 0.001))    # 280,000
    time_budget_28d_min = 28 * 24 * 60 * 0.001              # 40.32 min

    return {
        "outage_10m_3x_peak": {
            "month_min": month_min,
            "time_loss_pct": round(time_loss_pct, 4),
            "time_avail_pct": round(time_avail_pct, 4),
            "req_peak_loss_pct": round(req_peak_loss_pct, 4),
            "req_peak_avail_pct": round(req_peak_avail_pct, 4),
            "loss_ratio": round(req_peak_loss_pct / time_loss_pct, 4),
            "req_trough_loss_pct": round(req_trough_loss_pct, 4),
            "req_trough_avail_pct": round(req_trough_avail_pct, 4),
        },
        "day_peak_vs_time": {
            "req_avail_pct": round(day_req_avail_pct, 2),
            "time_avail_pct": round(day_time_avail_pct, 2),
        },
        "budgets": {
            "workbook_4wk_3m_bad_reqs": req_budget_workbook,
            "example_28d_280m_bad_reqs": req_budget_28d,
            "example_5k_change_pct": round(5_000 / req_budget_28d * 100.0, 2),
            "time_budget_28d_min": round(time_budget_28d_min, 2),
            "outage_10m_of_28d_pct": round(10.0 / time_budget_28d_min * 100.0, 2),
        },
    }


def nines_maintenance_and_sla() -> Dict[str, Any]:
    """Model 2: Availability table, planned maintenance absorption & SLA buffer (§4.1, §8.4, §10)."""
    tiers = (0.99, 0.999, 0.9995, 0.9999, 0.99999)
    rows: List[Dict[str, float]] = []
    for slo in tiers:
        unavail = 1.0 - slo
        rows.append(
            {
                "slo_pct": round(slo * 100.0, 5),
                "year_min": round(unavail * 365 * 24 * 60, 2),
                "month_30d_min": round(unavail * 30 * 24 * 60, 3),
                "window_28d_min": round(unavail * 28 * 24 * 60, 3),
                "week_min": round(unavail * 7 * 24 * 60, 3),
            }
        )

    # §8.4 planned maintenance 60 min/month
    month_min = 43_200.0
    maint_only_avail_pct = (1.0 - 60.0 / month_min) * 100.0
    combined_down_min = 43.2 + 60.0  # 103.2 min
    external_cap_pct = (1.0 - combined_down_min / month_min) * 100.0

    # §10.2 EC2 single instance 99.5% vs multi-AZ 99.99%
    ec2_single_min = 0.005 * month_min   # 216 min
    ec2_multiaz_min = 0.0001 * month_min  # 4.32 min

    return {
        "nines_table": rows,
        "maintenance_60m": {
            "maint_only_max_avail_pct": round(maint_only_avail_pct, 3),
            "combined_down_min": combined_down_min,
            "external_commitment_cap_pct": round(external_cap_pct, 2),
        },
        "ec2_sla_gap": {
            "single_instance_min": round(ec2_single_min, 2),
            "multi_az_min": round(ec2_multiaz_min, 2),
            "ratio": round(ec2_single_min / ec2_multiaz_min, 2),
        },
    }


def dependency_and_fanout() -> Dict[str, Any]:
    """Model 3: Serial multiplication, reverse Extra-9, fan-out & hedging (§5.1–5.4, §6.5, §10.4)."""
    serial_rows = [
        {"n": 10, "each_pct": 99.9, "product_pct": round((0.999 ** 10) * 100.0, 4)},
        {"n": 5, "each_pct": 99.95, "product_pct": round((0.9995 ** 5) * 100.0, 4)},
        {"n": 10, "each_pct": 99.99, "product_pct": round((0.9999 ** 10) * 100.0, 4)},
    ]
    reverse_5_for_9995_pct = (0.9995 ** (1.0 / 5.0)) * 100.0
    shared_storage_req_pct = (0.9995 / 0.9996) * 100.0
    tiered_tree_pct = (0.9998 * 0.9998 * 0.9999) * 100.0
    cloud_cap_pct = (0.999 * 0.995) * 100.0

    # §5.3–5.4 Tail at Scale fan-out & BigTable hedging
    fanout_100_slow_pct = (1.0 - (0.99 ** 100)) * 100.0
    hedging_speedup = 1800.0 / 74.0

    return {
        "serial_rows": serial_rows,
        "reverse_5_for_9995_pct": round(reverse_5_for_9995_pct, 4),
        "shared_storage_req_pct": round(shared_storage_req_pct, 4),
        "tiered_tree_pct": round(tiered_tree_pct, 4),
        "cloud_dep_cap_pct": round(cloud_cap_pct, 4),
        "fanout_100_slow_pct": round(fanout_100_slow_pct, 2),
        "bigtable_hedging_speedup": round(hedging_speedup, 2),
    }


def burn_rate_and_alerting() -> Dict[str, Any]:
    """Model 4: Burn rate exhaustion, multi-window thresholds & reset tail (§9.1–9.6, §11.3)."""
    slo = 0.999
    err_budget_rate = 1.0 - slo
    month_hours = 30 * 24  # 720 h
    month_min = 43_200.0

    cases = [
        ("page_fast", 1.0, 5.0 / 60.0, 0.0144),
        ("page_slow", 6.0, 0.5, 0.006),
        ("ticket", 72.0, 6.0, 0.001),
        ("critical_br50", 1.0, 5.0 / 60.0, 0.05),
    ]
    rows: List[Dict[str, Any]] = []
    for key, long_h, short_h, err_rate in cases:
        br = err_rate / err_budget_rate
        exhaust_h = month_hours / br
        window_burn_pct = (br * long_h / month_hours) * 100.0
        rows.append(
            {
                "key": key,
                "error_rate_pct": round(err_rate * 100.0, 3),
                "burn_rate": round(br, 2),
                "long_window_h": long_h,
                "short_window_h": round(short_h, 4),
                "window_budget_burn_pct": round(window_burn_pct, 2),
                "exhaust_hours": round(exhaust_h, 2),
            }
        )

    # §9.5 5-min 100% outage reset tail
    full_5m_br = 1.0 / err_budget_rate  # 1000
    full_5m_1h_avg_br = full_5m_br * 5.0 / 60.0
    full_5m_budget_pct = full_5m_br * 5.0 / month_min * 100.0

    # §11.3 5-min 1.44% spike
    spike_5m_1h_err_pct = 1.44 * 5.0 / 60.0
    spike_5m_budget_pct = 14.4 * 5.0 / month_min * 100.0

    return {
        "slo_pct": slo * 100.0,
        "tiers": rows,
        "reset_tail_5m_full_outage": {
            "instant_br": full_5m_br,
            "avg_1h_br": round(full_5m_1h_avg_br, 2),
            "budget_consumed_pct": round(full_5m_budget_pct, 2),
        },
        "spike_5m_at_14_4_br": {
            "avg_1h_error_rate_pct": round(spike_5m_1h_err_pct, 3),
            "budget_consumed_pct": round(spike_5m_budget_pct, 3),
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-02",
        "models": {
            "availability_calibers_and_budgets": availability_calibers_and_budgets(),
            "nines_maintenance_and_sla": nines_maintenance_and_sla(),
            "dependency_and_fanout": dependency_and_fanout(),
            "burn_rate_and_alerting": burn_rate_and_alerting(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["availability_calibers_and_budgets"]
    p = m1["outage_10m_3x_peak"]
    assert abs(p["time_avail_pct"] - 99.9769) < 0.0002
    assert abs(p["req_peak_avail_pct"] - 99.9306) < 0.0002
    assert abs(p["loss_ratio"] - 3.0) < 1e-6
    assert abs(p["req_trough_loss_pct"] - 0.0069) < 0.0001
    assert abs(m1["day_peak_vs_time"]["req_avail_pct"] - 54.55) < 0.06  # book rounds 54.5%
    assert abs(m1["day_peak_vs_time"]["time_avail_pct"] - 91.67) < 0.05  # book rounds 91.7%
    assert m1["budgets"]["workbook_4wk_3m_bad_reqs"] == 3_000
    assert m1["budgets"]["example_28d_280m_bad_reqs"] == 280_000
    assert abs(m1["budgets"]["time_budget_28d_min"] - 40.32) < 1e-6

    m2 = data["models"]["nines_maintenance_and_sla"]
    nt = {r["slo_pct"]: r for r in m2["nines_table"]}
    assert abs(nt[99.9]["month_30d_min"] - 43.2) < 1e-6
    assert abs(nt[99.99]["month_30d_min"] - 4.32) < 1e-6
    assert abs(nt[99.999]["month_30d_min"] - 0.432) < 1e-6
    assert abs(m2["maintenance_60m"]["maint_only_max_avail_pct"] - 99.861) < 0.001
    assert abs(m2["maintenance_60m"]["external_commitment_cap_pct"] - 99.76) < 0.01
    assert abs(m2["ec2_sla_gap"]["ratio"] - 50.0) < 1e-6

    m3 = data["models"]["dependency_and_fanout"]
    assert abs(m3["serial_rows"][0]["product_pct"] - 99.0045) < 0.001  # book prints 99.004%
    assert abs(m3["serial_rows"][1]["product_pct"] - 99.7502) < 0.001  # book prints 99.750%
    assert abs(m3["serial_rows"][2]["product_pct"] - 99.9000) < 0.001
    assert abs(m3["reverse_5_for_9995_pct"] - 99.9900) < 0.0002
    assert abs(m3["shared_storage_req_pct"] - 99.9900) < 0.0002
    assert abs(m3["cloud_dep_cap_pct"] - 99.4005) < 0.001  # book prints 99.40%
    assert abs(m3["fanout_100_slow_pct"] - 63.40) < 0.02
    assert math.isclose(m3["bigtable_hedging_speedup"], 24.32, abs_tol=0.05)  # book prints ~24

    m4 = data["models"]["burn_rate_and_alerting"]
    tiers = {t["key"]: t for t in m4["tiers"]}
    assert abs(tiers["page_fast"]["burn_rate"] - 14.4) < 1e-6
    assert abs(tiers["page_fast"]["window_budget_burn_pct"] - 2.0) < 1e-6
    assert abs(tiers["page_fast"]["exhaust_hours"] - 50.0) < 1e-6
    assert abs(tiers["page_slow"]["burn_rate"] - 6.0) < 1e-6
    assert abs(tiers["page_slow"]["window_budget_burn_pct"] - 5.0) < 1e-6
    assert abs(tiers["page_slow"]["exhaust_hours"] - 120.0) < 1e-6
    assert abs(tiers["ticket"]["window_budget_burn_pct"] - 10.0) < 1e-6
    assert abs(tiers["critical_br50"]["exhaust_hours"] - 14.4) < 1e-6
    assert abs(m4["reset_tail_5m_full_outage"]["avg_1h_br"] - 83.33) < 0.05  # book prints ~83
    assert abs(m4["reset_tail_5m_full_outage"]["budget_consumed_pct"] - 11.57) < 0.05  # book prints ~11.6%
    assert abs(m4["spike_5m_at_14_4_br"]["avg_1h_error_rate_pct"] - 0.12) < 1e-6
    assert abs(m4["spike_5m_at_14_4_br"]["budget_consumed_pct"] - 0.167) < 0.005  # book prints ~0.17%

    print("SELFTEST PASS: SRE-02 all 4 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["availability_calibers_and_budgets"]
    p = m1["outage_10m_3x_peak"]
    print("=== Model 1: Time vs Request Availability Caliber (§3, §7) ===")
    print(
        f"  10m outage @ 3x peak: time={p['time_avail_pct']:.4f}% (loss {p['time_loss_pct']:.4f}%) | "
        f"req={p['req_peak_avail_pct']:.4f}% (loss {p['req_peak_loss_pct']:.4f}%, {p['loss_ratio']:.1f}x)"
    )
    print(
        f"  Budgets: 4wk/3M={m1['budgets']['workbook_4wk_3m_bad_reqs']:,} | "
        f"28d/280M={m1['budgets']['example_28d_280m_bad_reqs']:,} | 28d time={m1['budgets']['time_budget_28d_min']}m"
    )

    m2 = data["models"]["nines_maintenance_and_sla"]
    print("\n=== Model 2: Rule of Nines & Maintenance Absorption (§4.1, §8.4, §10) ===")
    for r in m2["nines_table"]:
        print(
            f"  SLO {r['slo_pct']:7.3f}% | 30d={r['month_30d_min']:7.3f}m | "
            f"28d={r['window_28d_min']:7.3f}m | year={r['year_min']:7.2f}m"
        )
    mt = m2["maintenance_60m"]
    print(
        f"  60m maint: max_avail={mt['maint_only_max_avail_pct']:.3f}%, "
        f"with 99.9% SLO ({mt['combined_down_min']}m) -> external cap {mt['external_commitment_cap_pct']:.2f}%"
    )

    m3 = data["models"]["dependency_and_fanout"]
    print("\n=== Model 3: Serial Dependencies & Fan-out (§5, §6.5, §10.4) ===")
    for r in m3["serial_rows"]:
        print(f"  {r['n']:2d} x {r['each_pct']:.2f}% = {r['product_pct']:.4f}%")
    print(
        f"  Reverse 99.95%^(1/5)={m3['reverse_5_for_9995_pct']:.4f}% | "
        f"Fan-out 100@1%={m3['fanout_100_slow_pct']:.2f}% | Hedging={m3['bigtable_hedging_speedup']:.2f}x"
    )

    m4 = data["models"]["burn_rate_and_alerting"]
    print("\n=== Model 4: Burn Rate & Multi-Window Alerting (§9, §11.3) ===")
    for t in m4["tiers"]:
        print(
            f"  {t['key']:<14} err={t['error_rate_pct']:5.2f}% BR={t['burn_rate']:5.1f} "
            f"long={t['long_window_h']:4.1f}h burn={t['window_budget_burn_pct']:5.2f}% exhaust={t['exhaust_hours']:6.1f}h"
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
