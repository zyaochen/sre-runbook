#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-23: AI Infrastructure Reliability (GPU Training, Serving & Reservations).

Covers three quantitative models cited in book/23-ai-infra-reliability.md:
  1. Synchronous training MTTF, monthly r_f ETTR volatility & TPU v4 serial host availability (§2–3).
  2. GPU-hour failure ranking (Acme/Llama 3), DistServe goodput sizing & Mooncake early rejection (§4, §6–7).
  3. OpenAI 2024-12-11 / Anthropic 2025 timelines & Capacity Blocks reservation by ETTR (§8–10).

Standard library only. Usage:
  python3 calc/23.py
  python3 calc/23.py --selftest
  python3 calc/23.py --json
"""

from __future__ import annotations

import datetime
import json
import math
import sys
from typing import Any, Dict, List


def training_mttf_ettr_and_tpu_serial() -> Dict[str, Any]:
    """Model 1: Llama 3 / Meta RSC MTTF, 4096-GPU monthly ETTR swing & TPU v4 serial availability (§2–3)."""
    # §2.1 Llama 3 54-day snapshot: 466 total (47 planned, 419 unplanned), 3 heavy manual
    hours_54d = 54 * 24
    llama3 = {
        "total_interruptions": 466,
        "unplanned_interruptions": 419,
        "heavy_manual_count": 3,
        "mtbi_all_h": round(hours_54d / 466.0, 2),
        "mtbi_unplanned_h": round(hours_54d / 419.0, 2),
        "automated_pct": round(((466 - 3) / 466.0) * 100.0, 2),
        "gpu_fault_148_share_pct": round((148 / 419.0) * 100.0, 1),
        "gpu_six_subtypes_268_share_pct": round((268 / 419.0) * 100.0, 1),
    }

    # §2.2 Meta RSC-1 (6.50 / 1000 node-days) vs RSC-2 (2.34 / 1000 node-days), 8 GPUs/node
    rf_rsc1, rf_rsc2 = 6.50, 2.34
    scale_rows: List[Dict[str, Any]] = []
    for gpus in (4_096, 16_384, 131_072):
        nodes = gpus // 8
        mttf_1 = 24.0 / (nodes * (rf_rsc1 / 1_000.0))
        mttf_2 = 24.0 / (nodes * (rf_rsc2 / 1_000.0))
        scale_rows.append(
            {
                "gpus": gpus,
                "nodes": nodes,
                "rsc1_mttf_h": round(mttf_1, 2),
                "rsc2_mttf_h": round(mttf_2, 2),
            }
        )

    # §3.1 Monthly r_f swing on 4096 GPUs (512 nodes), 0.75h lost per fault (0.5h ckpt + 0.25h init)
    lost_per_fault_h = 0.5 + 0.25
    ettr_rows: List[Dict[str, Any]] = []
    for rf in (2.5, 6.5, 17.5):
        faults_per_day = 512 * (rf / 1_000.0)
        mttf_h = 24.0 / faults_per_day
        lost_frac = (faults_per_day * lost_per_fault_h) / 24.0
        ettr = 1.0 - lost_frac
        lost_gpu_h_day = 4_096 * 24.0 * lost_frac
        ettr_rows.append(
            {
                "rf_per_1k_node_day": rf,
                "mttf_h": round(mttf_h, 2),
                "faults_per_day": round(faults_per_day, 2),
                "lost_time_pct": round(lost_frac * 100.0, 1),
                "ettr": round(ettr, 3),
                "lost_gpu_hours_per_day": round(lost_gpu_h_day),
            }
        )

    # §2.3 TPU v4 serial host availability (4 chips/host)
    tpu_rows: List[Dict[str, Any]] = []
    for chips in (64, 256, 1_024, 4_096):
        hosts = chips // 4
        tpu_rows.append(
            {
                "chips": chips,
                "hosts": hosts,
                "avail_99_0_pct": round((0.990 ** hosts) * 100.0, 2),
                "avail_99_5_pct": round((0.995 ** hosts) * 100.0, 2),
                "avail_99_9_pct": round((0.999 ** hosts) * 100.0, 2),
            }
        )

    return {
        "llama3_54d": llama3,
        "rsc1_over_rsc2_rf_x": round(rf_rsc1 / rf_rsc2, 2),
        "scale_mttf_rows": scale_rows,
        "monthly_ettr_rows": ettr_rows,
        "rf_peak_over_trough_x": round(17.5 / 2.5, 1),
        "tpu_serial_rows": tpu_rows,
    }


def failure_ranking_goodput_and_mooncake() -> Dict[str, Any]:
    """Model 2: Acme GPU-hour ranking, DistServe goodput sizing & Mooncake early rejection (§4, §6.3, §7.2)."""
    # §4.2–4.3 Acme cluster: infra = 11% jobs, 82% GPU-time; NVLink 9,761 vs FileNotFound 87 GPU-h
    infra_vs_other_per_job_x = (0.82 / 0.11) / (0.18 / 0.89)
    nvlink_over_fnf_x = 9_761.0 / 87.0

    # §6.3 DistServe goodput sizing: 200 req/s / 1.6 req/s/GPU = 125 GPUs; 3-AZ × 1.5 -> 188 GPUs
    peak_rps = 200.0
    goodput_per_gpu = 1.6
    gpus_base = math.ceil(peak_rps / goodput_per_gpu)
    gpus_3az = math.ceil(gpus_base * 1.5)

    # §7.2 Mooncake 23,000-request 2x overload experiment
    total_reqs = 23_000
    base_rej, early_rej, pred_rej = 4_183, 3_771, 3_589
    mooncake_rows = []
    for name, rej in (
        ("baseline", base_rej),
        ("early_reject", early_rej),
        ("predicted_early_reject", pred_rej),
    ):
        rel_pct = ((rej - base_rej) / float(base_rej)) * 100.0
        mooncake_rows.append(
            {
                "policy": name,
                "rejected": rej,
                "rejected_pct": round((rej / float(total_reqs)) * 100.0, 1),
                "vs_baseline_pct": round(rel_pct, 1),
            }
        )

    return {
        "acme": {
            "infra_vs_other_gpu_time_per_job_x": round(infra_vs_other_per_job_x, 1),
            "nvlink_over_fnf_gpu_hours_x": round(nvlink_over_fnf_x, 1),
            "net_err_restart_hours": round(592.1 / 60.0, 1),
        },
        "distserve_sizing": {
            "peak_rps": peak_rps,
            "goodput_per_gpu": goodput_per_gpu,
            "gpus_base": gpus_base,
            "gpus_3az_static_stability": gpus_3az,
        },
        "mooncake_overload": {
            "total_requests": total_reqs,
            "saved_vs_baseline": base_rej - pred_rej,
            "saved_pred_vs_early": early_rej - pred_rej,
            "rows": mooncake_rows,
        },
    }


def incidents_and_capacity_blocks() -> Dict[str, Any]:
    """Model 3: OpenAI/Anthropic incident timelines & Capacity Blocks reservation by ETTR (§8–10)."""
    # §8.1 OpenAI 2024-12-11 PST: alert 15:13, impact 15:16, rollout end 15:20, 1st cluster 16:36, all 19:38
    def _hm(h: int, m: int) -> int:
        return h * 60 + m

    t0 = _hm(15, 16)
    openai = {
        "alert_lead_min": t0 - _hm(15, 13),                  # 3 min
        "rollout_continued_after_alert_min": _hm(15, 20) - _hm(15, 13),  # 7 min
        "first_cluster_recovery_min": _hm(16, 36) - t0,      # 80 min
        "all_clusters_recovery_min": _hm(19, 38) - t0,       # 262 min (4h 22m)
    }

    # §9.1 Anthropic 2025 routing bug: Aug 5 -> Sep 4 (30d), Sep 16 (42d), Sep 18 (44d); 0.8% -> 16% (20x)
    d_intro = datetime.date(2025, 8, 5)
    anthropic = {
        "intro_to_fix_start_days": (datetime.date(2025, 9, 4) - d_intro).days,
        "intro_to_1p_full_days": (datetime.date(2025, 9, 16) - d_intro).days,
        "intro_to_bedrock_full_days": (datetime.date(2025, 9, 18) - d_intro).days,
        "impact_amplification_x": round(16.0 / 0.8, 1),
    }

    # §10.2 Capacity Blocks for 50 effective training days (>14d rounded up to 7-day multiples)
    eff_target_days = 50.0
    fixed_booking_days = 56
    cb_rows: List[Dict[str, Any]] = []
    for ettr in (0.90, 0.80, 0.72):
        cal_days = eff_target_days / ettr
        booked_days = math.ceil(cal_days / 7.0) * 7
        eff_at_56d = fixed_booking_days * ettr
        cb_rows.append(
            {
                "ettr": ettr,
                "calendar_days_needed": round(cal_days, 1),
                "booked_days_7d_step": booked_days,
                "effective_days_in_56d": round(eff_at_56d, 1),
                "shortfall_at_56d": round(max(0.0, eff_target_days - eff_at_56d), 1),
            }
        )

    return {
        "openai_2024_12_11": openai,
        "anthropic_2025_routing": anthropic,
        "capacity_blocks_50d_rows": cb_rows,
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-23",
        "models": {
            "training_mttf_ettr_and_tpu_serial": training_mttf_ettr_and_tpu_serial(),
            "failure_ranking_goodput_and_mooncake": failure_ranking_goodput_and_mooncake(),
            "incidents_and_capacity_blocks": incidents_and_capacity_blocks(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["training_mttf_ettr_and_tpu_serial"]
    ll = m1["llama3_54d"]
    assert ll["mtbi_all_h"] == 2.78 and ll["mtbi_unplanned_h"] == 3.09 and ll["automated_pct"] == 99.36
    assert ll["gpu_fault_148_share_pct"] == 35.3 and ll["gpu_six_subtypes_268_share_pct"] == 64.0
    assert m1["rsc1_over_rsc2_rf_x"] == 2.78
    sc = {r["gpus"]: r for r in m1["scale_mttf_rows"]}
    assert sc[4096]["rsc1_mttf_h"] == 7.21 and sc[4096]["rsc2_mttf_h"] == 20.03
    assert sc[16384]["rsc1_mttf_h"] == 1.80 and sc[16384]["rsc2_mttf_h"] == 5.01
    assert sc[131072]["rsc1_mttf_h"] == 0.23 and sc[131072]["rsc2_mttf_h"] == 0.63
    et = {r["rf_per_1k_node_day"]: r for r in m1["monthly_ettr_rows"]}
    assert et[2.5]["lost_time_pct"] == 4.0 and et[2.5]["ettr"] == 0.960 and et[2.5]["lost_gpu_hours_per_day"] == 3932
    assert et[6.5]["lost_time_pct"] == 10.4 and et[6.5]["ettr"] == 0.896 and et[6.5]["lost_gpu_hours_per_day"] == 10224
    assert et[17.5]["lost_time_pct"] == 28.0 and et[17.5]["ettr"] == 0.720 and et[17.5]["lost_gpu_hours_per_day"] == 27525
    tpu = {r["chips"]: r for r in m1["tpu_serial_rows"]}
    assert tpu[4096]["avail_99_9_pct"] == 35.90 and tpu[4096]["avail_99_5_pct"] == 0.59

    m2 = data["models"]["failure_ranking_goodput_and_mooncake"]
    assert m2["acme"]["infra_vs_other_gpu_time_per_job_x"] == 36.9
    assert abs(m2["acme"]["nvlink_over_fnf_gpu_hours_x"] - 112.2) < 0.5
    assert m2["acme"]["net_err_restart_hours"] == 9.9
    assert m2["distserve_sizing"]["gpus_base"] == 125 and m2["distserve_sizing"]["gpus_3az_static_stability"] == 188
    mc = {r["policy"]: r for r in m2["mooncake_overload"]["rows"]}
    assert mc["baseline"]["rejected_pct"] == 18.2
    assert mc["early_reject"]["rejected_pct"] == 16.4 and mc["early_reject"]["vs_baseline_pct"] == -9.8
    assert mc["predicted_early_reject"]["rejected_pct"] == 15.6 and mc["predicted_early_reject"]["vs_baseline_pct"] == -14.2
    assert m2["mooncake_overload"]["saved_vs_baseline"] == 594 and m2["mooncake_overload"]["saved_pred_vs_early"] == 182

    m3 = data["models"]["incidents_and_capacity_blocks"]
    oa = m3["openai_2024_12_11"]
    assert oa["alert_lead_min"] == 3 and oa["rollout_continued_after_alert_min"] == 7
    assert oa["first_cluster_recovery_min"] == 80 and oa["all_clusters_recovery_min"] == 262
    an = m3["anthropic_2025_routing"]
    assert an["intro_to_fix_start_days"] == 30 and an["intro_to_1p_full_days"] == 42 and an["intro_to_bedrock_full_days"] == 44
    assert an["impact_amplification_x"] == 20.0
    cb = {r["ettr"]: r for r in m3["capacity_blocks_50d_rows"]}
    assert cb[0.90]["booked_days_7d_step"] == 56 and cb[0.90]["effective_days_in_56d"] == 50.4
    assert cb[0.80]["booked_days_7d_step"] == 63 and cb[0.80]["shortfall_at_56d"] == 5.2
    assert cb[0.72]["booked_days_7d_step"] == 70 and cb[0.72]["shortfall_at_56d"] == 9.7

    print("SELFTEST PASS: SRE-23 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["training_mttf_ettr_and_tpu_serial"]
    print("=== Model 1: Training MTTF, Monthly ETTR Swing & TPU v4 Serial (§2–3) ===")
    for r in m1["monthly_ettr_rows"]:
        print(
            f"  4096 GPUs @ r_f={r['rf_per_1k_node_day']:4.1f}: MTTF={r['mttf_h']:5.2f}h, "
            f"lost={r['lost_time_pct']:4.1f}%, ETTR={r['ettr']:.3f}, lost={r['lost_gpu_hours_per_day']:,} GPU-h/d"
        )

    m2 = data["models"]["failure_ranking_goodput_and_mooncake"]
    print("\n=== Model 2: GPU-Hour Ranking, Goodput Sizing & Mooncake (§4, §6.3, §7.2) ===")
    print(
        f"  Acme infra/other={m2['acme']['infra_vs_other_gpu_time_per_job_x']}x/job | "
        f"DistServe 200rps: {m2['distserve_sizing']['gpus_base']} base -> "
        f"{m2['distserve_sizing']['gpus_3az_static_stability']} GPUs (3-AZ)"
    )
    for r in m2["mooncake_overload"]["rows"]:
        print(f"  Mooncake {r['policy']:<24} rej={r['rejected']:,} ({r['rejected_pct']}%, {r['vs_baseline_pct']:+.1f}%)")

    m3 = data["models"]["incidents_and_capacity_blocks"]
    print("\n=== Model 3: Incident Timelines & Capacity Blocks by ETTR (§8–10) ===")
    print(
        f"  OpenAI 2024-12-11: alert -{m3['openai_2024_12_11']['alert_lead_min']}m, "
        f"recovery={m3['openai_2024_12_11']['all_clusters_recovery_min']}m | "
        f"Anthropic routing: {m3['anthropic_2025_routing']['intro_to_fix_start_days']}d to fix, "
        f"{m3['anthropic_2025_routing']['impact_amplification_x']}x jump"
    )
    for r in m3["capacity_blocks_50d_rows"]:
        print(
            f"  50 eff days @ ETTR={r['ettr']:.2f}: need {r['calendar_days_needed']}d -> "
            f"book {r['booked_days_7d_step']}d (56d shortfall={r['shortfall_at_56d']}d)"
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
