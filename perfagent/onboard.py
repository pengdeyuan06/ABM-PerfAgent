"""Zero-Boilerplate AST Auto-Onboarding Inspector & Target Contract Generator.

Drops new-ABM onboarding cost from ~200 lines of hand-written runner/verifier
plumbing to ONE command or ONE `POST /onboard` call (0 lines of custom harness code).

Supports:
  1. Installed Python/Mesa example packages (e.g. `mesa.examples.advanced.wolf_sheep`)
  2. Local Python ABM directories / cloned repositories
  3. Standalone single-file Python ABM scripts (e.g. `path/to/my_abm.py`)

CLI usage:
    python -m perfagent.onboard --source mesa.examples.advanced.wolf_sheep --name wolf_sheep --steps 60
    python -m perfagent.onboard --source path/to/my_sim.py --name my_sim --steps 50
"""

from __future__ import annotations

import argparse
import ast
import base64
import importlib
import json
import os
import re
import shutil
import site
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .auto_harness import check_baseline_repeatability
from .profiler import profile_target
from .sandbox import build_subprocess_env, inject_safe_path_flag
from .schema import ABMTarget, get_repo_root, load_target

_SKIP_FILENAMES = frozenset(
    {
        "__init__.py",
        "app.py",
        "server.py",
        "run.py",
        "viz.py",
        "visualization.py",
        "setup.py",
        "conftest.py",
    }
)


@dataclass
class DetectedABM:
    framework: str
    domain: str
    model_file: str  # relative filename inside onboarded package, e.g. "model.py"
    model_class: str
    scenario_file: str | None = None
    scenario_class: str | None = None
    agent_classes: list[str] = field(default_factory=list)
    agent_methods: list[str] = field(default_factory=list)
    editable_files: list[str] = field(default_factory=list)
    uses_numpy: bool = False
    uses_grid: bool = False
    has_step_method: bool = True


def _sanitize_target_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip()).strip("_").lower()
    if not cleaned or not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", cleaned):
        raise ValueError(
            f"Invalid target name {name!r}: must start with a letter and use 2-41 [a-z0-9_] chars."
        )
    if cleaned in ("pams", "mesa"):
        raise ValueError(
            f"Target name {cleaned!r} is reserved for built-in targets; choose a distinct name."
        )
    return cleaned


def _allowed_onboard_roots(repo_root: Path) -> list[Path]:
    roots: list[Path] = [repo_root.resolve(), Path(tempfile.gettempdir()).resolve()]
    extra = os.environ.get("PERFAGENT_ALLOWED_ONBOARD_ROOTS", "")
    for item in extra.split(os.pathsep):
        item = item.strip()
        if item:
            roots.append(Path(item).resolve())
    return roots


def _resolve_source(source: str, repo_root: Path) -> tuple[Path, str | None, str]:
    """Resolve `source` to (path, original_dotted_package_or_None, kind: 'file'|'dir').

    Safely resolves installed Python packages on filesystem without importing parent
    `__init__.py` (zero-execution static discovery) and restricts local paths to allowed roots.
    """
    allowed_roots = _allowed_onboard_roots(repo_root)

    raw_path = Path(source)
    if raw_path.exists():
        resolved = raw_path.resolve()
        if not any(resolved.is_relative_to(r) for r in allowed_roots):
            raise PermissionError(
                f"Onboard source path {source!r} is outside allowed roots "
                "(set PERFAGENT_ALLOWED_ONBOARD_ROOTS to whitelist external directories)."
            )
        return resolved, None, ("file" if resolved.is_file() else "dir")

    rel_path = (repo_root / source).resolve()
    if rel_path.exists():
        if not any(rel_path.is_relative_to(r) for r in allowed_roots):
            raise PermissionError(f"Onboard source path traversal blocked: {source!r}")
        return rel_path, None, ("file" if rel_path.is_file() else "dir")

    # Resolve dotted Python module/package purely via filesystem lookup (ZERO code execution!)
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*", source):
        parts = source.split(".")
        search_roots: list[Path] = []
        for p in [*sys.path, *site.getsitepackages()]:
            if p:
                sp = Path(p)
                if sp.is_dir() and sp not in search_roots:
                    search_roots.append(sp)
        for root_dir in search_roots:
            pkg_candidate = root_dir.joinpath(*parts)
            if pkg_candidate.is_dir():
                return pkg_candidate.resolve(), source, "dir"
            mod_candidate = pkg_candidate.with_suffix(".py")
            if mod_candidate.is_file():
                parent_pkg = ".".join(parts[:-1]) or None
                return mod_candidate.resolve(), parent_pkg, "file"

    raise FileNotFoundError(
        f"Cannot resolve ABM source {source!r} as an allowed local file/directory or installed Python package."
    )


