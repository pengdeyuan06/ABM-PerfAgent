# Performance Analysis 06: Cache Spatial Locality, AoS vs. SoA & SIMD Auto-Vectorization Reality Check

## 1. Cache Line Geometry & Data Alignment Theory
Modern x86/ARM processors fetch memory into L1d cache in **64-byte cache lines** (holding 8 IEEE-754 `double` values at natural 8-byte alignment):
- **AoS (Array of Structures)**: All fields of one entity reside contiguously in one struct. Scanning a single field across 8 consecutive entities touches up to **8 separate cache lines** when struct stride exceeds 64 bytes (lower spatial locality for single-column sweeps).
- **SoA (Structure of Arrays)**: Each field resides in its own contiguous typed array (8-byte stride for `double`). Reading 8 aligned values of one field touches only **1 cache line**, theoretically enabling **SIMD vector instructions** (AVX2/AVX-512/NEON) to process multiple entities per instruction.

## 2. Why SoA Conversions Frequently Fail to Deliver Net Speedup
Switching a simulation kernel from AoS to SoA often yields negligible gain or slight regression unless the entire execution path actually vectorizes. Always verify with compiler vectorization diagnostics (`-fopt-info-vec-missed` / `-Rpass-missed=loop-vectorize`) and disassembly:

1. **Opaque Scalar Math Library Calls Block Auto-Vectorization**:
   - Transcendental functions (`log`, `exp`, `pow`) with standard errno/IEEE semantics compile to external scalar library calls when no vector math library (`libmvec`, `SLEEF`, `xsimd`) is linked, forcing the compiler to **abort SIMD auto-vectorization** and fall back to scalar per-entity loops.
2. **Control Dependence from Data-Dependent Branches**:
   - Complex `if/else` branches inside per-entity loops inhibit SIMD predication unless transformed into branchless masked arithmetic.
3. **Multi-Field Scalar Locality Loss**:
   - When execution falls back to scalar per-entity mode, computing one entity's update reads many distinct fields at once. Under SoA, those fields sit across many separate arrays (increasing stream-prefetcher and cache-set pressure), whereas AoS keeps one entity's working fields packed into 1–2 adjacent cache lines.

## 3. Practical Engineering Rule
- Do not blindly rewrite AoS $\to$ SoA assuming automatic SIMD acceleration.
- Adopt SoA only when:
  1. The numeric kernel dominates total runtime ($p > 25\%$); AND
  2. Compiler vectorization reports / disassembly confirm actual SIMD instruction emission (or profiling confirms a bandwidth-bound single-column sweep).

## References

- Gruber, B. M., Amadio, G., Blomer, J., Matthes, A., Widera, R., & Bussmann, M. (2023). *LLAMA: The Low-Level Abstraction for Memory Access*. Software: Practice and Experience, 53(1), 115–141. DOI: `10.1002/spe.3077`.
- GNU Project. *GCC Auto-Vectorization & Diagnostic Flags (`-fopt-info-vec-missed`)*. https://gcc.gnu.org/projects/tree-ssa/vectorization.html
- Drepper, U. (2007). *What Every Programmer Should Know About Memory*. Red Hat, Inc.
