// // =============================================================
// // CF 2291A - Multi-Agent Collaboration Routing
// // engine.cpp (v10) — regime dispatch + exact DP + beam + SA
// // Reads stdin (CF format), writes exactly N space-separated 1-based IDs.
// // V7CFG env: 10 float params (see readCfg). ENGINE_TIME env: seconds.
// // =============================================================
// #include <bits/stdc++.h>
// using namespace std;

// static const int  MAXN  = 512;
// static const int  MAXW  = MAXN / 64 + 1;
// static const double INF = 1e18;

// // ---- Input / problem data ----
// int  N, M;
// long long L0;
// long long B;
// double Q[MAXN], Smat[MAXN][MAXN], Rmat[MAXN][MAXN];
// int  O[MAXN], pin_[MAXN], pout_[MAXN];
// int  winL[MAXN], winR[MAXN];
// vector<int> adj[MAXN], radj[MAXN];
// uint64_t reach_[MAXN][MAXW];
// double Qsum, U, costBase;
// bool hasSMat, hasRMat;

// // ---- Time ----
// chrono::steady_clock::time_point T0;
// inline double elapsed() {
//     return chrono::duration<double>(chrono::steady_clock::now() - T0).count();
// }
// double TIME_SEARCH = 4.2;

// // ---- V7CFG parameters ----
// double rhoTight = 0.55, rhoLoose = 0.30;
// int    validSample = 1, crossRestart = 1;
// double tMul = 1.0, dbShare = 0.02, gainBoost = 1.6;
// double wbTight = 400.0, cyclesMul = 1.0, rrMul = 1.0;

// void readCfg() {
//     if (const char* s = getenv("V7CFG")) {
//         istringstream iss(s);
//         iss >> rhoTight >> rhoLoose >> validSample >> crossRestart
//             >> tMul >> dbShare >> gainBoost >> wbTight >> cyclesMul >> rrMul;
//     }
//     if (const char* t = getenv("ENGINE_TIME")) TIME_SEARCH = atof(t);
// }

// // ---- Fast reader ----
// static char inbuf[1 << 22];
// static size_t inLen = 0, inPos = 0;
// inline char readCh() {
//     if (inPos >= inLen) {
//         inLen = fread(inbuf, 1, sizeof(inbuf), stdin);
//         inPos = 0;
//         if (inLen == 0) return 0;
//     }
//     return inbuf[inPos++];
// }
// double readDouble() {
//     char c;
//     do { c = readCh(); } while (c && (c < '0' || c > '9') && c != '.' && c != '-');
//     if (!c) return 0;
//     bool neg = (c == '-'); if (neg) c = readCh();
//     double v = 0;
//     while (c >= '0' && c <= '9') { v = v * 10 + (c - '0'); c = readCh(); }
//     if (c == '.') {
//         c = readCh();
//         double f = 0.1;
//         while (c >= '0' && c <= '9') { v += (c - '0') * f; f *= 0.1; c = readCh(); }
//     }
//     return neg ? -v : v;
// }
// long long readLong() {
//     char c;
//     do { c = readCh(); } while (c && (c < '0' || c > '9') && c != '-');
//     if (!c) return 0;
//     bool neg = (c == '-'); if (neg) c = readCh();
//     long long v = 0;
//     while (c >= '0' && c <= '9') { v = v * 10 + (c - '0'); c = readCh(); }
//     return neg ? -v : v;
// }

// // ---- Permutation state ----
// int  perm[MAXN], pos_[MAXN];
// double prefO[MAXN + 1], prefPin[MAXN + 1];
// double curG, curE, curCost;

// // ---- RNG ----
// uint64_t rngState = 0x9e3779b97f4a7c15ULL;
// inline uint64_t rng64() { rngState ^= rngState << 7; rngState ^= rngState >> 9; return rngState; }
// inline double   rng01()  { return (rng64() & 0xFFFFFF) / 16777216.0; }
// inline int      rngInt(int n) { return (int)(rng64() % (uint64_t)n); }

// // ---- Parse input ----
// void parseInput() {
//     N  = (int)readLong();
//     L0 = readLong();
//     B  = readLong();

//     double sumPin = 0, sumPoutO = 0;
//     Qsum = 0;
//     for (int i = 0; i < N; i++) {
//         Q[i]      = readDouble();
//         O[i]      = (int)readLong();
//         pin_[i]   = (int)readLong();
//         pout_[i]  = (int)readLong();
//         Qsum     += Q[i];
//         sumPin   += pin_[i];
//         sumPoutO += (double)pout_[i] * O[i];
//     }
//     costBase = L0 * sumPin + sumPoutO;
//     U = Qsum + 100.0 * (N - 1);

//     hasSMat = hasRMat = false;
//     for (int i = 0; i < N; i++)
//         for (int j = 0; j < N; j++) {
//             Smat[i][j] = readDouble();
//             if (Smat[i][j] > 1e-9) hasSMat = true;
//         }
//     for (int i = 0; i < N; i++)
//         for (int j = 0; j < N; j++) {
//             Rmat[i][j] = readDouble();
//             if (Rmat[i][j] > 1e-9) hasRMat = true;
//         }

//     M = (int)readLong();
//     for (int i = 0; i < N; i++) { adj[i].clear(); radj[i].clear(); }
//     for (int i = 0; i < M; i++) {
//         int u = (int)readLong() - 1;
//         int v = (int)readLong() - 1;
//         adj[u].push_back(v);
//         radj[v].push_back(u);
//     }
//     for (int i = 0; i < N; i++) {
//         winL[i] = (int)readLong() - 1;
//         winR[i] = (int)readLong() - 1;
//     }
//     rngState ^= (uint64_t)N * 0x1234567ULL;
//     rngState ^= (uint64_t)B * 0xdeadbeefULL;
//     rngState ^= (uint64_t)L0 * 0xcafebabeULL;
// }

// // ---- Transitive closure (bitset Floyd) ----
// void computeReach() {
//     int W = (N + 63) >> 6;
//     for (int i = 0; i < N; i++)
//         for (int w = 0; w < MAXW; w++) reach_[i][w] = 0;
//     for (int u = 0; u < N; u++)
//         for (int v : adj[u]) reach_[u][v >> 6] |= 1ULL << (v & 63);
//     for (int k = 0; k < N; k++)
//         for (int i = 0; i < N; i++)
//             if ((reach_[i][k >> 6] >> (k & 63)) & 1)
//                 for (int w = 0; w < W; w++) reach_[i][w] |= reach_[k][w];
// }
// inline bool reachable(int u, int v) { return (reach_[u][v >> 6] >> (v & 63)) & 1ULL; }

// // ---- Find ANY feasible permutation (EDF + random retry) ----
// bool findFeasible() {
//     for (int attempt = 0; attempt < 100; attempt++) {
//         int strat = attempt % 4;
//         int inDeg[MAXN];
//         for (int i = 0; i < N; i++) inDeg[i] = (int)radj[i].size();
//         int tmpPerm[MAXN];
//         int cur = 0;
//         bool ok = true;
//         while (cur < N) {
//             int best = -1;
//             [[maybe_unused]] double bestKey = 0;
//             bool randomize = (attempt >= 20);
//             vector<int> cands;
//             for (int i = 0; i < N; i++) {
//                 if (inDeg[i] != 0) continue;
//                 if (cur < winL[i] || cur > winR[i]) continue;
//                 cands.push_back(i);
//             }
//             if (cands.empty()) { ok = false; break; }
//             if (randomize) {
//                 best = cands[rngInt((int)cands.size())];
//             } else {
//                 best = cands[0];
//                 for (int idx = 1; idx < (int)cands.size(); idx++) {
//                     int a = cands[idx], bb = best;
//                     double ka, kb;
//                     if      (strat == 0) { ka =  winR[a];             kb =  winR[bb]; }
//                     else if (strat == 1) { ka = -winL[a];             kb = -winL[bb]; }
//                     else if (strat == 2) { ka = -(double)(winR[a]-winL[a]); kb = -(double)(winR[bb]-winL[bb]); }
//                     else                 { ka = -(double)O[a]/max(1,pin_[a]); kb = -(double)O[bb]/max(1,pin_[bb]); }
//                     if (ka < kb) best = a;
//                 }
//             }
//             tmpPerm[cur++] = best;
//             for (int v : adj[best]) inDeg[v]--;
//         }
//         if (!ok) continue;
//         bool valid = true;
//         for (int k = 0; k < N; k++)
//             if (k < winL[tmpPerm[k]] || k > winR[tmpPerm[k]]) { valid = false; break; }
//         if (valid) {
//             for (int k = 0; k < N; k++) perm[k] = tmpPerm[k];
//             return true;
//         }
//     }
//     return false;
// }

