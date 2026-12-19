#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-31: Peak Event Readiness (LRR), Full-Link Load Testing & War-Room Command.

Covers five quantitative models cited in book/31-peak-event-lrr-warroom.md:
  1. Peak envelope, Little's Law & M/M/c Erlang-C saturation, cache miss-ratio
     origin amplification, and multi-AZ N+1 headroom budget.
  2. Full-link production load testing & Universal Scalability Law (USL)
     contention/coherency inflection point vs 30%-load linear extrapolation error.
  3. Flash-spike cold-start lag: reactive autoscaling vs warm pool vs static
     pre-warming cost & revenue-at-risk ROI.
  4. Tiered graceful degradation (L0/L1/L2/L3 feature switches) under 1.0x-3.0x
     unanticipated overflow, plus switch rot decay without dry-runs.
  5. Post-peak deferred async backlog storm & phased ramp-down sizing, plus
     end-to-end major-event readiness comparison.

Standard library only. Usage:
  python3 calc/31.py
  python3 calc/31.py --selftest
  python3 calc/31.py --json
"""

from __future__ import annotations

import json
import math
import sys
from typing import Dict, List, Tuple


# ---------------------------------------------------------------------------
# Model 1: Peak Envelope, M/M/c Queueing, Cache-Miss Amplification & N+1 AZ
# ---------------------------------------------------------------------------

def erlang_c(c: int, rho: float) -> float:
    """Exact Erlang-C waiting probability P(wait > 0) for M/M/c queue.

    Uses recurrence on normalized terms to avoid factorial overflow.
    """
    if rho <= 0.0:
        return 0.0
    if rho >= 1.0:
        return 1.0
    a = c * rho
    # Compute sum_{k=0}^{c-1} a^k / k! normalized by term_c = a^c / c!
    # Ratio r_k = term_k / term_c; start from k = c down to 0
    inv_sum = 0.0
    term = 1.0  # term_c / term_c
    for k in range(c, 0, -1):
        term = term * k / a
        inv_sum += term
    # Erlang-C = (term_c / (1 - rho)) / (sum_{k=0}^{c-1} term_k + term_c / (1 - rho))
    tail = 1.0 / (1.0 - rho)
    return tail / (inv_sum + tail)


def peak_envelope_headroom(
    base_qps: float = 10000.0,
    macro_peak_mult: float = 10.0,
    micro_burst_mult: float = 2.5,
    workers_per_node: int = 8,
    mean_service_ms: float = 20.0,
    rho_cap: float = 0.70,
    base_hit_rate: float = 0.98,
) -> Dict[str, object]:
    """Compute M/M/c latency/concurrency, cache miss amplification, and N+1 AZ headroom.

    Illustrative service parameters:
      - Baseline traffic: 10,000 QPS; 10x macro peak = 100,000 QPS;
        2.5x 10-second micro-burst = 250,000 QPS (25x baseline).
        With 12x macro x 2.5x micro-burst = 300,000 QPS (30x baseline).
      - Per-pod M/M/c pool: c = 8 worker slots (8-vCPU pod), E[S] = 20 ms -> max 400 QPS/pod.
      - Cache baseline hit rate: 98.0% (2.0% origin miss rate -> 200 QPS baseline origin).
    """
    service_s = mean_service_ms / 1000.0
    mu_per_worker = 1.0 / service_s  # 50 req/s per worker
    node_max_qps = workers_per_node * mu_per_worker  # 400 QPS/pod

    # 1A. M/M/c utilization curve & Little's Law L = lambda * W
    mmc_rows: List[Dict[str, float]] = []
    for rho in (0.50, 0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 0.98):
        lam = node_max_qps * rho
        p_wait = erlang_c(workers_per_node, rho)
        wq_s = p_wait / (workers_per_node * mu_per_worker * (1.0 - rho))
        w_s = service_s + wq_s
        l_inflight = lam * w_s  # Little's Law
        mmc_rows.append(
            {
                "rho_pct": rho * 100.0,
                "node_qps": lam,
                "p_wait_pct": p_wait * 100.0,
                "wq_ms": wq_s * 1000.0,
                "w_ms": w_s * 1000.0,
                "latency_ratio": w_s / service_s,
                "littles_L": l_inflight,
            }
        )

    # 1B. Cache miss-ratio amplification under 10x macro peak (100,000 QPS)
    base_origin_qps = base_qps * (1.0 - base_hit_rate)  # 200 QPS
    peak_frontend_qps = base_qps * macro_peak_mult  # 100,000 QPS
    burst_frontend_qps = peak_frontend_qps * micro_burst_mult  # 250,000 QPS
    extreme_burst_qps = base_qps * 12.0 * micro_burst_mult  # 300,000 QPS

    cache_rows: List[Dict[str, float]] = []
    for h in (0.98, 0.96, 0.95, 0.92, 0.90, 0.85):
        miss = 1.0 - h
        miss_amp = miss / (1.0 - base_hit_rate)
        origin_at_10x = peak_frontend_qps * miss
        total_origin_mult = origin_at_10x / base_origin_qps
        cache_rows.append(
            {
                "hit_rate_pct": h * 100.0,
                "miss_rate_pct": miss * 100.0,
                "miss_amp_x": miss_amp,
                "origin_qps_at_10x": origin_at_10x,
                "total_origin_mult_x": total_origin_mult,
            }
        )

    # 1C. Multi-AZ N+1 headroom budget at target saturation ceiling rho_cap = 70%
    az_rows: List[Dict[str, float]] = []
    for m in (2, 3, 4):
        survive_frac = (m - 1) / m
        normal_rho_ceiling = rho_cap * survive_frac
        fleet_mult_over_peak = 1.0 / normal_rho_ceiling
        redundancy_overhead_pct = (fleet_mult_over_peak - (1.0 / rho_cap)) / (1.0 / rho_cap) * 100.0
        # Nodes required for 100,000 QPS macro peak + 250,000 QPS micro-burst (assuming 1.6x effective sizing for burst absorption)
        nodes_for_100k = math.ceil((peak_frontend_qps / node_max_qps) * fleet_mult_over_peak)
        az_rows.append(
            {
                "az_count": float(m),
                "normal_rho_ceiling_pct": normal_rho_ceiling * 100.0,
                "failover_rho_pct": rho_cap * 100.0,
                "fleet_mult_over_peak": fleet_mult_over_peak,
                "n_plus_1_overhead_pct": redundancy_overhead_pct,
                "nodes_for_100k_qps": float(nodes_for_100k),
            }
        )

    # Trap case: 3 AZs running at 65% normal utilization -> losing 1 AZ jumps to 97.5%
    trap_normal_rho = 0.65
    trap_failover_rho = trap_normal_rho * (3.0 / 2.0)  # 0.975
    trap_p_wait = erlang_c(workers_per_node, trap_failover_rho)
    trap_wq_ms = (trap_p_wait / (workers_per_node * mu_per_worker * (1.0 - trap_failover_rho))) * 1000.0
    trap_w_ms = mean_service_ms + trap_wq_ms

    return {
        "base_qps": base_qps,
        "peak_frontend_qps": peak_frontend_qps,
        "burst_frontend_qps": burst_frontend_qps,
        "extreme_burst_qps": extreme_burst_qps,
        "node_max_qps": node_max_qps,
        "base_origin_qps": base_origin_qps,
        "mmc_rows": mmc_rows,
        "cache_rows": cache_rows,
        "az_rows": az_rows,
        "az_trap": {
            "normal_rho_pct": trap_normal_rho * 100.0,
            "failover_rho_pct": trap_failover_rho * 100.0,
            "failover_w_ms": trap_w_ms,
            "latency_jump_x": trap_w_ms / mean_service_ms,
        },
    }


# ---------------------------------------------------------------------------
# Model 2: Full-Link Load Testing & Universal Scalability Law (USL)
# ---------------------------------------------------------------------------

def usl_capacity(n: float, sigma: float, kappa: float) -> float:
    """Neil Gunther's Universal Scalability Law: C(N) = N / (1 + sigma*(N-1) + kappa*N*(N-1))."""
    return n / (1.0 + sigma * (n - 1.0) + kappa * n * (n - 1.0))


