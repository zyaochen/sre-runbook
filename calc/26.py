#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-26: The Next Decade of SRE (Role, Skills & Organization).

Covers three quantitative models cited in book/26-next-decade.md:
  1. SRE 50% ops cap, quarterly on-call practice cadence & monitoring staffing (§1.1, §6.1, §7.4).
  2. AI adoption vs trust gap, DORA 2024 delivery scaling & METR perception gap (§2.3, §3.1–3.2).
  3. Code-review load doubling, skill-formation RCT & quarterly checkup scorecard (§4.3, §5.1–5.2, §10.2).

Standard library only. Usage:
  python3 calc/26.py
  python3 calc/26.py --selftest
  python3 calc/26.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def sre_caps_and_cadence() -> Dict[str, Any]:
    """Model 1: 50% ops cap, 8-person on-call exposure per quarter & monitoring staffing (§1.1, §6.1, §7.4)."""
    team_rows: List[Dict[str, Any]] = []
    for size in (6, 10):
        total_h = size * 40
        team_rows.append(
            {
                "team_size": size,
                "weekly_total_h": total_h,
                "max_ops_h": total_h // 2,
                "min_eng_h": total_h // 2,
            }
        )

    # §6.1 8-person weekly rotation across a 13-week quarter
    quarter_weeks = 13.0
    oncall_weeks = quarter_weeks / 8.0        # 1.625 (~1.6)
    offcall_weeks = quarter_weeks - oncall_weeks  # 11.375 (~11.4)

    # §7.4 Monitoring dedication: 1–2 engineers out of 10–12
    mon_min_pct = (1 / 12.0) * 100.0  # 8.3%
    mon_max_pct = (2 / 10.0) * 100.0  # 20.0%

    return {
        "ops_cap_rows": team_rows,
        "quarterly_oncall_8_sre": {
            "quarter_weeks": quarter_weeks,
            "oncall_weeks_per_person": round(oncall_weeks, 2),
            "offcall_weeks_per_person": round(offcall_weeks, 2),
        },
        "monitoring_staff_share_pct": {
            "min_1_of_12": round(mon_min_pct, 1),
            "max_2_of_10": round(mon_max_pct, 1),
        },
    }


def trust_gap_and_dora_scaling() -> Dict[str, Any]:
    """Model 2: Stack Overflow/DORA trust gaps, DORA 2024 linear scaling & METR gap (§2.3, §3.1–3.2)."""
    # §2.3 Stack Overflow 2025 accuracy trust
    so_trust = round(3.1 + 29.6, 1)      # 32.7%
    so_distrust = round(26.1 + 19.6, 1)  # 45.7%

    # §2.3 DORA 2025 AI code trust
    dora_low_trust = 7 + 23     # 30%
    dora_mid_trust = 46         # 46%
    dora_high_trust = 20 + 4    # 24%

    # §3.1 DORA 2024 linear extrapolation per +25% AI adoption
    dora_rows: List[Dict[str, Any]] = []
    for step in (1, 2, 3):
        dora_rows.append(
            {
                "adoption_increase_pct": step * 25,
                "throughput_delta_pct": round(step * -1.5, 1),
                "instability_delta_pct": round(step * 7.2, 1),
            }
        )

    # §3.2 METR perception gap: measured +19% vs post-study estimate -20%
    metr_gap_pp = 19.0 - (-20.0)

    return {
        "stackoverflow_2025": {
            "trust_pct": so_trust,
            "distrust_pct": so_distrust,
            "distrust_minus_trust_pp": round(so_distrust - so_trust, 1),
            "almost_right_frustrated_pct": 66.0,
        },
        "dora_2025_code_trust": {
            "low_pct": dora_low_trust,
            "moderate_pct": dora_mid_trust,
            "high_pct": dora_high_trust,
            "sum_pct": dora_low_trust + dora_mid_trust + dora_high_trust,
        },
        "dora_2024_scaling_rows": dora_rows,
        "metr_perception_gap_pp": metr_gap_pp,
    }


