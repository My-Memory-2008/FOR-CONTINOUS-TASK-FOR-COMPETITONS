// =============================================================
// CF 2291A - Multi-Agent Collaboration Routing
// engine.cpp (v10) — regime dispatch + exact DP + beam + SA
// Reads stdin (CF format), writes exactly N space-separated 1-based IDs.
// V7CFG env: 10 float params (see readCfg). ENGINE_TIME env: seconds.
// =============================================================
#include <bits/stdc++.h>
using namespace std;

static const int  MAXN  = 512;
static const int  MAXW  = MAXN / 64 + 1;
static const double INF = 1e18;

// ---- Input / problem data ----
int  N, M;
long long L0;
long long B;
double Q[MAXN], Smat[MAXN][MAXN], Rmat[MAXN][MAXN];
int  O[MAXN], pin_[MAXN], pout_[MAXN];
int  winL[MAXN], winR[MAXN];
vector<int> adj[MAXN], radj[MAXN];
uint64_t reach_[MAXN][MAXW];
double Qsum, U, costBase;
bool hasSMat, hasRMat;

// ---- Time ----
chrono::steady_clock::time_point T0;
inline double elapsed() {
    return chrono::duration<double>(chrono::steady_clock::now() - T0).count();
}
double TIME_SEARCH = 4.2;

// ---- V7CFG parameters ----
double rhoTight = 0.55, rhoLoose = 0.30;
int    validSample = 1, crossRestart = 1;
double tMul = 1.0, dbShare = 0.02, gainBoost = 1.6;
double wbTight = 400.0, cyclesMul = 1.0, rrMul = 1.0;

void readCfg() {
    if (const char* s = getenv("V7CFG")) {
        istringstream iss(s);
        iss >> rhoTight >> rhoLoose >> validSample >> crossRestart
            >> tMul >> dbShare >> gainBoost >> wbTight >> cyclesMul >> rrMul;
    }
    if (const char* t = getenv("ENGINE_TIME")) TIME_SEARCH = atof(t);
}

// ---- Fast reader ----
static char inbuf[1 << 22];
static size_t inLen = 0, inPos = 0;
inline char readCh() {
    if (inPos >= inLen) {
        inLen = fread(inbuf, 1, sizeof(inbuf), stdin);
        inPos = 0;
        if (inLen == 0) return 0;
    }
    return inbuf[inPos++];
}
double readDouble() {
    char c;
    do { c = readCh(); } while (c && (c < '0' || c > '9') && c != '.' && c != '-');
    if (!c) return 0;
    bool neg = (c == '-'); if (neg) c = readCh();
    double v = 0;
    while (c >= '0' && c <= '9') { v = v * 10 + (c - '0'); c = readCh(); }
    if (c == '.') {
        c = readCh();
        double f = 0.1;
        while (c >= '0' && c <= '9') { v += (c - '0') * f; f *= 0.1; c = readCh(); }
    }
    return neg ? -v : v;
}
long long readLong() {
    char c;
    do { c = readCh(); } while (c && (c < '0' || c > '9') && c != '-');
    if (!c) return 0;
    bool neg = (c == '-'); if (neg) c = readCh();
    long long v = 0;
    while (c >= '0' && c <= '9') { v = v * 10 + (c - '0'); c = readCh(); }
    return neg ? -v : v;
}

// ---- Permutation state ----
int  perm[MAXN], pos_[MAXN];
double prefO[MAXN + 1], prefPin[MAXN + 1];
double curG, curE, curCost;

// ---- RNG ----
uint64_t rngState = 0x9e3779b97f4a7c15ULL;
inline uint64_t rng64() { rngState ^= rngState << 7; rngState ^= rngState >> 9; return rngState; }
inline double   rng01()  { return (rng64() & 0xFFFFFF) / 16777216.0; }
inline int      rngInt(int n) { return (int)(rng64() % (uint64_t)n); }

