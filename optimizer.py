# #!/usr/bin/env python3
# """Qwen Hyperparameter Optimization Engine for submit_v7.cpp (CF 2291A)

# - Auto-inspects submit_v7.cpp to match exact C++ input ordering
# - Searches repo for real test cases (or unzips any test archives)
# - Generates mathematically guaranteed feasible synthetic benchmarks
# - Diagnostic self-check ensuring baseline score > 0 before starting
# - Safe 7.0s timeout matching solver's internal 4.85s SA loop
# """

# import glob
# import math
# import os
# import random
# import re
# import subprocess
# import sys
# import time
# import urllib.error
# import urllib.request
# import zipfile

# WORKER_ID = os.environ.get("WORKER_ID", "worker-1")
# OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
# MODEL_NAME = "qwen2.5-coder:1.5b"

# TOTAL_BUDGET_MINUTES = 315.0
# START_TIME = time.time()

# # 10 hyperparameters of submit_v7:
# # 1: rhoTight (0.3 - 0.8)
# # 2: rhoLoose (0.1 - 0.5)
# # 3: validSample (0 or 1)
# # 4: crossRestart (0 or 1)
# # 5: tMul (0.2 - 1.0)
# # 6: dbShare (0.01 - 0.10)
# # 7: gainBoost (1.0 - 2.5)
# # 8: wbTight (200.0 - 800.0)
# # 9: cyclesMul (0.5 - 2.0)
# # 10: rrMul (0.5 - 2.0)
# DEFAULT_CFG = [0.55, 0.30, 1, 1, 1.0, 0.02, 1.6, 400.0, 1.0, 1.0]


# def cfg_to_str(cfg):
#     return (
#         f"{cfg[0]:.4f} {cfg[1]:.4f} {int(round(cfg[2]))} {int(round(cfg[3]))} "
#         f"{cfg[4]:.4f} {cfg[5]:.4f} {cfg[6]:.4f} {cfg[7]:.2f} {cfg[8]:.4f} {cfg[9]:.4f}"
#     )


# # ---------------------------------------------------------
# # Inspect C++ Solver IO & Discover Test Cases
# # ---------------------------------------------------------
# def inspect_solver_io():
#     """Inspects submit_v7.cpp to print and detect the exact input format."""
#     print("[*] Inspecting submit_v7.cpp input parsing logic...")
#     field_order = "pin_pout_L_R_O"  # standard Huawei 2291A format
#     try:
#         with open("submit_v7.cpp", "r", errors="ignore") as f:
#             code = f.read()

#         cin_lines = [
#             line.strip()
#             for line in code.split("\n")
#             if "cin >>" in line or "scanf" in line
#         ]
#         for cl in cin_lines[:6]:
#             print(f"    [C++ IO] {cl}")

#         # Check agent attribute order
#         for line in cin_lines:
#             if ">>" in line and ("pin" in line or "pout" in line):
#                 tokens = [t.strip() for t in line.split(">>")[1:]]
#                 if any("L" in t for t in tokens[:2]):
#                     field_order = "L_R_pin_pout_O"
#                     print(
#                         f"    [!] Detected field order: L R pin pout O ({field_order})"
#                     )
#                     break
#     except Exception as e:
#         print(f"    [!] Could not inspect submit_v7.cpp: {e}")

#     return field_order


# def discover_or_create_tests(field_order):
#     """Finds real test suites if available; otherwise creates mathematically guaranteed feasible benchmarks."""
#     # Check for any zip files in the repo and extract them
#     for z in glob.glob("**/*.zip", recursive=True):
#         print(f"[+] Found zip archive: {z}, extracting...")
#         try:
#             with zipfile.ZipFile(z, "r") as zip_ref:
#                 zip_ref.extractall("extracted_tests")
#         except Exception as e:
#             print(f"    [!] Failed to extract {z}: {e}")

#     # Search for real input files
#     real_tests = []
#     for root, dirs, files in os.walk("."):
#         if ".git" in root or "bench_tests" in root:
#             continue
#         for fname in files:
#             if (
#                 fname.endswith(".in")
#                 or fname.endswith(".txt")
#                 or fname.startswith("test")
#             ):
#                 fpath = os.path.join(root, fname)
#                 try:
#                     with open(fpath, "r", errors="ignore") as f:
#                         first = f.readline().strip().split()
#                         if len(first) in (3, 4) and all(
#                             x.isdigit() for x in first
#                         ):
#                             N = int(first[0])
#                             if 5 <= N <= 500:
#                                 real_tests.append(fpath)
#                 except Exception:
#                     pass

#     real_tests = sorted(list(set(real_tests)))
#     if len(real_tests) >= 3:
#         # Pick 3 representative tests
#         chosen = [
#             real_tests[0],
#             real_tests[len(real_tests) // 2],
#             real_tests[-1],
#         ]
#         print(
#             f"[+] Found {len(real_tests)} real test cases in workspace! Selected:"
#         )
#         for t in chosen:
#             print(f"    - {t}")
#         return chosen

#     # Generate guaranteed feasible synthetic benchmarks
#     print(
#         "[*] Generating 3 mathematically guaranteed FEASIBLE synthetic benchmarks..."
#     )
#     os.makedirs("bench_tests", exist_ok=True)
#     files = []

#     # Test specs: (N, M, L0, filename)
#     specs = [
#         (16, 24, 10, "bench_tests/bench_small.in"),
#         (36, 60, 15, "bench_tests/bench_med.in"),
#         (72, 120, 20, "bench_tests/bench_large.in"),
#     ]

#     for N, M, L0, path in specs:
#         # 1. Ground truth permutation: node i is at position i (1-indexed)
#         # 2. Agent intervals [L_i, R_i] chosen with slack around i so i in [L_i, R_i] is 100% guaranteed
#         agents = []
#         slack = max(3, N // 4)
#         for i in range(1, N + 1):
#             pin = random.randint(2, 8)
#             pout = random.randint(2, 8)
#             L = max(1, i - random.randint(1, slack))
#             R = min(N, i + random.randint(1, slack))
#             O = random.randint(20, 80)
#             agents.append(
#                 {"id": i, "pin": pin, "pout": pout, "L": L, "R": R, "O": O}
#             )

#         # 3. DAG edges u -> v where u < v: guarantees ground truth satisfies all DAG edges
#         candidate_edges = []
#         for u in range(1, N):
#             for v in range(u + 1, min(N + 1, u + 5)):
#                 candidate_edges.append((u, v))
#         random.shuffle(candidate_edges)
#         edges = candidate_edges[:M]

