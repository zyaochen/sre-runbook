#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-20: Everything as Code (IaC, GitOps, Policy & Platform Engineering).

Covers three quantitative models cited in book/20-everything-as-code.md:
  1. GitOps polling inspection paradox (Argo CD 120–180s uniform poll interval) (§4.2, §5.1, §11.2).
  2. Policy audit truncation cap & serial admission webhook timeout stacking (§6.3, §7.1, §11.2).
  3. IaC coverage/drift ledger & DORA 2024/2025 platform-engineering survey signals (§9, §11.2).

Standard library only. Usage:
  python3 calc/20.py
  python3 calc/20.py --selftest
  python3 calc/20.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def gitops_polling_wait() -> Dict[str, Any]:
    """Model 1: Argo CD uniform [120, 180]s polling wait via inspection paradox (§4.2, §5.1)."""
    a, b = 120.0, 180.0
    mean_interval_s = (a + b) / 2.0  # 150 s
    naive_half_s = mean_interval_s / 2.0  # 75 s
    # E[T^2] / (2 * E[T]) = (a^2 + a*b + b^2) / (3 * (a + b))
    exact_mean_wait_s = (a * a + a * b + b * b) / (3.0 * (a + b))  # 76.0 s

    return {
        "poll_min_s": a,
        "poll_max_s": b,
        "mean_interval_s": mean_interval_s,
        "naive_half_wait_s": naive_half_s,
        "inspection_paradox_mean_wait_s": round(exact_mean_wait_s, 2),
        "worst_wait_s": b,
        "self_heal_default_timeout_s": 5,
    }


def policy_audit_and_webhook_stacking() -> Dict[str, Any]:
    """Model 2: Gatekeeper 20-violation cap & serial mutating webhook timeout stacking (§6.3, §7.1)."""
    # §6.3 Gatekeeper audit: 60s interval, 20 reported violations cap
    audit_cap = 20
    total_violations = 500
    reported_share_pct = (audit_cap / float(total_violations)) * 100.0  # 4.0%

    # §7.1 Serial mutating webhooks with default 10s timeout
    default_timeout_s = 10
    webhook_rows: List[Dict[str, Any]] = []
    for count in (1, 3, 5):
        webhook_rows.append(
            {
                "webhook_count": count,
                "ignore_all_timeout_latency_s": count * default_timeout_s,
                "fail_first_timeout_reject_s": default_timeout_s,
            }
        )

    return {
        "gatekeeper_audit": {
            "default_interval_s": 60,
            "default_report_cap": audit_cap,
            "example_total_violations": total_violations,
            "reported_share_pct": round(reported_share_pct, 2),
            "hidden_violations": total_violations - audit_cap,
        },
        "admission_webhooks": {
            "default_timeout_s": default_timeout_s,
            "rows": webhook_rows,
        },
    }


