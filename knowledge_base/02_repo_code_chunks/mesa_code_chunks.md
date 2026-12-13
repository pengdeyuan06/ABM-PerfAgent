# Mesa Spatial ABM Source Code Chunks (Layer 2 Code RAG)

## Symbol: `_default_sugar_map_path` (`benchmarks/mesa_abm/model.py:23-30`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Top-level function**
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

def _default_sugar_map_path() -> Path:
    return (
        Path(mesa.__file__).resolve().parent
        / "examples"
        / "advanced"
        / "sugarscape_g1mt"
        / "sugar-map.txt"
    )
```

## Symbol: `get_distance` (`benchmarks/mesa_abm/model.py:33-39`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Top-level function**
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

def get_distance(cell_1, cell_2):
    """Calculate the Euclidean distance between two cell positions."""
    x1, y1 = cell_1.coordinate
    x2, y2 = cell_2.coordinate
    dx = x1 - x2
    dy = y1 - y2
    return math.sqrt(dx**2 + dy**2)
```

## Symbol: `flatten` (`benchmarks/mesa_abm/model.py:42-43`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Top-level function**
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

def flatten(list_of_lists):
    return [item for sublist in list_of_lists for item in sublist]
```

## Symbol: `geometric_mean` (`benchmarks/mesa_abm/model.py:46-47`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Top-level function**
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

def geometric_mean(list_of_prices):
    return np.exp(np.log(list_of_prices).mean())
```

## Symbol: `get_trade` (`benchmarks/mesa_abm/model.py:50-53`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Top-level function**
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

def get_trade(agent):
    if isinstance(agent, Trader):
        return agent.trade_partners
    return None
```

## Symbol: `Trader.__init__` (`benchmarks/mesa_abm/model.py:59-77`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def __init__(
        self,
        model,
        cell,
        sugar=0,
        spice=0,
        metabolism_sugar=0,
        metabolism_spice=0,
        vision=0,
    ):
        super().__init__(model)
        self.cell = cell
        self.sugar = sugar
        self.spice = spice
        self.metabolism_sugar = metabolism_sugar
        self.metabolism_spice = metabolism_spice
        self.vision = vision
        self.prices = []
        self.trade_partners = []
```

## Symbol: `Trader.get_trader` (`benchmarks/mesa_abm/model.py:79-82`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def get_trader(self, cell):
        for agent in cell.agents:
            if isinstance(agent, Trader):
                return agent
```

## Symbol: `Trader.calculate_welfare` (`benchmarks/mesa_abm/model.py:84-88`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def calculate_welfare(self, sugar, spice):
        m_total = self.metabolism_sugar + self.metabolism_spice
        return sugar ** (self.metabolism_sugar / m_total) * spice ** (
            self.metabolism_spice / m_total
        )
```

## Symbol: `Trader.is_starved` (`benchmarks/mesa_abm/model.py:90-91`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def is_starved(self):
        return (self.sugar <= 0) or (self.spice <= 0)
```

## Symbol: `Trader.calculate_MRS` (`benchmarks/mesa_abm/model.py:93-94`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def calculate_MRS(self, sugar, spice):
        return (spice / self.metabolism_spice) / (sugar / self.metabolism_sugar)
```

## Symbol: `Trader.calculate_sell_spice_amount` (`benchmarks/mesa_abm/model.py:96-103`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def calculate_sell_spice_amount(self, price):
        if price >= 1:
            sugar = 1
            spice = int(price)
        else:
            sugar = int(1 / price)
            spice = 1
        return sugar, spice
```

## Symbol: `Trader.sell_spice` (`benchmarks/mesa_abm/model.py:105-109`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def sell_spice(self, other, sugar, spice):
        self.sugar += sugar
        other.sugar -= sugar
        self.spice -= spice
        other.spice += spice
```

## Symbol: `Trader.maybe_sell_spice` (`benchmarks/mesa_abm/model.py:111-139`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def maybe_sell_spice(self, other, price, welfare_self, welfare_other):
        sugar_exchanged, spice_exchanged = self.calculate_sell_spice_amount(price)

        self_sugar = self.sugar + sugar_exchanged
        other_sugar = other.sugar - sugar_exchanged
        self_spice = self.spice - spice_exchanged
        other_spice = other.spice + spice_exchanged

        if (
            (self_sugar <= 0)
            or (other_sugar <= 0)
            or (self_spice <= 0)
            or (other_spice <= 0)
        ):
            return False

        both_agents_better_off = (
            welfare_self < self.calculate_welfare(self_sugar, self_spice)
        ) and (welfare_other < other.calculate_welfare(other_sugar, other_spice))

        mrs_not_crossing = self.calculate_MRS(
            self_sugar, self_spice
        ) > other.calculate_MRS(other_sugar, other_spice)

        if not (both_agents_better_off and mrs_not_crossing):
            return False

        self.sell_spice(other, sugar_exchanged, spice_exchanged)
        return True
```

## Symbol: `Trader.trade` (`benchmarks/mesa_abm/model.py:141-169`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def trade(self, other):
        assert self.sugar > 0
        assert self.spice > 0
        assert other.sugar > 0
        assert other.spice > 0

        mrs_self = self.calculate_MRS(self.sugar, self.spice)
        mrs_other = other.calculate_MRS(other.sugar, other.spice)

        welfare_self = self.calculate_welfare(self.sugar, self.spice)
        welfare_other = other.calculate_welfare(other.sugar, other.spice)

        if math.isclose(mrs_self, mrs_other):
            return

        price = math.sqrt(mrs_self * mrs_other)

        if mrs_self > mrs_other:
            sold = self.maybe_sell_spice(other, price, welfare_self, welfare_other)
            if not sold:
                return
        else:
            sold = other.maybe_sell_spice(self, price, welfare_other, welfare_self)
            if not sold:
                return

        self.prices.append(price)
        self.trade_partners.append(other.unique_id)
        self.trade(other)
```

