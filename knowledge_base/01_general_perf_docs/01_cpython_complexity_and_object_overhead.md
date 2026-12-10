# Performance Analysis 01: CPython Container Complexity & Rich-Object Comparison Overhead

## 1. Profiler Diagnostic Signatures
Look for these patterns in `cProfile` simulation-only reports:
- High `ncalls` and `tottime` inside `__lt__`, `__gt__`, `__eq__`, `__ne__`, or helper validators like `_check_comparability` and `typing.cast`.
- High `cumtime` inside `<method 'remove' of 'list' objects>` or `list.__contains__`.
- Unexpectedly high allocation / GC pressure from list concatenation patterns such as `sum(list_of_lists, [])` or repeated `[*a, *b]` copies inside inner loops.

## 2. Quantitative Cost Model
In CPython, algorithmic complexity is multiplied by **Python object dispatch cost**:
- Comparing two rich Python domain objects via custom `__lt__`/`__eq__` executes 10–30 Python bytecode instructions (plus attribute lookups, type checks, and `typing.cast` calls), costing ~300–800 ns per comparison vs. ~1 ns in C.
- **`list.remove(x)` inside a loop of $m$ deletions on a list of size $n$**:
  - Scans on average $n/2$ elements per removal, triggering $\approx \frac{m \cdot n}{2}$ Python `__eq__` calls plus C-level pointer shifting.
  - For $n = 1{,}000$ and $m = 100$, a single step triggers **~50,000 Python equality calls** (~25 ms/step). Over 100 steps this alone wastes seconds.
- **`sum(chunks, [])` over $k$ sublists totaling $M$ elements**:
  - Allocates a fresh list on every iteration, copying cumulative prefixes for $\Theta(k \cdot M)$ work instead of $\Theta(M)$.
- **NumPy Scalar Boxing Penalty (`np.float64` / `np.int64` inside Python scalar loops)**:
  - Indexing a single element `arr[x, y]` from a NumPy array returns a boxed `np.float64` scalar, NOT a native Python `float`.
  - Arithmetic like `(a + arr[x, y]) ** exp` on boxed NumPy scalars routes through NumPy's scalar ufunc dispatch and allocates a new NumPy object per operation — **5×–10× slower than native Python `float`** in tight scalar loops!
  - **Fix**: Either vectorize the whole operation over arrays (bulk NumPy ufunc), OR when operating element-by-element in a Python loop, convert the 2D array to `list[list[float]]` (`.tolist()`) or native `float`/`int` scalars once per step (bit-identical IEEE 754 double!).

## 3. Safe Refactoring Blueprints & Complexity Reduction

| Anti-Pattern | Complexity | Safe Replacement | New Complexity |
| :--- | :---: | :--- | :---: |
| `for x in batch: items.remove(x)` | $O(m \cdot n)$ | Build `drop_ids = {id(x) for x in batch}` and filter `[y for y in items if id(y) not in drop_ids]` | $O(m + n)$ |
| `sum([sub for ...], [])` | $O(k \cdot M)$ | `[x for sub in chunks for x in sub]` or `out.extend(sub)` | $O(M)$ |
| Frequent `bucket_list.remove(obj)` in time/key buckets | $O(L)$ per cancel | Store a `dict[unique_key, obj]` (Python 3.7+ `dict` preserves exact insertion order while offering $O(1)$ deletion via `pop`) | $O(1)$ |
| Repeated `x in list_obj` membership tests | $O(n)$ | Convert static or step-invariant lookup collection to `set` / `frozenset` | $O(1)$ |

## 4. When This Optimization Fails (Failure Modes)
- If $n < 15$ and $m = 1$, building a Python `set` has fixed hash-table overhead (~150 ns) that can exceed scanning 5 items in a tiny `list`. Always verify with profiling that $n$ and call frequency are large enough before introducing auxiliary sets.
- If `id(x)` is used for filtering while objects may be recreated by value equality, use a stable domain identifier (e.g., `obj.unique_id` / `obj.order_id`) or verify object identity semantics.

## 5. Determinism Invariants
- Single-pass list comprehension filtering (`[y for y in items if id(y) not in drop_ids]`) preserves the **exact relative order** of all surviving elements.
- Never iterate over a `set` to emit logs, execute actions, or draw random numbers, because `set` iteration order depends on object memory addresses / hash randomization. Always iterate over the original ordered `list` or insertion-ordered `dict`.

## References & Empirical Provenance

- **Authoritative Sources**:
  - Python Software Foundation. *TimeComplexity — Official CPython Container Complexity Reference*. https://wiki.python.org/moin/TimeComplexity
  - Python Software Foundation. *Built-in Types (`list`, `set`, `dict` insertion-order guarantee since Python 3.7)*. https://docs.python.org/3/library/stdtypes.html
  - NumPy Developers. *Scalars — NumPy Scalar Types vs. Python Built-in Numerics*. https://numpy.org/doc/stable/reference/arrays.scalars.html
- **Empirical Provenance**:
  - **ABM-PerfAgent Empirical Study (2026)**: Simulation-only profiling on upstream PAMS 0.3.0 revealed `list.remove` inside batch loops consuming 33.2% cumulative time via millions of `__eq__` / `typing.cast` calls; replacing with `set`-ID single-pass filtering eliminated $O(m \cdot n)$ removal overhead. On official Mesa 3.5.4 `SugarscapeG1mt`, replacing boxed `np.float64` scalar indexing with native Python `float` 2D lists lifted verified paired speedup from `1.06x` to `1.45x` (95% CI `[1.447, 1.449]`) at 100% step-by-step determinism.
