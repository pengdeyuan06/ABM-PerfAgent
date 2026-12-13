"""Pytest isolation fixtures so tests NEVER pollute production ledger, memory cards, or worktrees."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(scope="session", autouse=True)
def _isolate_perfagent_runtime_dirs(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Redirect ledger, artifacts, dynamic memory, and candidate worktrees into pytest temp dirs."""
    import os

    base: Path = tmp_path_factory.mktemp("perfagent_pytest_runtime")
    os.environ["PERFAGENT_RUNS_DIR"] = str(base / "runs")
    os.environ["PERFAGENT_MEMORY_DIR"] = str(base / "dynamic_memory")
    os.environ["PERFAGENT_WORKTREES_DIR"] = str(base / "worktrees")