## Symbol: `Trader.move` (`benchmarks/mesa_abm/model.py:171-201`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def move(self):
        neighboring_cells = [
            cell
            for cell in self.cell.get_neighborhood(self.vision, include_center=True)
            if cell.is_empty
        ]

        welfares = [
            self.calculate_welfare(
                self.sugar + cell.sugar,
                self.spice + cell.spice,
            )
            for cell in neighboring_cells
        ]

        max_welfare = max(welfares)
        candidates = [
            cell
            for cell, welfare in zip(neighboring_cells, welfares)
            if math.isclose(welfare, max_welfare)
        ]

        min_dist = min(get_distance(self.cell, cell) for cell in candidates)

        final_candidates = [
            cell
            for cell in candidates
            if math.isclose(get_distance(self.cell, cell), min_dist, rel_tol=1e-02)
        ]

        self.cell = self.random.choice(final_candidates)
```

## Symbol: `Trader.eat` (`benchmarks/mesa_abm/model.py:203-210`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def eat(self):
        self.sugar += self.cell.sugar
        self.cell.sugar = 0
        self.sugar -= self.metabolism_sugar

        self.spice += self.cell.spice
        self.cell.spice = 0
        self.spice -= self.metabolism_spice
```

## Symbol: `Trader.maybe_die` (`benchmarks/mesa_abm/model.py:212-214`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def maybe_die(self):
        if self.is_starved():
            self.remove()
```

## Symbol: `Trader.trade_with_neighbors` (`benchmarks/mesa_abm/model.py:216-219`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `Trader(CellAgent)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def trade_with_neighbors(self):
        for a in self.cell.get_neighborhood(radius=self.vision).agents:
            self.trade(a)
        return
```

## Symbol: `SugarscapeG1mt.__init__` (`benchmarks/mesa_abm/model.py:225-288`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `SugarscapeG1mt(Model)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def __init__(
        self,
        width=50,
        height=50,
        initial_population=200,
        endowment_min=25,
        endowment_max=50,
        metabolism_min=1,
        metabolism_max=5,
        vision_min=1,
        vision_max=5,
        enable_trade=True,
        rng=None,
    ):
        super().__init__(rng=rng)
        self.width = width
        self.height = height
        self.enable_trade = enable_trade
        self.running = True

        self.grid = OrthogonalVonNeumannGrid(
            (self.width, self.height), torus=False, random=self.random
        )
        self.datacollector = mesa.DataCollector(
            model_reporters={
                "#Traders": lambda m: len(m.agents),
                "Trade Volume": lambda m: sum(len(a.trade_partners) for a in m.agents),
                "Price": lambda m: geometric_mean(
                    flatten([a.prices for a in m.agents])
                ),
            },
            agent_reporters={"Trade Network": lambda a: get_trade(a)},
        )

        self.sugar_distribution = np.genfromtxt(_default_sugar_map_path())
        self.spice_distribution = np.flip(self.sugar_distribution, 1)

        self.grid.add_property_layer(
            PropertyLayer.from_data("sugar", self.sugar_distribution)
        )
        self.grid.add_property_layer(
            PropertyLayer.from_data("spice", self.spice_distribution)
        )

        Trader.create_agents(
            self,
            initial_population,
            self.random.choices(self.grid.all_cells.cells, k=initial_population),
            sugar=self.rng.integers(
                endowment_min, endowment_max, (initial_population,), endpoint=True
            ),
            spice=self.rng.integers(
                endowment_min, endowment_max, (initial_population,), endpoint=True
            ),
            metabolism_sugar=self.rng.integers(
                metabolism_min, metabolism_max, (initial_population,), endpoint=True
            ),
            metabolism_spice=self.rng.integers(
                metabolism_min, metabolism_max, (initial_population,), endpoint=True
            ),
            vision=self.rng.integers(
                vision_min, vision_max, (initial_population,), endpoint=True
            ),
        )
```

## Symbol: `SugarscapeG1mt.step` (`benchmarks/mesa_abm/model.py:290-319`)
- **Layer**: Agent & Spatial Environment (Editable Model) | **Class**: `SugarscapeG1mt(Model)`
```python
# Module imports:
from __future__ import annotations
import math
from pathlib import Path
import mesa
import numpy as np
from mesa.discrete_space import CellAgent, OrthogonalVonNeumannGrid
from mesa.discrete_space.property_layer import PropertyLayer

    def step(self):
        self.grid.sugar.data = np.minimum(
            self.grid.sugar.data + 1, self.sugar_distribution
        )
        self.grid.spice.data = np.minimum(
            self.grid.spice.data + 1, self.spice_distribution
        )

        trader_shuffle = self.agents_by_type[Trader].shuffle()

        for agent in trader_shuffle:
            agent.prices = []
            agent.trade_partners = []
            agent.move()
            agent.eat()
            agent.maybe_die()

        if not self.enable_trade:
            self.datacollector.collect(self)
            return

        trader_shuffle = self.agents_by_type[Trader].shuffle()

        for agent in trader_shuffle:
            agent.trade_with_neighbors()

        self.datacollector.collect(self)
        agent_trades = self.datacollector._agent_records[self.steps]
        agent_trades = [agent for agent in agent_trades if agent[2] is not None]
        self.datacollector._agent_records[self.steps] = agent_trades
```
