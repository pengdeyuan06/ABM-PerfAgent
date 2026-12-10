# Performance Analysis 07: Determinism, IEEE 754 Rounding & Butterfly-Effect Safeguards in ABMs

## 1. Why Microscopic Rounding Errors Destroy Scientific ABM Reproducibility
In Multi-Agent Simulations with discrete decisions (limit-order price matching, spatial cell selection, starvation/bankruptcy thresholds):
- **IEEE 754 Floating-Point Non-Associativity**: Addition/subtraction requires exponent alignment, mantissa normalization, and rounding. Consequently, $(a + b) + c$ and $a + (b + c)$—or algebraic rearrangements like `a / b * c` vs. `a * (c / b)`—can differ by 1 ULP ($\approx 10^{-16}$).
- **Threshold Amplification (Butterfly Effect)**: If a 1-ULP shift flips a boundary check (`expected_price > market_price`, `math.isclose(w, max_w)`, `energy <= 0`), one agent trades or moves differently at step $t$. Because agents interact through a shared environment, that single discrete flip alters prices/occupancy for every neighbor at step $t+1$, diverging exponentially within 10–30 steps.

## 2. Five Mandatory Determinism Invariants for Any Optimization Patch
1. **Exact PRNG Consumption Sequence (RNG–Compute Decoupling)**:
   - Never reorder, coalesce, or skip calls to `random.Random` / `numpy.random.Generator`.
   - Even `random.choice([single_elem])` must still be called (or verified to consume zero/identical entropy) so the PRNG internal state remains bit-identical at step end.
2. **Exact Expression & Tolerance Preservation**:
   - Preserve exact floating-point operation ordering inside `math.isclose`, threshold comparisons, and utility/pricing formulas.
   - Precomputing an identical sub-expression (e.g., `a_ratio = m1 / (m1 + m2)` computed once in `__init__` instead of every call) IS bit-identical because the exact same division inputs produce the exact same IEEE 754 double!
   - Conversely, replacing `math.sqrt(dx**2 + dy**2)` inside `math.isclose(..., rel_tol=1e-2)` with `dx*dx + dy*dy` is **NOT** equivalent because relative tolerance scales nonlinearly under squaring.
3. **Canonical Iteration Order**:
   - Never rely on `set` iteration order for decisions, candidate selection, or log generation. Always iterate over insertion-ordered `list`/`tuple`/`dict` or canonically sorted sequences.
   - Pin `PYTHONHASHSEED=0` across all subprocess runs.
4. **Logical vs. Physical Data Structure Equivalence**:
   - Replacing `heapify` with `heappush` changes internal array slots (physical layout) while keeping the exact popped priority stream (logical equivalence) provided priorities are strictly unique.
5. **Step-by-Step Full-State Verification**:
   - Never validate an ABM optimization by eyeballing summary plots alone. Always verify step-by-step macro metrics, micro agent/event logs, full logical environment state, and final PRNG state hashes—and report exact `first_divergence_step` upon any mismatch.

## References & Empirical Provenance

- **Authoritative Sources**:
  - IEEE Computer Society (2019). *IEEE Std 754-2019: IEEE Standard for Floating-Point Arithmetic*. DOI: `10.1109/IEEESTD.2019.8766229`.
  - Goldberg, D. (1991). *What Every Computer Scientist Should Know About Floating-Point Arithmetic*. ACM Computing Surveys, 23(1), 5–48. DOI: `10.1145/103162.103163`.
  - Hirano, M., Takata, R., & Izumi, K. (2023). *PAMS: Platform for Artificial Market Simulations*. arXiv:2309.10729. DOI: `10.48550/arXiv.2309.10729`.
  - Chiarella, C., & Iori, G. (2002). *A simulation analysis of the microstructure of double auction markets*. Quantitative Finance, 2(5), 346–353. DOI: `10.1088/1469-7688/2/5/303`.
- **Empirical Provenance**:
  - **CoreOrder Empirical Study (Parallel Team, SUFE, 2026)**: Enforcing strict RNG–Compute decoupling and independent-process step-by-step full-state verification (trading events, step prices, accounts, logical order books, and PRNG state) passed **485/485** candidate runs on x86 and **100/100** parameter-sweep trajectories on Apple M5 (x86 CISC → ARM RISC cross-ISA portability). In ABM-PerfAgent fault-injection tests, a single off-by-one expiration boundary immediately triggered a deterministic catch at `first_divergence_step=6, channel=expirations`.
