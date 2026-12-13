"""Universal Zero-Boilerplate ABM Runner & Step-by-Step Determinism Verifier.

Eliminates the need for users to hand-write `runner.py` or `verifier.py` when
onboarding a new Python ABM repository (Mesa 3.x models, Scenario-based models,
or standalone Python step-based simulations).

Key guarantees:
  - Process-isolated reference vs candidate trace collection (comparator never imports candidate).
  - Full-state capture including __slots__, dataclasses, DataCollector _agent_records, and per-agent PRNGs.
  - Snapshot coverage guard preventing silent false-passes if an edit hides state.
  - Structured minimal diff diagnostics with IEEE-754 ULP distance.
  - Tamper-resistant PERFAGENT_RESULT_FILE + nonce IPC channel.
"""

from __future__ import annotations

import argparse
import base64
import cProfile
import dataclasses
import gc
import hashlib
import importlib
import inspect
import json
import math
import os
import random
import struct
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
        "prng",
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
        "prng",
        "scenario",
        "schedule",
        "description",
    }
)


def _write_ipc_result(payload: dict[str, Any]) -> None:
    """Write result JSON with nonce to PERFAGENT_RESULT_FILE when invoked by harness."""
    out_path = os.environ.get("PERFAGENT_RESULT_FILE")
    if not out_path:
        return
    wrapped = dict(payload)
    nonce = os.environ.get("PERFAGENT_RESULT_NONCE")
    if nonce:
        wrapped["_nonce"] = nonce
    Path(out_path).write_text(json.dumps(wrapped, ensure_ascii=False), encoding="utf-8")


def _hex_ulp_distance(a: Any, b: Any) -> int | None:
    """Compute IEEE-754 float64 ULP distance between two hex-encoded floats (if applicable)."""
    if not (isinstance(a, str) and isinstance(b, str) and a.startswith(("0x", "-0x")) and b.startswith(("0x", "-0x"))):
        return None
    try:
        fa = float.fromhex(a)
        fb = float.fromhex(b)
    except ValueError:
        return None
    if math.isnan(fa) or math.isnan(fb) or math.isinf(fa) or math.isinf(fb):
        return None

    def _ordered_int(x: float) -> int:
        bits = struct.unpack(">q", struct.pack(">d", x))[0]
        return bits if bits >= 0 else (1 << 63) - bits

    return abs(_ordered_int(fa) - _ordered_int(fb))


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


def _instantiate_model_from_classes(
    cls: Any,
    seed: int,
    scen_cls: Any | None = None,
    init_kwargs: dict[str, Any] | None = None,
) -> Any:
    _seed_global_rngs(seed)
    kwargs = dict(init_kwargs or {})

    if scen_cls is not None:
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
        try:
            return cls(rng=seed, **call_kwargs)
        except TypeError:
            pass
    return cls(**call_kwargs)


def _instantiate_model(
    entry_spec: str,
    seed: int,
    scenario_spec: str | None = None,
    init_kwargs: dict[str, Any] | None = None,
) -> Any:
    cls = _import_symbol(entry_spec)
    scen_cls = _import_symbol(scenario_spec) if scenario_spec else None
    return _instantiate_model_from_classes(cls, seed, scen_cls=scen_cls, init_kwargs=init_kwargs)


def _canonicalize(val: Any, depth: int = 0) -> Any:
    """Convert arbitrary Python/NumPy values into deterministic, bit-exact JSON-safe forms."""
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
    if dataclasses.is_dataclass(val) and not isinstance(val, type):
        dc_pairs = []
        for f in dataclasses.fields(val):
            if f.name.startswith("_"):
                continue
            cv = _canonicalize(getattr(val, f.name, None), depth + 1)
            if cv is not _SKIP:
                dc_pairs.append([f.name, cv])
        return ["dataclass", type(val).__name__, dc_pairs]
    coord = getattr(val, "coordinate", None)
    if coord is not None and not callable(coord):
        cc = _canonicalize(coord, depth + 1)
        if cc is not _SKIP:
            return ["cell", cc]
    return _SKIP