// // ---- Recompute derived state ----
// void recompute() {
//     prefO[0] = prefPin[0] = 0;
//     for (int k = 0; k < N; k++) {
//         int u = perm[k];
//         pos_[u] = k;
//         prefO[k + 1]   = prefO[k]   + O[u];
//         prefPin[k + 1] = prefPin[k] + pin_[u];
//     }
//     curG = curE = 0;
//     for (int k = 0; k + 1 < N; k++) {
//         int a = perm[k], b = perm[k + 1];
//         curG += Smat[a][b];
//         curE += Rmat[a][b];
//     }
//     curCost = costBase;
//     for (int k = 0; k < N; k++) curCost += (double)pin_[perm[k]] * prefO[k];
// }

// // ---- Objective ----
// double objectiveOf(double G, double E, double C) {
//     if (U < 1e-9) return -C / B - 0.002 * E;
//     double qg = Qsum + G;
//     if (qg <= 1e-9) return -1e18;
//     return log(qg / U) - C / B - 0.002 * E;
// }
// double objective() { return objectiveOf(curG, curE, curCost); }

// // ---- Feasibility ----
// inline bool feasSwapAdj(int k) {
//     int a = perm[k], b = perm[k + 1];
//     if (k + 1 < winL[a] || k + 1 > winR[a]) return false;
//     if (k     < winL[b] || k     > winR[b]) return false;
//     if (reachable(a, b)) return false;
//     return true;
// }
// inline bool feasSwap(int i, int j) {
//     if (i > j) swap(i, j);
//     if (i == j) return false;
//     int a = perm[i], b = perm[j];
//     if (j < winL[a] || j > winR[a]) return false;
//     if (i < winL[b] || i > winR[b]) return false;
//     for (int m = i + 1; m <= j; m++) if (reachable(a, perm[m])) return false;
//     for (int m = i; m < j; m++)      if (reachable(perm[m], b)) return false;
//     return true;
// }
// inline bool feasMove(int i, int j) {
//     if (i == j) return false;
//     int a = perm[i];
//     if (j < winL[a] || j > winR[a]) return false;
//     if (i < j) {
//         for (int m = i + 1; m <= j; m++) {
//             int x = perm[m];
//             if (m - 1 < winL[x] || m - 1 > winR[x]) return false;
//             if (reachable(a, x)) return false;
//         }
//     } else {
//         for (int m = j; m < i; m++) {
//             int x = perm[m];
//             if (m + 1 < winL[x] || m + 1 > winR[x]) return false;
//             if (reachable(x, a)) return false;
//         }
//     }
//     return true;
// }

// // ---- Delta evaluators (exact, O(1)+O(|i-j|) for precedence checks) ----
// inline void deltaSwapAdj(int k, double& dG, double& dE, double& dC) {
//     int a = perm[k], b = perm[k + 1];
//     dC = (double)pin_[a] * O[b] - (double)pin_[b] * O[a];
//     dG = Smat[b][a] - Smat[a][b];
//     dE = Rmat[b][a] - Rmat[a][b];
//     if (k > 0)     { dG += Smat[perm[k-1]][b] - Smat[perm[k-1]][a]; dE += Rmat[perm[k-1]][b] - Rmat[perm[k-1]][a]; }
//     if (k + 2 < N) { dG += Smat[a][perm[k+2]] - Smat[b][perm[k+2]]; dE += Rmat[a][perm[k+2]] - Rmat[b][perm[k+2]]; }
// }
// inline void deltaSwap(int i, int j, double& dG, double& dE, double& dC) {
//     int a = perm[i], b = perm[j];
//     double OMid   = prefO[j]   - prefO[i + 1];
//     double PinMid = prefPin[j] - prefPin[i + 1];
//     dC = (double)pin_[a]*O[b] - (double)pin_[b]*O[a]
//        + ((double)pin_[a] - pin_[b]) * OMid
//        + ((double)O[b] - O[a])       * PinMid;
//     dG = dE = 0;
//     if (i > 0)     { dG += Smat[perm[i-1]][b] - Smat[perm[i-1]][a]; dE += Rmat[perm[i-1]][b] - Rmat[perm[i-1]][a]; }
//     if (j + 1 < N) { dG += Smat[a][perm[j+1]] - Smat[b][perm[j+1]]; dE += Rmat[a][perm[j+1]] - Rmat[b][perm[j+1]]; }
//     if (j == i + 1) {
//         dG += Smat[b][a] - Smat[a][b];
//         dE += Rmat[b][a] - Rmat[a][b];
//     } else {
//         dG += Smat[b][perm[i+1]] - Smat[a][perm[i+1]] + Smat[perm[j-1]][a] - Smat[perm[j-1]][b];
//         dE += Rmat[b][perm[i+1]] - Rmat[a][perm[i+1]] + Rmat[perm[j-1]][a] - Rmat[perm[j-1]][b];
//     }
// }
// inline void deltaMove(int i, int j, double& dG, double& dE, double& dC) {
//     int a = perm[i];
//     if (i < j) {
//         double OMid   = prefO[j + 1]   - prefO[i + 1];
//         double PinMid = prefPin[j + 1] - prefPin[i + 1];
//         dC = (double)pin_[a] * OMid - (double)O[a] * PinMid;
//         dG = dE = 0;
//         if (i > 0)     { dG += Smat[perm[i-1]][perm[i+1]] - Smat[perm[i-1]][a]; dE += Rmat[perm[i-1]][perm[i+1]] - Rmat[perm[i-1]][a]; }
//         if (j + 1 < N) { dG += Smat[a][perm[j+1]] - Smat[perm[j]][perm[j+1]]; dE += Rmat[a][perm[j+1]] - Rmat[perm[j]][perm[j+1]]; }
//         dG += Smat[perm[j]][a] - Smat[a][perm[i+1]];
//         dE += Rmat[perm[j]][a] - Rmat[a][perm[i+1]];
//     } else {
//         double OMid   = prefO[i]   - prefO[j];
//         double PinMid = prefPin[i] - prefPin[j];
//         dC = (double)O[a] * PinMid - (double)pin_[a] * OMid;
//         dG = dE = 0;
//         if (j > 0)     { dG += Smat[perm[j-1]][a] - Smat[perm[j-1]][perm[j]]; dE += Rmat[perm[j-1]][a] - Rmat[perm[j-1]][perm[j]]; }
//         dG += Smat[a][perm[j]] - Smat[perm[i-1]][a];
//         dE += Rmat[a][perm[j]] - Rmat[perm[i-1]][a];
//         if (i + 1 < N) { dG += Smat[perm[i-1]][perm[i+1]] - Smat[a][perm[i+1]]; dE += Rmat[perm[i-1]][perm[i+1]] - Rmat[a][perm[i+1]]; }
//     }
// }

