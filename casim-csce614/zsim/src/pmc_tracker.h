#ifndef PMC_TRACKER_H_
#define PMC_TRACKER_H_

#include <cstdint>
#include <vector>
#include <cassert>

typedef uint64_t Address; 

// PMCTracker: keeps a running "pure miss contribution" (PMC) per outstanding miss.
//  - For each core, we track when it last accessed the cache.
//  - If a core sees no cache access for more than baseAccessCycles, we treat that
//    interval as "pure miss" time for the outstanding misses of that core.
//  - During such time, each miss from that core gets +1/Nx per cycle, where Nx
//    is the number of outstanding misses from that core.

// PMC Tracker for cache level
class PMCTracker {
private:
    uint32_t numCores;
    uint32_t numMSHRs;
    
    // Per-core tracking
    std::vector<bool>    noNewAccess;       // 1 bit per core
    std::vector<uint64_t> lastAccessCycle;  // last access cycle per core
    uint32_t baseAccessCycles;              // "base" latency for tag lookup
    uint64_t lastGlobalUpdateCycle;         // last cycle we integrated PMC

    // MSHR tracking
    struct MSHREntry {
        bool     valid;
        uint32_t coreId;
        Address  lineAddr;
        double   pmc;        // accumulated PMC
        uint64_t issueTime;  // when miss was issued
        
        MSHREntry() : valid(false), coreId(0), lineAddr(0), pmc(0.0), issueTime(0) {}
    };
    
    std::vector<MSHREntry> mshr;
    
    // Lookup table for 1/N, N=1..64
    static constexpr double divisionLUT[65] = {
        0.0, 1.0, 0.5, 0.333333, 0.25, 0.2, 0.166667, 0.142857, 0.125,
        0.111111, 0.1, 0.090909, 0.083333, 0.076923, 0.071429, 0.066667,
        0.0625, 0.058824, 0.055556, 0.052632, 0.05, 0.047619, 0.045455,
        0.043478, 0.041667, 0.04, 0.038462, 0.037037, 0.035714, 0.034483,
        0.033333, 0.032258, 0.03125, 0.030303, 0.029412, 0.028571, 0.027778,
        0.027027, 0.026316, 0.025641, 0.025, 0.024390, 0.023810, 0.023256,
        0.022727, 0.022222, 0.021739, 0.021277, 0.020833, 0.020408, 0.02,
        0.019608, 0.019231, 0.018868, 0.018519, 0.018182, 0.017857, 0.017544,
        0.017241, 0.016949, 0.016667, 0.016393, 0.016129, 0.015873, 0.015625
    };

public:
    PMCTracker(uint32_t _numCores, uint32_t _numMSHRs, uint32_t _baseAccessCycles)
        : numCores(_numCores),
          numMSHRs(_numMSHRs),
          baseAccessCycles(_baseAccessCycles),
          lastGlobalUpdateCycle(0)
    {
        noNewAccess.resize(numCores, false);
        lastAccessCycle.resize(numCores, 0);
        mshr.resize(numMSHRs);
    }
    
    // Called on every cache access (hit or miss)
    void recordAccess(uint32_t coreId, uint64_t cycle) {
        assert(coreId < numCores);
        noNewAccess[coreId]  = false;
        lastAccessCycle[coreId] = cycle;
    }
    
    // Allocate MSHR entry for a new miss
    int32_t allocateMSHR(uint32_t coreId, Address lineAddr, uint64_t cycle) {
        for (uint32_t i = 0; i < numMSHRs; i++) {
            if (!mshr[i].valid) {
                mshr[i].valid     = true;
                mshr[i].coreId    = coreId;
                mshr[i].lineAddr  = lineAddr;
                mshr[i].pmc       = 0.0;
                mshr[i].issueTime = cycle;
                return (int32_t)i;
            }
        }
        return -1;  // No free MSHR entry
    }
    
    double getMSHRPMC(int32_t mshrIdx) {
        assert(mshrIdx >= 0 && (uint32_t)mshrIdx < numMSHRs);
        assert(mshr[mshrIdx].valid);
        return mshr[mshrIdx].pmc;
    }
    
    void deallocateMSHR(int32_t mshrIdx) {
        assert(mshrIdx >= 0 && (uint32_t)mshrIdx < numMSHRs);
        mshr[mshrIdx].valid = false;
        mshr[mshrIdx].pmc   = 0.0;
    }
    
    // Event-driven PMC integration between lastGlobalUpdateCycle and currentCycle
    void updatePMC(uint64_t currentCycle) {
        if (currentCycle <= lastGlobalUpdateCycle) return;

        uint64_t delta = currentCycle - lastGlobalUpdateCycle;
        lastGlobalUpdateCycle = currentCycle;

        // Update NoNewAccess flags based on lastAccessCycle + baseAccessCycles
        for (uint32_t x = 0; x < numCores; x++) {
            if (currentCycle > lastAccessCycle[x] + baseAccessCycles)
                noNewAccess[x] = true;
            else
                noNewAccess[x] = false;
        }

        // Accumulate PMC proportionally to delta for pure-miss cycles
        for (uint32_t x = 0; x < numCores; x++) {
            if (!noNewAccess[x]) continue;

            // Count outstanding misses for core x
            uint32_t Nx = 0;
            for (uint32_t i = 0; i < numMSHRs; i++) {
                if (mshr[i].valid && mshr[i].coreId == x) Nx++;
            }
            if (Nx == 0) continue;

            double incrPerCycle = (Nx <= 64) ? divisionLUT[Nx] : (1.0 / Nx);
            double totalIncr    = incrPerCycle * (double)delta;

            // Add to all misses from this core
            for (uint32_t i = 0; i < numMSHRs; i++) {
                if (mshr[i].valid && mshr[i].coreId == x) {
                    mshr[i].pmc += totalIncr;
                }
            }
        }
    }
};

#endif  // PMC_TRACKER_H_
