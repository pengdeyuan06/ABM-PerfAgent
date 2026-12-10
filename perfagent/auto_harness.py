"""Universal Zero-Boilerplate ABM Runner & Step-by-Step Determinism Verifier.

Eliminates the need for users to hand-write `runner.py` or `verifier.py` when
onboarding a new Python ABM repository (Mesa 3.x models, Scenario-based models,
or standalone Python step-based simulations).

CLI usage (invoked automatically by auto-generated `targets/<name>.yaml`):
    python -P -m perfagent.auto_harness run --entry mod:Cls --steps 50 --seed 42 [--profile-out out.prof]
    python -P -m perfagent.auto_harness verify --entry mod:Cls --steps 50 --seed 42 --repo-root .
    python -P -m perfagent.auto_harness check-determinism --entry mod:Cls --steps 50 --seed 42
"""

from __future__ import annotations

import argparse
import base64
import cProfile
import hashlib
import importlib
import inspect
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None  # type: ignore[assignment]

_SKIP = object()

_IGNORED_AGENT_ATTRS = frozenset(
    {
        "model",
        "random",
        "rng",
        "cell",
        "pos",
        "unique_id",
        "agent_id",
        "id",
    }
)

_IGNORED_MODEL_ATTRS = frozenset(
    {
        "agents",
        "agents_by_type",
        "grid",
        "space",
        "datacollector",
        "random",
        "rng",
        "scenario",
        "schedule",
        "description",
    }
)


def _import_symbol(spec: str) -> Any:
    """Import `module.submod:SymbolName`."""
    if ":" not in spec:
        raise ValueError(f"Expected 'module:Symbol' entrypoint, got {spec!r}")
    mod_name, sym_name = spec.split(":", 1)
    mod = importlib.import_module(mod_name)
    obj: Any = mod
    for part in sym_name.split("."):
        obj = getattr(obj, part)
    return obj


def _seed_global_rngs(seed: int) -> None:
    random.seed(seed)
    if np is not None:
        np.random.seed(seed)


def _instantiate_model(
    entry_spec: str,
    seed: int,
    scenario_spec: str | None = None,
    init_kwargs: dict[str, Any] | None = None,
) -> Any:
    """Deterministically instantiate a Mesa Model, Scenario-based Model, or generic Python ABM."""
    _seed_global_rngs(seed)
    kwargs = dict(init_kwargs or {})
    cls = _import_symbol(entry_spec)

    if scenario_spec:
        scen_cls = _import_symbol(scenario_spec)
        scen_params = _get_init_params(scen_cls)
        scen_kwargs = dict(kwargs)
        if "rng" in scen_params or _accepts_var_keyword(scen_cls):
            scen_kwargs.setdefault("rng", seed)
        elif "seed" in scen_params:
            scen_kwargs.setdefault("seed", seed)
        scenario = scen_cls(**scen_kwargs)
        return cls(scenario=scenario)

    params = _get_init_params(cls)
    has_var_kw = _accepts_var_keyword(cls)
    call_kwargs = dict(kwargs)
    if "rng" in params:
        call_kwargs.setdefault("rng", seed)
    elif "seed" in params:
        call_kwargs.setdefault("seed", seed)
    elif has_var_kw and "rng" not in call_kwargs and "seed" not in call_kwargs:
        # Try rng first (Mesa 3.x convention), fallback gracefully if rejected
        try:
            return cls(rng=seed, **call_kwargs)
        except TypeError:
            pass
    return cls(**call_kwargs)


def _get_init_params(obj: Any) -> set[str]:
    try:
        sig = inspect.signature(obj)
        return set(sig.parameters.keys())
    except (TypeError, ValueError):
        return set()


def _accepts_var_keyword(obj: Any) -> bool:
    try:
        sig = inspect.signature(obj)
        return any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )
    except (TypeError, ValueError):
        return False