// // ---- Apply moves (state maintained exactly) ----
// void applySwapAdj(int k) {
//     int a = perm[k], b = perm[k + 1];
//     double dG = Smat[b][a] - Smat[a][b];
//     double dE = Rmat[b][a] - Rmat[a][b];
//     if (k > 0)     { dG += Smat[perm[k-1]][b] - Smat[perm[k-1]][a]; dE += Rmat[perm[k-1]][b] - Rmat[perm[k-1]][a]; }
//     if (k + 2 < N) { dG += Smat[a][perm[k+2]] - Smat[b][perm[k+2]]; dE += Rmat[a][perm[k+2]] - Rmat[b][perm[k+2]]; }
//     curG += dG; curE += dE;
//     curCost += (double)pin_[a] * O[b] - (double)pin_[b] * O[a];
//     prefO[k + 1]   = prefO[k]   + O[b];
//     prefPin[k + 1] = prefPin[k] + pin_[b];
//     swap(perm[k], perm[k + 1]);
//     pos_[perm[k]] = k; pos_[perm[k + 1]] = k + 1;
// }

// void applySwap(int i, int j) {
//     if (i > j) swap(i, j);
//     int a = perm[i], b = perm[j];
//     double OMid   = prefO[j]   - prefO[i + 1];
//     double PinMid = prefPin[j] - prefPin[i + 1];
//     double dC = (double)pin_[a]*O[b] - (double)pin_[b]*O[a]
//               + ((double)pin_[a] - pin_[b]) * OMid
//               + ((double)O[b] - O[a])       * PinMid;
//     double dG = 0, dE = 0;
//     if (i > 0)     { dG += Smat[perm[i-1]][b] - Smat[perm[i-1]][a]; dE += Rmat[perm[i-1]][b] - Rmat[perm[i-1]][a]; }
//     if (j + 1 < N) { dG += Smat[a][perm[j+1]] - Smat[b][perm[j+1]]; dE += Rmat[a][perm[j+1]] - Rmat[b][perm[j+1]]; }
//     if (j == i + 1) {
//         dG += Smat[b][a] - Smat[a][b];
//         dE += Rmat[b][a] - Rmat[a][b];
//     } else {
//         dG += Smat[b][perm[i+1]] - Smat[a][perm[i+1]] + Smat[perm[j-1]][a] - Smat[perm[j-1]][b];
//         dE += Rmat[b][perm[i+1]] - Rmat[a][perm[i+1]] + Rmat[perm[j-1]][a] - Rmat[perm[j-1]][b];
//     }
//     curG += dG; curE += dE; curCost += dC;

//     swap(perm[i], perm[j]);
//     pos_[a] = j; pos_[b] = i;
//     double dO   = O[b]    - O[a];
//     double dPin = pin_[b] - pin_[a];
//     for (int m = i + 1; m <= j; m++) { prefO[m] += dO; prefPin[m] += dPin; }
// }

// static int moveBuf[MAXN];
// void applyMove(int i, int j) {
//     if (i == j) return;
//     int a = perm[i];
//     if (i < j) {
//         double OMid   = prefO[j + 1]   - prefO[i + 1];
//         double PinMid = prefPin[j + 1] - prefPin[i + 1];
//         double dC = (double)pin_[a] * OMid - (double)O[a] * PinMid;
//         double dG = 0, dE = 0;
//         if (i > 0)     { dG += Smat[perm[i-1]][perm[i+1]] - Smat[perm[i-1]][a]; dE += Rmat[perm[i-1]][perm[i+1]] - Rmat[perm[i-1]][a]; }
//         if (j + 1 < N) { dG += Smat[a][perm[j+1]] - Smat[perm[j]][perm[j+1]]; dE += Rmat[a][perm[j+1]] - Rmat[perm[j]][perm[j+1]]; }
//         dG += Smat[perm[j]][a] - Smat[a][perm[i+1]];
//         dE += Rmat[perm[j]][a] - Rmat[a][perm[i+1]];
//         curG += dG; curE += dE; curCost += dC;

//         int len = j - i;
//         for (int k = 0; k < len; k++) moveBuf[k] = perm[i + 1 + k];
//         perm[j] = a;
//         for (int k = 0; k < len; k++) perm[i + k] = moveBuf[k];
//         for (int k = i; k <= j; k++) pos_[perm[k]] = k;
//         for (int m = i + 1; m <= j; m++) {
//             int oldEl = moveBuf[m - i - 1];
//             prefO[m]   += (double)(O[oldEl]    - O[a]);
//             prefPin[m] += (double)(pin_[oldEl] - pin_[a]);
//         }
//     } else {
//         double OMid   = prefO[i]   - prefO[j];
//         double PinMid = prefPin[i] - prefPin[j];
//         double dC = (double)O[a] * PinMid - (double)pin_[a] * OMid;
//         double dG = 0, dE = 0;
//         if (j > 0)     { dG += Smat[perm[j-1]][a] - Smat[perm[j-1]][perm[j]]; dE += Rmat[perm[j-1]][a] - Rmat[perm[j-1]][perm[j]]; }
//         dG += Smat[a][perm[j]] - Smat[perm[i-1]][a];
//         dE += Rmat[a][perm[j]] - Rmat[perm[i-1]][a];
//         if (i + 1 < N) { dG += Smat[perm[i-1]][perm[i+1]] - Smat[a][perm[i+1]]; dE += Rmat[perm[i-1]][perm[i+1]] - Rmat[a][perm[i+1]]; }
//         curG += dG; curE += dE; curCost += dC;

//         int len = i - j;
//         for (int k = 0; k < len; k++) moveBuf[k] = perm[j + k];
//         perm[j] = a;
//         for (int k = 0; k < len; k++) perm[j + k + 1] = moveBuf[k];
//         for (int k = j; k <= i; k++) pos_[perm[k]] = k;
//         for (int m = j + 1; m <= i; m++) {
//             int oldEl = moveBuf[m - j - 1];
//             prefO[m]   += (double)(O[a]    - O[oldEl]);
//             prefPin[m] += (double)(pin_[a] - pin_[oldEl]);
//         }
//     }
// }

// // ---- SA ----
// void runSA(double deadline) {
//     recompute();
//     double curF = objective();
//     double bestF = curF;
//     int bestPerm[MAXN];
//     memcpy(bestPerm, perm, sizeof(int) * N);

//     double start = elapsed();
//     double total = deadline - start;
//     if (total <= 0.05) return;

//     double Tstart = 0.15 * tMul;
//     double Tmin   = 0.001;
//     int iter = 0, noImp = 0;
//     const int STAG = 300000;

//     while (true) {
//         if ((iter & 1023) == 0 && elapsed() > deadline) break;
//         iter++;
//         double prog = (elapsed() - start) / total;
//         double T = Tstart * exp(-3.0 * prog) + Tmin;

//         double dG, dE, dC;
//         double r = rng01();
//         bool improved = false;