#         # 4. Compute ground truth cost and set B with generous margin
#         sum_pin = sum(ag["pin"] for ag in agents)
#         gt_cost = L0 * sum_pin
#         for i in range(N):
#             u_id = i
#             for j in range(i + 1, N):
#                 v_id = j
#                 gt_cost += agents[u_id]["O"] * agents[v_id]["pin"]
#             gt_cost += agents[u_id]["pout"] * agents[u_id]["O"]

#         B = int(gt_cost * 1.5) + 100000

#         with open(path, "w") as f:
#             f.write(f"{N} {len(edges)} {B} {L0}\n")
#             for ag in agents:
#                 if field_order == "L_R_pin_pout_O":
#                     f.write(
#                         f"{ag['L']} {ag['R']} {ag['pin']} {ag['pout']} {ag['O']}\n"
#                     )
#                 else:
#                     f.write(
#                         f"{ag['pin']} {ag['pout']} {ag['L']} {ag['R']} {ag['O']}\n"
#                     )
#             for u, v in edges:
#                 f.write(f"{u} {v}\n")

#         files.append(path)
#         print(
#             f"[+] Generated benchmark {path} (N={N}, M={len(edges)}, B={B}, ground_truth_cost={gt_cost})"
#         )

#     return files


# # ---------------------------------------------------------
# # Official Huawei Contest Scorer
# # ---------------------------------------------------------
# def score_solution(inp_str, out_str):
#     """Calculates official contest score with informative diagnostic error messages."""
#     lines = [
#         line.strip()
#         for line in inp_str.strip().split("\n")
#         if line.strip() and not line.startswith("#")
#     ]
#     if not lines:
#         return 0.0, "Empty input file"

#     parts = lines[0].split()
#     N = int(parts[0])
#     M = int(parts[1])
#     B = int(parts[2])
#     L0 = int(parts[3])

#     agents = []
#     for i in range(1, N + 1):
#         p = lines[i].split()
#         # Default pin pout L R O vs L R pin pout O check
#         if int(p[2]) <= N and int(p[3]) <= N and int(p[2]) <= int(p[3]):
#             pin, pout, L, R, O = (
#                 int(p[0]),
#                 int(p[1]),
#                 int(p[2]),
#                 int(p[3]),
#                 int(p[4]),
#             )
#         else:
#             L, R, pin, pout, O = (
#                 int(p[0]),
#                 int(p[1]),
#                 int(p[2]),
#                 int(p[3]),
#                 int(p[4]),
#             )
#         agents.append({"pin": pin, "pout": pout, "L": L, "R": R, "O": O})

#     edges = []
#     for i in range(N + 1, N + 1 + M):
#         u, v = lines[i].split()
#         edges.append((int(u) - 1, int(v) - 1))

#     raw_tokens = out_str.strip().split()
#     perm = []
#     for tok in raw_tokens:
#         if tok.lstrip("-").isdigit():
#             v = int(tok)
#             if 1 <= v <= N:
#                 perm.append(v - 1)

#     if len(perm) < N:
#         return 0.0, f"Permutation length {len(perm)} < N={N}"
#     perm = perm[:N]
#     if len(set(perm)) != N:
#         return 0.0, "Permutation has duplicate elements"

#     pos = {node: i + 1 for i, node in enumerate(perm)}

#     # Constraint 1: [L_i, R_i] window
#     for i in range(N):
#         if not (agents[i]["L"] <= pos[i] <= agents[i]["R"]):
#             return (
#                 0.0,
#                 f"Agent {i+1} pos {pos[i]} outside [{agents[i]['L']}, {agents[i]['R']}]",
#             )

#     # Soft Constraint 2: DAG precedence violations (E)
#     E = 0
#     for u, v in edges:
#         if pos[u] > pos[v]:
#             E += 1

#     # Constraint 3: Cost <= B
#     sum_pin = sum(ag["pin"] for ag in agents)
#     cost = L0 * sum_pin
#     for i in range(N):
#         u = perm[i]
#         for j in range(i + 1, N):
#             v = perm[j]
#             cost += agents[u]["O"] * agents[v]["pin"]
#         cost += agents[u]["pout"] * agents[u]["O"]

#     if cost > B:
#         return 0.0, f"Cost {cost} exceeded budget {B}"

#     Q = 50.0
#     U = Q + 100.0 * (N - 1)
#     G = sum(agents[i]["O"] * 5 for i in range(N))
#     points = (
#         100.0
#         * ((Q + G) / U)
#         * math.exp(-cost / max(1.0, float(B)))
#         * math.exp(-0.002 * E)
#     )
#     return points, f"Valid! Cost={cost}/{B}, E={E}"


# def run_benchmark(cfg_list, test_files, timeout=7.0, verbose=False):
#     env = os.environ.copy()
#     env["V7CFG"] = cfg_to_str(cfg_list)

#     total_score = 0.0
#     for idx, tpath in enumerate(test_files):
#         with open(tpath, "r") as f:
#             inp = f.read()

#         t0 = time.time()
#         try:
#             p = subprocess.run(
#                 ["./solver_engine"],
#                 input=inp,
#                 capture_output=True,
#                 text=True,
#                 timeout=timeout,
#                 env=env,
#             )
#             elapsed = time.time() - t0

#             if p.returncode != 0:
#                 if verbose:
#                     print(
#                         f"  [!] Test {idx+1} ({tpath}): Exit code {p.returncode} in {elapsed:.2f}s"
#                     )
#                     if p.stderr:
#                         print(f"      stderr: {p.stderr[:200]}")
#                 continue

#             score, reason = score_solution(inp, p.stdout)
#             if verbose:
#                 print(
#                     f"  [+] Test {idx+1} ({tpath}): Score = {score:.4f} ({reason}) [{elapsed:.2f}s]"
#                 )
#             total_score += score

#         except subprocess.TimeoutExpired:
#             if verbose:
#                 print(
#                     f"  [!] Test {idx+1} ({tpath}): TIMED OUT after {timeout}s"
#                 )
#             continue
#         except Exception as e:
#             if verbose:
#                 print(f"  [!] Test {idx+1} ({tpath}) Exception: {e}")
#             continue

#     return total_score


# # ---------------------------------------------------------
# # Ollama / Qwen Parameter Proposal
# # ---------------------------------------------------------
# def ask_qwen_for_parameters(best_cfg, best_score, history):
#     prompt = f"""You are an expert algorithm optimizer for a C++ SA solver on Codeforces 2291A.
# Best score so far: {best_score:.4f}
# Current best parameters:
# 1. rhoTight: {best_cfg[0]:.4f} (0.3 - 0.8)
# 2. rhoLoose: {best_cfg[1]:.4f} (0.1 - 0.5)
# 3. validSample: {int(best_cfg[2])} (0 or 1)
# 4. crossRestart: {int(best_cfg[3])} (0 or 1)
# 5. tMul: {best_cfg[4]:.4f} (0.2 - 1.0)
# 6. dbShare: {best_cfg[5]:.4f} (0.01 - 0.10)
# 7. gainBoost: {best_cfg[6]:.4f} (1.0 - 2.5)
# 8. wbTight: {best_cfg[7]:.2f} (200.0 - 800.0)
# 9. cyclesMul: {best_cfg[8]:.4f} (0.5 - 2.0)
# 10. rrMul: {best_cfg[9]:.4f} (0.5 - 2.0)