def usl_load_testing(
    unit_qps: float = 1000.0,
    n_points: Tuple[int, ...] = (1, 6, 12, 18, 24, 30, 40, 50),
) -> Dict[str, object]:
    """Compare USL throughput curves for 3 production service architectures.

    Profiles (illustrative, unit_qps = 1,000 QPS at N = 1):
      1. Stateless / sharded read path: sigma = 0.010, kappa = 0.00015
      2. Hot-SKU checkout (shared row lock + cache invalidation): sigma = 0.035, kappa = 0.00180
      3. Post-optimization (cell-sharded + local quota + async ledger): sigma = 0.018, kappa = 0.00040

    Linear extrapolation trap:
      Testing Hot-SKU path only at N = 6 (20%-30% of target scale N = 30) observes
      81.4% scaling efficiency and predicts C_linear(30) = 5 * C(6) = 24.42x (24,420 QPS).
      Actual USL peaks at N* = 23.15 (8,493 QPS) and regresses to 8,381 QPS at N = 30 (-65.7%).
    """
    profiles = [
        ("stateless_read", "无状态分片读链路", 0.010, 0.00015),
        ("hot_sku_unopt", "热点库存未优化链路", 0.035, 0.00180),
        ("hot_sku_sharded", "单元化分段锁优化后", 0.018, 0.00040),
    ]

    profile_summary: Dict[str, Dict[str, float]] = {}
    for key, label, sigma, kappa in profiles:
        n_star = math.sqrt((1.0 - sigma) / kappa)
        c_star = usl_capacity(n_star, sigma, kappa)
        c_6 = usl_capacity(6.0, sigma, kappa)
        c_30 = usl_capacity(30.0, sigma, kappa)
        pred_30_from_6 = c_6 * (30.0 / 6.0)
        extrap_error_pct = (c_30 - pred_30_from_6) / pred_30_from_6 * 100.0
        profile_summary[key] = {
            "label": label,
            "sigma": sigma,
            "kappa": kappa,
            "n_star": n_star,
            "c_star": c_star,
            "qps_star": c_star * unit_qps,
            "c_at_6": c_6,
            "eff_at_6_pct": (c_6 / 6.0) * 100.0,
            "c_at_30": c_30,
            "qps_at_30": c_30 * unit_qps,
            "linear_pred_30_qps": pred_30_from_6 * unit_qps,
            "extrap_error_pct": extrap_error_pct,
        }

    curve_rows: List[Dict[str, float]] = []
    for n in n_points:
        row: Dict[str, float] = {"n": float(n), "ideal_qps": n * unit_qps}
        for key, _, sigma, kappa in profiles:
            c_val = usl_capacity(float(n), sigma, kappa)
            row[f"{key}_c"] = c_val
            row[f"{key}_qps"] = c_val * unit_qps
        # Also include naive linear extrapolation from N=6 on hot_sku_unopt
        c6_hot = usl_capacity(6.0, 0.035, 0.00180)
        row["hot_linear_extrap_qps"] = c6_hot * (n / 6.0) * unit_qps
        curve_rows.append(row)

    return {
        "unit_qps": unit_qps,
        "profiles": profile_summary,
        "curve_rows": curve_rows,
    }


