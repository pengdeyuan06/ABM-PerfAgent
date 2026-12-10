# Performance Analysis 06: Cache Spatial Locality, AoS vs. SoA & SIMD Auto-Vectorization Reality Check

## 1. Cache Line Geometry & Data Alignment Theory
Modern x86/ARM CPUs fetch memory from DRAM/L3/L2 into L1d cache in **64-byte cache lines** (holding 8 IEEE 754 `double` values at 8-byte natural alignment):
- **AoS (Array of Structures)**: Each agent/entity record stores all fields contiguously (e.g., 112 B stride). Reading the same field across 8 consecutive entities touches **8 separate cache lines** (low spatial locality for single-column scans).
- **SoA (Structure of Arrays)**: Each field resides in its own contiguous array (8 B stride). Reading 8 aligned values of one field touches only **1 cache line**, theoretically enabling **SIMD vector instructions** (AVX2/AVX-512/NEON) to process 2–8 entities per instruction (data-level parallelism).

## 2. Why SoA Frequently Fails to Deliver Speedup in Real Simulations
End-to-end benchmarks often measure **0.97×–1.00×** (no gain or slight regression) when switching a simulation kernel from AoS to SoA. Always diagnose the following three root causes using compiler optimization reports (`-fopt-info-vec-missed`) and disassembly (`objdump -d`):

1. **External Scalar Math Library Calls Block Auto-Vectorization**:
   - Formulas using `log()`, `exp()`, `pow()`, or `sqrt()` with errno checks compile into external PLT calls (`call <log@plt>`, `call <exp@plt>`).
   - Because the compiler cannot inline or widen an opaque scalar library call across SIMD lanes without a vector math library (`libmvec`, `SLEEF`, `xsimd`), it **aborts cross-record auto-vectorization** and falls back to scalar execution!
2. **Control Dependence from Conditional Branches**:
   - `if/else` branches inside the per-agent loop (e.g., regime switches, margin modes, early returns) introduce control hazards that inhibit SIMD predication unless explicitly converted to branchless masked operations.
3. **Multi-Field Scalar Dilution**:
   - Once forced into scalar per-record execution, computing one agent's decision reads 8–12 distinct fields simultaneously. Under SoA, those fields sit in 8–12 separate arrays (putting pressure on hardware stream prefetchers and L1 cache sets), whereas under AoS all fields of the current agent live together in 1–2 cache lines!

## 3. Practical Engineering Rule
- **Do NOT blindly rewrite AoS → SoA expecting automatic SIMD**.
- Only adopt SoA when:
  1. The kernel accounts for a large Amdahl fraction ($p > 25\%$); AND
  2. You confirm via compiler vectorization reports or disassembly that vector instructions (`vaddpd`, `vmulpd`, `fmla`) are actually emitted (using vector math libraries if `log`/`exp` are present), OR that a pure single-column sweep dominates memory bandwidth.

## References & Empirical Provenance

- **Authoritative Sources**:
  - Gruber, B. M., Amadio, G., Blomer, J., Matthes, A., Widera, R., & Bussmann, M. (2023). *LLAMA: The Low-Level Abstraction for Memory Access*. Software: Practice and Experience, 53(1), 115–141. DOI: `10.1002/spe.3077`.
  - GNU Project. *GCC Auto-Vectorization & Diagnostic Flags (`-fopt-info-vec-missed`)*. https://gcc.gnu.org/projects/tree-ssa/vectorization.html
- **Empirical Provenance**:
  - **CoreOrder Empirical Study (Parallel Team, SUFE, 2026)**: Comparing 112 B AoS records against 8 B-strided SoA arrays (aligned to 64 B cache lines) across deep-book and multi-market workloads yielded SoA/AoS speed ratios of **0.971×–0.998×** (no reliable gain). Inspecting GCC 13.3 disassembly (`objdump`) directly revealed external scalar library calls (`call <log@plt>`, `call <exp@plt>`) and conditional branches inside the loop body, which blocked cross-record SIMD auto-vectorization and caused multi-column scalar access dilution.
