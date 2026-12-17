#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-25: Executable Runbooks (RAG, Context, Approvals & Evidence).

Covers three quantitative models cited in book/25-executable-runbooks.md:
  1. TSG complaint shares & multi-step Runbook error-free compounding probability (§1.3, §2.3, §10.2).
  2. Context window budget vs Runbook corpus & repeated prompt-injection risk (§3.2–3.3, §6.3).
  3. Trusted approval rendering effectiveness & shift sign-off time budget (§7.2–7.3, §10.2).

Standard library only. Usage:
  python3 calc/25.py
  python3 calc/25.py --selftest
  python3 calc/25.py --json
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List


def tsg_defects_and_multistep_reliability() -> Dict[str, Any]:
    """Model 1: TSG defect share & k-step independent error-free probability (1 - p)^k (§1.3, §2.3, §10.2)."""
    tsg_top3_pct = round(32.24 + 13.32 + 11.21, 2)  # 56.77%

    step_rows: List[Dict[str, Any]] = []
    for p in (0.01, 0.02, 0.05):
        step_rows.append(
            {
                "step_error_pct": round(p * 100.0, 1),
                "p_5_steps_pct": round(((1.0 - p) ** 5) * 100.0, 1),
                "p_10_steps_pct": round(((1.0 - p) ** 10) * 100.0, 1),
                "p_20_steps_pct": round(((1.0 - p) ** 20) * 100.0, 1),
            }
        )

    # §10.2 Example runbook: 8 steps @ 2% error rate -> (1 - 0.02)^8 = 85.1%
    example_8_steps_pct = ((1.0 - 0.02) ** 8) * 100.0

    return {
        "tsg_complaints": {
            "missing_info_pct": 32.24,
            "broken_links_pct": 13.32,
            "wrong_steps_pct": 11.21,
            "top3_sum_pct": tsg_top3_pct,
        },
        "multistep_rows": step_rows,
        "example_8_steps_at_2pct_pct": round(example_8_steps_pct, 1),
    }


def context_budget_and_prompt_injection() -> Dict[str, Any]:
    """Model 2: Runbook corpus vs 200k context window & repeated 1% prompt-injection risk (§3.2, §6.3)."""
    window_tokens = 200_000
    tokens_per_runbook = 3_000
    total_runbooks = 500
    retrieved_runbooks = 5

    full_corpus_tokens = total_runbooks * tokens_per_runbook        # 1,500,000
    retrieved_tokens = retrieved_runbooks * tokens_per_runbook      # 15,000
    full_over_window_x = full_corpus_tokens / float(window_tokens)  # 7.5x
    retrieved_share_pct = (retrieved_tokens / float(window_tokens)) * 100.0  # 7.5%

    # §6.3 Repeated independent 1% prompt-injection attempts: 1 - (1 - 0.01)^n
    p_single = 0.01
    inj_rows: List[Dict[str, Any]] = []
    for attempts in (1, 10, 100):
        p_any = (1.0 - (1.0 - p_single) ** attempts) * 100.0
        inj_rows.append({"attempts": attempts, "at_least_one_success_pct": round(p_any, 1)})

    return {
        "context_budget": {
            "window_tokens": window_tokens,
            "full_corpus_tokens": full_corpus_tokens,
            "full_corpus_over_window_x": round(full_over_window_x, 1),
            "retrieved_5_tokens": retrieved_tokens,
            "retrieved_5_window_pct": round(retrieved_share_pct, 1),
            "lost_in_middle_closed_book_pct": 56.1,
        },
        "prompt_injection_rows": inj_rows,
    }


def approval_rendering_and_signoff_budget() -> Dict[str, Any]:
    """Model 3: Trusted approval card impact (Kodathala 2026) & shift sign-off budget (§7.2–7.3, §10.2)."""
    agent_card_asr = 0.54
    trusted_card_asr = 0.03
    asr_reduction_x = agent_card_asr / trusted_card_asr  # 18.0x

    # §7.3 Daily 200 actions, 80% reversible automated -> 40 sign-offs/day -> 20 per 12h shift
    daily_actions = 200
    auto_share = 0.80
    daily_signoffs = round(daily_actions * (1.0 - auto_share))  # 40
    signoffs_per_12h_shift = daily_signoffs // 2                # 20
    shift_budget_min = 60.0
    min_per_signoff = shift_budget_min / float(signoffs_per_12h_shift)  # 3.0 min

    # §10.2 Example monthly execution outcomes: 40 runs (31 recovered, 6 escalated, 3 stopped)
    ex_total = 40
    ex_recovered, ex_escalated, ex_stopped = 31, 6, 3

    return {
        "trusted_rendering": {
            "agent_narrative_attack_success": agent_card_asr,
            "trusted_card_attack_success": trusted_card_asr,
            "attack_reduction_x": round(asr_reduction_x, 1),
            "llm_approver_detect_agent_card": 0.30,
            "llm_approver_detect_trusted_card": 0.98,
            "benign_false_reject_rate": 0.16,
            "runtimes_with_verifiable_log": 0,
            "runtimes_audited": 10,
        },
        "signoff_budget": {
            "daily_actions": daily_actions,
            "daily_signoffs": daily_signoffs,
            "signoffs_per_12h_shift": signoffs_per_12h_shift,
            "minutes_per_signoff_at_1h_budget": round(min_per_signoff, 1),
        },
        "example_monthly_runs": {
            "total": ex_total,
            "recovered_pct": round((ex_recovered / ex_total) * 100.0, 1),
            "escalated_pct": round((ex_escalated / ex_total) * 100.0, 1),
            "stopped_pct": round((ex_stopped / ex_total) * 100.0, 1),
        },
    }


