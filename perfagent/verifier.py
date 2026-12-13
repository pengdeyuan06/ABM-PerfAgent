"""ABM Step-by-Step Butterfly-Effect & RNG Determinism Gate with Tamper-Resistant Result IPC."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

from .sandbox import (
    AntiCheatViolationError,
    build_subprocess_env,
    inject_safe_path_flag,
    verify_overlay_integrity,
)
from .schema import ABMTarget, get_repo_root


def _extract_last_json(stdout: str) -> dict[str, Any] | None:
    for line in reversed(stdout.splitlines()):
        stripped = line.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
    return None


def _run_single_seed_verify(
    target: ABMTarget,
    *,
    candidate_id: str | None,
    chosen_seed: int,
    root: Path,
    modified_files: list[str] | None = None,
) -> dict[str, Any]:
    python_exe = sys.executable
    cmd = inject_safe_path_flag(
        [
            tok.format(python=python_exe, seed=chosen_seed, repo_root=str(root))
            for tok in target.verify.cmd
        ]
    )
    env = build_subprocess_env(target, candidate_id=candidate_id, repo_root=root)

    with tempfile.TemporaryDirectory(prefix="perfagent_verify_") as tmp_dir:
        nonce = uuid.uuid4().hex
        result_file = Path(tmp_dir) / f"verdict_{nonce[:8]}.json"
        env["PERFAGENT_RESULT_FILE"] = str(result_file)
        env["PERFAGENT_RESULT_NONCE"] = nonce

        try:
            proc = subprocess.run(
                cmd,
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                timeout=target.verify.timeout_s,
            )
        except subprocess.TimeoutExpired:
            return {
                "passed": False,
                "anti_cheat_blocked": False,
                "target": target.name,
                "candidate_id": candidate_id,
                "seed": chosen_seed,
                "checked_steps": 0,
                "first_divergence_step": None,
                "divergence_channel": "timeout",
                "divergence_detail": f"Verifier timed out after {target.verify.timeout_s}s",
                "rng_matched": False,
                "summary": "Determinism gate FAILED (timeout).",
            }

        # Verify overlay integrity immediately after candidate code executed
        if candidate_id and modified_files is not None:
            try:
                verify_overlay_integrity(target, candidate_id, modified_files, repo_root=root)
            except AntiCheatViolationError as exc:
                return {
                    "passed": False,
                    "anti_cheat_blocked": True,
                    "target": target.name,
                    "candidate_id": candidate_id,
                    "seed": chosen_seed,
                    "returncode": proc.returncode,
                    "checked_steps": 0,
                    "first_divergence_step": None,
                    "divergence_channel": "anti_cheat",
                    "divergence_detail": str(exc),
                    "rng_matched": False,
                    "summary": str(exc),
                }

        # Prefer tamper-resistant result file with matching nonce over untrusted stdout
        payload: dict[str, Any] | None = None
        if result_file.is_file():
            try:
                raw_obj = json.loads(result_file.read_text(encoding="utf-8"))
                if isinstance(raw_obj, dict):
                    file_nonce = raw_obj.pop("_nonce", None)
                    if file_nonce == nonce:
                        payload = raw_obj
                    else:
                        return {
                            "passed": False,
                            "anti_cheat_blocked": True,
                            "target": target.name,
                            "candidate_id": candidate_id,
                            "seed": chosen_seed,
                            "returncode": proc.returncode,
                            "checked_steps": 0,
                            "first_divergence_step": None,
                            "divergence_channel": "anti_cheat",
                            "divergence_detail": "ANTI-CHEAT BLOCKED: Verifier IPC result file nonce mismatch.",
                            "rng_matched": False,
                            "summary": "Verifier result file nonce mismatch.",
                        }
            except json.JSONDecodeError:
                payload = None
        else:
            # Backward-compatible fallback ONLY for third-party custom verifiers that don't use PERFAGENT_RESULT_FILE
            payload = _extract_last_json(proc.stdout)

    if payload is None:
        return {
            "passed": False,
            "anti_cheat_blocked": False,
            "target": target.name,
            "candidate_id": candidate_id,
            "seed": chosen_seed,
            "returncode": proc.returncode,
            "checked_steps": 0,
            "first_divergence_step": None,
            "divergence_channel": "runtime_error",
            "divergence_detail": (proc.stderr or proc.stdout)[-1500:],
            "rng_matched": False,
            "summary": f"Verifier failed without valid JSON verdict (exit={proc.returncode}).",
        }

    passed = bool(payload.get("passed", False)) and proc.returncode == 0
    return {
        "passed": passed,
        "anti_cheat_blocked": False,
        "target": target.name,
        "candidate_id": candidate_id,
        "seed": chosen_seed,
        "returncode": proc.returncode,
        "checked_steps": payload.get("checked_steps", 0),
        "checks": target.verify.checks,
        "tier": target.verify.tier,
        "first_divergence_step": payload.get("first_divergence_step"),
        "divergence_channel": payload.get("divergence_channel"),
        "divergence_detail": payload.get("divergence_detail"),
        "rng_matched": bool(payload.get("rng_matched", passed)),
        "metrics": payload.get("metrics", {}),
        "summary": payload.get(
            "summary",
            "100% step-by-step full-state & RNG match."
            if passed
            else f"Butterfly-effect divergence detected at step {payload.get('first_divergence_step')}.",
        ),
    }


def verify_candidate(
    target: ABMTarget,
    candidate_id: str | None = None,
    seed: int | None = None,
    repo_root: Path | None = None,
    *,
    modified_files: list[str] | None = None,
    multi_seed: bool = False,
) -> dict[str, Any]:
    """Run step-by-step full-state + RNG determinism verifier (single seed or multi-seed)."""
    root = repo_root or get_repo_root()
    if seed is not None:
        seeds_to_check = [seed]
    elif multi_seed and len(target.workload.seeds) > 1:
        seeds_to_check = list(target.workload.seeds)
    else:
        seeds_to_check = [target.workload.seeds[0]]

    verified_seeds: list[int] = []
    last_res: dict[str, Any] = {}
    for s in seeds_to_check:
        res = _run_single_seed_verify(
            target,
            candidate_id=candidate_id,
            chosen_seed=s,
            root=root,
            modified_files=modified_files,
        )
        last_res = res
        if not res["passed"]:
            res["verified_seeds"] = verified_seeds
            res["failed_seed"] = s
            return res
        verified_seeds.append(s)

    last_res["verified_seeds"] = verified_seeds
    if len(verified_seeds) > 1:
        last_res["summary"] = (
            f"100% deterministic match across {len(verified_seeds)} seeds {verified_seeds} "
            f"({last_res.get('checked_steps', 0)} steps each)."
        )
    return last_res
