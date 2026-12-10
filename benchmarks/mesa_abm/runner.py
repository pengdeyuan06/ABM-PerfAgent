"""Trace-free benchmark & profiling runner for Official Mesa SugarscapeG1mt (PROTECTED)."""

from __future__ import annotations

import argparse
import cProfile
import json
from pathlib import Path
from time import perf_counter

from benchmarks.mesa_abm.model import SugarscapeG1mt


def run_mesa_timing(
    seed: int, steps: int = 50, profile_out: Path | None = None
) -> dict:
    t_total_start = perf_counter()
    model = SugarscapeG1mt(initial_population=200, rng=seed)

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
        "sim_time_s": round(t_sim_end - t_sim_start, 6),
        "total_time_s": round(t_sim_end - t_total_start, 6),
        "remaining_traders": len(model.agents),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--steps", type=int, default=50)
    parser.add_argument("--profile-out", type=Path, default=None)
    args = parser.parse_args()
    print(
        json.dumps(
            run_mesa_timing(args.seed, steps=args.steps, profile_out=args.profile_out)
        )
    )


if __name__ == "__main__":
    main()
