"""Auditable Experiment Ledger (ledger.jsonl) + Dynamic Negative-Result Memory Cards for RAG."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .schema import get_repo_root


def _git_head_sha(repo_root: Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo_root),
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return out.strip()
    except Exception:
        return "unknown"


def ledger_path(repo_root: Path | None = None) -> Path:
    root = repo_root or get_repo_root()
    runs_dir = root / "perfagent_runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    return runs_dir / "ledger.jsonl"


def append_ledger_record(
    *,
    target: str,
    candidate_id: str,
    hypothesis: str,
    decision: str,
    root_cause: str = "",
    diff: str = "",
    verify_result: dict[str, Any] | None = None,
    benchmark_result: dict[str, Any] | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Append an auditable JSONL entry and emit a dynamic RAG memory card when rejected."""
    root = repo_root or get_repo_root()
    now = datetime.now(timezone.utc).isoformat()
    record: dict[str, Any] = {
        "timestamp_utc": now,
        "git_sha": _git_head_sha(root),
        "target": target,
        "candidate_id": candidate_id,
        "hypothesis": hypothesis,
        "decision": decision,
        "root_cause": root_cause,
        "verify_passed": (verify_result or {}).get("passed"),
        "first_divergence_step": (verify_result or {}).get("first_divergence_step"),
        "speedup_sim": (benchmark_result or {}).get("speedup_sim"),
        "ci95_sim": (benchmark_result or {}).get("ci95_sim"),
        "diff_preview": diff[:2000],
    }

    lp = ledger_path(root)
    with lp.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    memory_card_path: str | None = None
    if decision.startswith("REJECT"):
        memory_dir = root / "knowledge_base" / "03_dynamic_memory"
        memory_dir.mkdir(parents=True, exist_ok=True)
        card_file = memory_dir / f"lesson_{candidate_id}.md"
        card_lines = [
            f"# Dynamic Memory Lesson: `{decision}` on `{target}`",
            "",
            f"- **Candidate ID**: `{candidate_id}`",
            f"- **Base Git SHA**: `{record['git_sha']}`",
            f"- **Timestamp (UTC)**: `{now}`",
            f"- **Attempted Hypothesis**: {hypothesis or 'N/A'}",
            f"- **Determinism Passed**: `{record['verify_passed']}` (first_divergence_step=`{record['first_divergence_step']}`)",
            f"- **Paired Sim Speedup**: `{record['speedup_sim']}` (95% CI: `{record['ci95_sim']}`)",
            "",
            "## Root Cause & Anti-Pattern Warning",
            root_cause or "Candidate failed ABM determinism gate or paired benchmark criterion.",
            "",
            "## Rejected Patch Excerpt",
            "```diff",
            diff[:1500] if diff else "(no diff captured)",
            "```",
        ]
        card_file.write_text("\n".join(card_lines), encoding="utf-8")
        memory_card_path = card_file.relative_to(root).as_posix()

    record["memory_card_path"] = memory_card_path
    return record


def read_ledger(limit: int = 20, target: str | None = None, repo_root: Path | None = None) -> list[dict[str, Any]]:
    lp = ledger_path(repo_root)
    if not lp.is_file():
        return []
    entries: list[dict[str, Any]] = []
    for line in lp.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if target and obj.get("target") != target:
            continue
        entries.append(obj)
    return entries[-limit:]
