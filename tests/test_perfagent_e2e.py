"""End-to-end verification of ABM-PerfAgent across PAMS and Official Mesa SugarscapeG1mt."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from perfagent.server import API_KEY, app

HEADERS = {"X-API-Key": API_KEY}
CLIENT = TestClient(app)
REPO_ROOT = Path(__file__).resolve().parent.parent


def test_health_and_auth() -> None:
    r = CLIENT.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert set(body["targets_available"]) >= {"pams", "mesa"}
    assert CLIENT.get("/targets").status_code == 401
    assert CLIENT.get("/targets", headers=HEADERS).status_code == 200


def test_profile_returns_clean_rag_query_on_both_abms() -> None:
    for target in ("pams", "mesa"):
        r = CLIENT.post("/profile", headers=HEADERS, json={"target": target, "top_k": 8})
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert "rag_query" in body and len(body["rag_query"]) > 30
        assert "summary_markdown" in body
        print(f"\n[PROFILE {target.upper()}] rag_query={body['rag_query']}")


def test_anti_cheat_blocks_protected_paths() -> None:
    resp = CLIENT.post(
        "/apply_and_verify",
        headers=HEADERS,
        json={
            "target": "pams",
            "hypothesis": "Malicious attempt to tamper with upstream PAMS",
            "file_edits": [
                {
                    "path": "vendor/pams/pams/order_book.py",
                    "target": "heapq.heapify",
                    "replacement": "# hacked",
                }
            ],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["passed"] is False
    assert data["anti_cheat_blocked"] is True
    assert data["divergence_channel"] == "anti_cheat"
    # Remove test-generated anti-cheat lesson card so repo stays clean
    (REPO_ROOT / "knowledge_base" / "03_dynamic_memory" / "lesson_pams-blocked.md").unlink(
        missing_ok=True
    )


def test_pams_ast_symbol_edits_and_dify_raw_chaining() -> None:
    payload = {
        "target": "pams",
        "hypothesis": "AST symbol_edits: incremental heappush O(k log n) + set-filtered batch expiration O(m+n)",
        "symbol_edits": [
            {
                "path": "benchmarks/pams_abm/adapter.py",
                "symbol": "AdaptiveOrderBook._check_expired_orders",
                "replacement": """def _check_expired_orders(self) -> List[ExpirationLog]:
    delete_keys: List[int] = [
        key for key in self.expire_time_list if key < self.time
    ]
    if not delete_keys:
        return []
    delete_orders: List[Order] = [
        order for key in delete_keys for order in self.expire_time_list[key]
    ]
    if not delete_orders:
        for key in delete_keys:
            self.expire_time_list.pop(key)
        return []
    logs: List[ExpirationLog] = [
        ExpirationLog(
            order_id=o.order_id,
            market_id=o.market_id,
            time=self.time,
            order_time=o.placed_at,
            agent_id=o.agent_id,
            is_buy=o.is_buy,
            kind=o.kind,
            volume=o.volume,
            price=o.price,
            ttl=o.ttl,
        )
        for o in delete_orders
    ]
    delete_ids = {id(o) for o in delete_orders}
    self.priority_queue = [o for o in self.priority_queue if id(o) not in delete_ids]
    heapq.heapify(self.priority_queue)
    for key in delete_keys:
        self.expire_time_list.pop(key)
    return logs""",
            },
            {
                "path": "benchmarks/pams_abm/adapter.py",
                "symbol": "AdaptiveMarket._execution",
                "replacement": """def _execution(self) -> List[ExecutionLog]:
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
    buy_q = self.buy_order_book.priority_queue
    for order in popped_buy_orders:
        heapq.heappush(buy_q, order)
    sell_q = self.sell_order_book.priority_queue
    for order in popped_sell_orders:
        heapq.heappush(sell_q, order)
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
    return logs""",
            },
        ],
    }

    # Wrap in markdown fences to verify Gemini output resilience
    v_resp = CLIENT.post(
        "/apply_and_verify",
        headers={**HEADERS, "Content-Type": "text/plain"},
        content="```json\n" + json.dumps(payload) + "\n```",
    )
    assert v_resp.status_code == 200
    v_data = v_resp.json()
    assert v_data["passed"] is True, v_data
    assert v_data["rng_matched"] is True
    assert v_data["checked_steps"] == 36

    # Pass raw /apply_and_verify text body directly to /benchmark (exact Dify workflow chaining!)
    b_resp = CLIENT.post(
        "/benchmark",
        headers={**HEADERS, "Content-Type": "application/json"},
        content=json.dumps({**v_data, "seeds": [42, 43], "repeats": 2}),
    )
    assert b_resp.status_code == 200
    b_data = b_resp.json()
    assert b_data["ok"] is True
    assert b_data["speedup_sim"] > 3.0, b_data
    print("\n[PAMS AST E2E]\n" + b_data["summary_markdown"])

    # Pass raw /benchmark text body directly to /accept (exact Dify workflow chaining!)
    a_resp = CLIENT.post(
        "/accept",
        headers={**HEADERS, "Content-Type": "application/json"},
        content=b_resp.text,
    )
    assert a_resp.status_code == 200
    assert a_resp.json()["accepted"] is True


def test_pams_butterfly_effect_and_auto_rollback_chaining() -> None:
    v_resp = CLIENT.post(
        "/apply_and_verify",
        headers=HEADERS,
        json={
            "target": "pams",
            "hypothesis": "Buggy off-by-one expiration boundary triggering butterfly effect",
            "symbol_edits": [
                {
                    "path": "benchmarks/pams_abm/adapter.py",
                    "symbol": "AdaptiveOrderBook._check_expired_orders",
                    "replacement": """def _check_expired_orders(self) -> List[ExpirationLog]:
    delete_orders: List[Order] = sum(
        [value for key, value in self.expire_time_list.items() if key <= self.time],
        [],
    )
    delete_keys: List[int] = [
        key for key, value in self.expire_time_list.items() if key <= self.time
    ]
    logs: List[ExpirationLog] = []
    if len(delete_orders) == 0:
        return logs
    for delete_order in delete_orders:
        logs.append(
            ExpirationLog(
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
        )
        self.priority_queue.remove(delete_order)
    heapq.heapify(self.priority_queue)
    for key in delete_keys:
        self.expire_time_list.pop(key)
    return logs""",
                }
            ],
        },
    )
    assert v_resp.status_code == 200
    v_data = v_resp.json()
    assert v_data["passed"] is False
    assert v_data["first_divergence_step"] == 6
    assert v_data["divergence_channel"] == "expirations"

    # Chain raw /apply_and_verify response directly into /rollback (exact Dify failure branch!)
    rb_resp = CLIENT.post(
        "/rollback",
        headers={**HEADERS, "Content-Type": "application/json"},
        content=v_resp.text,
    )
    assert rb_resp.status_code == 200
    rb_data = rb_resp.json()
    assert rb_data["rolled_back"] is True
    assert rb_data["workspace_removed"] is True
    assert rb_data["ledger_record"]["decision"] == "REJECT_DETERMINISM"
    card_path = rb_data["ledger_record"]["memory_card_path"]
    assert card_path is not None and (REPO_ROOT / card_path).is_file()
    (REPO_ROOT / card_path).unlink(missing_ok=True)


def test_official_mesa_sugarscape_ast_optimization_passes_and_speeds_up() -> None:
    """Optimize 100% unmodified official Mesa 3.5.4 SugarscapeG1mt via AST symbol_edits."""
    v_resp = CLIENT.post(
        "/apply_and_verify",
        headers=HEADERS,
        json={
            "target": "mesa",
            "hypothesis": (
                "Memoize static grid neighborhoods, bypass PropertyLayer descriptors via direct "
                "NumPy array indexing, precompute constant Cobb-Douglas exponents, and avoid duplicate distance passes."
            ),
            "symbol_edits": [
                {
                    "path": "benchmarks/mesa_abm/model.py",
                    "symbol": "Trader.__init__",
                    "replacement": """def __init__(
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
    self.sugar = int(sugar)
    self.spice = int(spice)
    self.metabolism_sugar = int(metabolism_sugar)
    self.metabolism_spice = int(metabolism_spice)
    self.vision = int(vision)
    self.prices = []
    self.trade_partners = []
    m_total = self.metabolism_sugar + self.metabolism_spice
    self._exp_sugar = self.metabolism_sugar / m_total if m_total else 0.0
    self._exp_spice = self.metabolism_spice / m_total if m_total else 0.0""",
                },
                {
                    "path": "benchmarks/mesa_abm/model.py",
                    "symbol": "Trader.calculate_welfare",
                    "replacement": """def calculate_welfare(self, sugar, spice):
    return (float(sugar) ** self._exp_sugar) * (float(spice) ** self._exp_spice)""",
                },
                {
                    "path": "benchmarks/mesa_abm/model.py",
                    "symbol": "Trader.move",
                    "replacement": """def move(self):
    model = self.model
    cache = getattr(model, "_nb_cache_inc", None)
    if cache is None:
        cache = {}
        model._nb_cache_inc = cache
    cur_cell = self.cell
    key = (cur_cell.coordinate, self.vision)
    nb_cells = cache.get(key)
    if nb_cells is None:
        nb_cells = tuple(
            (c, c.coordinate[0], c.coordinate[1])
            for c in cur_cell.get_neighborhood(self.vision, include_center=True)
        )
        cache[key] = nb_cells

    sugar_grid = model._sugar_py
    spice_grid = model._spice_py
    my_sugar = float(self.sugar)
    my_spice = float(self.spice)
    exp_su = self._exp_sugar
    exp_sp = self._exp_spice

    neighboring_cells = []
    welfares = []
    max_welfare = -1.0
    for cell, cx, cy in nb_cells:
        if not cell._agents:
            w = ((my_sugar + sugar_grid[cx][cy]) ** exp_su) * ((my_spice + spice_grid[cx][cy]) ** exp_sp)
            neighboring_cells.append((cell, cx, cy))
            welfares.append(w)
            if w > max_welfare:
                max_welfare = w

    isclose = math.isclose
    x1, y1 = cur_cell.coordinate
    sqrt = math.sqrt
    cand_dists = []
    min_dist = float("inf")
    for (cell, cx, cy), w in zip(neighboring_cells, welfares):
        if isclose(w, max_welfare):
            dx = x1 - cx
            dy = y1 - cy
            d = sqrt(dx * dx + dy * dy)
            cand_dists.append((cell, d))
            if d < min_dist:
                min_dist = d

    final_candidates = [
        cell for cell, d in cand_dists if isclose(d, min_dist, rel_tol=1e-02)
    ]
    self.cell = self.random.choice(final_candidates)""",
                },
                {
                    "path": "benchmarks/mesa_abm/model.py",
                    "symbol": "Trader.eat",
                    "replacement": """def eat(self):
    cx, cy = self.cell.coordinate
    s_val = self.model._sugar_py[cx][cy]
    p_val = self.model._spice_py[cx][cy]
    self.sugar += s_val
    self.model._sugar_py[cx][cy] = 0.0
    self.model.grid.sugar.data[cx, cy] = 0.0
    self.sugar -= self.metabolism_sugar

    self.spice += p_val
    self.model._spice_py[cx][cy] = 0.0
    self.model.grid.spice.data[cx, cy] = 0.0
    self.spice -= self.metabolism_spice""",
                },
                {
                    "path": "benchmarks/mesa_abm/model.py",
                    "symbol": "Trader.trade_with_neighbors",
                    "replacement": """def trade_with_neighbors(self):
    model = self.model
    cache = getattr(model, "_nb_cache_exc", None)
    if cache is None:
        cache = {}
        model._nb_cache_exc = cache
    key = (self.cell.coordinate, self.vision)
    nb_cells = cache.get(key)
    if nb_cells is None:
        nb_cells = tuple(self.cell.get_neighborhood(radius=self.vision))
        cache[key] = nb_cells
    for cell in nb_cells:
        agents = cell._agents
        if agents:
            for a in list(agents):
                self.trade(a)
    return""",
                },
                {
                    "path": "benchmarks/mesa_abm/model.py",
                    "symbol": "Trader.trade",
                    "replacement": """def trade(self, other):
    isclose = math.isclose
    sqrt = math.sqrt
    m_su_s = self.metabolism_sugar
    m_sp_s = self.metabolism_spice
    m_su_o = other.metabolism_sugar
    m_sp_o = other.metabolism_spice
    exp_su_s = self._exp_sugar
    exp_sp_s = self._exp_spice
    exp_su_o = other._exp_sugar
    exp_sp_o = other._exp_spice
    prices = self.prices
    partners = self.trade_partners
    other_id = other.unique_id

    while True:
        s_su = self.sugar
        s_sp = self.spice
        o_su = other.sugar
        o_sp = other.spice
        if s_su <= 0 or s_sp <= 0 or o_su <= 0 or o_sp <= 0:
            raise AssertionError

        mrs_self = (s_sp / m_sp_s) / (s_su / m_su_s)
        mrs_other = (o_sp / m_sp_o) / (o_su / m_su_o)
        if isclose(mrs_self, mrs_other):
            return

        welfare_self = (float(s_su) ** exp_su_s) * (float(s_sp) ** exp_sp_s)
        welfare_other = (float(o_su) ** exp_su_o) * (float(o_sp) ** exp_sp_o)
        price = sqrt(mrs_self * mrs_other)

        if price >= 1:
            sugar_ex = 1
            spice_ex = int(price)
        else:
            sugar_ex = int(1 / price)
            spice_ex = 1

        if mrs_self > mrs_other:
            ns_su = s_su + sugar_ex
            no_su = o_su - sugar_ex
            ns_sp = s_sp - spice_ex
            no_sp = o_sp + spice_ex
            if ns_su <= 0 or no_su <= 0 or ns_sp <= 0 or no_sp <= 0:
                return
            if not (
                welfare_self < (float(ns_su) ** exp_su_s) * (float(ns_sp) ** exp_sp_s)
                and welfare_other < (float(no_su) ** exp_su_o) * (float(no_sp) ** exp_sp_o)
            ):
                return
            if not ((ns_sp / m_sp_s) / (ns_su / m_su_s) > (no_sp / m_sp_o) / (no_su / m_su_o)):
                return
            self.sugar = ns_su
            other.sugar = no_su
            self.spice = ns_sp
            other.spice = no_sp
        else:
            no_su = o_su + sugar_ex
            ns_su = s_su - sugar_ex
            no_sp = o_sp - spice_ex
            ns_sp = s_sp + spice_ex
            if no_su <= 0 or ns_su <= 0 or no_sp <= 0 or ns_sp <= 0:
                return
            if not (
                welfare_other < (float(no_su) ** exp_su_o) * (float(no_sp) ** exp_sp_o)
                and welfare_self < (float(ns_su) ** exp_su_s) * (float(ns_sp) ** exp_sp_s)
            ):
                return
            if not ((no_sp / m_sp_o) / (no_su / m_su_o) > (ns_sp / m_sp_s) / (ns_su / m_su_s)):
                return
            other.sugar = no_su
            self.sugar = ns_su
            other.spice = no_sp
            self.spice = ns_sp

        prices.append(price)
        partners.append(other_id)""",
                },
                {
                    "path": "benchmarks/mesa_abm/model.py",
                    "symbol": "SugarscapeG1mt.step",
                    "replacement": """def step(self):
    self.grid.sugar.data = np.minimum(
        self.grid.sugar.data + 1, self.sugar_distribution
    )
    self.grid.spice.data = np.minimum(
        self.grid.spice.data + 1, self.spice_distribution
    )
    # Sync native Python float 2D lists once per step to eliminate NumPy scalar boxing in scalar loops
    self._sugar_py = self.grid.sugar.data.tolist()
    self._spice_py = self.grid.spice.data.tolist()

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
    self.datacollector._agent_records[self.steps] = agent_trades""",
                },
            ],
        },
    )
    assert v_resp.status_code == 200
    v_data = v_resp.json()
    assert v_data["passed"] is True, v_data
    assert v_data["rng_matched"] is True
    assert v_data["checked_steps"] == 50

    b_resp = CLIENT.post(
        "/benchmark",
        headers={**HEADERS, "Content-Type": "application/json"},
        content=json.dumps({**v_data, "seeds": [42, 43], "repeats": 2}),
    )
    assert b_resp.status_code == 200
    b_data = b_resp.json()
    assert b_data["ok"] is True
    assert b_data["should_accept"] is True, b_data
    assert b_data["speedup_sim"] > 1.25, b_data
    print("\n[OFFICIAL MESA SUGARSCAPE E2E]\n" + b_data["summary_markdown"])

    a_resp = CLIENT.post(
        "/accept",
        headers={**HEADERS, "Content-Type": "application/json"},
        content=b_resp.text,
    )
    assert a_resp.status_code == 200
    assert a_resp.json()["accepted"] is True