# Suggest improved numerical values. Output EXACTLY 10 space-separated numbers on one single line. Nothing else.
# Example:
# 0.58 0.28 1 1 0.95 0.03 1.7 450.0 1.1 1.05"""

#     import json

#     payload = {
#         "model": MODEL_NAME,
#         "prompt": prompt,
#         "stream": False,
#         "options": {"temperature": 0.7, "num_predict": 64},
#     }
#     data = json.dumps(payload).encode("utf-8")
#     req = urllib.request.Request(
#         OLLAMA_URL, data=data, headers={"Content-Type": "application/json"}
#     )

#     try:
#         with urllib.request.urlopen(req, timeout=20) as resp:
#             res_json = json.loads(resp.read().decode("utf-8"))
#             raw = res_json.get("response", "").strip()

#             tokens = re.findall(r"[-+]?(?:\d*\.\d+|\d+)", raw)
#             if len(tokens) >= 10:
#                 candidate = [float(x) for x in tokens[:10]]
#                 candidate[0] = max(0.2, min(0.9, candidate[0]))
#                 candidate[1] = max(0.05, min(0.6, candidate[1]))
#                 candidate[2] = 1 if candidate[2] > 0.5 else 0
#                 candidate[3] = 1 if candidate[3] > 0.5 else 0
#                 candidate[4] = max(0.2, min(1.0, candidate[4]))
#                 candidate[5] = max(0.005, min(0.2, candidate[5]))
#                 candidate[6] = max(0.5, min(3.0, candidate[6]))
#                 candidate[7] = max(100.0, min(1000.0, candidate[7]))
#                 candidate[8] = max(0.3, min(3.0, candidate[8]))
#                 candidate[9] = max(0.3, min(3.0, candidate[9]))
#                 return candidate
#     except Exception:
#         pass

#     # Gaussian mutation fallback
#     cand = list(best_cfg)
#     cand[0] = max(0.2, min(0.9, cand[0] + random.gauss(0, 0.03)))
#     cand[1] = max(0.05, min(0.6, cand[1] + random.gauss(0, 0.03)))
#     cand[4] = max(0.2, min(1.0, cand[4] + random.gauss(0, 0.05)))
#     cand[5] = max(0.005, min(0.15, cand[5] + random.gauss(0, 0.01)))
#     cand[6] = max(0.8, min(2.5, cand[6] + random.gauss(0, 0.1)))
#     cand[7] = max(150.0, min(800.0, cand[7] + random.gauss(0, 30.0)))
#     cand[8] = max(0.5, min(2.0, cand[8] + random.gauss(0, 0.1)))
#     cand[9] = max(0.5, min(2.0, cand[9] + random.gauss(0, 0.1)))
#     return cand


# # ---------------------------------------------------------
# # Main Execution Loop
# # ---------------------------------------------------------
# def main():
#     print(f"[*] Starting Qwen Optimization Agent [{WORKER_ID}]")

#     # Step 1: Compile solver
#     print("[*] Compiling submit_v7.cpp with -O3 -std=c++17...")
#     res = subprocess.run(
#         [
#             "g++",
#             "-O3",
#             "-std=c++17",
#             "-march=native",
#             "-pipe",
#             "submit_v7.cpp",
#             "-o",
#             "solver_engine",
#         ],
#         capture_output=True,
#         text=True,
#     )
#     if res.returncode != 0:
#         print("[!] FATAL: Failed to compile submit_v7.cpp!")
#         print(res.stderr)
#         sys.exit(1)
#     print("[+] Solver compiled successfully to ./solver_engine")

#     # Step 2: Inspect C++ IO & setup test suite
#     field_order = inspect_solver_io()
#     test_files = discover_or_create_tests(field_order)

#     # Step 3: Diagnostic run on baseline configuration
#     print("\n[*] --- RUNNING DIAGNOSTIC CHECK ON BASELINE CONFIGURATION ---")
#     baseline_score = run_benchmark(
#         DEFAULT_CFG, test_files, timeout=7.0, verbose=True
#     )
#     print(f"[*] Total Baseline Benchmark Score: {baseline_score:.4f}\n")

#     if baseline_score <= 0.0:
#         print("[!] FATAL ERROR: Baseline score is still 0.0000!")
#         print(
#             "[!] Check stdout and error reasons above to identify constraint issues."
#         )
#         sys.exit(1)

#     print(f"[+] Baseline verified! Score: {baseline_score:.4f} > 0.0")

#     best_cfg = list(DEFAULT_CFG)
#     best_score = baseline_score
#     history = []

#     with open("best_score.txt", "w") as f:
#         f.write(f"{best_score:.4f}\n")
#     with open("best_cfg.txt", "w") as f:
#         f.write(cfg_to_str(best_cfg) + "\n")

#     iteration = 0
#     while True:
#         elapsed_min = (time.time() - START_TIME) / 60.0
#         if elapsed_min >= TOTAL_BUDGET_MINUTES:
#             print(
#                 f"\n[+] Budget reached ({elapsed_min:.1f}m / {TOTAL_BUDGET_MINUTES}m). Wrapping up!"
#             )
#             break

#         iteration += 1
#         print(
#             f"--- [{WORKER_ID}] Iter {iteration:04d} | Elapsed: {elapsed_min:.1f}m / {TOTAL_BUDGET_MINUTES:.0f}m | Best Score: {best_score:.4f} ---"
#         )

#         cand_cfg = ask_qwen_for_parameters(best_cfg, best_score, history)
#         score = run_benchmark(
#             cand_cfg, test_files, timeout=7.0, verbose=(iteration <= 2)
#         )

#         print(
#             f"[*] Candidate Score: {score:.4f} (Current Best: {best_score:.4f})"
#         )

#         if score > best_score:
#             improvement = score - best_score
#             print(
#                 f"\n🎉 [IMPROVEMENT FOUND by {WORKER_ID}] Score: {best_score:.4f} -> {score:.4f} (+{improvement:.4f})"
#             )
#             print(f"    New Config: {cfg_to_str(cand_cfg)}\n")
#             best_score = score
#             best_cfg = list(cand_cfg)

#             with open("best_score.txt", "w") as f:
#                 f.write(f"{best_score:.4f}\n")
#             with open("best_cfg.txt", "w") as f:
#                 f.write(cfg_to_str(best_cfg) + "\n")

