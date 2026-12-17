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






















# #!/usr/bin/env python3
# """
# Qwen Hyperparameter Optimization Engine for submit_v7.cpp (CF 2291A)
# - Ground-truth guaranteed feasible benchmark generation (Score > 0 guaranteed)
# - Multi-chain parallel DAGs with rich combinatorial search space
# - Automatic C++ solver inspection for V7CFG parameter parsing
# - Continuous tuning via V7CFG environment variable
# """

# import os
# import sys
# import time
# import math
# import random
# import re
# import subprocess
# import urllib.request
# import urllib.error
# import json
# import glob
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
# # 5: tMul (0.3 - 1.0)
# # 6: dbShare (0.01 - 0.10)
# # 7: gainBoost (1.0 - 2.5)
# # 8: wbTight (200.0 - 800.0)
# # 9: cyclesMul (0.5 - 2.0)
# # 10: rrMul (0.5 - 2.0)
# DEFAULT_CFG = [0.55, 0.30, 1, 1, 1.0, 0.02, 1.6, 400.0, 1.0, 1.0]
# PARAM_NAMES = ["rhoTight", "rhoLoose", "validSample", "crossRestart", "tMul", "dbShare", "gainBoost", "wbTight", "cyclesMul", "rrMul"]

# def cfg_to_str(cfg):
#     return f"{cfg[0]:.4f} {cfg[1]:.4f} {int(round(cfg[2]))} {int(round(cfg[3]))} {cfg[4]:.4f} {cfg[5]:.4f} {cfg[6]:.4f} {cfg[7]:.2f} {cfg[8]:.4f} {cfg[9]:.4f}"

# # ---------------------------------------------------------
# # Inspect submit_v7.cpp Parameter Parsing
# # ---------------------------------------------------------
# def inspect_solver_internals():
#     print("[*] Inspecting submit_v7.cpp for V7CFG parameter bindings...")
#     try:
#         with open("submit_v7.cpp", "r", errors="ignore") as f:
#             lines = f.readlines()
#         for idx, line in enumerate(lines):
#             if "V7CFG" in line or "getenv" in line:
#                 for k in range(max(0, idx - 1), min(len(lines), idx + 6)):
#                     print(f"    [C++ L{k+1}] {lines[k].strip()}")
#                 break
#     except Exception as e:
#         print(f"    [!] Inspection note: {e}")

# # ---------------------------------------------------------
# # Ground-Truth Guaranteed Feasible Benchmark Generator
# # ---------------------------------------------------------
# def generate_ground_truth_benchmark(N, num_chains, L0, filename):
#     """
#     Constructs a guaranteed-feasible benchmark:
#     1. Ground truth permutation is pi* = [1, 2, ..., N].
#     2. Intervals [L_i, R_i] explicitly contain position i, so pi* is 100% valid.
#     3. Edges connect nodes within independent parallel chains where u < v.
#     4. Budget B is set above pi*'s cost so pi* is comfortably within budget.
#     5. SA can interleave parallel chains to discover lower costs and higher scores.
#     """
#     slack = max(4, N // 4)
#     agents = []
#     for i in range(1, N + 1):
#         pin = random.randint(2, 25)
#         pout = random.randint(2, 25)
#         O = random.randint(15, 80)
#         # Position i is guaranteed to lie in [L, R]
#         L = max(1, i - random.randint(1, slack))
#         R = min(N, i + random.randint(1, slack))
#         agents.append({"id": i, "pin": pin, "pout": pout, "L": L, "R": R, "O": O})

#     # Divide into independent parallel chains
#     edges = []
#     for c in range(num_chains):
#         chain_nodes = [node for node in range(1, N + 1) if node % num_chains == c]
#         for k in range(len(chain_nodes) - 1):
#             u = chain_nodes[k]
#             v = chain_nodes[k + 1]
#             if u < v:
#                 edges.append((u, v))

#     # Compute ground truth permutation cost
#     sum_pin = sum(ag["pin"] for ag in agents)
#     gt_cost = L0 * sum_pin
#     for i in range(N):
#         for j in range(i + 1, N):
#             gt_cost += agents[i]["O"] * agents[j]["pin"]
#         gt_cost += agents[i]["pout"] * agents[i]["O"]

#     # Budget has generous margin above ground truth
#     B = int(gt_cost * 1.6) + 100000

#     with open(filename, "w") as f:
#         f.write(f"{N} {len(edges)} {B} {L0}\n")
#         for ag in agents:
#             f.write(f"{ag['pin']} {ag['pout']} {ag['L']} {ag['R']} {ag['O']}\n")
#         for u, v in edges:
#             f.write(f"{u} {v}\n")

#     return filename

# def prepare_test_suite():
#     os.makedirs("bench_tests", exist_ok=True)
#     files = [
#         generate_ground_truth_benchmark(N=24, num_chains=4, L0=10, filename="bench_tests/bench_small.in"),
#         generate_ground_truth_benchmark(N=48, num_chains=6, L0=15, filename="bench_tests/bench_med.in"),
#         generate_ground_truth_benchmark(N=80, num_chains=8, L0=20, filename="bench_tests/bench_large.in")
#     ]
#     return files

# # ---------------------------------------------------------
# # Official Huawei Contest Scorer
# # ---------------------------------------------------------
# def score_solution(inp_str, out_str):
#     lines = [line.strip() for line in inp_str.strip().split("\n") if line.strip() and not line.startswith("#")]
#     if not lines:
#         return 0.0, 0, "Empty input"
        
#     parts = lines[0].split()
#     N, M, B, L0 = int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3])
    
#     agents = []
#     for i in range(1, N + 1):
#         p = lines[i].split()
#         agents.append({"pin": int(p[0]), "pout": int(p[1]), "L": int(p[2]), "R": int(p[3]), "O": int(p[4])})
        
#     edges = []
#     for i in range(N + 1, N + 1 + M):
#         u, v = lines[i].split()
#         edges.append((int(u) - 1, int(v) - 1))
        
#     raw_tokens = out_str.strip().split()
#     perm = []
#     for tok in raw_tokens:
#         if tok.lstrip('-').isdigit():
#             v = int(tok)
#             if 1 <= v <= N:
#                 perm.append(v - 1)
                
#     if len(perm) < N:
#         return 0.0, 0, f"Permutation length {len(perm)} < N={N}"
#     perm = perm[:N]
#     if len(set(perm)) != N:
#         return 0.0, 0, "Duplicate elements in permutation"
        
#     pos = {node: i + 1 for i, node in enumerate(perm)}
    
#     # Check position intervals
#     for i in range(N):
#         if not (agents[i]["L"] <= pos[i] <= agents[i]["R"]):
#             return 0.0, 0, f"Agent {i+1} pos {pos[i]} outside [{agents[i]['L']}, {agents[i]['R']}]"
            
#     # Soft DAG penalty (E)
#     E = sum(1 for u, v in edges if pos[u] > pos[v])
            
#     # Calculate Cost
#     sum_pin = sum(ag["pin"] for ag in agents)
#     cost = L0 * sum_pin
#     for i in range(N):
#         u = perm[i]
#         for j in range(i + 1, N):
#             cost += agents[u]["O"] * agents[perm[j]]["pin"]
#         cost += agents[u]["pout"] * agents[u]["O"]
        
#     if cost > B:
#         return 0.0, cost, f"Cost {cost} exceeded budget {B}"
        
