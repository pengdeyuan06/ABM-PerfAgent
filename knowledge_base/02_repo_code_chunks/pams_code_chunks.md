# PAMS Financial ABM Source Code Chunks (Layer 2 Code RAG)

## Symbol: `AdaptiveOrderBook._remove` (`benchmarks/pams_abm/adapter.py:23-34`)
- **Layer**: Environment (Editable Adapter) | **Class**: `AdaptiveOrderBook(OrderBook)`
```python
# Module imports:
from __future__ import annotations
import heapq
import random
from typing import List, Optional, cast
from pams import Market, Order
from pams.logs.base import ExecutionLog, ExpirationLog, Logger
from pams.order_book import OrderBook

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

## Symbol: `AdaptiveOrderBook._check_expired_orders` (`benchmarks/pams_abm/adapter.py:36-66`)
- **Layer**: Environment (Editable Adapter) | **Class**: `AdaptiveOrderBook(OrderBook)`
```python
# Module imports:
from __future__ import annotations
import heapq
import random
from typing import List, Optional, cast
from pams import Market, Order
from pams.logs.base import ExecutionLog, ExpirationLog, Logger
from pams.order_book import OrderBook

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

## Symbol: `AdaptiveMarket.__init__` (`benchmarks/pams_abm/adapter.py:72-88`)
- **Layer**: Environment (Editable Adapter) | **Class**: `AdaptiveMarket(Market)`
```python
# Module imports:
from __future__ import annotations
import heapq
import random
from typing import List, Optional, cast
from pams import Market, Order
from pams.logs.base import ExecutionLog, ExpirationLog, Logger
from pams.order_book import OrderBook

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

## Symbol: `AdaptiveMarket._execution` (`benchmarks/pams_abm/adapter.py:90-123`)
- **Layer**: Environment (Editable Adapter) | **Class**: `AdaptiveMarket(Market)`
```python
# Module imports:
from __future__ import annotations
import heapq
import random
from typing import List, Optional, cast
from pams import Market, Order
from pams.logs.base import ExecutionLog, ExpirationLog, Logger
from pams.order_book import OrderBook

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

## Symbol: `OrderBook.__init__` (`vendor/pams/pams/order_book.py:14-28`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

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

## Symbol: `OrderBook.__repr__` (`vendor/pams/pams/order_book.py:30-32`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

    def __repr__(self) -> str:
        """Return the string representation of the order book."""
        return f"<{self.__class__.__module__}.{self.__class__.__name__} | is_buy={self.is_buy}>"
```

## Symbol: `OrderBook.add` (`vendor/pams/pams/order_book.py:34-52`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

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

## Symbol: `OrderBook._remove` (`vendor/pams/pams/order_book.py:54-76`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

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

## Symbol: `OrderBook.cancel` (`vendor/pams/pams/order_book.py:78-92`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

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

## Symbol: `OrderBook.get_best_order` (`vendor/pams/pams/order_book.py:94-103`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

    def get_best_order(self) -> Optional[Order]:
        """Get the order with the highest priority.

        Returns:
            :class:`pams.order.Order`, Optional: the order with the highest priority.

        """
        if len(self.priority_queue) > 0:
            return self.priority_queue[0]
        return None
```

## Symbol: `OrderBook.get_best_price` (`vendor/pams/pams/order_book.py:105-114`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

    def get_best_price(self) -> Optional[float]:
        """Get the order price with the highest priority.

        Returns:
            float, Optional: the order price with the highest priority.

        """
        if len(self.priority_queue) > 0:
            return self.priority_queue[0].price
        return None
```

## Symbol: `OrderBook.change_order_volume` (`vendor/pams/pams/order_book.py:116-132`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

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

## Symbol: `OrderBook._check_expired_orders` (`vendor/pams/pams/order_book.py:134-170`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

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

## Symbol: `OrderBook._set_time` (`vendor/pams/pams/order_book.py:172-184`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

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

## Symbol: `OrderBook._update_time` (`vendor/pams/pams/order_book.py:186-192`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

    def _update_time(self) -> None:
        """Update time (usually, it is called from market).

        Advance the time step and check expired orders.
        """
        self.time += 1
        self._check_expired_orders()
```

## Symbol: `OrderBook.__len__` (`vendor/pams/pams/order_book.py:194-201`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

    def __len__(self) -> int:
        """Get length of the order queue.

        Returns:
            int: length of the order queue.

        """
        return len(self.priority_queue)
```

## Symbol: `OrderBook.get_price_volume` (`vendor/pams/pams/order_book.py:203-223`)
- **Layer**: Environment (Upstream OrderBook - Read-Only Reference) | **Class**: `OrderBook(object)`
```python
# Module imports:
import heapq
from typing import Dict
from typing import List
from typing import Optional
from .logs.base import ExpirationLog
from .order import Cancel
from .order import Order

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

