# Performance Analysis 08: Diagnostic Decision Tree & Rigorous Paired Benchmarking Protocol

## 1. End-to-End Performance Diagnosis Playbook

Use this structured decision tree whenever analyzing a simulation-only `cProfile` report:

| Observed Profiler Symptom | Probable Root Cause | High-ROI Deterministic Refactor | Must-Check Invariant |
| :--- | :--- | :--- | :--- |
| `heapify` + massive `__lt__`/`__gt__` calls (>30% cumtime) | Full $O(n)$ heap rebuild after popping $k \ll n$ items | Incremental `heapq.heappush` ($O(k \log n)$) or adaptive threshold | Unique priority total order; compare logical sorted heap |
| `<method 'remove' of 'list'>` + massive `__eq__` calls (>15% cumtime) | $O(m \cdot n)$ loop removal of expired/dead entities | Single-pass `set`-ID comprehension filter ($O(m+n)$) + single `heapify` if heap | Exact surviving order & emitted log order |
| `get_neighborhood` / `_neighborhood` / `CellCollection` (>15% cumtime) | Recomputing static grid neighborhoods & wrapper objects every tick | Lazy memoization cache keyed by `(coord, radius, include_center)` returning immutable `tuple` | Exact original neighbor iteration order for `random.choice` |
| `property_layer:getter` / `is_empty` / descriptor calls (>10% cumtime) | High-frequency Python property wrapper overhead in inner loop | Direct underlying 2D NumPy array indexing (`layer.data[x, y]`) + local variable binding | Read-only semantics & exact coordinate `(x, y)` indexing |
| Pure Python utility/distance helpers called $10^5$+ times (`calculate_welfare`, `get_distance`) | Recomputing immutable agent constants + duplicate candidate passes | Precompute constant derived weights in `__init__`; single-pass `(candidate, metric)` evaluation | Bit-identical IEEE 754 operations & exact `math.isclose` inputs |
| `agent_decision` < 5% of self-time | Bottleneck lies elsewhere (Amdahl ceiling < 1.04×) | **SKIP** C++/threading on agent math; redirect focus to `environment_state` or inter-seed sweep | — |
| Multi-seed sweep latency dominates wall time | Serial execution of independent Monte Carlo seeds | `ProcessPoolExecutor.map` across `(config, seed)` with single-threaded BLAS env | Identical per-seed hex trajectories vs. serial |

## 2. Rigorous Seed-Stratified Paired Benchmarking (Kalibera & Jones)
1. **Strict Separation of Trace Verification and Timing**: Never measure speed while recording per-step snapshots or `cProfile` hooks.
2. **Paired Alternating Blocks per Seed**: For each random seed $s \in \{s_1, \dots, s_S\}$, run $R$ paired blocks alternating `(baseline, candidate)` and `(candidate, baseline)` to cancel CPU turbo-boost decay and OS scheduling jitter.
3. **Seed-Stratified Aggregation**:
   - Within each seed, compute median log-speedup $L_s = \text{median}_r \ln(t_{\text{base}, s, r} / t_{\text{cand}, s, r})$.
   - Compute equal-weight mean across seeds $\bar{L} = \frac{1}{S}\sum_s L_s$, reporting point speedup $e^{\bar{L}}$ and a **seed-level Bootstrap 95% confidence interval**.
4. **Statistical Acceptance Gate**:
   - **ACCEPT** only if determinism is 100% PASS **and** 95% CI lower bound $> 1.03\times$.
   - **REJECT & ROLLBACK** if 95% CI upper bound $< 0.98\times$ (confirmed regression) or spans $1.00\times$ (no reliable gain), recording the negative result as a Layer-3 dynamic memory card.

## References & Empirical Provenance

- **Authoritative Sources**:
  - Kalibera, T., & Jones, R. E. (2013). *Rigorous Benchmarking in Reasonable Time*. Proc. ACM SIGPLAN International Symposium on Memory Management (ISMM '13), 63–74. DOI: `10.1145/2464157.2464160`.
  - Python Software Foundation. *The Python Profilers (`cProfile` & `pstats`)*. https://docs.python.org/3/library/profile.html
- **Empirical Provenance**:
  - **CoreOrder & ABM-PerfAgent Empirical Protocol (Parallel Team, SUFE, 2026)**: Separating full-state validation traces from timing runs, profiling strictly inside the simulation loop (excluding Python/NumPy/Mesa import noise), and using seed-stratified alternating paired blocks with seed-level Bootstrap 95% confidence intervals produced tight, reproducible speedups across both x86 and Apple M5 platforms (`16.70×` deep-book simulation / `4.72×` 100-run M5 sweep on CoreOrder; `4.67×` `[4.552, 4.782]` on PAMS dual-optimization; `1.45×` `[1.447, 1.449]` on official Mesa 3.5.4 `SugarscapeG1mt`).