#     Q = 50.0
#     U = Q + 100.0 * (N - 1)
#     G = sum(agents[i]["O"] * 5 for i in range(N))
#     points = 100.0 * ((Q + G) / U) * math.exp(-cost / max(1.0, float(B))) * math.exp(-0.002 * E)
#     return points, cost, f"Valid! Cost={cost}/{B}, E={E}"

# def run_benchmark(cfg_list, test_files, timeout=7.0, verbose=False):
#     env = os.environ.copy()
#     env["V7CFG"] = cfg_to_str(cfg_list)
    
#     total_score = 0.0
#     costs = []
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
#                     print(f"  [!] Test {idx+1} exited with code {p.returncode}")
#                 costs.append(0)
#                 continue
                
#             score, cost, reason = score_solution(inp, p.stdout)
#             costs.append(cost)
#             if verbose:
#                 print(f"  [+] Test {idx+1} ({tpath}): Score = {score:.4f} ({reason}) [{elapsed:.2f}s]")
#             total_score += score
            
#         except subprocess.TimeoutExpired:
#             if verbose:
#                 print(f"  [!] Test {idx+1} TIMED OUT after {timeout}s")
#             costs.append(0)
#             continue
#         except Exception as e:
#             if verbose:
#                 print(f"  [!] Test {idx+1} Exception: {e}")
#             costs.append(0)
#             continue
            
#     return total_score, costs

# # ---------------------------------------------------------
# # Qwen Parameter Proposal & Fallback
# # ---------------------------------------------------------
# def ask_qwen_for_parameters(best_cfg, best_score, history):
#     history_lines = ""
#     for cfg, sc in history[-5:]:
#         history_lines += f"Score: {sc:.4f} | Config: {cfg_to_str(cfg)}\n"

#     prompt = f"""You are an expert algorithm optimizer tuning simulated annealing for Codeforces 2291A.
# Best score so far: {best_score:.4f}
# Current best parameters:
# 1. rhoTight: {best_cfg[0]:.4f} (range: 0.3 - 0.8)
# 2. rhoLoose: {best_cfg[1]:.4f} (range: 0.1 - 0.5)
# 3. validSample: {int(best_cfg[2])} (0 or 1)
# 4. crossRestart: {int(best_cfg[3])} (0 or 1)
# 5. tMul: {best_cfg[4]:.4f} (range: 0.4 - 1.0)
# 6. dbShare: {best_cfg[5]:.4f} (range: 0.01 - 0.10)
# 7. gainBoost: {best_cfg[6]:.4f} (range: 1.0 - 2.5)
# 8. wbTight: {best_cfg[7]:.2f} (range: 200.0 - 800.0)
# 9. cyclesMul: {best_cfg[8]:.4f} (range: 0.5 - 2.0)
# 10. rrMul: {best_cfg[9]:.4f} (range: 0.5 - 2.0)

# Recent attempts:
# {history_lines}

# Suggest 10 improved numbers that explore a different area of the search space.
# Output EXACTLY 10 space-separated numbers on one single line. Nothing else.
# Example:
# 0.62 0.35 1 1 0.90 0.04 1.8 480.0 1.2 1.1"""

#     payload = {
#         "model": MODEL_NAME,
#         "prompt": prompt,
#         "stream": False,
#         "options": {"temperature": 0.8, "num_predict": 64}
#     }
    
#     try:
#         data = json.dumps(payload).encode("utf-8")
#         req = urllib.request.Request(OLLAMA_URL, data=data, headers={"Content-Type": "application/json"})
#         with urllib.request.urlopen(req, timeout=15) as resp:
#             res_json = json.loads(resp.read().decode("utf-8"))
#             raw = res_json.get("response", "").strip()
#             tokens = re.findall(r"[-+]?(?:\d*\.\d+|\d+)", raw)
#             if len(tokens) >= 10:
#                 c = [float(x) for x in tokens[:10]]
#                 c[0] = max(0.2, min(0.9, c[0]))
#                 c[1] = max(0.05, min(0.6, c[1]))
#                 c[2] = 1 if c[2] > 0.5 else 0
#                 c[3] = 1 if c[3] > 0.5 else 0
#                 c[4] = max(0.3, min(1.0, c[4]))
#                 c[5] = max(0.005, min(0.15, c[5]))
#                 c[6] = max(0.8, min(3.0, c[6]))
#                 c[7] = max(150.0, min(900.0, c[7]))
#                 c[8] = max(0.4, min(2.5, c[8]))
#                 c[9] = max(0.4, min(2.5, c[9]))
#                 return c
#     except Exception:
#         pass
        
#     # Mutation fallback
#     c = list(best_cfg)
#     c[0] = max(0.2, min(0.9, c[0] + random.uniform(-0.08, 0.08)))
#     c[1] = max(0.05, min(0.6, c[1] + random.uniform(-0.06, 0.06)))
#     c[4] = max(0.3, min(1.0, c[4] + random.uniform(-0.1, 0.1)))
#     c[5] = max(0.005, min(0.12, c[5] + random.uniform(-0.02, 0.02)))
#     c[6] = max(0.8, min(2.8, c[6] + random.uniform(-0.25, 0.25)))
#     c[7] = max(150.0, min(850.0, c[7] + random.uniform(-60.0, 60.0)))
#     c[8] = max(0.4, min(2.5, c[8] + random.uniform(-0.2, 0.2)))
#     c[9] = max(0.4, min(2.5, c[9] + random.uniform(-0.2, 0.2)))
#     return c

# # ---------------------------------------------------------
# # Main Execution Loop
# # ---------------------------------------------------------
# def main():
#     print(f"[*] Starting Qwen Optimization Agent [{WORKER_ID}]")
    
#     print("[*] Compiling submit_v7.cpp with -O3 -std=c++17...")
#     res = subprocess.run(
#         ["g++", "-O3", "-std=c++17", "-march=native", "-pipe", "submit_v7.cpp", "-o", "solver_engine"],
#         capture_output=True, text=True
#     )
#     if res.returncode != 0:
#         print("[!] FATAL: Failed to compile submit_v7.cpp!")
#         print(res.stderr)
#         sys.exit(1)
#     print("[+] Solver compiled successfully to ./solver_engine")

#     inspect_solver_internals()

#     print("[*] Generating 3 mathematically guaranteed FEASIBLE multi-chain benchmarks...")
#     test_files = prepare_test_suite()
#     print("[+] Benchmarks ready: 4-chain, 6-chain, and 8-chain DAG topologies.")

#     print("\n[*] --- RUNNING DIAGNOSTIC CHECK ON BASELINE CONFIGURATION ---")
#     baseline_score, baseline_costs = run_benchmark(DEFAULT_CFG, test_files, timeout=7.0, verbose=True)
#     print(f"[*] Baseline Total Score: {baseline_score:.4f} | Costs: {baseline_costs}\n")
    
#     if baseline_score <= 0.0:
#         print("[!] FATAL ERROR: Baseline score is 0.0000!")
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
#         print(f"--- [{WORKER_ID}] Iter {iteration:04d} | Elapsed: {elapsed_min:.1f}m / {TOTAL_BUDGET_MINUTES:.0f}m | Best: {best_score:.4f} ---")
        
#         cand_cfg = ask_qwen_for_parameters(best_cfg, best_score, history)
#         score, costs = run_benchmark(cand_cfg, test_files, timeout=7.0, verbose=False)
        
#         delta = score - best_score
#         print(f"[*] Proposed: rhoTight={cand_cfg[0]:.2f} tMul={cand_cfg[4]:.2f} gainBoost={cand_cfg[6]:.2f} wbTight={cand_cfg[7]:.0f}")
#         print(f"[*] Candidate Score: {score:.4f} (Delta: {delta:+.4f}) | Costs: {costs}")
        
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

