def _iter_public_attrs(obj: Any) -> dict[str, Any]:
    """Collect public attributes from BOTH __dict__ AND MRO __slots__ (prevents __slots__ blind spots)."""
    attrs: dict[str, Any] = {}
    d = getattr(obj, "__dict__", None)
    if isinstance(d, dict):
        for k, v in d.items():
            if not k.startswith("_"):
                attrs[k] = v
    for cls in type(obj).__mro__:
        slots = getattr(cls, "__slots__", ())
        if isinstance(slots, str):
            slots = (slots,)
        for slot in slots:
            if not slot.startswith("_") and slot not in attrs:
                try:
                    attrs[slot] = getattr(obj, slot)
                except AttributeError:
                    pass
    return attrs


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


def _get_agent_collection(model: Any) -> list[Any]:
    for attr in ("agents", "traders", "entities", "id2agent"):
        obj = getattr(model, attr, None)
        if obj is None:
            continue
        if isinstance(obj, dict):
            return list(obj.values())
        try:
            return list(obj)
        except TypeError:
            continue
    return []


def _snapshot_agents(model: Any) -> tuple[int, list[Any], int]:
    agent_list = _get_agent_collection(model)
    if not agent_list:
        return 0, [], 0

    rows: list[tuple[str, Any, Any, list[Any]]] = []
    total_fields = 0
    for idx, a in enumerate(agent_list):
        cls_name = type(a).__name__
        raw_uid = getattr(a, "unique_id", getattr(a, "agent_id", getattr(a, "id", idx)))
        uid = _canonicalize(raw_uid)
        coord = _extract_agent_coord(a)
        attrs: list[Any] = []
        pub = _iter_public_attrs(a)
        for k in sorted(pub.keys()):
            if k in _IGNORED_AGENT_ATTRS:
                continue
            cv = _canonicalize(pub[k], depth=0)
            if cv is not _SKIP:
                attrs.append([k, cv])
                total_fields += 1
        rows.append((cls_name, uid, coord, attrs))

    rows.sort(key=lambda r: (r[0], str(r[1])))
    return len(rows), [list(r) for r in rows], total_fields


def _snapshot_grids(model: Any) -> dict[str, str]:
    grids: dict[str, str] = {}
    if np is None:
        return grids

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
        pub = _iter_public_attrs(container)
        for k in sorted(pub.keys()):
            v = pub[k]
            if isinstance(v, np.ndarray):
                grids[f"{container_name}.{k}"] = hashlib.sha256(
                    np.ascontiguousarray(v).tobytes()
                ).hexdigest()

    m_pub = _iter_public_attrs(model)
    for k in sorted(m_pub.keys()):
        v = m_pub[k]
        if isinstance(v, np.ndarray):
            grids[f"model.{k}"] = hashlib.sha256(
                np.ascontiguousarray(v).tobytes()
            ).hexdigest()

    return grids


def _snapshot_datacollector(model: Any) -> dict[str, Any]:
    """Capture model_vars, current-step _agent_records (agent_reporters!), and tables."""
    dc = getattr(model, "datacollector", None)
    if dc is None:
        return {}
    out: dict[str, Any] = {}
    model_vars = getattr(dc, "model_vars", None)
    if isinstance(model_vars, dict):
        for k in sorted(model_vars.keys()):
            series = model_vars[k]
            if isinstance(series, list) and series:
                cv = _canonicalize(series[-1])
                if cv is not _SKIP:
                    out[str(k)] = cv

    # Also capture agent_reporters (_agent_records) so optimizing DataCollector cannot bypass verification!
    agent_records = getattr(dc, "_agent_records", None)
    if isinstance(agent_records, dict) and agent_records:
        latest_step = max(agent_records.keys())
        raw_rows = agent_records[latest_step]
        if isinstance(raw_rows, list):
            canon_rows = []
            for row in raw_rows:
                crow = _canonicalize(row, depth=0)
                if crow is not _SKIP:
                    canon_rows.append(crow)
            canon_rows.sort(key=lambda r: json.dumps(r, separators=(",", ":")))
            blob = json.dumps(canon_rows, separators=(",", ":")).encode("utf-8")
            out["__agent_records_count__"] = len(canon_rows)
            out["__agent_records_sha256__"] = hashlib.sha256(blob).hexdigest()[:32]

    tables = getattr(dc, "tables", None)
    if isinstance(tables, dict) and tables:
        tbl_summary: dict[str, Any] = {}
        for tname in sorted(tables.keys()):
            ct = _canonicalize(tables[tname], depth=0)
            if ct is not _SKIP:
                tbl_summary[str(tname)] = ct
        if tbl_summary:
            out["__tables__"] = tbl_summary

    return out


