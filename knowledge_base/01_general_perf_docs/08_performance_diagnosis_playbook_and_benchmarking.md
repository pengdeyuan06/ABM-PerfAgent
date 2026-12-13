# Performance Analysis 08: Diagnostic Hypothesis Framework & Rigorous Paired Benchmarking Protocol

## 1. General Diagnostic Hypothesis Checklist

Whenever analyzing a simulation-only profile report (including editable call-site attribution and 4-phase breakdown), follow a quantitative hypothesis-first workflow rather than guessing micro-optimizations:

| Diagnostic Dimension | Profiler Evidence to Inspect | General Engineering Questions to Ask | Determinism Invariants to Audit |
| :--- | :--- | :--- | :--- |
| **Amdahl Editable Cut** | `editable_subtree_share_pct` & `editable_amdahl_4x_ceiling` | Is the reachable editable share high enough ($> 5\%$–$10\%$) to justify refactoring? Should we skip or lift to cross-seed parallelism? | N/A (Gate decision) |
| **Asymptotic Container Work** | Linear scans (`remove`/`index`/`in`), repeated rebuilds (`heapify`), quadratic concatenation | Can $O(m \cdot n)$ or $O(n)$ rebuilds be reduced to $O(m + n)$ or $O(k \log n)$ via hash indexing or incremental updates? | Surviving order, strict total order, log emission order |
| **Redundant Spatial / Topology Queries** | Repeated neighborhood lookups, wrapper allocations, all-agent scans | Is the topology static enough for lazy memoization, or can occupancy/counts be maintained incrementally in $O(1)$? | Exact traversal & tie-breaking order before PRNG choice |
| **Python Object / Boxing Overhead** | Descriptor/property indirection, boxed scalar math inside Python loops, repeated invariant recomputation | Can immutable derived constants be hoisted or read-only buffers synchronized once per tick without breaking write semantics? | Bit-identical IEEE-754 evaluation order & DataCollector parity |
| **Boundary & Concurrency Granularity** | Small per-step batch sizes behind sync barriers; low arithmetic share | Does FFI packing or thread barrier latency exceed serial compute? Should multi-core scaling happen across independent random seeds instead? | Independent per-seed PRNG streams & single-threaded BLAS |

## 2. Rigorous Seed-Stratified Paired Benchmarking (Kalibera & Jones)
1. **Strict Separation of Trace Verification and Timing**: Never measure execution time while recording step-by-step snapshots or running `cProfile` hooks; run `gc.collect()` before timing the simulation loop and exclude one-time module import noise.
2. **Paired Alternating Blocks per Seed**: For each random seed $s \in \{s_1, \dots, s_S\}$, run $R$ paired blocks alternating `(baseline, candidate)` and `(candidate, baseline)` to cancel CPU turbo-boost decay and OS scheduling jitter.
3. **Statistically Valid 95% Confidence Intervals**:
   - Compute paired log-speedup $L_{s, r} = \ln(t_{\text{base}, s, r} / t_{\text{cand}, s, r})$ for every block.
   - **Large seed count ($S \ge 6$)**: Use **two-level hierarchical bootstrap** (resampling seeds with replacement, then resampling paired repeats within each sampled seed) to preserve both cross-seed and within-seed variance.
   - **Small seed count ($2 \le S < 6$)**: Avoid seed-level percentile bootstrap (which mathematically degenerates to the sample range `[min, max]` with only 50%–75% true coverage for $S \in \{2, 3\}$); use an **exact paired-block Student-$t$ 95% CI** across all $S \times R$ paired blocks and emit a low-seed-power warning.
   - **Single seed ($S = 1$)**: Insufficient cross-seed power; never auto-accept.
4. **Statistical Acceptance Gate**:
   - **ACCEPT** only if determinism is 100% PASS **and** 95% CI lower bound $> 1.03\times$ with $S \ge 2$.
   - **REJECT & ROLLBACK** if 95% CI upper bound $< 0.98\times$ (confirmed regression) or spans $1.00\times$ (no reliable gain), recording the negative result as a Layer-3 dynamic memory card.

## References

- Kalibera, T., & Jones, R. E. (2013). *Rigorous Benchmarking in Reasonable Time*. Proc. ACM SIGPLAN International Symposium on Memory Management (ISMM '13), 63–74. DOI: `10.1145/2464157.2464160`.
- Python Software Foundation. *The Python Profilers (`cProfile` & `pstats`)*. https://docs.python.org/3/library/profile.html
- Efron, B., & Tibshirani, R. J. (1993). *An Introduction to the Bootstrap*. Chapman & Hall/CRC.