// ---- Parse input ----
void parseInput() {
    N  = (int)readLong();
    L0 = readLong();
    B  = readLong();

    double sumPin = 0, sumPoutO = 0;
    Qsum = 0;
    for (int i = 0; i < N; i++) {
        Q[i]      = readDouble();
        O[i]      = (int)readLong();
        pin_[i]   = (int)readLong();
        pout_[i]  = (int)readLong();
        Qsum     += Q[i];
        sumPin   += pin_[i];
        sumPoutO += (double)pout_[i] * O[i];
    }
    costBase = L0 * sumPin + sumPoutO;
    U = Qsum + 100.0 * (N - 1);

    hasSMat = hasRMat = false;
    for (int i = 0; i < N; i++)
        for (int j = 0; j < N; j++) {
            Smat[i][j] = readDouble();
            if (Smat[i][j] > 1e-9) hasSMat = true;
        }
    for (int i = 0; i < N; i++)
        for (int j = 0; j < N; j++) {
            Rmat[i][j] = readDouble();
            if (Rmat[i][j] > 1e-9) hasRMat = true;
        }

    M = (int)readLong();
    for (int i = 0; i < N; i++) { adj[i].clear(); radj[i].clear(); }
    for (int i = 0; i < M; i++) {
        int u = (int)readLong() - 1;
        int v = (int)readLong() - 1;
        adj[u].push_back(v);
        radj[v].push_back(u);
    }
    for (int i = 0; i < N; i++) {
        winL[i] = (int)readLong() - 1;
        winR[i] = (int)readLong() - 1;
    }
    rngState ^= (uint64_t)N * 0x1234567ULL;
    rngState ^= (uint64_t)B * 0xdeadbeefULL;
    rngState ^= (uint64_t)L0 * 0xcafebabeULL;
}

// ---- Transitive closure (bitset Floyd) ----
void computeReach() {
    int W = (N + 63) >> 6;
    for (int i = 0; i < N; i++)
        for (int w = 0; w < MAXW; w++) reach_[i][w] = 0;
    for (int u = 0; u < N; u++)
        for (int v : adj[u]) reach_[u][v >> 6] |= 1ULL << (v & 63);
    for (int k = 0; k < N; k++)
        for (int i = 0; i < N; i++)
            if ((reach_[i][k >> 6] >> (k & 63)) & 1)
                for (int w = 0; w < W; w++) reach_[i][w] |= reach_[k][w];
}
inline bool reachable(int u, int v) { return (reach_[u][v >> 6] >> (v & 63)) & 1ULL; }

// ---- Find ANY feasible permutation (EDF + random retry) ----
bool findFeasible() {
    for (int attempt = 0; attempt < 100; attempt++) {
        int strat = attempt % 4;
        int inDeg[MAXN];
        for (int i = 0; i < N; i++) inDeg[i] = (int)radj[i].size();
        int tmpPerm[MAXN];
        int cur = 0;
        bool ok = true;
        while (cur < N) {
            int best = -1;
            [[maybe_unused]] double bestKey = 0;
            bool randomize = (attempt >= 20);
            vector<int> cands;
            for (int i = 0; i < N; i++) {
                if (inDeg[i] != 0) continue;
                if (cur < winL[i] || cur > winR[i]) continue;
                cands.push_back(i);
            }
            if (cands.empty()) { ok = false; break; }
            if (randomize) {
                best = cands[rngInt((int)cands.size())];
            } else {
                best = cands[0];
                for (int idx = 1; idx < (int)cands.size(); idx++) {
                    int a = cands[idx], bb = best;
                    double ka, kb;
                    if      (strat == 0) { ka =  winR[a];             kb =  winR[bb]; }
                    else if (strat == 1) { ka = -winL[a];             kb = -winL[bb]; }
                    else if (strat == 2) { ka = -(double)(winR[a]-winL[a]); kb = -(double)(winR[bb]-winL[bb]); }
                    else                 { ka = -(double)O[a]/max(1,pin_[a]); kb = -(double)O[bb]/max(1,pin_[bb]); }
                    if (ka < kb) best = a;
                }
            }
            tmpPerm[cur++] = best;
            for (int v : adj[best]) inDeg[v]--;
        }
        if (!ok) continue;
        bool valid = true;
        for (int k = 0; k < N; k++)
            if (k < winL[tmpPerm[k]] || k > winR[tmpPerm[k]]) { valid = false; break; }
        if (valid) {
            for (int k = 0; k < N; k++) perm[k] = tmpPerm[k];
            return true;
        }
    }
    return false;
}