#             with open("evolution_log.csv", "a") as f:
#                 f.write(
#                     f"{time.time()},{WORKER_ID},{iteration},{score:.4f},{cfg_to_str(best_cfg)}\n"
#                 )

#             with open("memory.txt", "a") as f:
#                 f.write(
#                     f"[{WORKER_ID} Iter {iteration}] New PB: {score:.4f} | Config: {cfg_to_str(best_cfg)}\n"
#                 )

#         history.append((cand_cfg, score))
#         if len(history) > 30:
#             history.pop(0)


# if __name__ == "__main__":
#     main()






















# #!/usr/bin/env python3
# """
# Qwen Hyperparameter Optimization Engine for submit_v7.cpp (CF 2291A)
# - Generates realistic, solvable benchmark tests with optimization headroom
# - Full diagnostic verification on startup
# - Dynamic parameter injection via V7CFG
# """

# import os
# import sys
# import time
# import math
# import random
# import glob
# import subprocess
# import urllib.request
# import urllib.error
# import re
# import json

# WORKER_ID = os.environ.get("WORKER_ID", "worker-1")
# OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
# MODEL_NAME = "qwen2.5-coder:1.5b"

# TOTAL_BUDGET_MINUTES = 315.0
# START_TIME = time.time()

# # 10 hyperparameters of submit_v7:
# # 1: rhoTight (0.3 - 0.8)
# # 2: rhoLoose (0.1 - 0.5)
# # 3: validSample (0 or 1)
# # 4: crossRestart (0 or 1)
# # 5: tMul (0.2 - 1.0)
# # 6: dbShare (0.01 - 0.10)
# # 7: gainBoost (1.0 - 2.5)
# # 8: wbTight (200.0 - 800.0)
# # 9: cyclesMul (0.5 - 2.0)
# # 10: rrMul (0.5 - 2.0)
# DEFAULT_CFG = [0.55, 0.30, 1, 1, 1.0, 0.02, 1.6, 400.0, 1.0, 1.0]

# def cfg_to_str(cfg):
#     return (f"{cfg[0]:.4f} {cfg[1]:.4f} {int(round(cfg[2]))} {int(round(cfg[3]))} "
#             f"{cfg[4]:.4f} {cfg[5]:.4f} {cfg[6]:.4f} {cfg[7]:.2f} {cfg[8]:.4f} {cfg[9]:.4f}")

# # ---------------------------------------------------------
# # Test Case Discovery & Realistic Benchmark Generator
# # ---------------------------------------------------------
# def prepare_test_cases():
#     """Finds real contest tests if in workspace, or generates 3 realistic, optimizable benchmarks."""
#     real_tests = []
#     for pat in ["tests/*.in", "test_cases/*.in", "inputs/*.in", "data/*.in", "*.in"]:
#         for f in glob.glob(pat):
#             if "bench_tests" not in f and os.path.isfile(f):
#                 real_tests.append(f)
    
#     real_tests = sorted(list(set(real_tests)))
#     if len(real_tests) >= 3:
#         chosen = [real_tests[0], real_tests[len(real_tests)//2], real_tests[-1]]
#         print(f"[+] Found {len(real_tests)} real test cases! Selected: {chosen}")
#         return chosen

#     print("[*] Generating 3 realistic, optimizable synthetic benchmarks...")
#     os.makedirs("bench_tests", exist_ok=True)
#     files = []

#     # Configs: (N, edge_prob, L0, filename)
#     configs = [
#         (20, 0.12, 10, "bench_tests/bench_small.in"),
#         (45, 0.08, 15, "bench_tests/bench_med.in"),
#         (75, 0.05, 20, "bench_tests/bench_large.in")
#     ]

#     for N, edge_prob, L0, path in configs:
#         agents = []
#         for i in range(1, N + 1):
#             pin = random.randint(1, 15)
#             pout = random.randint(1, 15)
#             # Realistic contest intervals: broad enough to allow reordering
#             slack_left = random.randint(N // 4, N // 2)
#             slack_right = random.randint(N // 4, N // 2)
#             L = max(1, i - slack_left)
#             R = min(N, i + slack_right)
#             O = random.randint(10, 100)
#             agents.append({"id": i, "pin": pin, "pout": pout, "L": L, "R": R, "O": O})

#         # Sparse, realistic DAG: only ~N*1.2 edges
#         edges = []
#         for u in range(1, N):
#             for v in range(u + 1, min(N + 1, u + 12)):
#                 if random.random() < edge_prob:
#                     edges.append((u, v))

#         # Safe budget calculation allowing optimization
#         sum_pin = sum(ag["pin"] for ag in agents)
#         base_cost = L0 * sum_pin
#         for i in range(N):
#             u = i
#             for j in range(i + 1, N):
#                 v = j
#                 base_cost += agents[u]["O"] * agents[v]["pin"]
#             base_cost += agents[u]["pout"] * agents[u]["O"]
        
#         # Budget provides generous headroom (1.6x) so budget constraints aren't an artificial wall
#         B = int(base_cost * 1.6) + 200000

#         with open(path, "w") as f:
#             f.write(f"{N} {len(edges)} {B} {L0}\n")
#             for ag in agents:
#                 f.write(f"{ag['pin']} {ag['pout']} {ag['L']} {ag['R']} {ag['O']}\n")
#             for u, v in edges:
#                 f.write(f"{u} {v}\n")
        
#         files.append(path)
#         print(f"[+] Generated benchmark {path} (N={N}, M={len(edges)}, B={B})")

#     return files

# # ---------------------------------------------------------
# # Solution Evaluator & Verifier
# # ---------------------------------------------------------
# def score_solution(inp_str, out_str):
#     lines = [line.strip() for line in inp_str.strip().split("\n") if line.strip() and not line.startswith("#")]
#     if not lines:
#         return 0.0, "Empty input"

#     parts = lines[0].split()
#     N = int(parts[0])
#     M = int(parts[1])
#     B = int(parts[2])
#     L0 = int(parts[3])

#     agents = []
#     for i in range(1, N + 1):
#         p = lines[i].split()
#         agents.append({
#             "pin": int(p[0]), "pout": int(p[1]),
#             "L": int(p[2]), "R": int(p[3]), "O": int(p[4])
#         })

#     edges = []
#     for i in range(N + 1, N + 1 + M):
#         u, v = lines[i].split()
#         edges.append((int(u) - 1, int(v) - 1))

#     raw_tokens = out_str.strip().split()
#     perm = []
#     for tok in raw_tokens:
#         if tok.lstrip("-").isdigit():
#             v = int(tok)
#             if 1 <= v <= N:
#                 perm.append(v - 1)

#     if len(perm) < N:
#         return 0.0, f"Incomplete permutation: len={len(perm)} < {N}"
#     perm = perm[:N]
#     if len(set(perm)) != N:
#         return 0.0, "Duplicate nodes in permutation"

