# Performance Analysis 05: Concurrency, Task Granularity & ABM Dual-Level Parallelism

## 1. The Synchronization Barrier Problem in Stateful Simulations
Every discrete-time Multi-Agent Simulation (ABM) executes a sequential state-feedback loop:
$$\text{Observe Env}_t \longrightarrow \text{Agents Decide}_t \longrightarrow \text{Synchronization Barrier} \longrightarrow \text{Update Env}_{t+1}$$

This structure induces two fundamentally distinct parallelism granularities:

### Level 1: Intra-Step Fine-Grained Multithreading (High Risk of Negative Speedup)
- **Cost Model**: Let a per-step batch of $B$ independent agent computations take $T_{\text{serial}} = B \cdot \tau_{\text{item}}$ on a single core. Partitioning across $W$ worker threads with chunk size $G$ creates $M = \lceil B / G \rceil$ tasks and incurs thread wake-up, task dispatch, cache-coherence traffic, and join-barrier latency $T_{\text{sync}}(W)$.
- **Two Common Failure Modes**:
  1. **Worker Starvation**: When $M = \lceil B / G \rceil < W$, a fraction of worker threads remain idle while the main thread still pays synchronization latency.
  2. **Barrier Overhead Domination**: When per-item compute $\tau_{\text{item}}$ is lightweight (sub-microsecond scalar math) and $B$ is modest, $T_{\text{serial}} < T_{\text{sync}}(W)$, guaranteeing net slowdown.
- **Empirical Granularity Verification (Offline Batch Scaling)**:
  - Before enabling intra-step threading, benchmark isolated batches across increasing scales $B \in \{2^k\}$ to identify the hardware breakeven batch size $B^*$ where $T_{\text{parallel}}(B^*) < T_{\text{serial}}(B^*)$.
  - If the online per-step batch size satisfies $B_{\text{online}} \ll B^*$, reject intra-step threading: the limitation is synchronization granularity relative to work per step.

### Level 2: Inter-Seed Lock-Free Multiprocessing (Primary Multi-Core Strategy)
- Scientific ABM studies routinely evaluate parameter grids $\times$ Monte Carlo random seeds (tens to hundreds of independent trajectories).
- Each `(parameter_set, seed)` trajectory is **100% state-independent**:
  - Zero intra-step synchronization barriers;
  - Zero Python GIL contention (separate OS processes via `ProcessPoolExecutor`);
  - Zero FFI marshaling overhead;
  - Deterministic output ordering preserved via `executor.map(worker_fn, ordered_tasks)`.
- **Nested Threading Guard**: Always pin `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1` inside worker processes to prevent hidden BLAS/NumPy thread oversubscription.

## 2. Diagnostic Decision Rule
- If an ABM has a strict `intra_step_sync_barrier` and a small `typical_intra_step_batch_size` (e.g., $< 1{,}024$ lightweight items per tick): avoid intra-step thread pools; optimize single-core algorithmic complexity first and lift multi-core parallelism to cross-seed multiprocessing.

## References

- Huang, T.-W., Lin, D.-L., Lin, C.-X., & Lin, Y. (2022). *Taskflow: A Lightweight Parallel and Heterogeneous Task Graph Computing System*. IEEE Transactions on Parallel and Distributed Systems, 33(6), 1303–1320. DOI: `10.1109/TPDS.2021.3104255`.
- Python Software Foundation. *`concurrent.futures.ProcessPoolExecutor` Documentation*. https://docs.python.org/3/library/concurrent.futures.html
- Herlihy, M., & Shavit, N. *The Art of Multiprocessor Programming* (Synchronization Barriers & Task Granularity).