//         if (r < 0.35) {
//             if (N < 2) break;
//             int k = rngInt(N - 1);
//             if (!feasSwapAdj(k)) continue;
//             deltaSwapAdj(k, dG, dE, dC);
//             if (curCost + dC > (double)B) continue;
//             double newQG = Qsum + curG + dG;
//             if (newQG <= 1e-9) continue;
//             double dF = log(newQG / (Qsum + curG)) - dC / B - 0.002 * dE;
//             if (dF > 0 || rng01() < exp(dF / T)) {
//                 applySwapAdj(k);
//                 curF += dF;
//                 if (curF > bestF) { bestF = curF; memcpy(bestPerm, perm, sizeof(int) * N); improved = true; }
//             }
//         } else if (r < 0.90) {
//             int i = rngInt(N), j = rngInt(N);
//             if (i == j) continue;
//             if (rng01() < 0.75 && abs(i - j) > 30) {
//                 int delta = 1 + rngInt(30);
//                 j = i + (j > i ? delta : -delta);
//                 j = max(0, min(N - 1, j));
//                 if (i == j) continue;
//             }
//             if (i > j) swap(i, j);
//             if (!feasSwap(i, j)) continue;
//             deltaSwap(i, j, dG, dE, dC);
//             if (curCost + dC > (double)B) continue;
//             double newQG = Qsum + curG + dG;
//             if (newQG <= 1e-9) continue;
//             double dF = log(newQG / (Qsum + curG)) - dC / B - 0.002 * dE;
//             if (dF > 0 || rng01() < exp(dF / T)) {
//                 applySwap(i, j);
//                 curF += dF;
//                 if (curF > bestF) { bestF = curF; memcpy(bestPerm, perm, sizeof(int) * N); improved = true; }
//             }
//         } else {
//             int i = rngInt(N), j = rngInt(N);
//             if (i == j) continue;
//             if (rng01() < 0.75 && abs(i - j) > 30) {
//                 int delta = 1 + rngInt(30);
//                 j = i + (j > i ? delta : -delta);
//                 j = max(0, min(N - 1, j));
//                 if (i == j) continue;
//             }
//             if (!feasMove(i, j)) continue;
//             deltaMove(i, j, dG, dE, dC);
//             if (curCost + dC > (double)B) continue;
//             double newQG = Qsum + curG + dG;
//             if (newQG <= 1e-9) continue;
//             double dF = log(newQG / (Qsum + curG)) - dC / B - 0.002 * dE;
//             if (dF > 0 || rng01() < exp(dF / T)) {
//                 applyMove(i, j);
//                 curF += dF;
//                 if (curF > bestF) { bestF = curF; memcpy(bestPerm, perm, sizeof(int) * N); improved = true; }
//             }
//         }
//         if (improved) noImp = 0; else noImp++;
//         if (noImp > STAG) break;
//     }
//     memcpy(perm, bestPerm, sizeof(int) * N);
//     recompute();
// }

// // ---- Exact DP for N ≤ 16 ----
// void solveExactDP(double lamC, double lamE) {
//     int lim = 1 << N;
//     vector<double>    dp (lim * N, -INF);
//     vector<uint8_t>   par(lim * N, 255);
//     vector<long long> sumO(lim, 0);
//     for (int mask = 1; mask < lim; mask++) {
//         int lb = __builtin_ctz(mask);
//         sumO[mask] = sumO[mask ^ (1 << lb)] + O[lb];
//     }
//     for (int x = 0; x < N; x++) {
//         if (winL[x] > 0 || winR[x] < 0) continue;
//         if (!radj[x].empty()) continue;
//         dp[(1 << x) * N + x] = 0;
//         par[(1 << x) * N + x] = 255;
//     }
//     for (int mask = 1; mask < lim; mask++) {
//         int k = __builtin_popcount(mask);
//         for (int last = 0; last < N; last++) {
//             if (!(mask & (1 << last))) continue;
//             double cur = dp[mask * N + last];
//             if (cur < -INF / 2) continue;
//             for (int j = 0; j < N; j++) {
//                 if (mask & (1 << j)) continue;
//                 bool ok = true;
//                 for (int p : radj[j]) if (!(mask & (1 << p))) { ok = false; break; }
//                 if (!ok) continue;
//                 if (k < winL[j] || k > winR[j]) continue;
//                 double contrib = Smat[last][j]
//                                - lamC * (double)pin_[j] * sumO[mask]
//                                - lamE * Rmat[last][j];
//                 double nv = cur + contrib;
//                 int nm = mask | (1 << j);
//                 if (nv > dp[nm * N + j]) { dp[nm * N + j] = nv; par[nm * N + j] = (uint8_t)last; }
//             }
//         }
//     }
//     int full = lim - 1;
//     double bestVal = -INF;
//     int bestLast = -1;
//     for (int last = 0; last < N; last++) {
//         double v = dp[full * N + last];
//         if (v > bestVal) { bestVal = v; bestLast = last; }
//     }
//     if (bestLast >= 0) {
//         int mask = full, last = bestLast;
//         for (int k = N - 1; k >= 0; k--) {
//             perm[k] = last;
//             int p = par[mask * N + last];
//             mask ^= (1 << last);
//             last = p;
//         }
//     }
// }

// void solveSmallExact() {
//     double estQG = Qsum + 50.0 * (N - 1);
//     double lamC = estQG / B;
//     double lamE = 0.002 * estQG;
//     double bestObj = -INF;
//     int bestPerm[MAXN];
//     for (int round = 0; round < 3; round++) {
//         solveExactDP(lamC, lamE);
//         recompute();
//         double obj = objective();
//         if (obj > bestObj) { bestObj = obj; memcpy(bestPerm, perm, sizeof(int) * N); }
//         double actualQG = Qsum + curG;
//         lamC = actualQG / B;
//         lamE = 0.002 * actualQG;
//     }
//     if (bestObj > -INF / 2) {
//         memcpy(perm, bestPerm, sizeof(int) * N);
//         recompute();
//         double saTime = min(0.3, TIME_SEARCH * 0.1);
//         if (saTime > 0.05) runSA(elapsed() + saTime);
//     }
// }

// // ---- Beam initializer ----
// struct BeamState {
//     double G, E, sumO_;
//     long long cost;
//     int parent, jAdded;
//     array<uint64_t, 8> placed;
// };

// void runBeam(double wC, double wE, double timeBud) {
//     double beamDeadline = elapsed() + timeBud;
//     int W = (N <= 20) ? 50 : (N <= 100) ? 30 : 15;
//     if (wbTight > 0) W = min(W, max(8, (int)(wbTight / 20)));

//     vector<vector<BeamState>> beams(N + 1);
//     BeamState init;
//     init.G = init.E = init.sumO_ = 0;
//     init.cost = 0; init.parent = -1; init.jAdded = -1;
//     init.placed.fill(0);
//     beams[0].push_back(init);

//     for (int depth = 0; depth < N; depth++) {
//         if (beams[depth].empty() || elapsed() > beamDeadline) break;
//         vector<BeamState> next;
//         next.reserve(beams[depth].size() * 8);

//         for (int sIdx = 0; sIdx < (int)beams[depth].size(); sIdx++) {
//             const BeamState& s = beams[depth][sIdx];
//             int prevLast = (depth > 0) ? s.jAdded : -1;
//             for (int j = 0; j < N; j++) {
//                 if ((s.placed[j >> 6] >> (j & 63)) & 1) continue;
//                 bool predOk = true;
//                 for (int p : radj[j]) {
//                     if (!((s.placed[p >> 6] >> (p & 63)) & 1)) { predOk = false; break; }
//                 }
//                 if (!predOk) continue;
//                 if (depth < winL[j] || depth > winR[j]) continue;

//                 BeamState ns;
//                 ns.G = s.G + (prevLast >= 0 ? Smat[prevLast][j] : 0.0);
//                 ns.E = s.E + (prevLast >= 0 ? Rmat[prevLast][j] : 0.0);
//                 ns.sumO_ = s.sumO_ + O[j];
//                 ns.cost  = s.cost + (long long)pin_[j] * (long long)s.sumO_;
//                 ns.parent = sIdx;
//                 ns.jAdded = j;
//                 ns.placed = s.placed;
//                 ns.placed[j >> 6] |= 1ULL << (j & 63);
//                 next.push_back(ns);
//             }
//         }
//         if (next.empty()) break;
//         sort(next.begin(), next.end(), [&](const BeamState& a, const BeamState& b) {
//             double sa = a.G - wC * (double)a.cost - wE * a.E;
//             double sb = b.G - wC * (double)b.cost - wE * b.E;
//             return sa > sb;
//         });
//         if ((int)next.size() > W) next.resize(W);
//         beams[depth + 1] = std::move(next);
//     }