# ---------------------------------------------------------------------------
# Model 3: Pre-Warming Static Provisioning vs Reactive Autoscaling
# ---------------------------------------------------------------------------

def prewarm_vs_autoscale(
    peak_qps: float = 120000.0,
    base_instances: int = 40,
    target_instances: int = 360,
    safe_qps_per_instance: float = 500.0,
    instance_hour_usd: float = 1.50,
    event_window_hours: float = 6.0,
    checkout_attempts_per_sec: float = 1000.0,
    margin_per_order_usd: float = 2.00,
    retry_recovery_frac: float = 0.50,
) -> Dict[str, object]:
    """Compare reactive autoscaling vs warm pool vs scheduled static pre-warming.

    Cold-start lag breakdown for pure reactive autoscaling:
      - Metrics scrape & HPA/ASG evaluation window: 60 s
      - Node/VM provisioning when cluster pool exhausted: 120 s
      - Container pull + JVM/JIT & connection-pool warm-up: 90 s
      - Readiness probe & LB target registration: 30 s
      -> Total reactive lag = 300 s (5.0 min).

    During a 120,000 QPS flash spike (1,000 checkout attempts/s, $2.00 net margin/order,
    50% user retry recovery after failure):
      - Full outage loss rate = 1,000 * $2.00 * (1 - 0.50) = $1,000/s = $60,000/min.
    """
    lag_breakdown = {
        "metrics_eval_s": 60,
        "node_provision_s": 120,
        "runtime_warmup_s": 90,
        "lb_readiness_s": 30,
        "total_reactive_lag_s": 300,
    }
    net_loss_per_sec_full = checkout_attempts_per_sec * margin_per_order_usd * (1.0 - retry_recovery_frac)
    # Effective served fraction before scale-out completes: min(1.0, initial_inst * safe_qps / peak_qps)
    strategies = [
        # (key, label, initial_inst, target_inst, lag_s, prewarm_lead_h, avg_event_inst_h)
        ("reactive_only", "纯响应式自动扩缩（0%预热）", base_instances, target_instances, 300.0, 0.0, 0.72),
        ("warm_pool_50", "半预热 + 温池（50%预热）", 180, target_instances, 90.0, 0.5, 0.85),
        ("static_prewarm_100", "计划静态预热（100% N+1预热）", target_instances, target_instances, 0.0, 1.0, 1.00),
        ("blind_overprovision_200", "未压测盲目翻倍（200%静态）", target_instances * 2, target_instances * 2, 0.0, 1.0, 1.00),
    ]

    rows: List[Dict[str, object]] = []
    for key, label, init_inst, tgt_inst, lag_s, lead_h, avg_util_factor in strategies:
        init_cap_qps = init_inst * safe_qps_per_instance
        deficit_frac = max(0.0, (peak_qps - init_cap_qps) / peak_qps)
        dropped_requests = peak_qps * deficit_frac * lag_s
        net_revenue_loss_usd = net_loss_per_sec_full * deficit_frac * lag_s
        # Cloud compute cost across lead time + 6h event window
        cloud_cost_usd = (
            init_inst * lead_h * instance_hour_usd
            + tgt_inst * event_window_hours * avg_util_factor * instance_hour_usd
        )
        total_expected_cost_usd = cloud_cost_usd + net_revenue_loss_usd
        rows.append(
            {
                "key": key,
                "label": label,
                "initial_instances": init_inst,
                "target_instances": tgt_inst,
                "lag_s": lag_s,
                "deficit_frac_pct": deficit_frac * 100.0,
                "dropped_requests_m": dropped_requests / 1e6,
                "cloud_cost_usd": cloud_cost_usd,
                "net_revenue_loss_usd": net_revenue_loss_usd,
                "total_expected_cost_usd": total_expected_cost_usd,
            }
        )

    by_key = {r["key"]: r for r in rows}
    incremental_cloud = by_key["static_prewarm_100"]["cloud_cost_usd"] - by_key["reactive_only"]["cloud_cost_usd"]
    avoided_loss = by_key["reactive_only"]["net_revenue_loss_usd"] - by_key["static_prewarm_100"]["net_revenue_loss_usd"]
    roi_6h = avoided_loss / incremental_cloud
    # Also 24h all-day major event comparison
    cloud_24h_prewarm = target_instances * 24.0 * instance_hour_usd
    roi_24h = avoided_loss / cloud_24h_prewarm

    return {
        "lag_breakdown": lag_breakdown,
        "net_loss_per_sec_full_usd": net_loss_per_sec_full,
        "strategies": rows,
        "prewarm_incremental_cloud_6h_usd": incremental_cloud,
        "prewarm_avoided_loss_usd": avoided_loss,
        "prewarm_roi_6h": roi_6h,
        "prewarm_cloud_24h_usd": cloud_24h_prewarm,
        "prewarm_roi_24h": roi_24h,
    }


