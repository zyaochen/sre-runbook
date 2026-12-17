#!/usr/bin/env python3
"""Reproducible arithmetic for SRE-30: Large-Scale SRE Organization Evolution.

Covers five quantitative models cited in book/30-large-scale-sre-org.md:
  1. SRE organization topology, leverage ratio, and 50% toil ceiling across
     50 -> 5,000 developers (Pure Embedded vs Centralized Kitchen Sink vs
     Hybrid Platform + Tiered Product + Enabling).
  2. On-call economics & Follow-the-Sun (FTS) break-even arithmetic:
     Single-site 24x7 (min 8) vs Dual-site 12h FTS (min 12) vs Tri-site 8h FTS
     (min 18), night-page productivity/attrition cost vs fixed headcount &
     handover context-loss tax, plus rotation pooling vs sharding limits.
  3. Multi-tier dependency DAG error budget arithmetic & attribution:
     Serial composition of 5 upstream dependencies vs product 99.9% SLO,
     upgrade vs async/degradation tradeoffs, and tiered budget governance.
  4. Multi-region Sev0 incident command scaling:
     Flat voice-bridge pairwise noise N(N-1)/2 vs Federated Area Command ICS
     (span of control <= 5), plus optimal shift duration (4h-18h) balancing
     fatigue degradation against handover context-loss overhead.
  5. End-to-end 2-year organizational evolution simulation (600 developers,
     180 microservices): 30-person single-site firefighting pool -> 42-person
     Platform + 3-site FTS + Enabling/PRR hybrid model.

Standard library only. Usage:
  python3 calc/30.py
  python3 calc/30.py --selftest
"""

from __future__ import annotations

import json
import math
import sys
from typing import Dict, List, Tuple


# ---------------------------------------------------------------------------
# Model 1: Organization Topology, Leverage Ratio & 50% Toil Ceiling
# ---------------------------------------------------------------------------

def sre_scaling_leverage(
    scales: Tuple[Tuple[int, int], ...] = (
        (50, 20),
        (200, 80),
        (500, 180),
        (1500, 600),
        (5000, 2000),
    ),
    work_hours_per_week: float = 40.0,
) -> Dict[str, object]:
    """Compare Embedded, Centralized Kitchen Sink, and Hybrid SRE topologies.

    Assumptions (illustrative engineering model):
      - Pure Embedded: 1 SRE per 8 devs (12.5% ratio, min 4), each supports ~3-4
        services without shared platform; baseline manual toil = 2.0 h/wk per
        service, plus 4.0 h/wk per SRE (10% of 40h/wk) cross-team infra duplication.
      - Centralized Kitchen Sink: capped at 5% of devs (min 4), absorbs all
        services directly at 3.0 h/wk raw operational toil per service before
        platform automation.
      - Hybrid (Platform + Tiered Product + Enabling):
          * Platform SRE = max(4, round(5.5 * log2(max(2, services / 8)))) —
            sublinear scaling O(log S) for golden paths, observability, CI/CD, PRR.
          * Tier-0/1 Product SRE covers top 20% core services (min 4) at
            max(6, round(0.50 * core_svcs / (1 + 0.12 * log2(max(1, core_svcs / 20))))).
          * Enabling/Consulting SRE = max(2, round(devs / 100)) for PRR &
            dev-owned Tier-2/3 enablement.
          * Hybrid toil = 26% of Platform capacity + 1.65 h/wk per core service +
            18% Product on-call base + 20% of Enabling capacity.
    """
    rows: List[Dict[str, float]] = []
    for devs, svcs in scales:
        # 1. Pure Embedded
        emb_sres = max(4, round(devs / 8.0))
        emb_ratio_pct = emb_sres / devs * 100.0
        emb_toil_hrs = svcs * 2.0 + emb_sres * 4.0  # local toil + duplicated infra ops
        emb_toil_pct = min(100.0, emb_toil_hrs / (emb_sres * work_hours_per_week) * 100.0)
        emb_eng_fte = emb_sres * max(0.0, 1.0 - emb_toil_pct / 100.0)

        # 2. Centralized Kitchen Sink (5% headcount, raw toil 3.0 h/wk/svc)
        cen_sres = max(4, round(devs * 0.05))
        cen_ratio_pct = cen_sres / devs * 100.0
        cen_demand_hrs = svcs * 3.0
        cen_cap_hrs = cen_sres * work_hours_per_week
        cen_toil_pct = cen_demand_hrs / cen_cap_hrs * 100.0  # can exceed 100% -> backlog
        cen_eng_fte = cen_sres * max(0.0, 1.0 - cen_toil_pct / 100.0)

        # 3. Hybrid (Platform + Tiered Product + Enabling)
        plat_sres = max(4, round(5.5 * math.log2(max(2.0, svcs / 8.0))))
        core_svcs = max(4, round(svcs * 0.20))
        prod_sres = max(6, round(core_svcs * 0.50 * (1.0 / (1.0 + 0.12 * math.log2(max(1.0, core_svcs / 20.0))))))
        enab_sres = max(2, round(devs / 100.0))
        hyb_sres = plat_sres + prod_sres + enab_sres
        hyb_ratio_pct = hyb_sres / devs * 100.0
        # Platform runs shared control plane (~25% ops); Product runs core_svcs (~1.5 h/wk each + on-call base);
        # Enabling spends ~20% on PRR/ops consulting
        hyb_toil_hrs = (
            plat_sres * work_hours_per_week * 0.26
            + core_svcs * 1.65
            + prod_sres * work_hours_per_week * 0.18
            + enab_sres * work_hours_per_week * 0.20
        )
        hyb_toil_pct = hyb_toil_hrs / (hyb_sres * work_hours_per_week) * 100.0
        hyb_eng_fte = hyb_sres * max(0.0, 1.0 - hyb_toil_pct / 100.0)

        rows.append(
            {
                "devs": float(devs),
                "svcs": float(svcs),
                "emb_sres": float(emb_sres),
                "emb_ratio_pct": emb_ratio_pct,
                "emb_toil_pct": emb_toil_pct,
                "emb_eng_fte": emb_eng_fte,
                "cen_sres": float(cen_sres),
                "cen_ratio_pct": cen_ratio_pct,
                "cen_toil_pct": cen_toil_pct,
                "cen_eng_fte": cen_eng_fte,
                "hyb_plat": float(plat_sres),
                "hyb_prod": float(prod_sres),
                "hyb_enab": float(enab_sres),
                "hyb_sres": float(hyb_sres),
                "hyb_ratio_pct": hyb_ratio_pct,
                "hyb_toil_pct": hyb_toil_pct,
                "hyb_eng_fte": hyb_eng_fte,
            }
        )
    return {"rows": rows}