# #!/usr/bin/env python3
# """
# Multi-worker collaborative Qwen optimizer for CF 2291A.

# Design:
#   - Each worker runs fully parallel (no concurrency bottleneck).
#   - Per-worker log files → owned by one worker → never conflict.
#   - state/global_best.json → contested → git pull+push retry loop.
#   - Workers read teammate logs → Qwen sees "discussion" context.
#   - Personalities enforce search diversity across workers.
# """

# import os, sys, json, math, random, re, subprocess, time, urllib.request

# WORKER_ID = os.environ.get("WORKER_ID") or f"w{random.randint(100, 999)}"
# OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
# MODEL_NAME = "qwen2.5-coder:1.5b"
# TOTAL_BUDGET_MIN = 315.0
# SYNC_INTERVAL_SEC = 240
# START_TIME = time.time()
# LAST_SYNC_TIME = 0

# DEFAULT_CFG = [0.55, 0.30, 1, 1, 1.0, 0.02, 1.6, 400.0, 1.0, 1.0]

# PERSONALITIES = {
#     "explorer":    "You pick WILD, high-variance configs far from the current best.",
#     "exploiter":   "You make SMALL, conservative refinements around the current best.",
#     "tmul_hi":     "You favor HIGH tMul (0.85-1.0) for longer thorough SA.",
#     "tmul_lo":     "You favor LOW tMul (0.4-0.7) for many quick restarts.",
#     "gain_hi":     "You favor HIGH gainBoost (2.0-2.8) to weight Smith's rule.",
#     "cycle_focus": "You focus on cyclesMul and rrMul for restart tuning.",
#     "restart":     "You force crossRestart=1 and explore validSample=1 paths.",
#     "balanced":    "You balance all parameters evenly.",
# }

# def cfg_to_str(c):
#     return (f"{c[0]:.4f} {c[1]:.4f} {int(round(c[2]))} {int(round(c[3]))} "
#             f"{c[4]:.4f} {c[5]:.4f} {c[6]:.4f} {c[7]:.2f} "
#             f"{c[8]:.4f} {c[9]:.4f}")

# def clamp_cfg(c):
#     return [
#         max(0.3, min(0.9, c[0])),
#         max(0.1, min(0.5, c[1])),
#         1.0 if c[2] > 0.5 else 0.0,
#         1.0 if c[3] > 0.5 else 0.0,
#         max(0.4, min(1.0, c[4])),
#         max(0.01, min(0.15, c[5])),
#         max(0.8, min(2.8, c[6])),
#         max(150.0, min(800.0, c[7])),
#         max(0.4, min(2.5, c[8])),
#         max(0.4, min(2.5, c[9])),
#     ]

# def random_cfg():
#     return [
#         random.uniform(0.3, 0.9),
#         random.uniform(0.1, 0.5),
#         random.choice([0.0, 1.0]),
#         random.choice([0.0, 1.0]),
#         random.uniform(0.4, 1.0),
#         random.uniform(0.01, 0.15),
#         random.uniform(0.8, 2.8),
#         random.uniform(150, 800),
#         random.uniform(0.4, 2.5),
#         random.uniform(0.4, 2.5),
#     ]

# def worker_personality():
#     nums = re.sub(r"\D", "", WORKER_ID)
#     idx = int(nums) if nums else hash(WORKER_ID) % 1000
#     keys = list(PERSONALITIES.keys())
#     return keys[idx % len(keys)]

# def has_git():
#     try:
#         return subprocess.run(["git", "rev-parse", "--git-dir"],
#                               capture_output=True, timeout=5).returncode == 0
#     except:
#         return False

# # ------------------------------------------------------------------
# # Git-based collaboration
# # ------------------------------------------------------------------
# def git_fetch_state():
#     if not has_git():
#         return
#     try:
#         subprocess.run(["git", "fetch", "origin", "main"],
#                        check=False, capture_output=True, timeout=15)
#         subprocess.run(["git", "checkout", "origin/main", "--", "state/"],
#                        check=False, capture_output=True, timeout=15)
#     except:
#         pass

# def git_fetch_workers():
#     if not has_git():
#         return
#     try:
#         subprocess.run(["git", "fetch", "origin", "main"],
#                        check=False, capture_output=True, timeout=15)
#         subprocess.run(["git", "checkout", "origin/main", "--", "workers/"],
#                        check=False, capture_output=True, timeout=15)
#     except:
#         pass

# def git_publish(paths, message, max_attempts=5):
#     if not has_git():
#         return False
#     for _ in range(max_attempts):
#         subprocess.run(["git", "add"] + paths, check=False, capture_output=True)
#         c = subprocess.run(["git", "commit", "-m", message],
#                            check=False, capture_output=True)
#         if c.returncode != 0:
#             return True  # Nothing to commit
#         p = subprocess.run(["git", "push", "origin", "main"],
#                            check=False, capture_output=True, timeout=30)
#         if p.returncode == 0:
#             return True
#         subprocess.run(["git", "reset", "--hard", "HEAD~1"],
#                        check=False, capture_output=True)
#         subprocess.run(["git", "fetch", "origin", "main"],
#                        check=False, capture_output=True, timeout=15)
#         time.sleep(random.uniform(2, 7))
#     return False

# # ------------------------------------------------------------------
# # Global best (contested)
# # ------------------------------------------------------------------
# def read_global_best():
#     if has_git():
#         try:
#             subprocess.run(["git", "fetch", "origin", "main"],
#                            check=False, capture_output=True, timeout=10)
#             subprocess.run(["git", "checkout", "origin/main", "--",
#                             "state/global_best.json"],
#                            check=False, capture_output=True, timeout=10)
#         except:
#             pass
#     try:
#         with open("state/global_best.json") as f:
#             d = json.load(f)
#         return (float(d.get("score", 0.0)), d.get("cfg", DEFAULT_CFG),
#                 int(d.get("seed", 0)), d.get("author", "?"))
#     except:
#         return (0.0, DEFAULT_CFG, 0, "none")

# def publish_global_best(score, cfg, seed, source_code):
#     os.makedirs("state", exist_ok=True)
#     for _ in range(6):
#         git_fetch_state()
#         cur_score, cur_cfg, cur_seed, cur_author = read_global_best()
#         if score <= cur_score:
#             return (cur_score, cur_cfg, cur_seed, cur_author)
#         new_state = {"score": score, "cfg": cfg, "seed": seed,
#                      "author": WORKER_ID, "timestamp": time.time()}
#         with open("state/global_best.json", "w") as f:
#             json.dump(new_state, f, indent=2)
#         with open("best_solution.cpp", "w") as f:
#             f.write(bake_config(source_code, cfg, seed))
#         with open("best_score.txt", "w") as f:
#             f.write(f"{score:.10f}\n")
#         with open("best_cfg.txt", "w") as f:
#             f.write(cfg_to_str(cfg) + "\n")
#         ok = git_publish(
#             ["state/global_best.json", "best_solution.cpp",
#              "best_score.txt", "best_cfg.txt"],
#             f"[{WORKER_ID}] NEW PB: {score:.4f}", max_attempts=1,
#         )
#         if ok:
#             print(f"    [✓] Published new global PB: {score:.4f}")
#             return (score, cfg, seed, WORKER_ID)
#         time.sleep(random.uniform(3, 10))
#     return read_global_best()