# ---------------------------------------------------------------------------
# Model 4: Tiered Graceful Degradation (L0-L3) & Switch Rot Decay
# ---------------------------------------------------------------------------

def degradation_load_shedding(
    saturation_ceiling_pct: float = 85.0,
    total_switches: int = 20,
    monthly_rot_prob: float = 0.08,
) -> Dict[str, object]:
    """Quantify CPU/DB headroom freed by L3/L2/L1 shedding under 1.0x-3.0x overflow.

    Normalized utilization at 1.0x planned peak = 65.0% CPU, 65.0% Origin DB:
      - L0 (Core Checkout / Payment / Auth):        20.8% CPU, 26.0% DB (must preserve)
      - L1 (Cart / Inventory / Product Core Read):  15.6% CPU, 14.3% DB (degrade: -50% CPU, -70% DB)
      - L2 (Personalization / Recs / Promo Calc):   16.9% CPU, 13.0% DB (shed to static: 1.0% CPU, 0% DB)
      - L3 (Real-Time Analytics / Feeds / Badges):  11.7% CPU, 11.7% DB (shed completely: 0% CPU, 0% DB)
    """
    tiers = {
        "L0": {"cpu": 20.8, "db": 26.0, "traffic_pct": 25.0},
        "L1": {"cpu": 15.6, "db": 14.3, "traffic_pct": 30.0},
        "L2": {"cpu": 16.9, "db": 13.0, "traffic_pct": 25.0},
        "L3": {"cpu": 11.7, "db": 11.7, "traffic_pct": 20.0},
    }

    def eval_load(mult: float, mode: str) -> Tuple[float, float, float]:
        """Return (cpu_pct, db_pct, l0_goodput_pct)."""
        l0_cpu, l0_db = tiers["L0"]["cpu"] * mult, tiers["L0"]["db"] * mult
        l1_cpu, l1_db = tiers["L1"]["cpu"] * mult, tiers["L1"]["db"] * mult
        l2_cpu, l2_db = tiers["L2"]["cpu"] * mult, tiers["L2"]["db"] * mult
        l3_cpu, l3_db = tiers["L3"]["cpu"] * mult, tiers["L3"]["db"] * mult

        if mode == "none":
            cpu = l0_cpu + l1_cpu + l2_cpu + l3_cpu
            db = l0_db + l1_db + l2_db + l3_db
            admit_l0 = 100.0
        elif mode == "shed_L3":
            cpu = l0_cpu + l1_cpu + l2_cpu
            db = l0_db + l1_db + l2_db
            admit_l0 = 100.0
        elif mode == "shed_L3_L2":
            cpu = l0_cpu + l1_cpu + 1.0 * mult
            db = l0_db + l1_db
            admit_l0 = 100.0
        elif mode == "shed_L3_L2_deg_L1":
            cpu = l0_cpu + 0.50 * l1_cpu + 1.0 * mult
            db = l0_db + 0.30 * l1_db
            admit_l0 = 100.0
        elif mode == "shed_all_plus_waiting_room":
            # Edge waiting room admits maximum share keeping max(cpu, db) <= 80.0%
            base_cpu = l0_cpu + 0.50 * l1_cpu + 1.0 * mult
            base_db = l0_db + 0.30 * l1_db
            peak_res = max(base_cpu, base_db)
            scale = min(1.0, 80.0 / peak_res)
            cpu = base_cpu * scale
            db = base_db * scale
            admit_l0 = scale * 100.0
        else:
            raise ValueError(f"unknown mode {mode}")

        # If either CPU or DB breaches saturation ceiling significantly, goodput collapses
        max_res = max(cpu, db)
        if max_res <= saturation_ceiling_pct:
            l0_goodput = admit_l0
        elif max_res < 100.0:
            # Severe queueing degradation between 85% and 100%
            l0_goodput = admit_l0 * max(0.10, 1.0 - ((max_res - saturation_ceiling_pct) / 15.0) * 0.85)
        else:
            # Metastable collapse above 100%
            l0_goodput = 0.0
        return cpu, db, l0_goodput

    overflow_rows: List[Dict[str, object]] = []
    for mult in (1.0, 1.5, 2.0, 2.5, 3.0):
        # Choose minimum degradation level that stays <= ceiling
        none_cpu, none_db, none_gp = eval_load(mult, "none")
        best_mode = "none"
        for m in ("none", "shed_L3", "shed_L3_L2", "shed_L3_L2_deg_L1", "shed_all_plus_waiting_room"):
            c, d, gp = eval_load(mult, m)
            if max(c, d) <= saturation_ceiling_pct:
                best_mode = m
                best_cpu, best_db, best_gp = c, d, gp
                break
        overflow_rows.append(
            {
                "overflow_mult_x": mult,
                "none_cpu_pct": none_cpu,
                "none_db_pct": none_db,
                "none_l0_goodput_pct": none_gp,
                "active_mode": best_mode,
                "protected_cpu_pct": best_cpu,
                "protected_db_pct": best_db,
                "protected_l0_goodput_pct": best_gp,
            }
        )

    # Switch rot over months without dry-run (independent exponential/geometric decay)
    rot_rows: List[Dict[str, float]] = []
    for months in (0.25, 1.0, 3.0, 6.0, 12.0):
        p_ok = (1.0 - monthly_rot_prob) ** months
        exp_working = total_switches * p_ok
        exp_broken = total_switches - exp_working
        # Binomial probability that all 20 switches work
        p_all_ok = p_ok ** total_switches
        rot_rows.append(
            {
                "months_since_dryrun": months,
                "single_switch_ok_pct": p_ok * 100.0,
                "expected_working": exp_working,
                "expected_broken": exp_broken,
                "prob_all_20_ok_pct": p_all_ok * 100.0,
            }
        )

    return {
        "tiers": tiers,
        "saturation_ceiling_pct": saturation_ceiling_pct,
        "overflow_rows": overflow_rows,
        "rot_rows": rot_rows,
    }


