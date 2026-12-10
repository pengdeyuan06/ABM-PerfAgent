# Performance Analysis 02: Priority Queues, Incremental Heap Maintenance & Batch Compaction

## 1. Profiler Diagnostic Signatures
- `heapq.heapify` consumes >30% of cumulative time, accompanied by millions of `__lt__` / `__gt__` calls on queued objects.
- A simulation step tentatively pops a small number $k$ of highest-priority items (e.g., to preview/scan feasible matches or next events) and then restores them into a queue of total size $n$.
- Batch cancellation or expiration removes $m$ items from a binary heap and re-heapifies.

## 2. Quantitative Breakeven Analysis: Full `heapify` vs. Incremental `heappush`
Let a valid binary heap have $n$ elements before a scan pops $k$ root elements via `heapq.heappop`:
- **Key Structural Fact**: Every `heapq.heappop` executes sift-down, so the remaining $h = n - k$ elements **already satisfy the binary heap invariant**.
- **Full rebuild cost (`heapq.heapify`)**: Floyd's bottom-up build performs up to $2n$ comparisons in the worst case and $\approx 1.6 n$ comparisons on average, touching every single element in memory ($\Theta(n)$).
- **Incremental restoration cost ($k \times$ `heapq.heappush`)**: Each push performs at most $\lfloor \log_2 n \rfloor$ sift-up comparisons, totaling $O(k \log n)$ comparisons.
- **Breakeven Criterion**:
  - Incremental `heappush` wins strictly whenever $k \log_2 n \ll 1.6 n$, i.e., **$k / n < 0.15$** for $n \ge 64$.
  - Example: For $n = 1{,}000$ and $k = 2$, full rebuild executes ~1,600 comparisons whereas incremental push executes at most ~20 comparisons — a **~98.8% comparison reduction**!
  - **When full `heapify` wins**: If a scan pops a large fraction of the queue ($k > 0.25 n$), bulk concatenation + single `heapq.heapify` becomes cheaper than $k$ separate pushes. An adaptive threshold (`if k * 8 < len(q): heappush else: heapify`) captures both regimes.

## 3. Microarchitectural Explanation (Why IPC Drops While Runtime Plummets)
From the fundamental CPU performance equation:
$$T_{\text{CPU}} = \frac{IC \times \text{CPI}}{f} = \frac{IC}{\text{IPC} \times f}$$
Hardware PMU measurements on binary-heap workloads reveal a counterintuitive insight:
- Full `heapify` sweeps a contiguous array linearly, which is highly predictable for hardware prefetchers and superscalar issue queues (producing high IPC, e.g., $>4.0$).
- Incremental `heappush` eliminates that regular redundant sweep, so remaining irregular control-flow instructions make up a larger share and **IPC can drop by ~20%**.
- Yet dynamic retired instructions ($IC$) drop by **60%–70%+**, yielding a massive net reduction in total CPU cycles ($C = IC / \text{IPC}$). **Lesson**: Eliminating wasted algorithmic work ($IC$) dominates chasing pipeline IPC.

## 4. Batch Compaction & Lazy Deletion Trade-offs
When removing $m$ arbitrary (non-root) elements from a binary heap of size $n$:
1. **Worst**: Loop calling `q.remove(x)` + final `heapify` → $O(m \cdot n)$.
2. **Simple & Exact ($O(m + n)$)**: Filter once using a `set` of removed IDs (`q = [x for x in q if id(x) not in dead_ids]`) followed by a single `heapq.heapify(q)`.
3. **Advanced ($O(m + k \log n)$ Lazy Tombstones)**: Mark deleted items with a boolean flag and skip flagged items during `heappop` / `peek`, triggering compaction only when dead items exceed 50% of queue length. *Caution*: Any external observer reading `len(q)` or inspecting raw `q` must account for tombstones, so single-pass set filtering + `heapify` is safer and preserves exact `len(q)` invariants automatically.

## 5. Determinism Invariants
- Incremental `heappush` vs. full `heapify` produces **different internal array permutations**, yet yields the **strictly identical logical priority pop sequence** if and only if:
  1. Every active queued element has a unique comparison priority (strict total order — e.g., `(price, timestamp, unique_id)`), and
  2. Comparison keys do not mutate while elements reside in the heap.
- Any verification harness MUST compare heaps by their **logical sorted priority sequence**, never by raw internal list index order.

## References & Empirical Provenance

- **Authoritative Sources**:
  - Python Software Foundation. *`heapq` — Heap queue algorithm (CPython implementation)*. https://docs.python.org/3/library/heapq.html
  - Floyd, R. W. (1964). *Algorithm 245: Treesort 3* (Bottom-up $O(n)$ heap construction). Communications of the ACM, 7(12), 701.
  - Linux `perf` Contributors. *`perf-stat`: Hardware Performance Monitoring Unit (PMU) Counters*. https://github.com/gregkh/linux/blob/v6.8.12/tools/perf/Documentation/perf-stat.txt
- **Empirical Provenance**:
  - **CoreOrder Empirical Study (Parallel Team, SUFE, 2026)**: On deep priority-queue workloads ($n_{\text{median}} = 1{,}061$, $k_{\text{median}} = 2$), replacing full-side `heapq.heapify` with incremental `heapq.heappush` reduced heap-restoration comparisons by **98.8%** (`7,955,141 → 93,115`) and accelerated simulation phases up to **16.70×–16.96×**. User-space Linux `perf` PMU counts confirmed that although pipeline IPC decreased to **79.4%** of baseline (`4.194 → 3.331`), dynamic retired instructions ($IC$) dropped by **67.2%**, yielding a **58.7%** net reduction in cumulative CPU cycles.
