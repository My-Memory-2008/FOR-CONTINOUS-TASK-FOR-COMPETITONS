#!/usr/bin/env python3
"""Generate a stratified benchmark corpus for CF 2291A.

Standalone on purpose — does NOT import optimizer.py, so an LLM edit
that breaks optimizer cannot also break corpus generation.

Deterministic: same (family, seed) -> byte-identical .in file, every time.
Run from repo root:  python3 gen_corpus.py
"""
import json
import os
import random

CORPUS_DIR = "bench_tests"
FAMILIES = [
    "pure_gain", "pure_cost", "risk_heavy", "budget_critical",
    "dense_dag", "tight_window", "small_N", "uniform",
]
SEEDS_PER_FAMILY = 8          # 8 * 8 = 64 files total


def family_params(family):
    p = {
        "N_min": 40, "N_max": 200,
        "S_density": 0.30, "S_max": 100.0,
        "R_density": 0.30, "R_max": 1.0,
        "dag_density": 0.005,
        "window_slack": 0.30,
        "budget_factor": 1.7,
        "Q_range": (0, 100),
        "O_range": (1, 50000),
        "pin_range": (1, 10000),
        "pout_range": (1, 10000),
    }
    if family == "pure_gain":
        p.update(S_density=0.50, S_max=100.0,
                 R_density=0.10, R_max=0.3,
                 budget_factor=3.0)
    elif family == "pure_cost":
        p.update(S_density=0.15, S_max=30.0,
                 R_density=0.10, R_max=0.3,
                 budget_factor=1.15)
    elif family == "risk_heavy":
        p.update(S_density=0.30, S_max=60.0,
                 R_density=0.90, R_max=1.0)
    elif family == "budget_critical":
        p.update(S_density=0.20, S_max=60.0,
                 R_density=0.20, R_max=0.5,
                 budget_factor=1.05)
    elif family == "dense_dag":
        p.update(dag_density=0.05, N_min=30, N_max=120)
    elif family == "tight_window":
        p.update(window_slack=0.05, N_min=40, N_max=150)
    elif family == "small_N":
        p.update(N_min=2, N_max=16,
                 S_density=0.60, R_density=0.60,
                 budget_factor=1.8)
    # "uniform" uses base defaults
    return p


def gen_instance(family, seed):
    fam_idx = FAMILIES.index(family)
    rng = random.Random(seed * 1000 + fam_idx + 1)
    p = family_params(family)

    N = rng.randint(p["N_min"], p["N_max"])
    if N < 2:
        N = 2

    Q    = [rng.randint(*p["Q_range"])    for _ in range(N)]
    O    = [rng.randint(*p["O_range"])    for _ in range(N)]
    pin  = [rng.randint(*p["pin_range"])  for _ in range(N)]
    pout = [rng.randint(*p["pout_range"]) for _ in range(N)]

    # Ground truth = Smith order (ascending O_i / pin_i).
    order  = sorted(range(N), key=lambda i: O[i] / pin[i])
    pos_gt = {v: k for k, v in enumerate(order)}

    S = [[0.0] * N for _ in range(N)]
    for a in range(N):
        for b in range(N):
            if a != b and rng.random() < p["S_density"]:
                S[a][b] = round(rng.uniform(0.0, p["S_max"]), 3)

    R = [[0.0] * N for _ in range(N)]
    for a in range(N):
        for b in range(N):
            if a != b and rng.random() < p["R_density"]:
                R[a][b] = round(rng.uniform(0.0, p["R_max"]), 3)

    # DAG consistent with ground-truth order.
    edges = set()
    max_possible = N * (N - 1) // 2
    target = min(max_possible, int(p["dag_density"] * max_possible))
    attempts, cap = 0, max(target * 30, 200)
    while len(edges) < target and attempts < cap:
        attempts += 1
        a = rng.randrange(N)
        b = rng.randrange(N)
        if a == b:
            continue
        u, v = (a, b) if pos_gt[a] < pos_gt[b] else (b, a)
        edges.add((u, v))
    edges = sorted(edges)

    # Windows around ground-truth position.
    slack = max(0, int(p["window_slack"] * N))
    winL, winR = [0] * N, [0] * N
    for v in range(N):
        k = pos_gt[v]
        winL[v] = max(0, k - slack)
        winR[v] = min(N - 1, k + slack)

    # Budget: guarantee ground truth is feasible, then tighten per family.
    L0 = rng.randint(10, 500)
    T, cost_gt = L0, 0.0
    for v in order:
        cost_gt += pin[v] * T + pout[v] * O[v]
        T += O[v]
    B = int(cost_gt * p["budget_factor"]) + rng.randint(1000, 50000)
    B = max(1, min(10 ** 15, B))

    return dict(N=N, L0=L0, B=B,
                Q=Q, O=O, pin=pin, pout=pout,
                S=S, R=R, edges=edges, winL=winL, winR=winR)


def write_instance(path, inst):
    N = inst["N"]
    out = []
    out.append(f"{N} {inst['L0']} {inst['B']}")
    for i in range(N):
        out.append(f"{inst['Q'][i]} {inst['O'][i]} "
                   f"{inst['pin'][i]} {inst['pout'][i]}")
    for i in range(N):
        out.append(" ".join(f"{inst['S'][i][j]:.3f}" for j in range(N)))
    for i in range(N):
        out.append(" ".join(f"{inst['R'][i][j]:.3f}" for j in range(N)))
    out.append(str(len(inst["edges"])))
    for u, v in inst["edges"]:
        out.append(f"{u + 1} {v + 1}")
    for i in range(N):
        out.append(f"{inst['winL'][i] + 1} {inst['winR'][i] + 1}")
    with open(path, "w") as f:
        f.write("\n".join(out) + "\n")


def main():
    os.makedirs(CORPUS_DIR, exist_ok=True)
    manifest = {
        "families": FAMILIES,
        "seeds_per_family": SEEDS_PER_FAMILY,
        "tests": [],
    }
    n_written = 0
    for fam in FAMILIES:
        for seed in range(SEEDS_PER_FAMILY):
            inst = gen_instance(fam, seed)
            fname = f"{fam}_{seed}.in"
            path = os.path.join(CORPUS_DIR, fname)
            write_instance(path, inst)
            manifest["tests"].append({
                "file": path,
                "family": fam,
                "seed": seed,
                "N": inst["N"],
            })
            n_written += 1
    mpath = os.path.join(CORPUS_DIR, "manifest.json")
    with open(mpath, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"wrote {n_written} instances to {CORPUS_DIR}/")
    print(f"manifest: {mpath}")


if __name__ == "__main__":
    main()