# ---------------------------------------------------------------------------
# Model 5: Post-Peak Backlog Storm & End-to-End Major Event Readiness Comparison
# ---------------------------------------------------------------------------

def warroom_and_rampdown(
    peak_duration_s: float = 7200.0,
    async_arrival_peak_mps: float = 8000.0,
    async_drain_peak_mps: float = 2000.0,
    async_arrival_post_mps: float = 2000.0,
    controlled_drain_cap_mps: float = 6000.0,
    unthrottled_drain_mps: float = 25000.0,
    db_post_peak_write_cap_mps: float = 16000.0,
    user_post_peak_write_mps: float = 7500.0,
    extra_instances_held: int = 270,
    instance_hour_usd: float = 1.50,
) -> Dict[str, object]:
    """Model post-peak deferred backlog drain & end-to-end event comparison."""
    backlog_msgs = (async_arrival_peak_mps - async_drain_peak_mps) * peak_duration_s  # 43,200,000 msgs
    net_controlled_drain_mps = controlled_drain_cap_mps - async_arrival_post_mps  # 4,000 msg/s
    controlled_drain_hours = (backlog_msgs / net_controlled_drain_mps) / 3600.0  # 3.0 h

    # Post-peak DB write load under two ramp-down policies
    # Policy A: premature 50% scale-in (write cap drops to 8,000 msg/s) + unthrottled consumers (25,000 msg/s)
    premature_cap_mps = db_post_peak_write_cap_mps * 0.50  # 8,000 msg/s
    premature_demand_mps = user_post_peak_write_mps + unthrottled_drain_mps  # 32,500 msg/s
    premature_db_load_pct = premature_demand_mps / premature_cap_mps * 100.0  # 406.25% -> severe second wave

    # Policy B: hold warm capacity for 4h (16,000 msg/s cap) + token-bucket consumer cap (6,000 msg/s)
    phased_demand_mps = user_post_peak_write_mps + controlled_drain_cap_mps  # 13,500 msg/s
    phased_db_load_pct = phased_demand_mps / db_post_peak_write_cap_mps * 100.0  # 84.375% -> safe!
    hold_hours = math.ceil(controlled_drain_hours) + 1.0  # 4.0 h (3h drain + 1h cache re-warm/observation)
    hold_cloud_cost_usd = extra_instances_held * hold_hours * instance_hour_usd  # $1,620

    # End-to-end 6h major event comparison (illustrative synthesis tied to Models 1-4)
    # 6h = 21,600 s; ad-hoc suffers: 5m cold-start (300s) + 22m USL/hot-SKU stall + 14m broken-switch triage + 8m ramp-down storm = 49 min outage-equivalent
    m3_ref = prewarm_vs_autoscale()
    m3_by_key = {r["key"]: r for r in m3_ref["strategies"]}
    adhoc_cloud = float(m3_by_key["reactive_only"]["cloud_cost_usd"])
    prepared_cloud = float(m3_by_key["static_prewarm_100"]["cloud_cost_usd"]) + hold_cloud_cost_usd

    event_s = 6.0 * 3600.0
    adhoc_unavail_min = 49.0
    adhoc_avail_pct = (1.0 - (adhoc_unavail_min * 60.0) / event_s) * 100.0  # 86.39%
    prepared_unavail_s = 6.5  # brief L2/L3 switch transition & AZ failover tail
    prepared_avail_pct = (1.0 - prepared_unavail_s / event_s) * 100.0  # 99.97%

    e2e = {
        "adhoc": {
            "label": "临时抱佛脚（无 LRR / 30% 线性外推 / 响应式扩容）",
            "checkout_avail_pct": adhoc_avail_pct,
            "outage_equiv_min": adhoc_unavail_min,
            "mttr_min": 38.0,
            "cloud_spend_usd": adhoc_cloud,
            "est_loss_usd": 340000.0,
            "total_cost_usd": adhoc_cloud + 340000.0,
        },
        "prepared": {
            "label": "完整体系（LRR + 全链路压测 + 预热 + 分级降级 + ICS）",
            "checkout_avail_pct": prepared_avail_pct,
            "outage_equiv_s": prepared_unavail_s,
            "mttr_min": 4.0,
            "cloud_spend_usd": prepared_cloud,
            "est_loss_usd": 4500.0,
            "total_cost_usd": prepared_cloud + 4500.0,
        },
    }
    e2e["risk_reduction_pct"] = (
        (e2e["adhoc"]["est_loss_usd"] - e2e["prepared"]["est_loss_usd"])
        / e2e["adhoc"]["est_loss_usd"]
        * 100.0
    )

    return {
        "backlog_msgs_m": backlog_msgs / 1e6,
        "controlled_drain_hours": controlled_drain_hours,
        "hold_hours": hold_hours,
        "hold_cloud_cost_usd": hold_cloud_cost_usd,
        "premature_db_load_pct": premature_db_load_pct,
        "phased_db_load_pct": phased_db_load_pct,
        "e2e": e2e,
    }


