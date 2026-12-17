#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-29: Agent Closed-Loop Operations Engineering.

Covers five models cited in book/29-agent-closed-loop-ops.md:
  1. Risk budget & autonomy blast-radius upper bound:
       E[L] = lambda * (1 - Precision) * C_FP * B_radius
       B_max = L_max / (lambda * (1 - Precision) * C_FP)
  2. Reversibility & rollback-delay blast-radius amplification:
       Gated step exposure vs unthrottled wave exposure under observation,
       verification, and rollback latencies across three reversibility classes.
  3. Asymmetric cost break-even precision & Wald SPRT drift gating:
       P_min = rho / (1 + rho), rho = C_FP / C_FN
       Wald SPRT stopping boundaries, ASN vs fixed-sample z-test, and exact
       early-halt thresholds for model/prompt upgrades.
  4. Multi-agent alert-storm load amplification, write conflict probability,
       and suppression via Singleflight + Lease/Fencing + Change Rate Limiter.
  5. End-to-end 300-node microservice cluster alert-storm simulation comparing
       an unguarded L3/L4 Agent loop vs a guarded closed-loop control system.

Standard library only. Usage:
  python3 calc/29.py
  python3 calc/29.py --selftest
"""

from __future__ import annotations

import dataclasses
import json
import math
import random
import sys
from dataclasses import dataclass
from typing import Dict, List, Tuple


# ---------------------------------------------------------------------------
# Model 1: Risk Budget & Autonomy Radius Upper Bound
# ---------------------------------------------------------------------------

def risk_budget_autonomy(
    slo: float = 0.9995,
    month_minutes: float = 43200.0,
    agent_budget_share: float = 0.10,
    lam: float = 60.0,
    c_fp_full_min: float = 12.0,
    precisions: Tuple[float, ...] = (0.70, 0.85, 0.90, 0.95, 0.98, 0.99),
    cluster_nodes: int = 300,
) -> Dict[str, object]:
    """Compute max allowed autonomous blast radius B_max for each precision.

    Monthly SLO error budget = month_minutes * (1 - slo).
    Allocated to autonomous misactions: L_max = error_budget * agent_budget_share.
    Expected monthly loss: E[L] = lam * (1 - P) * c_fp_full_min * B_radius.
    """
    monthly_budget = month_minutes * (1.0 - slo)
    l_max = monthly_budget * agent_budget_share
    rows: List[Dict[str, float]] = []
    for p in precisions:
        fp_rate = 1.0 - p
        e_loss_full = lam * fp_rate * c_fp_full_min  # if B_radius = 1.0 (100%)
        e_loss_25pct = e_loss_full * 0.25            # if B_radius = 0.25 (25%)
        b_max = min(1.0, l_max / e_loss_full)
        max_nodes = math.floor(b_max * cluster_nodes + 1e-9)
        rows.append(
            {
                "precision": p,
                "fp_per_month": lam * fp_rate,
                "e_loss_full_min": e_loss_full,
                "e_loss_25pct_min": e_loss_25pct,
                "b_max_pct": b_max * 100.0,
                "max_nodes": float(max_nodes),
                "budget_burn_ratio_full": e_loss_full / monthly_budget,
            }
        )
    return {
        "slo": slo,
        "monthly_budget_min": monthly_budget,
        "l_max_min": l_max,
        "lam": lam,
        "c_fp_full_min": c_fp_full_min,
        "cluster_nodes": cluster_nodes,
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Model 2: Reversibility & Rollback-Delay Blast-Radius Amplification
# ---------------------------------------------------------------------------

def rollback_delay_amplification(
    b_step: float = 0.05,
    rollout_rate_per_min: float = 0.05,
    t_obs_values: Tuple[float, ...] = (0.5, 1.0, 2.0, 3.0),
    t_verify_values: Tuple[float, ...] = (1.5, 2.0, 3.0, 5.0),
) -> Dict[str, object]:
    """Compare gated single-step exposure vs unthrottled progressive exposure.

    For a single bad action:
      Gated exposure (fleet-fraction * minutes):
        E_gated = b_step * (T_obs + T_verify + T_undo)
      Unthrottled progressive wave (continuing at rate r during T_detect = T_obs + T_verify):
        B_peak = min(1.0, r * T_detect)
        E_wave = integral_0^{T_detect} min(1, r*t) dt + B_peak * T_undo
    """
    classes = [
        ("idempotent_toggle", "幂等可逆（配置/权重切回）", 0.5),
        ("snapshot_compensate", "补偿可逆（状态快照回滚）", 8.0),
        ("manual_oncall", "无自动撤销（人工接管回滚）", 25.0),
    ]
    # Fixed representative T_obs = 1.0 min, T_verify = 2.0 min across 3 classes
    t_obs_ref = 1.0
    t_verify_ref = 2.0
    t_detect_ref = t_obs_ref + t_verify_ref

    class_rows: List[Dict[str, object]] = []
    base_gated = b_step * (t_detect_ref + classes[0][2])
    for key, label, t_undo in classes:
        t_expose = t_detect_ref + t_undo
        e_gated = b_step * t_expose
        b_peak = min(1.0, rollout_rate_per_min * t_detect_ref)
        # Piecewise linear integral of min(1, r*t) over [0, T_detect]
        t_sat = 1.0 / rollout_rate_per_min
        if t_detect_ref <= t_sat:
            e_ramp = 0.5 * rollout_rate_per_min * (t_detect_ref ** 2)
        else:
            e_ramp = 0.5 * rollout_rate_per_min * (t_sat ** 2) + 1.0 * (t_detect_ref - t_sat)
        e_wave = e_ramp + b_peak * t_undo
        class_rows.append(
            {
                "key": key,
                "label": label,
                "t_obs": t_obs_ref,
                "t_verify": t_verify_ref,
                "t_undo": t_undo,
                "t_expose": t_expose,
                "e_gated": e_gated,
                "b_peak_pct": b_peak * 100.0,
                "e_wave": e_wave,
                "amp_vs_base_gated": e_wave / base_gated,
                "wave_vs_gated": e_wave / e_gated,
            }
        )

    # Sweep T_detect = T_obs + T_verify with T_undo = 2.0 min (standard canary rollback)
    sweep_rows: List[Dict[str, float]] = []
    t_undo_sweep = 2.0
    for t_obs, t_ver in zip(t_obs_values, t_verify_values):
        t_det = t_obs + t_ver
        e_gated = b_step * (t_det + t_undo_sweep)
        b_peak = min(1.0, rollout_rate_per_min * t_det)
        t_sat = 1.0 / rollout_rate_per_min
        if t_det <= t_sat:
            e_ramp = 0.5 * rollout_rate_per_min * (t_det ** 2)
        else:
            e_ramp = 0.5 * rollout_rate_per_min * (t_sat ** 2) + 1.0 * (t_det - t_sat)
        e_wave = e_ramp + b_peak * t_undo_sweep
        sweep_rows.append(
            {
                "t_obs": t_obs,
                "t_verify": t_ver,
                "t_detect": t_det,
                "t_undo": t_undo_sweep,
                "b_peak_pct": b_peak * 100.0,
                "e_gated": e_gated,
                "e_wave": e_wave,
                "wave_over_gated": e_wave / e_gated,
            }
        )

    return {
        "b_step": b_step,
        "rollout_rate_per_min": rollout_rate_per_min,
        "class_rows": class_rows,
        "sweep_rows": sweep_rows,
    }


# ---------------------------------------------------------------------------
# Model 3: Asymmetric Cost Break-Even & Wald SPRT Drift Gating
# ---------------------------------------------------------------------------

def asymmetric_cost_breakeven(
    ratios: Tuple[Tuple[str, float], ...] = (
        ("告警分诊 / 路由", 1.0),
        ("单 Pod 重启 / 驱逐", 5.0),
        ("灰度切流 / 版本回滚", 10.0),
        ("无状态扩缩 / 缓存刷新", 20.0),
        ("有状态主从切换", 50.0),
        ("生产数据库 DDL / 全局 DNS", 100.0),
    ),
) -> List[Dict[str, object]]:
    """Minimum precision P_min = rho / (1 + rho) for positive expected net gain."""
    rows: List[Dict[str, object]] = []
    for name, rho in ratios:
        p_min = rho / (1.0 + rho)
        max_fp_rate = 1.0 - p_min
        rows.append(
            {
                "action": name,
                "rho": rho,
                "p_min_pct": p_min * 100.0,
                "max_fp_pct": max_fp_rate * 100.0,
            }
        )
    return rows


def sprt_drift_gate(
    p0: float = 0.96,
    p1: float = 0.88,
    alpha: float = 0.05,
    beta: float = 0.05,
    mc_trials: int = 2000,
    seed: int = 20261215,
) -> Dict[str, object]:
    """Wald SPRT for detecting precision regression from p0 to p1.

    Let q0 = 1 - p0 (baseline error rate), q1 = 1 - p1 (degraded error rate, q1 > q0).
    After n trials with k errors:
      Lambda_n = k * ln(q1/q0) + (n - k) * ln((1-q1)/(1-q0))
    Stop and REJECT H0 (halt/rollback upgrade) if Lambda_n >= B = ln((1-beta)/alpha).
    Stop and ACCEPT H0 (approve upgrade)       if Lambda_n <= A = ln(beta/(1-alpha)).
    """
    q0 = 1.0 - p0
    q1 = 1.0 - p1
    b_bound = math.log((1.0 - beta) / alpha)
    a_bound = math.log(beta / (1.0 - alpha))

    step_err = math.log(q1 / q0)
    step_ok = math.log((1.0 - q1) / (1.0 - q0))

    # Wald KL-divergence expectations for ASN (Average Sample Number)
    kl_h0 = q0 * step_err + (1.0 - q0) * step_ok  # negative
    kl_h1 = q1 * step_err + (1.0 - q1) * step_ok  # positive
    asn_h0_approx = (alpha * b_bound + (1.0 - alpha) * a_bound) / kl_h0
    asn_h1_approx = ((1.0 - beta) * b_bound + beta * a_bound) / kl_h1

    # One-sided fixed-sample normal approximation for H0: q=q0 vs H1: q=q1
    z_a = 1.6448536269514722
    z_b = 1.6448536269514722
    n_fixed = math.ceil(
        ((z_a * math.sqrt(q0 * (1.0 - q0)) + z_b * math.sqrt(q1 * (1.0 - q1))) / (q1 - q0)) ** 2
    )

    # Exact minimum errors k_halt(n) required to reject H0 at sample n
    halt_table: List[Dict[str, int]] = []
    for n in (5, 10, 20, 30, 50, 80, 100):
        # k * step_err + (n - k) * step_ok >= b_bound
        # k * (step_err - step_ok) >= b_bound - n * step_ok
        k_halt = math.ceil((b_bound - n * step_ok) / (step_err - step_ok))
        # k * (step_err - step_ok) <= a_bound - n * step_ok
        k_pass_raw = (a_bound - n * step_ok) / (step_err - step_ok)
        k_pass = math.floor(k_pass_raw) if k_pass_raw >= 0 else -1
        halt_table.append({"n": n, "k_halt": k_halt, "k_pass": k_pass})

    # Seeded Monte Carlo verification of SPRT operating characteristics
    rng = random.Random(seed)

    def _sim(true_q: float) -> Tuple[float, float]:
        rejects = 0
        total_n = 0
        for _ in range(mc_trials):
            llr = 0.0
            n = 0
            while True:
                n += 1
                if rng.random() < true_q:
                    llr += step_err
                else:
                    llr += step_ok
                if llr >= b_bound:
                    rejects += 1
                    total_n += n
                    break
                if llr <= a_bound:
                    total_n += n
                    break
        return rejects / mc_trials, total_n / mc_trials

    emp_alpha, emp_asn_h0 = _sim(q0)
    emp_power, emp_asn_h1 = _sim(q1)

    return {
        "p0": p0,
        "p1": p1,
        "q0": q0,
        "q1": q1,
        "alpha": alpha,
        "beta": beta,
        "a_bound": a_bound,
        "b_bound": b_bound,
        "step_err": step_err,
        "step_ok": step_ok,
        "asn_h0_wald": asn_h0_approx,
        "asn_h1_wald": asn_h1_approx,
        "n_fixed": n_fixed,
        "saving_h1_pct": (1.0 - asn_h1_approx / n_fixed) * 100.0,
        "emp_alpha": emp_alpha,
        "emp_power": emp_power,
        "emp_asn_h0": emp_asn_h0,
        "emp_asn_h1": emp_asn_h1,
        "halt_table": halt_table,
    }


# ---------------------------------------------------------------------------
# Model 4: Multi-Agent Storm, Control-Plane Amplification & Suppression
# ---------------------------------------------------------------------------

def multi_agent_storm(
    raw_alerts: int = 120,
    fault_groups: int = 4,
    reads_per_session: int = 15,
    retry_factor_overload: float = 2.5,
    writes_per_session: int = 2,
    target_services: int = 10,
    apf_seat_budget_qpm: int = 600,
) -> Dict[str, object]:
    """Quantify alert-storm read amplification, write collisions, and suppression.

    Without Singleflight:
      sessions = raw_alerts
      nominal_reads = raw_alerts * reads_per_session
      storm_reads   = nominal_reads * retry_factor_overload (timeout retries)
    With Singleflight coalescing by fault-domain key:
      sessions = fault_groups
      reads    = fault_groups * reads_per_session (no overload retries)
    Write conflict probability on a hot service with k concurrent agents
    choosing actions independently (e.g. scale-out vs evict/rollback, 50/50 split):
      P(conflict | k >= 2 on same service) = 1 - 2 / (2^k) = 1 - 2^(1-k)
    """
    nom_reads = raw_alerts * reads_per_session
    storm_reads = int(round(nom_reads * retry_factor_overload))
    sf_reads = fault_groups * reads_per_session
    read_reduction_pct = (1.0 - sf_reads / storm_reads) * 100.0

    # Expected agents per service during storm = raw_alerts / target_services
    k_per_svc = raw_alerts // target_services  # 12 agents per service
    conflict_rows: List[Dict[str, float]] = []
    for k in (1, 2, 3, 4, 6, 8, 12):
        p_conflict = 0.0 if k < 2 else (1.0 - (2.0 ** (1 - k)))
        conflict_rows.append({"k_agents": float(k), "p_conflict_pct": p_conflict * 100.0})

    return {
        "raw_alerts": raw_alerts,
        "fault_groups": fault_groups,
        "reads_per_session": reads_per_session,
        "retry_factor_overload": retry_factor_overload,
        "writes_per_session": writes_per_session,
        "target_services": target_services,
        "apf_seat_budget_qpm": apf_seat_budget_qpm,
        "nominal_reads_per_min": nom_reads,
        "storm_reads_per_min": storm_reads,
        "overload_ratio": storm_reads / apf_seat_budget_qpm,
        "singleflight_reads_per_min": sf_reads,
        "singleflight_utilization_pct": (sf_reads / apf_seat_budget_qpm) * 100.0,
        "read_reduction_pct": read_reduction_pct,
        "avg_agents_per_service": k_per_svc,
        "conflict_rows": conflict_rows,
    }


# ---------------------------------------------------------------------------
# Model 5: End-to-End 300-Node Microservice Cluster Alert-Storm Simulation
# ---------------------------------------------------------------------------

@dataclass
class SimResult:
    name: str
    active_sessions: int
    telemetry_qpm: int
    conflicting_write_pairs: float
    misaction_count: float
    peak_disrupted_nodes: float
    peak_disrupted_pct: float
    disrupted_node_minutes: float
    effective_mttr_min: float
    weighted_error_budget_min: float


def cluster_300_simulation(
    total_nodes: int = 300,
    num_services: int = 10,
    raw_alerts: int = 120,
    storm_window_min: float = 10.0,
    seed: int = 20261215,
    trials: int = 500,
) -> Dict[str, SimResult]:
    """Compare unguarded Agent loop vs guarded closed-loop control on a 300-node cluster.

    Incident premise (illustrative):
      Downstream DB connection-pool saturation triggers 120 correlated alerts across
      10 microservices (30 nodes/service) within 10 minutes.

    Scenario A (Unguarded L3/L4 Agent):
      - No Singleflight: 120 concurrent Agent runs spawn.
      - Telemetry burst: 120 * 15 * 2.5 = 4,500 QPM (>7.5x the 600 QPM APF/TSDB cap),
        causing stale/partial metrics and dropping action Precision from 0.85 to 0.72.
      - No Lease/Fencing: concurrent runs on the same service issue conflicting
        actions (e.g., pod restart vs scale-out/drain).
      - No Pre-Action cap or Verify+Undo: each misaction disrupts 10% of a service
        (3 nodes) for 12.0 min until manual on-call intervention; cumulative
        concurrent disruptions are bounded by total_nodes.
      - Control-plane saturation + human cleanup pushes effective MTTR to ~30.7 min.

    Scenario B (Guarded Closed-Loop Control System):
      - Singleflight coalesces 120 alerts into 3 fault-domain tickets (45 QPM, 7.5% of cap).
      - Lease + monotonic Fencing Token guarantees 0 conflicting write pairs.
      - Pre-Action OPA/Cedar policy caps each autonomous step to <= 10% of one service
        (3 nodes) and Global Change Rate Limiter caps concurrent cluster mutations
        to <= 6% (18 nodes).
      - Clean telemetry keeps Precision at 0.90; any misaction is caught by the
        (apply, verify, undo, fencing_token) contract in T_obs(1.0) + T_verify(1.5)
        = 2.5 min and rolled back in T_undo = 0.5 min (total 3.0 min exposure).
      - Clean diagnosis + bounded mitigation resolves the incident in ~11 min MTTR.
    """
    rng = random.Random(seed)
    nodes_per_svc = total_nodes // num_services  # 30

    # --- Scenario A Monte Carlo ---
    a_conflicts_sum = 0.0
    a_misactions_sum = 0.0
    a_peak_nodes_sum = 0.0
    a_node_min_sum = 0.0
    a_mttr_sum = 0.0

    for _ in range(trials):
        # Distribute 120 alerts across 10 services (concentrated on 6 impacted services)
        svc_counts = [0] * num_services
        for _a in range(raw_alerts):
            svc = rng.randrange(6) if rng.random() < 0.85 else rng.randrange(6, num_services)
            svc_counts[svc] += 1

        conflicts = 0
        misactions = 0
        disrupted_by_svc = [0] * num_services
        node_minutes = 0.0

        for s, cnt in enumerate(svc_counts):
            if cnt == 0:
                continue
            # Each session attempts 1 write; 50% choose restart/evict, 50% choose scale/config
            actions = [rng.randrange(2) for _ in range(cnt)]
            n0 = actions.count(0)
            n1 = cnt - n0
            # Conflicting pairs occurring within the same minute window (~10 buckets)
            conflicts += round((n0 * n1) / storm_window_min)
            # Under degraded telemetry, effective precision = 0.72
            for _act in range(cnt):
                if rng.random() > 0.72:
                    misactions += 1
                    hit = min(nodes_per_svc - disrupted_by_svc[s], 3)
                    disrupted_by_svc[s] += hit
                    # Without auto-undo, misaction persists 12.0 min until manual rollback
                    node_minutes += hit * 12.0

        peak_nodes = sum(disrupted_by_svc)
        # Base incident 18 min + cleanup overhead proportional to disrupted fleet fraction
        mttr = 18.0 + 38.0 * (peak_nodes / total_nodes)
        a_conflicts_sum += conflicts
        a_misactions_sum += misactions
        a_peak_nodes_sum += peak_nodes
        a_node_min_sum += node_minutes
        a_mttr_sum += mttr

    a_peak = a_peak_nodes_sum / trials
    a_node_min = a_node_min_sum / trials
    res_a = SimResult(
        name="无护栏 L3/L4 Agent",
        active_sessions=raw_alerts,
        telemetry_qpm=int(raw_alerts * 15 * 2.5),
        conflicting_write_pairs=a_conflicts_sum / trials,
        misaction_count=a_misactions_sum / trials,
        peak_disrupted_nodes=a_peak,
        peak_disrupted_pct=(a_peak / total_nodes) * 100.0,
        disrupted_node_minutes=a_node_min,
        effective_mttr_min=a_mttr_sum / trials,
        weighted_error_budget_min=a_node_min / total_nodes,
    )

    # --- Scenario B Monte Carlo ---
    b_misactions_sum = 0.0
    b_peak_nodes_sum = 0.0
    b_node_min_sum = 0.0
    b_mttr_sum = 0.0
    b_sessions = 3  # Singleflight coalesces 120 alerts into 3 fault-domain tickets

    for _ in range(trials):
        misactions = 0
        peak_nodes = 0
        node_minutes = 0.0
        for _ticket in range(b_sessions):
            # Clean telemetry precision = 0.90; each step capped at 3 nodes (10% of 1 service)
            if rng.random() > 0.90:
                misactions += 1
                peak_nodes += 3
                # Auto-verify + auto-undo exposure = 1.0 + 1.5 + 0.5 = 3.0 min
                node_minutes += 3 * 3.0
        peak_nodes = min(peak_nodes, 18)  # Global 6% change-rate cap
        # Base automated diagnosis + safe mitigation ~10.5 min + tiny rollback penalty
        mttr = 10.5 + 2.0 * misactions
        b_misactions_sum += misactions
        b_peak_nodes_sum += peak_nodes
        b_node_min_sum += node_minutes
        b_mttr_sum += mttr

    b_peak = b_peak_nodes_sum / trials
    b_node_min = b_node_min_sum / trials
    res_b = SimResult(
        name="分级护栏 + Singleflight + 自动回滚",
        active_sessions=b_sessions,
        telemetry_qpm=b_sessions * 15,
        conflicting_write_pairs=0.0,
        misaction_count=b_misactions_sum / trials,
        peak_disrupted_nodes=b_peak,
        peak_disrupted_pct=(b_peak / total_nodes) * 100.0,
        disrupted_node_minutes=b_node_min,
        effective_mttr_min=b_mttr_sum / trials,
        weighted_error_budget_min=b_node_min / total_nodes,
    )

    return {"unguarded": res_a, "guarded": res_b}


# ---------------------------------------------------------------------------
# Self-Test & Reporting
# ---------------------------------------------------------------------------

def selftest() -> None:
    m1 = risk_budget_autonomy()
    assert abs(m1["monthly_budget_min"] - 21.6) < 1e-9
    assert abs(m1["l_max_min"] - 2.16) < 1e-9
    rows1 = {r["precision"]: r for r in m1["rows"]}
    assert abs(rows1[0.70]["b_max_pct"] - 1.0) < 1e-9 and int(rows1[0.70]["max_nodes"]) == 3
    assert abs(rows1[0.90]["b_max_pct"] - 3.0) < 1e-9 and int(rows1[0.90]["max_nodes"]) == 9
    assert abs(rows1[0.95]["b_max_pct"] - 6.0) < 1e-9 and int(rows1[0.95]["max_nodes"]) == 18
    assert abs(rows1[0.99]["b_max_pct"] - 30.0) < 1e-9 and int(rows1[0.99]["max_nodes"]) == 90

    m2 = rollback_delay_amplification()
    c_rows = {r["key"]: r for r in m2["class_rows"]}
    assert abs(c_rows["idempotent_toggle"]["e_gated"] - 0.175) < 1e-9
    assert abs(c_rows["manual_oncall"]["e_gated"] - 1.4) < 1e-9
    assert c_rows["manual_oncall"]["e_wave"] > c_rows["idempotent_toggle"]["e_wave"] * 10.0

    m3_be = {r["rho"]: r["p_min_pct"] for r in asymmetric_cost_breakeven()}
    assert abs(m3_be[1.0] - 50.0) < 1e-9
    assert abs(m3_be[10.0] - (1000.0 / 11.0)) < 1e-9
    assert abs(m3_be[100.0] - (10000.0 / 101.0)) < 1e-9

    m3_sprt = sprt_drift_gate()
    assert m3_sprt["asn_h1_wald"] < m3_sprt["n_fixed"] * 0.5
    assert m3_sprt["emp_alpha"] <= 0.06
    assert m3_sprt["emp_power"] >= 0.94

    m4 = multi_agent_storm()
    assert m4["storm_reads_per_min"] == 4500
    assert m4["singleflight_reads_per_min"] == 60
    assert m4["read_reduction_pct"] > 98.0

    m5 = cluster_300_simulation()
    a, b = m5["unguarded"], m5["guarded"]
    assert a.telemetry_qpm == 4500 and b.telemetry_qpm == 45
    assert a.conflicting_write_pairs >= 40.0 and b.conflicting_write_pairs == 0.0
    assert b.weighted_error_budget_min < a.weighted_error_budget_min * 0.01
    assert b.effective_mttr_min < a.effective_mttr_min * 0.4

    print("SELFTEST PASS: all 5 models verified.")


def main() -> None:
    if "--selftest" in sys.argv:
        selftest()
        return
    if "--json" in sys.argv:
        m5 = cluster_300_simulation()
        payload = {
            "chapter": "SRE-29",
            "models": {
                "risk_budget_autonomy": risk_budget_autonomy(),
                "rollback_delay_amplification": rollback_delay_amplification(),
                "asymmetric_cost_breakeven": asymmetric_cost_breakeven(),
                "sprt_drift_gate": sprt_drift_gate(),
                "multi_agent_storm": multi_agent_storm(),
                "cluster_300_simulation": {
                    k: dataclasses.asdict(v) for k, v in m5.items()
                },
            },
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    print("=== Model 1: Risk Budget & Autonomy Radius Upper Bound ===")
    m1 = risk_budget_autonomy()
    print(
        f"SLO={m1['slo']*100:.2f}%, monthly_budget={m1['monthly_budget_min']:.2f} min, "
        f"L_max(10%)={m1['l_max_min']:.2f} min, lambda={m1['lam']:.0f}/mo, C_FP={m1['c_fp_full_min']:.1f} min"
    )
    print(f"{'Prec':>6} {'FP/mo':>6} {'E[L]@100%':>10} {'E[L]@25%':>10} {'B_max%':>8} {'MaxNodes(300)':>14}")
    for r in m1["rows"]:
        print(
            f"{r['precision']*100:5.1f}% {r['fp_per_month']:6.1f} "
            f"{r['e_loss_full_min']:9.2f}m {r['e_loss_25pct_min']:9.2f}m "
            f"{r['b_max_pct']:7.2f}% {int(r['max_nodes']):14d}"
        )

    print("\n=== Model 2: Reversibility & Rollback-Delay Amplification ===")
    m2 = rollback_delay_amplification()
    print(f"{'Class':<24} {'T_exp':>6} {'E_gated':>8} {'B_peak':>7} {'E_wave':>8} {'Wave/Base':>10}")
    for r in m2["class_rows"]:
        print(
            f"{r['key']:<24} {r['t_expose']:5.1f}m {r['e_gated']:8.3f} "
            f"{r['b_peak_pct']:6.1f}% {r['e_wave']:8.3f} {r['amp_vs_base_gated']:9.2f}x"
        )
    print("\nDelay sweep (T_undo=2.0m, b_step=5%, r=5%/min):")
    print(f"{'T_obs':>6} {'T_ver':>6} {'T_det':>6} {'B_peak':>7} {'E_gated':>8} {'E_wave':>8} {'Wave/Gate':>10}")
    for r in m2["sweep_rows"]:
        print(
            f"{r['t_obs']:5.1f}m {r['t_verify']:5.1f}m {r['t_detect']:5.1f}m "
            f"{r['b_peak_pct']:6.1f}% {r['e_gated']:8.3f} {r['e_wave']:8.3f} {r['wave_over_gated']:9.2f}x"
        )

    print("\n=== Model 3a: Asymmetric Cost Break-Even Precision ===")
    for r in asymmetric_cost_breakeven():
        print(f"{r['action']:<24} rho={r['rho']:5.1f}  P_min={r['p_min_pct']:6.2f}%  max_FP={r['max_fp_pct']:5.2f}%")

    print("\n=== Model 3b: Wald SPRT Drift Gating (p0=96% -> p1=88%, alpha=beta=0.05) ===")
    sp = sprt_drift_gate()
    print(
        f"Bounds: A={sp['a_bound']:.3f}, B={sp['b_bound']:.3f} | "
        f"step_err=+{sp['step_err']:.3f}, step_ok={sp['step_ok']:.3f}"
    )
    print(
        f"Wald ASN(H0)={sp['asn_h0_wald']:.1f} (MC={sp['emp_asn_h0']:.1f}, emp_alpha={sp['emp_alpha']:.3f}) | "
        f"Wald ASN(H1)={sp['asn_h1_wald']:.1f} (MC={sp['emp_asn_h1']:.1f}, emp_power={sp['emp_power']:.3f}) | "
        f"Fixed-N={sp['n_fixed']} (H1 saving={sp['saving_h1_pct']:.1f}%)"
    )
    print("Stopping thresholds by sample n:")
    for row in sp["halt_table"]:
        kp = str(row["k_pass"]) if row["k_pass"] >= 0 else "N/A"
        print(f"  n={row['n']:3d}: halt if errors >= {row['k_halt']:2d}, pass if errors <= {kp}")

    print("\n=== Model 4: Multi-Agent Alert Storm & Suppression ===")
    m4 = multi_agent_storm()
    print(
        f"Raw alerts={m4['raw_alerts']}, nominal={m4['nominal_reads_per_min']} QPM, "
        f"storm(2.5x retry)={m4['storm_reads_per_min']} QPM ({m4['overload_ratio']:.2f}x of {m4['apf_seat_budget_qpm']} QPM cap)"
    )
    print(
        f"Singleflight({m4['fault_groups']} groups)={m4['singleflight_reads_per_min']} QPM "
        f"({m4['singleflight_utilization_pct']:.1f}% of cap, -{m4['read_reduction_pct']:.2f}%)"
    )
    print("Conflict probability vs concurrent agents k on same service:")
    for r in m4["conflict_rows"]:
        print(f"  k={int(r['k_agents']):2d}: P(conflict)={r['p_conflict_pct']:6.2f}%")

    print("\n=== Model 5: 300-Node Cluster Alert-Storm Simulation (500 trials) ===")
    m5 = cluster_300_simulation()
    for key in ("unguarded", "guarded"):
        r = m5[key]
        print(
            f"[{r.name}] sessions={r.active_sessions}, qpm={r.telemetry_qpm}, "
            f"conflicts={r.conflicting_write_pairs:.1f}, misactions={r.misaction_count:.2f}, "
            f"peak_nodes={r.peak_disrupted_nodes:.1f} ({r.peak_disrupted_pct:.2f}%), "
            f"node_min={r.disrupted_node_minutes:.1f}, "
            f"weighted_eb={r.weighted_error_budget_min:.3f}m, MTTR={r.effective_mttr_min:.1f}m"
        )


if __name__ == "__main__":
    main()
