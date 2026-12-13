# Performance Analysis 07: Determinism, IEEE 754 Rounding & Butterfly-Effect Safeguards in ABMs

## 1. Why Microscopic Rounding Errors Break Trajectory Reproducibility
In Multi-Agent Simulations with discrete decision thresholds (matching rules, spatial selection, extinction/bankruptcy cutoffs):
- **IEEE-754 Floating-Point Non-Associativity**: Finite-precision rounding means algebraically equivalent expressions—such as $(a + b) + c$ vs. $a + (b + c)$, or $(a / b) / (c / d)$ vs. $(a / c) \times (d / b)$—can differ by **1 ULP** ($\approx 10^{-16}$ for `float64`).
- **Threshold Amplification (Butterfly Effect)**: If a 1-ULP difference flips even one discrete branch condition at step $t$, that agent makes a different choice, altering shared environment state and triggering exponential trajectory divergence over subsequent steps.

## 2. Five Mandatory Determinism Invariants for Algorithmic Refactoring
1. **Exact PRNG Consumption Sequence (RNG–Compute Decoupling)**:
   - Never reorder, coalesce, or elide calls to `random.Random` / `numpy.random.Generator`.
   - Preserve stochastic draws even on 1-element candidate lists unless proven to leave PRNG state identical.
2. **Exact Expression & Tolerance Preservation**:
   - Preserve exact floating-point evaluation order in threshold comparisons, approximate-equality checks, and decision formulas.
   - Hoisting an **identical** immutable sub-expression out of a loop (evaluating the exact same operands with the exact same operator once at initialization) is bit-identical; algebraically rewriting division/multiplication order is **not** guaranteed bit-identical.
   - Do not apply nonlinear monotonic transformations (e.g., squaring distances) inside relative-tolerance comparisons (`math.isclose`), because relative tolerance changes under nonlinear scaling.
3. **Canonical Iteration Order**:
   - Never iterate over an unordered `set` for actions, tie-breaking, or log emission. Always iterate over insertion-ordered sequences (`list`, `tuple`, `dict`) or canonically sorted keys.
   - Pin `PYTHONHASHSEED=0` and single-threaded BLAS environment variables across subprocess runs.
4. **Logical vs. Physical Data Structure Equivalence**:
   - Changing an internal layout (e.g., binary heap array permutation) preserves deterministic simulation semantics if and only if the observable logical output sequence (e.g., strict total-order pop sequence) is invariant.
5. **Tiered Verification Awareness**:
   - **Tier 0 (Strict Bit-Exact, default for algorithmic refactors)**: Step-by-step `float.hex()` state, DataCollector records, environment grids, and full PRNG state match—a zero-false-positive sufficient condition guaranteeing identical multi-seed statistical distributions.
   - **Tier 1/2 (Future SIMD/GPU/Approximate Extensions)**: ULP-bounded or multi-seed statistical ensemble equivalence (e.g., KS/Wasserstein tests + conservation invariants) when controlled floating-point reassociation is intentionally permitted by contract.

## References

- IEEE Computer Society (2019). *IEEE Std 754-2019: IEEE Standard for Floating-Point Arithmetic*. DOI: `10.1109/IEEESTD.2019.8766229`.
- Goldberg, D. (1991). *What Every Computer Scientist Should Know About Floating-Point Arithmetic*. ACM Computing Surveys, 23(1), 5–48. DOI: `10.1145/103162.103163`.
- Python Software Foundation. *`PYTHONHASHSEED` & `random.Random.getstate()` Documentation*. https://docs.python.org/3/using/cmdline.html#envvar-PYTHONHASHSEED