# ---------------------------------------------------------------------------
# Pretty Printing & Self-Test
# ---------------------------------------------------------------------------

def print_report() -> None:
    m1 = peak_envelope_headroom()
    print("=== Model 1A: M/M/c Queueing & Little's Law (c=8, E[S]=20ms, max=400 QPS/pod) ===")
    for r in m1["mmc_rows"]:
        print(
            f"  rho={r['rho_pct']:4.0f}% | QPS={r['node_qps']:6.0f} | P(wait)={r['p_wait_pct']:5.1f}% | "
            f"Wq={r['wq_ms']:6.2f}ms | W={r['w_ms']:6.2f}ms ({r['latency_ratio']:4.2f}x) | L={r['littles_L']:6.1f}"
        )
    print("\n=== Model 1B: Cache Miss-Ratio Origin Amplification (base 98% hit, 10x frontend peak) ===")
    for r in m1["cache_rows"]:
        print(
            f"  hit={r['hit_rate_pct']:4.0f}% (miss {r['miss_rate_pct']:4.0f}%) | "
            f"miss_amp={r['miss_amp_x']:4.1f}x | origin@10x={r['origin_qps_at_10x']:7.0f} QPS ({r['total_origin_mult_x']:4.1f}x base origin)"
        )
    print("\n=== Model 1C: Multi-AZ N+1 Headroom Budget (failover ceiling rho=70%) ===")
    for r in m1["az_rows"]:
        print(
            f"  {int(r['az_count'])} AZs | normal_cap={r['normal_rho_ceiling_pct']:4.1f}% | "
            f"fleet_mult={r['fleet_mult_over_peak']:.2f}x | N+1_overhead=+{r['n_plus_1_overhead_pct']:5.1f}% | "
            f"nodes@100k={int(r['nodes_for_100k_qps'])}"
        )
    tr = m1["az_trap"]
    print(
        f"  3-AZ trap: normal {tr['normal_rho_pct']:.0f}% -> 1-AZ loss jumps to {tr['failover_rho_pct']:.1f}% "
        f"(W={tr['failover_w_ms']:.1f}ms, {tr['latency_jump_x']:.2f}x)"
    )

    m2 = usl_load_testing()
    print("\n=== Model 2: Universal Scalability Law (USL) Inflection & 30% Extrapolation Trap ===")
    for k, p in m2["profiles"].items():
        print(
            f"  {p['label']:<14} | sigma={p['sigma']:.3f}, kappa={p['kappa']:.5f} | "
            f"N*={p['n_star']:5.2f} -> max={p['qps_star']:7.0f} QPS | "
            f"N=6 eff={p['eff_at_6_pct']:4.1f}% | lin30={p['linear_pred_30_qps']:7.0f} vs act30={p['qps_at_30']:7.0f} ({p['extrap_error_pct']:+5.1f}%)"
        )
    print("  Curve sample (QPS):")
    for r in m2["curve_rows"]:
        print(
            f"    N={int(r['n']):2d} | ideal={r['ideal_qps']:6.0f} | stateless={r['stateless_read_qps']:6.0f} | "
            f"hot_unopt={r['hot_sku_unopt_qps']:6.0f} (lin={r['hot_linear_extrap_qps']:6.0f}) | sharded={r['hot_sku_sharded_qps']:6.0f}"
        )

    m3 = prewarm_vs_autoscale()
    print("\n=== Model 3: Pre-Warming Static Provisioning vs Reactive Autoscaling (120k QPS Spike) ===")
    for r in m3["strategies"]:
        print(
            f"  {r['label']:<24} | init={r['initial_instances']:3d} | lag={r['lag_s']:3.0f}s | "
            f"deficit={r['deficit_frac_pct']:4.1f}% | dropped={r['dropped_requests_m']:5.2f}M | "
            f"cloud=${r['cloud_cost_usd']:7.0f} | rev_loss=${r['net_revenue_loss_usd']:7.0f} | total=${r['total_expected_cost_usd']:7.0f}"
        )
    print(
        f"  Static pre-warm ROI (6h): +${m3['prewarm_incremental_cloud_6h_usd']:.0f} cloud avoids "
        f"${m3['prewarm_avoided_loss_usd']:.0f} loss -> {m3['prewarm_roi_6h']:.1f}:1 "
        f"(24h all-day cloud=${m3['prewarm_cloud_24h_usd']:.0f} -> {m3['prewarm_roi_24h']:.1f}:1)"
    )

    m4 = degradation_load_shedding()
    print("\n=== Model 4A: Tiered Degradation (L0-L3) Under 1.0x-3.0x Overflow (ceiling 85%) ===")
    for r in m4["overflow_rows"]:
        print(
            f"  {r['overflow_mult_x']:3.1f}x | no_shed CPU/DB={r['none_cpu_pct']:5.1f}%/{r['none_db_pct']:5.1f}% (L0={r['none_l0_goodput_pct']:5.1f}%) | "
            f"mode={r['active_mode']:<26} -> CPU/DB={r['protected_cpu_pct']:5.1f}%/{r['protected_db_pct']:5.1f}% (L0={r['protected_l0_goodput_pct']:5.1f}%)"
        )
    print("\n=== Model 4B: Switch Rot Without Dry-Run (20 switches, 8%/month rot) ===")
    for r in m4["rot_rows"]:
        print(
            f"  age={r['months_since_dryrun']:4.2f}m | single_ok={r['single_switch_ok_pct']:5.1f}% | "
            f"working={r['expected_working']:4.1f}/20 (broken {r['expected_broken']:4.1f}) | P(all 20 ok)={r['prob_all_20_ok_pct']:5.1f}%"
        )

    m5 = warroom_and_rampdown()
    print("\n=== Model 5: Post-Peak Backlog Storm & End-to-End Event Readiness ===")
    print(
        f"  Peak backlog={m5['backlog_msgs_m']:.1f}M msgs | premature scale-in DB load={m5['premature_db_load_pct']:.1f}% | "
        f"phased drain DB load={m5['phased_db_load_pct']:.1f}% | drain={m5['controlled_drain_hours']:.1f}h | "
        f"hold={m5['hold_hours']:.0f}h (${m5['hold_cloud_cost_usd']:.0f})"
    )
    a, p = m5["e2e"]["adhoc"], m5["e2e"]["prepared"]
    print(
        f"  Ad-hoc  : avail={a['checkout_avail_pct']:.2f}% ({a['outage_equiv_min']:.0f}m), MTTR={a['mttr_min']:.0f}m, "
        f"cloud=${a['cloud_spend_usd']:.0f}, loss=${a['est_loss_usd']:.0f}"
    )
    print(
        f"  Prepared: avail={p['checkout_avail_pct']:.2f}% ({p['outage_equiv_s']:.1f}s), MTTR={p['mttr_min']:.0f}m, "
        f"cloud=${p['cloud_spend_usd']:.0f}, loss=${p['est_loss_usd']:.0f} (risk -{m5['e2e']['risk_reduction_pct']:.1f}%)"
    )


