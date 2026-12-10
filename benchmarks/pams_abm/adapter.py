# SPDX-License-Identifier: EPL-1.0
# Derived from PAMS pams/market.py & pams/order_book.py at 6cd53810103780770c5b5d6ee0069ccab9f4b358.
"""Editable ABM Environment Adapter for PAMS (starts as exact upstream PAMS behavior).

ABM-PerfAgent may ONLY edit this file for the `pams` target; upstream `vendor/pams`
and `verifier.py` remain strictly protected and read-only.
"""

from __future__ import annotations

import heapq
import random
from typing import List, Optional, cast

from pams import Market, Order
from pams.logs.base import ExecutionLog, ExpirationLog, Logger
from pams.order_book import OrderBook


class AdaptiveOrderBook(OrderBook):
    """OrderBook mirroring upstream PAMS expiration & removal (editable optimization target)."""

    def _remove(self, order: Order) -> None:
        if order == self.priority_queue[0]:
            x = heapq.heappop(self.priority_queue)
            assert x == order
        else:
            self.priority_queue.remove(order)
            heapq.heapify(self.priority_queue)
        if order.placed_at is None:
            raise AssertionError("the order is not yet placed")
        if order.ttl is not None:
            expiration_time = order.placed_at + order.ttl
            self.expire_time_list[expiration_time].remove(order)

    def _check_expired_orders(self) -> List[ExpirationLog]:
        # Mirrors upstream PAMS order_book.py lines 141-170 (with upstream's TODO)
        delete_orders: List[Order] = sum(
            [value for key, value in self.expire_time_list.items() if key < self.time],
            [],
        )
        delete_keys: List[int] = [
            key for key, value in self.expire_time_list.items() if key < self.time
        ]
        logs: List[ExpirationLog] = []
        if len(delete_orders) == 0:
            return logs
        for delete_order in delete_orders:
            log = ExpirationLog(
                order_id=delete_order.order_id,
                market_id=delete_order.market_id,
                time=self.time,
                order_time=delete_order.placed_at,
                agent_id=delete_order.agent_id,
                is_buy=delete_order.is_buy,
                kind=delete_order.kind,
                volume=delete_order.volume,
                price=delete_order.price,
                ttl=delete_order.ttl,
            )
            logs.append(log)
            self.priority_queue.remove(delete_order)
        heapq.heapify(self.priority_queue)
        for key in delete_keys:
            self.expire_time_list.pop(key)
        return logs


class AdaptiveMarket(Market):
    """Market mirroring upstream PAMS execution heap restoration (editable optimization target)."""

    def __init__(
        self,
        market_id: int,
        prng: random.Random,
        simulator,
        name: str,
        logger: Optional[Logger] = None,
    ) -> None:
        super().__init__(
            market_id=market_id,
            prng=prng,
            simulator=simulator,
            name=name,
            logger=logger,
        )
        self.sell_order_book = AdaptiveOrderBook(is_buy=False)
        self.buy_order_book = AdaptiveOrderBook(is_buy=True)

    def _execution(self) -> List[ExecutionLog]:
        if not self.remain_executable_orders():
            return []
        popped_buy_orders: List[Order] = []
        popped_sell_orders: List[Order] = []
        pending, price = self._collect_pending_executions(
            popped_buy_orders=popped_buy_orders,
            popped_sell_orders=popped_sell_orders,
        )
        if price is None:
            raise AssertionError
        # Mirrors upstream PAMS market.py lines 1180-1189 (with upstream's TODO: faster impl)
        self.buy_order_book.priority_queue = [
            *popped_buy_orders,
            *self.buy_order_book.priority_queue,
        ]
        self.sell_order_book.priority_queue = [
            *popped_sell_orders,
            *self.sell_order_book.priority_queue,
        ]
        heapq.heapify(self.buy_order_book.priority_queue)
        heapq.heapify(self.sell_order_book.priority_queue)
        logs: List[ExecutionLog] = [
            self._execute_orders(
                price=cast(float, price),
                volume=x[0],
                buy_order=x[1],
                sell_order=x[2],
            )
            for x in pending
        ]
        if self.remain_executable_orders():
            raise AssertionError
        return logs
