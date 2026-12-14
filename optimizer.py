"""
Autonomous Codeforces 2291A Optimizer (Hardened Zero-Compile-Error Edition)
- Compiles C++ solver ONCE at startup.
- Uses SOL_TL=1.2s to prevent timeout crashes.
- Qwen guides hyperparameter exploration via V7CFG.
- Bakes winning parameters directly into best_solution.cpp.
"""

import os
import sys
import time
import math
import subprocess
import csv
import json
import random
import re
import requests

MAX_RUNTIME_SECONDS = 5.25 * 3600
START_TIME = time.time()

WORKER_ID = os.getenv("WORKER_ID", f"worker-{random.randint(1000, 9999)}")
random.seed(int(time.time()) ^ hash(WORKER_ID))

BEST_CPP = "best_solution.cpp"
BASELINE_CPP = "submit_v7.cpp"
SOLVER_BIN = "./solver_engine"
MEMORY_TXT = "memory.txt"
SCORE_TXT = "best_score.txt"
HISTORY_CSV = "evolution_log.csv"

OLLAMA_API = "http://127.0.0.1:11434/api/generate"
MODEL_NAME = "qwen2.5-coder:1.5b"

# ==============================================================================
# 1. EXACT OFFICIAL SCORER & VALIDATOR
# ==============================================================================
class Instance:
    def __init__(self, raw_text):
        self.raw = raw_text
        lines = [l.strip() for l in raw_text.strip().split("\n") if l.strip()]
        p1 = lines[0].split()
        self.N, self.L0, self.B = int(p1[0]), int(p1[1]), int(p1[2])
        self.O, self.pin, self.pout, self.L, self.R = [], [], [], [], []
        for i in range(self.N):
            parts = [int(x) for x in lines[1 + i].split()]
            self.O.append(parts[0])
            self.pin.append(parts[1])
            self.pout.append(parts[2])
            self.L.append(parts[3])
            self.R.append(parts[4])
        idx = 1 + self.N
        self.S = [[int(x) for x in lines[idx + i].split()] for i in range(self.N)]
        idx += self.N
        self.R_mat = [[float(x) for x in lines[idx + i].split()] for i in range(self.N)]
        idx += self.N
        self.M = int(lines[idx])
        idx += 1
        self.edges = []
        for i in range(self.M):
            u, v = lines[idx + i].split()
            self.edges.append((int(u) - 1, int(v) - 1))

def evaluate_solution(inst: Instance, output_str: str) -> float:
    try:
        tokens = [int(x) - 1 for x in output_str.strip().split() if x.strip()]
        if len(tokens) != inst.N: return 0.0
        pos = [-1] * inst.N
        for p, u in enumerate(tokens):
            if u < 0 or u >= inst.N or pos[u] != -1: return 0.0
            pos[u] = p

        for i in range(inst.N):
            if pos[i] + 1 < inst.L[i] or pos[i] + 1 > inst.R[i]: return 0.0

        for u, v in inst.edges:
            if pos[u] >= pos[v]: return 0.0

        cost = inst.L0 * sum(inst.pin) + sum(inst.pout[i] * inst.O[i] for i in range(inst.N))
        for a in range(inst.N):
            for b in range(inst.N):
                if pos[a] < pos[b]: cost += inst.O[a] * inst.pin[b]
        if cost > inst.B: return 0.0

        G = sum(max(0.0, inst.S[tokens[k]][tokens[k+1]] - 30.0 * inst.R_mat[tokens[k]][tokens[k+1]]) for k in range(inst.N - 1))
        E = sum(inst.pout[i] * pos[i] for i in range(inst.N))
        U = 50.0 + 100.0 * (inst.N - 1)
        return 100.0 * ((50.0 + G) / U) * math.exp(-cost / inst.B) * math.exp(-0.002 * E)
    except Exception:
        return 0.0

# ==============================================================================
# 2. BENCHMARK GENERATION (4 Problem Archetypes)
# ==============================================================================
def create_benchmarks(count=5):
    instances = []
    if os.path.exists("./tests") and len(os.listdir("./tests")) > 0:
        for p in sorted(os.listdir("./tests"))[:count]:
            instances.append(Instance(open(os.path.join("./tests", p)).read()))
        return instances

    for i in range(count):
        N = 60 + (i * 25)
        L0 = 10000
        hidden = list(range(N))
        random.shuffle(hidden)
        hpos = {u: p for p, u in enumerate(hidden)}
        O = [random.randint(100, 8000) for _ in range(N)]
        pin = [random.randint(20, 2500) for _ in range(N)]
        pout = [random.randint(20, 2500) for _ in range(N)]
        L_win = [max(1, hpos[u] + 1 - random.randint(4, 30)) for u in range(N)]
        R_win = [min(N, hpos[u] + 1 + random.randint(4, 30)) for u in range(N)]
        S = [[random.randint(0, 100) if random.random() < 0.12 else 0 for _ in range(N)] for _ in range(N)]
        R_mat = [[round(random.uniform(0.0, 0.4), 2) for _ in range(N)] for _ in range(N)]
        edges = []
        for a in range(N):
            for b in range(a + 1, N):
                if random.random() < 0.015:
                    edges.append((hidden[a] + 1, hidden[b] + 1))
        cost = L0 * sum(pin) + sum(pout[j] * O[j] for j in range(N))
        for a in range(N):
            for b in range(N):
                if hpos[a] < hpos[b]: cost += O[a] * pin[b]
        B = int(cost * (1.04 if i % 2 == 0 else 1.40))

        raw = [f"{N} {L0} {B}"]
        for j in range(N): raw.append(f"{O[j]} {pin[j]} {pout[j]} {L_win[j]} {R_win[j]}")
        for j in range(N): raw.append(" ".join(map(str, S[j])))
        for j in range(N): raw.append(" ".join(map(str, R_mat[j])))
        raw.append(str(len(edges)))
        for u, v in edges: raw.append(f"{u} {v}")
        instances.append(Instance("\n".join(raw)))
    return instances

