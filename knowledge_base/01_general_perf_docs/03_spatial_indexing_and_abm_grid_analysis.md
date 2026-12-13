# Performance Analysis 03: Spatial Indexing, Grid Locality & Neighborhood Query Analysis

## 1. Profiler Diagnostic Signatures
In spatially explicit Multi-Agent Simulations (2D/3D discrete lattices, graphs, or continuous domains):
- High cumulative time spent recomputing static neighborhood coordinates or iterating over transient wrapper collections inside every agent tick.
- High call counts inside dynamic Python property/descriptor getters or abstraction layers that unpack coordinates on every inner-loop read.
- Quadratic all-pairs scans checking spatial coincidence across the entire agent population instead of querying localized spatial cells or buckets.
- Repeated evaluation of agent-invariant parameters or duplicate metric passes over the same candidate set.

## 2. Quantitative Cost Model
Consider $N$ agents on a discrete $W \times H$ lattice with interaction radius $R$ over $T$ steps, where each agent inspects $C = O(R^2)$ neighboring cells per step:
- **Static Topology Recomputation**: If lattice connectivity never changes after initialization, re-deriving neighborhood coordinates and instantiating temporary collection wrappers every tick performs $O(N \cdot T \cdot C)$ redundant allocations. Lazy memoization keyed by `(coordinate, radius, include_center)` bounds topology construction to at most $O(W \cdot H \cdot R_{\max})$ once per run.
- **Framework Abstraction / Descriptor Overhead**: Reading per-cell attributes through multi-layer Python descriptors or wrapper methods inside a $O(N \cdot T \cdot C)$ inner loop incurs repeated attribute/method dispatch overhead. Accessing the underlying contiguous storage (or synchronized native Python 2D buffers when reading scalar values in Python loops) eliminates abstraction indirection while preserving exact values—provided any writes keep underlying model state strictly synchronized.
- **Redundant Invariant Evaluation & Multi-Pass Scans**:
  - Computing immutable per-agent derived constants (such as fixed preference weights or static thresholds) inside an inner candidate loop wastes repeated arithmetic; hoisting them to initialization preserves exact bit-level values.
  - Evaluating an expensive score/distance metric once to find an extremum and a second time to filter candidates doubles arithmetic cost; single-pass evaluation cuts calls in half.
- **Global Scans vs. Spatial Indexing**:
  - Scanning all $N$ agents to test occupancy at each candidate cell costs $O(N^2 \cdot C \cdot T)$; querying localized spatial cells or maintaining incremental per-cell occupancy/type counts reduces occupancy queries to $O(1)$ per cell.

## 3. General Refactoring Guidelines
1. **Lazy Topology Memoization**: Cache immutable tuples of neighbor references on static grids/graphs while strictly preserving the original traversal order.
2. **Incremental Spatial Summaries**: When agents repeatedly count neighbor types or test occupancy across small neighborhoods, consider maintaining incremental counters on move/spawn/remove (ensuring every state-mutation lifecycle hook updates the index consistently).
3. **Single-Pass Candidate Evaluation**: Combine extremum discovery and candidate pairing into one pass without altering floating-point expressions or tie-breaking order.
4. **Public-API Preference**: Prefer self-contained indices or public interfaces over private framework internals whenever comparable speedup is achievable, so patches remain maintainable across framework upgrades.

## 4. Determinism Invariants for Spatial Simulations
- **Tie-Breaking Order Preservation**: Spatial agents often break ties via stochastic choice over a candidate list. Any change to the iteration order of cached neighbors permutes candidate indices and causes the PRNG to select a different cell—triggering a **butterfly effect**.
- **Nonlinear Metric Transformations**: Replacing a distance metric $d$ with $d^2$ inside a relative tolerance check is **not** mathematically equivalent because relative tolerances scale differently under squaring ($|a^2 - b^2| / b^2 \approx 2 |a - b| / b$).
- **Exact PRNG Consumption**: Never elide a stochastic selection call even when only one candidate exists unless you prove the PRNG state advances identically.

## References

- Wilensky, U., & Rand, W. (2015). *An Introduction to Agent-Based Modeling: Modeling Natural, Social, and Engineered Complex Systems*. MIT Press.
- Python Software Foundation. *Descriptor HowTo Guide & `random.Random` Documentation*. https://docs.python.org/3/howto/descriptor.html
- Samet, H. (2006). *Foundations of Multidimensional and Metric Data Structures*. Morgan Kaufmann.