# ---------------------------------------------------------------------------
# Model 2: On-Call Economics & Follow-the-Sun (FTS) Break-Even
# ---------------------------------------------------------------------------

def oncall_economics(
    loaded_annual_cost_kusd: float = 220.0,
    work_hours_per_year: float = 1920.0,
    night_wake_loss_hours: float = 4.5,
    handover_hours_per_event: float = 0.65,
    attrition_base_rate: float = 0.10,
    attrition_per_weekly_night_page: float = 0.025,
    replacement_cost_factor: float = 0.60,
    night_page_rates_per_week: Tuple[float, ...] = (0.5, 1.0, 2.0, 4.0, 6.0, 10.0, 14.0),
) -> Dict[str, object]:
    """Compare Single-site 24x7 (8), Dual-site 12h FTS (12), Tri-site 8h FTS (18).

    Cost components (annualized, in kUSD, illustrative fully-loaded model):
      1. Incremental headcount above Single-site baseline (8 SREs):
           Dual-site: +4 SREs (12 total, 6/site per Google SRE Ch.11)
           Tri-site: +10 SREs (18 total, 6/site, 8h daytime shifts)
         Note: Only the *non-engineering* operational overhead fraction (50% ops
         budget share vs full headcount) is counted as pure coverage premium,
         OR we compute both Total Team Budget and Effective Cost per Eng-FTE!
      2. Night-page productivity loss:
           Single-site: 100% of night pages wake primary (+25% also wake secondary)
           Dual-site (6-8h apart): ~15% residual edge-hour disruption
           Tri-site (8h apart): 0% night wakeups
      3. Handover context-loss tax:
           Single-site: 2 handovers/week (weekly shift change, primary+secondary)
           Dual-site: 14 handovers/week (2/day across 2 sites)
           Tri-site: 21 handovers/week (3/day across 3 sites)
      4. Attrition & rehiring hidden cost:
           Single-site attrition rises linearly with weekly night pages (capped at 45%);
           Dual-site has 15% of that incremental night stress; Tri-site has 0%.
    """
    hourly_cost_kusd = loaded_annual_cost_kusd / work_hours_per_year
    topologies = [
        # (key, label, headcount, night_exposure, handovers_per_week, site_coord_tax_frac)
        ("single_site", "单站点 24×7（8人）", 8, 1.00, 2.0, 0.00),
        ("dual_site", "双站点 12h FTS（12人）", 12, 0.15, 14.0, 0.05),
        ("tri_site", "三站点 8h FTS（18人）", 18, 0.00, 21.0, 0.11),
    ]

    # Compute full breakdown across night page rates
    rate_rows: List[Dict[str, object]] = []
    for lam_night in night_page_rates_per_week:
        entry: Dict[str, object] = {"night_pages_per_week": lam_night}
        for key, label, n_eng, night_exp, handovers_wk, coord_tax in topologies:
            # Effective night wakes per year (primary + 0.25 secondary escalation)
            annual_night_wakes = lam_night * 52.0 * night_exp * 1.25
            night_loss_hrs = annual_night_wakes * night_wake_loss_hours
            handover_loss_hrs = handovers_wk * 52.0 * handover_hours_per_event

            # Annualized attrition rate & rehiring/ramp drag
            attr_rate = min(
                0.45,
                attrition_base_rate + attrition_per_weekly_night_page * lam_night * night_exp,
            )
            attrition_cost_kusd = n_eng * attr_rate * loaded_annual_cost_kusd * replacement_cost_factor

            # Productivity loss cost (kUSD)
            night_prod_cost_kusd = night_loss_hrs * hourly_cost_kusd
            handover_cost_kusd = handover_loss_hrs * hourly_cost_kusd

            # Direct salary + attrition replacement cost
            salary_kusd = n_eng * loaded_annual_cost_kusd
            total_cost_kusd = salary_kusd + attrition_cost_kusd

            # Net engineering hours delivered per year:
            # 50% nominal eng share minus cross-site coordination tax minus night loss
            # minus handover tax minus onboarding ramp drag (480h per departing/new hire)
            ramp_loss_hrs = n_eng * attr_rate * 480.0
            nominal_eng_hrs = n_eng * work_hours_per_year * 0.50
            coord_loss_hrs = nominal_eng_hrs * coord_tax
            net_eng_hrs = max(
                1.0,
                nominal_eng_hrs - coord_loss_hrs - night_loss_hrs - handover_loss_hrs - ramp_loss_hrs,
            )
            net_eng_fte = net_eng_hrs / work_hours_per_year
            cost_per_eng_fte_kusd = total_cost_kusd / net_eng_fte

            entry[key] = {
                "label": label,
                "headcount": n_eng,
                "attrition_pct": attr_rate * 100.0,
                "night_loss_hrs": night_loss_hrs,
                "handover_loss_hrs": handover_loss_hrs,
                "coord_loss_hrs": coord_loss_hrs,
                "night_prod_cost_kusd": night_prod_cost_kusd,
                "handover_cost_kusd": handover_cost_kusd,
                "attrition_cost_kusd": attrition_cost_kusd,
                "total_cost_kusd": total_cost_kusd,
                "net_eng_fte": net_eng_fte,
                "cost_per_eng_fte_kusd": cost_per_eng_fte_kusd,
            }
        rate_rows.append(entry)

    # Solve exact break-even night-page/week where cost_per_eng_fte(dual) <= cost_per_eng_fte(single)
    def eval_cost_per_fte(
        lam_n: float, n_eng: int, night_exp: float, handovers_wk: float, coord_tax: float
    ) -> float:
        annual_night_wakes = lam_n * 52.0 * night_exp * 1.25
        night_loss_hrs = annual_night_wakes * night_wake_loss_hours
        handover_loss_hrs = handovers_wk * 52.0 * handover_hours_per_event
        attr_rate = min(0.45, attrition_base_rate + attrition_per_weekly_night_page * lam_n * night_exp)
        total_cost = n_eng * loaded_annual_cost_kusd * (1.0 + attr_rate * replacement_cost_factor)
        ramp_loss_hrs = n_eng * attr_rate * 480.0
        nominal_eng_hrs = n_eng * work_hours_per_year * 0.50
        coord_loss_hrs = nominal_eng_hrs * coord_tax
        net_eng_hrs = max(
            1.0,
            nominal_eng_hrs - coord_loss_hrs - night_loss_hrs - handover_loss_hrs - ramp_loss_hrs,
        )
        return total_cost / (net_eng_hrs / work_hours_per_year)

    # Binary search for Single -> Dual crossover
    lo, hi = 0.0, 20.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        c_single = eval_cost_per_fte(mid, 8, 1.00, 2.0, 0.00)
        c_dual = eval_cost_per_fte(mid, 12, 0.15, 14.0, 0.05)
        if c_dual < c_single:
            hi = mid
        else:
            lo = mid
    breakeven_single_to_dual = 0.5 * (lo + hi)

    # Binary search for Dual -> Tri crossover
    lo2, hi2 = 0.0, 50.0
    for _ in range(60):
        mid = 0.5 * (lo2 + hi2)
        c_dual = eval_cost_per_fte(mid, 12, 0.15, 14.0, 0.05)
        c_tri = eval_cost_per_fte(mid, 18, 0.00, 21.0, 0.11)
        if c_tri < c_dual:
            hi2 = mid
        else:
            lo2 = mid
    breakeven_dual_to_tri = 0.5 * (lo2 + hi2)

    # Rotation Pooling vs Splitting check
    # 2 small teams of 4 engineers each vs 1 pooled rotation of 8 engineers
    # On-call duty fraction (Primary+Secondary = 2 slots out of N)
    pooling_cases = [
        {"name": "拆成 2 个 4 人小池", "rotations": 2, "size_per_rot": 4, "oncall_share_pct": 2.0 / 4.0 * 100.0, "domains_per_rot": 1},
        {"name": "合并为 1 个 8 人同构池", "rotations": 1, "size_per_rot": 8, "oncall_share_pct": 2.0 / 8.0 * 100.0, "domains_per_rot": 2},
        {"name": "过度合并为 1 个 8 人异构大池（5套技术栈）", "rotations": 1, "size_per_rot": 8, "oncall_share_pct": 2.0 / 8.0 * 100.0, "domains_per_rot": 5},
    ]

    return {
        "rate_rows": rate_rows,
        "breakeven_single_to_dual_wk": breakeven_single_to_dual,
        "breakeven_dual_to_tri_wk": breakeven_dual_to_tri,
        "pooling_cases": pooling_cases,
    }