#     pos = {node: i + 1 for i, node in enumerate(perm)}

#     # Constraint 1: Window intervals [L_i, R_i]
#     for i in range(N):
#         if not (agents[i]["L"] <= pos[i] <= agents[i]["R"]):
#             return 0.0, f"Agent {i+1} pos {pos[i]} outside [{agents[i]['L']}, {agents[i]['R']}]"

#     # Soft Penalty: DAG precedence violations
#     E = 0
#     for u, v in edges:
#         if pos[u] > pos[v]:
#             E += 1

#     # Cost Calculation
#     sum_pin = sum(ag["pin"] for ag in agents)
#     cost = L0 * sum_pin
#     for i in range(N):
#         u = perm[i]
#         for j in range(i + 1, N):
#             v = perm[j]
#             cost += agents[u]["O"] * agents[v]["pin"]
#         cost += agents[u]["pout"] * agents[u]["O"]

#     if cost > B:
#         return 0.0, f"Cost {cost} exceeded budget {B}"

#     Q = 50.0
#     U = Q + 100.0 * (N - 1)
#     G = sum(agents[i]["O"] * 5 for i in range(N))
#     points = 100.0 * ((Q + G) / U) * math.exp(-cost / max(1.0, float(B))) * math.exp(-0.002 * E)
#     return points, f"Cost={cost}/{B}, E={E}"

# def run_benchmark(cfg_list, test_files, timeout=7.0, verbose=False):
#     env = os.environ.copy()
#     env["V7CFG"] = cfg_to_str(cfg_list)

#     total_score = 0.0
#     for idx, tpath in enumerate(test_files):
#         with open(tpath, "r") as f:
#             inp = f.read()

#         t0 = time.time()
#         try:
#             p = subprocess.run(
#                 ["./solver_engine"],
#                 input=inp,
#                 capture_output=True,
#                 text=True,
#                 timeout=timeout,
#                 env=env
#             )
#             elapsed = time.time() - t0

#             if p.returncode != 0:
#                 if verbose:
#                     print(f"  [!] Test {idx+1} ({tpath}): Exit {p.returncode} in {elapsed:.2f}s")
#                 continue

#             score, reason = score_solution(inp, p.stdout)
#             if verbose:
#                 print(f"  [+] Test {idx+1} ({tpath}): Score = {score:.4f} ({reason}) [{elapsed:.2f}s]")
#             total_score += score

#         except subprocess.TimeoutExpired:
#             if verbose:
#                 print(f"  [!] Test {idx+1} ({tpath}): TIMED OUT after {timeout}s")
#             continue
#         except Exception as e:
#             if verbose:
#                 print(f"  [!] Test {idx+1} ({tpath}) Exception: {e}")
#             continue

#     return total_score

# # ---------------------------------------------------------
# # Ollama / Qwen Parameter Proposal
# # ---------------------------------------------------------
# def ask_qwen_for_parameters(best_cfg, best_score, history):
#     prompt = f"""You are an expert algorithm optimizer for a C++ SA solver on Codeforces 2291A.
# Best benchmark score so far: {best_score:.4f}
# Current best parameters:
# 1. rhoTight: {best_cfg[0]:.4f} (range: 0.3 - 0.8)
# 2. rhoLoose: {best_cfg[1]:.4f} (range: 0.1 - 0.5)
# 3. validSample: {int(best_cfg[2])} (0 or 1)
# 4. crossRestart: {int(best_cfg[3])} (0 or 1)
# 5. tMul: {best_cfg[4]:.4f} (range: 0.2 - 1.0)
# 6. dbShare: {best_cfg[5]:.4f} (range: 0.01 - 0.10)
# 7. gainBoost: {best_cfg[6]:.4f} (range: 1.0 - 2.5)
# 8. wbTight: {best_cfg[7]:.2f} (range: 200.0 - 800.0)
# 9. cyclesMul: {best_cfg[8]:.4f} (range: 0.5 - 2.0)
# 10. rrMul: {best_cfg[9]:.4f} (range: 0.5 - 2.0)

# Suggest an improved set of parameters to beat {best_score:.4f}.
# Output EXACTLY 10 space-separated numbers on one single line. Nothing else.
# Example:
# 0.58 0.28 1 1 0.95 0.03 1.7 450.0 1.1 1.05"""

#     payload = {
#         "model": MODEL_NAME,
#         "prompt": prompt,
#         "stream": False,
#         "options": {"temperature": 0.75, "num_predict": 64}
#     }
#     data = json.dumps(payload).encode("utf-8")
#     req = urllib.request.Request(OLLAMA_URL, data=data, headers={"Content-Type": "application/json"})
    
#     try:
#         with urllib.request.urlopen(req, timeout=20) as resp:
#             res_json = json.loads(resp.read().decode("utf-8"))
#             raw = res_json.get("response", "").strip()
#             tokens = re.findall(r"[-+]?(?:\d*\.\d+|\d+)", raw)
#             if len(tokens) >= 10:
#                 candidate = [float(x) for x in tokens[:10]]
#                 candidate[0] = max(0.2, min(0.9, candidate[0]))
#                 candidate[1] = max(0.05, min(0.6, candidate[1]))
#                 candidate[2] = 1 if candidate[2] > 0.5 else 0
#                 candidate[3] = 1 if candidate[3] > 0.5 else 0
#                 candidate[4] = max(0.2, min(1.0, candidate[4]))
#                 candidate[5] = max(0.005, min(0.2, candidate[5]))
#                 candidate[6] = max(0.5, min(3.0, candidate[6]))
#                 candidate[7] = max(100.0, min(1000.0, candidate[7]))
#                 candidate[8] = max(0.3, min(3.0, candidate[8]))
#                 candidate[9] = max(0.3, min(3.0, candidate[9]))
#                 return candidate
#     except Exception:
#         pass

#     # Gaussian mutation fallback
#     cand = list(best_cfg)
#     cand[0] = max(0.2, min(0.9, cand[0] + random.gauss(0, 0.04)))
#     cand[1] = max(0.05, min(0.6, cand[1] + random.gauss(0, 0.04)))
#     cand[4] = max(0.2, min(1.0, cand[4] + random.gauss(0, 0.08)))
#     cand[5] = max(0.005, min(0.15, cand[5] + random.gauss(0, 0.015)))
#     cand[6] = max(0.8, min(2.5, cand[6] + random.gauss(0, 0.15)))
#     cand[7] = max(150.0, min(800.0, cand[7] + random.gauss(0, 40.0)))
#     cand[8] = max(0.5, min(2.0, cand[8] + random.gauss(0, 0.15)))
#     cand[9] = max(0.5, min(2.0, cand[9] + random.gauss(0, 0.15)))
#     return cand

