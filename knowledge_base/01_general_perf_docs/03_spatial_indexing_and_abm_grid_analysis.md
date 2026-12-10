# Performance Analysis 03: Spatial Grids, Property Layers & Neighborhood Query Optimization in ABMs

## 1. Profiler Diagnostic Signatures
In spatial Multi-Agent Simulations (2D/3D grids, Von Neumann / Moore neighborhoods, continuous space):
- High cumulative time in `get_neighborhood`, `_neighborhood`, `get_cell_list_contents`, or custom neighbor-counting loops.
- Hundreds of thousands of calls to dynamic descriptor/property getters (`property_layer.py:getter`, `is_empty`, `cell` property wrappers).
- Repeated temporary wrapper allocations (`CellCollection`, `AgentSet`, `set.add`, `list.append`) inside every single agent's movement or interaction step.
- Repeated geometric/utility recalculations (`get_distance`, `math.sqrt`, exponentiation `**`) over the same candidate cells or constant agent parameters.

## 2. Quantitative Cost Model
Consider $N$ agents on a $W \times H$ grid with vision radius $R$ over $T$ steps:
- Each agent inspects $C = O(R^2)$ (Moore) or $C = 2R(R+1)+1$ (Von Neumann) cells per step.
- **Cost Driver 1 — Dynamic Topology Recomputation**: On a static grid where topology never changes after `__init__`, recomputing neighborhood coordinates and constructing `CellCollection` objects costs $O(N \cdot T \cdot C)$ object allocations and hash operations. Caching the tuple of neighbor `Cell` references per `(cell_coord, radius, include_center)` reduces total neighborhood constructions from $N \cdot T$ (~$10^4$–$10^6$) down to at most $W \times H \times R_{\max}$ (computed lazily once and reused in $O(1)$!).
- **Cost Driver 2 — Property Layer Descriptor Indirection**: Accessing `cell.attr` through a framework `PropertyLayer` descriptor invokes Python `__getattr__` / descriptor dispatch + coordinate tuple unpacking on every candidate cell ($N \cdot T \cdot C \approx 3 \times 10^5$ calls). Reading the underlying NumPy 2D array directly (`layer_data[x, y]`) or keeping cached `(cell, x, y)` tuples eliminates ~70%–85% of per-cell lookup overhead while returning the exact same scalar value!
- **Cost Driver 3 — Redundant Invariant Math & Duplicate Distance Passes**:
  - Recomputing constant ratios/exponents (e.g., normalized preference weights `w1 / (w1 + w2)`) inside an inner loop called $2 \times 10^5$ times wastes pure Python arithmetic & attribute lookups. Precomputing constants in `__init__` preserves bit-identical floating-point values.
  - Computing `min(dist(a, c) for c in cands)` and then re-evaluating `dist(a, c)` in a second list comprehension doubles distance evaluations and `math.sqrt` calls. Computing `[(c, dist(a, c)) for c in cands]` once cuts calls by 50%.
- **Cost Driver 4 — Scanning All Agents Instead of Spatial Cells**:
  - Checking `for other in all_agents: if other.pos == cell` scales $O(N^2 \cdot C \cdot T)$. Using the grid's cell occupancy list (`cell._agents` or `grid[x][y]`) scales $O(N \cdot C \cdot T)$ — an $O(N)$ asymptotic win!

## 3. Safe Refactoring Blueprints
1. **Lazy Static-Grid Neighborhood Memoization**: Cache `tuple(cell.get_neighborhood(radius, include_center=...))` on the model/grid keyed by `(cell.coordinate, radius, include_center)`. Preserve the **exact iteration order** returned by the original `get_neighborhood` call!
2. **Direct Array / Attribute Hoisting**: Bind `sugar_arr = self.model.grid.sugar.data` (or equivalent NumPy array) and local `cell.coordinate` unpacking outside inner comprehensions; check `not cell._agents` (or `len(cell.agents) == 0`) instead of multi-layer property wrappers where semantics match identically.
3. **Single-Pass Candidate Filtering**: Compute scores/distances once per candidate, track `max_val` or pair `(cell, val)` in a tuple list, and filter using the exact same `math.isclose` tolerances.
4. **Hoist Agent-Constant Derived Parameters**: Compute immutable agent parameters (such as normalized Cobb-Douglas exponents or static vision bounds) once in `__init__` rather than on every candidate evaluation.

## 4. Determinism Invariants (CRITICAL FOR SPATIAL ABMs!)
- **Tie-Breaking Order Preservation**: Spatial agents frequently choose via `self.random.choice(final_candidates)`. Changing the iteration order of cached neighborhood cells changes which element sits at index $i$ of `final_candidates`, causing `random.choice` to pick a different cell and triggering an immediate **butterfly effect** across the entire grid!
- **Exact `math.isclose` & IEEE 754 Arithmetic**: Do NOT replace `math.sqrt(dx**2 + dy**2)` inside `math.isclose(..., rel_tol=1e-2)` with squared distance `dx*dx + dy*dy` unless the relative tolerance is mathematically equivalent — `rel_tol` on $d$ differs from `rel_tol` on $d^2$ ($2\times$ tighter!), which can include or drop a boundary candidate cell!
- **Exact PRNG Consumption**: Never skip a `random.choice` call even when `len(final_candidates) == 1`, because `random.choice([x])` still advances the PRNG state (`_randbelow(1)` vs `choice` implementation)!

## References & Empirical Provenance

- **Authoritative Sources**:
  - Project Mesa Contributors. *Mesa 3.5 Official Documentation — Discrete Spaces (`OrthogonalVonNeumannGrid`, `Cell`, `PropertyLayer`)*. https://mesa.readthedocs.io/
  - Epstein, J. M., & Axtell, R. (1996). *Growing Artificial Societies: Social Science from the Bottom Up*. Brookings Institution Press / MIT Press.
  - Python Software Foundation. *`math.isclose` & `random.Random` Documentation*. https://docs.python.org/3/library/math.html
- **Empirical Provenance**:
  - **ABM-PerfAgent Empirical Study (2026)**: Simulation-only `cProfile` on unmodified official Mesa 3.5.4 `SugarscapeG1mt` (50 steps, 200 traders, 3,925 bilateral trades) showed redundant static-grid `get_neighborhood` calls (`12,810×`), `PropertyLayer` descriptor getters (`379,448×`), and repeated constant exponent evaluations (`278,760×`). Memoizing static neighbor tuples in exact original order, using native Python float buffers synced per step, and hoisting immutable agent constants yielded a verified **1.45×** paired simulation speedup (95% CI `[1.447, 1.449]`) with 100% bit-exact agreement across all 50 steps and both Python and NumPy PRNG states.
