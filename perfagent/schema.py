"""Pydantic schemas for ABMTarget configuration and FastAPI requests/responses."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

_SAFE_TARGET_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}(\.yaml)?$")


class ABMCharacteristics(BaseModel):
    """Domain metadata capturing how an ABM differs from generic software."""

    intra_step_sync_barrier: bool = True
    typical_intra_step_batch_size: int = 256
    supports_cross_seed_parallel: bool = True
    rng_decoupling_required: bool = True
    shared_environment_type: str = "order_book_or_grid"


class WorkloadConfig(BaseModel):
    profile_cmd: list[str]
    bench_cmd: list[str]
    seeds: list[int] = Field(default_factory=lambda: [42, 43, 44])
    repeats: int = 3
    timeout_s: float = 60.0


class VerifyConfig(BaseModel):
    cmd: list[str]
    strict_determinism: bool = True
    tier: Literal["bit_exact", "ulp_bounded", "statistical_ensemble"] = "bit_exact"
    checks: list[str] = Field(
        default_factory=lambda: [
            "macro_trajectory",
            "micro_agent_or_event_state",
            "environment_state",
            "rng_state",
        ]
    )
    timeout_s: float = 60.0


class ABMTarget(BaseModel):
    """Contract-driven descriptor making PerfAgent repo-agnostic across ABM frameworks."""

    name: str
    framework: str
    domain: str
    description: str
    pythonpath_entries: list[str] = Field(default_factory=list)
    editable_paths: list[str] = Field(default_factory=list)
    protected_paths: list[str] = Field(default_factory=list)
    abm_phases: dict[str, list[str]] = Field(default_factory=dict)
    abm_characteristics: ABMCharacteristics = Field(default_factory=ABMCharacteristics)
    target_speedup: float | None = None
    workload: WorkloadConfig
    verify: VerifyConfig


class FileEdit(BaseModel):
    """Exact search-and-replace edit."""

    path: str
    target: str
    replacement: str


class SymbolEdit(BaseModel):
    """AST-level replacement by function, class, or Class.method name (immune to LLM indentation drift)."""

    path: str
    symbol: str
    replacement: str
    action: Literal["replace", "add_method", "add_import"] = "replace"


class StartSessionRequest(BaseModel):
    """Initialize a bounded autonomous optimization session with hard termination rules."""

    target: str
    max_attempts: int = Field(default=3, ge=1, le=10)
    max_consecutive_failures: int = Field(default=2, ge=1, le=5)
    target_speedup: float = Field(default=1.25, ge=1.03)
    amdahl_min_ceiling: float = Field(default=1.05, ge=1.01)


class ProfileRequest(BaseModel):
    target: str
    session_id: str | None = None
    candidate_id: str | None = None
    seed: int | None = None
    top_k: int = 12


class ApplyAndVerifyRequest(BaseModel):
    target: str
    session_id: str | None = None
    base_candidate_id: str | None = None
    hypothesis: str = "Candidate ABM optimization"
    symbol_edits: list[SymbolEdit] = Field(default_factory=list)
    file_edits: list[FileEdit] = Field(default_factory=list)
    unified_diff: str | None = None
    seed: int | None = None
    multi_seed: bool = False


class BenchmarkRequest(BaseModel):
    target: str
    candidate_id: str
    session_id: str | None = None
    seeds: list[int] | None = None
    repeats: int | None = None


class RollbackRequest(BaseModel):
    target: str
    candidate_id: str
    session_id: str | None = None
    hypothesis: str = ""
    decision: Literal[
        "REJECT_DETERMINISM",
        "REJECT_REGRESSION",
        "REJECT_NO_GAIN",
        "REJECT_ANTI_CHEAT",
        "REJECT_ERROR",
    ] = "REJECT_REGRESSION"
    root_cause: str = ""
    verify_result: dict[str, Any] | None = None
    benchmark_result: dict[str, Any] | None = None


class AcceptRequest(BaseModel):
    target: str
    candidate_id: str
    session_id: str | None = None
    hypothesis: str = ""
    speedup_sim: float | None = None
    verify_result: dict[str, Any] | None = None
    benchmark_result: dict[str, Any] | None = None
    promote_to_workspace: bool = False


class OnboardRequest(BaseModel):
    """Zero-boilerplate auto-onboarding request for any local Python ABM or installed package."""

    source: str
    target_name: str
    steps: int = Field(default=50, ge=5, le=1000)
    seeds: list[int] = Field(default_factory=lambda: [42, 43, 44])
    repeats: int = Field(default=3, ge=1, le=10)
    init_kwargs: dict[str, Any] = Field(default_factory=dict)
    entry_class: str | None = None
    scenario_class: str | None = None
    verify_repeatability: bool = True
    overwrite: bool = False


class ReadSourceRequest(BaseModel):
    """Read-only source inspection for editable files or whitelisted read-only reference dependencies."""

    target: str
    path: str
    symbol: str | None = None
    start_line: int = Field(default=1, ge=1)
    end_line: int = Field(default=200, ge=1, le=2000)


def get_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_target(target_name: str, repo_root: Path | None = None) -> ABMTarget:
    if not isinstance(target_name, str) or not _SAFE_TARGET_RE.fullmatch(target_name.strip()):
        raise ValueError(
            f"Illegal target name {target_name!r}: only [A-Za-z0-9_-] identifiers are allowed."
        )
    root = repo_root or get_repo_root()
    targets_dir = (root / "targets").resolve()
    clean_name = target_name.strip()
    candidate = (
        targets_dir / (clean_name if clean_name.endswith(".yaml") else f"{clean_name}.yaml")
    ).resolve()
    if not candidate.is_relative_to(targets_dir):
        raise ValueError(f"Path traversal blocked for target {target_name!r}.")
    if not candidate.is_file():
        available = sorted(p.stem for p in targets_dir.glob("*.yaml")) if targets_dir.is_dir() else []
        raise FileNotFoundError(
            f"Unknown ABM target {target_name!r}. Available targets: {available}"
        )
    data = yaml.safe_load(candidate.read_text(encoding="utf-8"))
    return ABMTarget.model_validate(data)


def list_targets(repo_root: Path | None = None) -> list[dict[str, Any]]:
    root = repo_root or get_repo_root()
    targets_dir = root / "targets"
    items: list[dict[str, Any]] = []
    if not targets_dir.is_dir():
        return items
    for path in sorted(targets_dir.glob("*.yaml")):
        cfg = ABMTarget.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        items.append(
            {
                "name": cfg.name,
                "framework": cfg.framework,
                "domain": cfg.domain,
                "description": cfg.description,
                "editable_paths": cfg.editable_paths,
                "protected_paths": cfg.protected_paths,
                "seeds": cfg.workload.seeds,
            }
        )
    return items