// ---- Recompute derived state ----
void recompute() {
    prefO[0] = prefPin[0] = 0;
    for (int k = 0; k < N; k++) {
        int u = perm[k];
        pos_[u] = k;
        prefO[k + 1]   = prefO[k]   + O[u];
        prefPin[k + 1] = prefPin[k] + pin_[u];
    }
    curG = curE = 0;
    for (int k = 0; k + 1 < N; k++) {
        int a = perm[k], b = perm[k + 1];
        curG += Smat[a][b];
        curE += Rmat[a][b];
    }
    curCost = costBase;
    for (int k = 0; k < N; k++) curCost += (double)pin_[perm[k]] * prefO[k];
}

// ---- Objective ----
double objectiveOf(double G, double E, double C) {
    if (U < 1e-9) return -C / B - 0.002 * E;
    double qg = Qsum + G;
    if (qg <= 1e-9) return -1e18;
    return log(qg / U) - C / B - 0.002 * E;
}
double objective() { return objectiveOf(curG, curE, curCost); }

// ---- Feasibility ----
inline bool feasSwapAdj(int k) {
    int a = perm[k], b = perm[k + 1];
    if (k + 1 < winL[a] || k + 1 > winR[a]) return false;
    if (k     < winL[b] || k     > winR[b]) return false;
    if (reachable(a, b)) return false;
    return true;
}
inline bool feasSwap(int i, int j) {
    if (i > j) swap(i, j);
    if (i == j) return false;
    int a = perm[i], b = perm[j];
    if (j < winL[a] || j > winR[a]) return false;
    if (i < winL[b] || i > winR[b]) return false;
    for (int m = i + 1; m <= j; m++) if (reachable(a, perm[m])) return false;
    for (int m = i; m < j; m++)      if (reachable(perm[m], b)) return false;
    return true;
}
inline bool feasMove(int i, int j) {
    if (i == j) return false;
    int a = perm[i];
    if (j < winL[a] || j > winR[a]) return false;
    if (i < j) {
        for (int m = i + 1; m <= j; m++) {
            int x = perm[m];
            if (m - 1 < winL[x] || m - 1 > winR[x]) return false;
            if (reachable(a, x)) return false;
        }
    } else {
        for (int m = j; m < i; m++) {
            int x = perm[m];
            if (m + 1 < winL[x] || m + 1 > winR[x]) return false;
            if (reachable(x, a)) return false;
        }
    }
    return true;
}

