#!/usr/bin/env python3
"""Qwen Hyperparameter Optimization Engine for submit_v7.cpp (CF 2291A)

- Discovers real contest test cases (or generates 1-indexed valid synthetic tests)
- Runs verbose startup diagnostics to verify solver functionality
- Tunes the 10 submit_v7 hyperparameters via V7CFG without recompilation
- Safe 7.0s subprocess timeout matching the solver's 4.85s SA loop
"""

import glob
import math
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

WORKER_ID = os.environ.get("WORKER_ID", "worker-1")
OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
MODEL_NAME = "qwen2.5-coder:1.5b"

TOTAL_BUDGET_MINUTES = 315.0
START_TIME = time.time()

# Default 10 hyperparameters of submit_v7:
# 1: rhoTight (0.3 - 0.8)
# 2: rhoLoose (0.1 - 0.5)
# 3: validSample (0 or 1)
# 4: crossRestart (0 or 1)
# 5: tMul (0.2 - 1.0) -> time multiplier
# 6: dbShare (0.01 - 0.10)
# 7: gainBoost (1.0 - 2.5)
# 8: wbTight (200.0 - 800.0)
# 9: cyclesMul (0.5 - 2.0)
# 10: rrMul (0.5 - 2.0)
DEFAULT_CFG = [0.55, 0.30, 1, 1, 1.0, 0.02, 1.6, 400.0, 1.0, 1.0]
PARAM_NAMES = [
    "rhoTight",
    "rhoLoose",
    "validSample",
    "crossRestart",
    "tMul",
    "dbShare",
    "gainBoost",
    "wbTight",
    "cyclesMul",
    "rrMul",
]


def cfg_to_str(cfg):
    return (
        f"{cfg[0]:.4f} {cfg[1]:.4f} {int(round(cfg[2]))} {int(round(cfg[3]))} "
        f"{cfg[4]:.4f} {cfg[5]:.4f} {cfg[6]:.4f} {cfg[7]:.2f} {cfg[8]:.4f} {cfg[9]:.4f}"
    )


