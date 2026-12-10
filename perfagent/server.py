"""FastAPI Harness Server for Dify Workflow HTTP Request Nodes.

Run locally:
    .venv/Scripts/python.exe -m uvicorn perfagent.server:app --host 127.0.0.1 --port 8000
Expose to Dify Cloud during demo:
    cloudflared tunnel --url http://127.0.0.1:8000
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request

from .benchmark import run_paired_benchmark
from .ledger import append_ledger_record, read_ledger
from .onboard import onboard_abm
from .profiler import profile_target
from .sandbox import (
    AntiCheatViolationError,
    create_candidate,
    promote_candidate,
    remove_candidate,
)
from .schema import (
    AcceptRequest,
    ApplyAndVerifyRequest,
    BenchmarkRequest,
    OnboardRequest,
    ProfileRequest,
    RollbackRequest,
    StartSessionRequest,
    list_targets,
    load_target,
)
from .session import SessionManager
from .verifier import verify_candidate

API_KEY = os.environ.get("PERFAGENT_API_KEY", "perfagent-dev-key")

app = FastAPI(
    title="ABM-PerfAgent Deterministic Harness API",
    version="0.2.0",
    description=(
        "Deterministic profiling, butterfly-effect verification, seed-stratified "
        "paired benchmarking, and hard multi-turn termination guard for Dify Agent "
        "and Workflow modes optimizing Multi-Agent Simulations (PAMS & Mesa)."
    ),
)

# Keep lightweight in-memory diff/verify/benchmark maps and bounded session states
_ACTIVE_DIFFS: dict[str, str] = {}
_ACTIVE_SPEEDUPS: dict[str, float] = {}
_ACTIVE_VERIFY: dict[str, dict[str, Any]] = {}
_ACTIVE_BENCH: dict[str, dict[str, Any]] = {}
_SESSIONS = SessionManager()


def require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key header")


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "abm-perfagent-harness",
        "targets_available": [t["name"] for t in list_targets()],
    }


@app.get("/targets", dependencies=[Depends(require_api_key)])
def get_targets() -> dict[str, Any]:
    return {"targets": list_targets()}


@app.post("/onboard", dependencies=[Depends(require_api_key)])
def post_onboard(req: OnboardRequest) -> dict[str, Any]:
    """Zero-boilerplate AST auto-onboarding for any Python ABM repo/file/package."""
    try:
        return onboard_abm(
            source=req.source,
            target_name=req.target_name,
            steps=req.steps,
            seeds=req.seeds,
            repeats=req.repeats,
            init_kwargs=req.init_kwargs,
            entry_class=req.entry_class,
            scenario_class=req.scenario_class,
            verify_repeatability=req.verify_repeatability,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Onboarding failed: {exc}") from exc


@app.post("/session/start", dependencies=[Depends(require_api_key)])
def post_start_session(req: StartSessionRequest) -> dict[str, Any]:
    """Start a bounded autonomous optimization session with hard termination rules."""
    try:
        cfg = load_target(req.target)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    sess = _SESSIONS.start(
        target=cfg.name,
        max_attempts=req.max_attempts,
        max_consecutive_failures=req.max_consecutive_failures,
        target_speedup=req.target_speedup,
        amdahl_min_ceiling=req.amdahl_min_ceiling,
    )
    return {
        "session_id": sess.session_id,
        "target": cfg.name,
        "editable_paths": cfg.editable_paths,
        "protected_paths": cfg.protected_paths,
        "termination": sess.status_block("Session started. Call /profile first before editing code."),
    }


@app.get("/session/{session_id}", dependencies=[Depends(require_api_key)])
def get_session_status(session_id: str) -> dict[str, Any]:
    sess = _SESSIONS.get(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Unknown session_id: {session_id!r}")
    return {"termination": sess.status_block(), "history": sess.history}


@app.post("/profile", dependencies=[Depends(require_api_key)])
def post_profile(req: ProfileRequest) -> dict[str, Any]:
    try:
        cfg = load_target(req.target)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    res = profile_target(cfg, candidate_id=req.candidate_id, seed=req.seed, top_k=req.top_k)
    sess = _SESSIONS.get(req.session_id)
    if sess is not None and res.get("ok"):
        res["session_id"] = sess.session_id
        res["termination"] = sess.check_amdahl_ceiling(res)
    return res


def _extract_candidate_id(raw: str) -> str:
    """Allow Dify HTTP nodes to pass either a bare candidate_id or the raw JSON body of /apply_and_verify."""
    s = raw.strip()
    if s.startswith("{"):
        try:
            obj = json.loads(s)
            if isinstance(obj, dict) and obj.get("candidate_id"):
                return str(obj["candidate_id"])
        except json.JSONDecodeError:
            pass
    return s


def _strip_json_fences(raw_text: str) -> str:
    """Strip accidental ```json ... ``` markdown fences emitted by LLMs in Dify."""
    s = raw_text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, flags=re.DOTALL)
    if m:
        return m.group(1).strip()
    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end > start:
        return s[start : end + 1]
    return s


@app.post("/apply_and_verify", dependencies=[Depends(require_api_key)])
async def post_apply_and_verify(request: Request) -> dict[str, Any]:
    raw_body = (await request.body()).decode("utf-8", errors="replace")
    cleaned = _strip_json_fences(raw_body)
    try:
        req = ApplyAndVerifyRequest.model_validate_json(cleaned)
    except Exception as exc:
        return {
            "passed": False,
            "anti_cheat_blocked": False,
            "candidate_id": "",
            "modified_files": [],
            "diff": "",
            "first_divergence_step": None,
            "divergence_channel": "invalid_json",
            "divergence_detail": f"LLM output was not valid ApplyAndVerifyRequest JSON: {exc}",
            "summary": f"Invalid patch JSON from LLM: {exc}",
        }
    try:
        cfg = load_target(req.target)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    sess = _SESSIONS.get(req.session_id)
    if sess is not None:
        allowed, term = sess.can_attempt_patch()
        if not allowed:
            return {
                "target": cfg.name,
                "session_id": sess.session_id,
                "passed": False,
                "session_terminated": True,
                "anti_cheat_blocked": False,
                "candidate_id": "",
                "modified_files": [],
                "diff": "",
                "first_divergence_step": None,
                "divergence_channel": "session_terminated",
                "divergence_detail": term["instruction"],
                "termination": term,
                "summary": f"HARD STOP: {term['stop_reason']}",
            }

    try:
        ws = create_candidate(
            cfg,
            symbol_edits=req.symbol_edits,
            file_edits=req.file_edits,
            unified_diff=req.unified_diff,
        )
    except AntiCheatViolationError as exc:
        rec = append_ledger_record(
            target=cfg.name,
            candidate_id=f"{cfg.name}-blocked",
            hypothesis=req.hypothesis,
            decision="REJECT_ANTI_CHEAT",
            root_cause=str(exc),
        )
        term = (
            sess.record_verify(passed=False, anti_cheat_blocked=True, candidate_id=rec["candidate_id"])
            if sess is not None
            else None
        )
        return {
            "target": cfg.name,
            "session_id": req.session_id,
            "passed": False,
            "anti_cheat_blocked": True,
            "candidate_id": rec["candidate_id"],
            "modified_files": [],
            "diff": "",
            "first_divergence_step": None,
            "divergence_channel": "anti_cheat",
            "divergence_detail": str(exc),
            "termination": term,
            "summary": str(exc),
        }
    except (ValueError, FileNotFoundError, SyntaxError) as exc:
        term = (
            sess.record_verify(passed=False, anti_cheat_blocked=False, candidate_id="patch-error")
            if sess is not None
            else None
        )
        return {
            "target": cfg.name,
            "session_id": req.session_id,
            "passed": False,
            "anti_cheat_blocked": False,
            "candidate_id": "",
            "modified_files": [],
            "diff": "",
            "first_divergence_step": None,
            "divergence_channel": "patch_apply_error",
            "divergence_detail": str(exc),
            "termination": term,
            "summary": f"Patch could not be applied cleanly: {exc}",
        }

    _ACTIVE_DIFFS[ws.candidate_id] = ws.unified_diff
    verify_res = verify_candidate(cfg, candidate_id=ws.candidate_id, seed=req.seed)
    _ACTIVE_VERIFY[ws.candidate_id] = verify_res
    term = (
        sess.record_verify(passed=verify_res["passed"], anti_cheat_blocked=False, candidate_id=ws.candidate_id)
        if sess is not None
        else None
    )
    return {
        "target": cfg.name,
        "session_id": req.session_id,
        "passed": verify_res["passed"],
        "anti_cheat_blocked": False,
        "candidate_id": ws.candidate_id,
        "modified_files": ws.modified_files,
        "diff": ws.unified_diff,
        "checked_steps": verify_res.get("checked_steps", 0),
        "rng_matched": verify_res.get("rng_matched", False),
        "first_divergence_step": verify_res.get("first_divergence_step"),
        "divergence_channel": verify_res.get("divergence_channel"),
        "divergence_detail": verify_res.get("divergence_detail"),
        "verify_result": verify_res,
        "termination": term,
        "summary": verify_res.get("summary", ""),
    }


@app.post("/benchmark", dependencies=[Depends(require_api_key)])
async def post_benchmark(request: Request) -> dict[str, Any]:
    raw_body = (await request.body()).decode("utf-8", errors="replace")
    cleaned = _strip_json_fences(raw_body)
    try:
        req = BenchmarkRequest.model_validate_json(cleaned)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid BenchmarkRequest JSON: {exc}") from exc
    cand_id = _extract_candidate_id(req.candidate_id)
    try:
        cfg = load_target(req.target)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        res = run_paired_benchmark(
            cfg,
            candidate_id=cand_id,
            seeds=req.seeds,
            repeats=req.repeats,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        return {
            "ok": False,
            "target": cfg.name,
            "candidate_id": cand_id,
            "session_id": req.session_id,
            "verdict": "BENCHMARK_ERROR",
            "should_accept": False,
            "error": str(exc),
            "summary_markdown": f"Benchmark execution failed: {exc}",
        }

    _ACTIVE_SPEEDUPS[cand_id] = float(res.get("speedup_sim", 1.0))
    _ACTIVE_BENCH[cand_id] = res
    res["session_id"] = req.session_id
    sess = _SESSIONS.get(req.session_id)
    if sess is not None:
        res["termination"] = sess.record_benchmark(
            should_accept=bool(res.get("should_accept", False)),
            speedup_sim=float(res.get("speedup_sim", 1.0)),
            candidate_id=cand_id,
        )
    return res


@app.post("/rollback", dependencies=[Depends(require_api_key)])
async def post_rollback(request: Request) -> dict[str, Any]:
    raw_body = (await request.body()).decode("utf-8", errors="replace")
    cleaned = _strip_json_fences(raw_body)
    try:
        raw_obj = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid RollbackRequest JSON: {exc}") from exc

    # Tolerate chained raw output from /apply_and_verify or /benchmark directly in Dify!
    if "decision" not in raw_obj:
        if raw_obj.get("anti_cheat_blocked"):
            raw_obj["decision"] = "REJECT_ANTI_CHEAT"
        elif raw_obj.get("passed") is False:
            raw_obj["decision"] = "REJECT_DETERMINISM"
        elif raw_obj.get("verdict") == "PERFORMANCE_REGRESSION":
            raw_obj["decision"] = "REJECT_REGRESSION"
        else:
            raw_obj["decision"] = "REJECT_NO_GAIN"
    if not raw_obj.get("root_cause"):
        raw_obj["root_cause"] = (
            raw_obj.get("divergence_detail")
            or raw_obj.get("summary")
            or raw_obj.get("summary_markdown")
            or "Rejected by ABM-PerfAgent gate."
        )
    req = RollbackRequest.model_validate(raw_obj)
    cand_id = _extract_candidate_id(req.candidate_id)
    diff = _ACTIVE_DIFFS.pop(cand_id, "")
    verify_res = req.verify_result or _ACTIVE_VERIFY.pop(cand_id, None)
    bench_res = req.benchmark_result or _ACTIVE_BENCH.pop(cand_id, None)
    removed = remove_candidate(cand_id)
    record = append_ledger_record(
        target=req.target,
        candidate_id=cand_id,
        hypothesis=req.hypothesis,
        decision=req.decision,
        root_cause=req.root_cause,
        diff=diff,
        verify_result=verify_res,
        benchmark_result=bench_res,
    )
    _ACTIVE_SPEEDUPS.pop(cand_id, None)
    sess = _SESSIONS.get(req.session_id)
    return {
        "rolled_back": True,
        "workspace_removed": removed,
        "session_id": req.session_id,
        "termination": sess.status_block() if sess is not None else None,
        "ledger_record": record,
    }


@app.post("/accept", dependencies=[Depends(require_api_key)])
async def post_accept(request: Request) -> dict[str, Any]:
    raw_body = (await request.body()).decode("utf-8", errors="replace")
    cleaned = _strip_json_fences(raw_body)
    try:
        req = AcceptRequest.model_validate_json(cleaned)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid AcceptRequest JSON: {exc}") from exc
    cand_id = _extract_candidate_id(req.candidate_id)
    try:
        cfg = load_target(req.target)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    diff = _ACTIVE_DIFFS.pop(cand_id, "")
    verify_res = req.verify_result or _ACTIVE_VERIFY.pop(cand_id, None)
    bench_res = req.benchmark_result or _ACTIVE_BENCH.pop(cand_id, None)
    recorded_speedup = req.speedup_sim or _ACTIVE_SPEEDUPS.pop(cand_id, None)
    promoted: list[str] = []
    if req.promote_to_workspace:
        promoted = promote_candidate(cfg, cand_id)
    remove_candidate(cand_id)

    record = append_ledger_record(
        target=cfg.name,
        candidate_id=cand_id,
        hypothesis=req.hypothesis,
        decision="ACCEPT",
        root_cause="Passed strict ABM determinism gate and seed-stratified paired benchmark.",
        diff=diff,
        verify_result=verify_res,
        benchmark_result=bench_res,
    )
    sess = _SESSIONS.get(req.session_id)
    term = (
        sess.record_accept(speedup_sim=recorded_speedup, candidate_id=cand_id)
        if sess is not None
        else None
    )
    return {
        "accepted": True,
        "promoted_files": promoted,
        "session_id": req.session_id,
        "termination": term,
        "note": (
            "Baseline files remain unmodified (promote_to_workspace=false). "
            "If you attempt another patch to reach a higher speedup, include ALL cumulative "
            "symbol_edits you want combined against the baseline."
            if not req.promote_to_workspace
            else "Promoted candidate files to workspace."
        ),
        "ledger_record": record,
    }


@app.get("/ledger", dependencies=[Depends(require_api_key)])
def get_ledger(target: str | None = None, limit: int = 20) -> dict[str, Any]:
    entries = read_ledger(limit=limit, target=target)
    return {"count": len(entries), "entries": entries}