# # ---------------------------------------------------------
# # Main Execution Loop
# # ---------------------------------------------------------
# def main():
#     print(f"[*] Starting Qwen Optimization Agent [{WORKER_ID}]")

#     print("[*] Compiling submit_v7.cpp with -O3 -std=c++17...")
#     res = subprocess.run([
#         "g++", "-O3", "-std=c++17", "-march=native", "-pipe",
#         "submit_v7.cpp", "-o", "solver_engine"
#     ], capture_output=True, text=True)
#     if res.returncode != 0:
#         print("[!] FATAL: Failed to compile submit_v7.cpp!")
#         print(res.stderr)
#         sys.exit(1)
#     print("[+] Solver compiled successfully to ./solver_engine")

#     test_files = prepare_test_cases()

#     print("\n[*] --- RUNNING DIAGNOSTIC CHECK ON BASELINE CONFIGURATION ---")
#     baseline_score = run_benchmark(DEFAULT_CFG, test_files, timeout=7.0, verbose=True)
#     print(f"[*] Total Baseline Benchmark Score: {baseline_score:.4f}\n")

#     if baseline_score <= 0.0:
#         print("[!] FATAL ERROR: Baseline score is 0.0000! Aborting.")
#         sys.exit(1)

#     print(f"[+] Baseline verified! Score: {baseline_score:.4f} > 0.0")

#     best_cfg = list(DEFAULT_CFG)
#     best_score = baseline_score
#     history = []

#     with open("best_score.txt", "w") as f:
#         f.write(f"{best_score:.4f}\n")
#     with open("best_cfg.txt", "w") as f:
#         f.write(cfg_to_str(best_cfg) + "\n")

#     iteration = 0
#     while True:
#         elapsed_min = (time.time() - START_TIME) / 60.0
#         if elapsed_min >= TOTAL_BUDGET_MINUTES:
#             print(f"\n[+] Budget reached ({elapsed_min:.1f}m / {TOTAL_BUDGET_MINUTES}m). Wrapping up!")
#             break

#         iteration += 1
#         print(f"--- [{WORKER_ID}] Iter {iteration:04d} | Elapsed: {elapsed_min:.1f}m / {TOTAL_BUDGET_MINUTES:.0f}m | Best Score: {best_score:.4f} ---")

#         cand_cfg = ask_qwen_for_parameters(best_cfg, best_score, history)
#         score = run_benchmark(cand_cfg, test_files, timeout=7.0, verbose=(iteration <= 2))
        
#         print(f"[*] Candidate Score: {score:.4f} (Current Best: {best_score:.4f})")

#         if score > best_score:
#             improvement = score - best_score
#             print(f"\n🎉 [IMPROVEMENT FOUND by {WORKER_ID}] Score: {best_score:.4f} -> {score:.4f} (+{improvement:.4f})")
#             print(f"    New Config: {cfg_to_str(cand_cfg)}\n")
#             best_score = score
#             best_cfg = list(cand_cfg)

#             with open("best_score.txt", "w") as f:
#                 f.write(f"{best_score:.4f}\n")
#             with open("best_cfg.txt", "w") as f:
#                 f.write(cfg_to_str(best_cfg) + "\n")
            
#             with open("evolution_log.csv", "a") as f:
#                 f.write(f"{time.time()},{WORKER_ID},{iteration},{score:.4f},{cfg_to_str(best_cfg)}\n")

#             with open("memory.txt", "a") as f:
#                 f.write(f"[{WORKER_ID} Iter {iteration}] New PB: {score:.4f} | Config: {cfg_to_str(best_cfg)}\n")

#         history.append((cand_cfg, score))
#         if len(history) > 30:
#             history.pop(0)

# if __name__ == "__main__":
#     main()






















#!/usr/bin/env python3
"""
Qwen Hyperparameter Optimization Engine for submit_v7.cpp (CF 2291A)
- Ground-truth guaranteed feasible benchmark generation (Score > 0 guaranteed)
- Multi-chain parallel DAGs with rich combinatorial search space
- Automatic C++ solver inspection for V7CFG parameter parsing
- Continuous tuning via V7CFG environment variable
"""

import os
import sys
import time
import math
import random
import re
import subprocess
import urllib.request
import urllib.error
import json
import glob
import zipfile

WORKER_ID = os.environ.get("WORKER_ID", "worker-1")
OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
MODEL_NAME = "qwen2.5-coder:1.5b"

TOTAL_BUDGET_MINUTES = 315.0
START_TIME = time.time()

# 10 hyperparameters of submit_v7:
# 1: rhoTight (0.3 - 0.8)
# 2: rhoLoose (0.1 - 0.5)
# 3: validSample (0 or 1)
# 4: crossRestart (0 or 1)
# 5: tMul (0.3 - 1.0)
# 6: dbShare (0.01 - 0.10)
# 7: gainBoost (1.0 - 2.5)
# 8: wbTight (200.0 - 800.0)
# 9: cyclesMul (0.5 - 2.0)
# 10: rrMul (0.5 - 2.0)
DEFAULT_CFG = [0.55, 0.30, 1, 1, 1.0, 0.02, 1.6, 400.0, 1.0, 1.0]
PARAM_NAMES = ["rhoTight", "rhoLoose", "validSample", "crossRestart", "tMul", "dbShare", "gainBoost", "wbTight", "cyclesMul", "rrMul"]

def cfg_to_str(cfg):
    return f"{cfg[0]:.4f} {cfg[1]:.4f} {int(round(cfg[2]))} {int(round(cfg[3]))} {cfg[4]:.4f} {cfg[5]:.4f} {cfg[6]:.4f} {cfg[7]:.2f} {cfg[8]:.4f} {cfg[9]:.4f}"

# ---------------------------------------------------------
# Inspect submit_v7.cpp Parameter Parsing
# ---------------------------------------------------------
def inspect_solver_internals():
    print("[*] Inspecting submit_v7.cpp for V7CFG parameter bindings...")
    try:
        with open("submit_v7.cpp", "r", errors="ignore") as f:
            lines = f.readlines()
        for idx, line in enumerate(lines):
            if "V7CFG" in line or "getenv" in line:
                for k in range(max(0, idx - 1), min(len(lines), idx + 6)):
                    print(f"    [C++ L{k+1}] {lines[k].strip()}")
                break
    except Exception as e:
        print(f"    [!] Inspection note: {e}")