# # ------------------------------------------------------------------
# # Worker log
# # ------------------------------------------------------------------
# def log_worker_entry(entry):
#     os.makedirs("workers", exist_ok=True)
#     path = f"workers/worker-{WORKER_ID}.jsonl"
#     with open(path, "a") as f:
#         f.write(json.dumps(entry) + "\n")
#     return path

# def sync_worker_log():
#     path = f"workers/worker-{WORKER_ID}.jsonl"
#     if os.path.exists(path):
#         git_publish([path], f"[{WORKER_ID}] log", max_attempts=3)

# # ------------------------------------------------------------------
# # Teammate discoveries
# # ------------------------------------------------------------------
# def read_teammate_discoveries():
#     git_fetch_workers()
#     discoveries = []
#     if not os.path.exists("workers"):
#         return discoveries
#     for fname in os.listdir("workers"):
#         if not fname.endswith(".jsonl"):
#             continue
#         if fname == f"worker-{WORKER_ID}.jsonl":
#             continue
#         try:
#             with open(f"workers/{fname}") as f:
#                 for line in f.readlines()[-5:]:
#                     discoveries.append(json.loads(line))
#         except:
#             pass
#     return discoveries

# # ------------------------------------------------------------------
# # Source patching (V7SEED)
# # ------------------------------------------------------------------
# def patch_source():
#     with open("submit_v7.cpp", "r", errors="ignore") as f:
#         src = f.read()
#     original = src
#     rng_pat = re.compile(r"(mt19937(?:_64)?\s+\w+\s*)\(\s*(\d+)\s*\)")
#     if rng_pat.findall(src):
#         src = rng_pat.sub(
#             r'\1(getenv("V7SEED") ? (unsigned)atoi(getenv("V7SEED")) '
#             r': (unsigned)chrono::steady_clock::now().time_since_epoch().count())',
#             src)
#         print("[+] Patched mt19937 to honor V7SEED")
#     if re.search(r"\bsrand\s*\(\s*\d+\s*\)", src):
#         src = re.sub(
#             r"\bsrand\s*\(\s*\d+\s*\)",
#             'srand(getenv("V7SEED") ? (unsigned)atoi(getenv("V7SEED")) : (unsigned)time(0))',
#             src)
#         print("[+] Patched srand")
#     if src != original:
#         with open("solver_runtime.cpp", "w") as f:
#             f.write(src)
#         return "solver_runtime.cpp"
#     return "submit_v7.cpp"

# def bake_config(source, cfg, seed):
#     cfg_str = cfg_to_str(cfg)
#     bake = (f'\n\tif (!getenv("V7CFG")) setenv("V7CFG", "{cfg_str}", 1);\n'
#             f'\tif (!getenv("V7SEED")) setenv("V7SEED", "{seed}", 1);\n')
#     return re.sub(r"(int\s+main\s*\([^)]*\)\s*\{)", r"\1" + bake, source, count=1)

# # ------------------------------------------------------------------
# # Benchmarks & scorer
# # ------------------------------------------------------------------
# def generate_benchmarks():
#     os.makedirs("bench_tests", exist_ok=True)
#     files = []
#     specs = [(24, 4, 10, "bench_tests/bench_small.in", 111),
#              (48, 6, 15, "bench_tests/bench_med.in", 222),
#              (80, 8, 20, "bench_tests/bench_large.in", 333)]
#     for N, chains, L0, path, seed in specs:
#         rng = random.Random(seed)
#         slack = max(5, N // 3)
#         agents = []
#         for i in range(1, N + 1):
#             pin = rng.randint(2, 25); pout = rng.randint(2, 25)
#             O = rng.randint(15, 80)
#             L = max(1, i - rng.randint(1, slack))
#             R = min(N, i + rng.randint(1, slack))
#             agents.append((pin, pout, L, R, O))
#         edges = []
#         for c in range(chains):
#             nodes = [n for n in range(1, N + 1) if n % chains == c]
#             for k in range(len(nodes) - 1):
#                 if nodes[k] < nodes[k + 1]:
#                     edges.append((nodes[k], nodes[k + 1]))
#         sum_pin = sum(a[0] for a in agents)
#         gt_cost = L0 * sum_pin
#         for i in range(N):
#             for j in range(i + 1, N):
#                 gt_cost += agents[i][4] * agents[j][0]
#             gt_cost += agents[i][1] * agents[i][4]
#         B = int(gt_cost * 1.8) + 200000
#         with open(path, "w") as f:
#             f.write(f"{N} {len(edges)} {B} {L0}\n")
#             for a in agents:
#                 f.write(f"{a[0]} {a[1]} {a[2]} {a[3]} {a[4]}\n")
#             for u, v in edges:
#                 f.write(f"{u} {v}\n")
#         files.append(path)
#     return files

# def score_solution(inp_str, out_str):
#     lines = [l.strip() for l in inp_str.strip().split("\n") if l.strip()]
#     if not lines:
#         return 0.0, 0
#     p = lines[0].split()
#     N, M, B, L0 = int(p[0]), int(p[1]), int(p[2]), int(p[3])
#     agents = []
#     for i in range(1, N + 1):
#         q = lines[i].split()
#         agents.append((int(q[0]), int(q[1]), int(q[2]), int(q[3]), int(q[4])))
#     edges = []
#     for i in range(N + 1, N + 1 + M):
#         u, v = lines[i].split()
#         edges.append((int(u) - 1, int(v) - 1))
#     perm = []
#     for t in out_str.strip().split():
#         if t.lstrip("-").isdigit():
#             v = int(t)
#             if 1 <= v <= N:
#                 perm.append(v - 1)
#     if len(perm) < N or len(set(perm)) != N:
#         return 0.0, 0
#     pos = {n: i + 1 for i, n in enumerate(perm)}
#     for i in range(N):
#         if not (agents[i][2] <= pos[i] <= agents[i][3]):
#             return 0.0, 0
#     E = sum(1 for u, v in edges if pos[u] > pos[v])
#     sum_pin = sum(a[0] for a in agents)
#     cost = L0 * sum_pin
#     for i in range(N):
#         u = perm[i]
#         for j in range(i + 1, N):
#             cost += agents[u][4] * agents[perm[j]][0]
#         cost += agents[u][1] * agents[u][4]
#     if cost > B:
#         return 0.0, cost
#     Q, U = 50.0, 50.0 + 100.0 * (N - 1)
#     G = sum(agents[i][4] * 5 for i in range(N))
#     return (100.0 * ((Q + G) / U)
#             * math.exp(-cost / max(1.0, float(B)))
#             * math.exp(-0.002 * E)), cost

# def run_benchmark(cfg, tests, seed, timeout=7.0, verbose=False):
#     env = os.environ.copy()
#     env["V7CFG"] = cfg_to_str(cfg)
#     env["V7SEED"] = str(seed)
#     env["SOL_TL"] = "1.2"
#     total, costs = 0.0, []
#     for idx, tp in enumerate(tests):
#         with open(tp) as f:
#             inp = f.read()
#         try:
#             p = subprocess.run(["./solver_engine"], input=inp,
#                                capture_output=True, text=True,
#                                timeout=timeout, env=env)
#             if p.returncode != 0:
#                 costs.append(0); continue
#             s, c = score_solution(inp, p.stdout)
#             costs.append(c); total += s
#             if verbose:
#                 print(f"      Test {idx+1}: score={s:.4f} cost={c}")
#         except subprocess.TimeoutExpired:
#             costs.append(0)
#             if verbose:
#                 print(f"      Test {idx+1}: TIMEOUT")
#         except Exception as e:
#             costs.append(0)
#             if verbose:
#                 print(f"      Test {idx+1}: {e}")
#     return total, costs

