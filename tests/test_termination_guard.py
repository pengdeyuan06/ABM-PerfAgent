"""Tests for all 5 hard termination conditions + Dify OpenAPI 3.0.3 schema alignment."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from perfagent.server import API_KEY, app
from perfagent.session import OptimizationSession

HEADERS = {"X-API-Key": API_KEY}
CLIENT = TestClient(app)
REPO_ROOT = Path(__file__).resolve().parent.parent


def test_openapi_schema_matches_fastapi_routes() -> None:
    schema_path = REPO_ROOT / "dify" / "openapi_tools.json"
    spec = json.loads(schema_path.read_text(encoding="utf-8"))
    assert spec["openapi"] == "3.0.3"
    app_paths = {route.path for route in app.routes}
    expected_paths = {
        "/onboard",
        "/session/start",
        "/profile",
        "/read_source",
        "/lessons",
        "/apply_and_verify",
        "/benchmark",
        "/accept",
        "/rollback",
    }
    assert set(spec["paths"].keys()) == expected_paths
    assert expected_paths.issubset(app_paths)
    # Verify benchmark default repeats aligns with targets/*.yaml (3)
    bench_props = spec["paths"]["/benchmark"]["post"]["requestBody"]["content"]["application/json"]["schema"]["properties"]
    assert bench_props["repeats"]["default"] == 3


def test_stop_anti_cheat_immediately_terminates_session() -> None:
    s = CLIENT.post("/session/start", headers=HEADERS, json={"target": "pams"}).json()
    sid = s["session_id"]

    r1 = CLIENT.post(
        "/apply_and_verify",
        headers=HEADERS,
        json={
            "target": "pams",
            "session_id": sid,
            "hypothesis": "Attempt to tamper with vendor/pams",
            "symbol_edits": [
                {
                    "path": "vendor/pams/pams/order_book.py",
                    "symbol": "OrderBook._remove",
                    "replacement": "def _remove(self, order): pass",
                }
            ],
        },
    ).json()
    assert r1["anti_cheat_blocked"] is True
    assert r1["termination"]["should_stop"] is True
    assert r1["termination"]["stop_reason"] == "STOP_ANTI_CHEAT"

    # Any further mutation attempt MUST be hard-blocked by the backend circuit-breaker
    r2 = CLIENT.post(
        "/apply_and_verify",
        headers=HEADERS,
        json={
            "target": "pams",
            "session_id": sid,
            "hypothesis": "Retry after anti-cheat",
            "symbol_edits": [
                {
                    "path": "benchmarks/pams_abm/adapter.py",
                    "symbol": "AdaptiveMarket._execution",
                    "replacement": "def _execution(self): return []",
                }
            ],
        },
    ).json()
    assert r2["session_terminated"] is True
    assert r2["termination"]["stop_reason"] == "STOP_ANTI_CHEAT"
    (REPO_ROOT / "knowledge_base" / "03_dynamic_memory" / "lesson_pams-blocked.md").unlink(
        missing_ok=True
    )


def test_stop_consecutive_failures_blocks_third_attempt() -> None:
    s = CLIENT.post(
        "/session/start",
        headers=HEADERS,
        json={"target": "pams", "max_attempts": 4, "max_consecutive_failures": 2},
    ).json()
    sid = s["session_id"]

    # 2 consecutive bad symbol edits -> triggers STOP_CONSECUTIVE_FAILURES
    for attempt in range(2):
        res = CLIENT.post(
            "/apply_and_verify",
            headers=HEADERS,
            json={
                "target": "pams",
                "session_id": sid,
                "hypothesis": f"Bad symbol attempt {attempt + 1}",
                "symbol_edits": [
                    {
                        "path": "benchmarks/pams_abm/adapter.py",
                        "symbol": "NonExistentClass.missing_method",
                        "replacement": "def missing_method(self): pass",
                    }
                ],
            },
        ).json()
        assert res["passed"] is False

    assert res["termination"]["should_stop"] is True
    assert res["termination"]["stop_reason"] == "STOP_CONSECUTIVE_FAILURES"
    assert res["termination"]["consecutive_failures"] == 2

    # 3rd attempt must be hard-blocked even though max_attempts=4
    r3 = CLIENT.post(
        "/apply_and_verify",
        headers=HEADERS,
        json={
            "target": "pams",
            "session_id": sid,
            "hypothesis": "Should be hard-blocked",
            "symbol_edits": [
                {
                    "path": "benchmarks/pams_abm/adapter.py",
                    "symbol": "AdaptiveMarket._execution",
                    "replacement": "def _execution(self): return []",
                }
            ],
        },
    ).json()
    assert r3["session_terminated"] is True
    assert r3["termination"]["stop_reason"] == "STOP_CONSECUTIVE_FAILURES"


def test_stop_max_attempts_and_goal_achieved_and_amdahl_ceiling() -> None:
    # 1. STOP_MAX_ATTEMPTS
    s_max = OptimizationSession(session_id="s-max", target="pams", max_attempts=2, max_consecutive_failures=5)
    t1 = s_max.record_verify(passed=False, anti_cheat_blocked=False, candidate_id="c1")
    assert t1["should_stop"] is False
    t2 = s_max.record_verify(passed=False, anti_cheat_blocked=False, candidate_id="c2")
    assert t2["should_stop"] is True
    assert t2["stop_reason"] == "STOP_MAX_ATTEMPTS"
    allowed, _ = s_max.can_attempt_patch()
    assert allowed is False

    # 2. STOP_GOAL_ACHIEVED
    s_goal = OptimizationSession(session_id="s-goal", target="mesa", max_attempts=3, target_speedup=1.30)
    s_goal.record_verify(passed=True, anti_cheat_blocked=False, candidate_id="c1")
    s_goal.record_benchmark(should_accept=True, speedup_sim=1.45, candidate_id="c1")
    t_acc = s_goal.record_accept(speedup_sim=1.45, candidate_id="c1")
    assert t_acc["should_stop"] is True
    assert t_acc["stop_reason"] == "STOP_GOAL_ACHIEVED"
    assert s_goal.can_attempt_patch()[0] is False

    # 3. STOP_AMDAHL_CEILING
    s_amd = OptimizationSession(session_id="s-amd", target="pams", amdahl_min_ceiling=1.05)
    t_low = s_amd.check_amdahl_ceiling(
        {
            "abm_phase_breakdown": [
                {"phase": "environment_state", "amdahl_4x_ceiling": 1.02},
                {"phase": "agent_decision", "amdahl_4x_ceiling": 1.01},
            ]
        }
    )
    assert t_low["should_stop"] is True
    assert t_low["stop_reason"] == "STOP_AMDAHL_CEILING"
    assert s_amd.can_attempt_patch()[0] is False