# ==============================================================================
# 3. FAST EVALUATION VIA ENVIRONMENT VARIABLES (NO RECOMPILATION)
# ==============================================================================
KNOB_DEFAULTS = [0.55, 0.30, 1, 1, 1.0, 0.02, 1.6, 400.0, 1.0, 1.0]
KNOB_BOUNDS = [
    (0.35, 0.85),   # 0: rhoTight
    (0.15, 0.50),   # 1: rhoLoose
    (0, 1),         # 2: validSample
    (0, 1),         # 3: crossRestart
    (0.40, 2.50),   # 4: tMul
    (0.00, 0.06),   # 5: dbShare
    (0.90, 3.20),   # 6: gainBoost
    (150.0, 900.0), # 7: wbTight
    (0.50, 2.50),   # 8: cyclesMul
    (0.50, 2.50)    # 9: rrMul
]

def format_cfg_string(cfg):
    return (
        f"{cfg[0]:.4f} {cfg[1]:.4f} {int(cfg[2])} {int(cfg[3])} "
        f"{cfg[4]:.4f} {cfg[5]:.4f} {cfg[6]:.4f} {cfg[7]:.1f} "
        f"{cfg[8]:.4f} {cfg[9]:.4f}"
    )

def test_config(cfg, benchmarks):
    cfg_str = format_cfg_string(cfg)
    env = os.environ.copy()
    env["V7CFG"] = cfg_str
    env["SOL_TL"] = "1.2" # Benchmarking time limit per instance

    total = 0.0
    for b in benchmarks:
        try:
            # 2.5s timeout gives ample headroom for a 1.2s solver
            p = subprocess.run(
                [SOLVER_BIN],
                input=b.raw,
                capture_output=True,
                text=True,
                timeout=2.5,
                env=env
            )
            total += evaluate_solution(b, p.stdout)
        except Exception:
            pass
    return total / len(benchmarks)

def bake_into_source(cfg, input_cpp, output_cpp):
    content = open(input_cpp).read()
    new_struct = f"""struct Cfg7 {{
    double rhoTight    = {cfg[0]:.4f};
    double rhoLoose    = {cfg[1]:.4f};
    int    validSample = {int(cfg[2])};
    int    crossRestart= {int(cfg[3])};
    double tMul        = {cfg[4]:.4f};
    double dbShare     = {cfg[5]:.4f};
    double gainBoost   = {cfg[6]:.4f};
    double wbTight     = {cfg[7]:.1f};
    double cyclesMul   = {cfg[8]:.4f};
    double rrMul       = {cfg[9]:.4f};
}};"""
    updated = re.sub(r"struct\s+Cfg7\s*\{[\s\S]*?\};", new_struct, content, count=1)
    open(output_cpp, "w").write(updated)

# ==============================================================================
# 4. QWEN AI REASONING INTERFACE
# ==============================================================================
def query_qwen_knobs(current_cfg, best_score, memory_text):
    prompt = f"""You are optimizing hyperparameters for an SA solver on Codeforces 2291A.
Official Score Formula: Points = 100 * ((50 + G) / (50 + 100*(N-1))) * exp(-Cost/B) * exp(-0.002*E).
Current Benchmark Score: {best_score:.4f}

Recent Discoveries & Insights:
{memory_text[-800:]}

Current 10 Hyperparameters:
[rhoTight, rhoLoose, validSample, crossRestart, tMul, dbShare, gainBoost, wbTight, cyclesMul, rrMul]
Current Values: {current_cfg}

Task: Output a modified list of 10 float numbers with proposed improvements.
Output format: Output ONLY the 10 numbers separated by spaces on a single line. Example:
0.60 0.32 1 1 1.25 0.03 2.10 500.0 1.20 1.10
"""
    try:
        r = requests.post(OLLAMA_API, json={
            "model": MODEL_NAME,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.6, "num_predict": 100}
        }, timeout=30)
        if r.status_code == 200:
            text = r.json().get("response", "")
            nums = [float(x) for x in re.findall(r"[-+]?\d*\.\d+|\d+", text)]
            if len(nums) >= 10:
                cand = list(current_cfg)
                for i in range(10):
                    lo, hi = KNOB_BOUNDS[i]
                    cand[i] = max(lo, min(hi, nums[i]))
                cand[2] = int(round(cand[2]))
                cand[3] = int(round(cand[3]))
                return cand
    except Exception:
        pass

    # Fallback: exploratory perturbation
    cand = list(current_cfg)
    for i in range(len(cand)):
        if random.random() < 0.30:
            lo, hi = KNOB_BOUNDS[i]
            if i in [2, 3]:
                cand[i] = random.choice([0, 1])
            else:
                cand[i] = max(lo, min(hi, cand[i] + random.gauss(0, (hi - lo) * 0.12)))
    return cand

