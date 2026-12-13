"""FastAPI Harness Server for Dify / MCP / Autonomous ABM-PerfAgent Orchestrators.

Run locally:
    .venv/Scripts/python.exe -m uvicorn perfagent.server:app --host 127.0.0.1 --port 8000
Expose to Dify Cloud during demo:
    cloudflared tunnel --url http://127.0.0.1:8000
"""

from __future__ import annotations

import ast
import asyncio
import hmac
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import ValidationError

from .benchmark import run_paired_benchmark
from .ledger import append_ledger_record, query_lessons, read_ledger
from .onboard import onboard_abm
from .profiler import profile_target
from .sandbox import (
    AntiCheatViolationError,
    cleanup_stale_worktrees,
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
    ReadSourceRequest,
    RollbackRequest,
    StartSessionRequest,
    get_repo_root,
    list_targets,
    load_target,
)
from .session import OptimizationSession, SessionManager
from .verifier import verify_candidate

logger = logging.getLogger("perfagent.server")

API_KEY = os.environ.get("PERFAGENT_API_KEY", "perfagent-dev-key")
STRICT_AUTH = os.environ.get("PERFAGENT_STRICT_AUTH", "0") == "1"

# Lightweight in-memory maps (protected via per-session locks in SessionManager)
_ACTIVE_DIFFS: dict[str, str] = {}
_ACTIVE_MODIFIED_FILES: dict[str, list[str]] = {}
_ACTIVE_SPEEDUPS: dict[str, float] = {}
_ACTIVE_VERIFY: dict[str, dict[str, Any]] = {}
_ACTIVE_BENCH: dict[str, dict[str, Any]] = {}
_CANDIDATE_TARGET: dict[str, str] = {}
_SESSIONS = SessionManager()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    cleaned = cleanup_stale_worktrees(max_age_s=1800.0)
    if cleaned:
        logger.info("Cleaned %d stale candidate worktrees at startup.", cleaned)
    yield


app = FastAPI(
    title="ABM-PerfAgent Deterministic Harness API",
    version="0.2.0",
    lifespan=_lifespan,
    description=(
        "Deterministic profiling, butterfly-effect verification, paired statistical "
        "benchmarking, real-time Layer-3 dynamic memory, and hard multi-turn termination "
        "guard for autonomous Multi-Agent Simulation (ABM) optimization."
    ),
)


def require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    if STRICT_AUTH and (not API_KEY or API_KEY == "perfagent-dev-key"):
        raise HTTPException(
            status_code=500,
            detail="PERFAGENT_STRICT_AUTH=1 requires a non-default PERFAGENT_API_KEY.",
        )
    if API_KEY:
        if not x_api_key or not hmac.compare_digest(x_api_key, API_KEY):
            raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key header")


def _load_target_or_http(target_name: str):
    try:
        return load_target(target_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _resolve_session_or_http(
    session_id: str | None,
    *,
    expected_target: str | None = None,
) -> OptimizationSession | None:
    if not session_id:
        return None
    sess = _SESSIONS.get(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Unknown session_id: {session_id!r}")
    if expected_target and sess.target != expected_target:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Session {session_id!r} belongs to target {sess.target!r}, "
                f"cannot be used on {expected_target!r}."
            ),
        )
    return sess


def _cleanup_session_candidates(sess: OptimizationSession) -> None:
    for cid in list(sess.owned_candidates):
        remove_candidate(cid)


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "abm-perfagent-harness",
        "version": app.version,
        "targets_available": [t["name"] for t in list_targets()],
    }


@app.get("/targets", dependencies=[Depends(require_api_key)])
def get_targets() -> dict[str, Any]:
    return {"targets": list_targets()}


@app.get("/lessons", dependencies=[Depends(require_api_key)])
def get_lessons(target: str | None = None, limit: int = 5) -> dict[str, Any]:
    """Query real-time Layer-3 dynamic failure memory cards (zero upload lag)."""
    lessons = query_lessons(target=target, limit=max(1, min(limit, 20)))
    return {"count": len(lessons), "target": target, "lessons": lessons}