// ---- Delta evaluators (exact, O(1)+O(|i-j|) for precedence checks) ----
inline void deltaSwapAdj(int k, double& dG, double& dE, double& dC) {
    int a = perm[k], b = perm[k + 1];
    dC = (double)pin_[a] * O[b] - (double)pin_[b] * O[a];
    dG = Smat[b][a] - Smat[a][b];
    dE = Rmat[b][a] - Rmat[a][b];
    if (k > 0)     { dG += Smat[perm[k-1]][b] - Smat[perm[k-1]][a]; dE += Rmat[perm[k-1]][b] - Rmat[perm[k-1]][a]; }
    if (k + 2 < N) { dG += Smat[a][perm[k+2]] - Smat[b][perm[k+2]]; dE += Rmat[a][perm[k+2]] - Rmat[b][perm[k+2]]; }
}
inline void deltaSwap(int i, int j, double& dG, double& dE, double& dC) {
    int a = perm[i], b = perm[j];
    double OMid   = prefO[j]   - prefO[i + 1];
    double PinMid = prefPin[j] - prefPin[i + 1];
    dC = (double)pin_[a]*O[b] - (double)pin_[b]*O[a]
       + ((double)pin_[a] - pin_[b]) * OMid
       + ((double)O[b] - O[a])       * PinMid;
    dG = dE = 0;
    if (i > 0)     { dG += Smat[perm[i-1]][b] - Smat[perm[i-1]][a]; dE += Rmat[perm[i-1]][b] - Rmat[perm[i-1]][a]; }
    if (j + 1 < N) { dG += Smat[a][perm[j+1]] - Smat[b][perm[j+1]]; dE += Rmat[a][perm[j+1]] - Rmat[b][perm[j+1]]; }
    if (j == i + 1) {
        dG += Smat[b][a] - Smat[a][b];
        dE += Rmat[b][a] - Rmat[a][b];
    } else {
        dG += Smat[b][perm[i+1]] - Smat[a][perm[i+1]] + Smat[perm[j-1]][a] - Smat[perm[j-1]][b];
        dE += Rmat[b][perm[i+1]] - Rmat[a][perm[i+1]] + Rmat[perm[j-1]][a] - Rmat[perm[j-1]][b];
    }
}
inline void deltaMove(int i, int j, double& dG, double& dE, double& dC) {
    int a = perm[i];
    if (i < j) {
        double OMid   = prefO[j + 1]   - prefO[i + 1];
        double PinMid = prefPin[j + 1] - prefPin[i + 1];
        dC = (double)pin_[a] * OMid - (double)O[a] * PinMid;
        dG = dE = 0;
        if (i > 0)     { dG += Smat[perm[i-1]][perm[i+1]] - Smat[perm[i-1]][a]; dE += Rmat[perm[i-1]][perm[i+1]] - Rmat[perm[i-1]][a]; }
        if (j + 1 < N) { dG += Smat[a][perm[j+1]] - Smat[perm[j]][perm[j+1]]; dE += Rmat[a][perm[j+1]] - Rmat[perm[j]][perm[j+1]]; }
        dG += Smat[perm[j]][a] - Smat[a][perm[i+1]];
        dE += Rmat[perm[j]][a] - Rmat[a][perm[i+1]];
    } else {
        double OMid   = prefO[i]   - prefO[j];
        double PinMid = prefPin[i] - prefPin[j];
        dC = (double)O[a] * PinMid - (double)pin_[a] * OMid;
        dG = dE = 0;
        if (j > 0)     { dG += Smat[perm[j-1]][a] - Smat[perm[j-1]][perm[j]]; dE += Rmat[perm[j-1]][a] - Rmat[perm[j-1]][perm[j]]; }
        dG += Smat[a][perm[j]] - Smat[perm[i-1]][a];
        dE += Rmat[a][perm[j]] - Rmat[perm[i-1]][a];
        if (i + 1 < N) { dG += Smat[perm[i-1]][perm[i+1]] - Smat[a][perm[i+1]]; dE += Rmat[perm[i-1]][perm[i+1]] - Rmat[a][perm[i+1]]; }
    }
}

// ---- Apply moves (state maintained exactly) ----
void applySwapAdj(int k) {
    int a = perm[k], b = perm[k + 1];
    double dG = Smat[b][a] - Smat[a][b];
    double dE = Rmat[b][a] - Rmat[a][b];
    if (k > 0)     { dG += Smat[perm[k-1]][b] - Smat[perm[k-1]][a]; dE += Rmat[perm[k-1]][b] - Rmat[perm[k-1]][a]; }
    if (k + 2 < N) { dG += Smat[a][perm[k+2]] - Smat[b][perm[k+2]]; dE += Rmat[a][perm[k+2]] - Rmat[b][perm[k+2]]; }
    curG += dG; curE += dE;
    curCost += (double)pin_[a] * O[b] - (double)pin_[b] * O[a];
    prefO[k + 1]   = prefO[k]   + O[b];
    prefPin[k + 1] = prefPin[k] + pin_[b];
    swap(perm[k], perm[k + 1]);
    pos_[perm[k]] = k; pos_[perm[k + 1]] = k + 1;
}

