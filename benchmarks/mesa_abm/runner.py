"""Trace-free benchmark & profiling runner for Official Mesa SugarscapeG1mt (PROTECTED)."""

from __future__ import annotations

import argparse
import cProfile
import gc
import json
import os
from pathlib import Path
from time import perf_counter

from benchmarks.mesa_abm.model import SugarscapeG1mt


def _write_ipc_result(payload: dict) -> None:
    out_path = os.environ.get("PERFAGENT_RESULT_FILE")
    if not out_path:
        return
    wrapped = dict(payload)
    nonce = os.environ.get("PERFAGENT_RESULT_NONCE")
    if nonce:
        wrapped["_nonce"] = nonce
    Path(out_path).write_text(json.dumps(wrapped), encoding="utf-8")


def run_mesa_timing(
    seed: int,
    steps: int = 50,
    population: int = 200,
    profile_out: Path | None = None,
) -> dict:
    t_total_start = perf_counter()
    model = SugarscapeG1mt(initial_population=population, rng=seed)
    gc.collect()

    t_sim_start = perf_counter()
    if profile_out is not None:
        prof = cProfile.Profile()
        prof.enable()
        for _ in range(steps):
            model.step()
        prof.disable()
        prof.dump_stats(str(profile_out))
    else:
        for _ in range(steps):
            model.step()
    t_sim_end = perf_counter()

    return {
        "seed": seed,
        "steps": steps,
        "initial_population": population,
        "sim_time_s": round(t_sim_end - t_sim_start, 6),
        "total_time_s": round(t_sim_end - t_total_start, 6),
        "remaining_traders": len(model.agents),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--steps", type=int, default=50)
    parser.add_argument("--population", type=int, default=200)
    parser.add_argument("--profile-out", type=Path, default=None)
    args = parser.parse_args()
    result = run_mesa_timing(
        args.seed,
        steps=args.steps,
        population=args.population,
        profile_out=args.profile_out,
    )
    _write_ipc_result(result)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
