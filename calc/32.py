#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-32: Multi-Agent Incident Arbitration,
Byzantine Anti-Deception & Human-Machine Sovereignty Handover.

Covers five quantitative models cited in book/32-multi-agent-arbitration-autonomy.md:
  1. Common-mode vs heterogeneous redundancy in multi-agent majority voting
     (exact binomial majority error vs IEC 61508 / Fleming beta-factor floor).
  2. Discriminating read-only probe information gain (Shannon mutual information
     I(H; E)) and deterministic arbitration state transitions with
     UNRESOLVED -> SAFE_CONTAINMENT fallback vs multi-round LLM debate.
  3. Asymmetric action cost matrix: root-cause-agnostic containment vs
     root-cause-dependent destructive remediation under Byzantine / poisoned
     agent probability q in [0, 0.30], plus exact minimum evidence likelihood
     ratio threshold Lambda*(q) to unlock destructive remediation.
  4. Automation paradox & human rubber-stamping degradation as silent
     autonomous resolution climbs from 50% to 99.5%, vs restoration via
     Active Verification Handover and quarterly Manual-Only GameDays.
  5. End-to-end multi-agent MTTR vs tail-catastrophe bound comparing
     Pure-Human, Unconstrained Multi-Agent, and Simplex + Zero-LLM Break-Glass
     across normal alerts and LLM-control-plane outage (circular dependency).

Standard library only. Usage:
  python3 calc/32.py
  python3 calc/32.py --selftest
  python3 calc/32.py --json
