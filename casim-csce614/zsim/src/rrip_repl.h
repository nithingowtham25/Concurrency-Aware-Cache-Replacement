#ifndef RRIP_REPL_H_
#define RRIP_REPL_H_

#include "repl_policies.h"

// Static Re-Reference Interval Prediction with Hit Priority (SRRIP-HP)
//  - 2-bit RRPV in practice (RRPV_MAX = 3)
//  - On insertion:   RRPV = RRPV_MAX - 1  (long re-reference interval)
//  - On hit/update:  RRPV = 0             (near-immediate re-reference; "HP")
//  - Victim: a line with RRPV == RRPV_MAX; if none, increment RRPVs and retry
class SRRIPReplPolicy : public ReplPolicy {
protected:
    uint32_t  numLines;
    uint8_t*  rrpv;        // Re-reference Prediction Value
    uint8_t   RRPV_MAX;    // since 2 bit, this value is 3

public:
    explicit SRRIPReplPolicy(uint32_t _numLines, uint32_t _RRPV_MAX)
        : numLines(_numLines), RRPV_MAX(_RRPV_MAX)
    {
        rrpv = gm_calloc<uint8_t>(numLines);
        // Initialize conservatively as distant (RRPV_MAX)
        for (uint32_t i = 0; i < numLines; i++) 
        {
            rrpv[i] = RRPV_MAX;
        }
    }

    ~SRRIPReplPolicy()  // destructor
    {
        gm_free(rrpv);
    }

    // Called on every access that should update replacement state
    void update(uint32_t id, const MemReq* /*req*/) override 
    {
        // Hit priority: most recently used => set to 0
        rrpv[id] = 0;
    }

    // Called right before the new line is placed in this slot
    void replaced(uint32_t id) override 
    {
        // On insertion, use long re-reference interval
        // (RRPV_MAX - 1) per SRRIP
        rrpv[id] = (RRPV_MAX > 0) ? (RRPV_MAX - 1) : 0;
    }

    // Rank candidates: return the victim line id among cands
    template <typename C>
    inline uint32_t rank(const MemReq* /*req*/, C cands) 
    {
        // Fast path: if any invalid line exists, evict it immediately.
        if (cc) 
        {
            for (auto ci = cands.begin(); ci != cands.end(); ci.inc()) 
            {
                uint32_t id = *ci;
                if (!cc->isValid(id)) 
                    return id;
            }
        }

        // find a line with RRPV_MAX; if none, increment all (age) and retry.
        while (true) 
        {
            for (auto ci = cands.begin(); ci != cands.end(); ci.inc()) 
            {
                uint32_t id = *ci;
                if (rrpv[id] == RRPV_MAX) return id;
            }
            // Age all candidates one step
            for (auto ci = cands.begin(); ci != cands.end(); ci.inc()) 
            {
                uint32_t id = *ci;
                if (rrpv[id] < RRPV_MAX) rrpv[id]++;
            }
        }
    }

    DECL_RANK_BINDINGS;

};

#endif // RRIP_REPL_H_

