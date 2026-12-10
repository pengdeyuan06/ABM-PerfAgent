# Performance Analysis 04: Amdahl's Law, FFI Boundary Overhead & When Native C++ Offloading Backfires

## 1. Profiler Diagnostic Signatures
Before proposing a C++ / Cython / Rust rewrite of any function or module:
- Compute the exact fraction $p$ of **simulation-only** time spent inside the target region.
- Inspect whether the Python code already delegates heavy math to C libraries (`math.log`, `math.exp`, `numpy` ufuncs, `heapq` C module).

## 2. Quantitative Amdahl Decision Table
End-to-end speedup is strictly bounded by Amdahl's Law:
$$S_{\text{max}}(p, s) = \frac{1}{(1 - p) + p / s}$$

| Hotspot Share $p$ | Local Speedup $s = 4\times$ | Local Speedup $s = \infty$ | Engineering Verdict |
| :---: | :---: | :---: | :--- |
| $0.05\%$ ($0.0005$) | $1.0004\times$ | $1.0005\times$ | **HARD SKIP** — FFI marshaling will cause negative speedup |
| $1.0\%$ ($0.01$) | $1.0076\times$ | $1.0101\times$ | **HARD SKIP** — below measurement noise floor |
| $5.0\%$ ($0.05$) | $1.0390\times$ | $1.0526\times$ | **DO NOT PORT TO C++** — only trivial zero-overhead Python cleanups |
| $20.0\%$ ($0.20$) | $1.1765\times$ | $1.2500\times$ | Worth algorithmic optimization; C++ only if low marshaling cost |
| $50.0\%$ ($0.50$) | $1.6000\times$ | $2.0000\times$ | High ROI target |
| $90.0\%$ ($0.90$) | $3.0769\times$ | $10.0000\times$ | **PRIMARY TARGET** — optimize here first! |

## 3. Hidden Tax of Crossing the Python/C++ Boundary (Why Partial Native Porting Regresses)
Porting a single leaf formula (such as an agent pricing equation) from Python to C++ via `pybind11` or `ctypes` introduces four fixed costs on **every single step**:
1. **PRNG & State Extraction in Python**: To preserve determinism, random draws and agent attributes are read from Python objects.
2. **Buffer Packing & Validation**: Converting Python floats/ints into contiguous C structs or NumPy buffers (`draw_pack_s` can easily reach **10%–20%** of total runtime!).
3. **FFI Call & GIL Management**: Crossing Python→C++→Python per small batch.
4. **Object Reconstruction**: Wrapping C++ numerical outputs back into Python `Order` / `Action` objects so the existing Python simulation loop can process them.

**Empirical Failure Pattern**: When pure arithmetic inside C++ accounts for $p < 1\%$ (e.g., $p = 0.0444\%$, because Python's `math` module already calls C `libm`), the combined packing + reconstruction tax outweighs the arithmetic gain, causing **15%–20% end-to-end slowdown** ($0.85\times$).

## 4. When Native Offloading Actually Succeeds
Native C++/Cython/Rust rewrites pay off ONLY when you cross the boundary **rarely** and keep the **dominant hot loop ($p > 60\%$)** entirely inside native memory — e.g., migrating the whole shared environment matching/grid loop + state updates together, eliminating per-step Python object reconstruction.

## References & Empirical Provenance

- **Authoritative Sources**:
  - Amdahl, G. M. (1967). *Validity of the single processor approach to achieving large scale computing capabilities*. Proc. AFIPS Spring Joint Computer Conference, 483–485. DOI: `10.1145/1465482.1465560`.
  - pybind11 Contributors. *pybind11 Documentation — Python/C++ Binding & Buffer Protocol*. https://pybind11.readthedocs.io/
- **Empirical Provenance**:
  - **CoreOrder Empirical Study (Parallel Team, SUFE, 2026)**: After resolving the primary order-book bottleneck, porting the agent quoting formula alone to C++ (`pybind11`) yielded a **0.853× slowdown (~17.2% slower)** relative to pure Python serial execution. Phase profiling revealed the native compute region accounted for only **$p = 0.0444\%$** of runtime (Amdahl $4\times$ theoretical ceiling = `1.00033×`), while cross-language input packing and Python object reconstruction added **15.3%** overhead—empirically validating why Amdahl gating must precede any FFI migration.
