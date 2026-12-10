# Performance Analysis 05: Concurrency, Task Granularity & ABM Dual-Level Parallelism

## 1. The Synchronization Barrier Problem in Stateful Simulations
Every discrete-time Multi-Agent Simulation (ABM) follows a strict state-feedback cycle:
$$\text{Observe Env}_t \longrightarrow \text{Agents Decide}_t \longrightarrow \text{Synchronization Barrier} \longrightarrow \text{Update Env}_{t+1}$$

This creates two completely different levels of parallelism:

### Level 1: Intra-Step Fine-Grained Multithreading (High Risk of Negative Speedup!)
- **Cost Model**: Let a batch of $B$ agent computations take $T_{\text{serial}} = B \cdot \tau_{\text{row}}$ on 1 core. Running on $W$ worker threads with static chunk size $G$ generates $M = \lceil B / G \rceil$ tasks and incurs thread wake-up, task-graph dispatch, cache coherence invalidation, and join-barrier overhead $T_{\text{sync}}(W)$.
- **Two Failure Modes**:
  1. **Worker Starvation**: If $B = 256$ and $G = 128$, only $M = 2$ tasks exist for $W = 4$ worker threads — **50% of threads sit completely idle** while the main thread still pays barrier wait latency!
  2. **Overhead Domination**: Even if $G$ is shrunk to $64$, when $\tau_{\text{row}}$ is sub-microsecond (e.g., simple scalar formula), $T_{\text{serial}}$ is only tens of microseconds — smaller than $T_{\text{sync}}(W)$.
- **How to Verify Granularity Scientifically (Offline Batch Replay)**:
  - Decouple the simulation loop and replay concatenated real inputs at scales $B \in \{256, 2048, 4096, 8192, \dots\}$.
  - Locate the exact **breakeven grain** $B^*$ where $T_{\text{parallel}}(B^*) < T_{\text{serial}}(B^*)$ (commonly $B^* \ge 4{,}096$ lightweight rows).
  - If the online simulation's per-step batch satisfies $B_{\text{online}} \ll B^*$, **reject intra-step threading** — the parallel code is not buggy, the domain's online feedback granularity is simply below the hardware breakeven!

### Level 2: Inter-Seed Lock-Free Multiprocessing (Primary Multi-Core Strategy!)
- Stochastic ABMs must run across parameter grids × Monte Carlo random seeds (e.g., 5 parameters × 20 seeds = 100 independent simulations).
- Each `(parameter_set, seed)` task is **100% state-independent**:
  - Zero intra-step barriers;
  - Zero Python GIL contention (separate OS processes via `ProcessPoolExecutor`);
  - Zero FFI marshaling overhead;
  - Exact deterministic result ordering preserved via `executor.map(worker_fn, ordered_tasks)`.
- **Nested Threading Guard**: Always pin `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1` inside worker processes to prevent hidden BLAS/NumPy thread oversubscription!

## 2. Diagnostic Decision Rule
- If `intra_step_sync_barrier == true` and `typical_intra_step_batch_size < 1024`: **NEVER propose intra-step Python threads or C++ thread pools**; optimize single-core environment algorithms first, and parallelize multi-seed experiments across processes.

## References & Empirical Provenance

- **Authoritative Sources**:
  - Huang, T.-W., Lin, D.-L., Lin, C.-X., & Lin, Y. (2022). *Taskflow: A Lightweight Parallel and Heterogeneous Task Graph Computing System*. IEEE Transactions on Parallel and Distributed Systems, 33(6), 1303–1320. DOI: `10.1109/TPDS.2021.3104255`.
  - Python Software Foundation. *`concurrent.futures.ProcessPoolExecutor` Documentation*. https://docs.python.org/3/library/concurrent.futures.html
- **Empirical Provenance**:
  - **CoreOrder Empirical Study (Parallel Team, SUFE, 2026)**: Running 4 Taskflow worker threads inside an online simulation step with batch size $B = 256$ and static grain $G = 128$ generated only 2 ready tasks (50% worker starvation + join barrier latency), regressing to **0.934×** vs. single-threaded C++. Decoupled offline fixed-input replay located the true granularity breakeven: `0.768×` at 2,048 rows, rising to **`1.200×`** at 4,096 rows and **`1.629×`** at 8,192 rows. Lifting parallelism to lock-free **inter-seed multiprocessing** (`benchmarks/pams_abm/sweep.py`) achieved immediate multi-core scaling with **100% per-seed trajectory equivalence**.
