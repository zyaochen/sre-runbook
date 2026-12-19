#!/usr/bin/env python3
"""Recompute the reliability arithmetic used in the book (SRE-28 lists every formula).

  python3 tools/arith.py budget 99.9                     # allowed bad time per 30 days
  python3 tools/arith.py burn 99.9 1.44                  # burn rate of a 1.44% error rate
  python3 tools/arith.py series 99.9 99.9 99.95          # hard dependencies in series
  python3 tools/arith.py parallel 99.5 99.5              # independent replicas in parallel
  python3 tools/arith.py kofn 3 2 99                     # 2 of 3 must be up, each 99%
  python3 tools/arith.py common 2 1 0.5                  # n replicas, p% down, of which c% together
  python3 tools/arith.py slice 99.9 1024                 # every one of n hosts must be up
  python3 tools/arith.py fanout 1 100                    # 1% slow leaves, fan-out 100
  python3 tools/arith.py mm1 10 90                       # M/M/1, S = 10 ms at 90% busy
  python3 tools/arith.py little 1000 0.1                 # L = lambda * W
  python3 tools/arith.py headroom 3                      # max steady utilization, 3 zones
  python3 tools/arith.py retry 3 3                       # 3 tries more per layer, 3 layers
  python3 tools/arith.py throttle 1000 400 2             # requests, accepts, K: client reject share
  python3 tools/arith.py canary 6000 0.1 0.2             # Poisson z, n requests, p0%, p1%
  python3 tools/arith.py twosample 12 6000 594 594000    # pooled z, x1 n1 x2 n2
  python3 tools/arith.py samplesize 0.1 0.2              # power-based minimum N
  python3 tools/arith.py zero 10                         # no failure in n trials: upper bound
  python3 tools/arith.py falsepos 0.135 20               # alpha%, m checks: any false alarm
  python3 tools/arith.py precision 1440000 0.1 4.5       # checks/day, alpha%, true hits/day
  python3 tools/arith.py wait 120 180                    # uniform poll interval [a, b]: mean wait
  python3 tools/arith.py sampling 1 1000                 # rate%, true count: relative error
  python3 tools/arith.py quorum 5 1                      # n members, each p% down
  python3 tools/arith.py mttr 316 100                    # sigma, incidents per group
  python3 tools/arith.py avail 500 0.5                   # MTBF, MTTR (same unit)
  python3 tools/arith.py conflict 0.1 1                  # writes/s per key, replication lag (s)
  python3 tools/arith.py rpo 2000 5                      # writes/s, replication lag (s)
  python3 tools/arith.py run 29                          # execute calc/29.py (or 30–32 / all)

Percentages are given as percent (99.9 means 0.999). Standard library only.
"""

import math
import subprocess
import sys
from pathlib import Path
from statistics import NormalDist

Z = NormalDist()
ROOT = Path(__file__).resolve().parent.parent


def budget_minutes(slo, days=30):
    return (1 - slo) * days * 24 * 60


def burn_rate(error_rate, slo):
    return error_rate / (1 - slo)


def series(avails):
    return math.prod(avails)


def parallel(avails):
    return 1 - math.prod(1 - a for a in avails)


def k_of_n(n, k, a):
    """Probability that at least k of n independent members are up."""
    return sum(math.comb(n, j) * a**j * (1 - a) ** (n - j) for j in range(k, n + 1))


def common_cause(n, u, c):
    """Unavailability of n replicas, each down with probability u, a share c of it shared by all."""
    q = (u - c) / (1 - c)
    return c + (1 - c) * q**n


def fanout(p, n):
    """Share of requests that meet at least one slow leaf."""
    return 1 - (1 - p) ** n


def mm1_response(s, rho):
    if not 0 <= rho < 1:
        raise ValueError("utilization must be in [0, 1)")
    return s / (1 - rho)


def headroom(zones):
    """Highest steady utilization that survives the loss of one of `zones` equal zones."""
    return (zones - 1) / zones


def retry_amplification(extra_tries, layers):
    return (1 + extra_tries) ** layers


def client_reject(requests, accepts, k=2):
    """Adaptive throttling from the SRE book, Handling Overload."""
    return max(0.0, (requests - k * accepts) / (requests + 1))


def conflict(rate, lag):
    """P(another region writes the same key within the replication lag), Poisson writes."""
    return 1 - math.exp(-rate * lag)


def poisson_z(n, p0, p1):
    expected = n * p0
    return (n * p1 - expected) / math.sqrt(expected)


def two_sample_z(x1, n1, x2, n2):
    p = (x1 + x2) / (n1 + n2)
    return (x1 / n1 - x2 / n2) / math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))


def sample_size(p0, p1, alpha=0.00135, power=0.9):
    """NIST e-Handbook 7.2.4.2, one-sided test of a proportion against a known baseline."""
    za, zb = Z.inv_cdf(1 - alpha), Z.inv_cdf(power)
    return (
        (za * math.sqrt(p0 * (1 - p0)) + zb * math.sqrt(p1 * (1 - p1))) / abs(p1 - p0)
    ) ** 2


def zero_failure_bound(n, conf=0.95):
    """Exact one-sided upper bound after 0 failures in n trials, and the 3/n rule."""
    return 1 - (1 - conf) ** (1 / n), 3 / n


def false_positive(alpha, m):
    return 1 - (1 - alpha) ** m


def precision(checks, alpha, true_hits):
    """Share of fired alerts that are real when false positives come from every check."""
    fp = checks * alpha
    return fp, true_hits / (true_hits + fp)


