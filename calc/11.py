#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-11: Disaster Recovery Objectives (RTO/RPO), Replication & Backups.

Covers three quantitative models cited in book/11-dr-objectives.md:
  1. Availability vs RTO/RPO, MTD chain, fiber RTT floor & europe-west9 decision budget (§1.2, §1.4, §2.3, §3.2).
  2. Sync RTT penalty, async RPO write loss, FAST'08 corruption & 30-day backup storage (§5.1–5.2, §6.3, §7).
  3. Restore data-transfer throughput physics & four public DR incident timelines (§8, §9, §10.2–10.3).

Standard library only. Usage:
  python3 calc/11.py
  python3 calc/11.py --selftest
  python3 calc/11.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def availability_mtbf_and_rto_budget() -> Dict[str, Any]:
    """Model 1: MTBF/MTTR vs RTO, fiber RTT lower bound & europe-west9 timeline (§1.2, §1.4, §2.3, §3.2)."""
    # §1.4 A = MTBF / (MTBF + MTTR) -> MTBF = MTTR * A / (1 - A)
    mttr_h = 0.5
    avail = 0.999
    mtbf_h = mttr_h * avail / (1.0 - avail)
    annual_downtime_999_h = 8_760.0 * (1.0 - avail)

    # §1.2 MTD chain
    mtd_min = 30 + 15 + 15  # 60 min

    # §2.3 Fiber speed (~200 km/ms) over 2,000 km one-way (4,000 km round trip)
    fiber_rtt_2000km_ms = (2.0 * 2_000.0) / 200.0  # 20 ms

    # §3.2 Google Cloud europe-west9 (2023-04-25)
    ew9_detect_min = (17 * 60 + 31) - (16 * 60 + 46)       # 45 min
    ew9_decide_min = (18 * 60 + 37) - (17 * 60 + 31)       # 66 min
    ew9_pre_action_min = ew9_detect_min + ew9_decide_min   # 111 min
    ew9_spanner_h = ((24 * 60 + 12 * 60 + 47) - (16 * 60 + 46)) / 60.0  # 20.02 h
    ew9_iam_h = ((24 * 60 + 14 * 60 + 42) - (16 * 60 + 46)) / 60.0      # 21.93 h

    return {
        "availability_999": {
            "mttr_h": mttr_h,
            "required_mtbf_h": round(mtbf_h, 2),
            "required_mtbf_days": round(mtbf_h / 24.0, 2),
            "annual_downtime_h": round(annual_downtime_999_h, 2),
        },
        "mtd_chain_min": mtd_min,
        "fiber_rtt_2000km_ms": fiber_rtt_2000km_ms,
        "europe_west9_2023": {
            "detect_min": ew9_detect_min,
            "decide_min": ew9_decide_min,
            "pre_action_min": ew9_pre_action_min,
            "detect_share_of_60m_rto_pct": round(ew9_detect_min / 60.0 * 100.0, 1),
            "overrun_of_60m_rto_min": ew9_pre_action_min - 60,
            "spanner_recover_h": round(ew9_spanner_h, 2),
            "iam_recover_h": round(ew9_iam_h, 2),
        },
    }


def replication_rpo_and_backup_storage() -> Dict[str, Any]:
    """Model 2: Sync RTT overhead, async lost writes & 30-day full vs incremental storage (§5, §6.3, §7)."""
    # §5.1 Sync replication: 70ms RTT * 3 serial commits
    sync_added_ms = 70 * 3

    # §5.2 Async replication max lost writes @ 2,000 writes/s
    write_rate = 2_000
    async_rows: List[Dict[str, Any]] = [
        {"lag_s": lag, "max_lost_writes": int(write_rate * lag)}
        for lag in (0.5, 5.0, 60.0)
    ]

    # §6.3 FAST'08: >400,000 mismatches, 8% during RAID rebuild
    raid_rebuild_mismatches = int(400_000 * 0.08)

    # §7 10 TB DB, 2%/day churn (0.2 TB/day), 30 days retention
    db_tb = 10.0
    daily_inc_tb = db_tb * 0.02
    daily_full_30d_tb = 30 * db_tb
    weekly_full_plus_inc_tb = 5 * db_tb + 25 * daily_inc_tb
    savings_pct = (1.0 - weekly_full_plus_inc_tb / daily_full_30d_tb) * 100.0

    return {
        "sync_3commits_added_ms": sync_added_ms,
        "async_lost_writes_rows": async_rows,
        "fast08_raid_rebuild_mismatches": raid_rebuild_mismatches,
        "backup_storage_30d": {
            "daily_full_tb": round(daily_full_30d_tb, 1),
            "weekly_full_plus_inc_tb": round(weekly_full_plus_inc_tb, 1),
            "savings_pct": round(savings_pct, 2),
        },
    }