void applySwap(int i, int j) {
    if (i > j) swap(i, j);
    int a = perm[i], b = perm[j];
    double OMid   = prefO[j]   - prefO[i + 1];
    double PinMid = prefPin[j] - prefPin[i + 1];
    double dC = (double)pin_[a]*O[b] - (double)pin_[b]*O[a]
              + ((double)pin_[a] - pin_[b]) * OMid
              + ((double)O[b] - O[a])       * PinMid;
    double dG = 0, dE = 0;
    if (i > 0)     { dG += Smat[perm[i-1]][b] - Smat[perm[i-1]][a]; dE += Rmat[perm[i-1]][b] - Rmat[perm[i-1]][a]; }
    if (j + 1 < N) { dG += Smat[a][perm[j+1]] - Smat[b][perm[j+1]]; dE += Rmat[a][perm[j+1]] - Rmat[b][perm[j+1]]; }
    if (j == i + 1) {
        dG += Smat[b][a] - Smat[a][b];
        dE += Rmat[b][a] - Rmat[a][b];
    } else {
        dG += Smat[b][perm[i+1]] - Smat[a][perm[i+1]] + Smat[perm[j-1]][a] - Smat[perm[j-1]][b];
        dE += Rmat[b][perm[i+1]] - Rmat[a][perm[i+1]] + Rmat[perm[j-1]][a] - Rmat[perm[j-1]][b];
    }
    curG += dG; curE += dE; curCost += dC;

    swap(perm[i], perm[j]);
    pos_[a] = j; pos_[b] = i;
    double dO   = O[b]    - O[a];
    double dPin = pin_[b] - pin_[a];
    for (int m = i + 1; m <= j; m++) { prefO[m] += dO; prefPin[m] += dPin; }
}

static int moveBuf[MAXN];
void applyMove(int i, int j) {
    if (i == j) return;
    int a = perm[i];
    if (i < j) {
        double OMid   = prefO[j + 1]   - prefO[i + 1];
        double PinMid = prefPin[j + 1] - prefPin[i + 1];
        double dC = (double)pin_[a] * OMid - (double)O[a] * PinMid;
        double dG = 0, dE = 0;
        if (i > 0)     { dG += Smat[perm[i-1]][perm[i+1]] - Smat[perm[i-1]][a]; dE += Rmat[perm[i-1]][perm[i+1]] - Rmat[perm[i-1]][a]; }
        if (j + 1 < N) { dG += Smat[a][perm[j+1]] - Smat[perm[j]][perm[j+1]]; dE += Rmat[a][perm[j+1]] - Rmat[perm[j]][perm[j+1]]; }
        dG += Smat[perm[j]][a] - Smat[a][perm[i+1]];
        dE += Rmat[perm[j]][a] - Rmat[a][perm[i+1]];
        curG += dG; curE += dE; curCost += dC;

        int len = j - i;
        for (int k = 0; k < len; k++) moveBuf[k] = perm[i + 1 + k];
        perm[j] = a;
        for (int k = 0; k < len; k++) perm[i + k] = moveBuf[k];
        for (int k = i; k <= j; k++) pos_[perm[k]] = k;
        for (int m = i + 1; m <= j; m++) {
            int oldEl = moveBuf[m - i - 1];
            prefO[m]   += (double)(O[oldEl]    - O[a]);
            prefPin[m] += (double)(pin_[oldEl] - pin_[a]);
        }
    } else {
        double OMid   = prefO[i]   - prefO[j];
        double PinMid = prefPin[i] - prefPin[j];
        double dC = (double)O[a] * PinMid - (double)pin_[a] * OMid;
        double dG = 0, dE = 0;
        if (j > 0)     { dG += Smat[perm[j-1]][a] - Smat[perm[j-1]][perm[j]]; dE += Rmat[perm[j-1]][a] - Rmat[perm[j-1]][perm[j]]; }
        dG += Smat[a][perm[j]] - Smat[perm[i-1]][a];
        dE += Rmat[a][perm[j]] - Rmat[perm[i-1]][a];
        if (i + 1 < N) { dG += Smat[perm[i-1]][perm[i+1]] - Smat[a][perm[i+1]]; dE += Rmat[perm[i-1]][perm[i+1]] - Rmat[a][perm[i+1]]; }
        curG += dG; curE += dE; curCost += dC;

        int len = i - j;
        for (int k = 0; k < len; k++) moveBuf[k] = perm[j + k];
        perm[j] = a;
        for (int k = 0; k < len; k++) perm[j + k + 1] = moveBuf[k];
        for (int k = j; k <= i; k++) pos_[perm[k]] = k;
        for (int m = j + 1; m <= i; m++) {
            int oldEl = moveBuf[m - j - 1];
            prefO[m]   += (double)(O[a]    - O[oldEl]);
            prefPin[m] += (double)(pin_[a] - pin_[oldEl]);
        }
    }
}