def uniform_wait(a, b):
    """Mean wait for a random arrival when poll intervals are uniform on [a, b]: E[T^2] / 2E[T]."""
    return (a * a + a * b + b * b) / (3 * (a + b))


def sampling_rel_error(p, true_count):
    """Relative standard error of the 1/p estimate under independent sampling at rate p."""
    return math.sqrt((1 - p) / (p * true_count))


def quorum_loss(n, p):
    """Probability that a majority of n members, each down with probability p, is lost."""
    return 1 - k_of_n(n, n // 2 + 1, 1 - p)


def mttr_half_width(sigma, n, conf=0.90):
    """Half-width of the CI for the difference of two group means, n incidents each."""
    return Z.inv_cdf(0.5 + conf / 2) * sigma * math.sqrt(2 / n)


def availability(mtbf, mttr):
    return mtbf / (mtbf + mttr)


def pct(xs):
    return [float(x) / 100 for x in xs]


def run(cmd, a):
    if cmd == "run":
        target = a[0] if a else "all"
        calc_dir = ROOT / "calc"
        scripts = (
            sorted(calc_dir.glob("[0-9][0-9].py"))
            if target == "all"
            else [calc_dir / f"{int(target):02d}.py"]
        )
        out_chunks = []
        for p in scripts:
            if not p.is_file():
                raise ValueError(f"not found: {p}")
            res = subprocess.run(
                [sys.executable, str(p)], check=True, capture_output=True, text=True
            )
            if target == "all":
                out_chunks.append(f"--- {p.name} ---\n{res.stdout.rstrip()}")
            else:
                out_chunks.append(res.stdout.rstrip())
        return "\n".join(out_chunks)
    f = [float(x) for x in a]
    if cmd == "budget":
        m = budget_minutes(f[0] / 100)
        return f"30-day budget {m:.2f} min ({m / 60:.2f} h), per day {m / 30:.2f} min"
    if cmd == "burn":
        br = burn_rate(f[1] / 100, f[0] / 100)
        return f"burn rate {br:.2f}; 30-day budget gone in {720 / br:.1f} h; 1 h uses {br / 720:.2%}"
    if cmd == "series":
        return f"series availability {series(pct(a)):.5%}"
    if cmd == "parallel":
        return f"parallel availability {parallel(pct(a)):.7%}"
    if cmd == "kofn":
        return f"P(at least {int(f[1])} of {int(f[0])} up) = {k_of_n(int(f[0]), int(f[1]), f[2] / 100):.7%}"
    if cmd == "common":
        u = common_cause(int(f[0]), f[1] / 100, f[2] / 100)
        return f"unavailability {u:.6f}, availability {1 - u:.4%}"
    if cmd == "slice":
        return f"P(all {int(f[1])} hosts up) = {series([f[0] / 100] * int(f[1])):.2%}"
    if cmd == "fanout":
        return f"requests meeting a slow leaf {fanout(f[0] / 100, int(f[1])):.1%}"
    if cmd == "mm1":
        return f"mean response {mm1_response(f[0], f[1] / 100):.1f} (unit of S)"
    if cmd == "little":
        return f"in flight L = {f[0] * f[1]:.1f}"
    if cmd == "headroom":
        return f"max steady utilization {headroom(int(f[0])):.1%}"
    if cmd == "retry":
        return f"attempts per user request at the bottom {retry_amplification(int(f[0]), int(f[1]))}"
    if cmd == "throttle":
        return f"client-side reject share {client_reject(f[0], f[1], f[2]):.1%}"
    if cmd == "canary":
        return f"Poisson z = {poisson_z(f[0], f[1] / 100, f[2] / 100):.2f}"
    if cmd == "twosample":
        return f"pooled z = {two_sample_z(*f):.2f}"
    if cmd == "samplesize":
        return f"minimum requests {round(sample_size(f[0] / 100, f[1] / 100)):,}"
    if cmd == "zero":
        exact, rule = zero_failure_bound(int(f[0]))
        return f"95% upper bound {exact:.1%} (rule of three {rule:.1%})"
    if cmd == "falsepos":
        return (
            f"P(at least one false alarm) = {false_positive(f[0] / 100, int(f[1])):.2%}"
        )
    if cmd == "precision":
        fp, prec = precision(f[0], f[1] / 100, f[2])
        return f"false alarms {fp:,.0f}, real share of alerts {prec:.2%}"
    if cmd == "wait":
        return f"mean wait {uniform_wait(f[0], f[1]):.1f}, worst {f[1]:.0f}"
    if cmd == "sampling":
        return f"relative standard error {sampling_rel_error(f[0] / 100, f[1]):.1%}"
    if cmd == "quorum":
        return f"P(majority lost) = {quorum_loss(int(f[0]), f[1] / 100):.3g}"
    if cmd == "mttr":
        return (
            f"90% half-width of the difference {mttr_half_width(f[0], int(f[1])):.1f}"
        )
    if cmd == "avail":
        return f"availability {availability(f[0], f[1]):.4%}"
    if cmd == "conflict":
        return f"P(conflict per write) = {conflict(f[0], f[1]):.2%}"
    if cmd == "rpo":
        return f"writes lost at most {f[0] * f[1]:,.0f}"
    raise KeyError(cmd)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    try:
        print(run(argv[0], argv[1:]))
    except KeyError:
        print(f"unknown command {argv[0]!r}\n{__doc__}")
        return 2
    except (IndexError, ValueError, ZeroDivisionError) as e:
        print(f"bad arguments for {argv[0]}: {e}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