def _canonicalize(val: Any, depth: int = 0) -> Any:
    """Convert arbitrary Python/NumPy values into deterministic, bit-exact JSON-safe forms.

    Floats are encoded via `float.hex()` to catch even 1-ULP IEEE-754 butterfly-effect drift.
    Unserializable object references (carrying process-dependent memory addresses) return `_SKIP`.
    """
    if val is None:
        return None
    if isinstance(val, bool) or (np is not None and isinstance(val, np.bool_)):
        return bool(val)
    if isinstance(val, int) or (np is not None and isinstance(val, np.integer)):
        return int(val)
    if isinstance(val, float) or (np is not None and isinstance(val, np.floating)):
        f = float(val)
        if math.isnan(f):
            return "float:nan"
        if math.isinf(f):
            return "float:+inf" if f > 0 else "float:-inf"
        # Normalize -0.0 and +0.0 identically only if exact; keep sign via hex!
        return f.hex()
    if isinstance(val, str):
        return val
    if isinstance(val, (bytes, bytearray)):
        return f"bytes:{len(val)}:{hashlib.sha256(bytes(val)).hexdigest()[:32]}"
    if np is not None and isinstance(val, np.ndarray):
        arr_bytes = np.ascontiguousarray(val).tobytes()
        digest = hashlib.sha256(arr_bytes).hexdigest()[:32]
        return f"ndarray:{list(val.shape)}:{val.dtype.str}:{digest}"
    if depth >= 3:
        return _SKIP
    if isinstance(val, (list, tuple)):
        items = []
        for x in val:
            cx = _canonicalize(x, depth + 1)
            if cx is not _SKIP:
                items.append(cx)
        if len(items) > 256:
            blob = json.dumps(items, separators=(",", ":")).encode("utf-8")
            return f"seq:{len(items)}:{hashlib.sha256(blob).hexdigest()[:32]}"
        return items
    if isinstance(val, dict):
        pairs = []
        for k, v in val.items():
            ck = _canonicalize(k, depth + 1)
            cv = _canonicalize(v, depth + 1)
            if ck is not _SKIP and cv is not _SKIP:
                pairs.append([str(ck), cv])
        pairs.sort(key=lambda p: p[0])
        if len(pairs) > 256:
            blob = json.dumps(pairs, separators=(",", ":")).encode("utf-8")
            return f"dict:{len(pairs)}:{hashlib.sha256(blob).hexdigest()[:32]}"
        return pairs
    if isinstance(val, (set, frozenset)):
        items = []
        for x in val:
            cx = _canonicalize(x, depth + 1)
            if cx is not _SKIP:
                items.append(cx)
        items.sort(key=lambda item: json.dumps(item, separators=(",", ":")))
        return items
    # Spatial Cell objects (e.g., Mesa Cell) carry a deterministic `.coordinate`
    coord = getattr(val, "coordinate", None)
    if coord is not None and not callable(coord):
        cc = _canonicalize(coord, depth + 1)
        if cc is not _SKIP:
            return ["cell", cc]
    return _SKIP


def _extract_agent_coord(agent: Any) -> Any:
    cell = getattr(agent, "cell", None)
    if cell is not None:
        coord = getattr(cell, "coordinate", None)
        if coord is not None:
            return _canonicalize(coord)
    pos = getattr(agent, "pos", None)
    if pos is not None:
        return _canonicalize(pos)
    return None


def _snapshot_agents(model: Any) -> tuple[int, list[Any]]:
    agents_obj = getattr(model, "agents", None)
    if agents_obj is None:
        return 0, []
    try:
        agent_list = list(agents_obj)
    except TypeError:
        return 0, []

    rows: list[tuple[str, Any, Any, list[Any]]] = []
    for idx, a in enumerate(agent_list):
        cls_name = type(a).__name__
        raw_uid = getattr(a, "unique_id", getattr(a, "agent_id", getattr(a, "id", idx)))
        uid = _canonicalize(raw_uid)
        coord = _extract_agent_coord(a)
        attrs: list[Any] = []
        a_dict = getattr(a, "__dict__", {})
        for k in sorted(a_dict.keys()):
            if k.startswith("_") or k in _IGNORED_AGENT_ATTRS:
                continue
            cv = _canonicalize(a_dict[k], depth=0)
            if cv is not _SKIP:
                attrs.append([k, cv])
        rows.append((cls_name, uid, coord, attrs))

    rows.sort(key=lambda r: (r[0], str(r[1])))
    return len(rows), [list(r) for r in rows]