"""

from __future__ import annotations

import json
import math
import sys
from typing import Dict, List, Tuple


# ---------------------------------------------------------------------------
# Model 1: Common-Mode vs Heterogeneous Redundancy in Multi-Agent Voting
# ---------------------------------------------------------------------------

def binomial_majority_error(n: int, p: float) -> float:
    """Exact P(at least k=(n+1)//2 of n independent agents err), odd n."""
    if n <= 0 or n % 2 == 0:
        raise ValueError(f"n must be positive odd integer, got {n}")
    k = (n + 1) // 2
    total = 0.0
    for j in range(k, n + 1):
        total += math.comb(n, j) * (p ** j) * ((1.0 - p) ** (n - j))
    return total


def beta_factor_joint_error(n: int, p: float, beta: float) -> float:
    """Exact Fleming / IEC 61508 beta-factor common-mode failure split.

    Independent per-channel error rate: p_I = (1 - beta) * p
    Common-cause failure rate:          p_C = beta * p
    P_sys(N, k, p, beta) = beta * p + (1 - beta * p) * P_ind(N, k, (1 - beta) * p)
    """
    p_i = (1.0 - beta) * p
    p_ind_i = binomial_majority_error(n, p_i)
    return beta * p + (1.0 - beta * p) * p_ind_i


def model1_common_mode_arbitration(
    p_base: float = 0.15,
    beta_hom: float = 0.35,
    beta_het: float = 0.05,
) -> Dict[str, object]:
    """Compare naive independent majority vote vs homogeneous & heterogeneous beta-factor."""
    fleet_rows: List[Dict[str, float]] = []
    for n in (3, 5, 7):
        p_ind = binomial_majority_error(n, p_base)
        p_hom = beta_factor_joint_error(n, p_base, beta_hom)
        p_het = beta_factor_joint_error(n, p_base, beta_het)
        fleet_rows.append(
            {
                "n_agents": n,
                "majority_k": (n + 1) // 2,
                "p_single_pct": p_base * 100.0,
                "p_ind_pct": p_ind * 100.0,
                "p_hom_pct": p_hom * 100.0,
                "p_het_pct": p_het * 100.0,
                "hom_floor_pct": beta_hom * p_base * 100.0,
                "het_floor_pct": beta_het * p_base * 100.0,
                "naive_underestimate_x": p_hom / p_ind,
                "het_reduction_vs_hom_pct": (1.0 - p_het / p_hom) * 100.0,
            }
        )

    sensitivity_rows: List[Dict[str, float]] = []
    for p in (0.05, 0.10, 0.15, 0.25):
        p_ind_7 = binomial_majority_error(7, p)
        p_hom_7 = beta_factor_joint_error(7, p, beta_hom)
        p_het_5 = beta_factor_joint_error(5, p, beta_het)
        sensitivity_rows.append(
            {
                "p_single_pct": p * 100.0,
                "n7_ind_pct": p_ind_7 * 100.0,
                "n7_hom_pct": p_hom_7 * 100.0,
                "n5_het_pct": p_het_5 * 100.0,
                "n7_underestimate_x": p_hom_7 / p_ind_7,
            }
        )

    return {
        "p_base": p_base,
        "beta_hom": beta_hom,
        "beta_het": beta_het,
        "fleet_rows": fleet_rows,
        "sensitivity_rows": sensitivity_rows,
    }


# ---------------------------------------------------------------------------
# Model 2: Discriminating Probe Information Gain & Arbitration State Machine
# ---------------------------------------------------------------------------

def _entropy_bits(probs: List[float]) -> float:
    return -sum(p * math.log2(p) for p in probs if p > 0.0)


def model2_discriminating_probe_triage(
    priors: Tuple[float, float, float] = (0.45, 0.45, 0.10),
    probe_tp: float = 0.86,
    probe_fp: float = 0.04,
    probe_ambig_other: float = 0.80,
    posterior_threshold: float = 0.90,
) -> Dict[str, object]:
    """Quantify Shannon information gain I(H; E) and false-action rates.

    Hypotheses: H1 (DB lock), H2 (network flap), H0 (unmodeled root cause).
    Probe outcomes: e1 (supports H1), e2 (supports H2), e_ambig (inconclusive).
    """
    p_h1, p_h2, p_h0 = priors
    if abs(sum(priors) - 1.0) > 1e-9:
        raise ValueError("priors must sum to 1")
    probe_ambig_h12 = 1.0 - probe_tp - probe_fp
    probe_false_other = (1.0 - probe_ambig_other) / 2.0

    # Likelihood matrix P(E | H) for H in (H1, H2, H0), E in (e1, e2, e_ambig)
    lik = {
        "H1": {"e1": probe_tp, "e2": probe_fp, "e_ambig": probe_ambig_h12},
        "H2": {"e1": probe_fp, "e2": probe_tp, "e_ambig": probe_ambig_h12},
        "H0": {"e1": probe_false_other, "e2": probe_false_other, "e_ambig": probe_ambig_other},
    }
    h_prior = {"H1": p_h1, "H2": p_h2, "H0": p_h0}

    # Marginal P(E) and exact posteriors P(H | E)
    p_e: Dict[str, float] = {}
    post: Dict[str, Dict[str, float]] = {}
    for e in ("e1", "e2", "e_ambig"):
        pe = sum(h_prior[h] * lik[h][e] for h in ("H1", "H2", "H0"))
        p_e[e] = pe
        post[e] = {h: (h_prior[h] * lik[h][e]) / pe for h in ("H1", "H2", "H0")}

    h_prior_bits = _entropy_bits(list(priors))
    h_cond_bits = sum(
        p_e[e] * _entropy_bits(list(post[e].values())) for e in ("e1", "e2", "e_ambig")
    )
    info_gain_1probe_bits = h_prior_bits - h_cond_bits

    # Two independent read-only probes (sequential falsification battery)
    # Outcomes are pairs (ea, eb); exact Bayes over 9 joint outcomes.
    p_e2: Dict[Tuple[str, str], float] = {}
    post2: Dict[Tuple[str, str], Dict[str, float]] = {}
    for ea in ("e1", "e2", "e_ambig"):
        for eb in ("e1", "e2", "e_ambig"):
            pe2 = sum(
                h_prior[h] * lik[h][ea] * lik[h][eb] for h in ("H1", "H2", "H0")
            )
            p_e2[(ea, eb)] = pe2
            post2[(ea, eb)] = {
                h: (h_prior[h] * lik[h][ea] * lik[h][eb]) / pe2
                for h in ("H1", "H2", "H0")
            }
    h_cond_2_bits = sum(
        p_e2[pair] * _entropy_bits(list(post2[pair].values()))
        for pair in p_e2
        if p_e2[pair] > 0.0
    )
    info_gain_2probe_bits = h_prior_bits - h_cond_2_bits

    # Strategy (a): Single Agent (no cross-check, 0.68 conditional accuracy on H1/H2,
    # never abstains on H0)
    s1_correct = (p_h1 + p_h2) * 0.68
    s1_false = 1.0 - s1_correct

    # Strategy (b): 3-Agent Homogeneous LLM Debate (3 rounds, conformity drift)
    # On H1/H2, correlated error under beta=0.35 + sycophancy drift gives p_err_debate:
    # single-agent error on H1/H2 = 0.32 -> beta_factor_joint_error(3, 0.32, 0.35)
    p_err_debate_h12 = beta_factor_joint_error(3, 0.32, 0.35)
    s2_correct = (p_h1 + p_h2) * (1.0 - p_err_debate_h12)
    s2_false = 1.0 - s2_correct  # never abstains on H0 either

    # Strategy (c): 1 Deterministic Probe + Forced Pick (acts even on e_ambig)
    s3_correct = 0.0
    s3_false = 0.0
    for e in ("e1", "e2", "e_ambig"):
        best_h = "H1" if post[e]["H1"] >= post[e]["H2"] else "H2"
        s3_correct += p_e[e] * post[e][best_h]
        s3_false += p_e[e] * (1.0 - post[e][best_h])

    # Strategy (d): 1 Deterministic Probe + UNRESOLVED -> SAFE_CONTAINMENT (tau=0.90)
    s4_correct = 0.0
    s4_false = 0.0
    s4_contain = 0.0
    for e in ("e1", "e2", "e_ambig"):
        best_p = max(post[e]["H1"], post[e]["H2"])
        if best_p >= posterior_threshold:
            s4_correct += p_e[e] * best_p
            s4_false += p_e[e] * (1.0 - best_p)
        else:
            s4_contain += p_e[e]

    # Strategy (e): 2-Probe Sequential Falsification + UNRESOLVED -> SAFE_CONTAINMENT (tau=0.95)
    tau2 = 0.95
    s5_correct = 0.0
    s5_false = 0.0
    s5_contain = 0.0
    for pair, pe2 in p_e2.items():
        best_p = max(post2[pair]["H1"], post2[pair]["H2"])
        if best_p >= tau2:
            s5_correct += pe2 * best_p
            s5_false += pe2 * (1.0 - best_p)
        else:
            s5_contain += pe2

    strategies = [
        {
            "id": "single_agent",
            "name": "单 Agent 直出（无仲裁）",
            "resolved_correct_pct": s1_correct * 100.0,
            "safe_containment_pct": 0.0,
            "false_action_pct": s1_false * 100.0,
            "latency_s": 12.0,
            "info_gain_bits": 0.0,
        },
        {
            "id": "llm_debate_3r",
            "name": "3 Agent 三轮语言辩论 + 多数投票",
            "resolved_correct_pct": s2_correct * 100.0,
            "safe_containment_pct": 0.0,
            "false_action_pct": s2_false * 100.0,
            "latency_s": 54.0,
            "info_gain_bits": 0.0,
        },
        {
            "id": "probe1_forced",
            "name": "单次只读判别探针 + 强制二选一",
            "resolved_correct_pct": s3_correct * 100.0,
            "safe_containment_pct": 0.0,
            "false_action_pct": s3_false * 100.0,
            "latency_s": 16.5,
            "info_gain_bits": info_gain_1probe_bits,
        },
        {
            "id": "probe1_fallback",
            "name": "单次判别探针 + UNRESOLVED 安全止损",
            "resolved_correct_pct": s4_correct * 100.0,
            "safe_containment_pct": s4_contain * 100.0,
            "false_action_pct": s4_false * 100.0,
            "latency_s": 16.5,
            "info_gain_bits": info_gain_1probe_bits,
        },
        {
            "id": "probe2_fallback",
            "name": "双阶段正交探针 + 95% 后验门 + 安全止损",
            "resolved_correct_pct": s5_correct * 100.0,
            "safe_containment_pct": s5_contain * 100.0,
            "false_action_pct": s5_false * 100.0,
            "latency_s": 21.0,
            "info_gain_bits": info_gain_2probe_bits,
        },
    ]

    return {
        "prior_entropy_bits": h_prior_bits,
        "info_gain_1probe_bits": info_gain_1probe_bits,
        "info_gain_2probe_bits": info_gain_2probe_bits,
        "posterior_e1_h1_pct": post["e1"]["H1"] * 100.0,
        "posterior_ambig_h0_pct": post["e_ambig"]["H0"] * 100.0,
        "p_err_debate_h12_pct": p_err_debate_h12 * 100.0,
        "strategies": strategies,
    }


# ---------------------------------------------------------------------------
# Model 3: Asymmetric Action Cost Matrix & Byzantine Evidence Threshold Lambda*
# ---------------------------------------------------------------------------

def model3_asymmetric_containment_vs_remediation(
    honest_error: float = 0.04,
    l_contain_ok: float = 12.0,
    l_contain_adv: float = 18.0,
    l_dest_ok: float = 4.0,
    l_dest_err: float = 90.0,
    l_dest_adv: float = 240.0,
) -> Dict[str, object]:
    """Expected equivalent-downtime loss (minutes) and Lambda*(q) threshold.

    Unconditional expected losses prior to out-of-band evidence D:
      Class A (Root-cause-agnostic containment: traffic drain / load shed / read-only):
        E[L_contain(q)] = (1 - q) * l_contain_ok + q * l_contain_adv
      Class B (Root-cause-dependent destructive remediation: primary restart / config wipe / FW relax):
        E[L_dest(q)] = (1 - q)*(1 - e0)*l_dest_ok + (1 - q)*e0*l_dest_err + q*l_dest_adv

    Exact crossover q* where E[L_dest(q*)] == E[L_contain(q*)].

    Consistent Bayesian conditioning of BOTH Class A and Class B on the same
    independent out-of-band evidence D (posterior validity P = P(valid | D),
    conditional deception share among invalid outcomes r = q / (q + (1 - q)*e0)):
      E[L_contain | D] = l_contain_ok + (1 - P) * r * (l_contain_adv - l_contain_ok)
      E[L_dest | D]    = P * l_dest_ok + (1 - P) * L_fail_bar
    Solving E[L_dest | D] == E[L_contain | D] for P_post* yields:
      L_contain_fail   = l_contain_ok + r * (l_contain_adv - l_contain_ok)
      O_post*          = (L_fail_bar - L_contain_fail) / (l_contain_ok - l_dest_ok)
      P_post*(q)       = O_post* / (1 + O_post*)
      Lambda*(q)       = O_post* / O_prior(q)
    """
    l_dest_honest = (1.0 - honest_error) * l_dest_ok + honest_error * l_dest_err
    # Solve (1-q)*l_dest_honest + q*l_dest_adv = (1-q)*l_contain_ok + q*l_contain_adv
    q_crossover = (l_contain_ok - l_dest_honest) / (
        (l_dest_adv - l_dest_honest) - (l_contain_adv - l_contain_ok)
    )

    rows: List[Dict[str, float]] = []
    for q in (0.00, 0.02, 0.05, 0.10, 0.15, 0.20, 0.30):
        e_contain = (1.0 - q) * l_contain_ok + q * l_contain_adv
        p_valid = (1.0 - q) * (1.0 - honest_error)
        p_benign_err = (1.0 - q) * honest_error
        p_invalid = p_benign_err + q
        e_dest = p_valid * l_dest_ok + p_benign_err * l_dest_err + q * l_dest_adv
        o_prior = p_valid / p_invalid
        r_adv = q / p_invalid
        l_fail_bar = (p_benign_err * l_dest_err + q * l_dest_adv) / p_invalid
        l_contain_fail = l_contain_ok + r_adv * (l_contain_adv - l_contain_ok)
        odds_post_star = (l_fail_bar - l_contain_fail) / (l_contain_ok - l_dest_ok)
        p_post_star = odds_post_star / (1.0 + odds_post_star)
        lambda_star = odds_post_star / o_prior
        rows.append(
            {
                "q_pct": q * 100.0,
                "e_loss_contain_min": e_contain,
                "e_loss_dest_min": e_dest,
                "loss_ratio_dest_vs_contain": e_dest / e_contain,
                "deception_share_r": r_adv,
                "l_fail_bar_min": l_fail_bar,
                "l_contain_fail_min": l_contain_fail,
                "lambda_star": lambda_star,
                "required_posterior_pct": p_post_star * 100.0,
            }
        )

    return {
        "honest_error_pct": honest_error * 100.0,
        "q_crossover_pct": q_crossover * 100.0,
        "l_dest_honest_min": l_dest_honest,
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Model 4: Automation Paradox & Human Rubber-Stamping Handover Degradation
# ---------------------------------------------------------------------------

def model4_automation_paradox_handover(
    monthly_alerts: float = 1000.0,
    proficiency_half_sat: float = 60.0,
    drill_equiv_monthly: float = 80.0,
    r0_baseline: float = 0.92,
    base_sev0_handover_min: float = 20.0,
) -> Dict[str, object]:
    """Model human true-rejection rate & Sev0 handover time across silent autonomy rates.

    Passive mode (rubber-stamp Approve/Reject button, no Manual-Only GameDays):
      - Human-handled alerts/mo: M_h = M * (1 - r_auto)
      - Skill retention: S_pass = 0.35 + 0.65 * M_h / (M_h + M_0)
      - Vigilance (anti-complacency): V_pass = 0.25 + 0.75 * (1 - r_auto)^0.45
      - True rejection rate: R_pass = r0 * S_pass * V_pass

    Active Verification + Quarterly Manual-Only GameDays:
      - Practice floor adds M_drill equivalent scenarios/mo -> S_act
      - Active Verification (dissenting agent view + deterministic worst-case blast
        radius + 1 independent out-of-band metric input) raises vigilance floor to 0.84:
        V_act = 0.84 + 0.16 * (1 - r_auto)^0.45
      - True rejection rate: R_act = r0 * S_act * V_act
    """
    rows: List[Dict[str, float]] = []
    for r_auto in (0.50, 0.80, 0.90, 0.95, 0.99, 0.995):
        m_h = monthly_alerts * (1.0 - r_auto)
        s_pass = 0.35 + 0.65 * (m_h / (m_h + proficiency_half_sat))
        v_pass = 0.25 + 0.75 * ((1.0 - r_auto) ** 0.45)
        r_pass = r0_baseline * s_pass * v_pass

        m_eff = m_h + drill_equiv_monthly
        s_act = 0.35 + 0.65 * (m_eff / (m_eff + proficiency_half_sat))
        v_act = 0.84 + 0.16 * ((1.0 - r_auto) ** 0.45)
        r_act = r0_baseline * s_act * v_act

        # Sev0 handover time scales inversely with mental-model skill retention
        t_handover_pass = base_sev0_handover_min / s_pass
        t_handover_act = base_sev0_handover_min / s_act

        rows.append(
            {
                "r_auto_pct": r_auto * 100.0,
                "human_alerts_per_mo": m_h,
                "skill_pass_pct": s_pass * 100.0,
                "vigilance_pass_pct": v_pass * 100.0,
                "catch_pass_pct": r_pass * 100.0,
                "skill_act_pct": s_act * 100.0,
                "vigilance_act_pct": v_act * 100.0,
                "catch_act_pct": r_act * 100.0,
                "catch_lift_x": r_act / r_pass,
                "sev0_handover_pass_min": t_handover_pass,
                "sev0_handover_act_min": t_handover_act,
            }
        )

    return {
        "monthly_alerts": monthly_alerts,
        "proficiency_half_sat": proficiency_half_sat,
        "drill_equiv_monthly": drill_equiv_monthly,
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Model 5: End-to-End Multi-Agent MTTR vs Tail-Catastrophe Bound
# ---------------------------------------------------------------------------

def _lognorm_cdf(x: float, mu: float, sigma: float) -> float:
    if x <= 0.0:
        return 0.0
    z = (math.log(x) - mu) / (sigma * math.sqrt(2.0))
    return 0.5 * (1.0 + math.erf(z))


def _lognorm_mean(mu: float, sigma: float) -> float:
    return math.exp(mu + 0.5 * sigma * sigma)


def _mixture_quantile(
    components: List[Tuple[float, float, float]], q: float
) -> float:
    """Exact quantile of lognormal mixture [(weight, mu, sigma), ...] via bisection."""
    lo, hi = 1e-4, 2000.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        cdf = sum(w * _lognorm_cdf(mid, mu, sig) for w, mu, sig in components)
        if cdf < q:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def model5_breakglass_tail_risk(
    annual_incidents: int = 200,
    llm_outage_share: float = 0.08,
    catastrophe_mttr_min: float = 60.0,
    sev_weight: float = 0.15,
) -> Dict[str, object]:
    """Compare Pure-Human, Unconstrained Multi-Agent, and Simplex + Zero-LLM Break-Glass.

    Each architecture is modeled as an exact mixture of lognormal MTTR distributions
    across:
      - Normal regime (1 - llm_outage_share = 92%): sub-split into clean resolution
        and conflicted/poisoned sub-component.
      - LLM-control-plane outage regime (8%): circular dependency shock.

    Tail-catastrophe probability = P(MTTR > 60 min) OR self-inflicted blast > 30%
    (captured via explicit blast tail component).
    """
    w_norm = 1.0 - llm_outage_share
    w_out = llm_outage_share

    def eval_arch(
        name: str,
        norm_comps: List[Tuple[float, float, float]],
        out_comps: List[Tuple[float, float, float]],
        blast_cat_norm: float,
        blast_cat_out: float,
    ) -> Dict[str, float]:
        # Combined portfolio components
        all_comps = [(w_norm * w, mu, s) for w, mu, s in norm_comps] + [
            (w_out * w, mu, s) for w, mu, s in out_comps
        ]
        norm_mean = sum(w * _lognorm_mean(mu, s) for w, mu, s in norm_comps)
        out_mean = sum(w * _lognorm_mean(mu, s) for w, mu, s in out_comps)
        port_mean = w_norm * norm_mean + w_out * out_mean

        norm_p50 = _mixture_quantile(norm_comps, 0.50)
        out_p50 = _mixture_quantile(out_comps, 0.50)
        port_p50 = _mixture_quantile(all_comps, 0.50)
        port_p99 = _mixture_quantile(all_comps, 0.99)
        norm_p99 = _mixture_quantile(norm_comps, 0.99)
        out_p99 = _mixture_quantile(out_comps, 0.99)

        # Tail-catastrophe probability: P(MTTR > 60 min) combined with blast catastrophe
        p_mttr_norm = sum(
            w * (1.0 - _lognorm_cdf(catastrophe_mttr_min, mu, s))
            for w, mu, s in norm_comps
        )
        p_mttr_out = sum(
            w * (1.0 - _lognorm_cdf(catastrophe_mttr_min, mu, s))
            for w, mu, s in out_comps
        )
        tail_norm = 1.0 - (1.0 - p_mttr_norm) * (1.0 - blast_cat_norm)
        tail_out = 1.0 - (1.0 - p_mttr_out) * (1.0 - blast_cat_out)
        tail_port = w_norm * tail_norm + w_out * tail_out

        # Annual expected SLA-equivalent downtime minutes
        annual_downtime_min = annual_incidents * port_mean * sev_weight

        return {
            "name": name,
            "norm_p50_min": norm_p50,
            "norm_mean_min": norm_mean,
            "norm_p99_min": norm_p99,
            "outage_p50_min": out_p50,
            "outage_mean_min": out_mean,
            "outage_p99_min": out_p99,
            "portfolio_p50_min": port_p50,
            "portfolio_mean_min": port_mean,
            "portfolio_p99_min": port_p99,
            "tail_cat_norm_pct": tail_norm * 100.0,
            "tail_cat_outage_pct": tail_out * 100.0,
            "tail_cat_portfolio_pct": tail_port * 100.0,
            "annual_equiv_downtime_min": annual_downtime_min,
        }

    # 1. Pure-Human Baseline (unaffected by LLM outage; slow median, moderate tail)
    pure_human = eval_arch(
        "纯人工值班基线",
        norm_comps=[(1.0, math.log(28.0), 0.38)],
        out_comps=[(1.0, math.log(30.0), 0.40)],
        blast_cat_norm=0.008,
        blast_cat_out=0.010,
    )

    # 2. Unconstrained Multi-Agent (fast median on normal alerts, severe common-mode/poisoning
    # tail in normal regime, catastrophic circular-dependency stall during LLM outage)
    unconstrained = eval_arch(
        "无约束多 Agent（多数投票 + 直接写）",
        norm_comps=[
            (0.90, math.log(6.0), 0.35),   # easy routine alerts
            (0.10, math.log(88.0), 0.42),  # common-mode / poisoned destructive write
        ],
        out_comps=[
            (1.0, math.log(92.0), 0.40),   # circular dependency stall + decayed human skills
        ],
        blast_cat_norm=0.045,
        blast_cat_out=0.180,
    )

    # 3. Simplex-Governed Multi-Agent + Zero-LLM Break-Glass
    # Fast deterministic probe + safe containment in normal regime;
    # <15s heartbeat revoke + offline Zero-LLM CLI + GameDay-trained human in LLM outage.
    simplex_bg = eval_arch(
        "Simplex 安全包络 + 零 LLM 应急接管",
        norm_comps=[
            (0.84, math.log(7.5), 0.30),   # probe-resolved clean path
            (0.16, math.log(16.0), 0.32),  # UNRESOLVED -> safe containment + Active handover
        ],
        out_comps=[
            (1.0, math.log(23.0), 0.32),   # Simplex revoke + Zero-LLM Break-Glass CLI
        ],
        blast_cat_norm=0.002,
        blast_cat_out=0.005,
    )

    return {
        "annual_incidents": annual_incidents,
        "llm_outage_share_pct": llm_outage_share * 100.0,
        "catastrophe_mttr_min": catastrophe_mttr_min,
        "architectures": [pure_human, unconstrained, simplex_bg],
    }


# ---------------------------------------------------------------------------
# Self-tests & Reporting
# ---------------------------------------------------------------------------

def run_all() -> Dict[str, object]:
    return {
        "model1_common_mode_arbitration": model1_common_mode_arbitration(),
        "model2_discriminating_probe_triage": model2_discriminating_probe_triage(),
        "model3_asymmetric_containment_vs_remediation": model3_asymmetric_containment_vs_remediation(),
        "model4_automation_paradox_handover": model4_automation_paradox_handover(),
        "model5_breakglass_tail_risk": model5_breakglass_tail_risk(),
    }


def selftest() -> None:
    res = run_all()

    # Model 1 assertions
    m1 = res["model1_common_mode_arbitration"]
    rows1 = m1["fleet_rows"]
    assert abs(rows1[0]["p_ind_pct"] - 6.075) < 1e-3
    assert abs(rows1[2]["p_hom_pct"] - 5.485098) < 1e-4  # exact Fleming split at N=7
    assert abs(rows1[1]["p_het_pct"] - 3.043052) < 1e-4  # exact Fleming split at N=5
    assert rows1[2]["p_hom_pct"] > rows1[2]["hom_floor_pct"]  # never below beta*p
    assert rows1[1]["p_het_pct"] < rows1[2]["p_hom_pct"]      # 5 het beats 7 hom
    assert rows1[2]["naive_underestimate_x"] > 4.5

    # Model 2 assertions
    m2 = res["model2_discriminating_probe_triage"]
    assert m2["info_gain_2probe_bits"] > m2["info_gain_1probe_bits"] > 0.5
    s_by_id = {s["id"]: s for s in m2["strategies"]}
    for s in m2["strategies"]:
        total = s["resolved_correct_pct"] + s["safe_containment_pct"] + s["false_action_pct"]
        assert abs(total - 100.0) < 1e-6, f"strategy {s['id']} sum={total}"
    assert s_by_id["probe1_fallback"]["false_action_pct"] < s_by_id["llm_debate_3r"]["false_action_pct"]
    assert s_by_id["probe2_fallback"]["false_action_pct"] < s_by_id["probe1_fallback"]["false_action_pct"]
    assert s_by_id["probe1_fallback"]["latency_s"] < s_by_id["llm_debate_3r"]["latency_s"]

    # Model 3 assertions
    m3 = res["model3_asymmetric_containment_vs_remediation"]
    assert 1.5 < m3["q_crossover_pct"] < 2.5
    rows3 = m3["rows"]
    assert rows3[0]["e_loss_dest_min"] < rows3[0]["e_loss_contain_min"]  # q=0
    assert rows3[2]["e_loss_dest_min"] > rows3[2]["e_loss_contain_min"]  # q=5%
    lambdas = [r["lambda_star"] for r in rows3]
    posts = [r["required_posterior_pct"] for r in rows3]
    assert all(a < b for a, b in zip(lambdas, lambdas[1:])), "Lambda* must be strictly increasing in q"
    assert all(a < b for a, b in zip(posts, posts[1:])), "P_post* must be strictly increasing in q"
    for r in rows3:
        p_star = r["required_posterior_pct"] / 100.0
        e_c_cond = 12.0 + (1.0 - p_star) * r["deception_share_r"] * (18.0 - 12.0)
        e_d_cond = p_star * 4.0 + (1.0 - p_star) * r["l_fail_bar_min"]
        assert abs(e_c_cond - e_d_cond) < 1e-9, f"Indifference broken at q={r['q_pct']}%"
    assert rows3[-1]["lambda_star"] > 12.0

    # Model 4 assertions
    m4 = res["model4_automation_paradox_handover"]
    rows4 = m4["rows"]
    pass_rates = [r["catch_pass_pct"] for r in rows4]
    assert pass_rates == sorted(pass_rates, reverse=True), "Passive catch must decay"
    assert rows4[-1]["catch_pass_pct"] < 15.0
    assert rows4[-1]["catch_act_pct"] > 50.0
    assert rows4[-1]["catch_lift_x"] > 4.5

    # Model 5 assertions
    m5 = res["model5_breakglass_tail_risk"]
    hum, unc, sim = m5["architectures"]
    assert unc["norm_p50_min"] < hum["norm_p50_min"]  # looks fast on normal median
    assert unc["tail_cat_portfolio_pct"] > hum["tail_cat_portfolio_pct"] * 2.5
    assert sim["portfolio_p50_min"] < hum["portfolio_p50_min"] * 0.4
    assert sim["portfolio_p99_min"] < unc["portfolio_p99_min"] * 0.35
    assert sim["tail_cat_portfolio_pct"] < unc["tail_cat_portfolio_pct"] * 0.10
    assert sim["annual_equiv_downtime_min"] < hum["annual_equiv_downtime_min"] * 0.5

    print("ALL SELFTESTS PASSED (5 models verified)")


def print_report(res: Dict[str, object]) -> None:
    m1 = res["model1_common_mode_arbitration"]
    print("=== Model 1: Common-Mode vs Heterogeneous Multi-Agent Redundancy ===")
    print(f"  Base single-agent error p={m1['p_base']*100:.1f}% | hom beta={m1['beta_hom']:.2f} (floor {m1['beta_hom']*m1['p_base']*100:.2f}%) | het beta={m1['beta_het']:.2f} (floor {m1['beta_het']*m1['p_base']*100:.2f}%)")
    for r in m1["fleet_rows"]:
        print(
            f"  N={r['n_agents']} (k={r['majority_k']}): naive_ind={r['p_ind_pct']:.2f}% | "
            f"hom={r['p_hom_pct']:.2f}% ({r['naive_underestimate_x']:.2f}x naive) | "
            f"het={r['p_het_pct']:.2f}% (-{r['het_reduction_vs_hom_pct']:.1f}% vs hom)"
        )
    print("  Sensitivity sweep (N=7 hom vs N=5 het):")
    for r in m1["sensitivity_rows"]:
        print(
            f"    p={r['p_single_pct']:4.1f}% -> N7_ind={r['n7_ind_pct']:.3f}% | "
            f"N7_hom={r['n7_hom_pct']:.2f}% ({r['n7_underestimate_x']:.1f}x naive) | "
            f"N5_het={r['n5_het_pct']:.2f}%"
        )

    m2 = res["model2_discriminating_probe_triage"]
    print("\n=== Model 2: Discriminating Probe Information Gain & Arbitration ===")
    print(
        f"  Prior H(H)={m2['prior_entropy_bits']:.3f} bits | "
        f"I(H;E1)={m2['info_gain_1probe_bits']:.3f} bits | "
        f"I(H;E1,E2)={m2['info_gain_2probe_bits']:.3f} bits"
    )
    print(
        f"  P(H1|e1)={m2['posterior_e1_h1_pct']:.2f}% | "
        f"P(H0|e_ambig)={m2['posterior_ambig_h0_pct']:.2f}% | "
        f"Debate H1/H2 err={m2['p_err_debate_h12_pct']:.2f}%"
    )
    for s in m2["strategies"]:
        print(
            f"  {s['id']:16s} | correct={s['resolved_correct_pct']:5.2f}% | "
            f"contain={s['safe_containment_pct']:5.2f}% | "
            f"false_act={s['false_action_pct']:5.2f}% | "
            f"latency={s['latency_s']:4.1f}s | IG={s['info_gain_bits']:.3f}b"
        )

    m3 = res["model3_asymmetric_containment_vs_remediation"]
    print("\n=== Model 3: Asymmetric Cost Matrix & Byzantine Threshold Lambda* ===")
    print(
        f"  Honest error e0={m3['honest_error_pct']:.1f}% | "
        f"q* crossover={m3['q_crossover_pct']:.2f}% (above q*, destructive loses to containment)"
    )
    for r in m3["rows"]:
        print(
            f"  q={r['q_pct']:5.1f}% | contain={r['e_loss_contain_min']:5.2f}m | "
            f"dest={r['e_loss_dest_min']:6.2f}m ({r['loss_ratio_dest_vs_contain']:.2f}x) | "
            f"Lambda*={r['lambda_star']:6.2f} | P_post*={r['required_posterior_pct']:.2f}%"
        )

    m4 = res["model4_automation_paradox_handover"]
    print("\n=== Model 4: Automation Paradox & Human Rubber-Stamping Handover ===")
    for r in m4["rows"]:
        print(
            f"  r_auto={r['r_auto_pct']:5.1f}% (M_h={r['human_alerts_per_mo']:5.1f}/mo) | "
            f"Passive catch={r['catch_pass_pct']:5.2f}% (T_ho={r['sev0_handover_pass_min']:4.1f}m) | "
            f"Active+GD catch={r['catch_act_pct']:5.2f}% ({r['catch_lift_x']:.2f}x, T_ho={r['sev0_handover_act_min']:4.1f}m)"
        )

    m5 = res["model5_breakglass_tail_risk"]
    print("\n=== Model 5: End-to-End MTTR vs Tail-Catastrophe Bound ===")
    print(
        f"  Annual incidents={m5['annual_incidents']} | LLM outage share={m5['llm_outage_share_pct']:.1f}% | "
        f"Catastrophe threshold MTTR>{m5['catastrophe_mttr_min']:.0f}m"
    )
    for a in m5["architectures"]:
        print(
            f"  {a['name']}\n"
            f"    Normal : P50={a['norm_p50_min']:5.1f}m, mean={a['norm_mean_min']:5.1f}m, P99={a['norm_p99_min']:5.1f}m, tail={a['tail_cat_norm_pct']:5.2f}%\n"
            f"    LLM-Out: P50={a['outage_p50_min']:5.1f}m, mean={a['outage_mean_min']:5.1f}m, P99={a['outage_p99_min']:5.1f}m, tail={a['tail_cat_outage_pct']:5.2f}%\n"
            f"    Total  : P50={a['portfolio_p50_min']:5.1f}m, mean={a['portfolio_mean_min']:5.1f}m, P99={a['portfolio_p99_min']:5.1f}m, "
            f"tail={a['tail_cat_portfolio_pct']:5.2f}%, annual_downtime={a['annual_equiv_downtime_min']:6.1f}m"
        )


def main(argv: List[str]) -> int:
    if "--selftest" in argv:
        selftest()
        return 0
    res = run_all()
    if "--json" in argv:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    print_report(res)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
