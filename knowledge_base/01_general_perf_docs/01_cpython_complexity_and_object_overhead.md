# Performance Analysis 01: CPython Container Complexity & Rich-Object Overhead

## 1. Profiler Diagnostic Signatures
Look for these general patterns in simulation-only `cProfile` reports:
- High call counts (`ncalls`) and self-time (`tottime`) inside Python comparison dunder methods (`__lt__`, `__gt__`, `__eq__`, `__ne__`) or runtime type-checking helpers.
- High cumulative time (`cumtime`) inside linear container scans such as `<method 'remove' of 'list' objects>`, `list.index`, or `list.__contains__`.
- Elevated allocation / GC overhead caused by repeated list concatenation (`sum(sublists, [])` or incremental copying inside tight loops).

## 2. Quantitative Cost Model
In CPython, asymptotic complexity is amplified by **per-operation object dispatch overhead**:
- Comparing two rich domain objects via Python-level `__lt__`/`__eq__` executes dozens of bytecode instructions (attribute loads, type validation, branch checks), costing hundreds of nanoseconds per comparison versus single-digit nanoseconds in compiled C.
- **Repeated linear deletion (`list.remove(x)`) across $m$ deletions on a list of size $n$**:
  - Scans on average $n/2$ elements per deletion, triggering $\Theta(m \cdot n)$ equality checks plus contiguous pointer shifting.
- **Repeated list concatenation (`sum(chunks, [])`) across $k$ sublists totaling $M$ elements**:
  - Allocates a brand-new list on every addition step, copying cumulative prefixes for $\Theta(k \cdot M)$ work instead of $\Theta(M)$.
- **NumPy Scalar Boxing Penalty inside Python Scalar Loops**:
  - Indexing a single element from a NumPy array inside a tight Python loop allocates a boxed scalar wrapper (`np.float64` / `np.int64`) on every lookup, routing subsequent arithmetic through NumPy's scalar ufunc dispatch—often **5×–10× slower than native Python `float`/`int`**.
  - **General Remedies**: Either vectorize the entire calculation across whole arrays (bulk ufuncs), OR when element-wise scalar control flow is unavoidable, snapshot/convert read-only numeric arrays to native Python containers once per step (preserving identical IEEE-754 double values).

## 3. General Complexity-Reduction Patterns

| Anti-Pattern | Complexity | General Replacement Strategy | New Complexity |
| :--- | :---: | :--- | :---: |
| Repeated `container.remove(x)` in a batch of $m$ items | $O(m \cdot n)$ | Hash-indexed membership lookup (e.g., `set` of keys/identities) + single-pass sequence rebuild | $O(m + n)$ |
| `sum(sublists, [])` flattening $k$ lists of total size $M$ | $O(k \cdot M)$ | Nested comprehension or `out.extend(sub)` | $O(M)$ |
| Frequent deletion by key inside unsorted buckets | $O(L)$ per delete | Insertion-ordered `dict[key, item]` (Python 3.7+ guarantees deterministic insertion order with $O(1)$ `pop`) | $O(1)$ |
| Repeated `x in list_obj` membership checks | $O(n)$ | Convert static or step-invariant lookup collection to `set` / `frozenset` | $O(1)$ |

## 4. When Hash / Auxiliary Index Optimizations Backfire
- For very small collections ($n < 15$ and $m = 1$), constructing a fresh hash table incurs fixed allocation and hashing overhead that can exceed scanning a tiny contiguous list. Always verify collection size and call frequency from profiler output before adding auxiliary structures.
- When deduplicating or filtering by object identity (`id(x)`), ensure domain semantics guarantee object identity rather than value-based equality of freshly instantiated duplicates; otherwise key by a stable domain identifier.

## 5. Determinism Invariants
- A single-pass list comprehension preserves the **exact relative order** of all surviving elements.
- Never iterate over an unordered `set` to emit simulation logs, schedule actions, or draw random numbers, because `set` iteration order depends on hash seeding and memory addresses. Always iterate over the original ordered `list`, `tuple`, or insertion-ordered `dict`.

## References

- Python Software Foundation. *TimeComplexity — Official CPython Container Complexity Reference*. https://wiki.python.org/moin/TimeComplexity
- Python Software Foundation. *Built-in Types (`list`, `set`, `dict` insertion-order guarantee since Python 3.7)*. https://docs.python.org/3/library/stdtypes.html
- NumPy Developers. *Scalars — NumPy Scalar Types vs. Python Built-in Numerics*. https://numpy.org/doc/stable/reference/arrays.scalars.html