# ---------------------------------------------------------------------------
# Model 3: Multi-Tier Dependency DAG Error Budget Composition & Governance
# ---------------------------------------------------------------------------

def dependency_error_budget(
    product_slo: float = 0.999,
    month_minutes: float = 43200.0,
) -> Dict[str, object]:
    """Model serial vs degraded dependency error budget math for a 99.9% product.

    Product SLO = 99.9% -> monthly error budget = 43.2 min.
    Compare 4 architectural & governance configurations for 5 upstream dependencies:
      A. 5 serial dependencies each at 99.95% (21.6 min/mo) -> impossible!
      B. 5 serial dependencies upgraded to 99.99% (4.32 min/mo each) -> 21.6 min
         consumed by upstream, leaving 21.6 min (50%) for product own changes.
      C. Decouple 3 non-critical deps via async/cache/fallback (only 2 critical
         serial deps at 99.98% = 8.64 min each, 3 degraded deps contribute ~10%
         residual impact of 99.95% = 2.16 min each) -> total upstream 23.76 min,
         leaving 19.44 min (45.0%) for product without paying 4-nines cost on all 5.
      D. 2 critical serial deps at 99.99% (4.32 min each) + 3 degraded deps
         (10% residual of 99.95% = 2.16 min each) -> total upstream 15.12 min,
         leaving 28.08 min (65%) for product.
    """
    product_budget_min = month_minutes * (1.0 - product_slo)

    def serial_avail(avails: List[float]) -> float:
        p = 1.0
        for a in avails:
            p *= a
        return p

    configs = [
        (
            "A_five_9995_serial",
            "5个串联依赖均99.95%",
            [0.9995] * 5,
            "全串联无降级",
        ),
        (
            "B_five_9999_serial",
            "5个串联依赖全升99.99%",
            [0.9999] * 5,
            "高成本全面加九",
        ),
        (
            "C_two_9998_three_degraded",
            "2个关键99.98%+3个可降级(残余10%)",
            [0.9998, 0.9998, 1.0 - 0.0005 * 0.10, 1.0 - 0.0005 * 0.10, 1.0 - 0.0005 * 0.10],
            "缓存/异步削减串联深度",
        ),
        (
            "D_two_9999_three_degraded",
            "2个关键99.99%+3个可降级(残余10%)",
            [0.9999, 0.9999, 1.0 - 0.0005 * 0.10, 1.0 - 0.0005 * 0.10, 1.0 - 0.0005 * 0.10],
            "关键路径加九+边缘降级",
        ),
    ]

    rows: List[Dict[str, object]] = []
    for key, label, avails, note in configs:
        eff_avail = serial_avail(avails)
        upstream_unavail = 1.0 - eff_avail
        upstream_min = month_minutes * upstream_unavail
        remaining_for_product_min = product_budget_min - upstream_min
        remaining_share_pct = remaining_for_product_min / product_budget_min * 100.0
        rows.append(
            {
                "key": key,
                "label": label,
                "effective_avail_pct": eff_avail * 100.0,
                "upstream_min": upstream_min,
                "remaining_product_min": remaining_for_product_min,
                "remaining_share_pct": remaining_share_pct,
                "feasible": remaining_for_product_min > 0.0,
                "note": note,
            }
        )

    # Illustrative 30-day rolling attribution example (43.2 min total budget, 48.0 min consumed = 111.1%)
    # Breakdown: Self-change 14.0 min (32.4%), Upstream DB 26.0 min (60.2%), Traffic surge 8.0 min (18.5%)
    attribution_example = {
        "budget_min": product_budget_min,
        "self_change_min": 14.0,
        "upstream_dep_min": 26.0,
        "capacity_surge_min": 8.0,
        "total_consumed_min": 48.0,
        "total_burn_pct": 48.0 / product_budget_min * 100.0,
        "self_burn_pct": 14.0 / product_budget_min * 100.0,
        "upstream_burn_pct": 26.0 / product_budget_min * 100.0,
        "capacity_burn_pct": 8.0 / product_budget_min * 100.0,
        "recovery_buffer_min": product_budget_min * 0.20,  # Google CRE 20% buffer
    }

    return {
        "product_slo_pct": product_slo * 100.0,
        "product_budget_min": product_budget_min,
        "configs": rows,
        "attribution": attribution_example,
    }


