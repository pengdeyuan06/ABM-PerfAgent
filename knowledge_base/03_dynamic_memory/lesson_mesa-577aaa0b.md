# Dynamic Memory Lesson: `REJECT_DETERMINISM` on `mesa`

- **Candidate ID**: `mesa-577aaa0b`
- **Base Git SHA**: `bf7048b`
- **Timestamp (UTC)**: `2026-12-10T08:09:42.565875+00:00`
- **Attempted Hypothesis**: Eliminate redundant static-grid neighborhood BFS traversals via exact-order tuple caching with precomputed cell coordinates and Euclidean distances, replace boxed NumPy PropertyLayer scalar reads with per-step synced native Python float 2D buffers, hoist immutable Trader Cobb-Douglas exponents and native Python numeric scalars in Trader.__init__, and convert tail-recursive Trader.trade into an iterative loop reusing post-trade welfare and MRS values while preserving bit-exact IEEE 754 evaluation order and PRNG draw sequences.
- **Determinism Passed**: `False` (first_divergence_step=`1`)
- **Paired Sim Speedup**: `None` (95% CI: `None`)

## Root Cause & Anti-Pattern Warning
Determinism gate failed at first_divergence_step=1 on channel `sugar_grid_sha256` (rng_matched=true). Need to diagnose whether the mismatch stems from `cell.agents` vs `cell.is_empty`, `cell.sugar` PropertyLayer coordinate/getter semantics, `eat()` write-back to `grid.sugar.data`, or `move()` welfare/tie-breaking order.

## Rejected Patch Excerpt
```diff
--- a/benchmarks/mesa_abm/model.py
+++ b/benchmarks/mesa_abm/model.py
@@ -54,7 +54,7 @@
 
 
 class Trader(CellAgent):
-    """Official Mesa SugarscapeG1mt Trader agent."""
+    """Official Mesa SugarscapeG1mt Trader agent (optimized, bit-exact)."""
 
     def __init__(
         self,
@@ -68,11 +68,18 @@
     ):
         super().__init__(model)
         self.cell = cell
-        self.sugar = sugar
-        self.spice = spice
-        self.metabolism_sugar = metabolism_sugar
-        self.metabolism_spice = metabolism_spice
-        self.vision = vision
+        self.sugar = int(sugar) if isinstance(sugar, (int, np.integer)) else float(sugar)
+        self.spice = int(spice) if isinstance(spice, (int, np.integer)) else float(spice)
+        self.metabolism_sugar = int(metabolism_sugar)
+        self.metabolism_spice = int(metabolism_spice)
+        self.vision = int(vision)
+        m_total = self.metabolism_sugar + self.metabolism_spice
+        if m_total:
+            self._exp_sugar = self.metabolism_sugar / m_total
+            self._exp_spice = self.metabolism_spice / m_total
+        else:
+            self._exp_sugar = 0.0
+            self._exp_spice = 0.0
         self.prices = []
         self.trade_partners = []
 
@@ -82,10 +89,7 @@
                 return agent
 
     def calculate_welfare(self, sugar, spice):
-        m_total = self.metabolism_sugar + self.metabolism_spice
-        return sugar ** (self.metabolism_sugar / m_total) * spice ** (
-            self.me
```