def iac_drift_and_dora_signals() -> Dict[str, Any]:
    """Model 3: IaC coverage/drift ledger & DORA 2024/2025 platform metrics (§9.1–9.2, §11.2)."""
    # §11.2 Example environment ledger
    total_resources = 1_000
    managed_resources = 850
    unmanaged_resources = total_resources - managed_resources
    drifted_resources = 12
    coverage_pct = (managed_resources / float(total_resources)) * 100.0
    drift_rate_pct = (drifted_resources / float(managed_resources)) * 100.0

    return {
        "iac_ledger_example": {
            "total_resources": total_resources,
            "managed_resources": managed_resources,
            "unmanaged_resources": unmanaged_resources,
            "coverage_pct": round(coverage_pct, 1),
            "drifted_resources": drifted_resources,
            "drift_rate_pct": round(drift_rate_pct, 2),
        },
        "dora_platform_signals": {
            "y2024_throughput_delta_pct": -8.0,
            "y2024_change_stability_delta_pct": -14.0,
            "y2024_independent_dev_productivity_pct": 5.0,
            "y2025_idp_adoption_pct": 90.0,
            "y2025_dedicated_platform_team_pct": 76.0,
        },
        "gcve_2024_blank_param_default_years": 1,
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-20",
        "models": {
            "gitops_polling_wait": gitops_polling_wait(),
            "policy_audit_and_webhook_stacking": policy_audit_and_webhook_stacking(),
            "iac_drift_and_dora_signals": iac_drift_and_dora_signals(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["gitops_polling_wait"]
    assert m1["mean_interval_s"] == 150.0
    assert m1["naive_half_wait_s"] == 75.0
    assert m1["inspection_paradox_mean_wait_s"] == 76.0
    assert m1["worst_wait_s"] == 180.0

    m2 = data["models"]["policy_audit_and_webhook_stacking"]
    ga = m2["gatekeeper_audit"]
    assert ga["reported_share_pct"] == 4.0 and ga["hidden_violations"] == 480
    wh = {r["webhook_count"]: r for r in m2["admission_webhooks"]["rows"]}
    assert wh[3]["ignore_all_timeout_latency_s"] == 30
    assert wh[5]["ignore_all_timeout_latency_s"] == 50
    assert wh[3]["fail_first_timeout_reject_s"] == 10

    m3 = data["models"]["iac_drift_and_dora_signals"]
    iac = m3["iac_ledger_example"]
    assert iac["coverage_pct"] == 85.0 and iac["unmanaged_resources"] == 150
    assert abs(iac["drift_rate_pct"] - 1.41) < 0.05  # book prints 1.4%
    dora = m3["dora_platform_signals"]
    assert dora["y2024_throughput_delta_pct"] == -8.0 and dora["y2024_change_stability_delta_pct"] == -14.0
    assert dora["y2025_idp_adoption_pct"] == 90.0 and dora["y2025_dedicated_platform_team_pct"] == 76.0

    print("SELFTEST PASS: SRE-20 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["gitops_polling_wait"]
    print("=== Model 1: GitOps Polling Inspection Paradox (§4.2, §5.1) ===")
    print(
        f"  Argo CD poll [120, 180]s: mean_interval={m1['mean_interval_s']:.0f}s, "
        f"mean_wait={m1['inspection_paradox_mean_wait_s']:.1f}s (vs naive {m1['naive_half_wait_s']:.0f}s), "
        f"worst={m1['worst_wait_s']:.0f}s"
    )

    m2 = data["models"]["policy_audit_and_webhook_stacking"]
    ga = m2["gatekeeper_audit"]
    print("\n=== Model 2: Policy Audit Cap & Serial Webhook Timeouts (§6.3, §7.1) ===")
    print(
        f"  Gatekeeper audit cap: {ga['default_report_cap']}/{ga['example_total_violations']} "
        f"reported ({ga['reported_share_pct']}%, {ga['hidden_violations']} hidden)"
    )
    for r in m2["admission_webhooks"]["rows"]:
        print(
            f"  {r['webhook_count']} webhooks @ 10s: Ignore all-timeout={r['ignore_all_timeout_latency_s']}s, "
            f"Fail first-timeout={r['fail_first_timeout_reject_s']}s"
        )

    m3 = data["models"]["iac_drift_and_dora_signals"]
    iac = m3["iac_ledger_example"]
    d = m3["dora_platform_signals"]
    print("\n=== Model 3: IaC Drift Ledger & DORA Platform Signals (§9, §11.2) ===")
    print(
        f"  IaC: {iac['managed_resources']}/{iac['total_resources']} managed ({iac['coverage_pct']}%), "
        f"drift={iac['drifted_resources']}/{iac['managed_resources']} ({iac['drift_rate_pct']}%)"
    )
    print(
        f"  DORA: 2024 throughput={d['y2024_throughput_delta_pct']}%, stability={d['y2024_change_stability_delta_pct']}%; "
        f"2025 IDP adoption={d['y2025_idp_adoption_pct']}%, platform team={d['y2025_dedicated_platform_team_pct']}%"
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
