# PAMS Financial ABM Source Code Chunks (Layer 2 Code RAG)

## File: `benchmarks/pams_abm/adapter.py` (Environment (Editable Adapter))

### Class `AdaptiveOrderBook` (`benchmarks/pams_abm/adapter.py:20-66`)

#### Method `AdaptiveOrderBook._remove` (`benchmarks/pams_abm/adapter.py:23-34`)
```python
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
```

#### Method `AdaptiveOrderBook._check_expired_orders` (`benchmarks/pams_abm/adapter.py:36-66`)
```python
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
```

### Class `AdaptiveMarket` (`benchmarks/pams_abm/adapter.py:69-123`)

#### Method `AdaptiveMarket.__init__` (`benchmarks/pams_abm/adapter.py:72-88`)
```python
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
```

#### Method `AdaptiveMarket._execution` (`benchmarks/pams_abm/adapter.py:90-123`)
```python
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
```

## File: `vendor/pams/pams/order_book.py` (Environment (Upstream OrderBook - Read-Only Reference))

### Class `OrderBook` (`vendor/pams/pams/order_book.py:11-223`)

#### Method `OrderBook.__init__` (`vendor/pams/pams/order_book.py:14-28`)
```python
    def __init__(self, is_buy: bool) -> None:
        """Initialization.

        Args:
            is_buy (bool): whether it is a buy order or not.

        Returns:
            None

        """
        self.priority_queue: List[Order] = []
        heapq.heapify(self.priority_queue)
        self.time: int = 0
        self.is_buy = is_buy
        self.expire_time_list: Dict[int, List[Order]] = {}
```

#### Method `OrderBook.__repr__` (`vendor/pams/pams/order_book.py:30-32`)
```python
    def __repr__(self) -> str:
        """Return the string representation of the order book."""
        return f"<{self.__class__.__module__}.{self.__class__.__name__} | is_buy={self.is_buy}>"
```

#### Method `OrderBook.add` (`vendor/pams/pams/order_book.py:34-52`)
```python
    def add(self, order: Order) -> None:
        """Add the book of order.

        Args:
            order (:class:`pams.order.Order`): order.

        Returns:
            None

        """
        if order.is_buy != self.is_buy:
            raise ValueError("buy/sell is incorrect")
        order.placed_at = self.time
        heapq.heappush(self.priority_queue, order)
        if order.ttl is not None:
            expiration_time = order.placed_at + order.ttl
            if expiration_time not in self.expire_time_list:
                self.expire_time_list[expiration_time] = []
            self.expire_time_list[expiration_time].append(order)
```

#### Method `OrderBook._remove` (`vendor/pams/pams/order_book.py:54-76`)
```python
    def _remove(self, order: Order) -> None:
        """Remove the book of order (internal method).

        Usually, it is not called from the outside of this class.

        Args:
            order (:class:`pams.order.Order`): order.

        Returns:
            None

        """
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
```

#### Method `OrderBook.cancel` (`vendor/pams/pams/order_book.py:78-92`)
```python
    def cancel(self, cancel: Cancel) -> None:
        """Cancel the book of order.

        Args:
            cancel (:class:`pams.order.Cancel`): cancel order.

        Returns:
            None

        """
        cancel.order.is_canceled = True
        cancel.placed_at = self.time
        if cancel.order in self.priority_queue:
            # in case that order is executed before canceling.
            self._remove(cancel.order)
```

#### Method `OrderBook.get_best_order` (`vendor/pams/pams/order_book.py:94-103`)
```python
    def get_best_order(self) -> Optional[Order]:
        """Get the order with the highest priority.

        Returns:
            :class:`pams.order.Order`, Optional: the order with the highest priority.

        """
        if len(self.priority_queue) > 0:
            return self.priority_queue[0]
        return None
```

#### Method `OrderBook.get_best_price` (`vendor/pams/pams/order_book.py:105-114`)
```python
    def get_best_price(self) -> Optional[float]:
        """Get the order price with the highest priority.

        Returns:
            float, Optional: the order price with the highest priority.

        """
        if len(self.priority_queue) > 0:
            return self.priority_queue[0].price
        return None
```

#### Method `OrderBook.change_order_volume` (`vendor/pams/pams/order_book.py:116-132`)
```python
    def change_order_volume(self, order: Order, delta: int) -> None:
        """Change order volume.

        Args:
            order (:class:`pams.order.Order`): order.
            delta (int): amount of volume change.

        Returns:
            None

        """
        order.volume += delta
        # ToDo: check if volume is non-negative
        if order.volume == 0:
            self._remove(order=order)
        if order.volume < 0:
            raise AssertionError
```

#### Method `OrderBook._check_expired_orders` (`vendor/pams/pams/order_book.py:134-170`)
```python
    def _check_expired_orders(self) -> List[ExpirationLog]:
        """Check and delete expired orders (internal method).

        Returns:
            List[ExpirationLog]: the list of expiration logs.

        """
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
        # TODO: think better sorting in the following 3 lines
        for delete_order in delete_orders:
            log: ExpirationLog = ExpirationLog(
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
```