@app.post("/read_source", dependencies=[Depends(require_api_key)])
def post_read_source(req: ReadSourceRequest) -> dict[str, Any]:
    """Read-only inspection of editable files or whitelisted read-only reference files (e.g. vendor/)."""
    cfg = _load_target_or_http(req.target)
    root = get_repo_root().resolve()
    raw_rel = req.path.replace("\\", "/").strip()
    if not raw_rel or raw_rel.startswith("/") or ":" in raw_rel or ".." in Path(raw_rel).parts:
        raise HTTPException(status_code=400, detail=f"Illegal source path: {req.path!r}")
    fpath = (root / raw_rel).resolve()
    if not fpath.is_relative_to(root) or not fpath.is_file():
        raise HTTPException(status_code=404, detail=f"Source file not found: {req.path!r}")
    # Only allow reading editable files or read-only reference code under benchmarks/ or vendor/
    allowed_prefixes = (*cfg.editable_paths, "benchmarks/", "vendor/")
    rel_posix = fpath.relative_to(root).as_posix()
    if not any(rel_posix == p.rstrip("/") or rel_posix.startswith(p.rstrip("/") + "/") for p in allowed_prefixes):
        raise HTTPException(
            status_code=403,
            detail=f"Read access denied for {rel_posix!r}; only editable files and reference packages are readable.",
        )
    if fpath.suffix.lower() not in (".py", ".json", ".yaml", ".yml", ".md", ".txt"):
        raise HTTPException(status_code=403, detail=f"Unsupported file extension for read_source: {fpath.suffix}")

    text = fpath.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    if req.symbol:
        tree = ast.parse(text)
        parts = [p.strip() for p in req.symbol.split(".") if p.strip()]
        node: ast.AST | None = None
        body = tree.body
        for idx, part in enumerate(parts):
            match = None
            for item in body:
                if isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == part:
                    match = item
                    break
            if match is None:
                node = None
                break
            if idx == len(parts) - 1:
                node = match
            elif isinstance(match, ast.ClassDef):
                body = match.body
            else:
                node = None
                break
        if node is None or not hasattr(node, "lineno") or not hasattr(node, "end_lineno"):
            raise HTTPException(status_code=404, detail=f"Symbol {req.symbol!r} not found in {rel_posix!r}")
        decorators = getattr(node, "decorator_list", [])
        s_line = min([node.lineno] + [d.lineno for d in decorators])
        e_line = int(node.end_lineno)
        snippet = "\n".join(lines[s_line - 1 : e_line])
        return {
            "path": rel_posix,
            "symbol": req.symbol,
            "start_line": s_line,
            "end_line": e_line,
            "total_lines": len(lines),
            "content": snippet,
        }

    s_line = max(1, req.start_line)
    e_line = min(len(lines), max(s_line, req.end_line))
    return {
        "path": rel_posix,
        "symbol": None,
        "start_line": s_line,
        "end_line": e_line,
        "total_lines": len(lines),
        "content": "\n".join(lines[s_line - 1 : e_line]),
    }


@app.post("/onboard", dependencies=[Depends(require_api_key)])
async def post_onboard(req: OnboardRequest) -> dict[str, Any]:
    """Zero-boilerplate AST auto-onboarding for any Python ABM repo/file/package."""
    try:
        return await asyncio.to_thread(
            onboard_abm,
            source=req.source,
            target_name=req.target_name,
            steps=req.steps,
            seeds=req.seeds,
            repeats=req.repeats,
            init_kwargs=req.init_kwargs,
            entry_class=req.entry_class,
            scenario_class=req.scenario_class,
            verify_repeatability=req.verify_repeatability,
            overwrite=req.overwrite,
        )
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Onboarding failed: {exc}") from exc


@app.post("/session/start", dependencies=[Depends(require_api_key)])
def post_start_session(req: StartSessionRequest) -> dict[str, Any]:
    """Start a bounded autonomous optimization session with hard termination rules & recent Layer-3 lessons."""
    cfg = _load_target_or_http(req.target)
    target_goal = req.target_speedup
    if cfg.target_speedup is not None and req.target_speedup == 1.25:
        target_goal = cfg.target_speedup
    sess = _SESSIONS.start(
        target=cfg.name,
        max_attempts=req.max_attempts,
        max_consecutive_failures=req.max_consecutive_failures,
        target_speedup=target_goal,
        amdahl_min_ceiling=req.amdahl_min_ceiling,
    )
    recent_lessons = query_lessons(target=cfg.name, limit=3)
    return {
        "session_id": sess.session_id,
        "target": cfg.name,
        "editable_paths": cfg.editable_paths,
        "protected_paths": cfg.protected_paths,
        "recent_lessons": [
            {"lesson_file": ls["lesson_file"], "root_cause": ls["root_cause"]}
            for ls in recent_lessons
        ],
        "termination": sess.status_block("Session started. Call /profile first before editing code."),
    }