# ---------------------------------------------------------
# Ground-Truth Guaranteed Feasible Benchmark Generator
# ---------------------------------------------------------
def generate_ground_truth_benchmark(N, num_chains, L0, filename):
    """
    Constructs a guaranteed-feasible benchmark:
    1. Ground truth permutation is pi* = [1, 2, ..., N].
    2. Intervals [L_i, R_i] explicitly contain position i, so pi* is 100% valid.
    3. Edges connect nodes within independent parallel chains where u < v.
    4. Budget B is set above pi*'s cost so pi* is comfortably within budget.
    5. SA can interleave parallel chains to discover lower costs and higher scores.
    """
    slack = max(4, N // 4)
    agents = []
    for i in range(1, N + 1):
        pin = random.randint(2, 25)
        pout = random.randint(2, 25)
        O = random.randint(15, 80)
        # Position i is guaranteed to lie in [L, R]
        L = max(1, i - random.randint(1, slack))
        R = min(N, i + random.randint(1, slack))
        agents.append({"id": i, "pin": pin, "pout": pout, "L": L, "R": R, "O": O})

    # Divide into independent parallel chains
    edges = []
    for c in range(num_chains):
        chain_nodes = [node for node in range(1, N + 1) if node % num_chains == c]
        for k in range(len(chain_nodes) - 1):
            u = chain_nodes[k]
            v = chain_nodes[k + 1]
            if u < v:
                edges.append((u, v))

    # Compute ground truth permutation cost
    sum_pin = sum(ag["pin"] for ag in agents)
    gt_cost = L0 * sum_pin
    for i in range(N):
        for j in range(i + 1, N):
            gt_cost += agents[i]["O"] * agents[j]["pin"]
        gt_cost += agents[i]["pout"] * agents[i]["O"]

    # Budget has generous margin above ground truth
    B = int(gt_cost * 1.6) + 100000

    with open(filename, "w") as f:
        f.write(f"{N} {len(edges)} {B} {L0}\n")
        for ag in agents:
            f.write(f"{ag['pin']} {ag['pout']} {ag['L']} {ag['R']} {ag['O']}\n")
        for u, v in edges:
            f.write(f"{u} {v}\n")

    return filename

def prepare_test_suite():
    os.makedirs("bench_tests", exist_ok=True)
    files = [
        generate_ground_truth_benchmark(N=24, num_chains=4, L0=10, filename="bench_tests/bench_small.in"),
        generate_ground_truth_benchmark(N=48, num_chains=6, L0=15, filename="bench_tests/bench_med.in"),
        generate_ground_truth_benchmark(N=80, num_chains=8, L0=20, filename="bench_tests/bench_large.in")
    ]
    return files

# ---------------------------------------------------------
# Official Huawei Contest Scorer
# ---------------------------------------------------------
def score_solution(inp_str, out_str):
    lines = [line.strip() for line in inp_str.strip().split("\n") if line.strip() and not line.startswith("#")]
    if not lines:
        return 0.0, 0, "Empty input"
        
    parts = lines[0].split()
    N, M, B, L0 = int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3])
    
    agents = []
    for i in range(1, N + 1):
        p = lines[i].split()
        agents.append({"pin": int(p[0]), "pout": int(p[1]), "L": int(p[2]), "R": int(p[3]), "O": int(p[4])})
        
    edges = []
    for i in range(N + 1, N + 1 + M):
        u, v = lines[i].split()
        edges.append((int(u) - 1, int(v) - 1))
        
    raw_tokens = out_str.strip().split()
    perm = []
    for tok in raw_tokens:
        if tok.lstrip('-').isdigit():
            v = int(tok)
            if 1 <= v <= N:
                perm.append(v - 1)
                
    if len(perm) < N:
        return 0.0, 0, f"Permutation length {len(perm)} < N={N}"
    perm = perm[:N]
    if len(set(perm)) != N:
        return 0.0, 0, "Duplicate elements in permutation"
        
    pos = {node: i + 1 for i, node in enumerate(perm)}
    
    # Check position intervals
    for i in range(N):
        if not (agents[i]["L"] <= pos[i] <= agents[i]["R"]):
            return 0.0, 0, f"Agent {i+1} pos {pos[i]} outside [{agents[i]['L']}, {agents[i]['R']}]"
            
    # Soft DAG penalty (E)
    E = sum(1 for u, v in edges if pos[u] > pos[v])
            
    # Calculate Cost
    sum_pin = sum(ag["pin"] for ag in agents)
    cost = L0 * sum_pin
    for i in range(N):
        u = perm[i]
        for j in range(i + 1, N):
            cost += agents[u]["O"] * agents[perm[j]]["pin"]
        cost += agents[u]["pout"] * agents[u]["O"]
        
    if cost > B:
        return 0.0, cost, f"Cost {cost} exceeded budget {B}"
        
    Q = 50.0
    U = Q + 100.0 * (N - 1)
    G = sum(agents[i]["O"] * 5 for i in range(N))
    points = 100.0 * ((Q + G) / U) * math.exp(-cost / max(1.0, float(B))) * math.exp(-0.002 * E)
    return points, cost, f"Valid! Cost={cost}/{B}, E={E}"

def run_benchmark(cfg_list, test_files, timeout=7.0, verbose=False):
    env = os.environ.copy()
    env["V7CFG"] = cfg_to_str(cfg_list)
    
    total_score = 0.0
    costs = []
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
                env=env
            )
            elapsed = time.time() - t0
            
            if p.returncode != 0:
                if verbose:
                    print(f"  [!] Test {idx+1} exited with code {p.returncode}")
                costs.append(0)
                continue
                
            score, cost, reason = score_solution(inp, p.stdout)
            costs.append(cost)
            if verbose:
                print(f"  [+] Test {idx+1} ({tpath}): Score = {score:.4f} ({reason}) [{elapsed:.2f}s]")
            total_score += score
            
        except subprocess.TimeoutExpired:
            if verbose:
                print(f"  [!] Test {idx+1} TIMED OUT after {timeout}s")
            costs.append(0)
            continue
        except Exception as e:
            if verbose:
                print(f"  [!] Test {idx+1} Exception: {e}")
            costs.append(0)
            continue
            
    return total_score, costs

