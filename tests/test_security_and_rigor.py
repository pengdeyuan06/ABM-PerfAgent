"""Comprehensive Regression Tests for Security, FSM, Determinism, Statistics, Profiler & Zero-Leak RAG."""

from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from fastapi.testclient import TestClient

from perfagent.auto_harness import compare_traces, universal_snapshot
from perfagent.benchmark import _compute_paired_ci
from perfagent.profiler import _classify_abm_phase
from perfagent.sandbox import (
    AntiCheatViolationError,
    _apply_symbol_edit,
    _normalize_rel,
    audit_candidate_ast,
    validate_edit_paths,
)
from perfagent.schema import ABMTarget, VerifyConfig, WorkloadConfig, get_repo_root, load_target
from perfagent.server import API_KEY, app
from perfagent.session import OptimizationSession

CLIENT = TestClient(app)
HEADERS = {"X-API-Key": API_KEY}
REPO_ROOT = get_repo_root()


def test_load_target_blocks_path_traversal() -> None:
    for bad in ("../../etc/passwd", "../README", "pams/../../evil", "a\\b"):
        with pytest.raises(ValueError):
            load_target(bad)
        resp = CLIENT.post("/profile", headers=HEADERS, json={"target": bad})
        assert resp.status_code == 400


def test_sandbox_blocks_windows_drive_and_case_bypass() -> None:
    for illegal in ("C:/Windows/win.ini", "D:\\evil.py", "/etc/passwd", "../escape.py", "a\x00b"):
        with pytest.raises(AntiCheatViolationError):
            _normalize_rel(illegal)

    cfg = ABMTarget(
        name="dummy",
        framework="Custom",
        domain="test",
        description="test",
        editable_paths=["benchmarks/foo"],
        protected_paths=["benchmarks/foo/verifier.py"],
        workload=WorkloadConfig(profile_cmd=["python"], bench_cmd=["python"]),
        verify=VerifyConfig(cmd=["python"]),
    )
    # Must block case-variant protected path on case-insensitive filesystems (and exact match everywhere)
    with pytest.raises(AntiCheatViolationError):
        validate_edit_paths(cfg, ["benchmarks/foo/verifier.py"])

    # Empty editable_paths must fail-closed
    empty_cfg = cfg.model_copy(update={"editable_paths": []})
    with pytest.raises(AntiCheatViolationError):
        validate_edit_paths(empty_cfg, ["benchmarks/foo/model.py"])


def test_sandbox_ast_security_blocks_forbidden_imports_and_preserves_decorators() -> None:
    orig = '''class Demo:
    @property
    def score(self):
        return 1
'''
    # 1. Decorator preserved even when replacement omits @property
    updated = _apply_symbol_edit(orig, "Demo.score", "def score(self):\n    return 2")
    assert "@property" in updated
    assert "return 2" in updated

    # 2. add_import and add_method actions
    with_imp = _apply_symbol_edit(updated, "", "import math", action="add_import")
    assert "import math" in with_imp
    with_meth = _apply_symbol_edit(
        with_imp, "Demo", "def helper(self):\n    return math.sqrt(4)", action="add_method"
    )
    assert "def helper(self):" in with_meth

    # 3. Newly introduced dangerous imports/calls are hard-blocked
    for malicious in (
        "import os\ndef f(): os._exit(0)\n",
        "import subprocess\ndef f(): pass\n",
        "def f(): return eval('1+1')\n",
        "def f(): return open('secret.txt')\n",
    ):
        with pytest.raises(AntiCheatViolationError):
            audit_candidate_ast("benchmarks/demo.py", orig, malicious)


def test_fsm_enforces_strict_session_and_server_single_source_of_truth() -> None:
    # Unknown session_id must return 404 (cannot bypass guards!)
    assert (
        CLIENT.post(
            "/profile",
            headers=HEADERS,
            json={"target": "pams", "session_id": "sess-nonexistent"},
        ).status_code
        == 404
    )

    s = CLIENT.post("/session/start", headers=HEADERS, json={"target": "pams"}).json()
    sid = s["session_id"]
    assert "recent_lessons" in s

    # Wrong target on session returns 400
    assert (
        CLIENT.post(
            "/profile",
            headers=HEADERS,
            json={"target": "mesa", "session_id": sid},
        ).status_code
        == 400
    )

    # Cannot benchmark or accept an unverified candidate
    assert (
        CLIENT.post(
            "/benchmark",
            headers=HEADERS,
            json={"target": "pams", "candidate_id": "pams-fake1234", "session_id": sid},
        ).status_code
        == 400
    )
    assert (
        CLIENT.post(
            "/accept",
            headers=HEADERS,
            json={
                "target": "pams",
                "candidate_id": "pams-fake1234",
                "session_id": sid,
                "speedup_sim": 99.0,
            },
        ).status_code
        == 400
    )

    # Rollback with empty candidate_id must NOT crash with HTTP 500
    rb = CLIENT.post(
        "/rollback",
        headers=HEADERS,
        json={
            "target": "pams",
            "candidate_id": "",
            "session_id": sid,
            "decision": "REJECT_ERROR",
            "root_cause": "empty candidate smoke test",
        },
    )
    assert rb.status_code == 200
    assert rb.json()["rolled_back"] is True

    # check_amdahl_ceiling must NOT overwrite STOP_ANTI_CHEAT
    sess_obj = OptimizationSession(session_id="s-ac", target="pams")
    sess_obj.record_verify(passed=False, anti_cheat_blocked=True, candidate_id="c-bad")
    assert sess_obj.stop_reason == "STOP_ANTI_CHEAT"
    term = sess_obj.check_amdahl_ceiling({"editable_amdahl_4x_ceiling": 1.00})
    assert term["stop_reason"] == "STOP_ANTI_CHEAT"