## Symbol: `Market.__init__` (`vendor/pams/pams/market.py:53-96`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def __init__(
        self,
        market_id: int,
        prng: random.Random,
        simulator: "Simulator",  # type: ignore  # NOQA
        name: str,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialization.

        Args:
            market_id (int): market ID.
            prng (random.Random): pseudo random number generator for this market.
            simulator (:class:`pams.Simulator`): simulator that executes this market.
            name (str): market name.
            logger (Logger, Optional): logger.

        Returns:
            None

        """
        self.market_id: int = market_id
        self._prng = prng
        self.logger: Optional[Logger] = logger
        self._is_running: bool = False
        self.tick_size: float = 1.0
        self.chunk_size = 100
        self.sell_order_book: OrderBook = OrderBook(is_buy=False)
        self.buy_order_book: OrderBook = OrderBook(is_buy=True)
        self.time: int = -1
        self._market_prices: List[Optional[float]] = []
        self._last_executed_prices: List[Optional[float]] = []
        self._mid_prices: List[Optional[float]] = []
        self._fundamental_prices: List[Optional[float]] = []
        self._executed_volumes: List[int] = []
        self._executed_total_prices: List[float] = []
        self._transaction_fee_revenues: List[float] = []
        self._n_buy_orders: List[int] = []
        self._n_sell_orders: List[int] = []
        self._next_order_id: int = 0
        self.simulator: "Simulator" = simulator  # type: ignore  # NOQA
        self.name: str = name
        self.outstanding_shares: Optional[int] = None
        self.transaction_fee: Optional[TransactionFee] = None
```

## Symbol: `Market.__repr__` (`vendor/pams/pams/market.py:98-103`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def __repr__(self) -> str:
        """Return the string representation of the market."""
        return (
            f"<{self.__class__.__module__}.{self.__class__.__name__} | id={self.market_id}, name={self.name}, "
            f"tick_size={self.tick_size}, outstanding_shares={self.outstanding_shares}>"
        )
```

## Symbol: `Market.setup` (`vendor/pams/pams/market.py:105-132`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def setup(self, settings: Dict[str, Any], *args, **kwargs) -> None:  # type: ignore  # NOQA
        """Setup market configuration from setting format.

        Args:
            settings (Dict[str, Any]): market configuration. Usually, automatically set from json config of simulator.
                                       This must include the parameters "tickSize" and either "marketPrice"
                                       or "fundamentalPrice".
                                       This can include the parameter "outstandingShares" and "tradeVolume".
            *args: not used.
            **kwargs: not used.

        Returns:
            None

        """
        if "tickSize" not in settings:
            raise ValueError("tickSize is required")
        self.tick_size = settings["tickSize"]
        if "outstandingShares" in settings:
            if not isinstance(settings["outstandingShares"], int):
                raise ValueError("outstandingShares must be int")
            self.outstanding_shares = settings["outstandingShares"]
        if "marketPrice" in settings:
            self._market_prices = [float(settings["marketPrice"])]
        elif "fundamentalPrice" in settings:
            self._market_prices = [float(settings["fundamentalPrice"])]
        else:
            raise ValueError("fundamentalPrice or marketPrice is required for market")
```

## Symbol: `Market._extract_sequential_data_by_time` (`vendor/pams/pams/market.py:134-159`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _extract_sequential_data_by_time(
        self,
        times: Union[Iterable[int], None],
        parameters: List[Optional[T]],
        allow_none: bool = False,
    ) -> List[Optional[T]]:
        """Extract sequential parameters by time (internal method).

        Args:
            times (Union[Iterable[int], None]): range of time steps.
            parameters (List[Optional[T]]): referenced parameters.
            allow_none (bool): whether a None result can be returned.

        Returns:
            List[Optional[T]]: extracted parameters.

        """
        if times is None:
            times = range(self.time + 1)
        times = list(times)
        if sum(t > self.time for t in times) > 0:
            raise AssertionError("Cannot refer the future parameters")
        result = [parameters[t] for t in times]
        if not allow_none and None in result:
            raise AssertionError
        return result
```

## Symbol: `Market._extract_data_by_time` (`vendor/pams/pams/market.py:161-185`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _extract_data_by_time(
        self,
        time: Union[int, None],
        parameters: List[Optional[T]],
        allow_none: bool = False,
    ) -> Optional[T]:
        """Extract a parameter by time (internal method).

        Args:
            time (Union[int, None]): time step.
            parameters (List[Optional[T]]): referenced parameters.
            allow_none (bool): whether a None result can be returned.

        Returns:
            Optional[T]: extracted parameter.

        """
        if time is None:
            time = self.time
        if time > self.time:
            raise AssertionError("Cannot refer the future parameters")
        result = parameters[time]
        if not allow_none and result is None:
            raise AssertionError
        return result
```

## Symbol: `Market.get_time` (`vendor/pams/pams/market.py:187-189`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_time(self) -> int:
        """Get time step."""
        return self.time
```

## Symbol: `Market.get_market_prices` (`vendor/pams/pams/market.py:191-208`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_market_prices(
        self, times: Union[Iterable[int], None] = None
    ) -> List[float]:
        """Get market prices.

        Args:
            times (Union[Iterable[int], None]): range of time steps.

        Returns:
            List[float]: extracted sequential data.

        """
        return cast(
            List[float],
            self._extract_sequential_data_by_time(
                times, self._market_prices, allow_none=False
            ),
        )
```

## Symbol: `Market.get_market_price` (`vendor/pams/pams/market.py:210-223`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_market_price(self, time: Union[int, None] = None) -> float:
        """Get market price.

        Args:
            time (Union[int, None]): time step.

        Returns:
            float: extracted data.

        """
        return cast(
            float,
            self._extract_data_by_time(time, self._market_prices, allow_none=False),
        )
```

## Symbol: `Market.get_mid_prices` (`vendor/pams/pams/market.py:225-239`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_mid_prices(
        self, times: Union[Iterable[int], None] = None
    ) -> List[Optional[float]]:
        """Get middle prices.

        Args:
            times (Union[Iterable[int], None]): time steps.

        Returns:
            List[Optional[float]]: middle prices.

        """
        return self._extract_sequential_data_by_time(
            times, self._mid_prices, allow_none=True
        )
```

## Symbol: `Market.get_mid_price` (`vendor/pams/pams/market.py:241-251`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_mid_price(self, time: Union[int, None] = None) -> Optional[float]:
        """Get middle price.

        Args:
            time (Union[int, None]): time step.

        Returns:
            float, Optional: middle price.

        """
        return self._extract_data_by_time(time, self._mid_prices, allow_none=True)
```

## Symbol: `Market.get_last_executed_prices` (`vendor/pams/pams/market.py:253-267`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_last_executed_prices(
        self, times: Union[Iterable[int], None] = None
    ) -> List[Optional[float]]:
        """Get prices executed last steps.

        Args:
            times (Union[Iterable[int], None]): time steps.

        Returns:
            List[Optional[float]]: prices.

        """
        return self._extract_sequential_data_by_time(
            times, self._last_executed_prices, allow_none=True
        )
```

## Symbol: `Market.get_last_executed_price` (`vendor/pams/pams/market.py:269-281`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_last_executed_price(self, time: Union[int, None] = None) -> Optional[float]:
        """Get price executed last step.

        Args:
            time (Union[int, None]): time step.

        Returns:
            float, Optional: price.

        """
        return self._extract_data_by_time(
            time, self._last_executed_prices, allow_none=True
        )
```

## Symbol: `Market.get_fundamental_prices` (`vendor/pams/pams/market.py:283-298`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_fundamental_prices(
        self, times: Union[Iterable[int], None] = None
    ) -> List[float]:
        """Get fundamental prices.

        Args:
            times (Union[Iterable[int], None]): time steps.

        Returns:
            List[float]: fundamental prices.

        """
        return cast(
            List[float],
            self._extract_sequential_data_by_time(times, self._fundamental_prices),
        )
```

## Symbol: `Market.get_fundamental_price` (`vendor/pams/pams/market.py:300-310`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_fundamental_price(self, time: Union[int, None] = None) -> float:
        """Get fundamental price.

        Args:
            time (Union[int, None]): time step.

        Returns:
            float: fundamental price.

        """
        return cast(float, self._extract_data_by_time(time, self._fundamental_prices))
```

## Symbol: `Market.get_executed_volumes` (`vendor/pams/pams/market.py:312-329`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_executed_volumes(
        self, times: Union[Iterable[int], None] = None
    ) -> List[int]:
        """Get executed volumes.

        Args:
            times (Union[Iterable[int], None]): time steps.

        Returns:
            List[int]: volumes.

        """
        return cast(
            List[int],
            self._extract_sequential_data_by_time(
                times, cast(List[Optional[int]], self._executed_volumes)
            ),
        )
```

## Symbol: `Market.get_executed_volume` (`vendor/pams/pams/market.py:331-346`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_executed_volume(self, time: Union[int, None] = None) -> int:
        """Get executed volume.

        Args:
            time (Union[int, None]): time step.

        Returns:
            int: volume.

        """
        return cast(
            int,
            self._extract_data_by_time(
                time, cast(List[Optional[int]], self._executed_volumes)
            ),
        )
```

## Symbol: `Market.get_executed_total_prices` (`vendor/pams/pams/market.py:348-365`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_executed_total_prices(
        self, times: Union[Iterable[int], None] = None
    ) -> List[float]:
        """Get executed total prices.

        Args:
            times (Union[Iterable[int], None]): time steps.

        Returns:
            List[float]: total prices.

        """
        return cast(
            List[float],
            self._extract_sequential_data_by_time(
                times, cast(List[Optional[int]], self._executed_total_prices)
            ),
        )
```

## Symbol: `Market.get_executed_total_price` (`vendor/pams/pams/market.py:367-382`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_executed_total_price(self, time: Union[int, None] = None) -> float:
        """Get executed total price.

        Args:
            time (Union[int, None]): time step.

        Returns:
            float: total price.

        """
        return cast(
            float,
            self._extract_data_by_time(
                time, cast(List[Optional[int]], self._executed_total_prices)
            ),
        )
```

## Symbol: `Market.get_transaction_fee_revenues` (`vendor/pams/pams/market.py:384-405`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_transaction_fee_revenues(
        self, times: Union[Iterable[int], None] = None
    ) -> List[float]:
        """Get the transaction fees collected by this market in each time step.

        The transaction fee revenue of a time step is the sum of the transaction fees charged to the buyers and
        the sellers of the executions in that time step. Negative fees (rebates) reduce it, so it can be
        negative. It is 0.0 if the market has no transaction fee.

        Args:
            times (Union[Iterable[int], None]): time steps.

        Returns:
            List[float]: transaction fee revenues.

        """
        return cast(
            List[float],
            self._extract_sequential_data_by_time(
                times, cast(List[Optional[float]], self._transaction_fee_revenues)
            ),
        )
```

## Symbol: `Market.get_transaction_fee_revenue` (`vendor/pams/pams/market.py:407-426`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_transaction_fee_revenue(self, time: Union[int, None] = None) -> float:
        """Get the transaction fees collected by this market in a time step.

        The transaction fee revenue of a time step is the sum of the transaction fees charged to the buyers and
        the sellers of the executions in that time step. Negative fees (rebates) reduce it, so it can be
        negative. It is 0.0 if the market has no transaction fee.

        Args:
            time (Union[int, None]): time step.

        Returns:
            float: transaction fee revenue.

        """
        return cast(
            float,
            self._extract_data_by_time(
                time, cast(List[Optional[float]], self._transaction_fee_revenues)
            ),
        )
```

## Symbol: `Market.get_cumulative_transaction_fee_revenue` (`vendor/pams/pams/market.py:428-448`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_cumulative_transaction_fee_revenue(
        self, time: Union[int, None] = None
    ) -> float:
        """Get the transaction fees collected by this market from time step 0 to a time step.

        This is the balance of the transaction fees of this market up to the time step, i.e., the sum of the
        transaction fee revenues (see :func:`get_transaction_fee_revenues`) from time step 0 to ``time``.
        Negative fees (rebates) reduce it, so it can be negative. It is 0.0 if the market has no transaction fee.

        Args:
            time (Union[int, None]): time step.

        Returns:
            float: cumulative transaction fee revenue.

        """
        if time is None:
            time = self.time
        if time > self.time:
            raise AssertionError("Cannot refer the future parameters")
        return sum(self._transaction_fee_revenues[: max(time + 1, 0)], 0.0)
```

## Symbol: `Market.get_n_buy_orders` (`vendor/pams/pams/market.py:450-465`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_n_buy_orders(self, times: Union[Iterable[int], None] = None) -> List[int]:
        """Get the number of buy orders.

        Args:
            times (Union[Iterable[int], None]): time steps.

        Returns:
            List[int]: number of buy orders.

        """
        return cast(
            List[int],
            self._extract_sequential_data_by_time(
                times, cast(List[Optional[int]], self._n_buy_orders)
            ),
        )
```

## Symbol: `Market.get_n_buy_order` (`vendor/pams/pams/market.py:467-482`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_n_buy_order(self, time: Union[int, None] = None) -> int:
        """Get the number of buy order.

        Args:
            time (Union[int, None]): time step.

        Returns:
            int: number of buy order.

        """
        return cast(
            int,
            self._extract_data_by_time(
                time, cast(List[Optional[int]], self._n_buy_orders)
            ),
        )
```

## Symbol: `Market.get_n_sell_orders` (`vendor/pams/pams/market.py:484-499`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_n_sell_orders(self, times: Union[Iterable[int], None] = None) -> List[int]:
        """Get the number of sell orders.

        Args:
            times (Union[Iterable[int], None]): time steps.

        Returns:
            List[int]: number of sell orders.

        """
        return cast(
            List[int],
            self._extract_sequential_data_by_time(
                times, cast(List[Optional[int]], self._n_sell_orders)
            ),
        )
```

## Symbol: `Market.get_n_sell_order` (`vendor/pams/pams/market.py:501-516`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_n_sell_order(self, time: Union[int, None] = None) -> int:
        """Get the number of sell order.

        Args:
            time (Union[int, None]): time step.

        Returns:
            int: number of sell order.

        """
        return cast(
            int,
            self._extract_data_by_time(
                time, cast(List[Optional[int]], self._n_sell_orders)
            ),
        )
```

## Symbol: `Market._fill_until` (`vendor/pams/pams/market.py:518-548`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _fill_until(self, time: int) -> None:
        if len(self._mid_prices) >= time + 1:
            return
        length = (time // self.chunk_size + 1) * self.chunk_size
        self._market_prices = self._market_prices + [
            None for _ in range(length - len(self._market_prices))
        ]
        self._mid_prices = self._mid_prices + [
            None for _ in range(length - len(self._mid_prices))
        ]
        self._last_executed_prices = self._last_executed_prices + [
            None for _ in range(length - len(self._last_executed_prices))
        ]
        self._fundamental_prices = self._fundamental_prices + [
            None for _ in range(length - len(self._fundamental_prices))
        ]
        self._executed_volumes = self._executed_volumes + [
            0 for _ in range(length - len(self._executed_volumes))
        ]
        self._executed_total_prices = self._executed_total_prices + [
            0 for _ in range(length - len(self._executed_total_prices))
        ]
        self._transaction_fee_revenues = self._transaction_fee_revenues + [
            0.0 for _ in range(length - len(self._transaction_fee_revenues))
        ]
        self._n_buy_orders = self._n_buy_orders + [
            0 for _ in range(length - len(self._n_buy_orders))
        ]
        self._n_sell_orders = self._n_sell_orders + [
            0 for _ in range(length - len(self._n_sell_orders))
        ]
```

## Symbol: `Market.get_vwap` (`vendor/pams/pams/market.py:550-568`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_vwap(self, time: Optional[int] = None) -> float:
        """Get VWAP.

        Args:
            time (int, Optional): time step.

        Returns:
            float: VWAP.

        """
        if time is None:
            time = self.time
        if time > self.time:
            raise AssertionError("Cannot refer the future parameters")
        if sum(self._executed_volumes[: time + 1]) == 0:
            return float("nan")
        return sum(self._executed_total_prices[: time + 1]) / sum(
            self._executed_volumes[: time + 1]
        )
```

## Symbol: `Market.is_running` (`vendor/pams/pams/market.py:570-578`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    @property
    def is_running(self) -> bool:
        """Get whether this market is running or not.

        Returns:
            bool: whether this market is running or not.

        """
        return self._is_running
```

## Symbol: `Market.get_best_buy_price` (`vendor/pams/pams/market.py:580-587`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_best_buy_price(self) -> Optional[float]:
        """Get the best buy price.

        Returns:
            float, Optional: the best buy price.

        """
        return self.buy_order_book.get_best_price()
```

## Symbol: `Market.get_best_sell_price` (`vendor/pams/pams/market.py:589-596`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_best_sell_price(self) -> Optional[float]:
        """Get the best sell price.

        Returns:
            float, Optional: the best sell price.

        """
        return self.sell_order_book.get_best_price()
```

## Symbol: `Market.get_sell_order_book` (`vendor/pams/pams/market.py:598-605`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_sell_order_book(self) -> Dict[Optional[float], int]:
        """Get sell order book.

        Returns:
            Dict[Optional[float], int]: sell order book.

        """
        return self.sell_order_book.get_price_volume()
```

## Symbol: `Market.get_buy_order_book` (`vendor/pams/pams/market.py:607-614`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def get_buy_order_book(self) -> Dict[Optional[float], int]:
        """Get buy order book.

        Returns:
            Dict[Optional[float], int]: buy order book.

        """
        return self.buy_order_book.get_price_volume()
```

## Symbol: `Market._get_tick_level_if_on_tick` (`vendor/pams/pams/market.py:616-642`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _get_tick_level_if_on_tick(self, price: float) -> Optional[int]:
        """Get the tick level of the price if the price is on a tick.

        A price is regarded as on a tick if ``price / tick_size`` is an integer up to
        floating point errors, e.g., 0.3 with tick size 0.1 (0.3 / 0.1 is 2.9999999999999996).
        The tolerance is 4 ULPs of the tick level (``4 * math.ulp(max(1.0, abs(ratio)))``,
        in tick units), capped at 0.25 tick. Converting an on-tick price (a decimal literal
        or ``tick_level * tick_size``) gives an error of at most about 1 ULP and each further
        addition or subtraction of ticks adds about 1 ULP, so a few arithmetic operations
        on the price are absorbed, while off-tick prices more than 4 ULPs away from a tick
        (e.g., 500000000001.001 with tick size 1.0) are still detected. The cap keeps
        half-tick prices off tick at huge tick levels (>= 2**49), where 4 ULPs would reach
        half a tick.

        Args:
            price (float): price.

        Returns:
            int, Optional: tick level if the price is on a tick, otherwise None.

        """
        ratio: float = price / self.tick_size
        tick_level: int = round(ratio)
        tolerance: float = min(4 * math.ulp(max(1.0, abs(ratio))), 0.25)
        if abs(ratio - tick_level) <= tolerance:
            return tick_level
        return None
```

## Symbol: `Market.convert_to_tick_level_rounded_lower` (`vendor/pams/pams/market.py:644-657`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def convert_to_tick_level_rounded_lower(self, price: float) -> int:
        """Convert price to tick level rounded lower.

        Args:
            price (float): price.

        Returns:
            int: price for tick level rounded lower.

        """
        tick_level: Optional[int] = self._get_tick_level_if_on_tick(price=price)
        if tick_level is not None:
            return tick_level
        return math.floor(price / self.tick_size)
```

## Symbol: `Market.convert_to_tick_level_rounded_upper` (`vendor/pams/pams/market.py:659-672`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def convert_to_tick_level_rounded_upper(self, price: float) -> int:
        """Convert price to tick level rounded upper.

        Args:
            price (float): price.

        Returns:
            int: price for tick level rounded upper.

        """
        tick_level: Optional[int] = self._get_tick_level_if_on_tick(price=price)
        if tick_level is not None:
            return tick_level
        return math.ceil(price / self.tick_size)
```

## Symbol: `Market.convert_to_tick_level` (`vendor/pams/pams/market.py:674-689`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def convert_to_tick_level(self, price: float, is_buy: bool) -> int:
        """Convert price to tick level.

        If it is buy order price, it is rounded lower. If it is sell order price, it is rounded upper.

        Args:
            price (float): price.
            is_buy (bool): buy order or not.

        Returns:
            int: price for tick level.

        """
        if is_buy:
            return self.convert_to_tick_level_rounded_lower(price=price)
        return self.convert_to_tick_level_rounded_upper(price=price)
```

## Symbol: `Market.convert_to_price` (`vendor/pams/pams/market.py:691-701`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def convert_to_price(self, tick_level: int) -> float:
        """Convert tick to price.

        Args:
            tick_level (int): tick level.

        Returns:
            float: price.

        """
        return self.tick_size * tick_level
```

## Symbol: `Market._set_time` (`vendor/pams/pams/market.py:703-757`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _set_time(self, time: int, next_fundamental_price: float) -> None:
        """Set time step (usually, only triggered by simulator).

        Args:
            time (int): time step.
            next_fundamental_price (float): next fundamental price.

        Returns:
            None

        """
        self.time = time
        logs: List[ExpirationLog] = self.buy_order_book._set_time(time)
        if self.logger is not None:
            for log in logs:
                log.read_and_write(logger=self.logger)
        logs_: List[ExpirationLog] = self.sell_order_book._set_time(time)
        if self.logger is not None:
            for log_ in logs_:
                log_.read_and_write(logger=self.logger)
        self._fill_until(time=time)
        self._fundamental_prices[self.time] = next_fundamental_price
        if self.time > 0:
            executed_prices: List[float] = cast(
                List[float],
                list(
                    filter(
                        lambda x: x is not None, self._last_executed_prices[: self.time]
                    )
                ),
            )
            self._last_executed_prices[self.time] = (
                executed_prices[-1] if len(executed_prices) > 0 else None
            )
            mid_prices: List[float] = cast(
                List[float],
                list(filter(lambda x: x is not None, self._mid_prices[: self.time])),
            )
            self._mid_prices[self.time] = (
                mid_prices[-1] if len(mid_prices) > 0 else None
            )
            market_prices: List[float] = cast(
                List[float],
                list(filter(lambda x: x is not None, self._market_prices[: self.time])),
            )
            self._market_prices[self.time] = (
                market_prices[-1] if len(market_prices) > 0 else None
            )
            if self.is_running:
                if self._last_executed_prices[self.time - 1] is not None:
                    self._market_prices[self.time] = self._last_executed_prices[
                        self.time
                    ]
                elif self._mid_prices[self.time - 1] is not None:
                    self._market_prices[self.time] = self._mid_prices[self.time]
```

## Symbol: `Market._update_time` (`vendor/pams/pams/market.py:759-795`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _update_time(self, next_fundamental_price: float) -> None:
        """Update time (usually, only triggered by simulator).

        Args:
            next_fundamental_price (float): next fundamental price.

        Returns:
            None

        """
        self.time += 1
        logs: List[ExpirationLog] = self.buy_order_book._set_time(self.time)
        if self.logger is not None:
            for log in logs:
                log.read_and_write(logger=self.logger)
        logs_: List[ExpirationLog] = self.sell_order_book._set_time(self.time)
        if self.logger is not None:
            for log_ in logs_:
                log_.read_and_write(logger=self.logger)
        self._fill_until(time=self.time)
        self._fundamental_prices[self.time] = next_fundamental_price
        if self.time > 0:
            self._last_executed_prices[self.time] = self._last_executed_prices[
                self.time - 1
            ]
            self._mid_prices[self.time] = self._mid_prices[self.time - 1]
            self._market_prices[self.time] = self._market_prices[self.time - 1]
            if self.is_running:
                if self._last_executed_prices[self.time - 1] is not None:
                    self._market_prices[self.time] = self._last_executed_prices[
                        self.time - 1
                    ]
                elif self._mid_prices[self.time - 1] is not None:
                    self._market_prices[self.time] = self._mid_prices[self.time - 1]
        else:
            if self._market_prices[self.time] is None:
                self._market_prices[self.time] = next_fundamental_price
```

## Symbol: `Market._cancel_order` (`vendor/pams/pams/market.py:797-832`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _cancel_order(self, cancel: Cancel) -> CancelLog:
        """Cancel order (usually, only triggered by simulator).

        Args:
            cancel (:class:`pams.order.Cancel`): cancel class.

        Returns:
            :class:`pams.logs.base.CancelLog`: cancel log.

        """
        if self.market_id != cancel.order.market_id:
            raise ValueError("this cancel order is for a different market")
        if cancel.order.order_id is None or cancel.order.placed_at is None:
            raise ValueError("the order is not submitted before")
        (self.buy_order_book if cancel.order.is_buy else self.sell_order_book).cancel(
            cancel=cancel
        )
        if cancel.placed_at is None:
            raise AssertionError
        self._update_market_price()

        log: CancelLog = CancelLog(
            order_id=cancel.order.order_id,
            market_id=cancel.order.market_id,
            cancel_time=cancel.placed_at,
            order_time=cancel.order.placed_at,
            agent_id=cancel.order.agent_id,
            is_buy=cancel.order.is_buy,
            kind=cancel.order.kind,
            volume=cancel.order.volume,
            price=cancel.order.price,
            ttl=cancel.order.ttl,
        )
        if self.logger is not None:
            log.read_and_write(logger=self.logger)
        return log
```

## Symbol: `Market._update_market_price` (`vendor/pams/pams/market.py:834-850`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _update_market_price(self) -> None:
        """Update market price (internal method)."""
        best_buy_price: Optional[float] = self.get_best_buy_price()
        best_sell_price: Optional[float] = self.get_best_sell_price()
        if best_buy_price is None or best_sell_price is None:
            self._mid_prices[self.time] = None
        else:
            self._mid_prices[self.time] = (
                (best_sell_price + best_buy_price) / 2.0
                if best_sell_price is not None and best_buy_price is not None
                else None
            )
        if self.is_running:
            if self._last_executed_prices[self.time] is not None:
                self._market_prices[self.time] = self._last_executed_prices[self.time]
            elif self._mid_prices[self.time] is not None:
                self._market_prices[self.time] = self._mid_prices[self.time]
```

## Symbol: `Market._execute_orders` (`vendor/pams/pams/market.py:852-919`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _execute_orders(
        self, price: float, volume: int, buy_order: Order, sell_order: Order
    ) -> ExecutionLog:
        """Execute orders (internal method).

        If ``transaction_fee`` is set, its ``compute_fees`` is called before the volume is subtracted from the
        orders, the fees are recorded in the execution log, and their sum is added to the transaction fee revenue
        of the current time step. Otherwise, the fees are 0.0.

        Args:
            price (float): price.
            volume (int): volume.
            buy_order (:class:`pams.order.Order`): buy order.
            sell_order (:class:`pams.order.Order`): sell order.

        Returns:
            :class:`pams.logs.base.ExecutionLog`: execution log.

        """
        if not self.is_running:
            raise AssertionError("market is not running")
        if buy_order.market_id != self.market_id:
            raise ValueError("buy order is not for this market")
        if sell_order.market_id != self.market_id:
            raise ValueError("sell order is not for this market")

        if buy_order.placed_at is None:
            raise ValueError("buy order is not submitted yet")
        if sell_order.placed_at is None:
            raise ValueError("sell order is not submitted yet")

        if volume <= 0:
            raise AssertionError

        transaction_fees: Tuple[float, float] = (0.0, 0.0)
        if self.transaction_fee is not None:
            transaction_fees = self.transaction_fee.compute_fees(
                price=price, volume=volume, buy_order=buy_order, sell_order=sell_order
            )
        buy_transaction_fee, sell_transaction_fee = transaction_fees
        log: ExecutionLog = ExecutionLog(
            market_id=self.market_id,
            time=self.time,
            buy_agent_id=buy_order.agent_id,
            sell_agent_id=sell_order.agent_id,
            buy_order_id=cast(int, buy_order.order_id),
            sell_order_id=cast(int, sell_order.order_id),
            price=price,
            volume=volume,
            buy_transaction_fee=buy_transaction_fee,
            sell_transaction_fee=sell_transaction_fee,
        )

        self.buy_order_book.change_order_volume(order=buy_order, delta=-volume)
        self.sell_order_book.change_order_volume(order=sell_order, delta=-volume)

        self._last_executed_prices[self.time] = price
        self._executed_volumes[self.time] += volume
        self._executed_total_prices[self.time] += volume * price
        self._transaction_fee_revenues[self.time] += (
            buy_transaction_fee + sell_transaction_fee
        )
        self._update_market_price()

        # ToDo: Agent modification will be handled in simulator
        if self.logger is not None:
            log.read_and_write(logger=self.logger)
        return log
```

## Symbol: `Market._add_order` (`vendor/pams/pams/market.py:921-974`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _add_order(self, order: Order) -> OrderLog:
        """Add order (usually, only triggered by runner).

        Args:
            order (:class:`pams.order.Order`): order.

        Returns:
            :class:`pams.logs.base.OrderLog`: order log.

        """
        if order.market_id != self.market_id:
            raise ValueError("order is not for this market")
        if order.placed_at is not None:
            raise ValueError("the order is already submitted")
        if order.order_id is not None:
            raise ValueError("the order is already submitted")
        if order.price is not None:
            tick_level: Optional[int] = self._get_tick_level_if_on_tick(
                price=order.price
            )
            if tick_level is None:
                warnings.warn(
                    "order price does not accord to the tick size. price will be modified",
                    stacklevel=2,
                )
                tick_level = self.convert_to_tick_level(
                    price=order.price, is_buy=order.is_buy
                )
            order.price = self.convert_to_price(tick_level=tick_level)
        order.order_id = self._next_order_id
        self._next_order_id += 1
        (self.buy_order_book if order.is_buy else self.sell_order_book).add(order=order)
        if order.placed_at != self.time:
            raise AssertionError
        self._update_market_price()
        if order.is_buy:
            self._n_buy_orders[self.time] += 1
        else:
            self._n_sell_orders[self.time] += 1

        log: OrderLog = OrderLog(
            order_id=order.order_id,
            market_id=order.market_id,
            time=cast(int, order.placed_at),
            agent_id=order.agent_id,
            is_buy=order.is_buy,
            kind=order.kind,
            volume=order.volume,
            price=order.price,
            ttl=order.ttl,
        )
        if self.logger is not None:
            log.read_and_write(logger=self.logger)
        return log
```

## Symbol: `Market.remain_executable_orders` (`vendor/pams/pams/market.py:976-1020`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def remain_executable_orders(self) -> bool:
        """Check if there are remain executable orders in this market.

        When both sides have market orders and their total volumes differ, the excess
        market orders have to be absorbed by the limit orders of the other side.
        Otherwise, the execution price cannot be determined and nothing is executed
        (special quote), even if some orders could be matched.

        Returns:
            bool: whether some orders is executable or not.

        """
        if len(self.sell_order_book) == 0:
            return False
        if len(self.buy_order_book) == 0:
            return False
        sell_best: Order = cast(Order, self.sell_order_book.get_best_order())
        buy_best: Order = cast(Order, self.buy_order_book.get_best_order())
        if sell_best.price is not None or buy_best.price is not None:
            if sell_best.price is not None and buy_best.price is not None:
                return sell_best.price <= buy_best.price
            return True
        sell_book: Dict[Optional[float], int] = self.sell_order_book.get_price_volume()
        buy_book: Dict[Optional[float], int] = self.buy_order_book.get_price_volume()
        if None not in sell_book or None not in buy_book:
            raise AssertionError
        if sell_book[None] != buy_book[None]:
            # the excess market orders of the larger side have to be absorbed
            # by the limit orders of the other side. Otherwise, as in a batch
            # auction, the execution price cannot be determined and no execution
            # happens (special quote).
            if sell_book[None] < buy_book[None]:
                additional_required_volume = buy_book[None] - sell_book[None]
                sell_book.pop(None)
                return sum(sell_book.values()) >= additional_required_volume
            additional_required_volume = sell_book[None] - buy_book[None]
            buy_book.pop(None)
            return sum(buy_book.values()) >= additional_required_volume
        sell_book.pop(None)
        buy_book.pop(None)
        if len(sell_book) == 0 or len(buy_book) == 0:
            return False
        return min(list(cast(Dict[float, int], sell_book).keys())) <= max(
            list(cast(Dict[float, int], buy_book).keys())
        )
```

## Symbol: `Market._get_execution_price` (`vendor/pams/pams/market.py:1022-1055`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    @staticmethod
    def _get_execution_price(buy_order: Order, sell_order: Order) -> Optional[float]:
        """Get the execution price of a matched pair of orders (internal method).

        If only one of the orders is a market order, the price of the other order is
        used. If both are limit orders, the price of the earlier order is used. When
        both orders are placed at the same time, the order with the smaller order ID is
        regarded as the earlier one.

        Args:
            buy_order (:class:`pams.order.Order`): buy order.
            sell_order (:class:`pams.order.Order`): sell order.

        Returns:
            float, Optional: execution price. None if both orders are market orders.

        """
        if buy_order.price is None:
            return sell_order.price
        if sell_order.price is None:
            return buy_order.price
        if buy_order.placed_at == sell_order.placed_at:
            if buy_order.order_id is None or sell_order.order_id is None:
                raise AssertionError
            if buy_order.order_id < sell_order.order_id:
                return buy_order.price
            if buy_order.order_id > sell_order.order_id:
                return sell_order.price
            raise AssertionError
        return (
            buy_order.price
            if cast(int, buy_order.placed_at) < cast(int, sell_order.placed_at)
            else sell_order.price
        )
```

## Symbol: `Market._pop_next_order` (`vendor/pams/pams/market.py:1057-1081`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    @staticmethod
    def _pop_next_order(
        order_book: OrderBook, popped_orders: List[Order]
    ) -> Optional[Order]:
        """Pop the next order to be executed from the order book (internal method).

        The popped order is appended to ``popped_orders`` so that it can be pushed back
        to the order book afterwards.

        Args:
            order_book (:class:`pams.order_book.OrderBook`): buy or sell order book.
            popped_orders (List[:class:`pams.order.Order`]): orders popped so far.

        Returns:
            :class:`pams.order.Order`, Optional: the popped order. None if the order
            book is empty.

        """
        if len(order_book.priority_queue) == 0:
            return None
        order: Order = heapq.heappop(order_book.priority_queue)
        popped_orders.append(order)
        if order.volume == 0:
            raise AssertionError
        return order
```

## Symbol: `Market._collect_pending_executions` (`vendor/pams/pams/market.py:1083-1155`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _collect_pending_executions(
        self, popped_buy_orders: List[Order], popped_sell_orders: List[Order]
    ) -> Tuple[List[Tuple[int, Order, Order]], Optional[float]]:
        """Collect pending executions by matching the best orders (internal method).

        Orders are popped from the order books and appended to ``popped_buy_orders``
        and ``popped_sell_orders`` until one of the order books is exhausted or the
        prices of the current buy and sell orders do not cross. The popped orders are
        not pushed back to the order books in this method.

        Args:
            popped_buy_orders (List[:class:`pams.order.Order`]): list to which the
                popped buy orders are appended.
            popped_sell_orders (List[:class:`pams.order.Order`]): list to which the
                popped sell orders are appended.

        Returns:
            Tuple[List[Tuple[int, Order, Order]], Optional[float]]: pending executions
            as tuples of volume, buy order and sell order, and the execution price
            (None if it is not determined).

        """
        pending: List[Tuple[int, Order, Order]] = []

        buy_order: Order
        sell_order: Order
        next_order: Optional[Order]
        # Both remaining volumes start at 0, so that the first buy and sell orders are
        # also popped by _pop_next_order, which checks that they have volume.
        buy_order_volume_tmp: int = 0
        sell_order_volume_tmp: int = 0
        price: Optional[float] = None
        while True:
            if buy_order_volume_tmp != 0 and sell_order_volume_tmp != 0:
                raise AssertionError
            if buy_order_volume_tmp == 0:
                next_order = self._pop_next_order(
                    order_book=self.buy_order_book, popped_orders=popped_buy_orders
                )
                if next_order is None:
                    break
                buy_order = next_order
                buy_order_volume_tmp = buy_order.volume
            if sell_order_volume_tmp == 0:
                next_order = self._pop_next_order(
                    order_book=self.sell_order_book, popped_orders=popped_sell_orders
                )
                if next_order is None:
                    break
                sell_order = next_order
                sell_order_volume_tmp = sell_order.volume
            if (
                buy_order.price is not None
                and sell_order.price is not None
                and buy_order.price < sell_order.price
            ):
                break
            volume = min(buy_order_volume_tmp, sell_order_volume_tmp)
            if volume == 0:
                raise AssertionError
            buy_order_volume_tmp -= volume
            sell_order_volume_tmp -= volume
            if buy_order_volume_tmp < 0:
                raise AssertionError
            if sell_order_volume_tmp < 0:
                raise AssertionError
            pair_price: Optional[float] = self._get_execution_price(
                buy_order=buy_order, sell_order=sell_order
            )
            if pair_price is not None:
                price = pair_price
            pending.append((volume, buy_order, sell_order))
        return pending, price
```

## Symbol: `Market._execution` (`vendor/pams/pams/market.py:1157-1198`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def _execution(self) -> List[ExecutionLog]:
        """Execute for market (usually, only triggered by runner).

        The best buy and sell orders are matched as long as their prices cross, and all
        the matched volumes are executed at a single price, which is determined by the
        last matched pair including a limit order.

        Returns:
            List[:class:`pams.logs.base.ExecutionLog`]: execution logs.

        """
        if not self.remain_executable_orders():
            return []
        popped_buy_orders: List[Order] = []
        popped_sell_orders: List[Order] = []
        pending: List[Tuple[int, Order, Order]]
        price: Optional[float]
        pending, price = self._collect_pending_executions(
            popped_buy_orders=popped_buy_orders, popped_sell_orders=popped_sell_orders
        )
        if price is None:
            raise AssertionError
        # TODO: faster impl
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
                price=cast(float, price), volume=x[0], buy_order=x[1], sell_order=x[2]
            )
            for x in pending
        ]
        if self.remain_executable_orders():
            raise AssertionError
        return logs
```

## Symbol: `Market.change_fundamental_price` (`vendor/pams/pams/market.py:1200-1215`)
- **Layer**: Environment (Upstream Market - Read-Only Reference) | **Class**: `Market(object)`
```python
# Module imports:
import heapq
import math
import random
import warnings
from typing import Any
from typing import Dict
from typing import Iterable
from typing import List
from typing import Optional
from typing import Tuple
from typing import TypeVar
from typing import Union
from typing import cast
from .logs.base import CancelLog
from .logs.base import ExecutionLog
from .logs.base import ExpirationLog
from .logs.base import Logger
from .logs.base import OrderLog
from .order import Cancel
from .order import Order
from .order_book import OrderBook
from .transaction_fees import TransactionFee

    def change_fundamental_price(self, scale: float) -> None:
        """Change fundamental price.

        Args:
            scale (float): scale.

        Returns:
            None

        """
        time: int = self.time
        current_fundamental: float = self.get_fundamental_price(time=time)
        new_fundamental: float = current_fundamental * scale
        self._fundamental_prices[time] = new_fundamental
        self.simulator.fundamentals.prices[self.market_id][time] = new_fundamental
        self.simulator.fundamentals._generated_until = time
```

## Symbol: `FCNAgent.__init__` (`vendor/pams/pams/agents/fcn_agent.py:47-60`)
- **Layer**: Agent Decision (Upstream FCNAgent - Read-Only Reference) | **Class**: `FCNAgent(Agent)`
```python
# Module imports:
import math
import random
from typing import Any
from typing import Dict
from typing import List
from typing import Optional
from typing import Union
from ..logs.base import Logger
from ..market import Market
from ..order import LIMIT_ORDER
from ..order import Cancel
from ..order import Order
from ..utils.json_random import JsonRandom
from .base import Agent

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

## Symbol: `FCNAgent.is_finite` (`vendor/pams/pams/agents/fcn_agent.py:62-72`)
- **Layer**: Agent Decision (Upstream FCNAgent - Read-Only Reference) | **Class**: `FCNAgent(Agent)`
```python
# Module imports:
import math
import random
from typing import Any
from typing import Dict
from typing import List
from typing import Optional
from typing import Union
from ..logs.base import Logger
from ..market import Market
from ..order import LIMIT_ORDER
from ..order import Cancel
from ..order import Order
from ..utils.json_random import JsonRandom
from .base import Agent

    def is_finite(self, x: float) -> bool:
        """Determine if it is a valid value.

        Args:
            x (float): value.

        Return:
            bool: whether or not it is a valid (not NaN, finite) value.

        """
        return not math.isnan(x) and not math.isinf(x)
```

## Symbol: `FCNAgent.setup` (`vendor/pams/pams/agents/fcn_agent.py:74-120`)
- **Layer**: Agent Decision (Upstream FCNAgent - Read-Only Reference) | **Class**: `FCNAgent(Agent)`
```python
# Module imports:
import math
import random
from typing import Any
from typing import Dict
from typing import List
from typing import Optional
from typing import Union
from ..logs.base import Logger
from ..market import Market
from ..order import LIMIT_ORDER
from ..order import Cancel
from ..order import Order
from ..utils.json_random import JsonRandom
from .base import Agent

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

## Symbol: `FCNAgent.submit_orders` (`vendor/pams/pams/agents/fcn_agent.py:122-134`)
- **Layer**: Agent Decision (Upstream FCNAgent - Read-Only Reference) | **Class**: `FCNAgent(Agent)`
```python
# Module imports:
import math
import random
from typing import Any
from typing import Dict
from typing import List
from typing import Optional
from typing import Union
from ..logs.base import Logger
from ..market import Market
from ..order import LIMIT_ORDER
from ..order import Cancel
from ..order import Order
from ..utils.json_random import JsonRandom
from .base import Agent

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

## Symbol: `FCNAgent.submit_orders_by_market` (`vendor/pams/pams/agents/fcn_agent.py:136-253`)
- **Layer**: Agent Decision (Upstream FCNAgent - Read-Only Reference) | **Class**: `FCNAgent(Agent)`
```python
# Module imports:
import math
import random
from typing import Any
from typing import Dict
from typing import List
from typing import Optional
from typing import Union
from ..logs.base import Logger
from ..market import Market
from ..order import LIMIT_ORDER
from ..order import Cancel
from ..order import Order
from ..utils.json_random import JsonRandom
from .base import Agent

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

## Symbol: `FCNAgent.__repr__` (`vendor/pams/pams/agents/fcn_agent.py:255-273`)
- **Layer**: Agent Decision (Upstream FCNAgent - Read-Only Reference) | **Class**: `FCNAgent(Agent)`
```python
# Module imports:
import math
import random
from typing import Any
from typing import Dict
from typing import List
from typing import Optional
from typing import Union
from ..logs.base import Logger
from ..market import Market
from ..order import LIMIT_ORDER
from ..order import Cancel
from ..order import Order
from ..utils.json_random import JsonRandom
from .base import Agent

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