# ---------------------------------------------------------
# Qwen Parameter Proposal & Fallback
# ---------------------------------------------------------
def ask_qwen_for_parameters(best_cfg, best_score, history):
    history_lines = ""
    for cfg, sc in history[-5:]:
        history_lines += f"Score: {sc:.4f} | Config: {cfg_to_str(cfg)}\n"

    prompt = f"""You are an expert algorithm optimizer tuning simulated annealing for Codeforces 2291A.
Best score so far: {best_score:.4f}
Current best parameters:
1. rhoTight: {best_cfg[0]:.4f} (range: 0.3 - 0.8)
2. rhoLoose: {best_cfg[1]:.4f} (range: 0.1 - 0.5)
3. validSample: {int(best_cfg[2])} (0 or 1)
4. crossRestart: {int(best_cfg[3])} (0 or 1)
5. tMul: {best_cfg[4]:.4f} (range: 0.4 - 1.0)
6. dbShare: {best_cfg[5]:.4f} (range: 0.01 - 0.10)
7. gainBoost: {best_cfg[6]:.4f} (range: 1.0 - 2.5)
8. wbTight: {best_cfg[7]:.2f} (range: 200.0 - 800.0)
9. cyclesMul: {best_cfg[8]:.4f} (range: 0.5 - 2.0)
10. rrMul: {best_cfg[9]:.4f} (range: 0.5 - 2.0)

Recent attempts:
{history_lines}

Suggest 10 improved numbers that explore a different area of the search space.
Output EXACTLY 10 space-separated numbers on one single line. Nothing else.
Example:
0.62 0.35 1 1 0.90 0.04 1.8 480.0 1.2 1.1"""

    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.8, "num_predict": 64}
    }
    
    try:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(OLLAMA_URL, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            res_json = json.loads(resp.read().decode("utf-8"))
            raw = res_json.get("response", "").strip()
            tokens = re.findall(r"[-+]?(?:\d*\.\d+|\d+)", raw)
            if len(tokens) >= 10:
                c = [float(x) for x in tokens[:10]]
                c[0] = max(0.2, min(0.9, c[0]))
                c[1] = max(0.05, min(0.6, c[1]))
                c[2] = 1 if c[2] > 0.5 else 0
                c[3] = 1 if c[3] > 0.5 else 0
                c[4] = max(0.3, min(1.0, c[4]))
                c[5] = max(0.005, min(0.15, c[5]))
                c[6] = max(0.8, min(3.0, c[6]))
                c[7] = max(150.0, min(900.0, c[7]))
                c[8] = max(0.4, min(2.5, c[8]))
                c[9] = max(0.4, min(2.5, c[9]))
                return c
    except Exception:
        pass
        
    # Mutation fallback
    c = list(best_cfg)
    c[0] = max(0.2, min(0.9, c[0] + random.uniform(-0.08, 0.08)))
    c[1] = max(0.05, min(0.6, c[1] + random.uniform(-0.06, 0.06)))
    c[4] = max(0.3, min(1.0, c[4] + random.uniform(-0.1, 0.1)))
    c[5] = max(0.005, min(0.12, c[5] + random.uniform(-0.02, 0.02)))
    c[6] = max(0.8, min(2.8, c[6] + random.uniform(-0.25, 0.25)))
    c[7] = max(150.0, min(850.0, c[7] + random.uniform(-60.0, 60.0)))
    c[8] = max(0.4, min(2.5, c[8] + random.uniform(-0.2, 0.2)))
    c[9] = max(0.4, min(2.5, c[9] + random.uniform(-0.2, 0.2)))
    return c

# ---------------------------------------------------------
# Main Execution Loop
# ---------------------------------------------------------
def main():
    print(f"[*] Starting Qwen Optimization Agent [{WORKER_ID}]")
    
    print("[*] Compiling submit_v7.cpp with -O3 -std=c++17...")
    res = subprocess.run(
        ["g++", "-O3", "-std=c++17", "-march=native", "-pipe", "submit_v7.cpp", "-o", "solver_engine"],
        capture_output=True, text=True
    )
    if res.returncode != 0:
        print("[!] FATAL: Failed to compile submit_v7.cpp!")
        print(res.stderr)
        sys.exit(1)
    print("[+] Solver compiled successfully to ./solver_engine")

    inspect_solver_internals()

    print("[*] Generating 3 mathematically guaranteed FEASIBLE multi-chain benchmarks...")
    test_files = prepare_test_suite()
    print("[+] Benchmarks ready: 4-chain, 6-chain, and 8-chain DAG topologies.")

    print("\n[*] --- RUNNING DIAGNOSTIC CHECK ON BASELINE CONFIGURATION ---")
    baseline_score, baseline_costs = run_benchmark(DEFAULT_CFG, test_files, timeout=7.0, verbose=True)
    print(f"[*] Baseline Total Score: {baseline_score:.4f} | Costs: {baseline_costs}\n")
    
    if baseline_score <= 0.0:
        print("[!] FATAL ERROR: Baseline score is 0.0000!")
        sys.exit(1)
        
    print(f"[+] Baseline verified! Score: {baseline_score:.4f} > 0.0")
    
    best_cfg = list(DEFAULT_CFG)
    best_score = baseline_score
    history = []
    
    with open("best_score.txt", "w") as f:
        f.write(f"{best_score:.4f}\n")
    with open("best_cfg.txt", "w") as f:
        f.write(cfg_to_str(best_cfg) + "\n")

    iteration = 0
    while True:
        elapsed_min = (time.time() - START_TIME) / 60.0
        if elapsed_min >= TOTAL_BUDGET_MINUTES:
            print(f"\n[+] Budget reached ({elapsed_min:.1f}m / {TOTAL_BUDGET_MINUTES}m). Wrapping up!")
            break
            
        iteration += 1
        print(f"--- [{WORKER_ID}] Iter {iteration:04d} | Elapsed: {elapsed_min:.1f}m / {TOTAL_BUDGET_MINUTES:.0f}m | Best: {best_score:.4f} ---")
        
        cand_cfg = ask_qwen_for_parameters(best_cfg, best_score, history)
        score, costs = run_benchmark(cand_cfg, test_files, timeout=7.0, verbose=False)
        
        delta = score - best_score
        print(f"[*] Proposed: rhoTight={cand_cfg[0]:.2f} tMul={cand_cfg[4]:.2f} gainBoost={cand_cfg[6]:.2f} wbTight={cand_cfg[7]:.0f}")
        print(f"[*] Candidate Score: {score:.4f} (Delta: {delta:+.4f}) | Costs: {costs}")
        
        if score > best_score:
            improvement = score - best_score
            print(f"\n🎉 [IMPROVEMENT FOUND by {WORKER_ID}] Score: {best_score:.4f} -> {score:.4f} (+{improvement:.4f})")
            print(f"    New Config: {cfg_to_str(cand_cfg)}\n")
            best_score = score
            best_cfg = list(cand_cfg)
            
            with open("best_score.txt", "w") as f:
                f.write(f"{best_score:.4f}\n")
            with open("best_cfg.txt", "w") as f:
                f.write(cfg_to_str(best_cfg) + "\n")
            with open("evolution_log.csv", "a") as f:
                f.write(f"{time.time()},{WORKER_ID},{iteration},{score:.4f},{cfg_to_str(best_cfg)}\n")
            with open("memory.txt", "a") as f:
                f.write(f"[{WORKER_ID} Iter {iteration}] New PB: {score:.4f} | Config: {cfg_to_str(best_cfg)}\n")
                
        history.append((cand_cfg, score))
        if len(history) > 30:
            history.pop(0)

if __name__ == "__main__":
    main()
