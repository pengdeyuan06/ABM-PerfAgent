# Performance Analysis 02: Priority Queues, Incremental Heap Maintenance & Batch Compaction

## 1. Profiler Diagnostic Signatures
- `heapq.heapify` dominates cumulative execution time alongside heavy `__lt__` / `__gt__` comparison counts.
- A simulation step tentatively pops a small number $k$ of root elements (e.g., inspecting next feasible events or top-priority items) and subsequently reinserts them into a heap of size $n$.
- Batch cancellation or expiry deletes $m$ non-root items from a binary heap and restores the heap invariant.

## 2. Quantitative Breakeven Analysis: Full `heapify` vs. Incremental `heappush`
Let a valid binary heap hold $n$ elements before $k$ root elements are popped via `heapq.heappop`:
- **Structural Invariant**: Each `heapq.heappop` restores the binary heap property via sift-down, so the remaining $h = n - k$ elements **already form a valid binary heap**.
- **Full rebuild (`heapq.heapify`)**: Floyd's bottom-up heap construction touches every node in the array, executing $\Theta(n)$ work (up to $2n$ comparisons worst-case, $\approx 1.6n$ on average).
- **Incremental restoration ($k \times$ `heapq.heappush`)**: Each insertion performs at most $\lfloor \log_2 n \rfloor$ sift-up comparisons, totaling $O(k \log n)$ work.
- **Breakeven Criterion**:
  - Incremental `heappush` strictly dominates whenever $k \log_2 n \ll 1.6 n$ (typically $k \ll n$).
  - When a bulk operation removes/reinserts a large fraction of the queue ($k$ approaching $\Theta(n)$), single bulk rebuild via `heapq.heapify` can beat $k$ separate pushes because of Floyd's linear-time bound and lower Python loop overhead. An adaptive threshold captures both regimes.

## 3. Microarchitectural Perspective (CPU Performance Equation)
From the classic CPU performance equation:
$$T_{\text{CPU}} = \frac{IC \times \text{CPI}}{f} = \frac{IC}{\text{IPC} \times f}$$
On binary-heap workloads, hardware counter analysis reveals an important trade-off:
- A full linear sweep (`heapify`) has predictable memory access patterns that keep hardware prefetchers and out-of-order pipelines busy (higher IPC), yet performs enormous unnecessary work.
- Eliminating redundant sweeps reduces dynamic retired instructions ($IC$) dramatically; even if remaining irregular control-flow instructions lower average IPC somewhat, the net cycle count ($IC / \text{IPC}$) drops sharply. **Principle**: Removing wasted algorithmic work ($IC$) outweighs chasing pipeline IPC on redundant loops.

## 4. Arbitrary Deletion & Batch Compaction Trade-offs
When removing $m$ arbitrary non-root items from a binary heap of size $n$:
1. **Repeated linear removal + rebuild**: $O(m \cdot n)$ comparisons and element shifts.
2. **Batch single-pass compaction + rebuild**: Filter out all deleted items in one $O(m + n)$ pass using an auxiliary membership structure, followed by a single $O(n)$ `heapify`.
3. **Single-element removal**: Swapping a deleted interior node with the final element and restoring heap order locally runs in $O(\log n)$ sift time once its position is known (or $O(n)$ scan + $O(\log n)$ sift if no position map is maintained).
4. **Lazy tombstones**: Marking cancelled items and discarding them lazily upon `heappop`/`peek` avoids immediate compaction ($O(1)$ delete), triggering compaction only when tombstones exceed a fraction of heap size. *Caution*: Any external code inspecting `len(heap)` or iterating over raw heap contents must remain aware of tombstones.

## 5. Determinism Invariants
- Incremental `heappush` and full `heapify` can leave elements in **different internal array permutations**, while guaranteeing the **strictly identical logical priority pop sequence** if and only if:
  1. Every active queued element has a strict total ordering (no unbreakable priority ties), and
  2. Priority keys never mutate while an item resides in the heap.
- Verification harnesses should therefore compare priority queues by their **logical sorted priority order**, rather than internal array index order.

## References

- Python Software Foundation. *`heapq` — Heap queue algorithm (CPython implementation)*. https://docs.python.org/3/library/heapq.html
- Floyd, R. W. (1964). *Algorithm 245: Treesort 3* (Bottom-up $O(n)$ heap construction). Communications of the ACM, 7(12), 701.
- Hennessy, J. L., & Patterson, D. A. *Computer Architecture: A Quantitative Approach* (CPU Performance Equation: $T_{\text{CPU}} = IC \times \text{CPI} / f$).
