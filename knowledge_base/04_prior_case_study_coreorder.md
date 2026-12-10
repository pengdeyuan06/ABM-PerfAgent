# Prior Case Study (Optional Cross-Project Transfer): CoreOrder Empirical Findings ("一正三反")

> **Leakage Control Notice**: Keep this file **OUT** of the RAG Knowledge Base when running strict zero-prior blind evaluation on PAMS. Include it ONLY when demonstrating **Cross-Project Knowledge Transfer** (transferring historical financial-ABM lessons from CoreOrder to an unseen spatial ABM framework such as Mesa). Contains **zero** spatial-ABM or Mesa-specific content.

## Empirical Summary (Parallel Team, SUFE, 2026 — https://github.com/DengJunxian/CoreOrder)

1. **[Positive] Algorithmic Work Reduction Dominates Pipeline IPC**:
   - In a deep priority-queue double-auction workload ($n_{\text{median}} = 1{,}061$, $k_{\text{median}} = 2$), replacing $O(n)$ full-side `heapify` with $O(k \log n)$ incremental `heappush` cut comparisons by **98.8%** (`7,955,141 → 93,115`) and delivered **16.70×** simulation-phase speedup (`4.72×` on a 100-run Apple M5 sweep, `166.61s → 35.28s`).
   - Hardware PMU counters (`perf`) showed IPC dropped to **79.4%** of baseline (`4.194 → 3.331`), yet retired instructions ($IC$) dropped by **67.2%**, reducing cumulative CPU cycles by **58.7%**.
2. **[Counter-Example 1] FFI Overhead Beats Tiny Native Speedups (Amdahl Trap)**:
   - Porting a leaf quoting formula ($p = 0.0444\%$, Amdahl $4\times$ ceiling `1.00033×`) to C++ (`pybind11`) regressed end-to-end speed to **0.853×** (~17% slower) due to 15.3% input-packing and Python object-reconstruction overhead.
3. **[Counter-Example 2] Intra-Step Barrier Starves Fine-Grained Threads**:
   - Running 4 Taskflow worker threads on an online 256-row batch (grain 128 → 2 tasks) regressed to **0.934×** vs. single-threaded C++. Offline fixed-input replay proved the mechanism works only past a much larger grain (`0.768×` at 2,048 rows → `1.200×` at 4,096 rows → `1.629×` at 8,192 rows).
4. **[Counter-Example 3] Scalar Math PLT Calls & Branches Block SIMD Auto-Vectorization**:
   - Switching AoS (112 B) to SoA (8 B, 64 B aligned) yielded **0.971×–0.998×**. GCC 13.3 disassembly revealed `call <log@plt>`, `call <exp@plt>`, and conditional branches blocking auto-vectorization.
5. **[Determinism Discipline]**:
   - Strict RNG–Compute decoupling and step-by-step full-state verification passed **485/485** runs on x86 and **100/100** cross-ISA trajectories on Apple M5.
