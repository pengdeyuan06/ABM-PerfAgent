"""Strict Process-Isolated Step-by-Step Full-State & RNG Butterfly-Effect Verifier vs Official Mesa SugarscapeG1mt (PROTECTED)."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from typing import Any

import numpy as np


def _write_ipc_result(payload: dict[str, Any]) -> None:
    out_path = os.environ.get("PERFAGENT_RESULT_FILE")
    if not out_path:
        return
    wrapped = dict(payload)
    nonce = os.environ.get("PERFAGENT_RESULT_NONCE")
    if nonce:
        wrapped["_nonce"] = nonce
    Path(out_path).write_text(json.dumps(wrapped, ensure_ascii=False), encoding="utf-8")


def _hex_ulp_distance(a: str, b: str) -> int | None:
    if not (isinstance(a, str) and isinstance(b, str) and a.startswith(("0x", "-0x")) and b.startswith(("0x", "-0x"))):
        return None
    try:
        fa = float.fromhex(a)
        fb = float.fromhex(b)
    except ValueError:
        return None
    if math.isnan(fa) or math.isnan(fb) or math.isinf(fa) or math.isinf(fb):
        return None

    def _ordered(x: float) -> int:
        bits = struct.unpack(">q", struct.pack(">d", x))[0]
        return bits if bits >= 0 else (1 << 63) - bits

    return abs(_ordered(fa) - _ordered(fb))


def _encode_grid_b64(arr: np.ndarray) -> tuple[str, str, list[int], str]:
    c_arr = np.ascontiguousarray(arr)
    raw = c_arr.tobytes()
    sha = hashlib.sha256(raw).hexdigest()
    comp = base64.b64encode(zlib.compress(raw, level=1)).decode("ascii")
    return sha, comp, list(c_arr.shape), c_arr.dtype.str


def _diff_encoded_grids(r_meta: dict[str, Any], c_meta: dict[str, Any]) -> str:
    try:
        r_arr = np.frombuffer(
            zlib.decompress(base64.b64decode(r_meta["b64"])), dtype=np.dtype(r_meta["dtype"])
        ).reshape(r_meta["shape"])
        c_arr = np.frombuffer(
            zlib.decompress(base64.b64decode(c_meta["b64"])), dtype=np.dtype(c_meta["dtype"])
        ).reshape(c_meta["shape"])
        if r_arr.shape != c_arr.shape:
            return f"shape mismatch: ref={r_arr.shape} vs cand={c_arr.shape}"
        neq = np.argwhere(r_arr != c_arr)
        if len(neq) == 0:
            return "grid bytes differed (e.g. -0.0 vs +0.0 or dtype difference)"
        first_coord = [int(x) for x in neq[0]]
        rv = float(r_arr[tuple(first_coord)])
        cv = float(c_arr[tuple(first_coord)])
        return (
            f"first_diff_coord={first_coord}, ref_val={rv} ({rv.hex()}), "
            f"cand_val={cv} ({cv.hex()}), num_diff_cells={len(neq)}"
        )
    except Exception as exc:
        return f"grid hash diverged (detail decode failed: {exc})"


def _snapshot_datacollector(model) -> dict[str, Any]:
    dc = getattr(model, "datacollector", None)
    if dc is None:
        return {}
    out: dict[str, Any] = {}
    mv = getattr(dc, "model_vars", None)
    if isinstance(mv, dict):
        for k in sorted(mv.keys()):
            series = mv[k]
            if isinstance(series, list) and series:
                val = series[-1]
                out[k] = float(val).hex() if isinstance(val, (float, np.floating)) else (
                    int(val) if isinstance(val, (int, np.integer)) else str(val)
                )
    ar = getattr(dc, "_agent_records", None)
    if isinstance(ar, dict) and model.steps in ar:
        rows = []
        for rec in ar[model.steps]:
            canon = [
                float(x).hex() if isinstance(x, (float, np.floating)) else (
                    int(x) if isinstance(x, (int, np.integer)) else x
                )
                for x in rec
            ]
            rows.append(canon)
        rows.sort(key=lambda r: json.dumps(r, separators=(",", ":")))
        blob = json.dumps(rows, separators=(",", ":")).encode("utf-8")
        out["__agent_records_count__"] = len(rows)
        out["__agent_records_sha256__"] = hashlib.sha256(blob).hexdigest()[:32]
    return out


def _snapshot(model) -> dict[str, Any]:
    traders_state = sorted(
        (
            int(a.unique_id),
            list(a.cell.coordinate),
            float(a.sugar).hex(),
            float(a.spice).hex(),
            [float(p).hex() for p in a.prices],
            [int(pid) for pid in a.trade_partners],
        )
        for a in model.agents
    )
    sugar_sha, sugar_b64, sugar_shape, sugar_dtype = _encode_grid_b64(model.grid.sugar.data)
    spice_sha, spice_b64, spice_shape, spice_dtype = _encode_grid_b64(model.grid.spice.data)
    py_rng_hash = hashlib.sha256(repr(model.random.getstate()).encode("utf-8")).hexdigest()
    np_rng_hash = hashlib.sha256(
        repr(model.rng.bit_generator.state).encode("utf-8")
    ).hexdigest()
    return {
        "trader_count": len(traders_state),
        "trade_volume": sum(len(t[5]) for t in traders_state),
        "traders_state": traders_state,
        "sugar_grid_sha256": sugar_sha,
        "spice_grid_sha256": spice_sha,
        "datacollector": _snapshot_datacollector(model),
        "rng_hash": f"{py_rng_hash[:32]}:{np_rng_hash[:32]}",
        "_sugar_grid_meta": {"b64": sugar_b64, "shape": sugar_shape, "dtype": sugar_dtype},
        "_spice_grid_meta": {"b64": spice_b64, "shape": spice_shape, "dtype": spice_dtype},
    }


def _collect_trace(
    seed: int, steps: int, mode: str, population: int = 200
) -> list[dict[str, Any]]:
    if mode == "ref":
        from benchmarks.mesa_abm.upstream_loader import load_upstream_sugarscape

        UpstreamSugarscape, _, _ = load_upstream_sugarscape()
        model = UpstreamSugarscape(initial_population=population, rng=seed)
    else:
        from benchmarks.mesa_abm.model import SugarscapeG1mt as CandidateSugarscape

        model = CandidateSugarscape(initial_population=population, rng=seed)

    trace: list[dict[str, Any]] = []
    for _ in range(steps):
        model.step()
        trace.append(_snapshot(model))
    return trace


def _run_child_trace(
    seed: int, steps: int, mode: str, repo_root: Path, population: int = 200
) -> list[dict[str, Any]]:
    with tempfile.NamedTemporaryFile(prefix=f"mesa_{mode}_", suffix=".json", delete=False) as tmp:
        out_path = Path(tmp.name)
    cmd = [
        sys.executable,
        "-P",
        "-m",
        "benchmarks.mesa_abm.verifier",
        "--seed",
        str(seed),
        "--steps",
        str(steps),
        "--population",
        str(population),
        "--mode",
        mode,
        "--trace-out",
        str(out_path),
    ]
    env = os.environ.copy()
    env.pop("PERFAGENT_RESULT_FILE", None)
    env.pop("PERFAGENT_RESULT_NONCE", None)
    env["PYTHONHASHSEED"] = "0"
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    env["NUMEXPR_NUM_THREADS"] = "1"
    if mode == "ref":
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
            raise RuntimeError(
                f"Mesa {mode} subprocess failed (exit={proc.returncode}): "
                f"{(proc.stderr or proc.stdout)[-1000:]}"
            )
        return json.loads(out_path.read_text(encoding="utf-8"))
    finally:
        out_path.unlink(missing_ok=True)


def _describe_traders_mismatch(ref_traders: list[Any], cand_traders: list[Any]) -> str:
    if len(ref_traders) != len(cand_traders):
        return f"trader_count mismatch: ref={len(ref_traders)} vs cand={len(cand_traders)}"
    for rt, ct in zip(ref_traders, cand_traders):
        if rt != ct:
            # Check prices for exact 1-ULP IEEE-754 drift
            ulp_note = ""
            if len(rt) >= 5 and len(ct) >= 5 and rt[4] != ct[4]:
                for rp, cp in zip(rt[4], ct[4]):
                    if rp != cp:
                        ulp = _hex_ulp_distance(rp, cp)
                        if ulp is not None:
                            hint = " (IEEE-754 rounding/order drift!)" if ulp <= 4 else ""
                            ulp_note = f" [price ref={rp} vs cand={cp}, ulp_distance={ulp}{hint}]"
                        break
            elif len(rt) >= 4 and len(ct) >= 4:
                for idx, fname in ((2, "sugar"), (3, "spice")):
                    if rt[idx] != ct[idx]:
                        ulp = _hex_ulp_distance(rt[idx], ct[idx])
                        ulp_note = f" [{fname} ref={rt[idx]} vs cand={ct[idx]}, ulp_distance={ulp}]"
                        break
            return f"first mismatching trader: ref={str(rt)[:220]} | cand={str(ct)[:220]}{ulp_note}"
    return "traders_state diverged"


def _resolve_repo_root(repo_root: Path | None = None) -> Path:
    """Resolve the true repository root even when loaded from an isolated candidate overlay."""
    if repo_root is not None:
        return repo_root.resolve()
    cwd = Path.cwd().resolve()
    if (cwd / "perfagent").is_dir() and (cwd / "benchmarks" / "mesa_abm").is_dir():
        return cwd
    return Path(__file__).resolve().parent.parent.parent


def verify_mesa(
    seed: int,
    steps: int = 50,
    population: int = 200,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    root = _resolve_repo_root(repo_root)
    ref_trace = _run_child_trace(seed, steps, mode="ref", repo_root=root, population=population)
    cand_trace = _run_child_trace(seed, steps, mode="cand", repo_root=root, population=population)

    channels = (
        "trader_count",
        "trade_volume",
        "traders_state",
        "sugar_grid_sha256",
        "spice_grid_sha256",
        "datacollector",
        "rng_hash",
    )
    total_trades = 0
    for idx in range(min(len(ref_trace), len(cand_trace))):
        step_idx = idx + 1
        r_snap = ref_trace[idx]
        c_snap = cand_trace[idx]
        total_trades += int(r_snap["trade_volume"])

        for ch in channels:
            if r_snap[ch] != c_snap[ch]:
                if ch == "sugar_grid_sha256":
                    extra = _diff_encoded_grids(r_snap["_sugar_grid_meta"], c_snap["_sugar_grid_meta"])
                elif ch == "spice_grid_sha256":
                    extra = _diff_encoded_grids(r_snap["_spice_grid_meta"], c_snap["_spice_grid_meta"])
                elif ch == "traders_state":
                    extra = _describe_traders_mismatch(r_snap[ch], c_snap[ch])
                else:
                    extra = f"ref={str(r_snap[ch])[:240]} | cand={str(c_snap[ch])[:240]}"
                detail = (
                    f"At simulation step {step_idx}, channel `{ch}` diverged vs official Mesa SugarscapeG1mt! {extra}"
                )
                return {
                    "passed": False,
                    "checked_steps": step_idx,
                    "first_divergence_step": step_idx,
                    "divergence_channel": ch,
                    "divergence_detail": detail,
                    "rng_matched": r_snap["rng_hash"] == c_snap["rng_hash"],
                    "summary": f"Butterfly-effect divergence at step {step_idx} in `{ch}`.",
                }

    final = ref_trace[-1] if ref_trace else {"trader_count": 0, "rng_hash": ""}
    return {
        "passed": True,
        "checked_steps": steps,
        "first_divergence_step": None,
        "divergence_channel": None,
        "divergence_detail": None,
        "rng_matched": True,
        "metrics": {
            "remaining_traders": final["trader_count"],
            "cumulative_trades": total_trades,
            "final_rng_prefix": final["rng_hash"][:16],
        },
        "summary": (
            f"100% deterministic match vs official Mesa 3.5.4 SugarscapeG1mt across all {steps} steps "
            f"({final['trader_count']} remaining traders, {total_trades} cumulative trades, "
            "all trader coordinates/hex sugar & spice/prices/partners, full 50x50 resource grids, "
            "DataCollector model+agent records, and both Python & NumPy PRNG states identical)."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--steps", type=int, default=50)
    parser.add_argument("--population", type=int, default=200)
    parser.add_argument("--repo-root", type=Path, default=None)
    parser.add_argument("--mode", choices=("verify", "ref", "cand"), default="verify")
    parser.add_argument("--trace-out", type=Path, default=None)
    args = parser.parse_args()

    if args.mode in ("ref", "cand"):
        if args.trace_out is None:
            raise ValueError("--trace-out is required when --mode is ref or cand")
        trace = _collect_trace(
            args.seed, steps=args.steps, mode=args.mode, population=args.population
        )
        args.trace_out.write_text(json.dumps(trace, ensure_ascii=False), encoding="utf-8")
        return

    verdict = verify_mesa(
        args.seed, steps=args.steps, population=args.population, repo_root=args.repo_root
    )
    _write_ipc_result(verdict)
    print(json.dumps(verdict, ensure_ascii=False))
    raise SystemExit(0 if verdict["passed"] else 1)


if __name__ == "__main__":
    main()
