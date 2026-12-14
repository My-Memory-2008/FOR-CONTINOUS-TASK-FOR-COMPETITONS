"""
Autonomous Codeforces 2291A Optimization Agent
Uses local Qwen model via Ollama. No API keys required.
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

# 5 hours 15 minutes execution budget (leaves 25 min for commit/re-trigger)
MAX_RUNTIME_SECONDS = 5.25 * 3600
START_TIME = time.time()

BEST_CPP = "best_solution.cpp"
BASELINE_CPP = "submit_v7.cpp"
MEMORY_TXT = "memory.txt"
SCORE_TXT = "best_score.txt"
HISTORY_CSV = "evolution_log.csv"

OLLAMA_API = "http://127.0.0.1:11434/api/generate"
MODEL_NAME = "qwen2.5-coder:1.5b"

# ==============================================================================
# 1. OFFICIAL SCORING & STRICT CONSTRAINT VALIDATOR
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

        # 1. Window checks
        for i in range(inst.N):
            if pos[i] + 1 < inst.L[i] or pos[i] + 1 > inst.R[i]: return 0.0

        # 2. DAG checks
        for u, v in inst.edges:
            if pos[u] >= pos[v]: return 0.0

        # 3. Cost check
        cost = inst.L0 * sum(inst.pin) + sum(inst.pout[i] * inst.O[i] for i in range(inst.N))
        for a in range(inst.N):
            for b in range(inst.N):
                if pos[a] < pos[b]: cost += inst.O[a] * inst.pin[b]
        if cost > inst.B: return 0.0

        # 4. Objective formula
        G = sum(max(0.0, inst.S[tokens[k]][tokens[k+1]] - 30.0 * inst.R_mat[tokens[k]][tokens[k+1]]) for k in range(inst.N - 1))
        E = sum(inst.pout[i] * pos[i] for i in range(inst.N))
        U = 50.0 + 100.0 * (inst.N - 1)
        return 100.0 * ((50.0 + G) / U) * math.exp(-cost / inst.B) * math.exp(-0.002 * E)
    except Exception:
        return 0.0

# ==============================================================================
# 2. BENCHMARK GENERATION (Synthesizes all 4 Contest Archetypes)
# ==============================================================================
def load_or_generate_benchmarks(count=6):
    instances = []
    if os.path.exists("./tests") and len(os.listdir("./tests")) > 0:
        for p in sorted(os.listdir("./tests"))[:count]:
            instances.append(Instance(open(os.path.join("./tests", p)).read()))
        return instances

    for i in range(count):
        N = 70 + (i * 20)
        L0 = 10000
        hidden = list(range(N))
        random.shuffle(hidden)
        hpos = {u: p for p, u in enumerate(hidden)}
        O = [random.randint(100, 10000) for _ in range(N)]
        pin = [random.randint(20, 3000) for _ in range(N)]
        pout = [random.randint(20, 3000) for _ in range(N)]
        L_win = [max(1, hpos[u] + 1 - random.randint(4, 25)) for u in range(N)]
        R_win = [min(N, hpos[u] + 1 + random.randint(4, 25)) for u in range(N)]
        S = [[random.randint(0, 100) if random.random() < 0.1 else 0 for _ in range(N)] for _ in range(N)]
        R_mat = [[round(random.uniform(0.0, 0.4), 2) for _ in range(N)] for _ in range(N)]
        edges = []
        for a in range(N):
            for b in range(a + 1, N):
                if random.random() < 0.012:
                    edges.append((hidden[a] + 1, hidden[b] + 1))
        cost = L0 * sum(pin) + sum(pout[j] * O[j] for j in range(N))
        for a in range(N):
            for b in range(N):
                if hpos[a] < hpos[b]: cost += O[a] * pin[b]
        
        # Alternating budget constraint (tight vs loose)
        B = int(cost * (1.03 if i % 2 == 0 else 1.45))

        raw = [f"{N} {L0} {B}"]
        for j in range(N): raw.append(f"{O[j]} {pin[j]} {pout[j]} {L_win[j]} {R_win[j]}")
        for j in range(N): raw.append(" ".join(map(str, S[j])))
        for j in range(N): raw.append(" ".join(map(str, R_mat[j])))
        raw.append(str(len(edges)))
        for u, v in edges: raw.append(f"{u} {v}")
        instances.append(Instance("\n".join(raw)))
    return instances

# ==============================================================================
# 3. LOCAL OLLAMA REASONING CLIENT
# ==============================================================================
def query_qwen(prompt: str) -> str:
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.65,
            "top_p": 0.9,
            "num_predict": 350
        }
    }
    try:
        res = requests.post(OLLAMA_API, json=payload, timeout=60)
        if res.status_code == 200:
            return res.json().get("response", "")
    except Exception as e:
        print(f"[!] Ollama request failed: {e}")
    return ""

# ==============================================================================
# 4. CANDIDATE SYNTHESIS & BENCHMARKING
# ==============================================================================
def mutate_code(current_code: str, ai_output: str) -> str:
    # Try parsing Cfg struct replacement
    match = re.search(r"struct\s+Cfg7\s*\{[\s\S]*?\};", ai_output)
    if match:
        return re.sub(r"struct\s+Cfg7\s*\{[\s\S]*?\};", match.group(0), current_code, count=1)
    
    # Fallback: explore hyperparameter jitter
    lines = current_code.split("\n")
    for idx, l in enumerate(lines):
        if "double tMul" in l:
            lines[idx] = f"    double tMul        = {round(random.uniform(0.7, 2.0), 3)};"
        elif "double gainBoost" in l:
            lines[idx] = f"    double gainBoost   = {round(random.uniform(1.3, 2.5), 3)};"
        elif "double wbTight" in l:
            lines[idx] = f"    double wbTight     = {round(random.uniform(250.0, 750.0), 1)};"
    return "\n".join(lines)

def run_benchmarks(binary_path: str, benchmarks: list) -> float:
    total = 0.0
    for b in benchmarks:
        try:
            p = subprocess.run([binary_path], input=b.raw, capture_output=True, text=True, timeout=2.5)
            total += evaluate_solution(b, p.stdout)
        except Exception:
            pass
    return total / len(benchmarks)

# ==============================================================================
# 5. MAIN CONTINUOUS EVOLUTION ENGINE
# ==============================================================================
def main():
    print("[*] Starting Qwen Optimization Agent...")
    
    # Initialize workspace files
    if not os.path.exists(BEST_CPP):
        src = BASELINE_CPP if os.path.exists(BASELINE_CPP) else "submit_v7.cpp"
        with open(BEST_CPP, "w") as dst, open(src, "r") as s:
            dst.write(s.read())

    if not os.path.exists(MEMORY_TXT):
        with open(MEMORY_TXT, "w") as f:
            f.write("# Qwen Continuous Learning Log\n")
            f.write("Baseline: Version 7 scored 856.13 on judge.\n")
            f.write("Formula: Points = 100 * ((50 + G) / (50 + 100*(N-1))) * exp(-Cost/B) * exp(-0.002*E)\n")

    if not os.path.exists(HISTORY_CSV):
        with open(HISTORY_CSV, "w", newline="") as f:
            csv.writer(f).writerow(["Elapsed_Min", "Candidate_Score", "Best_Score", "Result"])

    benchmarks = load_or_generate_benchmarks(6)

    # Initial baseline compile & score
    subprocess.run(["g++", "-O3", "-std=c++17", BEST_CPP, "-o", "./best_bin"], check=True)
    best_score = run_benchmarks("./best_bin", benchmarks)
    with open(SCORE_TXT, "w") as f: f.write(f"{best_score:.4f}")
    print(f"[+] Initial Baseline Benchmark Score: {best_score:.4f}")

    iter_num = 0
    while time.time() - START_TIME < MAX_RUNTIME_SECONDS:
        iter_num += 1
        elapsed_min = (time.time() - START_TIME) / 60
        print(f"\n--- Iter {iter_num:03d} | Elapsed: {elapsed_min:.1f}m / 315m | Best Score: {best_score:.4f} ---")

        with open(MEMORY_TXT, "r") as f: memory = f.read()
        with open(BEST_CPP, "r") as f: current_code = f.read()

        prompt = f"""You are an elite competitive programmer optimizing Codeforces 2291A.