# ---------------------------------------------------------------------------
# Model 4: Multi-Region Sev0 Command Scaling & Optimal Shift Handover
# ---------------------------------------------------------------------------

def sev0_command_scaling(
    responder_counts: Tuple[int, ...] = (10, 30, 80, 200, 500),
    shift_hours_list: Tuple[float, ...] = (4.0, 6.0, 8.0, 10.0, 12.0, 16.0, 18.0),
    incident_total_work_hours: float = 48.0,
    handover_loss_hours: float = 0.50,
) -> Dict[str, object]:
    """Compare Flat Voice Bridge vs Federated Area Command ICS, plus shift length.

    1. Communication & Span of Control:
       - Flat bridge: pairwise channels = N*(N-1)/2, direct span = N - 1.
         Coordination overhead fraction modeled as 1 - 1 / (1 + 0.015 * max(0, N - 5)^1.35)
         (illustrative Brooks-law / span-of-control degradation above FEMA 1:5).
       - Federated ICS (Unified IC + 4 branches: Infra, Data, Traffic, Comms;
         sub-team leads maintain span <= 5): top-level span fixed at 4-5,
         tree depth = ceil(log_5(N)), coordination overhead bounded tightly.
    2. Optimal Shift Length for Multi-Day Sev0 (48h effective engineering work):
       - Fatigue efficiency factor E(h) over shift duration h (illustrative,
         anchored to Dawson & Reid 1997 finding of 0.74%/h performance drop
         beyond 10h wakefulness; under high-stress Sev0, degradation accelerates
         past 6-8h):
           for t <= 6h: eff(t) = 1.00
           for 6h < t <= 12h: eff(t) = 1.00 - 0.035 * (t - 6)
           for t > 12h: eff(t) = max(0.35, 0.79 - 0.065 * (t - 12))
       - Average effective work per shift of length h (including handover_loss_hours
         of overlap/context loss at start of shift):
           W_shift(h) = integral_{handover_loss}^{h} eff(t) dt
         Wall-clock time to complete 48 effective engineering hours =
           (48.0 / W_shift(h)) * h
    """
    comm_rows: List[Dict[str, float]] = []
    for n in responder_counts:
        flat_pairs = n * (n - 1) // 2
        flat_span = n - 1
        # Effective decision/sync latency multiplier (1.0 at N=5)
        flat_overhead_pct = (1.0 - 1.0 / (1.0 + 0.015 * (max(0, n - 5) ** 1.35))) * 100.0

        # Federated ICS: max span 5 per level
        ics_depth = max(1, math.ceil(math.log(max(2, n), 5)))
        ics_top_span = min(5, n - 1)
        # Overhead only grows logarithmically with hierarchy depth (~7% per hop)
        ics_overhead_pct = min(35.0, 6.0 * ics_depth + 2.0)

        comm_rows.append(
            {
                "responders": float(n),
                "flat_pairs": float(flat_pairs),
                "flat_span": float(flat_span),
                "flat_overhead_pct": flat_overhead_pct,
                "ics_depth": float(ics_depth),
                "ics_top_span": float(ics_top_span),
                "ics_overhead_pct": ics_overhead_pct,
            }
        )

    def inst_eff(t: float) -> float:
        if t <= 6.0:
            return 1.0
        if t <= 12.0:
            return 1.0 - 0.035 * (t - 6.0)
        return max(0.35, 0.79 - 0.065 * (t - 12.0))

    shift_rows: List[Dict[str, float]] = []
    steps = 1000
    for h in shift_hours_list:
        dt = (h - handover_loss_hours) / steps
        eff_work = 0.0
        for i in range(steps):
            t_mid = handover_loss_hours + (i + 0.5) * dt
            eff_work += inst_eff(t_mid) * dt
        net_efficiency_pct = eff_work / h * 100.0
        shifts_needed = incident_total_work_hours / eff_work
        wall_clock_hours = shifts_needed * h
        handover_share_pct = handover_loss_hours / h * 100.0
        fatigue_loss_pct = (1.0 - eff_work / (h - handover_loss_hours)) * 100.0
        shift_rows.append(
            {
                "shift_hours": h,
                "eff_work_per_shift": eff_work,
                "net_efficiency_pct": net_efficiency_pct,
                "handover_share_pct": handover_share_pct,
                "fatigue_loss_pct": fatigue_loss_pct,
                "shifts_for_48h_work": shifts_needed,
                "wall_clock_hours": wall_clock_hours,
            }
        )

    best_shift = min(shift_rows, key=lambda r: r["wall_clock_hours"])
    return {
        "comm_rows": comm_rows,
        "shift_rows": shift_rows,
        "best_shift_hours": best_shift["shift_hours"],
        "best_wall_clock_hours": best_shift["wall_clock_hours"],
    }