@app.get("/session/{session_id}", dependencies=[Depends(require_api_key)])
def get_session_status(session_id: str) -> dict[str, Any]:
    sess = _resolve_session_or_http(session_id)
    assert sess is not None
    return {"termination": sess.status_block(), "history": sess.history}


@app.post("/profile", dependencies=[Depends(require_api_key)])
async def post_profile(req: ProfileRequest) -> dict[str, Any]:
    cfg = _load_target_or_http(req.target)
    sess = _resolve_session_or_http(req.session_id, expected_target=cfg.name)
    if sess is not None and sess.stopped:
        return {
            "ok": False,
            "target": cfg.name,
            "session_id": sess.session_id,
            "session_terminated": True,
            "termination": sess.status_block(),
            "error": f"HARD STOP: {sess.stop_reason}",
        }
    res = await asyncio.to_thread(
        profile_target, cfg, candidate_id=req.candidate_id, seed=req.seed, top_k=req.top_k
    )
    if sess is not None and res.get("ok"):
        with _SESSIONS.get_lock(sess.session_id):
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


def _extract_loose_field(raw_text: str, field_name: str) -> str | None:
    m = re.search(rf'"{re.escape(field_name)}"\s*:\s*"([^"]+)"', raw_text)
    return m.group(1) if m else None


