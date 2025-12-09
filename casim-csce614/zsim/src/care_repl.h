#ifndef CARE_REPL_H_
#define CARE_REPL_H_

#include "repl_policies.h"
#include "mtrand.h"
#include "memory_hierarchy.h"

/*
 * CARE: Concurrency-Aware Enhanced Replacement (LLC only in our setup).
 *
 * Key ideas in this implementation:
 *  - Each line has an Eviction Priority Value (EPV) in [0..3]
 *  - A per-signature history table (SHT) tracks reuse confidence (RC) and
 *    cost degree (PD), using a hash of line address (+ prefetch bit) as signature
 *  - A PMC value is computed elsewhere and passed in at insertion time,
 *    then quantized into pmcs ∈ {0,1,3}
 *  - EPV is set based on predicted reuse and cost, and updated on hits
 *  - Prefetch-origin lines are treated more cautiously
 */

class CAREReplPolicy : public ReplPolicy {
private:
    double nextPMCVal = 0.0;                 // PMC value to use on next insertion
    static const uint32_t SHT_ENTRIES   = 16384;   // 14-bit index
    static const uint32_t PERIOD_MISSES = 16384;   // window for DTRM

    uint32_t numLines;

    // Per-line metadata (indexed by lineId)
    uint8_t*  valid;      // 1 = line is valid
    uint8_t*  epv;        // eviction priority [0..3]
    uint8_t*  Rflag;      // has this line ever been reused?
    uint8_t*  pmcs;       // quantized PMC state (0,1,3)
    uint16_t* sig;        // signature index into SHT

    // Prefetch-related state
    uint8_t*  prefOrigin; // 1 if this line was inserted by a prefetch
    uint8_t*  demandSeen; // 1 once a demand access has hit this line

    // Signature History Table (per-signature RC/PD)
    struct SHTEntry {
        uint8_t RC; // reuse confidence [0..7]
        uint8_t PD; // PMC degree [0..7]
    };
    SHTEntry* sht;

    // Thresholds for PMC quantization and their runtime tuning
    int      PMC_low;
    int      PMC_high;
    uint64_t TCM;           // high-cost miss count in current period
    uint64_t periodMisses;  // total misses in current period

    MTRand rnd;

    enum ReuseClass { HIGH_R, MODERATE_R, LOW_R };
    enum CostClass  { HIGH_C, MID_C, LOW_C };

    struct Prediction {
        ReuseClass reuse;
        CostClass  cost;
    };

public:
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
            epv[i]   = 3;   // start as most-evictable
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

    // Called on both hits and insertions.
    // We distinguish them using valid[id]: 0 → insertion, 1 → hit.
    void update(uint32_t id, const MemReq* req) override {

        bool isWriteback = req && (req->type == PUTS || req->type == PUTX);

        // ---------------- INSERTION ----------------
        if (!valid[id]) {
            valid[id] = 1;
            Rflag[id] = 0;

            if (isWriteback) {
                // Writeback fills do not inform RC/PD/PMC
                epv[id]  = 3;
                pmcs[id] = 0;
                sig[id]  = 0;
                prefOrigin[id] = 0;
                demandSeen[id] = 0;
                return;
            }

            // Signature: hash line address (+ prefetch bit)
            uint64_t pcv  = req ? req->lineAddr : 0;
            bool     pf   = req && req->is(MemReq::PREFETCH);
            uint16_t s    = makeSignature(pcv, pf);
            sig[id] = s;

            prefOrigin[id] = pf ? 1 : 0;
            demandSeen[id] = 0;

            // Consume nextPMCVal that Cache set for this miss
            //double  pmcVal = req ? req->pmc : 0.0;
            double pmcVal = nextPMCVal;
            nextPMCVal=0.0;
            uint8_t q      = quantizePMC(pmcVal);
            pmcs[id] = q;

            // DTRM accounting: track high-cost misses
            periodMisses++;
            if (q == 3) TCM++;
            if (periodMisses == PERIOD_MISSES) adjustThresholds();

            // Predict reuse & cost from SHT, then map to EPV
            Prediction p = predict(s);

            if (p.reuse == HIGH_R) {
                // High reuse → most protected
                epv[id] = 0;
            }
            else if (p.reuse == LOW_R) {
                // Low reuse → most evictable (cost-independent)
                epv[id] = 3;
            }
            else { // MODERATE_R
                // Moderate reuse → differentiate by cost
                if      (p.cost == HIGH_C) epv[id] = 0;
                else if (p.cost == LOW_C)  epv[id] = 3;
                else                       epv[id] = 2;
            }

            return;
        }

        // ---------------- HIT ----------------
        if (!req || isWriteback) return;

        bool isPrefetchAccess = req->is(MemReq::PREFETCH);
        bool isDemandAccess   = !isPrefetchAccess;

        uint16_t s = sig[id];
        SHTEntry &e = sht[s];

        // First reuse: bump RC for this signature
        if (!Rflag[id]) {
            Rflag[id] = 1;
            if (e.RC < 7) e.RC++;
        }

        // Prefetch-origin lines get special treatment
        if (prefOrigin[id]) {

            if (!demandSeen[id]) {
                // Prefetch-only phase (no demand hit yet)
                if (isDemandAccess) {
                    // First demand hit: still keep EPV high (easy to evict),
                    // but remember that demand used it at least once.
                    epv[id] = 3;
                    demandSeen[id] = 1;
                } else {
                    // Prefetch hits only: don't change EPV
                }
                return;
            } else {
                // After at least one demand hit, treat it as valuable
                epv[id] = 0;
                return;
            }
        }

        // Normal CARE hit path (non-prefetched lines)
        Prediction p = predict(s);

        if (p.reuse == HIGH_R || p.reuse == MODERATE_R)
            epv[id] = 0;   // promote on hit
        else if (epv[id] > 0)
            epv[id]--;     // slowly move toward protection
    }