// ---- SA ----
void runSA(double deadline) {
    recompute();
    double curF = objective();
    double bestF = curF;
    int bestPerm[MAXN];
    memcpy(bestPerm, perm, sizeof(int) * N);

    double start = elapsed();
    double total = deadline - start;
    if (total <= 0.05) return;

    double Tstart = 0.15 * tMul;
    double Tmin   = 0.001;
    int iter = 0, noImp = 0;
    const int STAG = 300000;

    while (true) {
        if ((iter & 1023) == 0 && elapsed() > deadline) break;
        iter++;
        double prog = (elapsed() - start) / total;
        double T = Tstart * exp(-3.0 * prog) + Tmin;

        double dG, dE, dC;
        double r = rng01();
        bool improved = false;

        if (r < 0.35) {
            if (N < 2) break;
            int k = rngInt(N - 1);
            if (!feasSwapAdj(k)) continue;
            deltaSwapAdj(k, dG, dE, dC);
            if (curCost + dC > (double)B) continue;
            double newQG = Qsum + curG + dG;
            if (newQG <= 1e-9) continue;
            double dF = log(newQG / (Qsum + curG)) - dC / B - 0.002 * dE;
            if (dF > 0 || rng01() < exp(dF / T)) {
                applySwapAdj(k);
                curF += dF;
                if (curF > bestF) { bestF = curF; memcpy(bestPerm, perm, sizeof(int) * N); improved = true; }
            }
        } else if (r < 0.90) {
            int i = rngInt(N), j = rngInt(N);
            if (i == j) continue;
            if (rng01() < 0.75 && abs(i - j) > 30) {
                int delta = 1 + rngInt(30);
                j = i + (j > i ? delta : -delta);
                j = max(0, min(N - 1, j));
                if (i == j) continue;
            }
            if (i > j) swap(i, j);
            if (!feasSwap(i, j)) continue;
            deltaSwap(i, j, dG, dE, dC);
            if (curCost + dC > (double)B) continue;
            double newQG = Qsum + curG + dG;
            if (newQG <= 1e-9) continue;
            double dF = log(newQG / (Qsum + curG)) - dC / B - 0.002 * dE;
            if (dF > 0 || rng01() < exp(dF / T)) {
                applySwap(i, j);
                curF += dF;
                if (curF > bestF) { bestF = curF; memcpy(bestPerm, perm, sizeof(int) * N); improved = true; }
            }
        } else {
            int i = rngInt(N), j = rngInt(N);
            if (i == j) continue;
            if (rng01() < 0.75 && abs(i - j) > 30) {
                int delta = 1 + rngInt(30);
                j = i + (j > i ? delta : -delta);
                j = max(0, min(N - 1, j));
                if (i == j) continue;
            }
            if (!feasMove(i, j)) continue;
            deltaMove(i, j, dG, dE, dC);
            if (curCost + dC > (double)B) continue;
            double newQG = Qsum + curG + dG;
            if (newQG <= 1e-9) continue;
            double dF = log(newQG / (Qsum + curG)) - dC / B - 0.002 * dE;
            if (dF > 0 || rng01() < exp(dF / T)) {
                applyMove(i, j);
                curF += dF;
                if (curF > bestF) { bestF = curF; memcpy(bestPerm, perm, sizeof(int) * N); improved = true; }
            }
        }
        if (improved) noImp = 0; else noImp++;
        if (noImp > STAG) break;
    }
    memcpy(perm, bestPerm, sizeof(int) * N);
    recompute();
}

