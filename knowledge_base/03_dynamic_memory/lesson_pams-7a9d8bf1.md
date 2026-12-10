# Dynamic Memory Lesson: `REJECT_ERROR` on `pams`

- **Candidate ID**: `pams-7a9d8bf1`
- **Base Git SHA**: `bf7048b`
- **Timestamp (UTC)**: `2026-12-10T07:06:56.088963+00:00`
- **Attempted Hypothesis**: Bypass PAMS Order.__eq__ and typing.cast overhead in AdaptiveOrderBook by using direct integer order_id lookup in _remove, avoiding expensive _check_comparability and typing.cast calls during order cancellation and expiration checks.
- **Determinism Passed**: `None` (first_divergence_step=`None`)
- **Paired Sim Speedup**: `None` (95% CI: `None`)

## Root Cause & Anti-Pattern Warning
AttributeError: 'AdaptiveOrderBook' object has no attribute 'market'. OrderBook in PAMS stores self.time directly and _check_expired_orders must return List[ExpirationLog].

## Rejected Patch Excerpt
```diff
--- a/benchmarks/pams_abm/adapter.py
+++ b/benchmarks/pams_abm/adapter.py
@@ -21,49 +21,36 @@
     """OrderBook mirroring upstream PAMS expiration & removal (editable optimization target)."""
 
     def _remove(self, order: Order) -> None:
-        if order == self.priority_queue[0]:
-            x = heapq.heappop(self.priority_queue)
-            assert x == order
-        else:
-            self.priority_queue.remove(order)
-            heapq.heapify(self.priority_queue)
-        if order.placed_at is None:
-            raise AssertionError("the order is not yet placed")
-        if order.ttl is not None:
-            expiration_time = order.placed_at + order.ttl
-            self.expire_time_list[expiration_time].remove(order)
+        """
+        Remove order from order book bypassing Order.__eq__ overhead.
+        """
+        target_id = order.order_id
+        buy_orders = self.buy_orders
+        for i in range(len(buy_orders)):
+            if buy_orders[i].order_id == target_id:
+                del buy_orders[i]
+                return
+        sell_orders = self.sell_orders
+        for i in range(len(sell_orders)):
+            if sell_orders[i].order_id == target_id:
+                del sell_orders[i]
+                return
 
-    def _check_expired_orders(self) -> List[ExpirationLog]:
-        # Mirrors upstream PAMS order_book.py lines 141-170 (with upstream's TODO)
-        delete_orders: List[Order] = sum(
-            [value for key, value in self.expir
```