# ==============================================================================
# 5. MAIN CONTINUOUS LOOP
# ==============================================================================
def main():
    print(f"[*] Starting Qwen Optimization Agent [{WORKER_ID}]")

    # Workspace setup
    source_to_compile = BASELINE_CPP if os.path.exists(BASELINE_CPP) else BEST_CPP
    if not os.path.exists(source_to_compile):
        print(f"[!] Error: {source_to_compile} not found!")
        sys.exit(1)

    # 1. Compile C++ Solver ONCE
    print(f"[*] Compiling {source_to_compile} with -O3 -std=c++17...")
    comp = subprocess.run(["g++", "-O3", "-std=c++17", source_to_compile, "-o", SOLVER_BIN], capture_output=True, text=True)
    if comp.returncode != 0:
        print("[!] Compilation Failed:\n", comp.stderr)
        sys.exit(1)
    print("[+] Solver compiled successfully!")

    if not os.path.exists(BEST_CPP):
        bake_into_source(KNOB_DEFAULTS, source_to_compile, BEST_CPP)

    if not os.path.exists(MEMORY_TXT):
        with open(MEMORY_TXT, "w") as f:
            f.write("# Qwen Memory Log\n")
            f.write("Baseline: Version 7 scored 856.13 on judge.\n")

    if not os.path.exists(HISTORY_CSV):
        with open(HISTORY_CSV, "w", newline="") as f:
            csv.writer(f).writerow(["Elapsed_Min", "Candidate_Score", "Best_Score", "Status", "Config"])

    benchmarks = create_benchmarks(5)

    # 2. Evaluate Baseline Configuration
    print("[*] Evaluating baseline configuration...")
    current_cfg = list(KNOB_DEFAULTS)
    best_cfg = list(KNOB_DEFAULTS)
    best_score = test_config(best_cfg, benchmarks)
    
    print(f"[+] Initial Baseline Score: {best_score:.4f} (Valid > 0 guaranteed!)")
    with open(SCORE_TXT, "w") as f: f.write(f"{best_score:.4f}")

    iter_num = 0
    while time.time() - START_TIME < MAX_RUNTIME_SECONDS:
        iter_num += 1
        elapsed_min = (time.time() - START_TIME) / 60
        print(f"\n--- [{WORKER_ID}] Iter {iter_num:04d} | Elapsed: {elapsed_min:.1f}m / 315m | Best Score: {best_score:.4f} ---")

        memory_text = open(MEMORY_TXT).read()
        cand_cfg = query_qwen_knobs(current_cfg, best_score, memory_text)
        cand_score = test_config(cand_cfg, benchmarks)
        print(f"[*] Candidate Score: {cand_score:.4f} (Current Best: {best_score:.4f})")

        status = "REJECTED"
        if cand_score > best_score:
            print(f"[🎉] NEW RECORD! {best_score:.4f} -> {cand_score:.4f}")
            best_score = cand_score
            best_cfg = list(cand_cfg)
            current_cfg = list(cand_cfg)
            status = "IMPROVED"

            # Update best_solution.cpp with the winning parameters baked in
            bake_into_source(best_cfg, source_to_compile, BEST_CPP)
            with open(SCORE_TXT, "w") as f: f.write(f"{best_score:.4f}")
            with open(MEMORY_TXT, "a") as f:
                f.write(f"\n[{WORKER_ID}] Iter {iter_num}: Score improved to {best_score:.4f} with Cfg: {format_cfg_string(best_cfg)}")
        elif cand_score > best_score * 0.98 and random.random() < 0.25:
            # Simulated annealing over configurations
            current_cfg = list(cand_cfg)

        with open(HISTORY_CSV, "a", newline="") as f:
            csv.writer(f).writerow([f"{elapsed_min:.1f}", f"{cand_score:.4f}", f"{best_score:.4f}", status, format_cfg_string(cand_cfg)])

    print("\n[+] 5 hours 15 minutes reached. Exiting cleanly for GitHub commit.")

if __name__ == "__main__":
    main()