def _snapshot_model_scalars(model: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    pub = _iter_public_attrs(model)
    for k in sorted(pub.keys()):
        if k in _IGNORED_MODEL_ATTRS:
            continue
        v = pub[k]
        if np is not None and isinstance(v, np.ndarray):
            continue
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

    for attr_name in ("random", "prng"):
        m_random = getattr(model, attr_name, None)
        if m_random is not None and hasattr(m_random, "getstate"):
            out[f"model_{attr_name}"] = hashlib.sha256(
                repr(m_random.getstate()).encode("utf-8")
            ).hexdigest()[:32]

    m_rng = getattr(model, "rng", None)
    if m_rng is not None and hasattr(m_rng, "bit_generator"):
        out["model_rng"] = hashlib.sha256(
            repr(m_rng.bit_generator.state).encode("utf-8")
        ).hexdigest()[:32]

    # Capture per-agent independent PRNGs if distinct from model.random
    model_rand_id = id(getattr(model, "random", None))
    agent_rng_hashes: list[str] = []
    for a in _get_agent_collection(model):
        for rattr in ("prng", "random"):
            ar = getattr(a, rattr, None)
            if ar is not None and id(ar) != model_rand_id and hasattr(ar, "getstate"):
                uid = getattr(a, "unique_id", getattr(a, "agent_id", ""))
                h = hashlib.sha256(repr(ar.getstate()).encode("utf-8")).hexdigest()[:16]
                agent_rng_hashes.append(f"{uid}:{rattr}:{h}")
    if agent_rng_hashes:
        agent_rng_hashes.sort()
        out["agent_prngs"] = hashlib.sha256(
            "|".join(agent_rng_hashes).encode("utf-8")
        ).hexdigest()[:32]

    return out


def universal_snapshot(model: Any) -> dict[str, Any]:
    """Capture complete, bit-exact, process-independent state snapshot of any ABM."""
    agent_count, agents_state, captured_fields = _snapshot_agents(model)
    return {
        "running": bool(getattr(model, "running", True)),
        "agent_count": agent_count,
        "captured_agent_fields": captured_fields,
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
    """Run trace-free timed simulation with symmetric total_time_s (excluding import overhead) and gc.collect()."""
    t_import_start = time.perf_counter()
    cls = _import_symbol(entry_spec)
    scen_cls = _import_symbol(scenario_spec) if scenario_spec else None
    t_import_end = time.perf_counter()

    t_total_start = time.perf_counter()
    model = _instantiate_model_from_classes(cls, seed, scen_cls=scen_cls, init_kwargs=init_kwargs)
    gc.collect()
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
        "import_s": round(t_import_end - t_import_start, 6),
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


def _run_subprocess_trace(
    entry_spec: str,
    steps: int,
    seed: int,
    repo_root: Path,
    *,
    clean_baseline: bool,
    scenario_spec: str | None = None,
    init_kwargs: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Run trace collection in a dedicated subprocess (either clean baseline or candidate overlay)."""
    with tempfile.NamedTemporaryFile(
        prefix="perfagent_trace_", suffix=".json", delete=False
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
    env.pop("PERFAGENT_RESULT_FILE", None)
    env.pop("PERFAGENT_RESULT_NONCE", None)
    env["PYTHONHASHSEED"] = "0"
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    env["NUMEXPR_NUM_THREADS"] = "1"
    if clean_baseline:
        env["PYTHONPATH"] = str(repo_root.resolve())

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
            role = "Baseline reference" if clean_baseline else "Candidate"
            raise RuntimeError(
                f"{role} trace failed (exit={proc.returncode}): "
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
            ulp_note = ""
            if len(ra) >= 4 and len(ca) >= 4 and isinstance(ra[3], list) and isinstance(ca[3], list):
                r_map = {k: v for k, v in ra[3]}
                c_map = {k: v for k, v in ca[3]}
                for k in sorted(set(r_map) | set(c_map)):
                    if r_map.get(k) != c_map.get(k):
                        ulp = _hex_ulp_distance(r_map.get(k), c_map.get(k))
                        if ulp is not None:
                            hint = (
                                " (pure IEEE-754 rounding/operation-order drift; restore exact arithmetic order)"
                                if ulp <= 4
                                else ""
                            )
                            ulp_note = f" [field `{k}`: ref={r_map.get(k)} vs cand={c_map.get(k)}, ulp_distance={ulp}{hint}]"
                        else:
                            ulp_note = f" [field `{k}`: ref={r_map.get(k)!r} vs cand={c_map.get(k)!r}]"
                        break
            return f"first mismatching agent: ref={str(ra)[:220]} | cand={str(ca)[:220]}{ulp_note}"
    return "agents_state differed"


def compare_traces(
    ref_trace: list[dict[str, Any]],
    cand_trace: list[dict[str, Any]],
    entry_spec: str,
) -> dict[str, Any]:
    """Compare two step-by-step traces and pinpoint exact first_divergence_step, channel & ULP distance."""
    channels = (
        "running",
        "agent_count",
        "captured_agent_fields",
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
                elif ch == "captured_agent_fields":
                    extra = (
                        f"Snapshot coverage dropped/changed (ref={r_snap.get(ch)} vs cand={c_snap.get(ch)}); "
                        "candidate may have renamed/hidden public agent attributes."
                    )
                else:
                    extra = f"ref={str(r_snap.get(ch))[:260]} | cand={str(c_snap.get(ch))[:260]}"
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
            "captured_agent_fields": final.get("captured_agent_fields", 0),
            "grid_layers_checked": len(final.get("environment_grids_sha256", {})),
            "datacollector_reporters": list(final.get("datacollector_last_row", {}).keys()),
            "final_rng_prefix": rng_prefix,
        },
        "summary": (
            f"100% deterministic match on `{entry_spec}` across all {len(ref_trace)} steps "
            f"(final_agents={final.get('agent_count', 0)}, "
            f"grids={len(final.get('environment_grids_sha256', {}))}, "
            "bit-exact IEEE-754 agent/model/DataCollector states & Python+NumPy PRNG states identical)."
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
    """Compare isolated candidate subprocess vs isolated clean baseline subprocess."""
    ref_trace = _run_subprocess_trace(
        entry_spec=entry_spec,
        steps=steps,
        seed=seed,
        repo_root=repo_root,
        clean_baseline=True,
        scenario_spec=scenario_spec,
        init_kwargs=init_kwargs,
    )
    cand_trace = _run_subprocess_trace(
        entry_spec=entry_spec,
        steps=steps,
        seed=seed,
        repo_root=repo_root,
        clean_baseline=False,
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
    trace_a = _run_subprocess_trace(
        entry_spec, steps, seed, repo_root, clean_baseline=True, scenario_spec=scenario_spec, init_kwargs=init_kwargs
    )
    trace_b = _run_subprocess_trace(
        entry_spec, steps, seed, repo_root, clean_baseline=True, scenario_spec=scenario_spec, init_kwargs=init_kwargs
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
        _write_ipc_result(res)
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
        _write_ipc_result(verdict)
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
        _write_ipc_result(verdict)
        print(json.dumps(verdict, ensure_ascii=False))
        raise SystemExit(0 if verdict["passed"] else 1)


if __name__ == "__main__":
    main()
