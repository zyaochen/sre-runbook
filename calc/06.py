#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-06: Burn-Rate Alerting, Noise Reduction & Sustainable On-Call.

Covers three quantitative models cited in book/06-alerting-oncall.md:
  1. Alerting schemes: fixed threshold, ultra-high SLO, multi-window burn rate & reset time (§2–4).
  2. Low-traffic single-failure burn-rate distortion across 10 / 100 / 1000 req/h (§5.1, §5.4).
  3. On-call rotation share, weekly page ceiling, response-wait burn & playbook MTTR (§7, §9.1).

Standard library only. Usage:
  python3 calc/06.py
  python3 calc/06.py --selftest
  python3 calc/06.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def alerting_schemes_and_burn_rate() -> Dict[str, Any]:
    """Model 1: Fixed threshold, 5-nines budget, burn-rate tiers & reset times (§2.2–2.3, §4)."""
    month_min = 43_200.0
    budget_999_min = 43.2

    # Scheme 1: 10m window, 0.1% threshold on 99.9% SLO
    s1_detect_100pct_s = 600.0 * 0.001 / 1.0
    s1_budget_per_alert_pct = (10.0 / month_min) * 100.0
    s1_max_alerts_per_day = int((24 * 60) // 10)

    # 99.999% SLO monthly budget in seconds
    budget_99999_s = (1.0 - 0.99999) * 30 * 24 * 3600  # 25.92 s

    # §4.1: 1h consuming 5% budget -> BR = 36
    br_1h_5pct = ((budget_999_min * 0.05) / 60.0) / 0.001

    # §4.3: Detection time on 1h / BR 14.4 (threshold 1.44%)
    detect_rows: List[Dict[str, Any]] = []
    for err_pct in (100.0, 10.0, 2.0, 1.44):
        t_s = 3600.0 * 1.44 / err_pct
        detect_rows.append(
            {"actual_err_pct": err_pct, "detect_s": round(t_s, 2), "detect_min": round(t_s / 60.0, 2)}
        )

    # §4.4: 10-min 100% outage reset time (long 1h vs short 5m)
    reset_long_only_min = 60.0 - 60.0 * 0.0144   # 59.136 min
    reset_with_short_min = 5.0 - 5.0 * 0.0144    # 4.928 min

    return {
        "scheme1_10m": {
            "detect_100pct_s": round(s1_detect_100pct_s, 2),
            "budget_per_alert_pct": round(s1_budget_per_alert_pct, 4),
            "max_alerts_per_day": s1_max_alerts_per_day,
        },
        "five_nines_budget_s": round(budget_99999_s, 2),
        "br_1h_5pct": round(br_1h_5pct, 2),
        "detect_time_rows": detect_rows,
        "reset_time_10m_outage": {
            "long_1h_only_min": round(reset_long_only_min, 2),
            "short_5m_added_min": round(reset_with_short_min, 2),
        },
    }


def low_traffic_distortion() -> Dict[str, Any]:
    """Model 2: Impact of a single failed request under 99.9% SLO across traffic rates (§5.1)."""
    month_hours = 30 * 24  # 720 h
    rows: List[Dict[str, Any]] = []
    for rph in (10, 100, 1000):
        hour_err_pct = (1.0 / rph) * 100.0
        br_1h = hour_err_pct / 0.1
        monthly_allowed_errs = rph * month_hours * 0.001
        budget_share_pct = (1.0 / monthly_allowed_errs) * 100.0
        rows.append(
            {
                "req_per_hour": rph,
                "hour_err_pct": round(hour_err_pct, 3),
                "burn_rate_1h": round(br_1h, 2),
                "monthly_allowed_errors": round(monthly_allowed_errs, 2),
                "single_error_budget_pct": round(budget_share_pct, 2),
            }
        )
    return {"slo_pct": 99.9, "rows": rows}


def oncall_caps_and_response() -> Dict[str, Any]:
    """Model 3: On-call rotation share, weekly page cap & response-wait budget burn (§7, §9.1)."""
    max_per_12h_shift = int(12 // 6)       # 2 incidents/shift
    max_per_week = max_per_12h_shift * 14  # 28 incidents/week

    rotation_rows = [
        {"headcount": n, "oncall_share_pct": round((2.0 / n) * 100.0, 2)}
        for n in (6, 8, 12)
    ]

    # §7.4: Response-wait burn on 1h/2% alert
    response_rows: List[Dict[str, Any]] = []
    for resp_min in (5, 15, 30):
        wait_burn_pct = 2.0 * (resp_min / 60.0)
        response_rows.append(
            {
                "response_min": resp_min,
                "wait_burn_pct": round(wait_burn_pct, 2),
                "total_with_trigger_pct": round(2.0 + wait_burn_pct, 2),
            }
        )

    return {
        "max_incidents_per_12h_shift": max_per_12h_shift,
        "max_incidents_per_week": max_per_week,
        "min_single_site_headcount": 8,
        "min_dual_site_per_site": 6,
        "rotation_rows": rotation_rows,
        "response_wait_rows": response_rows,
        "playbook_mttr_60m_to_min": round(60.0 / 3.0, 1),
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-06",
        "models": {
            "alerting_schemes_and_burn_rate": alerting_schemes_and_burn_rate(),
            "low_traffic_distortion": low_traffic_distortion(),
            "oncall_caps_and_response": oncall_caps_and_response(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["alerting_schemes_and_burn_rate"]
    assert abs(m1["scheme1_10m"]["detect_100pct_s"] - 0.6) < 1e-6
    assert abs(m1["scheme1_10m"]["budget_per_alert_pct"] - 0.0231) < 0.001  # book prints ~0.02%
    assert m1["scheme1_10m"]["max_alerts_per_day"] == 144
    assert abs(m1["five_nines_budget_s"] - 25.92) < 1e-6  # book rounds ~26s
    assert abs(m1["br_1h_5pct"] - 36.0) < 1e-6
    dt = {r["actual_err_pct"]: r for r in m1["detect_time_rows"]}
    assert abs(dt[100.0]["detect_s"] - 51.84) < 0.05  # book rounds 52s
    assert abs(dt[10.0]["detect_min"] - 8.64) < 0.05  # book rounds 8.6m
    assert abs(dt[2.0]["detect_min"] - 43.2) < 0.05
    assert abs(dt[1.44]["detect_min"] - 60.0) < 0.05
    assert abs(m1["reset_time_10m_outage"]["long_1h_only_min"] - 59.14) < 0.05  # book prints ~59.1m
    assert abs(m1["reset_time_10m_outage"]["short_5m_added_min"] - 4.93) < 0.02  # book prints ~4.93m

    m2 = {r["req_per_hour"]: r for r in data["models"]["low_traffic_distortion"]["rows"]}
    assert abs(m2[10]["burn_rate_1h"] - 100.0) < 1e-6
    assert abs(m2[10]["single_error_budget_pct"] - 13.89) < 0.05  # book rounds 13.9%
    assert abs(m2[100]["single_error_budget_pct"] - 1.39) < 0.05  # book rounds 1.4%
    assert abs(m2[1000]["single_error_budget_pct"] - 0.14) < 0.01

    m3 = data["models"]["oncall_caps_and_response"]
    assert m3["max_incidents_per_12h_shift"] == 2
    assert m3["max_incidents_per_week"] == 28
    rot = {r["headcount"]: r["oncall_share_pct"] for r in m3["rotation_rows"]}
    assert abs(rot[6] - 33.33) < 0.05
    assert abs(rot[8] - 25.0) < 1e-6
    assert abs(rot[12] - 16.67) < 0.05  # book rounds 17%
    rw = {r["response_min"]: r["total_with_trigger_pct"] for r in m3["response_wait_rows"]}
    assert abs(rw[5] - 2.17) < 0.01
    assert abs(rw[15] - 2.50) < 0.01
    assert abs(rw[30] - 3.00) < 0.01

    print("SELFTEST PASS: SRE-06 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["alerting_schemes_and_burn_rate"]
    print("=== Model 1: Alerting Schemes & Multi-Window Burn Rate (§2–4) ===")
    print(
        f"  Scheme 1 (10m/0.1%): detect={m1['scheme1_10m']['detect_100pct_s']}s, "
        f"budget/alert={m1['scheme1_10m']['budget_per_alert_pct']}%, max={m1['scheme1_10m']['max_alerts_per_day']}/day"
    )
    print(
        f"  99.999% monthly budget={m1['five_nines_budget_s']}s | "
        f"Reset (10m outage): long={m1['reset_time_10m_outage']['long_1h_only_min']}m -> "
        f"with 5m short={m1['reset_time_10m_outage']['short_5m_added_min']}m"
    )
    for r in m1["detect_time_rows"]:
        print(f"  1h/BR14.4 @ err={r['actual_err_pct']:6.2f}% -> detect={r['detect_s']:7.2f}s ({r['detect_min']:5.2f}m)")

    m2 = data["models"]["low_traffic_distortion"]
    print("\n=== Model 2: Low-Traffic Single-Error Distortion (§5.1) ===")
    for r in m2["rows"]:
        print(
            f"  {r['req_per_hour']:4d} req/h: 1h_err={r['hour_err_pct']:5.2f}%, "
            f"1h_BR={r['burn_rate_1h']:5.1f}, monthly_budget={r['single_error_budget_pct']:5.2f}%"
        )

    m3 = data["models"]["oncall_caps_and_response"]
    print("\n=== Model 3: On-Call Caps & Response-Wait Burn (§7, §9.1) ===")
    print(f"  Max incidents: {m3['max_incidents_per_12h_shift']}/shift, {m3['max_incidents_per_week']}/week")
    for r in m3["rotation_rows"]:
        print(f"  N={r['headcount']:2d} (primary+secondary): {r['oncall_share_pct']:.2f}% on-call share")
    for r in m3["response_wait_rows"]:
        print(f"  Resp {r['response_min']:2d}m: +{r['wait_burn_pct']:.2f}% wait burn -> {r['total_with_trigger_pct']:.2f}% total")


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