    // Called when a line is evicted from this position.
    void replaced(uint32_t id) override {
        if (valid[id]) {
            SHTEntry &e = sht[sig[id]];

            // If the line never saw a reuse, decay RC
            if (!Rflag[id] && e.RC > 0)
                e.RC--;

            // Update PD only for clearly cheap/costly misses
            if (pmcs[id] == 0 && e.PD > 0) e.PD--;
            else if (pmcs[id] == 3 && e.PD < 7) e.PD++;
        }

        // Clear all metadata for this line slot
        valid[id] = 0;
        epv[id]   = 3;
        Rflag[id] = 0;
        pmcs[id]  = 0;
        sig[id]   = 0;
        prefOrigin[id] = 0;
        demandSeen[id] = 0;
    }

    // Candidate ranking: pick victim by EPV.
template <typename C>
inline uint32_t rank(const MemReq* req, C cands) {
    // First, use any invalid line
    for (auto ci = cands.begin(); ci != cands.end(); ci.inc()) {
        uint32_t id = *ci;
        if (!valid[id]) return id;
    }

    // Otherwise, pick randomly among EPV==3.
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

        // If nobody has EPV==3, age everyone one step and try again
        for (auto ci = cands.begin(); ci != cands.end(); ci.inc()) {
            uint32_t id = *ci;
            if (epv[id] < 3) epv[id]++;
        }
    }
}

    DECL_RANK_BINDINGS;

private:
    // Signature from lineAddr + prefetch bit.
    inline uint16_t makeSignature(uint64_t lineAddr, bool prefetch) const {
        uint16_t s = (uint16_t)((lineAddr ^ (lineAddr >> 6) ^ (lineAddr >> 12)) & 0x3FFFu);
        if (prefetch) s ^= (1u << 13);
        return s;
    }

    // Map PMC to discrete states {0,1,3}
    inline uint8_t quantizePMC(double v) const {
        if (v < PMC_low)       return 0;
        if (v > PMC_high)      return 3;
        return 1;
    }

    // Turn RC/PD into reuse/cost classes
    Prediction predict(uint16_t s) const {
        const SHTEntry &e = sht[s];

        ReuseClass r = (e.RC == 7) ? HIGH_R :
                       (e.RC == 0) ? LOW_R  : MODERATE_R;

        CostClass  c = (e.PD == 7) ? HIGH_C :
                       (e.PD == 0) ? LOW_C  : MID_C;

        return {r, c};
    }

    // Adjust PMC_low / PMC_high based on fraction of high-cost misses.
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
