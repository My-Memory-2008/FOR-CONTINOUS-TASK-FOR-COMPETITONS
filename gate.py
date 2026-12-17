#!/usr/bin/env python3
"""Pre-commit gate: verify the optimizer left valid, runnable state.

Runs after optimizer.py, before the git-commit step.
Exit 0 -> proceed to commit
Exit 1 -> roll state files back with `git checkout --` and fail the job;
          the commit step is skipped, so the repo stays on last-good state.
"""
import json
import math
import os
import subprocess
import sys

BEST_SOURCE = "best_source.cpp"
BEST_SCORE = "best_score.txt"
BEST_CFG = "best_cfg.txt"
CHAMPION = "champion.json"

# Minimum acceptable score on the two statement examples (99% of optimum).
EXAMPLE_FLOORS = {
    "example1.in": 14.07149 * 0.99,
    "example2.in": 0.18363 * 0.99,
}

# Files the commit step will touch; revert all of these on gate failure.
STATE_FILES = [
    "champion.json", "best_score.txt", "best_cfg.txt",
    "best_source.cpp", "evolution_log.csv",
    "memory/playbook.md", "memory/scoreboard.json",
    "memory/rejected.log",
]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def check_state():
    for f in (CHAMPION, BEST_SCORE, BEST_CFG):
        if not os.path.exists(f):
            print(f"gate: FAIL {f} missing")
            return False
    try:
        with open(CHAMPION) as fh:
            ch = json.load(fh)
    except Exception as e:
        print(f"gate: FAIL champion.json unparseable: {e}")
        return False
    cfg = ch.get("cfg")
    if not isinstance(cfg, list) or len(cfg) != 10:
        print(f"gate: FAIL champion.json cfg shape: {type(cfg).__name__} "
              f"len={len(cfg) if hasattr(cfg, '__len__') else '?'}")
        return False
    for i, v in enumerate(cfg):
        if not isinstance(v, (int, float)):
            print(f"gate: FAIL cfg[{i}]={v!r} is not numeric")
            return False
    print(f"gate: champion score={ch.get('score')} worker={ch.get('worker')}")
    return True


def compile_source():
    if not os.path.exists(BEST_SOURCE):
        print(f"gate: FAIL {BEST_SOURCE} missing")
        return None
    exe = "./gate_engine"
    r = run(["g++", "-O3", "-std=c++17", "-march=x86-64-v3",
             BEST_SOURCE, "-o", exe])
    if r.returncode != 0:
        print("gate: FAIL compile:")
        print(r.stderr[:1000])
        return None
    return exe


def parse_in(text):
    def F(s):
        return float(s)

    def I(s):
        return int(round(float(s)))

    t = text.split()
    p = [0]

    def take():
        i = p[0]
        p[0] += 1
        return t[i]

    N = I(take())
    L0 = F(take())
    B = F(take())
    Q, O, pin, pout = [], [], [], []
    for _ in range(N):
        Q.append(F(take()))
        O.append(F(take()))
        pin.append(F(take()))
        pout.append(F(take()))
    S = [[F(take()) for _ in range(N)] for _ in range(N)]
    R = [[F(take()) for _ in range(N)] for _ in range(N)]
    M = I(take())
    edges = [(I(take()) - 1, I(take()) - 1) for _ in range(M)]
    wl, wr = [], []
    for _ in range(N):
        wl.append(I(take()) - 1)
        wr.append(I(take()) - 1)
    return dict(N=N, L0=L0, B=B, Q=Q, O=O, pin=pin, pout=pout,
                S=S, R=R, edges=edges, wl=wl, wr=wr)


def score(inst, out):
    N = inst["N"]
    toks = out.split()
    if len(toks) != N:
        return 0.0, f"emitted {len(toks)} ids, expected {N}"
    try:
        perm = [int(x) - 1 for x in toks]
    except ValueError:
        return 0.0, "non-integer token"
    if sorted(perm) != list(range(N)):
        return 0.0, "not a permutation"
    pos = {v: k for k, v in enumerate(perm)}
    for u, v in inst["edges"]:
        if pos[u] >= pos[v]:
            return 0.0, f"precedence {u+1}->{v+1}"
    for k, v in enumerate(perm):
        if k < inst["wl"][v] or k > inst["wr"][v]:
            return 0.0, f"window {v+1}"
    cost, T = 0.0, inst["L0"]
    for v in perm:
        cost += inst["pin"][v] * T + inst["pout"][v] * inst["O"][v]
        T += inst["O"][v]
    if cost > inst["B"] + 1e-6:
        return 0.0, f"budget {cost:.1f}>{inst['B']:.1f}"
    G = sum(inst["S"][perm[k]][perm[k + 1]] for k in range(N - 1))
    E = sum(inst["R"][perm[k]][perm[k + 1]] for k in range(N - 1))
    Qs = sum(inst["Q"][v] for v in perm)
    U = Qs + 100.0 * (N - 1)
    qual = 1.0 if U == 0 else (Qs + G) / U
    pts = 100.0 * qual * math.exp(-cost / inst["B"]) * math.exp(-0.002 * E)
    return pts, f"cost={cost:.0f} G={G:.1f} E={E:.3f}"


def score_examples(exe):
    checked = 0
    for name, floor in EXAMPLE_FLOORS.items():
        path = os.path.join("tests", name)
        if not os.path.exists(path):
            print(f"gate: {name} absent, skipping example check")
            continue
        checked += 1
        try:
            r = subprocess.run([exe], input=open(path).read(),
                               capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            print(f"gate: FAIL {name} timed out (30 s)")
            return False
        pts, why = score(parse_in(open(path).read()), r.stdout)
        print(f"gate: {name} score={pts:.5f} floor={floor:.5f} [{why}]")
        if pts < floor:
            print(f"gate: FAIL {name} below floor")
            return False
    if checked == 0:
        print("gate: WARN no example tests present, "
              "compile-only gate")
    return True


def revert_state():
    print("gate: reverting state files")
    for f in STATE_FILES:
        if not os.path.exists(f):
            continue
        r = run(["git", "checkout", "--", f])
        if r.returncode != 0:
            # file not yet tracked (first run) — remove it
            try:
                os.remove(f)
            except OSError:
                pass


def main():
    if not check_state():
        revert_state()
        sys.exit(1)

    exe = compile_source()
    if exe is None:
        revert_state()
        sys.exit(1)

    if not score_examples(exe):
        revert_state()
        sys.exit(1)

    print("gate: PASS")
    sys.exit(0)


if __name__ == "__main__":
    main()