def test_onboard_default_no_overwrite_and_blocks_outside_roots() -> None:
    # Existing target without overwrite=True must return 409 Conflict
    r_conflict = CLIENT.post(
        "/onboard",
        headers=HEADERS,
        json={
            "source": "mesa.examples.advanced.wolf_sheep",
            "target_name": "wolf_sheep",
            "steps": 10,
            "overwrite": False,
        },
    )
    assert r_conflict.status_code == 409

    # Path outside repo_root and temp dir must be denied (403)
    outside = Path.home()
    r_denied = CLIENT.post(
        "/onboard",
        headers=HEADERS,
        json={
            "source": str(outside),
            "target_name": "tmp_forbidden_home",
            "steps": 10,
        },
    )
    assert r_denied.status_code == 403


def test_auto_harness_catches_slots_and_datacollector_agent_records() -> None:
    class SlottedAgent:
        __slots__ = ("unique_id", "energy")

        def __init__(self, uid: int, energy: float):
            self.unique_id = uid
            self.energy = energy

    def _make_model(energy_val: float, agent_rec_val: int):
        dc = SimpleNamespace(
            model_vars={"Total": [10]},
            _agent_records={1: [(1, 0, agent_rec_val)]},
        )
        return SimpleNamespace(
            running=True,
            agents=[SlottedAgent(0, energy_val)],
            datacollector=dc,
        )

    # 1. Catch 1-ULP / tiny float drift in __slots__ agent attribute!
    snap_ref = universal_snapshot(_make_model(10.0, 1))
    snap_slot_bug = universal_snapshot(_make_model(math.nextafter(10.0, 11.0), 1))
    res_slot = compare_traces([snap_ref], [snap_slot_bug], entry_spec="test:SlottedModel")
    assert res_slot["passed"] is False
    assert res_slot["divergence_channel"] == "agents_state"
    assert "ulp_distance=1" in res_slot["divergence_detail"]

    # 2. Catch DataCollector._agent_records drift even when model_vars matches!
    snap_dc_bug = universal_snapshot(_make_model(10.0, 2))
    res_dc = compare_traces([snap_ref], [snap_dc_bug], entry_spec="test:SlottedModel")
    assert res_dc["passed"] is False
    assert res_dc["divergence_channel"] == "datacollector_last_row"


def test_profiler_exact_phase_classification_prevents_substring_collisions() -> None:
    rules = {
        "environment_state": ["discrete_space/cell.py"],
        "agent_decision": ["move", "feed", "agents.py"],
        "scheduler_rng": ["model.py:step", "agentset.py"],
    }
    # 'move' must NOT match list.remove or agent.remove!
    assert _classify_abm_phase("<built-in>", "remove", rules) == "other"
    assert _classify_abm_phase("mesa/agent.py", "remove", rules) == "other"
    # 'model.py:step' in scheduler_rng must NOT be shadowed by anything in agent_decision
    assert _classify_abm_phase("benchmarks/onboarded_wolf_sheep/model.py", "step", rules) == "scheduler_rng"
    # Exact match for 'move' still works
    assert _classify_abm_phase("benchmarks/onboarded_wolf_sheep/agents.py", "move", rules) == "agent_decision"