# ---------------------------------------------------------------------------
# Model 5: 2-Year Evolution Simulation (600 Devs, 180 Microservices)
# ---------------------------------------------------------------------------

def org_evolution_simulation(
    devs: int = 600,
    services: int = 180,
    loaded_annual_cost_kusd: float = 220.0,
    work_hours_per_year: float = 1920.0,
) -> Dict[str, object]:
    """Simulate 2-year evolution for a 600-dev, 180-service global tech org.

    Baseline (Year 0):
      - 30 SREs (5.0% ratio), single-site 24x7 centralized firefighting pool
      - 3 rotations of 10 engineers? No, 1 big centralized pool split into 3
        ad-hoc shifts (10 each) handling all 180 services; toil = 68.0%
      - Night pages (00:00-06:00): 22/month
      - Attrition: 28%/year
      - P0 postmortem action-item 30-day closure rate: 42%
      - Quarterly repeat-incident rate: 31%
      - Sev0 cross-team MTTR (60-100 responders, flat bridge): 185 min
        (detect 12 + triage/coord 68 + mitigate 75 + verify/recover 30)

    Target (Year 2):
      - 42 SREs (7.0% ratio, < 10% benchmark):
          * 18 Platform & Tools SREs (golden paths, self-service observability,
            CI/CD, PRR automation) — toil 26.0%
          * 18 Tier-0/1 Product SREs across 3-site Follow-the-Sun (6/site, 8h
            daytime shifts) owning 36 Tier-0/1 core services — toil 32.0%
          * 6 Enabling/Consulting SREs running PRR gate, tiered error budget
            governance & Mission Control for 144 Tier-2/3 dev-owned services —
            toil 25.5%
      - Blended SRE toil = (18*26 + 18*32 + 6*25.5) / 42 = 28.5% (< 50% cap)
      - Tier-0/1 SRE night pages: 0/month (3-site FTS); residual org night
        pages for dev-owned Tier-2/3 dropped to 4/month via burn-rate alerting
      - Attrition: 11%/year
      - P0 postmortem action-item 30-day closure rate: 92%
      - Quarterly repeat-incident rate: 9%
      - Sev0 cross-team MTTR (Federated ICS + 6-8h CAN handovers): 94 min
        (detect 8 + triage/coord 22 + mitigate 46 + verify/recover 18)
    """
    # Year 0
    y0_sres = 30
    y0_toil_pct = 68.0
    y0_night_pages_mo = 22.0
    y0_attrition_pct = 28.0
    y0_direct_cost_musd = y0_sres * loaded_annual_cost_kusd / 1000.0
    y0_attrition_cost_musd = y0_sres * (y0_attrition_pct / 100.0) * loaded_annual_cost_kusd * 0.60 / 1000.0
    y0_total_cost_musd = y0_direct_cost_musd + y0_attrition_cost_musd
    # Night page productivity loss (22/mo * 12 * 1.25 wakes * 4.5h) + onboarding ramp loss
    y0_night_loss_fte = (y0_night_pages_mo * 12.0 * 1.25 * 4.5) / work_hours_per_year
    y0_ramp_loss_fte = y0_sres * (y0_attrition_pct / 100.0) * (480.0 / work_hours_per_year)
    y0_nominal_eng_fte = y0_sres * (1.0 - y0_toil_pct / 100.0)
    y0_net_eng_fte = max(1.0, y0_nominal_eng_fte - y0_night_loss_fte - y0_ramp_loss_fte)
    y0_cost_per_eng_fte_kusd = (y0_total_cost_musd * 1000.0) / y0_net_eng_fte

    # Year 2
    y2_plat, y2_prod, y2_enab = 18, 18, 6
    y2_sres = y2_plat + y2_prod + y2_enab
    y2_toil_pct = (y2_plat * 26.0 + y2_prod * 32.0 + y2_enab * 25.5) / y2_sres
    y2_sre_night_pages_mo = 0.0
    y2_org_night_pages_mo = 4.0  # residual Tier-2/3 dev-owned critical pages
    y2_attrition_pct = 11.0
    y2_direct_cost_musd = y2_sres * loaded_annual_cost_kusd / 1000.0
    y2_attrition_cost_musd = y2_sres * (y2_attrition_pct / 100.0) * loaded_annual_cost_kusd * 0.60 / 1000.0
    y2_total_cost_musd = y2_direct_cost_musd + y2_attrition_cost_musd
    # 3-site FTS handover tax + cross-site coordination tax (11% of Product SRE nominal eng)
    y2_handover_loss_fte = (21.0 * 52.0 * 0.65) / work_hours_per_year
    y2_coord_loss_fte = (y2_prod * (1.0 - 0.32)) * 0.11
    y2_ramp_loss_fte = y2_sres * (y2_attrition_pct / 100.0) * (480.0 / work_hours_per_year)
    y2_nominal_eng_fte = y2_sres * (1.0 - y2_toil_pct / 100.0)
    y2_net_eng_fte = max(1.0, y2_nominal_eng_fte - y2_handover_loss_fte - y2_coord_loss_fte - y2_ramp_loss_fte)
    y2_cost_per_eng_fte_kusd = (y2_total_cost_musd * 1000.0) / y2_net_eng_fte

    y0_mttr = {"detect": 12, "coord": 68, "mitigate": 75, "recover": 30, "total": 185}
    y2_mttr = {"detect": 8, "coord": 22, "mitigate": 46, "recover": 18, "total": 94}

    return {
        "devs": devs,
        "services": services,
        "year0": {
            "sres": y0_sres,
            "sre_dev_ratio_pct": y0_sres / devs * 100.0,
            "toil_pct": y0_toil_pct,
            "nominal_eng_fte": y0_nominal_eng_fte,
            "night_loss_fte": y0_night_loss_fte,
            "ramp_loss_fte": y0_ramp_loss_fte,
            "net_eng_fte": y0_net_eng_fte,
            "sre_night_pages_mo": y0_night_pages_mo,
            "attrition_pct": y0_attrition_pct,
            "direct_cost_musd": y0_direct_cost_musd,
            "attrition_cost_musd": y0_attrition_cost_musd,
            "total_cost_musd": y0_total_cost_musd,
            "cost_per_eng_fte_kusd": y0_cost_per_eng_fte_kusd,
            "p0_closure_30d_pct": 42.0,
            "repeat_incident_pct": 31.0,
            "mttr_min": y0_mttr,
        },
        "year2": {
            "sres": y2_sres,
            "plat_sres": y2_plat,
            "prod_sres": y2_prod,
            "enab_sres": y2_enab,
            "sre_dev_ratio_pct": y2_sres / devs * 100.0,
            "toil_pct": y2_toil_pct,
            "nominal_eng_fte": y2_nominal_eng_fte,
            "handover_loss_fte": y2_handover_loss_fte,
            "coord_loss_fte": y2_coord_loss_fte,
            "ramp_loss_fte": y2_ramp_loss_fte,
            "net_eng_fte": y2_net_eng_fte,
            "sre_night_pages_mo": y2_sre_night_pages_mo,
            "org_night_pages_mo": y2_org_night_pages_mo,
            "attrition_pct": y2_attrition_pct,
            "direct_cost_musd": y2_direct_cost_musd,
            "attrition_cost_musd": y2_attrition_cost_musd,
            "total_cost_musd": y2_total_cost_musd,
            "cost_per_eng_fte_kusd": y2_cost_per_eng_fte_kusd,
            "p0_closure_30d_pct": 92.0,
            "repeat_incident_pct": 9.0,
            "mttr_min": y2_mttr,
        },
        "deltas": {
            "headcount_ratio": y2_sres / y0_sres,
            "net_eng_fte_ratio": y2_net_eng_fte / y0_net_eng_fte,
            "unit_eng_cost_change_pct": (y2_cost_per_eng_fte_kusd - y0_cost_per_eng_fte_kusd) / y0_cost_per_eng_fte_kusd * 100.0,
            "mttr_reduction_pct": (y0_mttr["total"] - y2_mttr["total"]) / y0_mttr["total"] * 100.0,
            "coord_reduction_pct": (y0_mttr["coord"] - y2_mttr["coord"]) / y0_mttr["coord"] * 100.0,
        },
    }


