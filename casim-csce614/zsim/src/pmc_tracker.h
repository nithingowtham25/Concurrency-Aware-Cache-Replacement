#ifndef PMC_TRACKER_H_
#define PMC_TRACKER_H_

#include <stdint.h>
#include <vector>
#include <cstdint>
#include <cassert>

typedef uint64_t Address; 
// PMC Tracker for cache level
class PMCTracker {
private:
    uint32_t numCores;
    uint32_t numMSHRs;
    
    
    // Per-core tracking
    std::vector<bool> noNewAccess;  // 1 bit per core
    std::vector<uint32_t> lastAccessCycle;  // Track last access cycle per core
    uint32_t baseAccessCycles;  // Base latency for tag lookup (e.g., 10-20 cycles)
    
    // MSHR tracking
    struct MSHREntry {
        bool valid;
        uint32_t coreId;
        Address lineAddr;
        double pmc;  // Accumulated PMC value
        uint64_t issueTime;  // When miss was issued
        
        MSHREntry() : valid(false), coreId(0), lineAddr(0), pmc(0.0), issueTime(0) {}
    };
    
    std::vector<MSHREntry> mshr;
    
    // Lookup table for division (1/N for N=1 to 64)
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
        : numCores(_numCores), numMSHRs(_numMSHRs), baseAccessCycles(_baseAccessCycles) {
        noNewAccess.resize(numCores, false);
        lastAccessCycle.resize(numCores, 0);
        mshr.resize(numMSHRs);
    }
    
    // Called on every cache access (hit or miss)
    void recordAccess(uint32_t coreId, uint64_t cycle) {
        assert(coreId < numCores);
        noNewAccess[coreId] = false;
        lastAccessCycle[coreId] = cycle;
    }
    
    // Allocate MSHR entry for a new miss
    int32_t allocateMSHR(uint32_t coreId, Address lineAddr, uint64_t cycle) {
        for (uint32_t i = 0; i < numMSHRs; i++) {
            if (!mshr[i].valid) {
                mshr[i].valid = true;
                mshr[i].coreId = coreId;
                mshr[i].lineAddr = lineAddr;
                mshr[i].pmc = 0.0;
                mshr[i].issueTime = cycle;
                return i;
            }
        }
        return -1;  // No free MSHR entry
    }
    
    // Get PMC value when miss is served
    double getMSHRPMC(int32_t mshrIdx) {
        assert(mshrIdx >= 0 && mshrIdx < (int32_t)numMSHRs);
        assert(mshr[mshrIdx].valid);
        return mshr[mshrIdx].pmc;
    }
    
    // Deallocate MSHR entry when miss is served
    void deallocateMSHR(int32_t mshrIdx) {
        assert(mshrIdx >= 0 && mshrIdx < (int32_t)numMSHRs);
        mshr[mshrIdx].valid = false;
        mshr[mshrIdx].pmc = 0.0;
    }
    
    // Called every cycle to update PMC (Algorithm 1 from paper)
    void updatePMC(uint64_t currentCycle) {
        // Update NoNewAccess flags
        for (uint32_t x = 0; x < numCores; x++) {
            // If no new access within base access cycles, set NoNewAccess
            if (currentCycle > lastAccessCycle[x] + baseAccessCycles) {
                noNewAccess[x] = true;
            }
        }
        
        // Update PMC for each core
        for (uint32_t x = 0; x < numCores; x++) {
            if (noNewAccess[x]) {
                // Count outstanding misses from core x
                uint32_t Nx = 0;
                for (uint32_t i = 0; i < numMSHRs; i++) {
                    if (mshr[i].valid && mshr[i].coreId == x) {
                        Nx++;
                    }
                }
                
                // Update PMC for all outstanding misses from core x
                if (Nx > 0) {
                    double increment = (Nx <= 64) ? divisionLUT[Nx] : (1.0 / Nx);
                    for (uint32_t i = 0; i < numMSHRs; i++) {
                        if (mshr[i].valid && mshr[i].coreId == x) {
                            mshr[i].pmc += increment;
                        }
                    }
                }
            }
        }
    }
};

#endif  // PMC_TRACKER_H_