def test_benchmark_ci_rigor_small_and_large_samples() -> None:
    # n=1 seed: auto-accept disabled via single_seed_insufficient
    _, _, _, method_1, warn_1 = _compute_paired_ci([[math.log(1.5), math.log(1.55)]])
    assert method_1 == "single_seed_insufficient"
    assert warn_1 is not None

    # n=2 seeds x 2 repeats: exact paired Student-t 95% CI (NOT collapsed to [min, max])
    logs_2 = [[math.log(1.04), math.log(1.06)], [math.log(1.18), math.log(1.22)]]
    pt_2, lo_2, hi_2, method_2, warn_2 = _compute_paired_ci(logs_2)
    assert method_2 == "paired_student_t_95"
    assert warn_2 is not None
    assert lo_2 < 1.04  # Honest Student-t widens beyond naive [1.04, 1.22] range!
    assert hi_2 > 1.22

    # n=8 seeds x 3 repeats: Kalibera & Jones two-level hierarchical bootstrap (no low-seed warning)
    logs_8 = [[math.log(1.40 + 0.01 * i), math.log(1.42 + 0.01 * i), math.log(1.38 + 0.01 * i)] for i in range(8)]
    pt_8, lo_8, hi_8, method_8, warn_8 = _compute_paired_ci(logs_8)
    assert method_8 == "hierarchical_bootstrap_95"
    assert warn_8 is None
    assert 1.35 < lo_8 < pt_8 < hi_8 < 1.55


def test_real_time_layer3_lessons_and_read_source() -> None:
    # Write a rejected lesson via /rollback and immediately retrieve it via GET /lessons + /session/start
    rb = CLIENT.post(
        "/rollback",
        headers=HEADERS,
        json={
            "target": "mesa",
            "candidate_id": "mesa-testlesson1",
            "hypothesis": "Test 1-ULP lesson closure",
            "decision": "REJECT_DETERMINISM",
            "root_cause": "1-ULP IEEE-754 rounding drift in test",
        },
    )
    assert rb.status_code == 200
    lessons_resp = CLIENT.get("/lessons", headers=HEADERS, params={"target": "mesa", "limit": 5})
    assert lessons_resp.status_code == 200
    lessons = lessons_resp.json()["lessons"]
    assert any("1-ULP IEEE-754 rounding drift in test" in ls["root_cause"] for ls in lessons)

    s_resp = CLIENT.post("/session/start", headers=HEADERS, json={"target": "mesa"})
    assert s_resp.status_code == 200
    assert any("1-ULP" in ls["root_cause"] for ls in s_resp.json()["recent_lessons"])

    # Test read_source on editable file symbol AND read-only vendor file, plus path traversal denial
    rs_ok = CLIENT.post(
        "/read_source",
        headers=HEADERS,
        json={"target": "pams", "path": "benchmarks/pams_abm/adapter.py", "symbol": "AdaptiveOrderBook._remove"},
    )
    assert rs_ok.status_code == 200
    assert "def _remove" in rs_ok.json()["content"]

    rs_bad = CLIENT.post(
        "/read_source",
        headers=HEADERS,
        json={"target": "pams", "path": "../README.md"},
    )
    assert rs_bad.status_code == 400


def test_layer1_rag_zero_leak_audit() -> None:
    """Verify Layer-1 general performance docs contain ZERO target/framework-specific spoilers."""
    docs_dir = REPO_ROOT / "knowledge_base" / "01_general_perf_docs"
    forbidden_tokens = [
        "pams",
        "sugarscape",
        "schelling",
        "wolf_sheep",
        "wolfsheep",
        "_check_comparability",
        "property_layer",
        "propertylayer",
        "cellcollection",
        "agentset",
        "cell._agents",
        "final_candidates",
        "draw_pack_s",
        "rel_tol=1e-2",
        "epstein & axtell",
        "call <log@plt>",
        "obj.order_id",
        "coreorder",
    ]
    md_files = sorted(docs_dir.glob("*.md"))
    assert len(md_files) == 8
    for md in md_files:
        text = md.read_text(encoding="utf-8").lower()
        for tok in forbidden_tokens:
            assert tok not in text, f"Zero-leak audit failed: found {tok!r} in {md.name}"


def test_dify_workflow_yaml_parses_compact_fastapi_json() -> None:
    """Verify Dify Workflow DSL uses strict JSON parsing immune to compact FastAPI JSON."""
    wf_path = REPO_ROOT / "dify" / "abm_perfagent_workflow.yml"
    wf = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
    nodes = {n["id"]: n["data"] for n in wf["workflow"]["graph"]["nodes"]}

    # Ensure no if-else node uses brittle spaced-JSON substring checks
    for nid, data in nodes.items():
        if data.get("type") == "if-else":
            for case in data.get("cases", []):
                for cond in case.get("conditions", []):
                    val = str(cond.get("value", ""))
                    assert '"passed": true' not in val, f"Brittle compact-JSON bug in {nid}"
                    assert '"should_accept": true' not in val, f"Brittle compact-JSON bug in {nid}"

    # Execute embedded parser node against actual compact FastAPI JSON
    ns: dict = {}
    exec(nodes["node_code_parse_verify"]["code"], ns)
    compact_verify = json.dumps(
        {"passed": True, "candidate_id": "pams-12345678", "anti_cheat_blocked": False},
        separators=(",", ":"),
    )
    out = ns["main"](compact_verify, "pams", "sess-1", "test hyp")
    assert out["passed"] == "true"
    assert json.loads(out["bench_payload"])["candidate_id"] == "pams-12345678"