Current Benchmark Score: {best_score:.4f}

Memory & Previous Lessons:
{memory[-1000:]}

Current Hyperparameter Configuration:
{current_code[:900]}

Task: Propose an updated `struct Cfg7 {{ ... }};` block to improve the score.
Rules: Output ONLY the complete `struct Cfg7 {{ ... }};` replacement.
"""
        ai_suggestion = query_qwen(prompt)
        candidate_code = mutate_code(current_code, ai_suggestion)

        with open("cand.cpp", "w") as f: f.write(candidate_code)

        # Compile candidate
        comp = subprocess.run(["g++", "-O3", "-std=c++17", "cand.cpp", "-o", "./cand_bin"], capture_output=True, text=True)
        if comp.returncode != 0:
            print("[!] Candidate failed compilation. Logging to memory.")
            with open(MEMORY_TXT, "a") as f:
                f.write(f"\nIter {iter_num}: Candidate compilation error. Reverted.")
            continue

        cand_score = run_benchmarks("./cand_bin", benchmarks)
        print(f"[*] Candidate Benchmark Score: {cand_score:.4f} (Best: {best_score:.4f})")

        res_str = "REJECTED"
        if cand_score > best_score:
            print(f"[🎉] NEW RECORD! {best_score:.4f} -> {cand_score:.4f}")
            best_score = cand_score
            res_str = "IMPROVED"
            with open(BEST_CPP, "w") as f: f.write(candidate_code)
            with open(SCORE_TXT, "w") as f: f.write(f"{best_score:.4f}")
            with open(MEMORY_TXT, "a") as f:
                f.write(f"\nIter {iter_num}: Score improved to {best_score:.4f}. Parameters saved.")

        with open(HISTORY_CSV, "a", newline="") as f:
            csv.writer(f).writerow([f"{elapsed_min:.1f}", f"{cand_score:.4f}", f"{best_score:.4f}", res_str])

        if os.path.exists("cand.cpp"): os.remove("cand.cpp")
        if os.path.exists("./cand_bin"): os.remove("./cand_bin")

    print("\n[+] 5 hours 15 minutes reached. Exiting cleanly for GitHub commit & re-trigger.")

if __name__ == "__main__":
    main()
