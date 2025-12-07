#ifndef CARE_REPL_H_
#define CARE_REPL_H_

#include "repl_policies.h"
#include "mtrand.h"
#include "memory_hierarchy.h"

/*
 * CARE: Concurrency-Aware Enhanced Replacement (LLC Only)
 *
 * Requires:
 *   struct MemReq {
 *       ...
 *       uint64_t pc;   // instruction PC that caused the miss
 *       double   pmc;  // Pure Miss Contribution computed in LLC
 *       ...
 *   };
 *
 * CARE metadata per cache line:
 *   - epv[id]   : Eviction Priority Value (0..3)
 *   - Rflag[id] : Re-reference flag
 *   - sig[id]   : signature (14-bit PC hash)
 *   - pmcs[id]  : quantized PMC state (0,1,3)
 *
 * CARE Tables:
 *   - SHT (Signature History Table):
 *       RC : reuse confidence (0..7)
 *       PD : PMC degree (0..7)
 *
 * CARE Pipeline:
 *   - insertion  : PC → signature; PMC → PMCS; RC/PD updated; EPV assigned
 *   - hit        : marking reuse; EPV promotion
 *   - eviction   : RC/PD updated on non reused/costly evictions
 */

class CAREReplPolicy : public ReplPolicy {
private:
    double nextPMCVal = 0.0;
    static const uint32_t SHT_ENTRIES   = 16384;   // 14-bit index
    static const uint32_t PERIOD_MISSES = 16384;   // DTRM period

    uint32_t numLines;

    // -------- Per-line metadata --------
    uint8_t*  valid;   // validity bit
    uint8_t*  epv;     // eviction priority (0..3)
    uint8_t*  Rflag;   // re-reference flag
    uint8_t*  pmcs;    // 0,1,3 (quantized PMC)
    uint16_t* sig;     // 14-bit signature

    // Prefetch-related metadata
    uint8_t*  prefOrigin;   // 1 if this line was filled by a prefetch
    uint8_t*  demandSeen;   // 1 if this line has seen at least one demand hit

    // -------- Signature History Table --------
    struct SHTEntry {
        uint8_t RC; // reuse confidence (0..7)
        uint8_t PD; // PMC degree (0..7)
    };
    SHTEntry* sht;

    // -------- DTRM thresholds --------
    int      PMC_low;
    int      PMC_high;
    uint64_t TCM;
    uint64_t periodMisses;

    MTRand rnd;

    // Predict classes
    enum ReuseClass { HIGH_R, MODERATE_R, LOW_R };
    enum CostClass  { HIGH_C, MID_C, LOW_C };

    struct Prediction {
        ReuseClass reuse;
        CostClass  cost;
    };

public:
    // ============================================================
    // Constructor
    // ============================================================
    void setNextPMC(double val) { nextPMCVal = val; }
    explicit CAREReplPolicy(uint32_t _numLines)
        : numLines(_numLines),
          PMC_low(50),
          PMC_high(350),
          TCM(0),
          periodMisses(0),
          rnd(0xCACE0000ULL | (uint64_t)this)
    {
        valid = gm_calloc<uint8_t>(numLines);
        epv   = gm_calloc<uint8_t>(numLines);
        Rflag = gm_calloc<uint8_t>(numLines);
        pmcs  = gm_calloc<uint8_t>(numLines);
        sig   = gm_calloc<uint16_t>(numLines);
        sht   = gm_calloc<SHTEntry>(SHT_ENTRIES);

        prefOrigin = gm_calloc<uint8_t>(numLines);
        demandSeen = gm_calloc<uint8_t>(numLines);

        for (uint32_t i = 0; i < numLines; i++) {
            valid[i] = 0;
            epv[i]   = 3;
            Rflag[i] = 0;
            pmcs[i]  = 0;
            sig[i]   = 0;
        }
        for (uint32_t i = 0; i < SHT_ENTRIES; i++) {
            sht[i].RC = 0;
            sht[i].PD = 0;
        }
    }