#### Method `OrderBook._set_time` (`vendor/pams/pams/order_book.py:172-184`)
```python
    def _set_time(self, time: int) -> List[ExpirationLog]:
        """Set time step (usually, it is called from market).

        Args:
            time (int): time step.

        Returns:
            List[ExpirationLog]: the list of expiration logs.

        """
        self.time = time
        logs: List[ExpirationLog] = self._check_expired_orders()
        return logs
```

#### Method `OrderBook._update_time` (`vendor/pams/pams/order_book.py:186-192`)
```python
    def _update_time(self) -> None:
        """Update time (usually, it is called from market).

        Advance the time step and check expired orders.
        """
        self.time += 1
        self._check_expired_orders()
```

#### Method `OrderBook.__len__` (`vendor/pams/pams/order_book.py:194-201`)
```python
    def __len__(self) -> int:
        """Get length of the order queue.

        Returns:
            int: length of the order queue.

        """
        return len(self.priority_queue)
```

#### Method `OrderBook.get_price_volume` (`vendor/pams/pams/order_book.py:203-223`)
```python
    def get_price_volume(self) -> Dict[Optional[float], int]:
        """Get price and volume (order book).

        Returns:
            Dict[Optional[float], int]: order book dict. Dict key is order price and the value is volumes.

        """
        keys: List[Optional[float]] = list({x.price for x in self.priority_queue})
        has_market_order: bool = None in keys
        if has_market_order:
            keys.remove(None)
        keys.sort(reverse=self.is_buy)
        if has_market_order:
            keys.insert(0, None)
        result: Dict[Optional[float], int] = {
            key: sum(
                order.volume for order in self.priority_queue if order.price == key
            )
            for key in keys
        }
        return result
```

## File: `vendor/pams/pams/agents/fcn_agent.py` (Agent Decision (Upstream FCNAgent - Read-Only Reference))

### Class `FCNAgent` (`vendor/pams/pams/agents/fcn_agent.py:21-273`)

#### Method `FCNAgent.__init__` (`vendor/pams/pams/agents/fcn_agent.py:47-60`)
```python
    def __init__(
        self,
        agent_id: int,
        prng: random.Random,
        simulator: "Simulator",  # type: ignore  # NOQA
        name: str,
        logger: Optional[Logger] = None,
    ):
        """Initialize the FCN agent.

        See :class:`pams.agents.Agent` for the arguments.
        """
        super().__init__(agent_id, prng, simulator, name, logger)
        self.is_chart_following = True
```

#### Method `FCNAgent.is_finite` (`vendor/pams/pams/agents/fcn_agent.py:62-72`)
```python
    def is_finite(self, x: float) -> bool:
        """Determine if it is a valid value.

        Args:
            x (float): value.

        Return:
            bool: whether or not it is a valid (not NaN, finite) value.

        """
        return not math.isnan(x) and not math.isinf(x)
```

#### Method `FCNAgent.setup` (`vendor/pams/pams/agents/fcn_agent.py:74-120`)
```python
    def setup(
        self,
        settings: Dict[str, Any],
        accessible_markets_ids: List[int],
        *args: Any,
        **kwargs: Any,
    ) -> None:
        """Agent setup.  Usually be called from simulator/runner automatically.

        Args:
            settings (Dict[str, Any]): agent configuration. This can include the parameters "fundamentalWeight",
                                       "chartWeight", "noiseWeight", "noiseScale", "timeWindowSize", "orderMargin",
                                       "marginType", and "meanReversionTime".
            accessible_markets_ids (List[int]): list of market IDs.
            *args: not used.
            **kwargs: not used.

        Returns:
            None

        """
        super().setup(settings=settings, accessible_markets_ids=accessible_markets_ids)
        json_random: JsonRandom = JsonRandom(prng=self.prng)
        self.fundamental_weight = json_random.random(
            json_value=settings["fundamentalWeight"]
        )
        self.chart_weight = json_random.random(json_value=settings["chartWeight"])
        self.noise_weight = json_random.random(json_value=settings["noiseWeight"])
        self.noise_scale = json_random.random(json_value=settings["noiseScale"])
        self.time_window_size = int(
            json_random.random(json_value=settings["timeWindowSize"])
        )
        self.order_margin = json_random.random(json_value=settings["orderMargin"])
        if settings.get("marginType") in [None, "fixed"]:
            self.margin_type = MARGIN_FIXED
        elif settings.get("marginType") == "normal":
            self.margin_type = MARGIN_NORMAL
        else:
            raise ValueError(
                "marginType have to be normal or fixed (not specified is also allowed.)"
            )
        if "meanReversionTime" in settings:
            self.mean_reversion_time = int(
                json_random.random(json_value=settings["meanReversionTime"])
            )
        else:
            self.mean_reversion_time = self.time_window_size
```

#### Method `FCNAgent.submit_orders` (`vendor/pams/pams/agents/fcn_agent.py:122-134`)
```python
    def submit_orders(self, markets: List[Market]) -> List[Union[Order, Cancel]]:
        """Submit orders based on FCN-based calculation.

        Returns:
            List[Union[Order, Cancel]]: order list.

        .. seealso::
            - :func:`pams.agents.Agent.submit_orders`
        """
        orders: List[Union[Order, Cancel]] = sum(
            [self.submit_orders_by_market(market=market) for market in markets], []
        )
        return orders
```