@app.post("/apply_and_verify", dependencies=[Depends(require_api_key)])
async def post_apply_and_verify(
    request: Request,
    x_session_id: str | None = Header(default=None, alias="X-Session-Id"),
) -> dict[str, Any]:
    raw_body = (await request.body()).decode("utf-8", errors="replace")
    cleaned = _strip_json_fences(raw_body)
    try:
        req = ApplyAndVerifyRequest.model_validate_json(cleaned)
    except Exception as exc:
        loose_sid = x_session_id or _extract_loose_field(cleaned, "session_id")
        loose_target = _extract_loose_field(cleaned, "target") or ""
        sess = _SESSIONS.get(loose_sid)
        term = None
        if sess is not None:
            with _SESSIONS.get_lock(sess.session_id):
                term = sess.record_error(candidate_id="invalid-json", reason=str(exc)[:300])
        return {
            "target": loose_target,
            "session_id": loose_sid,
            "passed": False,
            "anti_cheat_blocked": False,
            "candidate_id": "",
            "modified_files": [],
            "diff": "",
            "first_divergence_step": None,
            "divergence_channel": "invalid_json",
            "divergence_detail": f"LLM output was not valid ApplyAndVerifyRequest JSON: {exc}",
            "termination": term,
            "summary": f"Invalid patch JSON from LLM: {exc}",
        }

    cfg = _load_target_or_http(req.target)
    sess = _resolve_session_or_http(req.session_id, expected_target=cfg.name)

    if sess is not None:
        with _SESSIONS.get_lock(sess.session_id):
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
        ws = await asyncio.to_thread(
            create_candidate,
            cfg,
            symbol_edits=req.symbol_edits,
            file_edits=req.file_edits,
            unified_diff=req.unified_diff,
            base_candidate_id=req.base_candidate_id,
        )
    except AntiCheatViolationError as exc:
        rec = append_ledger_record(
            target=cfg.name,
            candidate_id=f"{cfg.name}-blocked",
            hypothesis=req.hypothesis,
            decision="REJECT_ANTI_CHEAT",
            root_cause=str(exc),
        )
        term = None
        if sess is not None:
            with _SESSIONS.get_lock(sess.session_id):
                term = sess.record_verify(
                    passed=False, anti_cheat_blocked=True, candidate_id=rec["candidate_id"]
                )
                _cleanup_session_candidates(sess)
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
        term = None
        if sess is not None:
            with _SESSIONS.get_lock(sess.session_id):
                term = sess.record_verify(
                    passed=False, anti_cheat_blocked=False, candidate_id="patch-error"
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
    _ACTIVE_MODIFIED_FILES[ws.candidate_id] = list(ws.modified_files)
    _CANDIDATE_TARGET[ws.candidate_id] = cfg.name

    verify_res = await asyncio.to_thread(
        verify_candidate,
        cfg,
        candidate_id=ws.candidate_id,
        seed=req.seed,
        modified_files=ws.modified_files,
        multi_seed=req.multi_seed,
    )
    _ACTIVE_VERIFY[ws.candidate_id] = verify_res
    runtime_anti_cheat = bool(verify_res.get("anti_cheat_blocked", False))

    term = None
    if sess is not None:
        with _SESSIONS.get_lock(sess.session_id):
            term = sess.record_verify(
                passed=verify_res["passed"],
                anti_cheat_blocked=runtime_anti_cheat,
                candidate_id=ws.candidate_id,
            )
            if runtime_anti_cheat:
                _cleanup_session_candidates(sess)
    return {
        "target": cfg.name,
        "session_id": req.session_id,
        "passed": verify_res["passed"],
        "anti_cheat_blocked": runtime_anti_cheat,
        "candidate_id": ws.candidate_id,
        "modified_files": ws.modified_files,
        "private_api_warnings": ws.private_api_warnings,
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
    cfg = _load_target_or_http(req.target)
    sess = _resolve_session_or_http(req.session_id, expected_target=cfg.name)

    if sess is not None and sess.stopped:
        return {
            "ok": False,
            "target": cfg.name,
            "candidate_id": cand_id,
            "session_id": sess.session_id,
            "session_terminated": True,
            "verdict": "SESSION_TERMINATED",
            "should_accept": False,
            "termination": sess.status_block(),
            "summary_markdown": f"HARD STOP: {sess.stop_reason}",
        }

    # Server-side FSM guard: candidate MUST have passed determinism gate before benchmarking
    verify_record = _ACTIVE_VERIFY.get(cand_id)
    if verify_record is None or not verify_record.get("passed", False):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot benchmark candidate {cand_id!r}: candidate has not passed "
                "/apply_and_verify determinism gate."
            ),
        )
    if _CANDIDATE_TARGET.get(cand_id) and _CANDIDATE_TARGET[cand_id] != cfg.name:
        raise HTTPException(
            status_code=400,
            detail=f"Candidate {cand_id!r} belongs to target {_CANDIDATE_TARGET[cand_id]!r}, not {cfg.name!r}.",
        )
    if sess is not None and sess.owned_candidates and cand_id not in sess.owned_candidates:
        raise HTTPException(
            status_code=400,
            detail=f"Candidate {cand_id!r} does not belong to session {sess.session_id!r}.",
        )

    try:
        res = await asyncio.to_thread(
            run_paired_benchmark,
            cfg,
            candidate_id=cand_id,
            seeds=req.seeds,
            repeats=req.repeats,
            modified_files=_ACTIVE_MODIFIED_FILES.get(cand_id),
        )
    except AntiCheatViolationError as exc:
        term = None
        if sess is not None:
            with _SESSIONS.get_lock(sess.session_id):
                term = sess.record_verify(
                    passed=False, anti_cheat_blocked=True, candidate_id=cand_id
                )
                _cleanup_session_candidates(sess)
        return {
            "ok": False,
            "target": cfg.name,
            "candidate_id": cand_id,
            "session_id": req.session_id,
            "anti_cheat_blocked": True,
            "verdict": "ANTI_CHEAT_BLOCKED",
            "should_accept": False,
            "termination": term,
            "error": str(exc),
            "summary_markdown": str(exc),
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        term = None
        if sess is not None:
            with _SESSIONS.get_lock(sess.session_id):
                term = sess.record_error(candidate_id=cand_id, reason=f"BENCHMARK_ERROR: {exc}")
        return {
            "ok": False,
            "target": cfg.name,
            "candidate_id": cand_id,
            "session_id": req.session_id,
            "verdict": "BENCHMARK_ERROR",
            "should_accept": False,
            "termination": term,
            "error": str(exc),
            "summary_markdown": f"Benchmark execution failed: {exc}",
        }

    _ACTIVE_SPEEDUPS[cand_id] = float(res.get("speedup_sim", 1.0))
    _ACTIVE_BENCH[cand_id] = res
    res["session_id"] = req.session_id
    if sess is not None:
        with _SESSIONS.get_lock(sess.session_id):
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
    if not isinstance(raw_obj, dict):
        raise HTTPException(status_code=422, detail="RollbackRequest payload must be a JSON object.")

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
    if not raw_obj.get("target"):
        raw_obj["target"] = "unknown"
    try:
        req = RollbackRequest.model_validate(raw_obj)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid RollbackRequest: {exc}") from exc

    cand_id = _extract_candidate_id(req.candidate_id)
    diff = _ACTIVE_DIFFS.pop(cand_id, "")
    _ACTIVE_MODIFIED_FILES.pop(cand_id, None)
    _CANDIDATE_TARGET.pop(cand_id, None)
    verify_res = req.verify_result or _ACTIVE_VERIFY.pop(cand_id, None)
    bench_res = req.benchmark_result or _ACTIVE_BENCH.pop(cand_id, None)
    removed = remove_candidate(cand_id)
    record = append_ledger_record(
        target=req.target,
        candidate_id=cand_id or f"{req.target}-empty",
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
    cfg = _load_target_or_http(req.target)
    sess = _resolve_session_or_http(req.session_id, expected_target=cfg.name)

    if sess is not None and sess.stopped:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot accept candidate on terminated session ({sess.stop_reason}).",
        )

    # Server Single Source of Truth: MUST have passed BOTH /apply_and_verify and /benchmark!
    server_verify = _ACTIVE_VERIFY.get(cand_id)
    server_bench = _ACTIVE_BENCH.get(cand_id)
    if server_verify is None or not server_verify.get("passed", False):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot accept {cand_id!r}: determinism verification has not passed on server.",
        )
    if server_bench is None or not server_bench.get("should_accept", False):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot accept {cand_id!r}: paired benchmark has not passed statistical acceptance gate.",
        )
    if sess is not None and sess.owned_candidates and cand_id not in sess.owned_candidates:
        raise HTTPException(
            status_code=400,
            detail=f"Candidate {cand_id!r} does not belong to session {sess.session_id!r}.",
        )

    diff = _ACTIVE_DIFFS.pop(cand_id, "")
    _ACTIVE_MODIFIED_FILES.pop(cand_id, None)
    _CANDIDATE_TARGET.pop(cand_id, None)
    verify_res = _ACTIVE_VERIFY.pop(cand_id, server_verify)
    bench_res = _ACTIVE_BENCH.pop(cand_id, server_bench)
    # Ignore untrusted client-supplied req.speedup_sim; always use server-measured benchmark result!
    _ACTIVE_SPEEDUPS.pop(cand_id, None)
    recorded_speedup = float(bench_res.get("speedup_sim", 1.0))
    ci_sim = bench_res.get("ci95_sim")
    ci_lower = float(ci_sim[0]) if isinstance(ci_sim, (list, tuple)) and len(ci_sim) >= 1 else None

    promoted: list[str] = []
    if req.promote_to_workspace:
        promoted = promote_candidate(cfg, cand_id)
    # Keep candidate directory ONLY if session continues and may stack on base_candidate_id?
    # Clean up on accept unless explicitly stacked before accept; full diff is archived to artifacts/<id>.patch.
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
    term = None
    if sess is not None:
        with _SESSIONS.get_lock(sess.session_id):
            term = sess.record_accept(
                speedup_sim=recorded_speedup,
                candidate_id=cand_id,
                ci_lower=ci_lower,
            )
            if sess.stopped:
                _cleanup_session_candidates(sess)
    return {
        "accepted": True,
        "promoted_files": promoted,
        "session_id": req.session_id,
        "termination": term,
        "note": (
            "Baseline files remain unmodified (promote_to_workspace=false). "
            "Complete unified diff has been archived under perfagent_runs/artifacts/. "
            "To stack further edits on an active un-accepted candidate, pass base_candidate_id."
            if not req.promote_to_workspace
            else "Promoted candidate files to workspace."
        ),
        "ledger_record": record,
    }


@app.get("/ledger", dependencies=[Depends(require_api_key)])
def get_ledger(target: str | None = None, limit: int = 20) -> dict[str, Any]:
    entries = read_ledger(limit=limit, target=target)
    return {"count": len(entries), "entries": entries}