def _snapshot_grids(model: Any) -> dict[str, str]:
    grids: dict[str, str] = {}
    if np is None:
        return grids

    # 1. Mesa PropertyLayers on grid/space
    for container_name in ("grid", "space"):
        container = getattr(model, container_name, None)
        if container is None:
            continue
        for pl_attr in ("_mesa_property_layers", "property_layers"):
            layers = getattr(container, pl_attr, None)
            if isinstance(layers, dict):
                for lname in sorted(layers.keys()):
                    layer = layers[lname]
                    data = getattr(layer, "data", None)
                    if isinstance(data, np.ndarray):
                        digest = hashlib.sha256(
                            np.ascontiguousarray(data).tobytes()
                        ).hexdigest()
                        grids[f"{container_name}.property_layer.{lname}"] = digest
        # Public ndarray attributes directly on grid/space
        c_dict = getattr(container, "__dict__", {})
        for k in sorted(c_dict.keys()):
            if k.startswith("_"):
                continue
            v = c_dict[k]
            if isinstance(v, np.ndarray):
                grids[f"{container_name}.{k}"] = hashlib.sha256(
                    np.ascontiguousarray(v).tobytes()
                ).hexdigest()

    # 2. Public ndarray attributes directly on model (skip _private optimization buffers)
    m_dict = getattr(model, "__dict__", {})
    for k in sorted(m_dict.keys()):
        if k.startswith("_"):
            continue
        v = m_dict[k]
        if isinstance(v, np.ndarray):
            grids[f"model.{k}"] = hashlib.sha256(
                np.ascontiguousarray(v).tobytes()
            ).hexdigest()

    return grids


def _snapshot_datacollector(model: Any) -> dict[str, Any]:
    dc = getattr(model, "datacollector", None)
    if dc is None:
        return {}
    model_vars = getattr(dc, "model_vars", None)
    if not isinstance(model_vars, dict):
        return {}
    out: dict[str, Any] = {}
    for k in sorted(model_vars.keys()):
        series = model_vars[k]
        if isinstance(series, list) and series:
            cv = _canonicalize(series[-1])
            if cv is not _SKIP:
                out[str(k)] = cv
    return out