# ---------------------------------------------------------------------------
# Pretty Printing & Self-Test
# ---------------------------------------------------------------------------

def print_report() -> None:
    m1 = sre_scaling_leverage()
    print("=== Model 1: SRE Organization Scaling (50 -> 5,000 devs) ===")
    print(f"{'Devs':>5} {'Svcs':>5} | {'Emb#':>4} {'Emb%':>5} {'EmbToil':>7} | {'Cen#':>4} {'CenToil':>7} | {'Hyb#':>4} {'(P/R/E)':>10} {'Hyb%':>5} {'HybToil':>7} {'HybEng':>6}")
    for r in m1["rows"]:
        tri = f"{int(r['hyb_plat'])}/{int(r['hyb_prod'])}/{int(r['hyb_enab'])}"
        print(
            f"{int(r['devs']):5d} {int(r['svcs']):5d} | "
            f"{int(r['emb_sres']):4d} {r['emb_ratio_pct']:4.1f}% {r['emb_toil_pct']:6.1f}% | "
            f"{int(r['cen_sres']):4d} {r['cen_toil_pct']:6.1f}% | "
            f"{int(r['hyb_sres']):4d} {tri:>10} {r['hyb_ratio_pct']:4.1f}% {r['hyb_toil_pct']:6.1f}% {r['hyb_eng_fte']:6.1f}"
        )

    m2 = oncall_economics()
    print("\n=== Model 2: On-Call Economics & Follow-the-Sun Break-Even ===")
    print(f"Single(8) -> Dual FTS(12) break-even: {m2['breakeven_single_to_dual_wk']:.2f} night pages/week")
    print(f"Dual FTS(12) -> Tri FTS(18) break-even: {m2['breakeven_dual_to_tri_wk']:.2f} night pages/week")
    print(f"{'Night/wk':>8} | {'1-Site $/FTE':>12} {'1-Attr':>7} {'1-FTE':>6} | {'2-Site $/FTE':>12} {'2-Attr':>7} {'2-FTE':>6} | {'3-Site $/FTE':>12} {'3-FTE':>6}")
    for row in m2["rate_rows"]:
        s1, s2, s3 = row["single_site"], row["dual_site"], row["tri_site"]
        print(
            f"{row['night_pages_per_week']:8.1f} | "
            f"{s1['cost_per_eng_fte_kusd']:11.1f}k {s1['attrition_pct']:6.1f}% {s1['net_eng_fte']:6.2f} | "
            f"{s2['cost_per_eng_fte_kusd']:11.1f}k {s2['attrition_pct']:6.1f}% {s2['net_eng_fte']:6.2f} | "
            f"{s3['cost_per_eng_fte_kusd']:11.1f}k {s3['net_eng_fte']:6.2f}"
        )

    m3 = dependency_error_budget()
    print(f"\n=== Model 3: Multi-Tier Dependency Error Budget (Product SLO {m3['product_slo_pct']:.1f}%, {m3['product_budget_min']:.1f} min/mo) ===")
    for c in m3["configs"]:
        print(
            f"  {c['label']:<34} | eff={c['effective_avail_pct']:.4f}% | "
            f"up={c['upstream_min']:6.2f} min | rem={c['remaining_product_min']:+6.2f} min ({c['remaining_share_pct']:+5.1f}%) | ok={c['feasible']}"
        )
    a = m3["attribution"]
    print(
        f"  Attribution example: total={a['total_consumed_min']:.1f} min ({a['total_burn_pct']:.1f}%) = "
        f"self {a['self_change_min']:.1f} ({a['self_burn_pct']:.1f}%) + "
        f"upstream {a['upstream_dep_min']:.1f} ({a['upstream_burn_pct']:.1f}%) + "
        f"capacity {a['capacity_surge_min']:.1f} ({a['capacity_burn_pct']:.1f}%); "
        f"20% recovery buffer = {a['recovery_buffer_min']:.2f} min"
    )

    m4 = sev0_command_scaling()
    print("\n=== Model 4A: Sev0 Communication Scaling (Flat Bridge vs Federated ICS) ===")
    for r in m4["comm_rows"]:
        print(
            f"  N={int(r['responders']):3d} | flat_pairs={int(r['flat_pairs']):6d}, flat_overhead={r['flat_overhead_pct']:5.1f}% | "
            f"ics_depth={int(r['ics_depth'])}, top_span={int(r['ics_top_span'])}, ics_overhead={r['ics_overhead_pct']:4.1f}%"
        )
    print("\n=== Model 4B: Multi-Day Sev0 Optimal Shift Length (48h work, 0.5h handover) ===")
    print(f"Optimal shift: {m4['best_shift_hours']:.0f}h -> {m4['best_wall_clock_hours']:.2f}h wall-clock")
    for r in m4["shift_rows"]:
        print(
            f"  shift={r['shift_hours']:4.0f}h | eff_work={r['eff_work_per_shift']:5.2f}h ({r['net_efficiency_pct']:5.1f}%) | "
            f"handover={r['handover_share_pct']:4.1f}% | fatigue={r['fatigue_loss_pct']:4.1f}% | wall={r['wall_clock_hours']:5.2f}h"
        )

    m5 = org_evolution_simulation()
    y0, y2, d = m5["year0"], m5["year2"], m5["deltas"]
    print(f"\n=== Model 5: 2-Year Org Evolution ({m5['devs']} Devs, {m5['services']} Services) ===")
    print(
        f"  Year 0: {y0['sres']} SREs ({y0['sre_dev_ratio_pct']:.1f}%), toil={y0['toil_pct']:.1f}%, "
        f"nom_eng={y0['nominal_eng_fte']:.2f} FTE, net_eng={y0['net_eng_fte']:.2f} FTE, "
        f"night={y0['sre_night_pages_mo']:.0f}/mo, attr={y0['attrition_pct']:.0f}%, "
        f"total=${y0['total_cost_musd']:.2f}M, $/eng_FTE=${y0['cost_per_eng_fte_kusd']:.1f}k, MTTR={y0['mttr_min']['total']}m"
    )
    print(
        f"  Year 2: {y2['sres']} SREs ({y2['plat_sres']}P/{y2['prod_sres']}R/{y2['enab_sres']}E, {y2['sre_dev_ratio_pct']:.1f}%), "
        f"toil={y2['toil_pct']:.1f}%, nom_eng={y2['nominal_eng_fte']:.2f} FTE, net_eng={y2['net_eng_fte']:.2f} FTE, "
        f"SRE_night={y2['sre_night_pages_mo']:.0f}/mo (org {y2['org_night_pages_mo']:.0f}/mo), attr={y2['attrition_pct']:.0f}%, "
        f"total=${y2['total_cost_musd']:.2f}M, $/eng_FTE=${y2['cost_per_eng_fte_kusd']:.1f}k, MTTR={y2['mttr_min']['total']}m"
    )
    print(
        f"  Deltas: headcount={d['headcount_ratio']:.2f}x, net_eng_FTE={d['net_eng_fte_ratio']:.2f}x, "
        f"unit_eng_cost={d['unit_eng_cost_change_pct']:+.1f}%, MTTR={-d['mttr_reduction_pct']:.1f}% (coord {-d['coord_reduction_pct']:.1f}%)"
    )


