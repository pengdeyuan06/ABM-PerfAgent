"""Strict Step-by-Step Full-State & RNG Butterfly-Effect Verifier vs Official Mesa SugarscapeG1mt (PROTECTED)."""

from __future__ import annotations

import argparse
import hashlib
import json
from typing import Any

import numpy as np

from benchmarks.mesa_abm.model import SugarscapeG1mt as CandidateSugarscape
from benchmarks.mesa_abm.upstream_loader import load_upstream_sugarscape


def _snapshot(model) -> dict[str, Any]:
    traders_state = sorted(
        (
            a.unique_id,
            a.cell.coordinate,
            int(a.sugar),
            int(a.spice),
            tuple(float(p).hex() for p in a.prices),
            tuple(a.trade_partners),
        )
        for a in model.agents
    )
    sugar_bytes = np.ascontiguousarray(model.grid.sugar.data).tobytes()
    spice_bytes = np.ascontiguousarray(model.grid.spice.data).tobytes()
    py_rng_hash = hashlib.sha256(repr(model.random.getstate()).encode("utf-8")).hexdigest()
    np_rng_hash = hashlib.sha256(
        repr(model.rng.bit_generator.state).encode("utf-8")
    ).hexdigest()
    return {
        "trader_count": len(traders_state),
        "trade_volume": sum(len(t[5]) for t in traders_state),
        "traders_state": traders_state,
        "sugar_grid_sha256": hashlib.sha256(sugar_bytes).hexdigest(),
        "spice_grid_sha256": hashlib.sha256(spice_bytes).hexdigest(),
        "rng_hash": f"{py_rng_hash[:32]}:{np_rng_hash[:32]}",
    }


def verify_mesa(seed: int, steps: int = 50) -> dict[str, Any]:
    UpstreamSugarscape, _, _ = load_upstream_sugarscape()
    ref = UpstreamSugarscape(initial_population=200, rng=seed)
    cand = CandidateSugarscape(initial_population=200, rng=seed)

    channels = (
        "trader_count",
        "trade_volume",
        "traders_state",
        "sugar_grid_sha256",
        "spice_grid_sha256",
        "rng_hash",
    )
    total_trades = 0
    for step_idx in range(1, steps + 1):
        ref.step()
        cand.step()
        r_snap = _snapshot(ref)
        c_snap = _snapshot(cand)
        total_trades += r_snap["trade_volume"]

        for ch in channels:
            if r_snap[ch] != c_snap[ch]:
                detail = (
                    f"At simulation step {step_idx}, channel `{ch}` diverged vs official Mesa SugarscapeG1mt! "
                    f"ref_sample={str(r_snap[ch])[:220]} | cand_sample={str(c_snap[ch])[:220]}"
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

    final = _snapshot(ref)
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
            "all trader coordinates/sugar/spice/prices/partners, full 50x50 resource grids, and both Python & NumPy PRNG states identical)."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--steps", type=int, default=50)
    args = parser.parse_args()
    verdict = verify_mesa(args.seed, steps=args.steps)
    print(json.dumps(verdict, ensure_ascii=False))
    raise SystemExit(0 if verdict["passed"] else 1)


if __name__ == "__main__":
    main()