    ~CAREReplPolicy() {
        gm_free(valid);
        gm_free(epv);
        gm_free(Rflag);
        gm_free(pmcs);
        gm_free(sig);
        gm_free(sht);
        gm_free(prefOrigin);
        gm_free(demandSeen);
    }

    // ============================================================
    // update() — on hit OR insertion
    // ============================================================
    void update(uint32_t id, const MemReq* req) override {

        bool isWriteback = req && (req->type == PUTS || req->type == PUTX);

        // --------------- INSERTION ----------------
        if (!valid[id]) {
            valid[id] = 1;
            Rflag[id] = 0;

            if (isWriteback) {
                // writebacks do not teach reuse or PMC
                epv[id]  = 3;
                pmcs[id] = 0;
                sig[id]  = 0;
                prefOrigin[id] = 0;
                demandSeen[id] = 0;
                return;
            }

            uint64_t pcv  = req ? req->lineAddr : 0;
            bool     pf   = req && req->is(MemReq::PREFETCH);
            uint16_t s    = makeSignature(pcv, pf);
            sig[id] = s;

            // Prefetch origin metadata
            prefOrigin[id] = pf ? 1 : 0;
            demandSeen[id] = 0;

            //double  pmcVal = req ? req->pmc : 0.0;
            double pmcVal = nextPMCVal;
            nextPMCVal=0.0;
            uint8_t q      = quantizePMC(pmcVal);
            pmcs[id] = q;

            // DTRM accounting
            periodMisses++;
            if (q == 3) TCM++;
            if (periodMisses == PERIOD_MISSES) adjustThresholds();

            // Signature-based prediction → EPV
            Prediction p = predict(s);

    /*    if (p.reuse == HIGH_R) {
                 epv[id] = 0;
            }
            else if (p.reuse == LOW_R) {
                 // [IMPROVEMENT]: Cost-Awareness & Scan Resistance Logic
                 // If it's a HIGH COST miss (even if reuse is low), don't evict immediately.
                 // Use epv=2 (Long) to protect IPC.
                 if (p.cost == HIGH_C) {
                     epv[id] = 2;
                 }
                 else {
                     // [IMPROVEMENT]: Bimodal Insertion Policy (BIP)
                     // With ~3% probability, insert at epv=2 to break thrashing loops.
                     if (rnd.randInt(32) == 0) epv[id] = 2;
                     else                      epv[id] = 3;
                 }
            }
            else { // Moderate reuse
                if      (p.cost == HIGH_C) epv[id] = 0;
                else if (p.cost == LOW_C)  epv[id] = 3;
                else                       epv[id] = 2;
            } */

            if (p.reuse == HIGH_R) {
                // High-Reuse  → EPV = 0
                epv[id] = 0;
            }
            else if (p.reuse == LOW_R) {
                // Low-Reuse   → EPV = 3   (independent of cost)
                epv[id] = 3;
            }
            else { // MODERATE_R
                // Moderate-Reuse + Cost
                if      (p.cost == HIGH_C) epv[id] = 0; // protect high-cost
                else if (p.cost == LOW_C)  epv[id] = 3; // evict low-cost
                else                       epv[id] = 2; // middle ground
            }

            return;
        }

        // --------------- HIT ----------------
        if (!req || isWriteback) return;

        bool isPrefetchAccess = req->is(MemReq::PREFETCH);
        bool isDemandAccess   = !isPrefetchAccess;  // GETS/GETX etc.

        uint16_t s = sig[id];
        SHTEntry &e = sht[s];

        // Reuse tracking (RC) stays the same, regardless of prefetch/demand
        if (!Rflag[id]) {
            Rflag[id] = 1;
            if (e.RC < 7) e.RC++;
        }

        // Prefetch-aware EPV handling
        if (prefOrigin[id]) {
            // This line was brought by a prefetch

            if (!demandSeen[id]) {
                // No demand has hit it yet
                if (isDemandAccess) {
                    // First demand hit on a prefetched block: keep it easy to evict
                    epv[id] = 3;
                    demandSeen[id] = 1;
                } else {
                    // Prefetch-only re-references: DO NOT update EPV
                    // (RC already updated above)
                }
                return;
            } else {
                // We've already seen a demand access before
                // Any further demand or prefetch hits: protect it (EPV = 0)
                epv[id] = 0;
                return;
            }
        }

        // Non-prefetched lines: original CARE hit logic
        Prediction p = predict(s);

        if (p.reuse == HIGH_R || p.reuse == MODERATE_R)
            epv[id] = 0;
        else if (epv[id] > 0)
            epv[id]--;
    }