//     if (beams[N].empty()) return;
//     double bestObj = -INF;
//     int bestIdx = 0;
//     for (int i = 0; i < (int)beams[N].size(); i++) {
//         double obj = objectiveOf(beams[N][i].G, beams[N][i].E, costBase + beams[N][i].cost);
//         if (obj > bestObj) { bestObj = obj; bestIdx = i; }
//     }
//     int curIdx = bestIdx;
//     for (int d = N; d > 0; d--) {
//         perm[d - 1] = beams[d][curIdx].jAdded;
//         curIdx = beams[d][curIdx].parent;
//     }
// }

// // ---- Output ----
// void outputPerm(const int* p) {
//     static char out[8192];
//     int len = 0;
//     for (int k = 0; k < N; k++) {
//         if (k > 0) out[len++] = ' ';
//         int v = p[k] + 1;
//         if (v >= 100) out[len++] = '0' + v / 100;
//         if (v >= 10)  out[len++] = '0' + (v / 10) % 10;
//         out[len++] = '0' + v % 10;
//     }
//     out[len++] = '\n';
//     fwrite(out, 1, len, stdout);
// }

// // ---- Main ----
// int main() {
//     T0 = chrono::steady_clock::now();
//     readCfg();
//     parseInput();
//     computeReach();

//     if (!findFeasible()) {
//         for (int i = 0; i < N; i++) perm[i] = i;
//         fprintf(stderr, "[warn] findFeasible failed — using identity\n");
//     }
//     recompute();

//     if (N <= 16) {
//         solveSmallExact();
//     } else {
//         // Beam initializers with multiple weight vectors
//         double estQG = Qsum + 50.0 * (N - 1);
//         double lamC = estQG / B;
//         double lamE = 0.002 * estQG;
//         double beamBudget = min(1.2, TIME_SEARCH * 0.35);

//         struct WTriple { double wC, wE, share; };
//         WTriple ws[3] = {
//             {lamC,     lamE,     0.35},
//             {lamC * 3, lamE * 3, 0.35},
//             {lamC * 0.3, lamE * 0.3, 0.30},
//         };
//         int saved[MAXN];
//         double bestObj = objective();
//         memcpy(saved, perm, sizeof(int) * N);

//         for (auto& w : ws) {
//             if (elapsed() > TIME_SEARCH * 0.55) break;
//             runBeam(w.wC, w.wE, beamBudget * w.share);
//             recompute();
//             double obj = objective();
//             if (obj > bestObj) { bestObj = obj; memcpy(saved, perm, sizeof(int) * N); }
//         }
//         memcpy(perm, saved, sizeof(int) * N);
//         recompute();
//     }

//     runSA(TIME_SEARCH);
//     outputPerm(perm);
//     fprintf(stderr, "N=%d elapsed=%.2fs obj=%.4f\n", N, elapsed(), objective());
//     return 0;
// }












// ============================================================================
//  Codeforces 2291A - Multi-Agent Collaboration Routing       engine.cpp  v12
//
//  score = 100 * (Q+G)/U * exp(-Cost/B) * exp(-0.002*E)
//
//  Pipeline:
//    1. multi-start EDF / Smith construction (precedence + windows respected)
//    2. steepest-ish descent local search (swap + shift), O(1) delta
//    3. *** BACKBONE-INTERLEAVING EXACT DP ***  <- the new core move set
//         delete k agents ANYWHERE, keep the rest as a fixed backbone,
//         DP over (backbone prefix i, mask of deleted re-placed, last)
//         -> provably optimal re-insertion of those k agents, incl. cost.
//    4. adaptive operator selection over 8 ruin policies (ALNS-style)
//
//  Always prints a valid permutation. Best *feasible* (Cost<=B) kept apart.
// ============================================================================
#include <bits/stdc++.h>
using namespace std;

static const int MAXN = 512;
static const double NEGI = -1e100;

/* -------- flip this if the precedence direction turns out to be reversed ---- */
#define PREC_U_BEFORE_V 1

/* ======================= fast input ======================= */
static char fin_buf[1 << 20];
static size_t fin_len = 0, fin_pos = 0;
static inline int gc() {
    if (fin_pos >= fin_len) {
        fin_len = fread(fin_buf, 1, sizeof(fin_buf), stdin);
        fin_pos = 0;
        if (fin_len == 0) return -1;
    }
    return (unsigned char)fin_buf[fin_pos++];
}
static double nextNum() {
    int c;
    do { c = gc(); if (c < 0) return 0.0; } while (c <= ' ');
    double sgn = 1.0;
    if (c == '-') { sgn = -1.0; c = gc(); }
    double ip = 0.0;
    while (c >= '0' && c <= '9') { ip = ip * 10 + (c - '0'); c = gc(); }
    double fp = 0.0, sc = 0.1;
    if (c == '.') {
        c = gc();
        while (c >= '0' && c <= '9') { fp += (c - '0') * sc; sc *= 0.1; c = gc(); }
    }
    return sgn * (ip + fp);
}
static inline int nextInt() { return (int)llround(nextNum()); }

/* ======================= rng (xoshiro256++) ======================= */
static uint64_t RS[4] = { 0x9E3779B97F4A7C15ULL, 0xBF58476D1CE4E5B9ULL,
                          0x94D049BB133111EBULL, 0x2545F4914F6CDD1DULL };
static inline uint64_t rotl64(uint64_t x, int k) { return (x << k) | (x >> (64 - k)); }
static inline uint64_t rnd64() {
    uint64_t r = rotl64(RS[1] * 5, 7) * 9;
    uint64_t t = RS[1] << 17;
    RS[2] ^= RS[0]; RS[3] ^= RS[1]; RS[1] ^= RS[2]; RS[0] ^= RS[3];
    RS[2] ^= t; RS[3] = rotl64(RS[3], 45);
    return r;
}
static inline int rndInt(int n) { return n <= 1 ? 0 : (int)(rnd64() % (uint64_t)n); }
static inline double rnd01() { return (double)(rnd64() >> 11) * (1.0 / 9007199254740992.0); }

/* ======================= problem data ======================= */
static int N, M;
static double L0, B, invB;
static int O[MAXN], pinA[MAXN], poutA[MAXN], Qv[MAXN], winL[MAXN], winR[MAXN];
static double Sm[MAXN][MAXN], Rm[MAXN][MAXN];
static vector<int> preds[MAXN], succs[MAXN];
static double Qsum = 0.0, Uden = 1.0;
static int smithRank[MAXN];

/* ======================= search state ======================= */
static int permv[MAXN], posOf[MAXN];
static double prefO[MAXN + 1], prefPin[MAXN + 1];
static double curC = 0, curG = 0, curE = 0, curScore = NEGI;
static const double PENW = 4.0;

static vector<int> bestFeasPerm;
static double bestFeasScore = NEGI;
static vector<int> leastBadPerm;
static double leastBadScore = NEGI;

static double nowSec() {
    using namespace std::chrono;
    static auto t0 = steady_clock::now();
    return duration<double>(steady_clock::now() - t0).count();
}

static inline double evalObj(double g, double e, double c) {
    double v = log((Qsum + g) / Uden) - c * invB - 0.002 * e;
    if (c > B) v -= PENW * (c - B) * invB;
    return v;
}