def _snapshot_model_scalars(model: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    m_dict = getattr(model, "__dict__", {})
    for k in sorted(m_dict.keys()):
        if k.startswith("_") or k in _IGNORED_MODEL_ATTRS:
            continue
        v = m_dict[k]
        if np is not None and isinstance(v, np.ndarray):
            continue  # Captured in environment_grids_sha256
        cv = _canonicalize(v, depth=0)
        if cv is not _SKIP:
            out[k] = cv
    return out


def _snapshot_rngs(model: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    out["py_global"] = hashlib.sha256(
        repr(random.getstate()).encode("utf-8")
    ).hexdigest()[:32]
    if np is not None:
        np_state = np.random.get_state()
        np_repr = (
            np_state[0],
            np.ascontiguousarray(np_state[1]).tobytes().hex(),
            int(np_state[2]),
            int(np_state[3]),
            float(np_state[4]).hex(),
        )
        out["np_global"] = hashlib.sha256(
            repr(np_repr).encode("utf-8")
        ).hexdigest()[:32]

    m_random = getattr(model, "random", None)
    if m_random is not None and hasattr(m_random, "getstate"):
        out["model_random"] = hashlib.sha256(
            repr(m_random.getstate()).encode("utf-8")
        ).hexdigest()[:32]

    m_rng = getattr(model, "rng", None)
    if m_rng is not None and hasattr(m_rng, "bit_generator"):
        out["model_rng"] = hashlib.sha256(
            repr(m_rng.bit_generator.state).encode("utf-8")
        ).hexdigest()[:32]

    return out


def universal_snapshot(model: Any) -> dict[str, Any]:
    """Capture complete, bit-exact, process-independent state snapshot of any ABM."""
    agent_count, agents_state = _snapshot_agents(model)
    return {
        "running": bool(getattr(model, "running", True)),
        "agent_count": agent_count,
        "agents_state": agents_state,
        "environment_grids_sha256": _snapshot_grids(model),
        "datacollector_last_row": _snapshot_datacollector(model),
        "model_scalars": _snapshot_model_scalars(model),
        "rng_state": _snapshot_rngs(model),
    }


def run_simulation(
    entry_spec: str,
    steps: int,
    seed: int,
    scenario_spec: str | None = None,
    init_kwargs: dict[str, Any] | None = None,
    profile_out: str | None = None,
) -> dict[str, Any]:
    """Run trace-free timed simulation (with optional simulation-only cProfile)."""
    t_total_start = time.perf_counter()
    model = _instantiate_model(entry_spec, seed, scenario_spec, init_kwargs)
    t_sim_start = time.perf_counter()

    actual_steps = 0
    if profile_out:
        profiler = cProfile.Profile()
        profiler.enable()
        for _ in range(steps):
            if getattr(model, "running", True) is False:
                break
            model.step()
            actual_steps += 1
        profiler.disable()
        Path(profile_out).parent.mkdir(parents=True, exist_ok=True)
        profiler.dump_stats(profile_out)
    else:
        for _ in range(steps):
            if getattr(model, "running", True) is False:
                break
            model.step()
            actual_steps += 1

    t_end = time.perf_counter()
    sim_t = round(t_end - t_sim_start, 6)
    tot_t = round(t_end - t_total_start, 6)
    return {
        "seed": seed,
        "steps": actual_steps,
        "sim_time_s": sim_t,
        "total_time_s": tot_t,
        "sim_s": sim_t,
        "total_s": tot_t,
        "setup_s": round(t_sim_start - t_total_start, 6),
    }


def collect_trace(
    entry_spec: str,
    steps: int,
    seed: int,
    scenario_spec: str | None = None,
    init_kwargs: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Collect step-by-step bit-exact snapshots across 1..steps."""
    model = _instantiate_model(entry_spec, seed, scenario_spec, init_kwargs)
    trace: list[dict[str, Any]] = []
    for _ in range(steps):
        if getattr(model, "running", True) is False:
            break
        model.step()
        trace.append(universal_snapshot(model))
    return trace


def _run_clean_baseline_trace(
    entry_spec: str,
    steps: int,
    seed: int,
    repo_root: Path,
    scenario_spec: str | None = None,
    init_kwargs: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Run baseline trace in a fresh subprocess with ONLY repo_root on PYTHONPATH (no candidate overlay)."""
    with tempfile.NamedTemporaryFile(
        prefix="perfagent_ref_", suffix=".json", delete=False
    ) as tmp:
        out_path = Path(tmp.name)

    cmd = [
        sys.executable,
        "-P",
        "-m",
        "perfagent.auto_harness",
        "trace",
        "--entry",
        entry_spec,
        "--steps",
        str(steps),
        "--seed",
        str(seed),
        "--out",
        str(out_path),
    ]
    if scenario_spec:
        cmd += ["--scenario", scenario_spec]
    if init_kwargs:
        cmd += ["--init-kwargs", json.dumps(init_kwargs)]

    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root.resolve())
    env["PYTHONHASHSEED"] = "0"

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(repo_root),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Baseline reference trace failed (exit={proc.returncode}): "
                f"{(proc.stderr or proc.stdout)[-1000:]}"
            )
        return json.loads(out_path.read_text(encoding="utf-8"))
    finally:
        out_path.unlink(missing_ok=True)


def _describe_agent_mismatch(ref_agents: list[Any], cand_agents: list[Any]) -> str:
    if len(ref_agents) != len(cand_agents):
        return f"agent_count diverged: ref={len(ref_agents)} vs cand={len(cand_agents)}"
    for ra, ca in zip(ref_agents, cand_agents):
        if ra != ca:
            return f"first mismatching agent: ref={str(ra)[:220]} | cand={str(ca)[:220]}"
    return "agents_state differed"


def compare_traces(
    ref_trace: list[dict[str, Any]],
    cand_trace: list[dict[str, Any]],
    entry_spec: str,
) -> dict[str, Any]:
    """Compare two step-by-step traces and pinpoint exact first_divergence_step & channel."""
    channels = (
        "running",
        "agent_count",
        "datacollector_last_row",
        "model_scalars",
        "environment_grids_sha256",
        "agents_state",
        "rng_state",
    )
    n_min = min(len(ref_trace), len(cand_trace))
    for idx in range(n_min):
        step_num = idx + 1
        r_snap = ref_trace[idx]
        c_snap = cand_trace[idx]
        for ch in channels:
            if r_snap.get(ch) != c_snap.get(ch):
                if ch == "agents_state":
                    extra = _describe_agent_mismatch(r_snap[ch], c_snap[ch])
                else:
                    extra = f"ref={str(r_snap.get(ch))[:220]} | cand={str(c_snap.get(ch))[:220]}"
                return {
                    "passed": False,
                    "checked_steps": step_num,
                    "first_divergence_step": step_num,
                    "divergence_channel": ch,
                    "divergence_detail": (
                        f"At simulation step {step_num}, channel `{ch}` diverged on `{entry_spec}`! {extra}"
                    ),
                    "rng_matched": r_snap.get("rng_state") == c_snap.get("rng_state"),
                    "summary": f"Butterfly-effect divergence at step {step_num} in `{ch}`.",
                }

    if len(ref_trace) != len(cand_trace):
        div_step = n_min + 1
        return {
            "passed": False,
            "checked_steps": div_step,
            "first_divergence_step": div_step,
            "divergence_channel": "step_count",
            "divergence_detail": (
                f"Simulation stopped at different step counts: ref={len(ref_trace)} vs cand={len(cand_trace)}"
            ),
            "rng_matched": False,
            "summary": f"Step count mismatch: ref={len(ref_trace)} vs cand={len(cand_trace)}.",
        }

    final = ref_trace[-1] if ref_trace else {}
    rng_str = json.dumps(final.get("rng_state", {}), sort_keys=True)
    rng_prefix = hashlib.sha256(rng_str.encode("utf-8")).hexdigest()[:16]
    return {
        "passed": True,
        "checked_steps": len(ref_trace),
        "first_divergence_step": None,
        "divergence_channel": None,
        "divergence_detail": None,
        "rng_matched": True,
        "metrics": {
            "final_agent_count": final.get("agent_count", 0),
            "grid_layers_checked": len(final.get("environment_grids_sha256", {})),
            "datacollector_reporters": list(final.get("datacollector_last_row", {}).keys()),
            "final_rng_prefix": rng_prefix,
        },
        "summary": (
            f"100% deterministic match on `{entry_spec}` across all {len(ref_trace)} steps "
            f"(final_agents={final.get('agent_count', 0)}, "
            f"grids={len(final.get('environment_grids_sha256', {}))}, "
            "bit-exact IEEE-754 agent/model states & Python+NumPy PRNG states identical)."
        ),
    }


def verify_against_baseline(
    entry_spec: str,
    steps: int,
    seed: int,
    repo_root: Path,
    scenario_spec: str | None = None,
    init_kwargs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare current process (candidate overlay) vs isolated clean baseline subprocess."""
    ref_trace = _run_clean_baseline_trace(
        entry_spec=entry_spec,
        steps=steps,
        seed=seed,
        repo_root=repo_root,
        scenario_spec=scenario_spec,
        init_kwargs=init_kwargs,
    )
    cand_trace = collect_trace(
        entry_spec=entry_spec,
        steps=steps,
        seed=seed,
        scenario_spec=scenario_spec,
        init_kwargs=init_kwargs,
    )
    return compare_traces(ref_trace, cand_trace, entry_spec=entry_spec)


def check_baseline_repeatability(
    entry_spec: str,
    steps: int,
    seed: int,
    repo_root: Path,
    scenario_spec: str | None = None,
    init_kwargs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run baseline twice in two clean subprocesses to verify intrinsic repeatability."""
    trace_a = _run_clean_baseline_trace(
        entry_spec, steps, seed, repo_root, scenario_spec, init_kwargs
    )
    trace_b = _run_clean_baseline_trace(
        entry_spec, steps, seed, repo_root, scenario_spec, init_kwargs
    )
    return compare_traces(trace_a, trace_b, entry_spec=entry_spec)


def main() -> None:
    parser = argparse.ArgumentParser(description="ABM-PerfAgent Universal Auto-Harness")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def _add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--entry", required=True, help="module:Class entrypoint")
        p.add_argument("--scenario", default=None, help="Optional module:ScenarioClass")
        p.add_argument("--steps", type=int, default=50)
        p.add_argument("--seed", type=int, default=42)
        p.add_argument("--init-kwargs", default="{}", help="JSON dict of constructor kwargs")
        p.add_argument("--init-kwargs-b64", default="", help="Base64-encoded JSON dict of constructor kwargs")

    p_run = sub.add_parser("run")
    _add_common(p_run)
    p_run.add_argument("--profile-out", default=None)

    p_trace = sub.add_parser("trace")
    _add_common(p_trace)
    p_trace.add_argument("--out", required=True)

    p_verify = sub.add_parser("verify")
    _add_common(p_verify)
    p_verify.add_argument("--repo-root", required=True)

    p_check = sub.add_parser("check-determinism")
    _add_common(p_check)
    p_check.add_argument("--repo-root", required=True)

    args = parser.parse_args()
    if args.init_kwargs_b64:
        init_kwargs = json.loads(base64.b64decode(args.init_kwargs_b64).decode("utf-8"))
    else:
        init_kwargs = json.loads(args.init_kwargs) if args.init_kwargs else {}

    if args.cmd == "run":
        res = run_simulation(
            entry_spec=args.entry,
            steps=args.steps,
            seed=args.seed,
            scenario_spec=args.scenario,
            init_kwargs=init_kwargs,
            profile_out=args.profile_out,
        )
        print(json.dumps(res, ensure_ascii=False))
        return

    if args.cmd == "trace":
        trace = collect_trace(
            entry_spec=args.entry,
            steps=args.steps,
            seed=args.seed,
            scenario_spec=args.scenario,
            init_kwargs=init_kwargs,
        )
        Path(args.out).write_text(json.dumps(trace, ensure_ascii=False), encoding="utf-8")
        return

    if args.cmd == "verify":
        verdict = verify_against_baseline(
            entry_spec=args.entry,
            steps=args.steps,
            seed=args.seed,
            repo_root=Path(args.repo_root),
            scenario_spec=args.scenario,
            init_kwargs=init_kwargs,
        )
        print(json.dumps(verdict, ensure_ascii=False))
        raise SystemExit(0 if verdict["passed"] else 1)

    if args.cmd == "check-determinism":
        verdict = check_baseline_repeatability(
            entry_spec=args.entry,
            steps=args.steps,
            seed=args.seed,
            repo_root=Path(args.repo_root),
            scenario_spec=args.scenario,
            init_kwargs=init_kwargs,
        )
        print(json.dumps(verdict, ensure_ascii=False))
        raise SystemExit(0 if verdict["passed"] else 1)


if __name__ == "__main__":
    main()
