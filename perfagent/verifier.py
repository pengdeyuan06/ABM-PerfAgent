"""ABM Step-by-Step Butterfly-Effect & RNG Determinism Gate."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from .sandbox import build_subprocess_env, inject_safe_path_flag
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


def verify_candidate(
    target: ABMTarget,
    candidate_id: str | None = None,
    seed: int | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Run the target's step-by-step full-state + RNG determinism verifier in an isolated subprocess."""
    root = repo_root or get_repo_root()
    chosen_seed = seed if seed is not None else target.workload.seeds[0]
    python_exe = sys.executable

    cmd = inject_safe_path_flag(
        [
            tok.format(python=python_exe, seed=chosen_seed, repo_root=str(root))
            for tok in target.verify.cmd
        ]
    )
    env = build_subprocess_env(target, candidate_id=candidate_id, repo_root=root)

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

    payload = _extract_last_json(proc.stdout)
    if payload is None:
        return {
            "passed": False,
            "target": target.name,
            "candidate_id": candidate_id,
            "seed": chosen_seed,
            "returncode": proc.returncode,
            "checked_steps": 0,
            "first_divergence_step": None,
            "divergence_channel": "runtime_error",
            "divergence_detail": (proc.stderr or proc.stdout)[-1500:],
            "rng_matched": False,
            "summary": f"Verifier failed without JSON verdict (exit={proc.returncode}).",
        }

    passed = bool(payload.get("passed", False)) and proc.returncode == 0
    return {
        "passed": passed,
        "target": target.name,
        "candidate_id": candidate_id,
        "seed": chosen_seed,
        "returncode": proc.returncode,
        "checked_steps": payload.get("checked_steps", 0),
        "checks": target.verify.checks,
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