static void recompute() {
    double t = L0, c = 0.0, g = 0.0, e = 0.0;
    for (int k = 0; k < N; k++) {
        int x = permv[k];
        c += (double)pinA[x] * t + (double)poutA[x] * (double)O[x];
        t += (double)O[x];
        if (k + 1 < N) { g += Sm[x][permv[k + 1]]; e += Rm[x][permv[k + 1]]; }
    }
    for (int k = 0; k < N; k++) posOf[permv[k]] = k;
    prefO[0] = 0.0; prefPin[0] = 0.0;
    for (int k = 0; k < N; k++) {
        prefO[k + 1]   = prefO[k]   + (double)O[permv[k]];
        prefPin[k + 1] = prefPin[k] + (double)pinA[permv[k]];
    }
    curC = c; curG = g; curE = e;
    curScore = evalObj(g, e, c);
    if (curC <= B + 1e-7) {
        if (curScore > bestFeasScore) {
            bestFeasScore = curScore;
            bestFeasPerm.assign(permv, permv + N);
        }
    }
    if (curScore > leastBadScore) {
        leastBadScore = curScore;
        leastBadPerm.assign(permv, permv + N);
    }
}

/* ======================= construction ======================= */
static bool buildFeasible(int mode, double noise, vector<int>& out) {
    static bool placed[MAXN];
    static int remCnt[MAXN];
    for (int i = 1; i <= N; i++) { placed[i] = false; remCnt[i] = (int)preds[i].size(); }
    out.clear(); out.reserve(N);
    for (int k = 0; k < N; k++) {
        int best = -1; double bestKey = 1e18;
        for (int x = 1; x <= N; x++) {
            if (placed[x] || remCnt[x] != 0) continue;
            if (k + 1 < winL[x] || k + 1 > winR[x]) continue;
            double key = 0.0;
            switch (mode) {
                case 0: key = (double)winR[x]; break;                              // EDF
                case 1: key = (double)winR[x] * 1024.0 + (double)O[x]; break;
                case 2: key = (double)O[x] / (double)max(1, pinA[x]); break;       // Smith
                case 3: key = -(double)pinA[x]; break;
                case 4: key = -(double)winL[x]; break;
                case 5: key = -(double)O[x]; break;
                default: key = 0.0; break;
            }
            if (noise > 0.0) key += noise * rnd01() * (1.0 + fabs(key) * 0.01);
            if (key < bestKey) { bestKey = key; best = x; }
        }
        if (best < 0) return false;
        placed[best] = true;
        out.push_back(best);
        for (int v : succs[best]) remCnt[v]--;
    }
    return true;
}

/* ======================= local search ======================= */
static bool swapPrecOK(int p, int q) {
    int a = permv[p], b = permv[q];
    for (int u : preds[a]) { int pu = (u == b ? p : posOf[u]); if (pu >= q) return false; }
    for (int v : succs[a]) { int pv = (v == b ? p : posOf[v]); if (pv <= q) return false; }
    for (int u : preds[b]) { int pu = (u == a ? q : posOf[u]); if (pu >= p) return false; }
    for (int v : succs[b]) { int pv = (v == a ? q : posOf[v]); if (pv <= p) return false; }
    return true;
}

static bool trySwap(int p, int q) {                       // p < q
    int a = permv[p], b = permv[q];
    if (q + 1 < winL[a] || q + 1 > winR[a]) return false;
    if (p + 1 < winL[b] || p + 1 > winR[b]) return false;
    if (!swapPrecOK(p, q)) return false;

    /* exact cost delta: each crossing flips who is before whom */
    double sumO_mid   = prefO[q]   - prefO[p + 1];
    double sumPin_mid = prefPin[q] - prefPin[p + 1];
    double dC = (double)pinA[a] * (sumO_mid + (double)O[b])
              - (double)O[a] * (sumPin_mid + (double)pinA[b])
              + (double)O[b] * sumPin_mid
              - (double)pinA[b] * sumO_mid;

    int ee[4] = { p - 1, p, q - 1, q };
    double og = 0, oe = 0, ng = 0, ne = 0;
    for (int t = 0; t < 4; t++) {
        int e = ee[t];
        if (e < 0 || e + 1 >= N) continue;
        og += Sm[permv[e]][permv[e + 1]];
        oe += Rm[permv[e]][permv[e + 1]];
        int u = (e == p ? b : (e == q ? a : permv[e]));
        int v = (e + 1 == p ? b : (e + 1 == q ? a : permv[e + 1]));
        ng += Sm[u][v]; ne += Rm[u][v];
    }
    if (evalObj(curG + ng - og, curE + ne - oe, curC + dC) > curScore + 1e-12) {
        swap(permv[p], permv[q]);
        recompute();
        return true;
    }
    return false;
}

static bool tryShiftRight(int p, int q) {                 // move perm[p] to index q, p < q
    int a = permv[p];
    if (q + 1 < winL[a] || q + 1 > winR[a]) return false;
    for (int k = p + 1; k <= q; k++) {
        int x = permv[k];
        if (k < winL[x] || k > winR[x]) return false;     // moves to index k-1 -> 1-based k
    }
    for (int v : succs[a]) { int pv = posOf[v]; if (pv > p && pv <= q) return false; }

    double dC = (double)pinA[a] * (prefO[q + 1] - prefO[p + 1])
              - (double)O[a]   * (prefPin[q + 1] - prefPin[p + 1]);

    auto newAt = [&](int e) -> int {
        if (e < p || e > q) return permv[e];
        if (e == q) return a;
        return permv[e + 1];
    };
    double og = 0, oe = 0, ng = 0, ne = 0;
    int lo = max(0, p - 1), hi = min(N - 2, q);
    for (int e = lo; e <= hi; e++) {
        og += Sm[permv[e]][permv[e + 1]];
        oe += Rm[permv[e]][permv[e + 1]];
        int u = newAt(e), v = newAt(e + 1);
        ng += Sm[u][v]; ne += Rm[u][v];
    }
    if (evalObj(curG + ng - og, curE + ne - oe, curC + dC) > curScore + 1e-12) {
        for (int k = p; k < q; k++) permv[k] = permv[k + 1];
        permv[q] = a;
        recompute();
        return true;
    }
    return false;
}

static bool tryShiftLeft(int p, int q) {                  // move perm[p] to index q, q < p
    int a = permv[p];
    if (q + 1 < winL[a] || q + 1 > winR[a]) return false;
    for (int k = q; k < p; k++) {
        int x = permv[k];
        if (k + 2 < winL[x] || k + 2 > winR[x]) return false;  // moves to index k+1 -> 1-based k+2
    }
    for (int u : preds[a]) { int pu = posOf[u]; if (pu >= q && pu < p) return false; }

    double dC = (double)O[a]   * (prefPin[p] - prefPin[q])
              - (double)pinA[a] * (prefO[p]  - prefO[q]);

    auto newAt = [&](int e) -> int {
        if (e < q || e > p) return permv[e];
        if (e == q) return a;
        return permv[e - 1];
    };
    double og = 0, oe = 0, ng = 0, ne = 0;
    int lo = max(0, q - 1), hi = min(N - 2, p);
    for (int e = lo; e <= hi; e++) {
        og += Sm[permv[e]][permv[e + 1]];
        oe += Rm[permv[e]][permv[e + 1]];
        int u = newAt(e), v = newAt(e + 1);
        ng += Sm[u][v]; ne += Rm[u][v];
    }
    if (evalObj(curG + ng - og, curE + ne - oe, curC + dC) > curScore + 1e-12) {
        for (int k = p; k > q; k--) permv[k] = permv[k - 1];
        permv[q] = a;
        recompute();
        return true;
    }
    return false;
}

static void localSearch(double tEnd) {
    const int W = 28;
    bool improved = true;
    while (improved && nowSec() < tEnd) {
        improved = false;
        for (int p = 0; p < N && !improved && nowSec() < tEnd; p++) {
            for (int q = p + 1; q < N && q <= p + W; q++)
                if (trySwap(p, q)) { improved = true; break; }
            if (!improved)
                for (int q = p + 1; q < N && q <= p + W; q++)
                    if (tryShiftRight(p, q)) { improved = true; break; }
            if (!improved)
                for (int q = max(0, p - W); q < p; q++)
                    if (tryShiftLeft(p, q)) { improved = true; break; }
        }
    }
}