def restore_throughput_and_public_incidents() -> Dict[str, Any]:
    """Model 3: Data restore throughput floor & public DR incident timelines (§8, §9, §10)."""
    # §8 Decimal MB convention matching book: 10 TB = 10,000,000 MB
    data_10tb_mb = 10_000_000.0
    restore_500mbs_s = data_10tb_mb / 500.0
    restore_500mbs_h = restore_500mbs_s / 3_600.0
    req_mbs_for_4h = data_10tb_mb / (4.0 * 3_600.0)
    req_mbs_for_1h = data_10tb_mb / 3_600.0
    restore_1tb_500mbs_min = (1_000_000.0 / 500.0) / 60.0

    # §9 Public incidents
    gitlab_lost_min = (24 * 60) - (17 * 60 + 20)           # 400 min = 6h40m
    s3_get_min = (13 * 60 + 18) - (9 * 60 + 37)            # 221 min = 3h41m
    s3_put_min = (13 * 60 + 54) - (9 * 60 + 37)            # 257 min = 4h17m
    gh_degraded_s = 24 * 3_600 + 11 * 60                   # 87,060 s
    gh_amp = gh_degraded_s / 43.0

    # §10.2–10.3 Drill gaps
    order_region_gap_h = 2.5 - 1.0
    segmented_drill_min = 10 + 0 + 25 + 10 + 5  # 50 min vs 45 min target

    return {
        "restore_physics": {
            "restore_10tb_at_500mbs_s": int(restore_500mbs_s),
            "restore_10tb_at_500mbs_h": round(restore_500mbs_h, 2),
            "required_mbs_for_4h": round(req_mbs_for_4h, 2),
            "required_mbs_for_1h": round(req_mbs_for_1h, 2),
            "restore_1tb_at_500mbs_min": round(restore_1tb_500mbs_min, 2),
        },
        "public_incidents": {
            "gitlab_2017_lost_min": gitlab_lost_min,
            "aws_s3_2017_get_min": s3_get_min,
            "aws_s3_2017_put_min": s3_put_min,
            "github_2018_amp": round(gh_amp, 2),
        },
        "drill_gaps": {
            "order_region_gap_h": order_region_gap_h,
            "segmented_drill_total_min": segmented_drill_min,
            "segmented_drill_overrun_min": segmented_drill_min - 45,
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-11",
        "models": {
            "availability_mtbf_and_rto_budget": availability_mtbf_and_rto_budget(),
            "replication_rpo_and_backup_storage": replication_rpo_and_backup_storage(),
            "restore_throughput_and_public_incidents": restore_throughput_and_public_incidents(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["availability_mtbf_and_rto_budget"]
    av = m1["availability_999"]
    assert abs(av["required_mtbf_h"] - 499.5) < 0.1  # book prints ~500h (~21 days)
    assert abs(av["annual_downtime_h"] - 8.76) < 0.01
    assert m1["mtd_chain_min"] == 60
    assert m1["fiber_rtt_2000km_ms"] == 20.0
    ew = m1["europe_west9_2023"]
    assert ew["detect_min"] == 45 and ew["decide_min"] == 66 and ew["pre_action_min"] == 111
    assert ew["detect_share_of_60m_rto_pct"] == 75.0 and ew["overrun_of_60m_rto_min"] == 51
    assert abs(ew["spanner_recover_h"] - 20.02) < 0.05  # book prints >20h / ~20h

    m2 = data["models"]["replication_rpo_and_backup_storage"]
    assert m2["sync_3commits_added_ms"] == 210
    al = {r["lag_s"]: r["max_lost_writes"] for r in m2["async_lost_writes_rows"]}
    assert al[0.5] == 1_000 and al[5.0] == 10_000 and al[60.0] == 120_000
    assert m2["fast08_raid_rebuild_mismatches"] == 32_000
    bs = m2["backup_storage_30d"]
    assert bs["daily_full_tb"] == 300.0 and bs["weekly_full_plus_inc_tb"] == 55.0
    assert abs(bs["savings_pct"] - 81.67) < 0.05  # book rounds ~82%

    m3 = data["models"]["restore_throughput_and_public_incidents"]
    rp = m3["restore_physics"]
    assert rp["restore_10tb_at_500mbs_s"] == 20_000
    assert abs(rp["restore_10tb_at_500mbs_h"] - 5.56) < 0.01
    assert abs(rp["required_mbs_for_4h"] - 694.44) < 0.1  # book prints 694 MB/s
    assert abs(rp["required_mbs_for_1h"] - 2777.78) < 0.1  # book prints 2,778 MB/s
    assert abs(rp["restore_1tb_at_500mbs_min"] - 33.33) < 0.05  # book prints 33 min
    pi = m3["public_incidents"]
    assert pi["gitlab_2017_lost_min"] == 400
    assert pi["aws_s3_2017_get_min"] == 221 and pi["aws_s3_2017_put_min"] == 257
    assert abs(pi["github_2018_amp"] - 2024.65) < 0.1  # book rounds 2,025x
    assert m3["drill_gaps"]["order_region_gap_h"] == 1.5
    assert m3["drill_gaps"]["segmented_drill_total_min"] == 50

    print("SELFTEST PASS: SRE-11 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["availability_mtbf_and_rto_budget"]
    print("=== Model 1: Availability MTBF & europe-west9 RTO Budget (§1.4, §3.2) ===")
    print(
        f"  99.9% @ 30m MTTR -> MTBF>={m1['availability_999']['required_mtbf_h']}h ({m1['availability_999']['required_mtbf_days']}d) | "
        f"2000km fiber RTT>={m1['fiber_rtt_2000km_ms']}ms"
    )
    ew = m1["europe_west9_2023"]
    print(
        f"  europe-west9: detect={ew['detect_min']}m ({ew['detect_share_of_60m_rto_pct']}% of 60m RTO) + "
        f"decide={ew['decide_min']}m = {ew['pre_action_min']}m | Spanner={ew['spanner_recover_h']}h"
    )

    m2 = data["models"]["replication_rpo_and_backup_storage"]
    print("\n=== Model 2: Replication RPO & 30-Day Backup Storage (§5, §7) ===")
    print(f"  Sync 3x70ms=+{m2['sync_3commits_added_ms']}ms | Async @2000/s: {m2['async_lost_writes_rows']}")
    bs = m2["backup_storage_30d"]
    print(
        f"  10 TB 30d backup: daily full={bs['daily_full_tb']} TB vs weekly+inc={bs['weekly_full_plus_inc_tb']} TB "
        f"(-{bs['savings_pct']:.1f}%)"
    )

    m3 = data["models"]["restore_throughput_and_public_incidents"]
    rp = m3["restore_physics"]
    print("\n=== Model 3: Restore Physics & Public DR Incidents (§8, §9) ===")
    print(
        f"  10 TB @ 500 MB/s={rp['restore_10tb_at_500mbs_h']}h | "
        f"4h RTO needs {rp['required_mbs_for_4h']:.0f} MB/s, 1h needs {rp['required_mbs_for_1h']:.0f} MB/s"
    )
    pi = m3["public_incidents"]
    print(
        f"  GitLab 2017={pi['gitlab_2017_lost_min']}m lost | S3 2017={pi['aws_s3_2017_put_min']}m | "
        f"GitHub 2018={pi['github_2018_amp']:.1f}x"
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
