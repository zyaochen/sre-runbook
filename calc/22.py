#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-22: Cloud Also Fails (Outages, Multi-Region/Multi-Cloud & FinOps).

Covers three quantitative models cited in book/22-cloud-also-fails.md:
  1. Eight public cloud outage durations vs Platinum/Gold/Silver RTO tiers (§2.1, §5.3, §11.2).
  2. EC2 regional SLA credit tiers vs 99.9% SLO monthly error budget consumption (§1.3, §5.1–5.2).
  3. Multi-AZ / multi-region capacity multipliers, cross-AZ transfer cost & Spot windows (§1.2, §6.2, §9).

Standard library only. Usage:
  python3 calc/22.py
  python3 calc/22.py --selftest
  python3 calc/22.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def public_cloud_outages_vs_rto() -> Dict[str, Any]:
    """Model 1: Eight public cloud outage durations reproduced from report timestamps vs RTO tiers (§2.1, §5.3)."""
    def _hm(h: int, m: int) -> int:
        return h * 60 + m

    raw_incidents = [
        ("aws_s3_2017", "us-east-1", _hm(13, 54) - _hm(9, 37)),                  # 257 min (4h 17m)
        ("gcp_net_2019", "us-multi-region", _hm(16, 10) - _hm(11, 45)),          # 265 min (4h 25m)
        ("aws_kinesis_2020", "us-east-1", _hm(22, 23) - _hm(5, 15)),             # 1,028 min (17h 8m)
        ("aws_intnet_2021", "us-east-1", _hm(14, 22) - _hm(7, 30)),              # 412 min (6h 52m)
        ("azure_wan_2023", "multi-region", _hm(12, 43) - _hm(7, 8)),             # 335 min (5h 35m)
        ("gcp_sc_2025", "global", _hm(13, 49) - _hm(10, 49)),                    # 180 min (3h 0m)
        ("aws_ddb_dns_2025", "us-east-1", (24 * 60 - _hm(23, 48)) + _hm(14, 20)),  # 872 min (14h 32m)
        ("cloudflare_2025", "global", _hm(17, 6) - _hm(11, 20)),                 # 346 min (5h 46m)
    ]

    rows: List[Dict[str, Any]] = []
    for key, scope, mins in raw_incidents:
        rows.append(
            {
                "key": key,
                "scope": scope,
                "duration_min": mins,
                "hours_and_min": [mins // 60, mins % 60],
                "within_platinum_15m": mins <= 15,
                "within_gold_4h_example": mins <= 240,
                "within_gold_6h": mins <= 360,
            }
        )

    # §3.2 AWS 2025-10-19/20 EC2 API / launch disruption: 23:48 -> 13:50 = 842 min (~14h)
    ec2_launch_2025_min = (24 * 60 - _hm(23, 48)) + _hm(13, 50)

    return {
        "incidents": rows,
        "min_duration_min": min(r["duration_min"] for r in rows),
        "max_duration_min": max(r["duration_min"] for r in rows),
        "platinum_15m_met_count": sum(1 for r in rows if r["within_platinum_15m"]),
        "gold_6h_met_count": sum(1 for r in rows if r["within_gold_6h"]),
        "gold_6h_exceed_count": sum(1 for r in rows if not r["within_gold_6h"]),
        "gold_4h_exceed_count": sum(1 for r in rows if not r["within_gold_4h_example"]),
        "platinum_detect_plus_human_min": 5 + 10,
        "aws_2025_ec2_launch_disruption_min": ec2_launch_2025_min,
    }


def sla_credits_vs_error_budget() -> Dict[str, Any]:
    """Model 2: EC2 regional SLA credit brackets vs 99.9% SLO monthly budget (§1.3, §5.1–5.2)."""
    month_min = 30.0 * 24.0 * 60.0  # 43,200 min
    slo_999_budget_min = month_min * 0.001  # 43.2 min
    instance_sla_995_down_min = month_min * (1.0 - 0.995)   # 216.0 min (3.6h)
    regional_sla_9999_down_min = month_min * (1.0 - 0.9999)  # 4.32 min

    def _ec2_credit_pct(avail_pct: float) -> int:
        if avail_pct >= 99.99:
            return 0
        if avail_pct >= 99.0:
            return 10
        if avail_pct >= 95.0:
            return 30
        return 100

    rows: List[Dict[str, Any]] = []
    for label, down_min in (
        ("4h17m", 257),
        ("6h52m", 412),
        ("7h00m", 420),
        ("17h08m", 1_028),
    ):
        avail_pct = (1.0 - down_min / month_min) * 100.0
        credit_pct = _ec2_credit_pct(avail_pct)
        budget_mult = down_min / slo_999_budget_min
        rows.append(
            {
                "label": label,
                "down_min": down_min,
                "monthly_avail_pct": round(avail_pct, 2),
                "ec2_credit_pct": credit_pct,
                "credit_on_100k_spend": round(100_000 * (credit_pct / 100.0)),
                "slo_999_budget_months": round(budget_mult, 1),
            }
        )

    return {
        "month_min": month_min,
        "slo_999_budget_min": round(slo_999_budget_min, 2),
        "instance_sla_995_down_h": round(instance_sla_995_down_min / 60.0, 2),
        "regional_sla_9999_down_min": round(regional_sla_9999_down_min, 2),
        "rows": rows,
    }


def redundancy_cost_and_spot_windows() -> Dict[str, Any]:
    """Model 3: Multi-AZ/multi-region capacity multipliers, cross-AZ transfer & Spot windows (§6.2, §9)."""
    single_region_3az_mult = 3.0 / 2.0        # 1.5x peak capacity
    hot_standby_2region_mult = 2.0 * single_region_3az_mult  # 3.0x peak capacity

    # §9.2 AWS cross-AZ data transfer: $0.01/GB each direction (out + in = $0.02/GB), 50 TB = 50,000 GB
    monthly_tb = 50
    rate_per_gb_each_dir_usd = 0.01
    monthly_cross_az_usd = monthly_tb * 1_000 * (2 * rate_per_gb_each_dir_usd)

    # §9.1 Spot notice times vs 45s example drain time
    drain_s = 45
    spot_rows = [
        {"cloud": "AWS", "notice_s": 120, "fits_45s_drain": 120 >= drain_s},
        {"cloud": "Azure", "notice_s": 30, "fits_45s_drain": 30 >= drain_s},
        {"cloud": "GCP_default", "notice_s": 30, "fits_45s_drain": 30 >= drain_s},
        {"cloud": "GCP_configured_120s", "notice_s": 120, "fits_45s_drain": 120 >= drain_s},
    ]

    return {
        "capacity_multipliers": {
            "single_region_3az_n_minus_1": single_region_3az_mult,
            "two_region_hot_standby_3az": hot_standby_2region_mult,
        },
        "cross_az_transfer": {
            "monthly_tb": monthly_tb,
            "usd_per_gb_each_direction": rate_per_gb_each_dir_usd,
            "monthly_cost_usd": round(monthly_cross_az_usd, 2),
        },
        "spot_notice_rows": spot_rows,
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-22",
        "models": {
            "public_cloud_outages_vs_rto": public_cloud_outages_vs_rto(),
            "sla_credits_vs_error_budget": sla_credits_vs_error_budget(),
            "redundancy_cost_and_spot_windows": redundancy_cost_and_spot_windows(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["public_cloud_outages_vs_rto"]
    by_k = {r["key"]: r["duration_min"] for r in m1["incidents"]}
    assert by_k["aws_s3_2017"] == 257 and by_k["gcp_net_2019"] == 265
    assert by_k["aws_kinesis_2020"] == 1028 and by_k["aws_intnet_2021"] == 412
    assert by_k["azure_wan_2023"] == 335 and by_k["gcp_sc_2025"] == 180
    assert by_k["aws_ddb_dns_2025"] == 872 and by_k["cloudflare_2025"] == 346
    assert m1["platinum_15m_met_count"] == 0
    assert m1["gold_6h_met_count"] == 5 and m1["gold_6h_exceed_count"] == 3
    assert m1["gold_4h_exceed_count"] == 7
    assert m1["aws_2025_ec2_launch_disruption_min"] == 842

    m2 = data["models"]["sla_credits_vs_error_budget"]
    assert m2["instance_sla_995_down_h"] == 3.6
    assert m2["regional_sla_9999_down_min"] == 4.32
    r_by = {r["label"]: r for r in m2["rows"]}
    assert r_by["4h17m"]["monthly_avail_pct"] == 99.41 and r_by["4h17m"]["ec2_credit_pct"] == 10
    assert r_by["4h17m"]["slo_999_budget_months"] == 5.9
    assert r_by["6h52m"]["monthly_avail_pct"] == 99.05 and r_by["6h52m"]["slo_999_budget_months"] == 9.5
    assert r_by["7h00m"]["monthly_avail_pct"] == 99.03 and r_by["7h00m"]["credit_on_100k_spend"] == 10_000
    assert r_by["17h08m"]["monthly_avail_pct"] == 97.62 and r_by["17h08m"]["ec2_credit_pct"] == 30
    assert r_by["17h08m"]["slo_999_budget_months"] == 23.8

    m3 = data["models"]["redundancy_cost_and_spot_windows"]
    assert m3["capacity_multipliers"]["single_region_3az_n_minus_1"] == 1.5
    assert m3["capacity_multipliers"]["two_region_hot_standby_3az"] == 3.0
    assert m3["cross_az_transfer"]["monthly_cost_usd"] == 1000.0
    sp = {r["cloud"]: r["fits_45s_drain"] for r in m3["spot_notice_rows"]}
    assert sp["AWS"] and not sp["Azure"] and not sp["GCP_default"] and sp["GCP_configured_120s"]

    print("SELFTEST PASS: SRE-22 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["public_cloud_outages_vs_rto"]
    print("=== Model 1: Public Cloud Outages vs RTO Tiers (§2.1, §5.3) ===")
    for r in m1["incidents"]:
        h, m = r["hours_and_min"]
        print(f"  {r['key']:<18} {h:2d}h{m:02d}m ({r['duration_min']:4d}m)  <=6h:{r['within_gold_6h']}")
    print(
        f"  Wait-for-cloud pass: Platinum(15m)={m1['platinum_15m_met_count']}/8, "
        f"Gold(6h)={m1['gold_6h_met_count']}/8, Gold-4h={8 - m1['gold_4h_exceed_count']}/8"
    )

    m2 = data["models"]["sla_credits_vs_error_budget"]
    print("\n=== Model 2: EC2 SLA Credit Brackets vs 99.9% Error Budget (§5.1–5.2) ===")
    for r in m2["rows"]:
        print(
            f"  {r['label']:<7} avail={r['monthly_avail_pct']:6.2f}%, "
            f"credit={r['ec2_credit_pct']:2d}% (${r['credit_on_100k_spend']:>6,}/100k), "
            f"burns {r['slo_999_budget_months']:4.1f} months of 99.9% budget"
        )

    m3 = data["models"]["redundancy_cost_and_spot_windows"]
    print("\n=== Model 3: Multi-Region Capacity, Cross-AZ Cost & Spot Windows (§6.2, §9) ===")
    cm = m3["capacity_multipliers"]
    print(
        f"  Capacity: 3-AZ={cm['single_region_3az_n_minus_1']}x, "
        f"2-Region hot standby={cm['two_region_hot_standby_3az']}x | "
        f"50TB cross-AZ=${m3['cross_az_transfer']['monthly_cost_usd']:,.0f}/mo"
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