/* ============================================================================
   BACKBONE-INTERLEAVING EXACT DP
   ---------------------------------------------------------------------------
   sel[]  : the k agents to remove (anywhere in the sequence)
   backbone = current permutation minus those k agents, order preserved.
   DP state (i, mask, last):
       i    = number of backbone agents already emitted
       mask = which of the k removed agents have been emitted
       last = index in sel[] of the last emitted removed agent, or k = backbone
   Position being filled = i + popcount(mask) + 1        (exact window test)
   Elapsed time          = L0 + sumO(bb[0..i)) + sumO(mask)   (exact cost)
   ========================================================================== */
static vector<double> dpv;
static vector<signed char> parv;

static bool exactReinsert(const vector<int>& sel, vector<int>& out, double tDeadline) {
    int k = (int)sel.size();
    if (k < 2 || k >= N) return false;

    static bool isSel[MAXN];
    static int  selIndex[MAXN], bbIndex[MAXN];
    memset(isSel, 0, sizeof(bool) * (N + 1));
    for (int a = 0; a < k; a++) { isSel[sel[a]] = true; selIndex[sel[a]] = a; }

    static int bb[MAXN];
    int nB = 0;
    for (int i = 0; i < N; i++) if (!isSel[permv[i]]) { bbIndex[permv[i]] = nB; bb[nB++] = permv[i]; }

    static double bbPref[MAXN + 1];
    bbPref[0] = 0.0;
    for (int i = 0; i < nB; i++) bbPref[i + 1] = bbPref[i] + (double)O[bb[i]];

    int bbReq[16], remReq[16], bbMaskReq[MAXN];
    for (int a = 0; a < k; a++) {
        int x = sel[a], req = 0, msk = 0;
        for (int u : preds[x]) {
            if (isSel[u]) msk |= (1 << selIndex[u]);
            else req = max(req, bbIndex[u] + 1);
        }
        bbReq[a] = req; remReq[a] = msk;
    }
    for (int i = 0; i < nB; i++) {
        int x = bb[i], msk = 0;
        for (int u : preds[x]) if (isSel[u]) msk |= (1 << selIndex[u]);
        bbMaskReq[i] = msk;
    }

    int MASK = 1 << k, L = k + 1;
    static double maskO[2048];
    static int popc[2048];
    maskO[0] = 0.0; popc[0] = 0;
    for (int m = 1; m < MASK; m++) {
        int b = __builtin_ctz(m);
        maskO[m] = maskO[m ^ (1 << b)] + (double)O[sel[b]];
        popc[m]  = popc[m ^ (1 << b)] + 1;
    }

    size_t total = (size_t)(nB + 1) * (size_t)MASK * (size_t)L;
    if (dpv.size() < total) { dpv.assign(total, NEGI); parv.assign(total, 0); }
    else fill(dpv.begin(), dpv.begin() + total, NEGI);

    auto IDX = [&](int i, int mask, int last) -> size_t {
        return ((size_t)i * (size_t)MASK + (size_t)mask) * (size_t)L + (size_t)last;
    };

    const double g0 = Qsum + curG;
    const double invG0 = 1.0 / max(1.0, g0);

    /* edge weight: linearized log(Q+G) term - risk term - cost term */
    auto edgeW = [&](int lid, int x, double placedO) -> double {
        double w = 0.0;
        if (lid >= 0) w += Sm[lid][x] * invG0 - 0.002 * Rm[lid][x];
        w -= (double)pinA[x] * (L0 + placedO) * invB;
        return w;
    };

    dpv[IDX(0, 0, k)] = 0.0;
    int guard = 0;

    for (int i = 0; i <= nB; i++) {
        if ((++guard & 31) == 0 && nowSec() > tDeadline) return false;
        for (int mask = 0; mask < MASK; mask++) {
            int pc = popc[mask];
            int pos = i + pc + 1;                       /* 1-based position to fill */
            double placedO = bbPref[i] + maskO[mask];
            for (int last = 0; last <= k; last++) {
                double v = dpv[IDX(i, mask, last)];
                if (v <= NEGI * 0.5) continue;
                int lid = (last == k) ? (i > 0 ? bb[i - 1] : -1) : sel[last];

                /* --- emit the next backbone agent --- */
                if (i < nB && pos <= N && (mask & bbMaskReq[i]) == bbMaskReq[i]) {
                    int x = bb[i];
                    if (pos >= winL[x] && pos <= winR[x]) {
                        double nv = v + edgeW(lid, x, placedO);
                        size_t ni = IDX(i + 1, mask, k);
                        if (nv > dpv[ni]) { dpv[ni] = nv; parv[ni] = (signed char)last; }
                    }
                }
                /* --- emit one of the removed agents --- */
                if (pos <= N) {
                    for (int a = 0; a < k; a++) {
                        if ((mask >> a) & 1) continue;
                        if (i < bbReq[a]) continue;
                        if ((mask & remReq[a]) != remReq[a]) continue;
                        int x = sel[a];
                        if (pos < winL[x] || pos > winR[x]) continue;
                        double nv = v + edgeW(lid, x, placedO);
                        size_t ni = IDX(i, mask | (1 << a), a);
                        if (nv > dpv[ni]) { dpv[ni] = nv; parv[ni] = (signed char)last; }
                    }
                }
            }
        }
    }

    int full = MASK - 1;
    double bestV = NEGI; int bestLast = -1;
    for (int last = 0; last <= k; last++) {
        double v = dpv[IDX(nB, full, last)];
        if (v > bestV) { bestV = v; bestLast = last; }
    }
    if (bestLast < 0 || bestV <= NEGI * 0.5) return false;

    /* ---- reconstruct ---- */
    static int rev[MAXN];
    int cnt = 0;
    int i = nB, mask = full, last = bestLast;
    int steps = 0;
    while (!(i == 0 && mask == 0 && last == k)) {
        if (++steps > N + 5) return false;
        int x = (last == k) ? bb[i - 1] : sel[last];
        rev[cnt++] = x;
        int prevLast = parv[IDX(i, mask, last)];
        if (last == k) --i; else mask ^= (1 << last);
        last = prevLast;
    }
    if (cnt != N) return false;

    out.resize(N);
    for (int t = 0; t < N; t++) out[t] = rev[N - 1 - t];

    static bool seen[MAXN];
    memset(seen, 0, sizeof(bool) * (N + 1));
    for (int t = 0; t < N; t++) {
        int x = out[t];
        if (x < 1 || x > N || seen[x]) return false;
        seen[x] = true;
    }
    return true;
}