# # ------------------------------------------------------------------
# # Qwen with teammate context
# # ------------------------------------------------------------------
# def ask_qwen(best_cfg, best_score, global_score, global_author,
#              personality_key, history):
#     teammates = read_teammate_discoveries()
#     teammates_sorted = sorted(teammates, key=lambda d: -d.get("score", 0))[:5]
#     team_block = "\n".join(
#         f"  [{d.get('worker','?')}] score={d.get('score',0):.4f} "
#         f"cfg={cfg_to_str(d.get('cfg', DEFAULT_CFG))}"
#         for d in teammates_sorted
#     ) or "  (none yet)"

#     hist = "\n".join(
#         f"  score={sc:.4f} cfg={cfg_to_str(cg)}" for cg, sc in history[-3:]
#     ) or "  (none yet)"

#     prompt = (
#         f"You are Worker {WORKER_ID} in a team of AI agents solving CF 2291A.\n\n"
#         f"PERSONALITY: {PERSONALITIES[personality_key]}\n\n"
#         f"YOUR best: {best_score:.4f}  cfg: {cfg_to_str(best_cfg)}\n"
#         f"GLOBAL best: {global_score:.4f} (by {global_author})\n\n"
#         f"TEAMMATES' recent discoveries:\n{team_block}\n\n"
#         f"YOUR recent attempts:\n{hist}\n\n"
#         f"Propose 10 new hyperparameters. Learn from teammates. Follow your personality.\n"
#         f"Ranges: 0.3-0.9  0.1-0.5  0/1  0/1  0.4-1.0  0.01-0.15  0.8-2.8  150-800  0.4-2.5  0.4-2.5\n"
#         f"Reply ONLY with 10 space-separated numbers."
#     )
#     payload = {"model": MODEL_NAME, "prompt": prompt, "stream": False,
#                "options": {"temperature": 0.9, "num_predict": 64}}
#     try:
#         req = urllib.request.Request(
#             OLLAMA_URL, data=json.dumps(payload).encode(),
#             headers={"Content-Type": "application/json"})
#         with urllib.request.urlopen(req, timeout=15) as resp:
#             raw = json.loads(resp.read().decode()).get("response", "")
#             toks = re.findall(r"[-+]?(?:\d*\.\d+|\d+)", raw)
#             if len(toks) >= 10:
#                 return clamp_cfg([float(t) for t in toks[:10]])
#     except:
#         pass

#     if personality_key == "explorer":
#         return random_cfg()
#     cand = list(best_cfg)
#     for i, (lo, hi) in enumerate([(0.3,0.9),(0.1,0.5),(0,1),(0,1),
#                                    (0.4,1.0),(0.01,0.15),(0.8,2.8),
#                                    (150,800),(0.4,2.5),(0.4,2.5)]):
#         if i in (2, 3):
#             cand[i] = random.choice([0.0, 1.0])
#         else:
#             rng = hi - lo
#             cand[i] = max(lo, min(hi, cand[i] + random.uniform(-0.1, 0.1) * rng))
#     return clamp_cfg(cand)

# # ------------------------------------------------------------------
# # Main
# # ------------------------------------------------------------------
# def main():
#     personality = worker_personality()
#     print(f"[*] ========== Worker [{WORKER_ID}] | personality={personality} ==========")

#     source_file = patch_source()
#     print(f"[*] Compiling {source_file}...")
#     r = subprocess.run(
#         ["g++", "-O3", "-std=c++17", "-march=native", "-pipe",
#          source_file, "-o", "solver_engine"],
#         capture_output=True, text=True)
#     if r.returncode != 0:
#         r = subprocess.run(["g++", "-O3", "-std=c++17",
#                             source_file, "-o", "solver_engine"],
#                            capture_output=True, text=True)
#         if r.returncode != 0:
#             print(r.stderr[:1500]); sys.exit(1)
#     print("[+] Compiled OK")

#     with open("submit_v7.cpp") as f:
#         source_code = f.read()

#     tests = generate_benchmarks()

#     # Read global state at startup
#     global_score, global_cfg, global_seed, global_author = read_global_best()
#     print(f"[*] Global best from team: {global_score:.4f} (by {global_author})")

#     # Baseline
#     print("\n[*] Baseline diagnostic...")
#     base_score, _ = run_benchmark(DEFAULT_CFG, tests, seed=100, verbose=True)
#     print(f"[*] Baseline: {base_score:.4f}\n")
#     if base_score <= 0.0:
#         print("[!] FATAL: baseline zero."); sys.exit(1)

#     # Start from better of (baseline, global best)
#     if global_score > base_score:
#         best_score, best_cfg, best_seed = global_score, global_cfg, global_seed
#         print(f"[+] Adopted global best as starting point: {best_score:.4f}")
#     else:
#         best_score, best_cfg, best_seed = base_score, list(DEFAULT_CFG), 100

#     history = []
#     iteration = 0

#     while True:
#         elapsed = (time.time() - START_TIME) / 60.0
#         if elapsed >= TOTAL_BUDGET_MIN:
#             print(f"\n[+] Budget exhausted after {elapsed:.1f}m")
#             break

#         iteration += 1
#         iter_seed = random.randint(1, 2**30)
#         cand_cfg = ask_qwen(best_cfg, best_score,
#                             global_score, global_author,
#                             personality, history)
#         score, costs = run_benchmark(cand_cfg, tests, seed=iter_seed)
#         delta = score - best_score

#         log_worker_entry({
#             "worker": WORKER_ID, "iter": iteration,
#             "score": score, "cfg": cand_cfg, "seed": iter_seed,
#             "costs": costs, "time": time.time(),
#         })

#         tag = " 🎉 NEW BEST" if score > best_score else ""
#         print(f"[{WORKER_ID}] #{iteration:04d} t={elapsed:5.1f}m | "
#               f"score={score:8.4f} best={best_score:8.4f} "
#               f"global={global_score:8.4f} Δ={delta:+8.4f}{tag}")

#         if score > best_score:
#             best_score = score
#             best_cfg = list(cand_cfg)
#             best_seed = iter_seed

#             if score > global_score:
#                 new_global = publish_global_best(score, best_cfg,
#                                                  best_seed, source_code)
#                 global_score, global_cfg, global_seed, global_author = new_global

#         history.append((cand_cfg, score))
#         if len(history) > 15:
#             history.pop(0)

#         # Periodic sync with teammates
#         now = time.time()
#         if (now - LAST_SYNC_TIME) > SYNC_INTERVAL_SEC:
#             sync_worker_log()
#             gs, gc, gseed, gauth = read_global_best()
#             if gs > global_score:
#                 print(f"[*] Team update: {gauth} achieved {gs:.4f}")
#                 global_score, global_cfg, global_seed, global_author = gs, gc, gseed, gauth
#                 if gs > best_score:
#                     best_score, best_cfg, best_seed = gs, gc, gseed
#                     print(f"[+] Adopted teammate's config as new baseline")
#             upd = time.time()
#             globals()["LAST_SYNC_TIME"] = upd

#     # Final sync
#     sync_worker_log()
#     print(f"\n[*] Worker [{WORKER_ID}] done. Local best: {best_score:.4f}")

# if __name__ == "__main__":
#     main()


















