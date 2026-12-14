// submit_v7.cpp — Codeforces 2291A — Multi-Agent Collaboration Routing (v7)
// v7 = FULL v5/850 core (nothing removed) + instance-aware constraint-restricted search:
//  [A] instance profiling (tight / gain / risk / dense) -> adaptive mix, WB, temperature
//  [B] feasRange(): precedence/window-legal target sampling for insertion & swap moves
//  [C] elite pool (best / maxG / minC) + precedence-aware OX crossover restarts
//  [D] V7CFG env (10 knobs) for the offline tuner
//  plus v6's double-bridge 4-opt, targeted edge-reconnect polish, DAG interval tightening.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;
#pragma GCC optimize("O3")
#pragma GCC optimize("unroll-loops")
// ---------------- fast input ----------------
static char *ibuf; static size_t isize = 0, ipos = 0;
static void readAll(){
    size_t cap = 1 << 20; ibuf = (char*)malloc(cap);
    while(true){
        if(isize == cap){ cap <<= 1; ibuf = (char*)realloc(ibuf, cap); }
        size_t got = fread(ibuf + isize, 1, cap - isize, stdin);
        if(got == 0) break;
        isize += got;
    }
}
static inline double nx(){
    while(ipos < isize && (unsigned char)ibuf[ipos] <= ' ') ipos++;
    if(ipos >= isize) return 0.0;
    {
        size_t q = ipos;
        while(q < isize && ibuf[q] >= '0' && ibuf[q] <= '9') q++;
        if(q > ipos && (q >= isize || (unsigned char)ibuf[q] <= ' ')){
            ll v = 0;
            for(size_t t = ipos; t < q; t++) v = v * 10 + (ibuf[t] - '0');
            ipos = q; return (double)v;
        }
    }
    char *e; double v = strtod(ibuf + ipos, &e); ipos = e - ibuf; return v;
}
// ---------------- problem data ----------------
static int N; static ll L0, B;
static double Qv[512]; static ll Ov[512], Pinv[512], Pou[512];
static double S[512][512], Rr[512][512];
static bool adj[512][512];
static int Lv[512], Rv[512];
static bitset<512> reachB[512], ancB[512];
static int outC[513], inC[513], outL[6000], inL[6000];
static double Qsum, Uc;
static int eu[6000], ev[6000]; static int Medge;
// ---------------- v7 config + profile ----------------
struct Cfg7 {
    double rhoTight=0.55, rhoLoose=0.30;
    int    validSample=1, crossRestart=1;
    double tMul=1.0, dbShare=0.02, gainBoost=1.6, wbTight=400.0, cyclesMul=1.0, rrMul=1.0;
};
static Cfg7 C7;
static bool famTight=false, famGain=false, famRisk=false, famDense=false;
static double riskFracHi=0.0, avgWinFrac=1.0;
static double elGmax=-1e18, elCmin=1e18;
static int elOrdG[512], elOrdC[512]; static bool elHasG=false, elHasC=false;
static int cxChild[512];
static void parseCfg7(){
    const char* e = getenv("V7CFG");
    if(!e || !*e) return;
    double v[10];
    int k = sscanf(e, "%lf %lf %lf %lf %lf %lf %lf %lf %lf %lf",
                   &v[0],&v[1],&v[2],&v[3],&v[4],&v[5],&v[6],&v[7],&v[8],&v[9]);
    if(k>=1)  C7.rhoTight   = max(0.25, min(0.98, v[0]));
    if(k>=2)  C7.rhoLoose   = max(0.05, min(0.60, v[1]));
    if(C7.rhoLoose > C7.rhoTight-0.05) C7.rhoLoose = C7.rhoTight-0.05;
    if(k>=3)  C7.validSample  = (v[2] >= 0.5);
    if(k>=4)  C7.crossRestart = (v[3] >= 0.5);
    if(k>=5)  C7.tMul       = max(0.4, min(2.5, v[4]));
    if(k>=6)  C7.dbShare    = max(0.0, min(0.15, v[5]));
    if(k>=7)  C7.gainBoost  = max(0.5, min(3.5, v[6]));
    if(k>=8)  C7.wbTight    = max(50.0, min(3000.0, v[7]));
    if(k>=9)  C7.cyclesMul  = max(0.4, min(2.5, v[8]));
    if(k>=10) C7.rrMul      = max(0.3, min(4.0, v[9]));
}
// ---------------- state ----------------
static int ordr[512];
static double Gc, Ec; static ll Cc, Wp;
static int bestOrd[512]; static double bestPts = -1e18;
static int fbOrd[512]; static double fbScore = 1e18;
static int objMode = 0;
static int posOf[512];
static int cand_[512][12];
static int KCn = 12;
static double mixRev = 0.10, mixGG = 0.28, mixRI = 0.24, mixSeg = 0.14;
static double mixLNS = 0.0, mixShuf = 0.0, mixDB = 0.02;
static const double WW = 100.0;
static double WB = 100.0;
static double riskRate = 30.0;
static double bestG = 0.0, bestE = 0.0; static ll bestC = 0;
static double maxRv = 0.0;
static int geA[4096], geB[4096]; static int gnEdge = 0;
static double TLS = 5.0;
static double SA_END = 4.15, POLISH_END = 4.72, RESC_END = 4.85;
static int gDoKick = 0, gDoMini = 0, gDoReb = 0, gGreedyOld = 1, gOldPolish = 1, gWBRamp = 0;
static double gForceRR = -1.0;
static double gLastRR = 30.0;
static inline int penI(int i, int p){
    if(p < Lv[i]) return Lv[i] - p;
    if(p > Rv[i]) return p - Rv[i];
    return 0;
}
static chrono::steady_clock::time_point T0c;
static inline double elaps(){ return chrono::duration<double>(chrono::steady_clock::now() - T0c).count(); }
static uint64_t rs = 0x9E3779B97F4A7C15ULL;
static inline uint64_t rnd64(){ rs ^= rs << 13; rs ^= rs >> 7; rs ^= rs << 17; return rs; }
static inline double rnd01(){ return (double)(rnd64() >> 11) * (1.0 / 9007199254740992.0); }
static ll accCnt = 0;
static double accR[8] = {0,0,0,0,0,0,0,0};
static double priRev = -1, priGG, priRI, priSeg, priSw, priLNS, priShuf, priDB;
static ll saCalls = 0;
static void rebuildCands(){
    double gh = (bestG > 1.0 ? bestG : 0.0);
    double rr = 0.002*(Qsum + gh);
    rr *= C7.rrMul;                                   // [v7] tunable candidate bias
    if(gForceRR > 0) rr = gForceRR;
    if(rr < 0.05) rr = 0.05;
    if(rr > 500.0) rr = 500.0;
    riskRate = rr;
    gLastRR = rr;
    static pair<double,int> tmp[512];
    for(int x = 0; x < N; x++){
        for(int y = 0; y < N; y++)
            tmp[y] = make_pair((y == x) ? -1e18
                              : S[x][y] + S[y][x] - rr*(Rr[x][y] + Rr[y][x]), y);
        nth_element(tmp, tmp + KCn, tmp + N, greater<pair<double,int>>());
        for(int k = 0; k < KCn; k++) cand_[x][k] = tmp[k].second;
    }
    static pair<double,int> tmpE[260000];
    int cnt = 0;
    for(int a = 0; a < N; a++)
        for(int b = 0; b < N; b++)
            if(a != b) tmpE[cnt++] = make_pair(S[a][b] - rr*Rr[a][b], a*N + b);
    int K = min(4096, cnt);
    if(K > 0){
        nth_element(tmpE, tmpE + K, tmpE + cnt, greater<pair<double,int>>());
        gnEdge = K;
        for(int k = 0; k < K; k++){ geA[k] = tmpE[k].second / N; geB[k] = tmpE[k].second % N; }
    }
}
static void rebalanceMix(){
    if(priRev < 0) return;
    double base[8] = {priRev, priGG, priRI, priSeg, priSw, priLNS, priShuf, priDB};
    double w[8], s = 0;
    for(int k = 0; k < 8; k++){
        double r = accR[k] * (1.0/1048576.0);
        w[k] = base[k] * sqrt(1.0 + 300.0*r);
        if(w[k] < 0.02 && base[k] >= 0.02) w[k] = 0.02;
        if(w[k] > 0.60) w[k] = 0.60;
        s += w[k];
    }
    mixRev = w[0]/s; mixGG = w[1]/s; mixRI = w[2]/s; mixSeg = w[3]/s;
    mixLNS = w[5]/s; mixShuf = w[6]/s; mixDB = w[7]/s;
    for(int k = 0; k < 8; k++) accR[k] *= 0.3;
    double u = min(1.0, elaps()/TLS);
    if(gWBRamp) WB = 100.0 + 300.0*u*u;
    if(gDoReb && fabs(riskRate - gLastRR) > 0.08*gLastRR) rebuildCands();
}
static inline void bump(int k, double dF){ accR[k] += (dF > 0.0 ? dF : 0.0) + 0.0005; }
static void recompute(){
    Gc = Ec = 0; Cc = 0; Wp = 0;
    ll T = L0;
    for(int k = 0; k < N; k++){
        int a = ordr[k];
        posOf[a] = k;
        if(k){ int p = ordr[k-1]; Gc += S[p][a]; Ec += Rr[p][a]; }
        Cc += Pinv[a]*T + Pou[a]*Ov[a];
        Wp += penI(a, k+1);
        T += Ov[a];
    }
}
static inline void trackBest(){
    if(Wp == 0 && Cc <= B){
        double A = Qsum + Gc;
        double ls = (A > 1e-12 ? log(A) : -1e18) - (double)Cc/(double)B - 0.002*Ec;
        if(ls > bestPts){
            bestPts = ls; memcpy(bestOrd, ordr, sizeof(int)*N);
            bestG = Gc; bestE = Ec; bestC = Cc;
        }
        if(Gc > elGmax){ elGmax = Gc; memcpy(elOrdG, ordr, sizeof(int)*N); elHasG = true; }
        if(Cc < elCmin){ elCmin = Cc; memcpy(elOrdC, ordr, sizeof(int)*N); elHasC = true; }
    }
    {
        if(Wp > 0 || Cc > B){
            double bad = 1e9*(double)Wp + 1e6*(double)max(0LL, Cc - B)/(double)max(1LL, B);
            if(bad < fbScore){ fbScore = bad; memcpy(fbOrd, ordr, sizeof(int)*N); }
        }
    }
    if((++accCnt & ((1<<21)-1)) == 0) recompute();
}
static double lastDG, lastDE; static ll lastDC, lastDW;
static inline double dFtail(){
    ll cexOld = max(0LL, Cc - B), cexNew = max(0LL, Cc + lastDC - B);
    double dF = -(double)lastDC/(double)B
              - WW*(double)lastDW
              - WB*(double)(cexNew - cexOld)/(double)B;
    if(objMode == 0){
        double Aold = Qsum + Gc, Anew = Aold + lastDG;
        double lO = Aold > 1e-12 ? log(Aold) : -34.0;
        double lN = Anew > 1e-12 ? log(Anew) : -34.0;
        dF += (lN - lO) - 0.002*lastDE;
    }
    return dF;
}
// [v7-B] exact feasible insertion interval of agent x (O(deg)):
// insertion of x is precedence-legal iff its target stays inside [lo,hi].
static inline void feasRange(int x, int& lo, int& hi){
    lo = Lv[x] - 1; hi = Rv[x] - 1;
    for(int t = inC[x]; t < inC[x+1]; t++){ int p = posOf[inL[t]] + 1; if(p > lo) lo = p; }
    for(int t = outC[x]; t < outC[x+1]; t++){ int s2 = posOf[outL[t]] - 1; if(s2 < hi) hi = s2; }
    if(lo < 0) lo = 0;
    if(hi > N-1) hi = N-1;
}
static inline bool crossOKright(int x, int i, int j){
    for(int t = outC[x]; t < outC[x+1]; t++)
        if(posOf[outL[t]] > i && posOf[outL[t]] <= j) return false;
    return true;
}
static inline bool crossOKleft(int x, int j, int i){
    for(int t = inC[x]; t < inC[x+1]; t++)
        if(posOf[inL[t]] >= j && posOf[inL[t]] < i) return false;
    return true;
}
static inline double evalMove(int i, int j){
    if(i == j) return 1e18;
    int x = ordr[i];
    ll so = 0, sp = 0, dW = 0;
    double dG = 0, dE = 0;
    if(j > i){
        if(!crossOKright(x, i, j)) return 1e18;
        for(int t = i+1; t <= j; t++){
            int y = ordr[t];
            so += Ov[y]; sp += Pinv[y];
            int p1 = t + 1;
            dW += (p1 <= Lv[y]) - (p1 > Rv[y]);
        }
        dW += penI(x, j+1) - penI(x, i+1);
        lastDC = Pinv[x]*so - Ov[x]*sp;
        int pm = (i > 0) ? ordr[i-1] : -1;
        int y1 = ordr[i+1], yd = ordr[j];
        int z2 = (j+1 < N) ? ordr[j+1] : -1;
        if(pm >= 0){ dG += S[pm][y1] - S[pm][x]; dE += Rr[pm][y1] - Rr[pm][x]; }
        dG += S[yd][x] - S[x][y1]; dE += Rr[yd][x] - Rr[x][y1];
        if(z2 >= 0){ dG += S[x][z2] - S[yd][z2]; dE += Rr[x][z2] - Rr[yd][z2]; }
    } else {
        if(!crossOKleft(x, j, i)) return 1e18;
        for(int t = j; t < i; t++){
            int y = ordr[t];
            so += Ov[y]; sp += Pinv[y];
            int p1 = t + 1;
            dW += (p1 >= Rv[y]) - (p1 < Lv[y]);
        }
        dW += penI(x, j+1) - penI(x, i+1);
        lastDC = Ov[x]*sp - Pinv[x]*so;
        int yl = ordr[j], ym = ordr[i-1];
        int py = (j > 0) ? ordr[j-1] : -1;
        int zn = (i+1 < N) ? ordr[i+1] : -1;
        if(py >= 0){ dG += S[py][x] - S[py][yl]; dE += Rr[py][x] - Rr[py][yl]; }
        dG += S[x][yl] - S[ym][x]; dE += Rr[x][yl] - Rr[ym][x];
        if(zn >= 0){ dG += S[ym][zn] - S[x][zn]; dE += Rr[ym][zn] - Rr[x][zn]; }
    }
    lastDG = dG; lastDE = dE; lastDW = dW;
    return dFtail();
}
static inline double evalSwap(int a, int b){
    int i = min(a,b), j = max(a,b);
    if(j - i < 2) return evalMove(i, j);
    int x = ordr[i], y = ordr[j];
    if(adj[x][y] || adj[y][x]) return 1e18;
    for(int t = outC[x]; t < outC[x+1]; t++)
        if(posOf[outL[t]] > i && posOf[outL[t]] < j) return 1e18;
    for(int t = inC[y]; t < inC[y+1]; t++)
        if(posOf[inL[t]] > i && posOf[inL[t]] < j) return 1e18;
    ll so = 0, sp = 0;
    double dG = 0, dE = 0;
    for(int t = i+1; t < j; t++){ int z = ordr[t]; so += Ov[z]; sp += Pinv[z]; }
    ll dW = penI(x, j+1) - penI(x, i+1) + penI(y, i+1) - penI(y, j+1);
    lastDC = Pinv[x]*so + Ov[y]*sp + Ov[y]*Pinv[x]
           - Ov[x]*sp - Pinv[y]*so - Ov[x]*Pinv[y];
    int pm = (i > 0) ? ordr[i-1] : -1;
    int y1 = ordr[i+1], ym = ordr[j-1];
    int zn = (j+1 < N) ? ordr[j+1] : -1;
    if(pm >= 0){ dG += S[pm][y] - S[pm][x]; dE += Rr[pm][y] - Rr[pm][x]; }
    dG += S[y][y1] + S[ym][x] - S[x][y1] - S[ym][y];
    dE += Rr[y][y1] + Rr[ym][x] - Rr[x][y1] - Rr[ym][y];
    if(zn >= 0){ dG += S[x][zn] - S[y][zn]; dE += Rr[x][zn] - Rr[y][zn]; }
    lastDG = dG; lastDE = dE; lastDW = dW;
    return dFtail();
}
static inline double evalRev(int i, int j){
    if(j - i < 1 || j >= N) return 1e18;
    ll dC = 0, dW = 0; double dG = 0, dE = 0;
    for(int p = i; p <= j; p++){
        int a = ordr[p];
        for(int q = p+1; q <= j; q++){
            int b = ordr[q];
            if(adj[a][b]) return 1e18;
            dC += Ov[b]*Pinv[a] - Ov[a]*Pinv[b];
        }
        int np = i + j - p;
        dW += penI(a, np+1) - penI(a, p+1);
        if(p < j){ int b = ordr[p+1]; dG += S[b][a] - S[a][b]; dE += Rr[b][a] - Rr[a][b]; }
    }
    if(i > 0){ int pm = ordr[i-1]; dG += S[pm][ordr[j]] - S[pm][ordr[i]]; dE += Rr[pm][ordr[j]] - Rr[pm][ordr[i]]; }
    if(j < N-1){ int zn = ordr[j+1]; dG += S[ordr[i]][zn] - S[ordr[j]][zn]; dE += Rr[ordr[i]][zn] - Rr[ordr[j]][zn]; }
    lastDG = dG; lastDE = dE; lastDC = dC; lastDW = dW;
    return dFtail();
}
static inline void applyRev(int i, int j){
    for(int p = i, q = j; p < q; p++, q--){ int t = ordr[p]; ordr[p] = ordr[q]; ordr[q] = t; }
    for(int p = i; p <= j; p++) posOf[ordr[p]] = p;
    Gc += lastDG; Ec += lastDE; Cc += lastDC; Wp += lastDW;
    trackBest();
}
static inline bool crossOKrightSeg(int i, int m, int j){
    int lo = i + m, hi2 = j + m - 1;
    for(int t = i; t < i + m; t++){
        int x = ordr[t];
        for(int e = outC[x]; e < outC[x+1]; e++)
            if(posOf[outL[e]] >= lo && posOf[outL[e]] <= hi2) return false;
    }
    return true;
}
static inline bool crossOKleftSeg(int i, int m, int j){
    int lo = j, hi2 = i - 1;
    for(int t = i; t < i + m; t++){
        int x = ordr[t];
        for(int e = inC[x]; e < inC[x+1]; e++)
            if(posOf[inL[e]] >= lo && posOf[inL[e]] <= hi2) return false;
    }
    return true;
}
static int segBuf[8];
static inline double evalSeg(int i, int m, int j){
    int hi = i + m - 1;
    if(m < 2 || m > 6 || i < 0 || hi >= N) return 1e18;
    if(j < 0 || j + m - 1 >= N || j == i) return 1e18;
    if(j > i && j <= hi) return 1e18;
    int b1 = ordr[i], bm = ordr[hi];
    ll SO = 0, SP = 0;
    for(int t = i; t <= hi; t++){ SO += Ov[ordr[t]]; SP += Pinv[ordr[t]]; }
    ll dC; double dG = 0, dE = 0; ll dW = 0;
    if(j > i){
        if(!crossOKrightSeg(i, m, j)) return 1e18;
        ll SOc = 0, SPc = 0;
        for(int t = i + m; t <= j + m - 1; t++){
            int c = ordr[t];
            SOc += Ov[c]; SPc += Pinv[c];
            dW += penI(c, t - m + 1) - penI(c, t + 1);
        }
        dC = SP*SOc - SO*SPc;
        int am = (i > 0) ? ordr[i-1] : -1;
        int c1 = ordr[i+m], cl = ordr[j+m-1];
        int dp = (j + m < N) ? ordr[j+m] : -1;
        if(am >= 0){ dG += S[am][c1] - S[am][b1]; dE += Rr[am][c1] - Rr[am][b1]; }
        dG += S[cl][b1] - S[bm][c1]; dE += Rr[cl][b1] - Rr[bm][c1];
        if(dp >= 0){ dG += S[bm][dp] - S[cl][dp]; dE += Rr[bm][dp] - Rr[cl][dp]; }
    } else {
        if(!crossOKleftSeg(i, m, j)) return 1e18;
        ll SOc = 0, SPc = 0;
        for(int t = j; t < i; t++){
            int c = ordr[t];
            SOc += Ov[c]; SPc += Pinv[c];
            dW += penI(c, t + m + 1) - penI(c, t + 1);
        }
        dC = SO*SPc - SP*SOc;
        int py = (j > 0) ? ordr[j-1] : -1;
        int yl = ordr[j], cl2 = ordr[i-1];
        int dp = (hi + 1 < N) ? ordr[hi+1] : -1;
        if(py >= 0){ dG += S[py][b1] - S[py][yl]; dE += Rr[py][b1] - Rr[py][yl]; }
        dG += S[bm][yl] - S[cl2][b1]; dE += Rr[bm][yl] - Rr[cl2][b1];
        if(dp >= 0){ dG += S[cl2][dp] - S[bm][dp]; dE += Rr[cl2][dp] - Rr[bm][dp]; }
    }
    for(int t = i; t <= hi; t++){
        int a = ordr[t];
        dW += penI(a, t - i + j + 1) - penI(a, t + 1);
    }
    lastDG = dG; lastDE = dE; lastDC = dC; lastDW = dW;
    return dFtail();
}
static inline void applySeg(int i, int m, int j){
    for(int t = 0; t < m; t++) segBuf[t] = ordr[i + t];
    if(j > i){
        for(int t = i + m; t <= j + m - 1; t++) ordr[t - m] = ordr[t];
    } else {
        for(int t = i - 1; t >= j; t--) ordr[t + m] = ordr[t];
    }
    for(int t = 0; t < m; t++) ordr[j + t] = segBuf[t];
    {
        int lo = (j < i) ? j : i, hi2 = (j > i) ? j + m - 1 : i + m - 1;
        for(int t = lo; t <= hi2; t++) posOf[ordr[t]] = t;
    }
    Gc += lastDG; Ec += lastDE; Cc += lastDC; Wp += lastDW;
    trackBest();
}
static inline void applyFromEval(int i, int j, bool isSwap){
    int x = ordr[i], y = ordr[j];
    if(!isSwap){
        if(j > i){
            for(int t = i; t < j; t++){ int w = ordr[t+1]; ordr[t] = w; }
        } else {
            for(int t = i; t > j; t--){ int w = ordr[t-1]; ordr[t] = w; }
        }
        ordr[j] = x;
    } else {
        ordr[i] = y; ordr[j] = x;
    }
    {
        int lo = min(i, j), hi = max(i, j);
        for(int t = lo; t <= hi; t++) posOf[ordr[t]] = t;
    }
    Gc += lastDG; Ec += lastDE; Cc += lastDC; Wp += lastDW;
    trackBest();
}
// double-bridge: A B C D -> A C B D (only B/C relative order flips)
static int dbB[512];
static inline double evalDB(int p1, int p2, int p3){
    if(p1 < 0 || p2 <= p1 || p3 <= p2 || p3 > N) return 1e18;
    int lenB = p2 - p1;
    for(int t = p1; t < p2; t++){
        int u = ordr[t];
        for(int e = outC[u]; e < outC[u+1]; e++){
            int pv = posOf[outL[e]];
            if(pv >= p2 && pv < p3) return 1e18;
        }
    }
    ll SOB = 0, SPB = 0, SOC = 0, SPC = 0, dW = 0;
    for(int t = p1; t < p2; t++){
        int u = ordr[t];
        SOB += Ov[u]; SPB += Pinv[u];
        dW += penI(u, t + (p3 - p2) + 1) - penI(u, t + 1);
    }
    for(int t = p2; t < p3; t++){
        int u = ordr[t];
        SOC += Ov[u]; SPC += Pinv[u];
        dW += penI(u, t - lenB + 1) - penI(u, t + 1);
    }
    ll dC = SOC*SPB - SOB*SPC;
    double dG = 0, dE = 0;
    int al = (p1 > 0) ? ordr[p1-1] : -1;
    int bf = ordr[p1], bl = ordr[p2-1];
    int cf = ordr[p2], cl = ordr[p3-1];
    int df = (p3 < N) ? ordr[p3] : -1;
    if(al >= 0){ dG += S[al][cf] - S[al][bf]; dE += Rr[al][cf] - Rr[al][bf]; }
    dG += S[cl][bf] - S[bl][cf]; dE += Rr[cl][bf] - Rr[bl][cf];
    if(df >= 0){ dG += S[bl][df] - S[cl][df]; dE += Rr[bl][df] - Rr[cl][df]; }
    lastDG = dG; lastDE = dE; lastDC = dC; lastDW = dW;
    return dFtail();
}
static inline void applyDB(int p1, int p2, int p3){
    int lenB = p2 - p1;
    for(int t = p1; t < p2; t++) dbB[t - p1] = ordr[t];
    for(int t = p2; t < p3; t++) ordr[t - lenB] = ordr[t];
    for(int t = 0; t < lenB; t++) ordr[p3 - lenB + t] = dbB[t];
    for(int t = p1; t < p3; t++) posOf[ordr[t]] = t;
    Gc += lastDG; Ec += lastDE; Cc += lastDC; Wp += lastDW;
    trackBest();
}
// ---------------- LNS ruin & recreate (macro move; off by default) ----------
static int snapOrd[512], snapPos[512];
static double snapG, snapE; static ll snapC, snapW;
static bool isRem[512];
static int remAg[64], holesL[64], indR[64], topoR[64];
static int wslot[512];
static ll prefO[513], prefP[513];
static inline void lnsSnap(){
    memcpy(snapOrd, ordr, sizeof(int)*N);
    memcpy(snapPos, posOf, sizeof(int)*N);
    snapG = Gc; snapE = Ec; snapC = Cc; snapW = Wp;
}
static inline void lnsRestore(){
    memcpy(ordr, snapOrd, sizeof(int)*N);
    memcpy(posOf, snapPos, sizeof(int)*N);
    Gc = snapG; Ec = snapE; Cc = snapC; Wp = snapW;
}
static bool lnsMove(double T){
    if(N < 4) return false;
    int k;
    double u = rnd01();
    if(u < 0.60) k = 4 + (int)(rnd64() % 5);
    else if(u < 0.90) k = 9 + (int)(rnd64() % 6);
    else k = 15 + (int)(rnd64() % 10);
    if(k > N-2) k = N-2;
    if(k < 2) return false;
    lnsSnap();
    memset(isRem, 0, sizeof(bool)*N);
    int nRem = 0;
    int mode = (int)(rnd64() % 100);
    if(mode < 45){
        int guard = 0;
        while(nRem < k && guard++ < 800){
            int y = ordr[(int)(rnd64() % (unsigned)N)];
            if(!isRem[y]){ isRem[y] = true; remAg[nRem++] = y; }
        }
    } else if(mode < 75){
        int st = (int)(rnd64() % (unsigned)(N - k + 1));
        for(int t = 0; t < k; t++){ remAg[nRem++] = ordr[st+t]; isRem[ordr[st+t]] = true; }
    } else {
        int seed = (int)(rnd64() % (unsigned)N);
        remAg[nRem++] = seed; isRem[seed] = true;
        while(nRem < k){
            int best = -1; double bv = -1e18;
            for(int y = 0; y < N; y++){
                if(isRem[y]) continue;
                double v = S[seed][y] + S[y][seed] - riskRate*(Rr[seed][y] + Rr[y][seed]);
                if(v > bv){ bv = v; best = y; }
            }
            if(best < 0) break;
            remAg[nRem++] = best; isRem[best] = true;
            seed = best;
        }
    }
    if(nRem < 2){ lnsRestore(); return false; }
    for(int t = 0; t < nRem; t++) wslot[remAg[t]] = t;
    for(int t = nRem - 1; t > 0; t--)
        { int e2 = (int)(rnd64() % (unsigned)(t+1)); int a2 = remAg[t]; remAg[t] = remAg[e2]; remAg[e2] = a2; wslot[remAg[t]] = t; wslot[remAg[e2]] = e2; }
    for(int t = 0; t < N; t++) if(isRem[ordr[t]]) ordr[t] = -1;
    int nH = 0;
    for(int t = 0; t < N; t++) if(ordr[t] == -1) holesL[nH++] = t;
    for(int t = 0; t < nRem; t++) posOf[remAg[t]] = -1;
    for(int t = 0; t < nRem; t++){
        int a = remAg[t]; int d = 0;
        for(int e = outC[a]; e < outC[a+1]; e++) if(isRem[outL[e]]) d++;
        indR[t] = d;
    }
    int head = 0, tail = 0, done = 0;
    for(int t = 0; t < nRem; t++) if(indR[t] == 0) topoR[tail++] = t;
    while(head < tail){
        int t = topoR[head++]; done++;
        int a = remAg[t];
        for(int e = outC[a]; e < outC[a+1]; e++){
            int b = outL[e];
            if(isRem[b] && posOf[b] < 0 && --indR[wslot[b]] == 0) topoR[tail++] = wslot[b];
        }
    }
    if(done < nRem){ lnsRestore(); return false; }
    prefO[0] = prefP[0] = 0;
    for(int t = 0; t < N; t++){
        int a = ordr[t];
        prefO[t+1] = prefO[t] + (a >= 0 ? Ov[a] : 0);
        prefP[t+1] = prefP[t] + (a >= 0 ? Pinv[a] : 0);
    }
    bool okAll = true;
    for(int tt = 0; tt < nRem && okAll; tt++){
        int x = remAg[topoR[tt]];
        double bKey = 1e18; int bH = -1;
        for(int hh = 0; hh < nH; hh++){
            int h = holesL[hh];
            if(h < 0) continue;
            int p1 = h + 1;
            if(p1 < Lv[x] || p1 > Rv[x]) continue;
            bool okp = true;
            for(int e = inC[x]; e < inC[x+1] && okp; e++){
                int p = inL[e];
                if(posOf[p] < 0) continue;
                if(posOf[p] >= h) okp = false;
            }
            for(int e = outC[x]; e < outC[x+1] && okp; e++){
                int s2 = outL[e];
                if(posOf[s2] < 0) continue;
                if(posOf[s2] <= h) okp = false;
            }
            if(!okp) continue;
            int l = -1, r = -1;
            for(int t2 = h-1, st2 = 0; t2 >= 0 && st2 < 6; t2--, st2++)
                if(ordr[t2] >= 0){ l = ordr[t2]; break; }
            for(int t2 = h+1, st2 = 0; t2 < N && st2 < 6; t2++, st2++)
                if(ordr[t2] >= 0){ r = ordr[t2]; break; }
            double gnew = 0, gdel = 0, enew = 0, edel = 0;
            if(l >= 0){ gnew += S[l][x]; enew += Rr[l][x]; }
            if(r >= 0){ gnew += S[x][r]; enew += Rr[x][r]; }
            if(l >= 0 && r >= 0){ gdel = S[l][r]; edel = Rr[l][r]; }
            double gainPart = (gnew - gdel)/(Qsum + Gc + 1.0) - 0.002*(enew - edel);
            ll dC = Pinv[x]*prefO[h] + Ov[x]*(prefP[N] - prefP[h+1]);
            double key = -gainPart + (double)dC/(double)B;
            if(key < bKey){ bKey = key; bH = hh; }
        }
        if(bH < 0){ okAll = false; break; }
        int h = holesL[bH];
        ordr[h] = x; posOf[x] = h;
        holesL[bH] = -2;
        for(int t2 = h+1; t2 <= N; t2++){ prefO[t2] += Ov[x]; prefP[t2] += Pinv[x]; }
    }
    if(!okAll){ lnsRestore(); return false; }
    recompute();
    double Aold = Qsum + snapG, Anew = Qsum + Gc;
    double lO = Aold > 1e-12 ? log(Aold) : -34.0;
    double lN = Anew > 1e-12 ? log(Anew) : -34.0;
    ll cexO = max(0LL, snapC - B), cexN = max(0LL, Cc - B);
    double dF = -(double)(Cc - snapC)/(double)B
              - WW*(double)(Wp - snapW)
              - WB*(double)(cexN - cexO)/(double)B;
    if(objMode == 0) dF += (lN - lO) - 0.002*(Ec - snapE);
    bool acc = (T > 0.0) ? (dF >= 0.0 || rnd01() < exp(dF/T)) : (dF > 1e-9);
    if(acc){ bump(5, dF); trackBest(); return true; }
    lnsRestore();
    return false;
}
// ---------------- targeted edge reconnection polish ----------------
static bool passEdgeReconnect(){
    if(gnEdge <= 0) return false;
    bool any = false;
    int K = min(gnEdge, 2048);
    for(int e = 0; e < K; e++){
        if((e & 255) == 0 && elaps() > POLISH_END) break;
        int a = geA[e], b = geB[e];
        int pa = posOf[a], pb = posOf[b];
        if(pa + 1 == pb) continue;
        int j1 = (pa < pb) ? pb - 1 : pb;
        if(j1 != pa){
            double dF = evalMove(pa, j1);
            if(dF < 1e17 && dF > 1e-9){ applyFromEval(pa, j1, false); any = true; continue; }
        }
        int j2 = (pa < pb) ? pa + 1 : pa;
        if(j2 != pb){
            double dF = evalMove(pb, j2);
            if(dF < 1e17 && dF > 1e-9){ applyFromEval(pb, j2, false); any = true; }
        }
    }
    return any;
}
// ---------------- best-improvement VND passes ----------------
static bool passBestReloc(){
    bool any = false;
    for(int i = 0; i < N; i++){
        int x = ordr[i];
        int lo0 = Lv[x]-1, hi0 = Rv[x]-1;
        for(int e = inC[x]; e < inC[x+1]; e++){ int p = posOf[inL[e]]; if(p+1 > lo0) lo0 = p+1; }
        for(int e = outC[x]; e < outC[x+1]; e++){ int p = posOf[outL[e]]; if(p-1 < hi0) hi0 = p-1; }
        if(lo0 < 0) lo0 = 0;
        if(hi0 > N-1) hi0 = N-1;
        double bD = 1e-9; int bJ = -1;
        double bDG = 0, bDE = 0; ll bDC = 0, bDW = 0;
        {
            ll SL = 0, SP = 0; bool bad = false;
            for(int j = i+1; j <= hi0; j++){
                int y = ordr[j];
                SL += Ov[y]; SP += Pinv[y];
                if(Lv[y] == j+1) bad = true;
                if(bad) continue;
                bool okp = true;
                for(int e = outC[x]; e < outC[x+1]; e++)
                    if(posOf[outL[e]] > i && posOf[outL[e]] <= j){ okp = false; break; }
                if(!okp || penI(x, j+1) > 0) continue;
                lastDC = Pinv[x]*SL - Ov[x]*SP;
                lastDW = penI(x, j+1) - penI(x, i+1);
                int pm = (i > 0) ? ordr[i-1] : -1;
                int y1 = ordr[i+1], yd = ordr[j];
                int z2 = (j+1 < N) ? ordr[j+1] : -1;
                double dG = 0, dE = 0;
                if(pm >= 0){ dG += S[pm][y1] - S[pm][x]; dE += Rr[pm][y1] - Rr[pm][x]; }
                dG += S[yd][x] - S[x][y1]; dE += Rr[yd][x] - Rr[x][y1];
                if(z2 >= 0){ dG += S[x][z2] - S[yd][z2]; dE += Rr[x][z2] - Rr[yd][z2]; }
                lastDG = dG; lastDE = dE;
                double dF = dFtail();
                if(dF > bD){ bD = dF; bJ = j; bDG = dG; bDE = dE; bDC = lastDC; bDW = lastDW; }
            }
        }
        {
            ll SL = 0, SP = 0; bool bad = false;
            for(int j = i-1; j >= lo0; j--){
                int y = ordr[j];
                SL += Ov[y]; SP += Pinv[y];
                if(Rv[y] == j+1) bad = true;
                if(bad) continue;
                bool okp = true;
                for(int e = inC[x]; e < inC[x+1]; e++)
                    if(posOf[inL[e]] >= j && posOf[inL[e]] < i){ okp = false; break; }
                if(!okp || penI(x, j+1) > 0) continue;
                lastDC = Ov[x]*SP - Pinv[x]*SL;
                lastDW = penI(x, j+1) - penI(x, i+1);
                int yl = ordr[j], ym = ordr[i-1];
                int py = (j > 0) ? ordr[j-1] : -1;
                int zn = (i+1 < N) ? ordr[i+1] : -1;
                double dG = 0, dE = 0;
                if(py >= 0){ dG += S[py][x] - S[py][yl]; dE += Rr[py][x] - Rr[py][yl]; }
                dG += S[x][yl] - S[ym][x]; dE += Rr[x][yl] - Rr[ym][x];
                if(zn >= 0){ dG += S[ym][zn] - S[x][zn]; dE += Rr[ym][zn] - Rr[x][zn]; }
                lastDG = dG; lastDE = dE;
                double dF = dFtail();
                if(dF > bD){ bD = dF; bJ = j; bDG = dG; bDE = dE; bDC = lastDC; bDW = lastDW; }
            }
        }
        if(bJ >= 0){
            lastDG = bDG; lastDE = bDE; lastDC = bDC; lastDW = bDW;
            applyFromEval(i, bJ, false);
            any = true;
        }
    }
    return any;
}
static bool passBestSwap(){
    bool any = false;
    for(int i = 0; i < N-1; i++){
        int x = ordr[i];
        ll SO = 0, SP = 0;
        int cntSX = 0;
        double bD = 1e-9; int bJ = -1;
        double bDG = 0, bDE = 0; ll bDC = 0, bDW = 0;
        for(int j = i+2; j < N; j++){
            int w2 = ordr[j-1];
            SO += Ov[w2]; SP += Pinv[w2];
            if(adj[x][w2]) cntSX++;
            int y = ordr[j];
            if(adj[x][y] || adj[y][x] || cntSX > 0) continue;
            bool okp = true;
            for(int e = inC[y]; e < inC[y+1]; e++){
                int p = posOf[inL[e]];
                if(p > i && p < j){ okp = false; break; }
            }
            if(!okp || penI(x, j+1) > 0 || penI(y, i+1) > 0) continue;
            lastDC = Pinv[x]*SO + Ov[y]*SP + Ov[y]*Pinv[x]
                   - Ov[x]*SP - Pinv[y]*SO - Ov[x]*Pinv[y];
            lastDW = penI(x, j+1) - penI(x, i+1) + penI(y, i+1) - penI(y, j+1);
            int pm = (i > 0) ? ordr[i-1] : -1;
            int y1 = ordr[i+1], ym = ordr[j-1];
            int zn = (j+1 < N) ? ordr[j+1] : -1;
            double dG = 0, dE = 0;
            if(pm >= 0){ dG += S[pm][y] - S[pm][x]; dE += Rr[pm][y] - Rr[pm][x]; }
            dG += S[y][y1] + S[ym][x] - S[x][y1] - S[ym][y];
            dE += Rr[y][y1] + Rr[ym][x] - Rr[x][y1] - Rr[ym][y];
            if(zn >= 0){ dG += S[x][zn] - S[y][zn]; dE += Rr[x][zn] - Rr[y][zn]; }
            lastDG = dG; lastDE = dE;
            double dF = dFtail();
            if(dF > bD){ bD = dF; bJ = j; bDG = dG; bDE = dE; bDC = lastDC; bDW = lastDW; }
        }
        if(bJ >= 0){
            lastDG = bDG; lastDE = bDE; lastDC = bDC; lastDW = bDW;
            applyFromEval(i, bJ, true);
            any = true;
        }
    }
    return any;
}
// ---------------- SA engine (8 move types, valid-range sampling) ----------
static inline bool saMove(double T){
    if((++saCalls & ((1<<20)-1)) == 0) rebalanceMix();
    double mv = rnd01();
    int i, j; double dF; int mt;
    const double t4 = mixRev + mixGG + mixRI + mixSeg;
    const double t5 = t4 + mixLNS;
    const double t6 = t5 + mixShuf;
    const double t7 = t6 + mixDB;
    if(mv < mixRev){                                // 2-opt reversal
        mt = 0;
        i = (int)(rnd64() % (unsigned)N);
        int len = 2 + (int)(-log(1.0 - rnd01()) * 2.2);
        int capR = (N <= 120) ? 10 : 16;
        if(len > capR) len = capR;
        j = i + len - 1;
        if(j >= N) return false;
        dF = evalRev(i, j);
        if(dF >= 1e17) return false;
        bool acc = (T > 0.0) ? (dF >= 0.0 || rnd01() < exp(dF/T)) : (dF > 1e-9);
        if(acc){ bump(0, dF); applyRev(i, j); return true; }
        return false;
    }
    if(mv < mixRev + mixGG){                        // gain-guided insertion
        mt = 1;
        if(gnEdge > 0 && (rnd64() & 1)){
            int e = (int)(rnd64() % (unsigned)gnEdge);
            int pa = posOf[geA[e]], pb = posOf[geB[e]];
            if(rnd64() & 1){ i = pa; j = pb; }
            else           { i = pb; j = pa + 1; }
        } else {
            int x = (int)(rnd64() % (unsigned)N);
            int y = cand_[x][rnd64() % (unsigned)KCn];
            j = (rnd64() & 1) ? posOf[y] : posOf[y] + 1;
            i = posOf[x];
        }
    } else if(mv < mixRev + mixGG + mixRI){         // random insertion [v7-B]
        mt = 2;
        i = (int)(rnd64() % (unsigned)N);
        {
            int x = ordr[i];
            int lo = 0, hi = N - 1;
            if(C7.validSample) feasRange(x, lo, hi);
            if(hi - lo < 1) return false;
            double u2 = rnd01();
            if(C7.validSample && u2 < 0.62){
                j = lo + (int)(rnd64() % (unsigned)(hi - lo + 1));
                if(j == i){
                    j = (i >= hi) ? lo : (i + 1);
                    if(j > hi) j = lo;
                    if(j == i) return false;
                }
            } else {
                int d;
                if(rnd01() < 0.08) d = 1 + (int)(rnd64() % (unsigned)(N-1));
                else { double uu = rnd01(); d = 1 + (int)(-log(1.0 - uu) * 3.0); if(d > N-1) d = N-1; }
                j = (rnd64() & 1) ? i + d : i - d;
                if(j < lo) j = lo;
                if(j > hi) j = hi;
                if(j == i) return false;
            }
        }
    } else if(mv < t4){                             // or-opt segment move
        mt = 3;
        i = (int)(rnd64() % (unsigned)N);
        int m = (rnd01() < 0.7) ? 2 : 3;
        int d;
        if(rnd01() < 0.06) d = 1 + (int)(rnd64() % (unsigned)(N-1));
        else { double uu = rnd01(); d = 1 + (int)(-log(1.0 - uu) * 3.0); if(d > N-1) d = N-1; }
        if(d < m) d = m;
        j = (rnd64() & 1) ? i + d : i - d;
        dF = evalSeg(i, m, j);
        if(dF >= 1e17) return false;
        bool acc = (T > 0.0) ? (dF >= 0.0 || rnd01() < exp(dF/T)) : (dF > 1e-9);
        if(acc){ bump(3, dF); applySeg(i, m, j); return true; }
        return false;
    } else if(mv < t5){                             // LNS
        if(lnsMove(T)) return true;
        return false;
    } else if(mv < t7){                             // double-bridge 4-opt
        if(N < 6) return false;
        int p1 = (int)(rnd64() % (unsigned)N);
        int lenB, lenC;
        if(rnd01() < 0.75){ lenB = 1 + (int)(rnd64() % 6);  lenC = 1 + (int)(rnd64() % 6); }
        else              { lenB = 1 + (int)(rnd64() % 20); lenC = 1 + (int)(rnd64() % 20); }
        int p2 = p1 + lenB, p3 = p2 + lenC;
        if(p3 > N) return false;
        dF = evalDB(p1, p2, p3);
        if(dF >= 1e17) return false;
        bool acc = (T > 0.0) ? (dF >= 0.0 || rnd01() < exp(dF/T)) : (dF > 1e-9);
        if(acc){ bump(7, dF); applyDB(p1, p2, p3); return true; }
        return false;
    } else {                                        // swap [v7-B]
        mt = 4;
        i = (int)(rnd64() % (unsigned)N);
        int x = ordr[i];
        int slo = 0, shi = N - 1;
        if(C7.validSample) feasRange(x, slo, shi);
        j = -1;
        for(int tries = 0; tries < 3; tries++){
            int jj;
            if(C7.validSample && shi - slo >= 1){
                jj = slo + (int)(rnd64() % (unsigned)(shi - slo + 1));
            } else {
                double u3 = rnd01();
                int d = (u3 < 0.05) ? 1 + (int)(rnd64() % (unsigned)(N-1))
                                    : 2 + (int)(-log(1.0 - u3) * 4.0);
                if(d > N-1) d = N-1;
                jj = (rnd64() & 1) ? i + d : i - d;
            }
            if(jj < 0 || jj >= N || jj == i) continue;
            if(C7.validSample){
                int y = ordr[jj];
                int ylo, yhi;
                feasRange(y, ylo, yhi);
                if(i < ylo || i > yhi) continue;
            }
            j = jj; break;
        }
        if(j < 0) return false;
        dF = evalSwap(i, j);
        if(dF >= 1e17) return false;
        bool acc = (T > 0.0) ? (dF >= 0.0 || rnd01() < exp(dF/T)) : (dF > 1e-9);
        if(acc){ bump(4, dF); applyFromEval(i, j, true); return true; }
        return false;
    }
    // shared insertion tail (GG / RI): clamp target into x's feasible interval
    if(j < 0 || j >= N || j == i) return false;
    if(C7.validSample){
        int xx = ordr[i];
        int lo, hi;
        feasRange(xx, lo, hi);
        if(lo > hi) return false;
        if(j < lo) j = lo;
        else if(j > hi) j = hi;
        if(j == i) return false;
    }
    dF = evalMove(i, j);
    if(dF >= 1e17) return false;
    bool acc = (T > 0.0) ? (dF >= 0.0 || rnd01() < exp(dF/T)) : (dF > 1e-9);
    if(acc){ bump(mt, dF); applyFromEval(i, j, false); return true; }
    return false;
}
// ---------------- greedy constructors ----------------
static int ind0[512];
static bool greedy(int mode, int *out){
    static int ind[512]; static bool done[512];
    memcpy(ind, ind0, sizeof(int)*N);
    memset(done, 0, sizeof(bool)*N);
    ll Oplaced = 0, Prest = 0;
    for(int i = 0; i < N; i++) Prest += Pinv[i];
    int lastPlaced = -1;
    double Gcur = 0;
    for(int k = 1; k <= N; k++){
        int best = -1; double bestKey1 = 1e18; int bestKey2 = 0;
        for(int pass = 0; pass < 3 && best < 0; pass++){
            for(int i = 0; i < N; i++){
                if(done[i] || ind[i] != 0) continue;
                if(pass == 0 && Rv[i] > k) continue;
                if(pass == 1 && Lv[i] > k) continue;
                double key1; int key2 = Rv[i];
                if(mode == 0){ key1 = Rv[i]; key2 = i; }
                else if(mode == 1){ key1 = (double)Ov[i]/(double)Pinv[i]; }
                else if(mode == 2){
                    key1 = (double)Pinv[i]*(double)(L0 + Oplaced)
                         + (double)Ov[i]*(double)(Prest - Pinv[i]);
                    key2 = Rv[i];
                }
                else {
                    if(gGreedyOld){
                        key1 = (lastPlaced >= 0)
                             ? -(S[lastPlaced][i] - 50.0*Rr[lastPlaced][i]) : 0.0;
                        key2 = Rv[i];
                    } else {
                        double g = (lastPlaced >= 0) ? S[lastPlaced][i] : 0.0;
                        double e = (lastPlaced >= 0) ? Rr[lastPlaced][i] : 0.0;
                        double val = g/(Qsum + Gcur + 1.0) - 0.002*e
                                   - ((double)Pinv[i]*(double)(L0 + Oplaced)
                                      + (double)Ov[i]*(double)(Prest - Pinv[i]))/(double)B;
                        key1 = -val;
                        key2 = Rv[i];
                    }
                }
                if(key1 < bestKey1 - 1e-12 || (fabs(key1-bestKey1) < 1e-12 && key2 < bestKey2)){
                    bestKey1 = key1; bestKey2 = key2; best = i;
                }
            }
        }
        if(best < 0) return false;
        done[best] = true; out[k-1] = best;
        if(lastPlaced >= 0) Gcur += S[lastPlaced][best];
        for(int v = 0; v < N; v++) if(adj[best][v]) ind[v]--;
        Oplaced += Ov[best]; Prest -= Pinv[best]; lastPlaced = best;
    }
    return true;
}
static bool greedyChain(int s, int *out){
    static int ind[512]; static bool done[512];
    memcpy(ind, ind0, sizeof(int)*N);
    memset(done, 0, sizeof(bool)*N);
    if(done[s] || ind[s] != 0 || Lv[s] > 1) return false;
    int lastPlaced = -1;
    ll Oplaced = 0, Prest = 0;
    for(int i = 0; i < N; i++) Prest += Pinv[i];
    double Gcur = 0;
    for(int k = 1; k <= N; k++){
        int best = -1; double bestKey1 = 1e18; int bestKey2 = 0;
        if(k == 1){ best = s; }
        else {
            for(int pass = 0; pass < 3 && best < 0; pass++){
                for(int i = 0; i < N; i++){
                    if(done[i] || ind[i] != 0) continue;
                    if(pass == 0 && Rv[i] > k) continue;
                    if(pass == 1 && Lv[i] > k) continue;
                    double val;
                    if(gGreedyOld){
                        val = (lastPlaced >= 0)
                            ? (S[lastPlaced][i] - 50.0*Rr[lastPlaced][i]) : 0.0;
                    } else {
                        val = S[lastPlaced][i]/(Qsum + Gcur + 1.0) - 0.002*Rr[lastPlaced][i]
                             - ((double)Pinv[i]*(double)(L0 + Oplaced)
                                + (double)Ov[i]*(double)(Prest - Pinv[i]))/(double)B;
                    }
                    double key1 = -val;
                    int key2 = Rv[i];
                    if(key1 < bestKey1 - 1e-12 || (fabs(key1-bestKey1) < 1e-12 && key2 < bestKey2)){
                        bestKey1 = key1; bestKey2 = key2; best = i;
                    }
                }
            }
        }
        if(best < 0) return false;
        done[best] = true; out[k-1] = best;
        if(lastPlaced >= 0) Gcur += S[lastPlaced][best];
        for(int v = 0; v < N; v++) if(adj[best][v]) ind[v]--;
        Oplaced += Ov[best]; Prest -= Pinv[best]; lastPlaced = best;
    }
    return true;
}
// [v7-C] precedence-aware order crossover: child valid by construction
// (agent placed only when all direct preds already placed); window-exact
// preferred, relaxed fallback, greedy chain key as last resort.
static bool oxCross(const int* A, const int* Bp, int* out){
    static int ind[512]; static bool used[512];
    memcpy(ind, ind0, sizeof(int)*N);
    memset(used, 0, sizeof(bool)*N);
    int last = -1;
    for(int k = 0; k < N; k++){
        int pick = -1;
        int ak = A[k], bk = Bp[k];
        if(ak >= 0 && ak < N && !used[ak] && ind[ak] == 0 && penI(ak, k+1) == 0) pick = ak;
        else if(bk >= 0 && bk < N && !used[bk] && ind[bk] == 0 && penI(bk, k+1) == 0) pick = bk;
        if(pick < 0){
            for(int pass = 0; pass < 2 && pick < 0; pass++){
                double bkey = 1e18;
                for(int i2 = 0; i2 < N; i2++){
                    if(used[i2] || ind[i2] != 0) continue;
                    if(pass == 0 && penI(i2, k+1) != 0) continue;
                    double key = (last >= 0) ? -(S[last][i2] - 50.0*Rr[last][i2]) : 0.0;
                    if(key < bkey){ bkey = key; pick = i2; }
                }
            }
        }
        if(pick < 0) return false;
        used[pick] = true; out[k] = pick;
        for(int v = 0; v < N; v++) if(adj[pick][v]) ind[v]--;
        last = pick;
    }
    return true;
}
static void loadIntoState(const int *o){
    memcpy(ordr, o, sizeof(int)*N);
    recompute();
    trackBest();
}
// valid DAG interval tightening (bitset transitive closure)
static void tightenBounds(){
    static int inDeg[512], q[512], topo[512];
    for(int i = 0; i < N; i++) inDeg[i] = inC[i+1] - inC[i];
    int head = 0, tail = 0;
    for(int i = 0; i < N; i++){
        reachB[i].reset(); ancB[i].reset();
        reachB[i][i] = 1; ancB[i][i] = 1;
        if(inDeg[i] == 0) q[tail++] = i;
    }
    int tc = 0;
    while(head < tail){
        int u = q[head++];
        topo[tc++] = u;
        for(int t = outC[u]; t < outC[u+1]; t++){
            int v = outL[t];
            if(--inDeg[v] == 0) q[tail++] = v;
        }
    }
    if(tc < N) return;
    for(int k = 0; k < tc; k++){
        int u = topo[k];
        for(int t = outC[u]; t < outC[u+1]; t++) ancB[outL[t]] |= ancB[u];
    }
    for(int k = tc - 1; k >= 0; k--){
        int u = topo[k];
        for(int t = outC[u]; t < outC[u+1]; t++) reachB[u] |= reachB[outL[t]];
    }
    for(int i = 0; i < N; i++){
        int an = (int)ancB[i].count() - 1;
        int de = (int)reachB[i].count() - 1;
        if(an + 1 > Lv[i]) Lv[i] = an + 1;
        if(N - de < Rv[i]) Rv[i] = N - de;
    }
    bool changed = true;
    while(changed){
        changed = false;
        for(int u = 0; u < N; u++){
            for(int t = outC[u]; t < outC[u+1]; t++){
                int v = outL[t];
                if(Lv[v] < Lv[u] + 1){ Lv[v] = Lv[u] + 1; changed = true; }
                if(Rv[u] > Rv[v] - 1){ Rv[u] = Rv[v] - 1; changed = true; }
            }
        }
    }
}
int main(){
    T0c = chrono::steady_clock::now();
    { const char* e = getenv("SOL_TL"); if(e) TLS = atof(e); }
    { const char* e = getenv("V5TUNE");
      if(e){
          for(const char* p = e; *p; p++){
              if(*p == 'K') gDoKick = 1;
              if(*p == 'P') gDoMini = 1;
              if(*p == 'R') gDoReb = 1;
              if(*p == 'G') gGreedyOld = 0;
              if(*p == 'N') gForceRR = 10.0;
              if(*p == 'Y') gOldPolish = 0;
              if(*p == 'W') gWBRamp = 1;
              if(*p == 'L') mixLNS = 0.02;
              if(*p == 'S') mixShuf = 0.03;
              if(*p == 'D') C7.dbShare = 0.06;
              if(*p == 'B') C7.dbShare = 0.0;
              if(*p == 'H'){ mixRev = 0.08; mixGG = 0.34; mixRI = 0.16; mixSeg = 0.12; }
          }
      } }
    parseCfg7();                                     // [v7-D] tuner overrides
    mixDB = C7.dbShare;
    SA_END = TLS * 0.83; POLISH_END = TLS * 0.940; RESC_END = TLS * 0.955;
    readAll();
    N = (int)nx(); L0 = (ll)nx(); B = (ll)nx();
    if(N < 1) N = 1; if(N > 500) N = 500;
    Qsum = 0;
    for(int i = 0; i < N; i++){
        Qv[i] = nx(); Ov[i] = (ll)nx(); Pinv[i] = (ll)nx(); Pou[i] = (ll)nx();
        Qsum += Qv[i];
    }
    for(int i = 0; i < N; i++) for(int j = 0; j < N; j++) S[i][j] = nx();
    ll riskCnt = 0;
    for(int i = 0; i < N; i++) for(int j = 0; j < N; j++){
        Rr[i][j] = nx();
        if(i != j && Rr[i][j] >= 0.2) riskCnt++;
        if(Rr[i][j] > maxRv) maxRv = Rr[i][j];
    }
    if(N > 1) riskFracHi = (double)riskCnt / (double)(N*(N-1));
    int M = (int)nx();
    memset(adj, 0, sizeof(adj));
    memset(ind0, 0, sizeof(int)*N);
    Medge = 0;
    for(int e = 0; e < M; e++){
        int u = (int)nx()-1, v = (int)nx()-1;
        if(u < 0 || u >= N || v < 0 || v >= N) continue;
        if(!adj[u][v]){ adj[u][v] = true; ind0[v]++; }
        if(Medge < 6000){ eu[Medge] = u; ev[Medge] = v; Medge++; }
    }
    {
        static int fillO[512], fillI[512];
        for(int i = 0; i <= N; i++){ outC[i] = 0; inC[i] = 0; }
        for(int e = 0; e < Medge; e++){ outC[eu[e]+1]++; inC[ev[e]+1]++; }
        for(int i = 0; i < N; i++){ outC[i+1] += outC[i]; inC[i+1] += inC[i]; }
        for(int i = 0; i < N; i++){ fillO[i] = outC[i]; fillI[i] = inC[i]; }
        for(int e = 0; e < Medge; e++){
            outL[fillO[eu[e]]++] = ev[e];
            inL[fillI[ev[e]]++] = eu[e];
        }
    }
    ll winSum = 0;
    for(int i = 0; i < N; i++){
        Lv[i] = (int)nx(); Rv[i] = (int)nx();
        winSum += (Rv[i] - Lv[i] + 1);
    }
    if(N > 0) avgWinFrac = (double)winSum / ((double)N * (double)N);
    tightenBounds();
    Uc = Qsum + 100.0*(N-1);
    if(N == 1){ printf("1\n"); return 0; }
    // ---- exact optimum for tiny N ----
    if(N <= 11){
        static int bu[64], bv[64], psB[16];
        static int bOrd[16];
        int bm = 0;
        for(int u = 0; u < N; u++)
            for(int v = 0; v < N; v++)
                if(adj[u][v] && bm < 60){ bu[bm] = u; bv[bm] = v; bm++; }
        for(int i = 0; i < N; i++) ordr[i] = i;
        double bPts = -1e18; ll bBad = (ll)4e18; bool have = false, bailed = false;
        ll perms = 0;
        do {
            if((++perms & 8191) == 0 && elaps() > TLS * 0.30){ bailed = true; break; }
            for(int k = 0; k < N; k++) psB[ordr[k]] = k;
            bool pok = true;
            for(int t = 0; t < bm && pok; t++)
                if(psB[bu[t]] >= psB[bv[t]]) pok = false;
            double g = 0, e = 0; ll c = 0, T = L0;
            for(int k = 0; pok && k < N; k++){
                int a = ordr[k];
                if(k + 1 < Lv[a] || k + 1 > Rv[a]){ pok = false; break; }
                c += Pinv[a]*T + Pou[a]*Ov[a];
                if(c > B){ pok = false; break; }
                if(k){ int p = ordr[k-1]; g += S[p][a]; e += Rr[p][a]; }
                T += Ov[a];
            }
            if(pok && c <= B){
                double pts = 100.0*(Qsum + g)/Uc * exp(-(double)c/(double)B) * exp(-0.002*e);
                if(pts > bPts + 1e-12){ bPts = pts; memcpy(bOrd, ordr, sizeof(int)*N); have = true; }
            } else if(!have){
                double g2 = 0, e2 = 0; ll c2 = 0, w2 = 0, T2 = L0;
                for(int k = 0; k < N; k++){
                    int a = ordr[k];
                    if(k){ int p = ordr[k-1]; g2 += S[p][a]; e2 += Rr[p][a]; }
                    c2 += Pinv[a]*T2 + Pou[a]*Ov[a];
                    w2 += penI(a, k+1);
                    T2 += Ov[a];
                }
                ll bad = w2*(ll)1000000000 + max(0LL, c2 - B);
                if(bad < bBad){ bBad = bad; memcpy(bOrd, ordr, sizeof(int)*N); }
            }
        } while(next_permutation(ordr, ordr + N));
        if(!bailed){
            for(int k = 0; k < N; k++) printf("%d%c", bOrd[k]+1, k+1==N?'\n':' ');
            return 0;
        }
        if(have) loadIntoState(bOrd);
    }
    // ---- candidate lists ----
    KCn = min(12, N - 1);
    double maxPairW = -1e18;
    {
        static pair<double,int> tmp[512];
        for(int x = 0; x < N; x++){
            for(int y = 0; y < N; y++)
                tmp[y] = make_pair((y == x) ? -1e18
                                  : S[x][y] + S[y][x] - 10.0*(Rr[x][y] + Rr[y][x]), y);
            nth_element(tmp, tmp + KCn, tmp + N, greater<pair<double,int>>());
            for(int k = 0; k < KCn; k++) cand_[x][k] = tmp[k].second;
            if(tmp[0].first > maxPairW) maxPairW = tmp[0].first;
        }
    }
    if(maxPairW <= 0.0 && maxRv <= 0.0){
        mixRev = 0.0; mixGG = 0.0; mixSeg = 0.04; mixRI = 0.56;
    }
    if(maxPairW > 0.0 || maxRv > 0.0){
        static pair<double,int> tmpE[260000];
        int cnt = 0;
        for(int a = 0; a < N; a++)
            for(int b = 0; b < N; b++)
                if(a != b)
                    tmpE[cnt++] = make_pair(S[a][b] - 30.0*Rr[a][b], a*N + b);
        int K = min(4096, cnt);
        if(K > 0){
            nth_element(tmpE, tmpE + K, tmpE + cnt, greater<pair<double,int>>());
            gnEdge = K;
            for(int k = 0; k < K; k++){ geA[k] = tmpE[k].second / N; geB[k] = tmpE[k].second % N; }
        }
    }
    // ---- initial solutions ----
    static int gO[4][512];
    bool okG[4];
    for(int m = 0; m < 4; m++){
        okG[m] = greedy(m, gO[m]);
        if(okG[m]) loadIntoState(gO[m]);
    }
    if(gnEdge > 0){
        static int cOrd[512]; static bool usedStart[512];
        memset(usedStart, 0, sizeof(bool)*N);
        int K = min(24, gnEdge);
        for(int t = 0; t < K; t++){
            int s = geA[t];
            if(usedStart[s]) continue;
            usedStart[s] = true;
            if(greedyChain(s, cOrd)) loadIntoState(cOrd);
        }
    }
    if(bestPts < -1e17 && fbScore > 9e17){
        for(int i = 0; i < N; i++) fbOrd[i] = i;
        loadIntoState(fbOrd);
    }
    if(bestPts > -1e17) loadIntoState(bestOrd);
    else loadIntoState(fbOrd);
    // ---- [v7-A] instance profiling + adaptive mix ----
    {
        double minCost = -1.0;
        for(int m = 0; m < 4; m++){
            if(!okG[m]) continue;
            memcpy(ordr, gO[m], sizeof(int)*N);
            recompute();
            if(minCost < 0 || Cc < minCost) minCost = (double)Cc;
        }
        double rho = (minCost > 0.0) ? minCost / (double)B : 0.0;
        famTight = (rho > C7.rhoTight);
        famGain  = (rho < C7.rhoLoose) && (maxPairW > 0.5);
        famRisk  = (maxRv > 0.4) && (riskFracHi > 0.05);
        famDense = (((double)Medge / (double)max(1, N)) > 3.0) || (avgWinFrac < 0.35);
        if(famTight){
            mixRev = 0.05; mixGG = 0.12; mixRI = 0.55; mixSeg = 0.08;
            mixDB = C7.dbShare * 0.5;
            WB = C7.wbTight;
        } else if(famGain){
            double gg = 0.34 * C7.gainBoost; if(gg > 0.45) gg = 0.45;
            mixRev = 0.10; mixGG = gg; mixRI = 0.16; mixSeg = 0.12; WB = 20.0;
        }
        if(famDense){
            mixRev *= 0.5;
            if(mixRI < 0.6) mixRI += 0.10;
            C7.validSample = 1;
        }
        if(famRisk) gDoReb = 1;
        if(bestPts > -1e17) loadIntoState(bestOrd);
        else loadIntoState(fbOrd);
    }
    // ---- budget repair ----
    if(bestPts < -1e17){
        objMode = 1;
        double rc0 = elaps();
        double sumAbs = 0; int cnt = 0;
        for(int it = 0; it < 2500 && elaps() < rc0 + 0.10; it++){
            int i = (int)(rnd64() % (unsigned)N);
            double u = rnd01();
            int d = 1 + (int)(-log(1.0 - u)*3.0); if(d > N-1) d = N-1;
            int j = (rnd64() & 1) ? i + d : i - d;
            if(j < 0 || j >= N || j == i) continue;
            double dF = (rnd01() < 0.5) ? evalSwap(i, j) : evalMove(i, j);
            if(dF >= 1e17) continue;
            double a = fabs(dF); if(a > 100.0) a = 100.0;
            sumAbs += a; cnt++;
        }
        double Tr = (cnt > 50) ? 1.5*sumAbs/cnt : 0.5;
        if(Tr < 1e-7) Tr = 1e-7;
        double repEnd = min(elaps() + 1.2, TLS * 0.44);
        double t0 = elaps();
        while(elaps() < repEnd){
            double T = Tr * pow(1e-4, (elaps() - t0)/max(1e-9, repEnd - t0));
            for(int b = 0; b < 512; b++) saMove(T);
            if(bestPts > -1e17) break;
        }
        objMode = 0;
        if(bestPts > -1e17) loadIntoState(bestOrd);
        else loadIntoState(fbOrd);
    }
    // ---- calibration + iterated SA with crossover restarts ----
    {
        double cc0 = elaps();
        double sumAbs = 0; int cnt = 0;
        for(int it = 0; it < 4000 && elaps() < cc0 + 0.10; it++){
            int i = (int)(rnd64() % (unsigned)N);
            double u = rnd01();
            int d = 1 + (int)(-log(1.0 - u)*3.0); if(d > N-1) d = N-1;
            int j = (rnd64() & 1) ? i + d : i - d;
            if(j < 0 || j >= N || j == i) continue;
            double dF = (rnd01() < 0.5) ? evalSwap(i, j) : evalMove(i, j);
            if(dF >= 1e17) continue;
            double a = fabs(dF); if(a > 3.0) a = 3.0;
            sumAbs += a; cnt++;
        }
        double Ts0 = (cnt > 50) ? 1.5*sumAbs/cnt : 0.1;
        Ts0 *= C7.tMul;                                  // [v7-A] tunable temp
        if(famTight) Ts0 *= 0.8;
        if(Ts0 < 0.02) Ts0 = 0.02;
        if(Ts0 > 8.0) Ts0 = 8.0;
        priRev = mixRev; priGG = mixGG; priRI = mixRI; priSeg = mixSeg;
        priLNS = mixLNS; priShuf = mixShuf; priDB = mixDB;
        priSw = 1.0 - (mixRev + mixGG + mixRI + mixSeg + mixLNS + mixShuf + mixDB);
        if(priSw < 0.02) priSw = 0.02;
        if(gDoReb) rebuildCands();
        int cycles = (N <= 60) ? 8 : (N <= 150 ? 4 : 3);
        cycles = (int)lround(cycles * C7.cyclesMul);
        if(cycles < 2) cycles = 2;
        if(cycles > 12) cycles = 12;
        for(int c = 0; c < cycles && elaps() < SA_END; c++){
            if(c > 0){
                bool loadedChild = false;               // [v7-C] crossover restart
                if(C7.crossRestart && elHasG && elHasC && (rnd01() < 0.35)){
                    const int* other = (c & 1) ? elOrdG : elOrdC;
                    if(oxCross(bestOrd, other, cxChild)){
                        loadIntoState(cxChild);
                        loadedChild = true;
                    }
                }
                if(!loadedChild){
                    if(bestPts > -1e17) loadIntoState(bestOrd);
                    else loadIntoState(fbOrd);
                }
                if(c % 2 == 1 && gDoKick){
                    int K = 2 + (int)(rnd64() % (unsigned)max(1, N/20));
                    for(int t2 = 0; t2 < K; t2++){
                        int i2 = (int)(rnd64() % (unsigned)N);
                        int d2 = 1 + (int)(rnd64() % (unsigned)(N-1));
                        int j2 = (rnd64() & 1) ? i2 + d2 : i2 - d2;
                        if(j2 < 0 || j2 >= N || j2 == i2) continue;
                        if(evalMove(i2, j2) < 1e17 && lastDW == 0) applyFromEval(i2, j2, false);
                    }
                }
            }
            double Ts = Ts0 * pow(0.35, c);
            double Te = Ts * 1e-5;
            double t0 = elaps();
            double tEnd = SA_END * (double)(c + 1) / (double)cycles;
            if(c == cycles - 1) tEnd = SA_END;
            while(true){
                double el = elaps(); if(el >= tEnd) break;
                double T = Ts * pow(Te/Ts, (el - t0)/max(1e-9, tEnd - t0));
                for(int b = 0; b < 512; b++) saMove(T);
            }
            if(gDoMini && elaps() < SA_END && Wp == 0){ passBestReloc(); passBestSwap(); }
        }
    }
    // ---- polish ----
    loadIntoState(bestPts > -1e17 ? bestOrd : fbOrd);
    while(elaps() < POLISH_END){
        bool improved = false;
        improved |= passEdgeReconnect();
        int dmaxI = (N <= 120) ? N-1 : 50;
        int dmaxS = (N <= 120) ? N-1 : 40;
        for(int i = 0; i < N && elaps() < POLISH_END; i++){
            for(int dd = 1; dd <= dmaxI; dd++){
                for(int dir = 0; dir < 2; dir++){
                    int j = dir ? i + dd : i - dd;
                    if(j < 0 || j >= N) continue;
                    double dF = evalMove(i, j);
                    if(dF >= 1e17) continue;
                    if(dF > 1e-9){ applyFromEval(i, j, false); improved = true; }
                }
            }
            for(int dd = 2; dd <= dmaxS; dd++){
                for(int dir = 0; dir < 2; dir++){
                    int j = dir ? i + dd : i - dd;
                    if(j < 0 || j >= N) continue;
                    double dF = evalSwap(i, j);
                    if(dF >= 1e17) continue;
                    if(dF > 1e-9){ applyFromEval(i, j, true); improved = true; }
                }
            }
            for(int j = i + 1; j < N && j < i + 12; j++){
                double dF = evalRev(i, j);
                if(dF >= 1e17) continue;
                if(dF > 1e-9){ applyRev(i, j); improved = true; }
            }
            for(int m = 2; m <= 5 && i + m <= N; m++){
                for(int dd = m; dd <= dmaxI; dd++){
                    for(int dir = 0; dir < 2; dir++){
                        int j = dir ? i + dd : i - dd;
                        if(j < 0 || j + m - 1 >= N) continue;
                        double dF = evalSeg(i, m, j);
                        if(dF >= 1e17) continue;
                        if(dF > 1e-9){ applySeg(i, m, j); improved = true; }
                    }
                }
            }
        }
        if(!improved) break;
        double tE = min(POLISH_END, elaps() + 0.10);
        while(elaps() < tE) for(int b = 0; b < 512; b++) saMove(0.01);
    }
    // ---- rescue ----
    if(bestPts < -1e17){
        objMode = 1;
        double rEnd = RESC_END, t0 = elaps(), Tr = 0.5;
        while(elaps() < rEnd){
            double T = Tr * pow(1e-3, (elaps() - t0)/max(1e-9, rEnd - t0));
            for(int b = 0; b < 512; b++) saMove(T);
        }
        objMode = 0;
        recompute();
        trackBest();
    }
    recompute();
    trackBest();
    if(bestPts > -1e17){
        for(int k = 0; k < N; k++) printf("%d%c", bestOrd[k]+1, k+1==N?'\n':' ');
    } else {
        for(int k = 0; k < N; k++) printf("%d%c", fbOrd[k]+1, k+1==N?'\n':' ');
    }
    return 0;
}