/* ======================= ruin-operator selection ======================= */
static vector<int> pickRemoved(int op, int k) {
    static bool used[MAXN];
    memset(used, 0, sizeof(bool) * (N + 1));
    vector<int> res; res.reserve(k);
    auto add = [&](int x) {
        if (x >= 1 && x <= N && !used[x] && (int)res.size() < k) { used[x] = true; res.push_back(x); }
    };
    if (op == 0) {                                        /* uniform random */
        for (int t = 0; t < 6 * k && (int)res.size() < k; t++) add(permv[rndInt(N)]);
    } else if (op == 1) {                                 /* contiguous block */
        int st = rndInt(max(1, N - k + 1));
        for (int t = 0; t < k && st + t < N; t++) add(permv[st + t]);
    } else if (op == 2) {                                 /* farthest from Smith rank */
        vector<pair<int,int>> d; d.reserve(N);
        for (int i = 0; i < N; i++) d.push_back({ -abs(i - smithRank[permv[i]]), permv[i] });
        sort(d.begin(), d.end());
        int lim = min(N, 2 * k + 2);
        for (int t = 0; t < 6 * k && (int)res.size() < k; t++) add(d[rndInt(lim)].second);
    } else if (op == 3) {                                 /* highest incident risk */
        vector<pair<double,int>> d; d.reserve(N);
        for (int i = 0; i < N; i++) {
            double r = 0;
            if (i > 0)     r += Rm[permv[i - 1]][permv[i]];
            if (i + 1 < N) r += Rm[permv[i]][permv[i + 1]];
            d.push_back({ -r, permv[i] });
        }
        sort(d.begin(), d.end());
        int lim = min(N, 2 * k + 2);
        for (int t = 0; t < 6 * k && (int)res.size() < k; t++) add(d[rndInt(lim)].second);
    } else if (op == 4) {                                 /* weakest incident gain */
        vector<pair<double,int>> d; d.reserve(N);
        for (int i = 0; i < N; i++) {
            double s = 0;
            if (i > 0)     s += Sm[permv[i - 1]][permv[i]];
            if (i + 1 < N) s += Sm[permv[i]][permv[i + 1]];
            d.push_back({ s, permv[i] });
        }
        sort(d.begin(), d.end());
        int lim = min(N, 2 * k + 2);
        for (int t = 0; t < 6 * k && (int)res.size() < k; t++) add(d[rndInt(lim)].second);
    } else if (op == 5) {                                 /* two distant blocks */
        int half = max(1, k / 2);
        int s1 = rndInt(max(1, N - half + 1));
        int s2 = rndInt(max(1, N - (k - half) + 1));
        for (int t = 0; t < half; t++) add(permv[s1 + t]);
        for (int t = 0; t < k - half; t++) add(permv[s2 + t]);
    } else if (op == 6) {                                 /* cluster around one spot */
        int c = rndInt(N);
        for (int t = 0; t < 6 * k && (int)res.size() < k; t++) {
            int p = c + rndInt(2 * k + 1) - k;
            p = max(0, min(N - 1, p));
            add(permv[p]);
        }
    } else {                                              /* random inside a window of 3k */
        int st = rndInt(max(1, N - min(N, 3 * k) + 1));
        int wid = min(N - st, max(1, 3 * k));
        for (int t = 0; t < 6 * k && (int)res.size() < k; t++) add(permv[st + rndInt(wid)]);
    }
    return res;
}

/* ================================ main ================================ */
int main() {
    nowSec();   /* start clock */

    N = nextInt(); L0 = nextNum(); B = nextNum();
    for (int i = 1; i <= N; i++) {
        Qv[i] = nextInt(); O[i] = nextInt(); pinA[i] = nextInt(); poutA[i] = nextInt();
    }
    for (int i = 1; i <= N; i++)
        for (int j = 1; j <= N; j++) Sm[i][j] = nextNum();
    for (int i = 1; i <= N; i++)
        for (int j = 1; j <= N; j++) Rm[i][j] = nextNum();
    M = nextInt();
    for (int e = 0; e < M; e++) {
        int u = nextInt(), v = nextInt();
#if PREC_U_BEFORE_V
        preds[v].push_back(u); succs[u].push_back(v);
#else
        preds[u].push_back(v); succs[v].push_back(u);
#endif
    }
    for (int i = 1; i <= N; i++) { winL[i] = nextInt(); winR[i] = nextInt(); }

    Qsum = 0.0;
    for (int i = 1; i <= N; i++) Qsum += (double)Qv[i];
    Uden = Qsum + 100.0 * (double)(N - 1);
    invB = (B > 0 ? 1.0 / B : 0.0);

    if (N == 1) { printf("1\n"); return 0; }

    /* Smith rank (for the cost-outlier ruin operator) */
    {
        vector<pair<double,int>> r;
        for (int i = 1; i <= N; i++) r.push_back({ (double)O[i] / (double)max(1, pinA[i]), i });
        sort(r.begin(), r.end());
        for (int i = 0; i < N; i++) smithRank[r[i].second] = i;
    }

    const double T_END = 4.55;

    /* ---------- 1. construction ---------- */
    vector<int> cand, bestStart;
    double bestStartScore = NEGI;
    for (int t = 0; t < 120 && nowSec() < 0.55; t++) {
        int mode = t % 6;
        double noise = (t < 6 ? 0.0 : 0.5 + (double)(t % 7));
        if (buildFeasible(mode, noise, cand)) {
            double tt = L0, c = 0, g = 0, e = 0;
            for (int k = 0; k < N; k++) {
                int x = cand[k];
                c += (double)pinA[x] * tt + (double)poutA[x] * (double)O[x];
                tt += (double)O[x];
                if (k + 1 < N) { g += Sm[x][cand[k + 1]]; e += Rm[x][cand[k + 1]]; }
            }
            double sc = evalObj(g, e, c);
            if (sc > bestStartScore) { bestStartScore = sc; bestStart = cand; }
        }
    }
    if (bestStart.empty()) {
        for (int t = 0; t < 4000 && bestStart.empty(); t++)
            if (buildFeasible(6, 500.0 + (double)(t % 50), cand)) bestStart = cand;
    }
    if (bestStart.empty()) {                       /* absolute last resort */
        bestStart.clear();
        for (int i = 1; i <= N; i++) bestStart.push_back(i);
    }
    for (int k = 0; k < N; k++) permv[k] = bestStart[k];
    recompute();

    /* ---------- 2. local search ---------- */
    localSearch(min(T_END, 1.60));

    /* ---------- 3. backbone-interleaving exact DP loop ---------- */
    int K;
    if      (N <= 24)  K = min(N - 1, 11);
    else if (N <= 60)  K = min(N - 1, 10);
    else if (N <= 150) K = min(N - 1, 8);
    else               K = min(N - 1, 7);

    int opW[8] = { 12, 12, 12, 8, 8, 8, 6, 6 };
    vector<int> sel, np;
    int rounds = 0;

    while (nowSec() < T_END - 0.05) {
        int tot = 0;
        for (int t = 0; t < 8; t++) tot += opW[t];
        int r = rndInt(tot), op = 0;
        for (int t = 0; t < 8; t++) { r -= opW[t]; if (r < 0) { op = t; break; } }

        sel = pickRemoved(op, K);
        if ((int)sel.size() < 2) { opW[op] = max(1, opW[op] - 1); continue; }

        bool ok = exactReinsert(sel, np, T_END - 0.02);
        rounds++;
        if (ok) {
            double tt = L0, c = 0, g = 0, e = 0;
            for (int k = 0; k < N; k++) {
                int x = np[k];
                c += (double)pinA[x] * tt + (double)poutA[x] * (double)O[x];
                tt += (double)O[x];
                if (k + 1 < N) { g += Sm[x][np[k + 1]]; e += Rm[x][np[k + 1]]; }
            }
            if (evalObj(g, e, c) > curScore + 1e-12) {
                for (int k = 0; k < N; k++) permv[k] = np[k];
                recompute();
                opW[op] = min(40, opW[op] + 3);
                if (nowSec() < T_END - 0.6) localSearch(min(T_END - 0.4, nowSec() + 0.25));
            } else {
                opW[op] = max(1, opW[op] - 1);
            }
        } else {
            opW[op] = max(1, opW[op] - 2);
        }
    }

    /* ---------- 4. output ---------- */
    const vector<int>& ans = !bestFeasPerm.empty() ? bestFeasPerm
                          : (!leastBadPerm.empty() ? leastBadPerm : bestStart);

    for (int k = 0; k < N; k++) {
        if (k) putchar(' ');
        printf("%d", ans[k]);
    }
    putchar('\n');
    return 0;
}
