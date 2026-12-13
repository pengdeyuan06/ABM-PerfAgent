# Performance Analysis 04: Amdahl's Law, FFI Boundary Overhead & When Native Offloading Backfires

## 1. Profiler Diagnostic Signatures
Before proposing a C++ / Cython / Rust rewrite of any function or module:
- Measure the exact fraction $p$ of **simulation-only** time reachable from the target region (excluding interpreter startup and import time).
- Check whether the Python code already delegates heavy numerical primitives to compiled C libraries (`math` / `libm`, `numpy` ufuncs, C-backed `heapq`).

## 2. Quantitative Amdahl Decision Table
End-to-end speedup is strictly bounded by Amdahl's Law:
$$S_{\text{max}}(p, s) = \frac{1}{(1 - p) + p / s}$$

| Reachable Hotspot Share $p$ | Local Speedup $s = 4\times$ | Local Speedup $s = \infty$ | Engineering Verdict |
| :---: | :---: | :---: | :--- |
| $< 1\%$ | $< 1.008\times$ | $< 1.010\times$ | **HARD SKIP** — FFI/marshaling overhead will dominate |
| $5\%$ | $1.039\times$ | $1.053\times$ | **DO NOT PORT TO NATIVE** — low ROI; avoid boundary overhead |
| $20\%$ | $1.177\times$ | $1.250\times$ | Algorithmic cleanup worthwhile; native offload only if zero-copy |
| $50\%$ | $1.600\times$ | $2.000\times$ | High-ROI algorithmic optimization target |
| $90\%$ | $3.077\times$ | $10.000\times$ | **PRIMARY TARGET** — optimize here first |

## 3. Hidden Tax of Crossing the Python/Native Boundary (Why Partial Porting Regresses)
Porting a single leaf formula from Python to native C/C++ via `pybind11` or `ctypes` incurs four fixed per-step taxes:
1. **State & PRNG Extraction in Python**: Reading attributes and deterministic random draws out of Python objects.
2. **Buffer Packing & Validation**: Copying Python scalars into contiguous C structs or typed array buffers on every tick.
3. **FFI Dispatch & GIL Transition**: Crossing Python → Native → Python on small per-step batches.
4. **Object Reconstruction**: Wrapping native numerical outputs back into Python domain objects for downstream simulation steps.

**General Failure Mode**: When the pure arithmetic kernel represents only a tiny fraction of total simulation time (especially when Python already calls C `libm`), the boundary packing and object-reconstruction tax exceeds the arithmetic savings, yielding **net negative speedup ($< 1.0\times$)**.

## 4. When Native Offloading Actually Succeeds
Native C++/Cython/Numba/Rust migration pays off ONLY when boundary crossings are rare and a **dominant hot loop ($p > 60\%$)**—along with its persistent state representation—migrates together into contiguous native memory, eliminating per-step Python object marshaling.

## References

- Amdahl, G. M. (1967). *Validity of the single processor approach to achieving large scale computing capabilities*. Proc. AFIPS Spring Joint Computer Conference, 483–485. DOI: `10.1145/1465482.1465560`.
- pybind11 Contributors. *pybind11 Documentation — Python/C++ Binding & Buffer Protocol*. https://pybind11.readthedocs.io/
- Williams, S., Waterman, A., & Patterson, D. (2009). *Roofline: An Insightful Visual Performance Model for Multicore Architectures*. Communications of the ACM, 52(4), 65–76.