#### Method `FCNAgent.submit_orders_by_market` (`vendor/pams/pams/agents/fcn_agent.py:136-253`)
```python
    def submit_orders_by_market(self, market: Market) -> List[Union[Order, Cancel]]:
        """Submit orders by market (internal usage).

        Args:
            market (Market): market to order.

        Returns:
            List[Union[Order, Cancel]]: order list.

        """
        orders: List[Union[Order, Cancel]] = []
        if not self.is_market_accessible(market_id=market.market_id):
            return orders

        time: int = market.get_time()
        time_window_size: int = min(time, self.time_window_size)
        assert time_window_size >= 0
        assert self.fundamental_weight >= 0.0
        assert self.chart_weight >= 0.0
        assert self.noise_weight >= 0.0

        fundamental_scale: float = 1.0 / max(self.mean_reversion_time, 1)
        fundamental_log_return = fundamental_scale * math.log(
            market.get_fundamental_price() / market.get_market_price()
        )
        assert self.is_finite(fundamental_log_return)

        chart_scale: float = 1.0 / max(time_window_size, 1)
        chart_mean_log_return = chart_scale * math.log(
            market.get_market_price() / market.get_market_price(time - time_window_size)
        )
        assert self.is_finite(chart_mean_log_return)

        noise_log_return: float = self.noise_scale * self.prng.gauss(mu=0.0, sigma=1.0)
        assert self.is_finite(noise_log_return)

        expected_log_return: float = (
            1.0 / (self.fundamental_weight + self.chart_weight + self.noise_weight)
        ) * (
            self.fundamental_weight * fundamental_log_return
            + self.chart_weight
            * chart_mean_log_return
            * (1 if self.is_chart_following else -1)
            + self.noise_weight * noise_log_return
        )
        assert self.is_finite(expected_log_return)

        expected_future_price: float = market.get_market_price() * math.exp(
            expected_log_return * self.time_window_size
        )
        assert self.is_finite(expected_future_price)

        if self.margin_type == MARGIN_FIXED:
            assert 0.0 <= self.order_margin <= 1.0

            order_volume: int = 1

            if expected_future_price > market.get_market_price():
                order_price = expected_future_price * (1 - self.order_margin)
                orders.append(
                    Order(
                        agent_id=self.agent_id,
                        market_id=market.market_id,
                        is_buy=True,
                        kind=LIMIT_ORDER,
                        volume=order_volume,
                        price=order_price,
                        ttl=self.time_window_size,
                    )
                )
            if expected_future_price < market.get_market_price():
                order_price = expected_future_price * (1 + self.order_margin)
                orders.append(
                    Order(
                        agent_id=self.agent_id,
                        market_id=market.market_id,
                        is_buy=False,
                        kind=LIMIT_ORDER,
                        volume=order_volume,
                        price=order_price,
                        ttl=self.time_window_size,
                    )
                )

        if self.margin_type == MARGIN_NORMAL:
            assert self.order_margin >= 0.0
            order_price = (
                expected_future_price
                + self.prng.gauss(mu=0.0, sigma=1.0) * self.order_margin
            )
            order_volume = 1
            assert order_price >= 0.0
            assert order_volume > 0
            if expected_future_price > market.get_market_price():
                orders.append(
                    Order(
                        agent_id=self.agent_id,
                        market_id=market.market_id,
                        is_buy=True,
                        kind=LIMIT_ORDER,
                        volume=order_volume,
                        price=order_price,
                        ttl=self.time_window_size,
                    )
                )
            if expected_future_price < market.get_market_price():
                orders.append(
                    Order(
                        agent_id=self.agent_id,
                        market_id=market.market_id,
                        is_buy=False,
                        kind=LIMIT_ORDER,
                        volume=order_volume,
                        price=order_price,
                        ttl=self.time_window_size,
                    )
                )
        return orders
```

#### Method `FCNAgent.__repr__` (`vendor/pams/pams/agents/fcn_agent.py:255-273`)
```python
    def __repr__(self) -> str:
        """String representation of FCN agent class.

        Returns:
            str: string representation of this class.

        """
        margin_type = {
            MARGIN_FIXED: "MARGIN_FIXED",
            MARGIN_NORMAL: "MARGIN_NORMAL",
        }.get(self.margin_type, self.margin_type)
        return (
            f"<{self.__class__.__module__}.{self.__class__.__name__} | id={self.agent_id}, rnd={self.prng}, "
            f"chart_weight={self.chart_weight}, fundamental_weight={self.fundamental_weight}, "
            f"noise_weight={self.noise_weight}, is_chart_following:{self.is_chart_following}, "
            f"margin_type={margin_type}, mean_reversion_time:{self.mean_reversion_time}, "
            f"noise_scale={self.noise_scale}, time_window_size={self.time_window_size}, "
            f"order_margin={self.order_margin}"
        )
```