#!/usr/bin/env python3
"""
optimizer.py — Qwen-driven config search for CF 2291A (Multi-Agent Collaboration Routing).

Contract:
  - Solver binary reads ONE instance in the exact CF 2291A format from stdin.
  - Writes exactly N space-separated 1-based agent IDs to stdout.
  - Configuration passed via env var V7CFG = 10 space-separated numbers
    (matches submit_v7.cpp / submit_v9.cpp interface).

What this fixes over the previous optimizer.py:
  1. Correct CF 2291A parser: header `N L0 B`, then N lines `Q O pin pout`,
     then NxN S, then NxN R, then M + M edges, then N window lines.
  2. Correct objective: 100 * (Q+G)/U * exp(-Cost/B) * exp(-0.002*E)  [exact].
  3. Hard-constraint validation: permutation, precedence, windows, budget.
  4. Stratified corpus: 8 families x 8 seeds = 64 tests.
  5. Racing tiers 8 / 16 / 32 to make the loop iteration-cheap.
  6. Champion + memory persisted across workflow runs (git-committed).
"""
import glob
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import urllib.request
import urllib.error

# ------------------------------------------------------------------ constants
WORKER_ID           = os.environ.get("WORKER_ID", "worker-1")
OLLAMA_HOST         = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_URL          = OLLAMA_HOST.rstrip("/") + "/api/generate"
MODEL_NAME          = os.environ.get("OLLAMA_MODEL", "qwen2.5-coder:1.5b")
TIME_BUDGET_MINUTES = float(os.environ.get("TIME_BUDGET_MINUTES", "300"))
SOLVER_FILE         = os.environ.get("SOLVER_FILE", "submit_v7.cpp")
SOLVER_EXE          = "./solver_engine"
CORPUS_DIR          = "bench_tests"
TIMEOUT_PER_TEST    = float(os.environ.get("TIMEOUT_PER_TEST", "6.5"))
START_TIME          = time.time()

# 10 hyperparameters (matching submit_v7.cpp / submit_v9.cpp V7CFG contract)
PARAM_NAMES  = ["rhoTight", "rhoLoose", "validSample", "crossRestart", "tMul",
                "dbShare", "gainBoost", "wbTight", "cyclesMul", "rrMul"]
PARAM_BOUNDS = [
    (0.20, 0.90), (0.05, 0.60), (0, 1),     (0, 1),     (0.15, 1.00),
    (0.005, 0.20),(0.50, 3.00),(100.0, 1000.0),(0.30, 3.00), (0.30, 3.00),
]
PARAM_TYPES = ["float", "float", "bool", "bool", "float",
               "float", "float", "float", "float", "float"]
DEFAULT_CFG = [0.55, 0.30, 1, 1, 1.0, 0.02, 1.6, 400.0, 1.0, 1.0]
FAMILIES    = ["pure_gain", "pure_cost", "risk_heavy", "budget_critical",
               "dense_dag", "tight_window", "small_N", "uniform"]
SEEDS_PER_FAMILY = 8


def cfg_to_str(cfg):
    """Same shape submit_v7/v9 expect: 4/4/0/0/4/4/4/2/4/4 decimals."""
    out = []
    for i, v in enumerate(cfg):
        if PARAM_TYPES[i] == "bool":
            out.append(str(int(round(v))))
        elif i == 7:                       # wbTight uses 2 decimals
            out.append(f"{v:.2f}")
        else:
            out.append(f"{v:.4f}")
    return " ".join(out)


def atomic_write(path, content):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(content)
    os.replace(tmp, path)


# ----------------------------------------------- CF 2291A parser and scorer
def parse_instance(text):
    """Parse CF 2291A instance. Raises ValueError on malformed input."""
    toks = text.split()
    it = iter(toks)

    def nxt():
        try:
            return next(it)
        except StopIteration:
            raise ValueError("input truncated")

    N = int(nxt()); L0 = int(nxt()); B = int(nxt())
    if not (1 <= N <= 500):        raise ValueError(f"N={N}")
    if not (1 <= L0 <= 200000):    raise ValueError(f"L0={L0}")
    if not (1 <= B <= 10**15):     raise ValueError(f"B={B}")

    Q    = [0.0] * N
    O    = [0]   * N
    pin  = [0]   * N
    pout = [0]   * N
    for i in range(N):
        Q[i] = float(nxt()); O[i] = int(nxt()); pin[i] = int(nxt()); pout[i] = int(nxt())

    S = [[0.0] * N for _ in range(N)]
    for i in range(N):
        for j in range(N):
            S[i][j] = float(nxt())

    R = [[0.0] * N for _ in range(N)]
    for i in range(N):
        for j in range(N):
            R[i][j] = float(nxt())

    M = int(nxt())
    edges = []
    for _ in range(M):
        u = int(nxt()) - 1; v = int(nxt()) - 1
        edges.append((u, v))

    windows = []
    for _ in range(N):
        l = int(nxt()); r = int(nxt())
        windows.append((l, r))

    return {"N": N, "L0": L0, "B": B, "Q": Q, "O": O, "pin": pin, "pout": pout,
            "S": S, "R": R, "edges": edges, "windows": windows}


def score_output(inst, out_text):
    """Validate + score. Returns (points, reason, is_valid)."""
    N = inst["N"]
    toks = out_text.strip().split()
    perm = []
    for t in toks:
        t = t.lstrip("0") or "0"
        if t.isdigit():
            v = int(t)
            if 1 <= v <= N:
                perm.append(v - 1)
    if len(perm) < N:
        return 0.0, f"short permutation ({len(perm)} < {N})", False
    perm = perm[:N]
    if len(set(perm)) != N:
        return 0.0, "duplicate IDs", False

    pos = [0] * N
    for k, node in enumerate(perm):
        pos[node] = k + 1

    for i in range(N):
        l, r = inst["windows"][i]
        if not (l <= pos[i] <= r):
            return 0.0, f"window: id {i+1} pos {pos[i]} not in [{l},{r}]", False

    for u, v in inst["edges"]:
        if pos[u] >= pos[v]:
            return 0.0, f"precedence: {u+1} -> {v+1} violated", False

    T = inst["L0"]
    cost = 0.0
    for node in perm:
        cost += inst["pin"][node] * T + inst["pout"][node] * inst["O"][node]
        T += inst["O"][node]
    if cost > inst["B"]:
        return 0.0, f"budget: cost {cost:.0f} > B {inst['B']}", False

    Q_total = sum(inst["Q"])
    G = 0.0
    E = 0.0
    for k in range(N - 1):
        a, b = perm[k], perm[k + 1]
        G += inst["S"][a][b]
        E += inst["R"][a][b]

    U = Q_total + 100.0 * (N - 1)
    quality = 1.0 if U < 1e-9 else (Q_total + G) / U
    pts = 100.0 * quality * math.exp(-cost / inst["B"]) * math.exp(-0.002 * E)
    return pts, f"cost={cost:.0f}/{inst['B']} E={E:.2f} G={G:.2f}", True