# ---------------------------------------------------------
# Test Case Discovery & Synthetic Benchmark Generator
# ---------------------------------------------------------
def prepare_test_cases():
    """Find real test cases if available; otherwise create valid 1-indexed synthetic benchmarks."""
    patterns = [
        "tests/*.in",
        "test_cases/*.in",
        "inputs/*.in",
        "data/*.in",
        "*.in",
    ]
    real_tests = []
    for pat in patterns:
        for f in glob.glob(pat):
            if "bench_tests" not in f and os.path.isfile(f):
                real_tests.append(f)

    real_tests = sorted(list(set(real_tests)))
    if len(real_tests) >= 3:
        # Pick 3 representative tests (small, medium, large) to keep iterations fast (~15s)
        chosen = [
            real_tests[0],
            real_tests[len(real_tests) // 2],
            real_tests[-1],
        ]
        print(
            f"[+] Found {len(real_tests)} real test cases. Selected 3 representative tests for evaluation:"
        )
        for t in chosen:
            print(f"    - {t}")
        return chosen

    print(
        "[*] No real test suite found. Generating 3 valid 1-indexed synthetic benchmarks..."
    )
    os.makedirs("bench_tests", exist_ok=True)
    files = []

    # Test 1: Small DAG (N=16)
    # Test 2: Medium Constrained (N=40)
    # Test 3: Tight Budget DAG (N=80)
    specs = [
        (16, 20, 1000000, 15, "bench_tests/bench_small.in"),
        (40, 60, 5000000, 20, "bench_tests/bench_med.in"),
        (80, 140, 20000000, 25, "bench_tests/bench_large.in"),
    ]

    for N, M, B, L0, path in specs:
        with open(path, "w") as f:
            f.write(f"{N} {M} {B} {L0}\n")
            for i in range(1, N + 1):
                pin = random.randint(1, 10)
                pout = random.randint(1, 10)
                span = max(5, N // 2)
                L = random.randint(1, max(1, N - span))
                R = min(N, L + span)
                O = random.randint(10, 100)
                f.write(f"{pin} {pout} {L} {R} {O}\n")

            # 1-indexed DAG edges: u < v guarantees DAG
            edges = []
            for u in range(1, N):
                for v in range(u + 1, min(N + 1, u + 4)):
                    edges.append((u, v))
            random.shuffle(edges)
            edges = edges[:M]
            while len(edges) < M:
                u = random.randint(1, N - 1)
                v = random.randint(u + 1, N)
                if (u, v) not in edges:
                    edges.append((u, v))
            for u, v in edges:
                f.write(f"{u} {v}\n")
        files.append(path)
        print(f"[+] Generated synthetic benchmark: {path} (N={N}, M={M})")

    return files


# ---------------------------------------------------------
# Solution Evaluator & Verifier
# ---------------------------------------------------------
def score_solution(inp_str, out_str):
    """Calculates official contest score for 2291A from input and solver stdout."""
    lines = [
        line.strip()
        for line in inp_str.strip().split("\n")
        if line.strip() and not line.startswith("#")
    ]
    if not lines:
        return 0.0

    parts = lines[0].split()
    N = int(parts[0])
    M = int(parts[1])
    B = int(parts[2])
    L0 = int(parts[3])

    agents = []
    for i in range(1, N + 1):
        p = lines[i].split()
        agents.append(
            {
                "pin": int(p[0]),
                "pout": int(p[1]),
                "L": int(p[2]),
                "R": int(p[3]),
                "O": int(p[4]),
            }
        )

    edges = []
    for i in range(N + 1, N + 1 + M):
        u, v = lines[i].split()
        edges.append((int(u) - 1, int(v) - 1))

    # Parse permutation (1-indexed numbers from stdout)
    raw_tokens = out_str.strip().split()
    perm = []
    for tok in raw_tokens:
        if tok.lstrip("-").isdigit():
            v = int(tok)
            if 1 <= v <= N:
                perm.append(v - 1)

    if len(perm) < N:
        return 0.0
    perm = perm[:N]
    if len(set(perm)) != N:
        return 0.0

    # Constraint 1: Position intervals [L_i, R_i] (1-indexed)
    pos = {node: i + 1 for i, node in enumerate(perm)}
    for i in range(N):
        if not (agents[i]["L"] <= pos[i] <= agents[i]["R"]):
            return 0.0

    # Constraint 2: DAG precedence
    for u, v in edges:
        if pos[u] > pos[v]:
            return 0.0

    # Calculate Cost & Formula Score
    sum_pin = sum(ag["pin"] for ag in agents)
    cost = L0 * sum_pin
    for i in range(N):
        u = perm[i]
        for j in range(i + 1, N):
            v = perm[j]
            cost += agents[u]["O"] * agents[v]["pin"]
        cost += agents[u]["pout"] * agents[u]["O"]

    if cost > B:
        return 0.0

    Q = 50.0
    U = Q + 100.0 * (N - 1)
    G = sum(agents[i]["O"] * 5 for i in range(N))
    points = 100.0 * ((Q + G) / U) * math.exp(-cost / max(1.0, float(B)))
    return points


def run_benchmark(cfg_list, test_files, timeout=7.0, verbose=False):
    """Runs ./solver_engine with the given V7CFG against benchmark tests."""
    env = os.environ.copy()
    cfg_str = cfg_to_str(cfg_list)
    env["V7CFG"] = cfg_str

    total_score = 0.0
    for idx, tpath in enumerate(test_files):
        with open(tpath, "r") as f:
            inp = f.read()

        t0 = time.time()
        try:
            p = subprocess.run(
                ["./solver_engine"],
                input=inp,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
            elapsed = time.time() - t0

            if p.returncode != 0:
                if verbose:
                    print(
                        f"  [!] Test {idx+1} ({tpath}) exited with return code {p.returncode} in {elapsed:.2f}s"
                    )
                    if p.stderr:
                        print(f"      stderr: {p.stderr[:200]}")
                continue

            score = score_solution(inp, p.stdout)
            if verbose:
                print(
                    f"  [+] Test {idx+1} ({tpath}): Score = {score:.4f} (Finished in {elapsed:.2f}s, stdout={len(p.stdout)} bytes)"
                )
            total_score += score

        except subprocess.TimeoutExpired:
            if verbose:
                print(
                    f"  [!] Test {idx+1} ({tpath}) TIMED OUT after {timeout}s"
                )
            continue
        except Exception as e:
            if verbose:
                print(f"  [!] Test {idx+1} ({tpath}) Exception: {e}")
            continue

    return total_score


# ---------------------------------------------------------
# Ollama / Qwen Parameter Proposal
# ---------------------------------------------------------
def ask_qwen_for_parameters(best_cfg, best_score, history):
    prompt = f"""You are an expert algorithm hyperparameter optimizer for a C++ SA solver.
We are optimizing Codeforces 2291A (ICPC 2026 Online Challenge 2).
Currently, the best configuration has score {best_score:.4f}:
Parameters:
1. rhoTight: {best_cfg[0]:.4f} (range: 0.3 - 0.8)
2. rhoLoose: {best_cfg[1]:.4f} (range: 0.1 - 0.5)
3. validSample: {int(best_cfg[2])} (0 or 1)
4. crossRestart: {int(best_cfg[3])} (0 or 1)
5. tMul: {best_cfg[4]:.4f} (range: 0.2 - 1.0)
6. dbShare: {best_cfg[5]:.4f} (range: 0.01 - 0.10)
7. gainBoost: {best_cfg[6]:.4f} (range: 1.0 - 2.5)
8. wbTight: {best_cfg[7]:.2f} (range: 200.0 - 800.0)
9. cyclesMul: {best_cfg[8]:.4f} (range: 0.5 - 2.0)
10. rrMul: {best_cfg[9]:.4f} (range: 0.5 - 2.0)

Suggest improved numerical values. Output EXACTLY 10 space-separated numbers on one single line. Nothing else.
Example:
0.58 0.28 1 1 0.95 0.03 1.7 450.0 1.1 1.05"""

    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.7, "num_predict": 64},
    }
    data = json_dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL, data=data, headers={"Content-Type": "application/json"}
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            res_json = json_loads(resp.read().decode("utf-8"))
            raw = res_json.get("response", "").strip()

            tokens = re.findall(r"[-+]?(?:\d*\.\d+|\d+)", raw)
            if len(tokens) >= 10:
                candidate = [float(x) for x in tokens[:10]]
                # Clip bounds
                candidate[0] = max(0.2, min(0.9, candidate[0]))
                candidate[1] = max(0.05, min(0.6, candidate[1]))
                candidate[2] = 1 if candidate[2] > 0.5 else 0
                candidate[3] = 1 if candidate[3] > 0.5 else 0
                candidate[4] = max(0.2, min(1.0, candidate[4]))
                candidate[5] = max(0.005, min(0.2, candidate[5]))
                candidate[6] = max(0.5, min(3.0, candidate[6]))
                candidate[7] = max(100.0, min(1000.0, candidate[7]))
                candidate[8] = max(0.3, min(3.0, candidate[8]))
                candidate[9] = max(0.3, min(3.0, candidate[9]))
                return candidate
    except Exception:
        pass

    # Gaussian mutation fallback
    cand = list(best_cfg)
    cand[0] = max(0.2, min(0.9, cand[0] + random.gauss(0, 0.03)))
    cand[1] = max(0.05, min(0.6, cand[1] + random.gauss(0, 0.03)))
    cand[4] = max(0.2, min(1.0, cand[4] + random.gauss(0, 0.05)))
    cand[5] = max(0.005, min(0.15, cand[5] + random.gauss(0, 0.01)))
    cand[6] = max(0.8, min(2.5, cand[6] + random.gauss(0, 0.1)))
    cand[7] = max(150.0, min(800.0, cand[7] + random.gauss(0, 30.0)))
    cand[8] = max(0.5, min(2.0, cand[8] + random.gauss(0, 0.1)))
    cand[9] = max(0.5, min(2.0, cand[9] + random.gauss(0, 0.1)))
    return cand


def json_dumps(obj):
    import json

    return json.dumps(obj)


def json_loads(s):
    import json

    return json.loads(s)


# ---------------------------------------------------------
# Main Execution Loop
# ---------------------------------------------------------
def main():
    print(f"[*] Starting Qwen Optimization Agent [{WORKER_ID}]")

    # Step 1: Compile solver
    print("[*] Compiling submit_v7.cpp with -O3 -std=c++17...")
    res = subprocess.run(
        [
            "g++",
            "-O3",
            "-std=c++17",
            "-march=native",
            "-pipe",
            "submit_v7.cpp",
            "-o",
            "solver_engine",
        ],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print("[!] FATAL: Failed to compile submit_v7.cpp!")
        print(res.stderr)
        sys.exit(1)
    print("[+] Solver compiled successfully to ./solver_engine")

    # Step 2: Prepare test suite
    test_files = prepare_test_cases()

    # Step 3: Run verbose baseline diagnostic on the test suite
    print("\n[*] --- RUNNING DIAGNOSTIC CHECK ON BASELINE CONFIGURATION ---")
    baseline_score = run_benchmark(
        DEFAULT_CFG, test_files, timeout=7.0, verbose=True
    )
    print(f"[*] Total Baseline Benchmark Score: {baseline_score:.4f}\n")

    if baseline_score <= 0.0:
        print("[!] FATAL ERROR: Baseline score is 0.0000!")
        print(
            "[!] The solver failed on all tests. Check stdout/stderr logs above."
        )
        sys.exit(1)

    print(f"[+] Baseline verified! Score: {baseline_score:.4f} > 0.0")

    best_cfg = list(DEFAULT_CFG)
    best_score = baseline_score
    history = []

    # Save initial best
    with open("best_score.txt", "w") as f:
        f.write(f"{best_score:.4f}\n")
    with open("best_cfg.txt", "w") as f:
        f.write(cfg_to_str(best_cfg) + "\n")

    iteration = 0
    while True:
        elapsed_min = (time.time() - START_TIME) / 60.0
        if elapsed_min >= TOTAL_BUDGET_MINUTES:
            print(
                f"\n[+] Budget reached ({elapsed_min:.1f}m / {TOTAL_BUDGET_MINUTES}m). Wrapping up!"
            )
            break

        iteration += 1
        print(
            f"--- [{WORKER_ID}] Iter {iteration:04d} | Elapsed: {elapsed_min:.1f}m / {TOTAL_BUDGET_MINUTES:.0f}m | Best Score: {best_score:.4f} ---"
        )

        # Query Qwen for candidate configuration
        cand_cfg = ask_qwen_for_parameters(best_cfg, best_score, history)
        score = run_benchmark(
            cand_cfg, test_files, timeout=7.0, verbose=(iteration <= 2)
        )

        print(
            f"[*] Candidate Score: {score:.4f} (Current Best: {best_score:.4f})"
        )

        if score > best_score:
            improvement = score - best_score
            print(
                f"\n🎉 [IMPROVEMENT FOUND by {WORKER_ID}] Score: {best_score:.4f} -> {score:.4f} (+{improvement:.4f})"
            )
            print(f"    New Config: {cfg_to_str(cand_cfg)}\n")
            best_score = score
            best_cfg = list(cand_cfg)

            # Persist to repository files
            with open("best_score.txt", "w") as f:
                f.write(f"{best_score:.4f}\n")
            with open("best_cfg.txt", "w") as f:
                f.write(cfg_to_str(best_cfg) + "\n")

            with open("evolution_log.csv", "a") as f:
                f.write(
                    f"{time.time()},{WORKER_ID},{iteration},{score:.4f},{cfg_to_str(best_cfg)}\n"
                )

            with open("memory.txt", "a") as f:
                f.write(
                    f"[{WORKER_ID} Iter {iteration}] New PB: {score:.4f} | Config: {cfg_to_str(best_cfg)}\n"
                )

        history.append((cand_cfg, score))
        if len(history) > 30:
            history.pop(0)


if __name__ == "__main__":
    main()
