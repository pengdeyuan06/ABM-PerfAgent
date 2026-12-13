"""Auditable Experiment Ledger (ledger.jsonl), Full Patch Archival & Real-Time Layer-3 Dynamic Memory."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import threading
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .schema import get_repo_root

_LEDGER_LOCK = threading.Lock()
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")


def _safe_filename_token(token: str) -> str:
    cleaned = _SAFE_ID_RE.sub("_", (token or "unknown").strip()).strip("_")
    return cleaned[:64] or "unknown"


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


def runs_dir(repo_root: Path | None = None) -> Path:
    env_override = os.environ.get("PERFAGENT_RUNS_DIR")
    if env_override:
        d = Path(env_override).resolve()
    else:
        root = repo_root or get_repo_root()
        d = root / "perfagent_runs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def memory_dir(repo_root: Path | None = None) -> Path:
    env_override = os.environ.get("PERFAGENT_MEMORY_DIR")
    if env_override:
        d = Path(env_override).resolve()
    else:
        root = repo_root or get_repo_root()
        d = root / "knowledge_base" / "03_dynamic_memory"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ledger_path(repo_root: Path | None = None) -> Path:
    return runs_dir(repo_root) / "ledger.jsonl"


def _extract_focused_diff(diff: str, max_chars: int = 4000) -> str:
    """Keep complete unified diff up to max_chars; prioritize changed +/- hunks rather than blind truncation."""
    if not diff:
        return "(no diff captured)"
    if len(diff) <= max_chars:
        return diff
    # Prioritize file headers, hunk headers, and actual +/- lines so root cause is never chopped off
    focused_lines: list[str] = []
    for line in diff.splitlines():
        if line.startswith(("--- ", "+++ ", "@@ ", "+", "-")):
            focused_lines.append(line)
    compact = "\n".join(focused_lines)
    if len(compact) <= max_chars:
        return compact + "\n# (context lines omitted for brevity; see full patch artifact)"
    return compact[: max_chars - 60] + "\n# ... (truncated; see full patch artifact)"


def _sync_lesson_to_dify_dataset(name: str, text: str) -> bool:
    """Optional real-time push to Dify Cloud / Self-hosted Dataset API when credentials are configured."""
    api_key = os.environ.get("DIFY_DATASET_API_KEY", "").strip()
    dataset_id = os.environ.get("DIFY_DATASET_ID", "").strip()
    if not api_key or not dataset_id:
        return False
    base_url = os.environ.get("DIFY_API_BASE_URL", "https://api.dify.ai/v1").rstrip("/")
    url = f"{base_url}/datasets/{dataset_id}/document/create-by-text"
    payload = json.dumps(
        {
            "name": name,
            "text": text,
            "indexing_technique": "high_quality",
            "process_rule": {"mode": "automatic"},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def _rel_or_posix(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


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
    """Append an auditable JSONL entry, archive full patch artifact, and emit Layer-3 memory card on rejection."""
    root = (repo_root or get_repo_root()).resolve()
    now = datetime.now(timezone.utc).isoformat()
    safe_cid = _safe_filename_token(candidate_id)

    # Archive complete untruncated unified diff so accepted/rejected patches are 100% reproducible!
    patch_artifact_path: str | None = None
    patch_sha256: str | None = None
    if diff:
        artifacts_dir = (runs_dir(root) / "artifacts").resolve()
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        patch_file = (artifacts_dir / f"{safe_cid}.patch").resolve()
        if not patch_file.is_relative_to(artifacts_dir):
            raise ValueError(f"Illegal artifact path for candidate_id={candidate_id!r}")
        patch_file.write_text(diff, encoding="utf-8")
        patch_artifact_path = _rel_or_posix(patch_file, root)
        patch_sha256 = hashlib.sha256(diff.encode("utf-8")).hexdigest()[:16]

    record: dict[str, Any] = {
        "timestamp_utc": now,
        "git_sha": _git_head_sha(root),
        "env_fingerprint": {
            "python": platform.python_version(),
            "platform": sys.platform,
        },
        "target": target,
        "candidate_id": candidate_id,
        "hypothesis": hypothesis,
        "decision": decision,
        "root_cause": root_cause,
        "verify_passed": (verify_result or {}).get("passed"),
        "first_divergence_step": (verify_result or {}).get("first_divergence_step"),
        "speedup_sim": (benchmark_result or {}).get("speedup_sim"),
        "ci95_sim": (benchmark_result or {}).get("ci95_sim"),
        "ci_method": (benchmark_result or {}).get("ci_method"),
        "patch_artifact_path": patch_artifact_path,
        "patch_sha256": patch_sha256,
        "diff_preview": diff[:2000],
    }

    lp = ledger_path(root)
    with _LEDGER_LOCK:
        with lp.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    memory_card_path: str | None = None
    dify_synced = False
    if decision.startswith("REJECT"):
        mdir = memory_dir(root).resolve()
        card_file = (mdir / f"lesson_{safe_cid}.md").resolve()
        if not card_file.is_relative_to(mdir):
            raise ValueError(f"Illegal memory card path for candidate_id={candidate_id!r}")
        card_lines = [
            f"# Dynamic Memory Lesson: `{decision}` on `{target}`",
            "",
            f"- **Candidate ID**: `{candidate_id}`",
            f"- **Base Git SHA**: `{record['git_sha']}`",
            f"- **Timestamp (UTC)**: `{now}`",
            f"- **Attempted Hypothesis**: {hypothesis or 'N/A'}",
            f"- **Determinism Passed**: `{record['verify_passed']}` (first_divergence_step=`{record['first_divergence_step']}`)",
            f"- **Paired Sim Speedup**: `{record['speedup_sim']}` (95% CI: `{record['ci95_sim']}`)",
            f"- **Full Patch Artifact**: `{patch_artifact_path or 'N/A'}`",
            "",
            "## Root Cause & Anti-Pattern Warning",
            root_cause or "Candidate failed ABM determinism gate or paired benchmark criterion.",
            "",
            "## Rejected Patch Excerpt (Focused Hunks)",
            "```diff",
            _extract_focused_diff(diff, max_chars=4000),
            "```",
        ]
        card_text = "\n".join(card_lines)
        card_file.write_text(card_text, encoding="utf-8")
        memory_card_path = _rel_or_posix(card_file, root)
        dify_synced = _sync_lesson_to_dify_dataset(f"lesson_{safe_cid}.md", card_text)

    record["memory_card_path"] = memory_card_path
    record["dify_rag_synced"] = dify_synced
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


def query_lessons(
    target: str | None = None,
    limit: int = 5,
    repo_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Read local Layer-3 dynamic failure memory cards in real time (zero upload lag)."""
    mdir = memory_dir(repo_root)
    if not mdir.is_dir():
        return []
    cards = sorted(
        mdir.glob("lesson_*.md"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    results: list[dict[str, Any]] = []
    for card in cards:
        text = card.read_text(encoding="utf-8", errors="replace")
        # Extract target from header `# Dynamic Memory Lesson: `DECISION` on `TARGET``
        m = re.search(r"on `([^`]+)`", text.splitlines()[0] if text else "")
        card_target = m.group(1) if m else ""
        if target and card_target and card_target != target:
            continue
        # Extract root cause section for compact injection
        rc_match = re.search(
            r"## Root Cause & Anti-Pattern Warning\s*\n(.*?)(?:\n## |\Z)",
            text,
            flags=re.DOTALL,
        )
        root_cause = rc_match.group(1).strip() if rc_match else text[:400]
        results.append(
            {
                "lesson_file": card.name,
                "target": card_target or target or "unknown",
                "root_cause": root_cause[:800],
                "content": text[:2500],
            }
        )
        if len(results) >= limit:
            break
    return results