// ---- Exact DP for N ≤ 16 ----
void solveExactDP(double lamC, double lamE) {
    int lim = 1 << N;
    vector<double>    dp (lim * N, -INF);
    vector<uint8_t>   par(lim * N, 255);
    vector<long long> sumO(lim, 0);
    for (int mask = 1; mask < lim; mask++) {
        int lb = __builtin_ctz(mask);
        sumO[mask] = sumO[mask ^ (1 << lb)] + O[lb];
    }
    for (int x = 0; x < N; x++) {
        if (winL[x] > 0 || winR[x] < 0) continue;
        if (!radj[x].empty()) continue;
        dp[(1 << x) * N + x] = 0;
        par[(1 << x) * N + x] = 255;
    }
    for (int mask = 1; mask < lim; mask++) {
        int k = __builtin_popcount(mask);
        for (int last = 0; last < N; last++) {
            if (!(mask & (1 << last))) continue;
            double cur = dp[mask * N + last];
            if (cur < -INF / 2) continue;
            for (int j = 0; j < N; j++) {
                if (mask & (1 << j)) continue;
                bool ok = true;
                for (int p : radj[j]) if (!(mask & (1 << p))) { ok = false; break; }
                if (!ok) continue;
                if (k < winL[j] || k > winR[j]) continue;
                double contrib = Smat[last][j]
                               - lamC * (double)pin_[j] * sumO[mask]
                               - lamE * Rmat[last][j];
                double nv = cur + contrib;
                int nm = mask | (1 << j);
                if (nv > dp[nm * N + j]) { dp[nm * N + j] = nv; par[nm * N + j] = (uint8_t)last; }
            }
        }
    }
    int full = lim - 1;
    double bestVal = -INF;
    int bestLast = -1;
    for (int last = 0; last < N; last++) {
        double v = dp[full * N + last];
        if (v > bestVal) { bestVal = v; bestLast = last; }
    }
    if (bestLast >= 0) {
        int mask = full, last = bestLast;
        for (int k = N - 1; k >= 0; k--) {
            perm[k] = last;
            int p = par[mask * N + last];
            mask ^= (1 << last);
            last = p;
        }
    }
}

void solveSmallExact() {
    double estQG = Qsum + 50.0 * (N - 1);
    double lamC = estQG / B;
    double lamE = 0.002 * estQG;
    double bestObj = -INF;
    int bestPerm[MAXN];
    for (int round = 0; round < 3; round++) {
        solveExactDP(lamC, lamE);
        recompute();
        double obj = objective();
        if (obj > bestObj) { bestObj = obj; memcpy(bestPerm, perm, sizeof(int) * N); }
        double actualQG = Qsum + curG;
        lamC = actualQG / B;
        lamE = 0.002 * actualQG;
    }
    if (bestObj > -INF / 2) {
        memcpy(perm, bestPerm, sizeof(int) * N);
        recompute();
        double saTime = min(0.3, TIME_SEARCH * 0.1);
        if (saTime > 0.05) runSA(elapsed() + saTime);
    }
}

// ---- Beam initializer ----
struct BeamState {
    double G, E, sumO_;
    long long cost;
    int parent, jAdded;
    array<uint64_t, 8> placed;
};