# ------------------------------------------------------------- corpus builder
def gen_instance(family, seed):
    """Deterministic, guaranteed-feasible instance for `family` at `seed`."""
    fam_idx = FAMILIES.index(family)
    rng = random.Random(seed * 1000 + fam_idx)

    if   family == "small_N": N = rng.choice([4, 8, 12, 16])
    elif family in ("pure_gain", "pure_cost", "risk_heavy"): N = rng.choice([50, 80, 120, 200])
    else:                      N = rng.choice([100, 150, 250, 400])

    L0 = rng.choice([1, 10, 100, 1000, 10000]) if N >= 50 else rng.choice([1, 10, 50])

    O    = [rng.randint(500, 50000) for _ in range(N)]
    pin  = [rng.randint(1, 10000)    for _ in range(N)]
    pout = [rng.randint(1, 10000)    for _ in range(N)]

    if   family == "pure_gain":     Q = [0.0] * N
    elif family == "pure_cost":     Q = [rng.uniform(0, 30) for _ in range(N)]
    elif family == "risk_heavy":    Q = [rng.uniform(0, 30) for _ in range(N)]
    else:                            Q = [rng.uniform(0, 60) for _ in range(N)]

    if   family == "pure_gain":      Sd, Sm = 0.50, 100.0; Rd, Rm = 0.00, 0.00
    elif family == "pure_cost":      Sd, Sm = 0.00,   0.0; Rd, Rm = 0.00, 0.00
    elif family == "risk_heavy":     Sd, Sm = 0.15,  30.0; Rd, Rm = 0.90, 0.90
    elif family == "budget_critical":Sd, Sm = 0.10,  30.0; Rd, Rm = 0.10, 0.30
    elif family == "dense_dag":      Sd, Sm = 0.30,  50.0; Rd, Rm = 0.20, 0.40
    elif family == "tight_window":   Sd, Sm = 0.30,  50.0; Rd, Rm = 0.20, 0.40
    elif family == "small_N":        Sd, Sm = 0.50,  80.0; Rd, Rm = 0.30, 0.50
    else:                            Sd, Sm = 0.30,  60.0; Rd, Rm = 0.30, 0.60

    S = [[0.0] * N for _ in range(N)]
    if Sd > 0:
        for i in range(N):
            for j in range(N):
                if i != j and rng.random() < Sd:
                    S[i][j] = rng.uniform(0, Sm)
    R = [[0.0] * N for _ in range(N)]
    if Rd > 0:
        for i in range(N):
            for j in range(N):
                if i != j and rng.random() < Rd:
                    R[i][j] = rng.uniform(0, Rm)

    # Ground-truth feasible order = Smith order (minimises the pairwise cost term).
    gt = sorted(range(N), key=lambda i: (O[i] / max(1, pin[i]), i))
    gt_pos = [0] * N
    for k, node in enumerate(gt):
        gt_pos[node] = k + 1

    if   family == "dense_dag":    target_m = int(0.15 * N * N)
    elif family == "small_N":      target_m = int(0.30 * N * N)
    elif family == "tight_window": target_m = int(0.02 * N * N)
    else:                          target_m = max(N, int(0.005 * N * N))
    target_m = min(target_m, N * (N - 1) // 2, 5000)

    edges, seen, tries = [], set(), 0
    while len(edges) < target_m and tries < target_m * 20:
        tries += 1
        u = rng.randrange(N); v = rng.randrange(N)
        if u == v: continue
        if gt_pos[u] >= gt_pos[v]: u, v = v, u
        if (u, v) in seen: continue
        seen.add((u, v)); edges.append((u + 1, v + 1))

    if   family == "tight_window": slack = max(1, int(0.02 * N))
    elif family == "small_N":      slack = max(1, N // 3)
    else:                          slack = max(3, N // 4)

    windows = []
    for i in range(N):
        p = gt_pos[i]
        l = max(1, p - rng.randint(0, slack))
        r = min(N, p + rng.randint(0, slack))
        windows.append((min(l, p), max(r, p)))

    cost_gt, T = 0.0, L0
    for node in gt:
        cost_gt += pin[node] * T + pout[node] * O[node]
        T += O[node]
    B = int(cost_gt * (1.05 if family == "budget_critical" else 1.7)) + 100000

    lines = [f"{N} {L0} {B}"]
    for i in range(N):
        lines.append(f"{Q[i]:.3f} {O[i]} {pin[i]} {pout[i]}")
    for i in range(N):
        lines.append(" ".join(f"{S[i][j]:.3f}" for j in range(N)))
    for i in range(N):
        lines.append(" ".join(f"{R[i][j]:.3f}" for j in range(N)))
    lines.append(str(len(edges)))
    for u, v in edges:
        lines.append(f"{u} {v}")
    for l, r in windows:
        lines.append(f"{l} {r}")
    return "\n".join(lines) + "\n"


def build_corpus_if_missing():
    man_path = os.path.join(CORPUS_DIR, "manifest.json")
    if os.path.exists(man_path):
        with open(man_path) as f:
            man = json.load(f)
        if all(os.path.exists(t["file"]) for t in man["tests"]):
            return man
    os.makedirs(CORPUS_DIR, exist_ok=True)
    tests = []
    for fam in FAMILIES:
        for seed in range(SEEDS_PER_FAMILY):
            fname = f"{fam}_s{seed}.in"
            path = os.path.join(CORPUS_DIR, fname)
            if not os.path.exists(path):
                with open(path, "w") as f:
                    f.write(gen_instance(fam, seed))
            with open(path) as f:
                N = int(f.readline().split()[0])
            tests.append({"file": path, "family": fam, "seed": seed, "N": N})
    man = {"families": FAMILIES, "tests": tests, "seeds_per_family": SEEDS_PER_FAMILY}
    with open(man_path, "w") as f:
        json.dump(man, f, indent=2)
    return man


def select_tier(manifest, tier):
    n_seeds = {0: 1, 1: 2, 2: 4}[tier]
    return [t for t in manifest["tests"] if t["seed"] < n_seeds]


# ---------------------------------------------------------- compile and eval
def find_solver_source():
    if os.path.exists(SOLVER_FILE):
        return SOLVER_FILE
    for c in ("best_source.cpp", "submit_v9.cpp", "submit.cpp", "engine.cpp"):
        if os.path.exists(c):
            return c
    for f in sorted(glob.glob("*.cpp")):
        return f
    return None


def compile_solver(src):
    res = subprocess.run(
        ["g++", "-O3", "-std=c++17", "-march=native", "-pipe", src, "-o", SOLVER_EXE],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"compile failed:\n{res.stderr}")


def evaluate(cfg, tests, manifest, timeout=TIMEOUT_PER_TEST, verbose=False):
    env = os.environ.copy()
    env["V7CFG"] = cfg_to_str(cfg)
    by_family = {}
    total, n_ok, n_bad = 0.0, 0, 0
    for t in tests:
        fam = t["family"]
        with open(t["file"]) as f:
            text = f.read()
        inst = parse_instance(text)
        try:
            p = subprocess.run([SOLVER_EXE], input=text, capture_output=True,
                               text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            n_bad += 1; by_family.setdefault(fam, []).append(0.0); continue
        if p.returncode != 0:
            n_bad += 1; by_family.setdefault(fam, []).append(0.0); continue
        pts, reason, valid = score_output(inst, p.stdout)
        total += pts
        by_family.setdefault(fam, []).append(pts)
        n_ok += (1 if valid else 0)
        n_bad += (0 if valid else 1)
        if verbose and not valid:
            print(f"    INVALID {os.path.basename(t['file'])}: {reason}")

    means = {f: sum(v) / len(v) for f, v in by_family.items()}
    return total, {"n_ok": n_ok, "n_bad": n_bad, "family_means": means}


# ------------------------------------------------------------------ proposal
def mutate(cfg):
    cand = list(cfg)
    n_dims = random.choice([1, 1, 2])
    for _ in range(n_dims):
        i = random.randrange(len(cand))
        lo, hi = PARAM_BOUNDS[i]
        if PARAM_TYPES[i] == "bool":
            cand[i] = 1 - cand[i]
        else:
            cand[i] = max(lo, min(hi, cfg[i] + random.gauss(0, 0.08 * (hi - lo))))
    return cand


def ask_qwen(best_cfg, best_score, per_family, history_lines):
    prompt = f"""You tune 10 hyperparameters of a simulated-annealing solver for a
routing problem. Maximise the total score.

Best overall score so far: {best_score:.4f}
Per-family mean (higher = better, evaluated on stratified corpus):
{json.dumps({k: round(v, 3) for k, v in per_family.items()}, indent=1)}

Current best config (index -> name: value):
{chr(10).join(f"{i}. {PARAM_NAMES[i]}: {best_cfg[i]:.4f} [{PARAM_BOUNDS[i][0]}, {PARAM_BOUNDS[i][1]}]" for i in range(10))}

Recent attempts:
{chr(10).join(history_lines[-10:])}

Suggest ONE improved config. Reply ONLY with 10 space-separated numbers, nothing else."""
    payload = json.dumps({
        "model": MODEL_NAME, "prompt": prompt, "stream": False,
        "options": {"temperature": 0.5, "num_predict": 64},
    }).encode()
    req = urllib.request.Request(OLLAMA_URL, data=payload,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = json.loads(r.read().decode()).get("response", "")
        nums = re.findall(r"[-+]?(?:\d*\.\d+|\d+)", raw)
        if len(nums) >= 10:
            cand = [float(x) for x in nums[:10]]
            for i in range(10):
                lo, hi = PARAM_BOUNDS[i]
                if PARAM_TYPES[i] == "bool":
                    cand[i] = 1 if cand[i] > 0.5 else 0
                else:
                    cand[i] = max(lo, min(hi, cand[i]))
            return cand
    except Exception as e:
        print(f"    [qwen fail] {e}")
    return mutate(best_cfg)


# --------------------------------------------------------------------- state
def load_champion():
    if os.path.exists("champion.json"):
        with open("champion.json") as f:
            return json.load(f)
    return {"score": -1.0, "racing_score": -1.0, "mid_score": -1.0,
            "cfg": list(DEFAULT_CFG), "iter": 0, "ts": 0.0, "family_means": {}}


def save_champion(champ):
    atomic_write("champion.json", json.dumps(champ, indent=2))
    atomic_write("best_score.txt", f"{champ['score']:.4f}\n")
    atomic_write("best_cfg.txt", cfg_to_str(champ["cfg"]) + "\n")


def log_evolution(iteration, score, cfg, family_means):
    header_needed = not os.path.exists("evolution_log.csv")
    with open("evolution_log.csv", "a") as f:
        if header_needed:
            f.write("ts,worker,iter,score,cfg\n")
        f.write(f"{time.time():.0f},{WORKER_ID},{iteration},{score:.4f},{cfg_to_str(cfg)}\n")
    os.makedirs("memory", exist_ok=True)
    with open("memory/playbook.md", "a") as f:
        f.write(f"- iter {iteration} | {score:.4f} | {cfg_to_str(cfg)}\n")
        for fam, m in sorted(family_means.items()):
            f.write(f"    {fam}: {m:.4f}\n")
    # compress playbook if it gets long
    with open("memory/playbook.md") as f:
        lines = f.readlines()
    if len(lines) > 200:
        with open("memory/playbook.md", "w") as f:
            f.writelines(lines[-200:])


def log_reject(iteration, reason):
    os.makedirs("memory", exist_ok=True)
    with open("memory/rejected.log", "a") as f:
        f.write(f"{time.time():.0f} iter={iteration} worker={WORKER_ID} {reason}\n")


# ----------------------------------------------------------------------- main
def main():
    print(f"[*] optimizer.py starting | worker={WORKER_ID} | budget={TIME_BUDGET_MINUTES}m")

    src = find_solver_source()
    if not src:
        print("[!] FATAL: no C++ source found"); sys.exit(1)
    print(f"[*] compiling {src} ...")
    compile_solver(src)

    man = build_corpus_if_missing()
    racing, mid, full = select_tier(man, 0), select_tier(man, 1), select_tier(man, 2)
    print(f"[*] corpus: {len(man['tests'])} tests | tiers: racing={len(racing)} mid={len(mid)} full={len(full)}")

    champ = load_champion()
    if champ["score"] < 0:
        print("[*] no champion; evaluating DEFAULT_CFG")
        sc_full, det = evaluate(DEFAULT_CFG, full, man, verbose=True)
        sc_mid, _    = evaluate(DEFAULT_CFG, mid, man)
        sc_race, _   = evaluate(DEFAULT_CFG, racing, man)
        if sc_full <= 0:
            print("[!] baseline=0 on full corpus. Check corpus/scorer. Aborting.")
            sys.exit(1)
        champ = {"score": sc_full, "mid_score": sc_mid, "racing_score": sc_race,
                 "cfg": list(DEFAULT_CFG), "iter": 0, "ts": time.time(),
                 "family_means": det["family_means"]}
        save_champion(champ)
        log_evolution(0, sc_full, DEFAULT_CFG, det["family_means"])
        print(f"[*] baseline: full={sc_full:.4f} mid={sc_mid:.4f} racing={sc_race:.4f}")
    else:
        print(f"[*] loaded champion: full={champ['score']:.4f} "
              f"mid={champ['mid_score']:.4f} racing={champ['racing_score']:.4f}")

    best_score, best_cfg = champ["score"], list(champ["cfg"])
    history_lines = []
    iteration = 0
    n_promoted = 0

    while True:
        elapsed = (time.time() - START_TIME) / 60.0
        if elapsed >= TIME_BUDGET_MINUTES:
            print(f"[*] budget exhausted ({elapsed:.1f}m)"); break
        if TIME_BUDGET_MINUTES - elapsed < 5:
            print("[*] <5 min left, stopping"); break

        iteration += 1
        cand = (ask_qwen(best_cfg, best_score, champ.get("family_means", {}), history_lines)
                if iteration % 4 == 0 else mutate(best_cfg))

        r_score, _ = evaluate(cand, racing, man)
        tier_gate = 0.001 * best_score
        if r_score < champ["racing_score"] - tier_gate:
            log_reject(iteration, f"racing {r_score:.3f} < {champ['racing_score']:.3f}")
            history_lines.append(f"iter{iteration}: racing {r_score:.2f} rejected")
            continue

        m_score, _ = evaluate(cand, mid, man)
        if m_score < champ["mid_score"] - 0.5 * tier_gate:
            log_reject(iteration, f"mid {m_score:.3f} < {champ['mid_score']:.3f}")
            history_lines.append(f"iter{iteration}: mid {m_score:.2f} rejected")
            continue

        f_score, f_det = evaluate(cand, full, man)
        if f_score > best_score + 1e-4:
            n_promoted += 1
            print(f"[+] iter {iteration}: promote {best_score:.4f} -> {f_score:.4f}")
            best_score, best_cfg = f_score, list(cand)
            champ = {"score": f_score, "mid_score": m_score, "racing_score": r_score,
                     "cfg": list(cand), "iter": iteration, "ts": time.time(),
                     "family_means": f_det["family_means"]}
            save_champion(champ)
            log_evolution(iteration, f_score, cand, f_det["family_means"])
            history_lines.append(f"iter{iteration}: {f_score:.2f} ACCEPT cfg={cfg_to_str(cand)}")
        else:
            log_reject(iteration, f"full {f_score:.3f} <= {best_score:.3f}")
            history_lines.append(f"iter{iteration}: full {f_score:.2f} rejected")

        if iteration % 10 == 0:
            print(f"[*] iter={iteration} elapsed={elapsed:.1f}m best={best_score:.4f} "
                  f"promoted={n_promoted}")

    print(f"[*] DONE. best={best_score:.4f}")


if __name__ == "__main__":
    main()