def selftest() -> int:
    m1 = sre_scaling_leverage()
    rows1 = m1["rows"]
    assert len(rows1) == 5
    # At 500+ devs, Centralized exceeds 50% toil cap while Hybrid stays < 40% and ratio < 10%
    for r in rows1:
        if r["devs"] >= 500:
            assert r["cen_toil_pct"] > 50.0, f"expected centralized toil > 50% at {r['devs']}"
            assert r["hyb_toil_pct"] < 45.0, f"expected hybrid toil < 45% at {r['devs']}"
            assert r["hyb_ratio_pct"] < 10.0, f"expected hybrid SRE:Dev < 10% at {r['devs']}"

    m2 = oncall_economics()
    assert 0.5 < m2["breakeven_single_to_dual_wk"] < 6.0, m2["breakeven_single_to_dual_wk"]
    assert m2["breakeven_dual_to_tri_wk"] > m2["breakeven_single_to_dual_wk"]
    # At 10 night pages/week, dual-site is strictly cheaper per net eng FTE than single-site
    r10 = [r for r in m2["rate_rows"] if abs(r["night_pages_per_week"] - 10.0) < 1e-9][0]
    assert r10["dual_site"]["cost_per_eng_fte_kusd"] < r10["single_site"]["cost_per_eng_fte_kusd"]

    m3 = dependency_error_budget()
    assert abs(m3["product_budget_min"] - 43.2) < 1e-6
    cfg = {c["key"]: c for c in m3["configs"]}
    assert not cfg["A_five_9995_serial"]["feasible"]
    assert cfg["B_five_9999_serial"]["feasible"]
    assert cfg["C_two_9998_three_degraded"]["feasible"]
    assert cfg["D_two_9999_three_degraded"]["remaining_product_min"] > cfg["B_five_9999_serial"]["remaining_product_min"]

    m4 = sev0_command_scaling()
    assert m4["best_shift_hours"] in (6.0, 8.0), m4["best_shift_hours"]
    r500 = [r for r in m4["comm_rows"] if r["responders"] == 500][0]
    assert r500["flat_pairs"] == 124750
    assert r500["ics_overhead_pct"] < r500["flat_overhead_pct"]

    m5 = org_evolution_simulation()
    assert m5["year0"]["toil_pct"] > 50.0
    assert m5["year2"]["toil_pct"] < 50.0
    assert m5["year2"]["sre_dev_ratio_pct"] < 10.0
    assert m5["year2"]["net_eng_fte"] > 3.0 * m5["year0"]["net_eng_fte"]
    assert m5["year2"]["cost_per_eng_fte_kusd"] < m5["year0"]["cost_per_eng_fte_kusd"]
    assert m5["year2"]["mttr_min"]["total"] < m5["year0"]["mttr_min"]["total"]

    print("calc/30.py --selftest: ALL 5 MODELS PASSED")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--json" in sys.argv:
        payload = {
            "chapter": "SRE-30",
            "models": {
                "sre_scaling_leverage": sre_scaling_leverage(),
                "oncall_economics": oncall_economics(),
                "dependency_error_budget": dependency_error_budget(),
                "sev0_command_scaling": sev0_command_scaling(),
                "org_evolution_simulation": org_evolution_simulation(),
            },
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        sys.exit(0)
    print_report()