void runBeam(double wC, double wE, double timeBud) {
    double beamDeadline = elapsed() + timeBud;
    int W = (N <= 20) ? 50 : (N <= 100) ? 30 : 15;
    if (wbTight > 0) W = min(W, max(8, (int)(wbTight / 20)));

    vector<vector<BeamState>> beams(N + 1);
    BeamState init;
    init.G = init.E = init.sumO_ = 0;
    init.cost = 0; init.parent = -1; init.jAdded = -1;
    init.placed.fill(0);
    beams[0].push_back(init);

    for (int depth = 0; depth < N; depth++) {
        if (beams[depth].empty() || elapsed() > beamDeadline) break;
        vector<BeamState> next;
        next.reserve(beams[depth].size() * 8);

        for (int sIdx = 0; sIdx < (int)beams[depth].size(); sIdx++) {
            const BeamState& s = beams[depth][sIdx];
            int prevLast = (depth > 0) ? s.jAdded : -1;
            for (int j = 0; j < N; j++) {
                if ((s.placed[j >> 6] >> (j & 63)) & 1) continue;
                bool predOk = true;
                for (int p : radj[j]) {
                    if (!((s.placed[p >> 6] >> (p & 63)) & 1)) { predOk = false; break; }
                }
                if (!predOk) continue;
                if (depth < winL[j] || depth > winR[j]) continue;

                BeamState ns;
                ns.G = s.G + (prevLast >= 0 ? Smat[prevLast][j] : 0.0);
                ns.E = s.E + (prevLast >= 0 ? Rmat[prevLast][j] : 0.0);
                ns.sumO_ = s.sumO_ + O[j];
                ns.cost  = s.cost + (long long)pin_[j] * (long long)s.sumO_;
                ns.parent = sIdx;
                ns.jAdded = j;
                ns.placed = s.placed;
                ns.placed[j >> 6] |= 1ULL << (j & 63);
                next.push_back(ns);
            }
        }
        if (next.empty()) break;
        sort(next.begin(), next.end(), [&](const BeamState& a, const BeamState& b) {
            double sa = a.G - wC * (double)a.cost - wE * a.E;
            double sb = b.G - wC * (double)b.cost - wE * b.E;
            return sa > sb;
        });
        if ((int)next.size() > W) next.resize(W);
        beams[depth + 1] = std::move(next);
    }

    if (beams[N].empty()) return;
    double bestObj = -INF;
    int bestIdx = 0;
    for (int i = 0; i < (int)beams[N].size(); i++) {
        double obj = objectiveOf(beams[N][i].G, beams[N][i].E, costBase + beams[N][i].cost);
        if (obj > bestObj) { bestObj = obj; bestIdx = i; }
    }
    int curIdx = bestIdx;
    for (int d = N; d > 0; d--) {
        perm[d - 1] = beams[d][curIdx].jAdded;
        curIdx = beams[d][curIdx].parent;
    }
}

// ---- Output ----
void outputPerm(const int* p) {
    static char out[8192];
    int len = 0;
    for (int k = 0; k < N; k++) {
        if (k > 0) out[len++] = ' ';
        int v = p[k] + 1;
        if (v >= 100) out[len++] = '0' + v / 100;
        if (v >= 10)  out[len++] = '0' + (v / 10) % 10;
        out[len++] = '0' + v % 10;
    }
    out[len++] = '\n';
    fwrite(out, 1, len, stdout);
}

// ---- Main ----
int main() {
    T0 = chrono::steady_clock::now();
    readCfg();
    parseInput();
    computeReach();

    if (!findFeasible()) {
        for (int i = 0; i < N; i++) perm[i] = i;
        fprintf(stderr, "[warn] findFeasible failed — using identity\n");
    }
    recompute();

    if (N <= 16) {
        solveSmallExact();
    } else {
        // Beam initializers with multiple weight vectors
        double estQG = Qsum + 50.0 * (N - 1);
        double lamC = estQG / B;
        double lamE = 0.002 * estQG;
        double beamBudget = min(1.2, TIME_SEARCH * 0.35);

        struct WTriple { double wC, wE, share; };
        WTriple ws[3] = {
            {lamC,     lamE,     0.35},
            {lamC * 3, lamE * 3, 0.35},
            {lamC * 0.3, lamE * 0.3, 0.30},
        };
        int saved[MAXN];
        double bestObj = objective();
        memcpy(saved, perm, sizeof(int) * N);

        for (auto& w : ws) {
            if (elapsed() > TIME_SEARCH * 0.55) break;
            runBeam(w.wC, w.wE, beamBudget * w.share);
            recompute();
            double obj = objective();
            if (obj > bestObj) { bestObj = obj; memcpy(saved, perm, sizeof(int) * N); }
        }
        memcpy(perm, saved, sizeof(int) * N);
        recompute();
    }

    runSA(TIME_SEARCH);
    outputPerm(perm);
    fprintf(stderr, "N=%d elapsed=%.2fs obj=%.4f\n", N, elapsed(), objective());
    return 0;
}