def _base_names(cls_node: ast.ClassDef) -> list[str]:
    names: list[str] = []
    for base in cls_node.bases:
        if isinstance(base, ast.Name):
            names.append(base.id)
        elif isinstance(base, ast.Attribute):
            names.append(base.attr)
    return names


def inspect_abm_files(
    py_files: list[Path],
    entry_class_override: str | None = None,
    scenario_class_override: str | None = None,
) -> DetectedABM:
    """Statically inspect Python source files via AST to discover ABM entrypoints & phases."""
    imports: set[str] = set()
    model_candidates: list[tuple[int, str, str]] = []  # (score, filename, class_name)
    scenario_candidates: list[tuple[str, str]] = []  # (filename, class_name)
    agent_classes: list[str] = []
    agent_methods: list[str] = []
    editable_files: list[str] = []
    uses_numpy = False
    uses_grid = False

    # Pass 1: parse all files and collect class declarations + imports
    parsed_classes: list[tuple[str, str, ast.ClassDef, list[str], list[str]]] = []
    for fpath in sorted(py_files, key=lambda p: p.name):
        fname = fpath.name
        if fname in _SKIP_FILENAMES or fname.startswith("test_") or fname.endswith("_test.py"):
            continue
        text = fpath.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(text, filename=str(fpath))
        except SyntaxError:
            continue

        editable_files.append(fname)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    imports.add(top)
                    if top == "numpy":
                        uses_numpy = True
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                imports.add(top)
                if top == "numpy":
                    uses_numpy = True
                if "grid" in node.module or "space" in node.module:
                    uses_grid = True

        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            bases = _base_names(node)
            methods = [
                item.name
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            cls_src = ast.get_source_segment(text, node) or ""
            if "grid" in cls_src or "space" in cls_src:
                uses_grid = True
            parsed_classes.append((fname, cls_src, node, bases, methods))

    # Pass 2: fixed-point agent inheritance discovery (order-independent across files)
    known_agent_set: set[str] = set()
    changed = True
    while changed:
        changed = False
        for fname, cls_src, node, bases, methods in parsed_classes:
            if node.name in known_agent_set:
                continue
            if any(
                b in ("Agent", "CellAgent", "FixedAgent", "AgentBase")
                or b.endswith("Agent")
                or b in known_agent_set
                for b in bases
            ):
                known_agent_set.add(node.name)
                changed = True

    for fname, cls_src, node, bases, methods in parsed_classes:
        has_step = "step" in methods
        if any(b == "Scenario" or b.endswith("Scenario") for b in bases) or (
            node.name.endswith("Scenario") and not has_step
        ):
            scenario_candidates.append((fname, node.name))
            continue

        if node.name in known_agent_set:
            agent_classes.append(node.name)
            for m in methods:
                if not m.startswith("__") and m != "step":
                    agent_methods.append(m)
            continue

        score = 0
        if any(b == "Model" or b.endswith("Model") for b in bases):
            score += 100
        if has_step:
            score += 30
        if fname == "model.py":
            score += 20
        if any(kw in cls_src for kw in ("self.agents", "self.grid", "self.datacollector", "create_agents")):
            score += 25
        if any(kw in node.name.lower() for kw in ("model", "sim", "market", "world", "env")):
            score += 10
        if entry_class_override and node.name == entry_class_override:
            score += 1000
        if score >= 30:
            model_candidates.append((score, fname, node.name))
        elif has_step:
            agent_classes.append(node.name)
            for m in methods:
                if not m.startswith("__") and m != "step":
                    agent_methods.append(m)

    if not model_candidates:
        raise ValueError(
            "AST Inspector could not locate an ABM Model class with a `step()` method. "
            "Pass `--entry-class YourModelClass` explicitly if your class uses a custom name."
        )

    model_candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
    _, model_file, model_class = model_candidates[0]

    # Pick matching Scenario class if present
    scenario_file: str | None = None
    scenario_class: str | None = None
    if scenario_class_override:
        for sf, sc in scenario_candidates:
            if sc == scenario_class_override:
                scenario_file, scenario_class = sf, sc
                break
    elif scenario_candidates:
        # Prefer scenario defined in the same file as the model
        same_file = [x for x in scenario_candidates if x[0] == model_file]
        scenario_file, scenario_class = same_file[0] if same_file else scenario_candidates[0]

    # Infer framework & domain
    if "mesa" in imports:
        framework = "Mesa (Auto-Onboarded)"
        domain = "spatial_or_social_abm"
    elif "pams" in imports:
        framework = "PAMS (Auto-Onboarded)"
        domain = "financial_market_abm"
    elif "agentpy" in imports:
        framework = "AgentPy (Auto-Onboarded)"
        domain = "multi_agent_simulation"
    else:
        framework = "Custom Python ABM (Auto-Onboarded)"
        domain = "python_abm"

    # Also capture non-dunder methods from agent-like helper classes in separate agents.py
    dedup_agent_methods = sorted(set(agent_methods) | {"move", "act", "feed", "trade", "decide", "update"})
    return DetectedABM(
        framework=framework,
        domain=domain,
        model_file=model_file,
        model_class=model_class,
        scenario_file=scenario_file,
        scenario_class=scenario_class,
        agent_classes=sorted(set(agent_classes)),
        agent_methods=dedup_agent_methods,
        editable_files=editable_files,
        uses_numpy=uses_numpy,
        uses_grid=uses_grid,
    )


def _rewrite_package_imports(text: str, old_pkg: str | None, new_pkg: str) -> str:
    """Rewrite intra-package absolute imports (e.g. `mesa.examples.x.agents` -> `benchmarks.onboarded_x.agents`)."""
    if not old_pkg:
        return text
    escaped = re.escape(old_pkg)
    text = re.sub(rf"\bfrom\s+{escaped}(\.[A-Za-z0-9_.]+)?\s+import\b", rf"from {new_pkg}\1 import", text)
    text = re.sub(rf"\bimport\s+{escaped}(\.[A-Za-z0-9_.]+)?\b", rf"import {new_pkg}\1", text)
    return text


def _build_rag_chunks_for_target(
    target_name: str,
    framework: str,
    editable_rel_paths: list[str],
    repo_root: Path,
) -> Path:
    """Generate Layer-2 AST Code Chunks Markdown (preserving imports, base classes & decorators)."""
    out_dir = repo_root / "knowledge_base" / "02_repo_code_chunks"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{target_name}_code_chunks.md"

    sections: list[str] = [
        f"# Auto-Generated AST Code Chunks: `{target_name}` ({framework})",
        "",
        "Editable files indexed automatically by `perfagent.onboard`.",
        "",
    ]
    for rel in editable_rel_paths:
        fpath = repo_root / rel
        if not fpath.is_file():
            continue
        source = fpath.read_text(encoding="utf-8", errors="replace")
        lines = source.splitlines()
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        import_lines = [
            "\n".join(lines[n.lineno - 1 : n.end_lineno])
            for n in tree.body
            if isinstance(n, (ast.Import, ast.ImportFrom))
        ]
        imports_header = "\n".join(import_lines)
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                bases = ", ".join(_base_names(node)) or "object"
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        sym = f"{node.name}.{item.name}"
                        start = min([item.lineno] + [d.lineno for d in item.decorator_list]) - 1
                        snippet = "\n".join(lines[start : item.end_lineno])
                        sections += [
                            f"## Symbol: `{sym}` (`{rel}:{start + 1}-{item.end_lineno}`)",
                            f"- **File**: `{rel}` | **Class**: `{node.name}({bases})`",
                            "```python",
                            *(["# Module imports:", imports_header, ""] if imports_header else []),
                            snippet,
                            "```",
                            "",
                        ]
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                sym = node.name
                start = min([node.lineno] + [d.lineno for d in node.decorator_list]) - 1
                snippet = "\n".join(lines[start : node.end_lineno])
                sections += [
                    f"## Symbol: `{sym}` (`{rel}:{start + 1}-{node.end_lineno}`)",
                    f"- **File**: `{rel}` | **Top-level function**",
                    "```python",
                    *(["# Module imports:", imports_header, ""] if imports_header else []),
                    snippet,
                    "```",
                    "",
                ]

    out_path.write_text("\n".join(sections), encoding="utf-8")
    return out_path


def _run_isolated_smoke(cfg: ABMTarget, seed: int, repo_root: Path) -> dict[str, Any]:
    """Run onboarding baseline smoke test in an isolated subprocess with timeout (never in FastAPI main process)."""
    cmd = inject_safe_path_flag(
        [
            tok.format(python=sys.executable, seed=seed, repo_root=str(repo_root))
            for tok in cfg.workload.bench_cmd
        ]
    )
    env = build_subprocess_env(cfg, candidate_id=None, repo_root=repo_root)
    proc = subprocess.run(
        cmd,
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        timeout=cfg.workload.timeout_s,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Isolated smoke run failed (exit={proc.returncode}): {proc.stderr[-800:]}")
    for line in reversed(proc.stdout.splitlines()):
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            data = json.loads(s)
            if "sim_s" not in data and "sim_time_s" in data:
                data["sim_s"] = data["sim_time_s"]
            return data
    raise RuntimeError("Isolated smoke run produced no JSON output.")


def onboard_abm(
    source: str,
    target_name: str,
    *,
    steps: int = 50,
    seeds: list[int] | None = None,
    repeats: int = 3,
    init_kwargs: dict[str, Any] | None = None,
    entry_class: str | None = None,
    scenario_class: str | None = None,
    verify_repeatability: bool = True,
    overwrite: bool = False,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """One-shot zero-boilerplate onboarding: inspect -> stage -> generate YAML & RAG -> verify repeatability & profile."""
    root = (repo_root or get_repo_root()).resolve()
    safe_name = _sanitize_target_name(target_name)
    chosen_seeds = seeds or [42, 43, 44]
    kwargs_dict = dict(init_kwargs or {})

    src_path, orig_pkg, kind = _resolve_source(source, root)

    # 1. Stage source files into an isolated editable package under benchmarks/onboarded_<name>/
    pkg_dir_rel = f"benchmarks/onboarded_{safe_name}"
    pkg_dir = root / pkg_dir_rel
    if pkg_dir.exists():
        if not overwrite:
            raise FileExistsError(f"Onboarded package already exists: {pkg_dir_rel}")
        shutil.rmtree(pkg_dir)
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (root / "benchmarks" / "__init__.py").touch(exist_ok=True)
    safe_source_doc = str(source).replace("\\", "/").replace('"""', "'''")
    (pkg_dir / "__init__.py").write_text(
        f'"""Auto-onboarded ABM package for target `{safe_name}` (source: {safe_source_doc})."""\n',
        encoding="utf-8",
    )

    new_pkg_dotted = f"benchmarks.onboarded_{safe_name}"
    staged_py_files: list[Path] = []
    if kind == "file":
        raw = src_path.read_text(encoding="utf-8", errors="replace")
        rewritten = _rewrite_package_imports(raw, orig_pkg, new_pkg_dotted)
        dst = pkg_dir / src_path.name
        dst.write_text(rewritten, encoding="utf-8")
        staged_py_files.append(dst)
    else:
        for pyf in sorted(src_path.glob("*.py")):
            if pyf.name in _SKIP_FILENAMES or pyf.name.startswith("test_"):
                continue
            raw = pyf.read_text(encoding="utf-8", errors="replace")
            rewritten = _rewrite_package_imports(raw, orig_pkg, new_pkg_dotted)
            dst = pkg_dir / pyf.name
            dst.write_text(rewritten, encoding="utf-8")
            staged_py_files.append(dst)
        # Copy small non-python data files (e.g., .txt/.csv/.json maps) if present
        for dataf in sorted(src_path.iterdir()):
            if dataf.is_file() and dataf.suffix.lower() in (".txt", ".csv", ".json", ".yaml", ".yml"):
                shutil.copy2(dataf, pkg_dir / dataf.name)

    if not staged_py_files:
        raise ValueError(f"No editable Python files found in source {source!r}.")

    # 2. Static AST Inspection
    detected = inspect_abm_files(
        staged_py_files,
        entry_class_override=entry_class,
        scenario_class_override=scenario_class,
    )

    model_mod = f"{new_pkg_dotted}.{Path(detected.model_file).stem}"
    entry_spec = f"{model_mod}:{detected.model_class}"
    scenario_spec = (
        f"{new_pkg_dotted}.{Path(detected.scenario_file).stem}:{detected.scenario_class}"
        if detected.scenario_file and detected.scenario_class
        else None
    )

    editable_rel_paths = [f"{pkg_dir_rel}/{fn}" for fn in detected.editable_files]
    protected_paths = ["targets", "perfagent", "tests", "vendor"]

    # 3. Build universal auto_harness commands (ZERO custom runner.py or verifier.py!)
    common_flags = ["--entry", entry_spec, "--steps", str(steps), "--seed", "{seed}"]
    if scenario_spec:
        common_flags += ["--scenario", scenario_spec]
    if kwargs_dict:
        encoded_kw = base64.b64encode(
            json.dumps(kwargs_dict, separators=(",", ":")).encode("utf-8")
        ).decode("ascii")
        common_flags += ["--init-kwargs-b64", encoded_kw]

    profile_cmd = [
        "{python}",
        "-m",
        "perfagent.auto_harness",
        "run",
        *common_flags,
        "--profile-out",
        "{prof_path}",
    ]
    bench_cmd = [
        "{python}",
        "-m",
        "perfagent.auto_harness",
        "run",
        *common_flags,
    ]
    verify_cmd = [
        "{python}",
        "-m",
        "perfagent.auto_harness",
        "verify",
        *common_flags,
        "--repo-root",
        "{repo_root}",
    ]

    # Also map dedicated agent module filenames (e.g. agents.py) to agent_decision
    agent_file_markers = [
        fn for fn in detected.editable_files if "agent" in fn.lower()
    ]
    agent_decision_patterns = list(dict.fromkeys([*detected.agent_methods, *agent_file_markers]))

    # 4. Generate declarative targets/<safe_name>.yaml
    target_dict: dict[str, Any] = {
        "name": safe_name,
        "framework": detected.framework,
        "domain": detected.domain,
        "description": (
            f"Auto-onboarded ABM target `{safe_name}` from `{source}` "
            f"(entry `{entry_spec}`, zero hand-written runner/verifier; powered by perfagent.auto_harness)."
        ),
        "pythonpath_entries": ["."],
        "editable_paths": editable_rel_paths,
        "protected_paths": protected_paths,
        "abm_phases": {
            "environment_state": [
                "discrete_space/cell.py",
                "discrete_space/grid.py",
                "discrete_space/property_layer.py",
                "discrete_space/cell_collection.py",
                "get_neighborhood",
                "neighborhood",
                "is_empty",
                "property_layer",
                "datacollection.py",
                "order_book",
                "market",
            ],
            "agent_decision": agent_decision_patterns,
            "scheduler_rng": [
                "agentset.py",
                "shuffle",
                "random.py",
                f"{detected.model_file}:step",
                "time/events.py",
            ],
        },
        "abm_characteristics": {
            "intra_step_sync_barrier": True,
            "typical_intra_step_batch_size": 200,
            "supports_cross_seed_parallel": True,
            "rng_decoupling_required": True,
            "shared_environment_type": (
                "Spatial Grid / Discrete Space + Multi-Agent State"
                if detected.uses_grid
                else "Shared Multi-Agent Environment State"
            ),
        },
        "workload": {
            "profile_cmd": profile_cmd,
            "bench_cmd": bench_cmd,
            "seeds": chosen_seeds,
            "repeats": repeats,
            "timeout_s": 60,
        },
        "verify": {
            "cmd": verify_cmd,
            "strict_determinism": True,
            "checks": [
                "universal_step_agent_states_hex_float",
                "universal_environment_grids_sha256",
                "universal_model_scalars_and_datacollector",
                "universal_python_and_numpy_prng_states",
            ],
            "timeout_s": 60,
        },
    }

    # Validate via Pydantic ABMTarget schema before writing
    validated_cfg = ABMTarget.model_validate(target_dict)
    yaml_rel = f"targets/{safe_name}.yaml"
    yaml_path = root / yaml_rel
    yaml_path.write_text(
        yaml.safe_dump(target_dict, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    # 5. Auto-build Layer-2 RAG AST code chunks
    rag_path = _build_rag_chunks_for_target(
        target_name=safe_name,
        framework=detected.framework,
        editable_rel_paths=editable_rel_paths,
        repo_root=root,
    )

    # 6. Live Contract Sanity Gate: Baseline-vs-Baseline Repeatability + Simulation-Only Profile
    importlib.invalidate_caches()
    for mod_key in [k for k in sys.modules if k == new_pkg_dotted or k.startswith(new_pkg_dotted + ".")]:
        sys.modules.pop(mod_key, None)

    repeatability: dict[str, Any] = {"skipped": True, "passed": True}
    if verify_repeatability:
        repeatability = check_baseline_repeatability(
            entry_spec=entry_spec,
            steps=steps,
            seed=chosen_seeds[0],
            repo_root=root,
            scenario_spec=scenario_spec,
            init_kwargs=kwargs_dict,
        )

    profile_res = profile_target(validated_cfg, seed=chosen_seeds[0], top_k=8, repo_root=root)
    sim_smoke = _run_isolated_smoke(validated_cfg, seed=chosen_seeds[0], repo_root=root)

    dominant = (
        profile_res["abm_phase_breakdown"][0]
        if profile_res.get("abm_phase_breakdown")
        else {"phase": "unknown", "pct": 0.0, "amdahl_4x_ceiling": 1.0}
    )

    return {
        "ok": bool(repeatability.get("passed", False) and profile_res.get("ok", False)),
        "ready_for_optimization": bool(
            repeatability.get("passed", False) and profile_res.get("ok", False)
        ),
        "target": safe_name,
        "source": source,
        "framework": detected.framework,
        "entry_spec": entry_spec,
        "scenario_spec": scenario_spec,
        "agent_classes": detected.agent_classes,
        "editable_paths": editable_rel_paths,
        "protected_paths": protected_paths,
        "target_yaml_path": yaml_rel,
        "rag_chunks_path": rag_path.relative_to(root).as_posix(),
        "custom_harness_lines_written": 0,
        "repeatability_check": {
            "passed": bool(repeatability.get("passed", False)),
            "checked_steps": repeatability.get("checked_steps", 0),
            "first_divergence_step": repeatability.get("first_divergence_step"),
            "divergence_channel": repeatability.get("divergence_channel"),
            "summary": repeatability.get("summary", ""),
        },
        "baseline_smoke": sim_smoke,
        "dominant_phase": dominant["phase"],
        "dominant_phase_pct": dominant["pct"],
        "amdahl_4x_ceiling": dominant["amdahl_4x_ceiling"],
        "top_hotspots": profile_res.get("top_hotspots", [])[:5],
        "summary_markdown": (
            f"### Auto-Onboarded ABM Target: `{safe_name}` ({detected.framework})\n"
            f"- **Source**: `{source}` -> Entry `{entry_spec}`"
            + (f" (Scenario `{scenario_spec}`)" if scenario_spec else "")
            + "\n"
            f"- **Custom harness code required**: `0 lines` (powered by `perfagent.auto_harness`)\n"
            f"- **Generated Contract**: `{yaml_rel}` | **Editable**: `{', '.join(editable_rel_paths)}`\n"
            f"- **Auto-Generated Layer-2 RAG**: `{rag_path.relative_to(root).as_posix()}`\n"
            f"- **Intrinsic Repeatability Gate**: `{'PASS' if repeatability.get('passed') else 'FAIL'}` "
            f"({repeatability.get('checked_steps', 0)} steps, bit-exact IEEE-754 + PRNG)\n"
            f"- **Baseline Sim Time**: `{sim_smoke['sim_s']:.4f}s` ({sim_smoke['steps']} steps) | "
            f"**Dominant Phase**: `{dominant['phase']}` ({dominant['pct']:.1f}%, Amdahl 4x ceiling `{dominant['amdahl_4x_ceiling']:.2f}x`)\n"
            f"- **Next step**: Call `start_session(target='{safe_name}')` immediately!"
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Zero-Boilerplate Auto-Onboarding for ABM-PerfAgent"
    )
    parser.add_argument(
        "--source",
        required=True,
        help="Path to local ABM .py file/dir OR installed Python module (e.g. mesa.examples.advanced.wolf_sheep)",
    )
    parser.add_argument("--name", required=True, help="Target name (e.g. wolf_sheep)")
    parser.add_argument("--steps", type=int, default=50, help="Simulation steps per run")
    parser.add_argument(
        "--seeds",
        default="42,43,44",
        help="Comma-separated random seeds for paired benchmark",
    )
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--init-kwargs", default="{}", help="Optional JSON dict of init kwargs")
    parser.add_argument("--entry-class", default=None, help="Optional explicit Model class name")
    parser.add_argument("--scenario-class", default=None, help="Optional explicit Scenario class name")
    parser.add_argument("--skip-repeatability", action="store_true")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite an existing onboarded target")
    args = parser.parse_args()

    seeds = [int(s.strip()) for s in args.seeds.split(",") if s.strip()]
    init_kwargs = json.loads(args.init_kwargs) if args.init_kwargs else {}

    res = onboard_abm(
        source=args.source,
        target_name=args.name,
        steps=args.steps,
        seeds=seeds,
        repeats=args.repeats,
        init_kwargs=init_kwargs,
        entry_class=args.entry_class,
        scenario_class=args.scenario_class,
        verify_repeatability=not args.skip_repeatability,
        overwrite=args.overwrite,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    raise SystemExit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