def review_load_skill_rct_and_checkup() -> Dict[str, Any]:
    """Model 3: Review load doubling, skill-formation RCT & quarterly scorecard (§4.3, §5.1–5.2, §10.2)."""
    week_h = 40.0
    min_per_review = 20.0
    review_rows: List[Dict[str, Any]] = []
    for changes in (14, 28):
        hours = (changes * min_per_review) / 60.0
        week_pct = (hours / week_h) * 100.0
        ops_cap_share_pct = (hours / (week_h * 0.50)) * 100.0
        review_rows.append(
            {
                "changes_per_week": changes,
                "review_hours_per_week": round(hours, 2),
                "workweek_share_pct": round(week_pct, 1),
                "share_of_50pct_ops_cap_pct": round(ops_cap_share_pct, 1),
            }
        )

    # §5.1–5.2 Skill-formation RCT (N=52, 26 AI / 26 control; 24 classified into 6 patterns)
    delegation_patterns = 4 + 4 + 4      # 12
    cognitive_patterns = 2 + 3 + 7       # 12
    classified_total = delegation_patterns + cognitive_patterns

    # §10.2 Quarterly checkup example (8-person team)
    wait_before_h, wait_after_h = 3.0, 9.0
    prs_before, prs_after = 14, 26
    manual_done, team_size = 5, 8

    return {
        "review_load_rows": review_rows,
        "review_doubling_extra_h": round(review_rows[1]["review_hours_per_week"] - review_rows[0]["review_hours_per_week"], 2),
        "skill_rct": {
            "total_participants": 52,
            "score_drop_pct": -15.4,
            "cohens_d": 0.738,
            "p_value": 0.010,
            "classified_total": classified_total,
            "delegation_group": delegation_patterns,
            "cognitive_engagement_group": cognitive_patterns,
        },
        "checkup_example": {
            "ops_share_pct": 42,
            "ai_review_signoff_pp": 11,
            "wait_increase_x": round(wait_after_h / wait_before_h, 1),
            "review_volume_increase_pct": round(((prs_after - prs_before) / float(prs_before)) * 100.0, 1),
            "manual_troubleshooting_missing": team_size - manual_done,
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-26",
        "models": {
            "sre_caps_and_cadence": sre_caps_and_cadence(),
            "trust_gap_and_dora_scaling": trust_gap_and_dora_scaling(),
            "review_load_skill_rct_and_checkup": review_load_skill_rct_and_checkup(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["sre_caps_and_cadence"]
    t_by = {r["team_size"]: r for r in m1["ops_cap_rows"]}
    assert t_by[6]["max_ops_h"] == 120 and t_by[10]["max_ops_h"] == 200
    oc = m1["quarterly_oncall_8_sre"]
    assert abs(oc["oncall_weeks_per_person"] - 1.62) < 0.05  # book prints ~1.6
    assert abs(oc["offcall_weeks_per_person"] - 11.38) < 0.05  # book prints ~11.4
    assert m1["monitoring_staff_share_pct"]["min_1_of_12"] == 8.3
    assert m1["monitoring_staff_share_pct"]["max_2_of_10"] == 20.0

    m2 = data["models"]["trust_gap_and_dora_scaling"]
    assert m2["stackoverflow_2025"]["trust_pct"] == 32.7 and m2["stackoverflow_2025"]["distrust_pct"] == 45.7
    assert m2["dora_2025_code_trust"]["low_pct"] == 30 and m2["dora_2025_code_trust"]["high_pct"] == 24
    assert m2["dora_2025_code_trust"]["sum_pct"] == 100
    d_by = {r["adoption_increase_pct"]: r for r in m2["dora_2024_scaling_rows"]}
    assert d_by[25]["throughput_delta_pct"] == -1.5 and d_by[25]["instability_delta_pct"] == 7.2
    assert d_by[50]["throughput_delta_pct"] == -3.0 and d_by[50]["instability_delta_pct"] == 14.4
    assert d_by[75]["throughput_delta_pct"] == -4.5 and d_by[75]["instability_delta_pct"] == 21.6
    assert m2["metr_perception_gap_pp"] == 39.0

    m3 = data["models"]["review_load_skill_rct_and_checkup"]
    rv = {r["changes_per_week"]: r for r in m3["review_load_rows"]}
    assert abs(rv[14]["review_hours_per_week"] - 4.67) < 0.02 and rv[14]["workweek_share_pct"] == 11.7
    assert abs(rv[28]["review_hours_per_week"] - 9.33) < 0.02 and rv[28]["workweek_share_pct"] == 23.3
    assert m3["skill_rct"]["classified_total"] == 24
    assert m3["checkup_example"]["wait_increase_x"] == 3.0
    assert m3["checkup_example"]["manual_troubleshooting_missing"] == 3

    print("SELFTEST PASS: SRE-26 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["sre_caps_and_cadence"]
    print("=== Model 1: SRE 50% Ops Cap, On-Call Cadence & Monitoring Staffing (§1.1, §6.1, §7.4) ===")
    for r in m1["ops_cap_rows"]:
        print(f"  {r['team_size']:2d}-SRE team: max {r['max_ops_h']}h ops / min {r['min_eng_h']}h eng per week")
    oc = m1["quarterly_oncall_8_sre"]
    print(
        f"  8-SRE quarterly rotation: {oc['oncall_weeks_per_person']:.1f}w on-call / "
        f"{oc['offcall_weeks_per_person']:.1f}w off-call | "
        f"Monitoring staffing: {m1['monitoring_staff_share_pct']['min_1_of_12']}%–{m1['monitoring_staff_share_pct']['max_2_of_10']}%"
    )

    m2 = data["models"]["trust_gap_and_dora_scaling"]
    print("\n=== Model 2: AI Trust Gap & DORA 2024 Delivery Tradeoff (§2.3, §3.1) ===")
    so = m2["stackoverflow_2025"]
    print(f"  SO 2025 trust={so['trust_pct']}% vs distrust={so['distrust_pct']}% | DORA 2025 low={m2['dora_2025_code_trust']['low_pct']}% vs high={m2['dora_2025_code_trust']['high_pct']}%")
    for r in m2["dora_2024_scaling_rows"]:
        print(f"  AI +{r['adoption_increase_pct']:2d}% -> throughput {r['throughput_delta_pct']:+.1f}%, instability {r['instability_delta_pct']:+.1f}%")

    m3 = data["models"]["review_load_skill_rct_and_checkup"]
    print("\n=== Model 3: Review Load Doubling & Skill-Formation RCT (§4.3, §5.1) ===")
    for r in m3["review_load_rows"]:
        print(
            f"  {r['changes_per_week']:2d} reviews/wk @ 20m -> {r['review_hours_per_week']:.2f}h "
            f"({r['workweek_share_pct']}% of 40h week, {r['share_of_50pct_ops_cap_pct']}% of 50% ops cap)"
        )
    print(
        f"  Skill RCT (N=52): {m3['skill_rct']['score_drop_pct']}% quiz score (d={m3['skill_rct']['cohens_d']}, p={m3['skill_rct']['p_value']}) | "
        f"Checkup wait jump={m3['checkup_example']['wait_increase_x']}x"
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