def run_all() -> Dict[str, Any]:
    return {
        "chapter": "SRE-25",
        "models": {
            "tsg_defects_and_multistep_reliability": tsg_defects_and_multistep_reliability(),
            "context_budget_and_prompt_injection": context_budget_and_prompt_injection(),
            "approval_rendering_and_signoff_budget": approval_rendering_and_signoff_budget(),
        },
    }


def selftest(data: Dict[str, Any]) -> None:
    m1 = data["models"]["tsg_defects_and_multistep_reliability"]
    assert m1["tsg_complaints"]["top3_sum_pct"] == 56.77
    ms = {r["step_error_pct"]: r for r in m1["multistep_rows"]}
    assert ms[1.0]["p_5_steps_pct"] == 95.1 and ms[1.0]["p_10_steps_pct"] == 90.4 and ms[1.0]["p_20_steps_pct"] == 81.8
    assert ms[2.0]["p_5_steps_pct"] == 90.4 and ms[2.0]["p_10_steps_pct"] == 81.7 and ms[2.0]["p_20_steps_pct"] == 66.8
    assert ms[5.0]["p_5_steps_pct"] == 77.4 and ms[5.0]["p_10_steps_pct"] == 59.9 and ms[5.0]["p_20_steps_pct"] == 35.8
    assert m1["example_8_steps_at_2pct_pct"] == 85.1

    m2 = data["models"]["context_budget_and_prompt_injection"]
    cb = m2["context_budget"]
    assert cb["full_corpus_tokens"] == 1_500_000 and cb["full_corpus_over_window_x"] == 7.5
    assert cb["retrieved_5_tokens"] == 15_000 and cb["retrieved_5_window_pct"] == 7.5
    inj = {r["attempts"]: r["at_least_one_success_pct"] for r in m2["prompt_injection_rows"]}
    assert inj[10] == 9.6 and inj[100] == 63.4

    m3 = data["models"]["approval_rendering_and_signoff_budget"]
    assert m3["trusted_rendering"]["attack_reduction_x"] == 18.0
    sb = m3["signoff_budget"]
    assert sb["daily_signoffs"] == 40 and sb["signoffs_per_12h_shift"] == 20
    assert sb["minutes_per_signoff_at_1h_budget"] == 3.0
    ex = m3["example_monthly_runs"]
    assert ex["recovered_pct"] == 77.5 and ex["escalated_pct"] == 15.0 and ex["stopped_pct"] == 7.5

    print("SELFTEST PASS: SRE-25 all 3 models verified.")


def print_report(data: Dict[str, Any]) -> None:
    m1 = data["models"]["tsg_defects_and_multistep_reliability"]
    print("=== Model 1: TSG Defects & Multi-Step Runbook Reliability (§1.3, §2.3) ===")
    print(f"  TSG top-3 complaints: {m1['tsg_complaints']['top3_sum_pct']}% (missing 32.24 + broken 13.32 + wrong 11.21)")
    for r in m1["multistep_rows"]:
        print(
            f"  p={r['step_error_pct']:3.1f}%/step -> 5 steps={r['p_5_steps_pct']:4.1f}%, "
            f"10 steps={r['p_10_steps_pct']:4.1f}%, 20 steps={r['p_20_steps_pct']:4.1f}%"
        )

    m2 = data["models"]["context_budget_and_prompt_injection"]
    cb = m2["context_budget"]
    print("\n=== Model 2: Context Budget & Repeated Prompt Injection (§3.2, §6.3) ===")
    print(
        f"  500 runbooks={cb['full_corpus_tokens']:,} tok ({cb['full_corpus_over_window_x']}x window) vs "
        f"top-5={cb['retrieved_5_tokens']:,} tok ({cb['retrieved_5_window_pct']}%)"
    )
    print(
        "  1% injection risk: "
        + ", ".join(f"n={r['attempts']}->{r['at_least_one_success_pct']}%" for r in m2["prompt_injection_rows"])
    )

    m3 = data["models"]["approval_rendering_and_signoff_budget"]
    tr = m3["trusted_rendering"]
    sb = m3["signoff_budget"]
    print("\n=== Model 3: Trusted Approval Rendering & Shift Sign-Off Budget (§7.2–7.3) ===")
    print(
        f"  Trusted card attack success: {tr['agent_narrative_attack_success']} -> "
        f"{tr['trusted_card_attack_success']} ({tr['attack_reduction_x']}x lower) | "
        f"Sign-off: {sb['signoffs_per_12h_shift']}/shift -> {sb['minutes_per_signoff_at_1h_budget']}m each"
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