    // ============================================================
    // replaced() — when evicting a line
    // ============================================================
    void replaced(uint32_t id) override {
        if (valid[id]) {

            SHTEntry &e = sht[sig[id]];

            // RC decayed if never reused
            if (!Rflag[id] && e.RC > 0)
                e.RC--;

            // PD increased/decreased based on PMCS
            if (pmcs[id] == 0 && e.PD > 0) e.PD--;
            else if (pmcs[id] == 3 && e.PD < 7) e.PD++;
        }

        valid[id] = 0;
        epv[id]   = 3;
        Rflag[id] = 0;
        pmcs[id]  = 0;
        sig[id]   = 0;
        prefOrigin[id] = 0;
        demandSeen[id] = 0;
    }

    // ============================================================
    // rank() — EPV-based selection
    // ============================================================
template <typename C>
inline uint32_t rank(const MemReq* req, C cands) {
    // Prefer invalid entries
    for (auto ci = cands.begin(); ci != cands.end(); ci.inc()) {
        uint32_t id = *ci;
        if (!valid[id]) return id;
    }

    // Choose among EPV==3 uniformly
    while (true) {
        uint32_t chosen = (uint32_t)-1;
        uint32_t seen   = 0;

        for (auto ci = cands.begin(); ci != cands.end(); ci.inc()) {
            uint32_t id = *ci;
            if (epv[id] == 3) {
                seen++;
                if (rnd.randInt(seen - 1) == 0)
                    chosen = id;
            }
        }
        if (seen > 0) return chosen;

        // Age EPVs
        for (auto ci = cands.begin(); ci != cands.end(); ci.inc()) {
            uint32_t id = *ci;
            if (epv[id] < 3) epv[id]++;
        }
    }
}


    DECL_RANK_BINDINGS;

private:
    // ============================================================
    // Helpers — signatures, PMC quantization, prediction, DTRM
    // ============================================================
    inline uint16_t makeSignature(uint64_t lineAddr, bool prefetch) const {
        // [IMPROVEMENT]: Better mixing of Line Address bits
        // Mixing higher bits (>>6 and >>12) helps capture spatial/page locality better than
        // just the lowest bits, improving stability when PC is unavailable.
        uint16_t s = (uint16_t)((lineAddr ^ (lineAddr >> 6) ^ (lineAddr >> 12)) & 0x3FFFu);
        if (prefetch) s ^= (1u << 13);
        return s;
    }

    inline uint8_t quantizePMC(double v) const {
        if (v < PMC_low)       return 0;
        if (v > PMC_high)      return 3;
        return 1;
    }

    Prediction predict(uint16_t s) const {
        const SHTEntry &e = sht[s];

        ReuseClass r = (e.RC == 7) ? HIGH_R :
                       (e.RC == 0) ? LOW_R  : MODERATE_R;

        CostClass  c = (e.PD == 7) ? HIGH_C :
                       (e.PD == 0) ? LOW_C  : MID_C;

        return {r, c};
    }

    void adjustThresholds() {
        double ratio = periodMisses ? (double)TCM / (double)periodMisses : 0.0;

        if (ratio < 0.005) {
            PMC_low  -= 10;
            PMC_high -= 70;
        } else if (ratio > 0.05) {
            PMC_low  += 10;
            PMC_high += 70;
        }
        if (PMC_low < 0) PMC_low = 0;
        if (PMC_high < PMC_low + 10)
            PMC_high = PMC_low + 10;

        TCM = 0;
        periodMisses = 0;
    }
};

#endif  // CARE_REPL_H_