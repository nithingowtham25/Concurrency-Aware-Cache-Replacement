# CARE - Concurrency-Aware Enhanced Lightweight Cache Management
**Course: CSCE 614 – Computer Architecture**
```
Contributors: Nithin Gowtham Saravanan, Dhanush Adithya Lakkapuram Ragupathy, Saivarshan Sridharan
```

---

## 1. Project Overview
This project implements the **CARE (Concurrency-Aware Enhanced Lightweight)** cache replacement policy within the ZSim simulator. Conventional replacement policies like LRU, and SRRIP, primarily focus on data locality (reducing the total number of misses). However, in modern multi-core processors with high memory-level parallelism (MLP), not all cache misses are equally harmful.

**CARE** distinguishes between:
*   **Concurrent/Overlapped Misses:** Misses that occur in parallel with other accesses, hiding their latency.

*   **Pure Misses:** Misses that cause the core to stall completely without any overlapping useful work.

This project aims to improve system performance (IPC) by prioritizing the retention of cache blocks that are likely to cause expensive "pure misses" while evicting blocks that cause cheap, overlapped misses.

## 2. Key Concepts & Architecture

### 2.1 Pure Miss Contribution (PMC)
We implemented the PMC metric to quantify the true cost of a cache miss. PMC measures the fraction of cycles a miss spends stalling the core (Pure Miss Cycles) versus cycles hidden by other accesses.

**Calculation:** For every cycle where no new access occurs (indicated by the `NoNewAccess` bit), the cost is distributed among all outstanding misses (N_x) in the MSHR.

### 2.2 CARE Framework Components
The implementation consists of four main components:

1.  **PMC Measurement Logic (PML):** Tracks hit/miss overlap per core and accumulates PMC values in the MSHR entries.
2.  **Dynamic Threshold Reconfiguration (DTRM):** A mechanism that dynamically adjusts thresholds to quantize raw PMC values into a 2-bit PMCS (Pure Miss Contribution State).
3.  **Signature History Table (SHT) & Predictor:**
    *   **Note:** While the original paper uses the Program Counter (PC), our implementation uses the **Cache Line Address** to generate the signature because ZSim does not propagate PC traces to the LLC replacement policy.
    *   This signature indexes the history table to learn **Reuse Confidence (RC)** and **PMC Degree (PD)**.
4.  **Eviction Priority Value (EPV):**
    *   A 2-bit metadata field assigned to every cache line.
    *   **EPV 0:** Protected (High Reuse / High Cost).
    *   **EPV 3:** Eviction Candidate (Low Reuse / Low Cost).

## 3. Implementation Details
The policy was integrated into ZSim’s source files with an inclusive hierarchy.

### Modified and Added Files
The following files were modified to implement the CARE logic:

*   **`care_repl.cpp`**: Implements the core replacement logic, including SHT updates and EPV assignment.
*   **`memory_hierarchy.h`**: Updated headers to support new CARE data structures.
*   **`pmc_tracker.h` / `pmc_tracker.cpp`**: Handles the PMC calculation logic and tracks active misses.
*   **`cache.cpp`**: Modified the cache access method to trigger CARE policy checks and initialized the PMC tracker.
*   **`cache.h`**: Included `pmc_tracker` definitions.
*   **`init.cpp`**: Initialized `care_repl.cpp`
## 4. Repository Structure
```text
Term-Project-38/
│
├── zsim/
│   ├── src/
│   │   ├── care_repl.h          # CARE replacement policy
│   │   ├── pmc_tracker.cpp      # PMC measurement module
│   │   ├── pmc_tracker.h
│   │   ├── cache.h
│   │   ├── cache.cpp
│   │   ├── init.cpp
│   │   └── memory_heirarchy.h
│   │
│   ├── configs/project
│   │   ├── LRU/
│   │   ├── LFU/
│   │   ├── SRRIP/
│   │   └── CARE/
│   │
│   ├── outputs/project
│   │   ├── LRU/
│   │   ├── LFU/
│   │   ├── SRRIP/
│   │   └── CARE/
│   │   └── data_extract.py
│   │   └── graph_extract.py
│   │   └── results_analysis.xlsx  #excel sheet contains the processed results with graphs
│             
│
└── README.md

```
## 5. How to Run

### Environment Setup

To set up the Python environment for the first time, run the below commands after cloning the repository into your local system.
```
$ cd Term-Project-13---Repository/casim-csce614
$ python3 -m venv venv
$ source venv/bin/activate
$ pip install scons
```


### Initializing ZSim
**1. Unzip benchmark files:**
```
zip -F benchmarks.zip --out single-benchmark.zip && unzip single-benchmark.zip && mkdir benchmarks/parsec-2.1/inputs/streamcluster
```

**2. Compile ZSim:**
```
$ source setup_env
$ cd zsim
$ scons -j4
```

### Reproducing Experiments
To run a single benchmark and generate new data 
```
$ ./projectrunscript <suite> <benchmark> <repl_policy>
```
To run the full suite of benchmarks and generate new data 
```
$ python3 automate.py
```

### Output Directory and Graph generation
```
$ /Term-Project-13---Repository/casim-csce614/zsim/outputs/project/
```
Navigate to this directory where all our outputs are generated and stored and run the below commands to generate graphs of the all the policy's performance.
```
$ cd outputs/project/
$ python3 data_extract.py
$ python3 graph_generate.py
```
These commands will generate two folders `processed_data` and `results_graphs`. Inside the `results_graphs` directory all comparison graphs can be found. 


## 6. References
* "CARE: A Concurrency-Aware Enhanced Lightweight Cache Management Framework", HPCA 2023.
* ”High Performance Cache Replacement Using Re-Reference Interval Prediction (RRIP)”, ISCA, 2010."
*   **Tools:** ZSim Simulator.