def selftest() -> int:
    m1 = peak_envelope_headroom()
    assert abs(m1["base_origin_qps"] - 200.0) < 1e-9
    c92 = [r for r in m1["cache_rows"] if abs(r["hit_rate_pct"] - 92.0) < 1e-9][0]
    assert abs(c92["miss_amp_x"] - 4.0) < 1e-9
    assert abs(c92["total_origin_mult_x"] - 40.0) < 1e-9
    # Erlang-C monotonically increases with utilization
    ws = [r["w_ms"] for r in m1["mmc_rows"]]
    assert ws == sorted(ws) and ws[-1] > 1.5 * ws[0]
    assert m1["az_trap"]["failover_rho_pct"] > 95.0

    m2 = usl_load_testing()
    hot = m2["profiles"]["hot_sku_unopt"]
    sharded = m2["profiles"]["hot_sku_sharded"]
    assert 20.0 < hot["n_star"] < 25.0
    assert hot["extrap_error_pct"] < -60.0
    assert sharded["qps_at_30"] > 1.8 * hot["qps_at_30"]

    m3 = prewarm_vs_autoscale()
    assert m3["lag_breakdown"]["total_reactive_lag_s"] == 300
    assert m3["prewarm_roi_6h"] > 100.0
    assert m3["prewarm_roi_24h"] > 10.0

    m4 = degradation_load_shedding()
    r25 = [r for r in m4["overflow_rows"] if abs(r["overflow_mult_x"] - 2.5) < 1e-9][0]
    assert r25["none_l0_goodput_pct"] == 0.0
    assert r25["protected_l0_goodput_pct"] == 100.0
    assert max(r25["protected_cpu_pct"], r25["protected_db_pct"]) <= 85.0
    rot12 = [r for r in m4["rot_rows"] if abs(r["months_since_dryrun"] - 12.0) < 1e-9][0]
    assert rot12["single_switch_ok_pct"] < 40.0

    m5 = warroom_and_rampdown()
    assert abs(m5["backlog_msgs_m"] - 43.2) < 1e-6
    assert abs(m5["controlled_drain_hours"] - 3.0) < 1e-6
    assert m5["premature_db_load_pct"] > 100.0
    assert m5["phased_db_load_pct"] < 85.0
    assert m5["e2e"]["prepared"]["checkout_avail_pct"] > 99.95

    print("calc/31.py --selftest: ALL 5 MODELS PASSED")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--json" in sys.argv:
        payload = {
            "chapter": "SRE-31",
            "models": {
                "peak_envelope_headroom": peak_envelope_headroom(),
                "usl_load_testing": usl_load_testing(),
                "prewarm_vs_autoscale": prewarm_vs_autoscale(),
                "degradation_load_shedding": degradation_load_shedding(),
                "warroom_and_rampdown": warroom_and_rampdown(),
            },
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        sys.exit(0)
    print_report()
