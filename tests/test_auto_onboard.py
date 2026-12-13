"""End-to-End Tests for Zero-Boilerplate ABM Auto-Onboarding (`perfagent.onboard` & `perfagent.auto_harness`).

Proves that ANY new Python ABM (both an unseen official Mesa 3.5.4 multi-file model
AND a pure-Python custom ABM script) can be onboarded with 0 lines of custom runner/verifier
code, verified for determinism, caught on 1-ULP/behavioral butterfly effects, and sped up!
"""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from perfagent.schema import get_repo_root
from perfagent.server import app

CLIENT = TestClient(app)
HEADERS = {"X-API-Key": "perfagent-dev-key"}


def test_zero_boilerplate_onboard_unseen_official_mesa_wolf_sheep_full_loop() -> None:
    """Onboard unseen official Mesa WolfSheep into an isolated temp target, verify, catch bug, and optimize."""
    repo_root = get_repo_root()
    target_name = "tmp_wolf_sheep_e2e"
    pkg_rel = f"benchmarks/onboarded_{target_name}"
    try:
        resp = CLIENT.post(
            "/onboard",
            headers=HEADERS,
            json={
                "source": "mesa.examples.advanced.wolf_sheep",
                "target_name": target_name,
                "steps": 80,
                "seeds": [42, 43],
                "repeats": 2,
                "init_kwargs": {
                    "width": 30,
                    "height": 30,
                    "initial_sheep": 350,
                    "initial_wolves": 35,
                    "sheep_reproduce": 0.06,
                    "wolf_reproduce": 0.03,
                    "grass_regrowth_time": 10,
                },
                "verify_repeatability": True,
                "overwrite": True,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["ok"] is True, data
        assert data["ready_for_optimization"] is True
        assert data["custom_harness_lines_written"] == 0
        assert data["repeatability_check"]["passed"] is True
        assert data["repeatability_check"]["checked_steps"] == 80
        assert "Sheep" in data["agent_classes"] and "Wolf" in data["agent_classes"]
        assert f"{pkg_rel}/agents.py" in data["editable_paths"]
        assert f"{pkg_rel}/model.py" in data["editable_paths"]

        # Profile immediately via standard /profile endpoint (zero server restart needed!)
        p_resp = CLIENT.post("/profile", headers=HEADERS, json={"target": target_name})
        assert p_resp.status_code == 200
        p_data = p_resp.json()
        assert p_data["ok"] is True
        assert f"{pkg_rel}/agents.py" in p_data["editable_sources"]
        assert f"{pkg_rel}/model.py" in p_data["editable_sources"]
        assert p_data["editable_amdahl_inf_ceiling"] >= 1.5

        # 1. Universal auto-verifier MUST catch subtle butterfly-effect bug in Wolf.feed
        bug_resp = CLIENT.post(
            "/apply_and_verify",
            headers=HEADERS,
            json={
                "target": target_name,
                "hypothesis": "Inject tiny 1e-12 energy perturbation in Wolf.feed to test universal hex-float gate",
                "symbol_edits": [
                    {
                        "path": f"{pkg_rel}/agents.py",
                        "symbol": "Wolf.feed",
                        "replacement": """def feed(self):
    sheep = [obj for obj in self.cell.agents if isinstance(obj, Sheep)]
    if sheep:
        sheep_to_eat = self.random.choice(sheep)
        self.energy += self.energy_from_food + 1e-12
        sheep_to_eat.remove()""",
                    }
                ],
            },
        )
        assert bug_resp.status_code == 200
        bug_data = bug_resp.json()
        assert bug_data["passed"] is False, "Universal verifier failed to catch 1e-12 drift!"
        assert bug_data["first_divergence_step"] is not None
        assert bug_data["divergence_channel"] == "agents_state"
        assert "ulp_distance=" in (bug_data["divergence_detail"] or "")
        CLIENT.post(
            "/rollback",
            headers=HEADERS,
            json={
                "target": target_name,
                "candidate_id": bug_data["candidate_id"],
                "decision": "REJECT_DETERMINISM",
                "root_cause": bug_data["divergence_detail"],
            },
        )

        # 2. Real bit-exact optimization on Wolf.move + Sheep.move + Wolf.feed + Sheep.feed
        opt_resp = CLIENT.post(
            "/apply_and_verify",
            headers=HEADERS,
            json={
                "target": target_name,
                "hypothesis": "Eliminate CellCollection.select lambda & cell.agents wrapper allocations in Wolf/Sheep move & feed while preserving exact traversal and PRNG draw order",
                "symbol_edits": [
                    {
                        "path": f"{pkg_rel}/agents.py",
                        "symbol": "Sheep.feed",
                        "replacement": """def feed(self):
    for obj in self.cell._agents:
        if type(obj) is GrassPatch:
            if obj.fully_grown:
                self.energy += self.energy_from_food
                obj.get_eaten()
            return""",
                    },
                    {
                        "path": f"{pkg_rel}/agents.py",
                        "symbol": "Sheep.move",
                        "replacement": """def move(self):
    cache = getattr(self.model, "_nbr_cache", None)
    if cache is None:
        cache = {}
        self.model._nbr_cache = cache
    origin = self.cell
    nbrs = cache.get(origin)
    if nbrs is None:
        nbrs = tuple(origin.neighborhood.cells)
        cache[origin] = nbrs
    cells_without_wolves = []
    cells_with_grass = []
    for cell in nbrs:
        has_wolf = False
        has_grass = False
        for obj in cell._agents:
            t = type(obj)
            if t is Wolf:
                has_wolf = True
                break
            if t is GrassPatch and obj.fully_grown:
                has_grass = True
        if not has_wolf:
            cells_without_wolves.append(cell)
            if has_grass:
                cells_with_grass.append(cell)
    if not cells_without_wolves:
        return
    self.cell = self.random.choice(cells_with_grass or cells_without_wolves)""",
                    },
                    {
                        "path": f"{pkg_rel}/agents.py",
                        "symbol": "Wolf.feed",
                        "replacement": """def feed(self):
    sheep = [obj for obj in self.cell._agents if type(obj) is Sheep]
    if sheep:
        sheep_to_eat = self.random.choice(sheep)
        self.energy += self.energy_from_food
        sheep_to_eat.remove()""",
                    },
                    {
                        "path": f"{pkg_rel}/agents.py",
                        "symbol": "Wolf.move",
                        "replacement": """def move(self):
    cache = getattr(self.model, "_nbr_cache", None)
    if cache is None:
        cache = {}
        self.model._nbr_cache = cache
    origin = self.cell
    nbrs = cache.get(origin)
    if nbrs is None:
        nbrs = tuple(origin.neighborhood.cells)
        cache[origin] = nbrs
    cells_with_sheep = []
    for cell in nbrs:
        for obj in cell._agents:
            if type(obj) is Sheep:
                cells_with_sheep.append(cell)
                break
    target_cells = cells_with_sheep if cells_with_sheep else nbrs
    self.cell = self.random.choice(target_cells)""",
                    },
                ],
            },
        )
        assert opt_resp.status_code == 200
        opt_data = opt_resp.json()
        assert opt_data["passed"] is True, opt_data
        assert opt_data["checked_steps"] == 80
        assert opt_data["rng_matched"] is True

        # 3. Paired benchmark via universal auto_harness
        b_resp = CLIENT.post(
            "/benchmark",
            headers=HEADERS,
            json={"target": target_name, "candidate_id": opt_data["candidate_id"], "seeds": [42, 43], "repeats": 2},
        )
        assert b_resp.status_code == 200
        b_data = b_resp.json()
        assert b_data["ok"] is True
        assert b_data["should_accept"] is True, b_data
        assert b_data["speedup_sim"] > 1.08, b_data
        print("\n[AUTO-ONBOARDED WOLF-SHEEP E2E]\n" + b_data["summary_markdown"])

        # Clean up candidate sandbox via /accept (keep baseline clean)
        a_resp = CLIENT.post(
            "/accept",
            headers=HEADERS,
            json={
                "target": target_name,
                "candidate_id": opt_data["candidate_id"],
                "hypothesis": "Auto-onboarded WolfSheep optimization",
                "promote_to_workspace": False,
            },
        )
        assert a_resp.status_code == 200
        assert a_resp.json()["accepted"] is True
        assert a_resp.json()["ledger_record"]["patch_artifact_path"] is not None
    finally:
        shutil.rmtree(repo_root / pkg_rel, ignore_errors=True)
        (repo_root / f"targets/{target_name}.yaml").unlink(missing_ok=True)
        (repo_root / f"knowledge_base/02_repo_code_chunks/{target_name}_code_chunks.md").unlink(
            missing_ok=True
        )


def test_zero_boilerplate_onboard_standalone_custom_python_abm(tmp_path: Path) -> None:
    """Onboard a brand-new standalone pure-Python ABM .py file (zero Mesa, zero PAMS)."""
    custom_script = tmp_path / "toy_market_sim.py"
    custom_script.write_text(
        '''"""Minimal standalone pure-Python ABM (no Mesa, no PAMS)."""
import random


class SimpleTrader:
    def __init__(self, unique_id: int, cash: float):
        self.unique_id = unique_id
        self.cash = cash


class ToyMarketSim:
    def __init__(self, seed: int = 42, n_agents: int = 40):
        self.random = random.Random(seed)
        self.agents = [SimpleTrader(i, 100.0 + i) for i in range(n_agents)]
        self.price = 10.0
        self.steps_done = 0

    def step(self) -> None:
        total = 0.0
        for a in self.agents:
            delta = self.random.uniform(-1.0, 1.0)
            a.cash += delta
            total += a.cash
        self.price = total / len(self.agents)
        self.steps_done += 1
''',
        encoding="utf-8",
    )

    repo_root = get_repo_root()
    target_name = "tmp_custom_py_abm"
    try:
        resp = CLIENT.post(
            "/onboard",
            headers=HEADERS,
            json={
                "source": str(custom_script),
                "target_name": target_name,
                "steps": 25,
                "seeds": [42],
                "repeats": 1,
                "verify_repeatability": True,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["ok"] is True, data
        assert data["framework"] == "Custom Python ABM (Auto-Onboarded)"
        assert data["repeatability_check"]["passed"] is True
        assert data["repeatability_check"]["checked_steps"] == 25
    finally:
        # Clean temporary test artifacts from repo
        shutil.rmtree(repo_root / f"benchmarks/onboarded_{target_name}", ignore_errors=True)
        (repo_root / f"targets/{target_name}.yaml").unlink(missing_ok=True)
        (repo_root / f"knowledge_base/02_repo_code_chunks/{target_name}_code_chunks.md").unlink(
            missing_ok=True
        )
