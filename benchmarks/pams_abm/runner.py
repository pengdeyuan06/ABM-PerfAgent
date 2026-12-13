"""Trace-free benchmark & profiling runner for PAMS Financial ABM target (PROTECTED)."""

from __future__ import annotations

import argparse
import copy
import cProfile
import gc
import json
import os
import random
from pathlib import Path
from time import perf_counter

from pams.runners import SequentialRunner

from benchmarks.pams_abm.adapter import AdaptiveMarket


def _write_ipc_result(payload: dict) -> None:
    out_path = os.environ.get("PERFAGENT_RESULT_FILE")
    if not out_path:
        return
    wrapped = dict(payload)
    nonce = os.environ.get("PERFAGENT_RESULT_NONCE")
    if nonce:
        wrapped["_nonce"] = nonce
    Path(out_path).write_text(json.dumps(wrapped), encoding="utf-8")


def run_pams_timing(
    config_path: Path,
    seed: int,
    use_upstream: bool = False,
    profile_out: Path | None = None,
) -> dict[str, float]:
    t_total_start = perf_counter()
    settings = json.loads(config_path.read_text(encoding="utf-8"))
    if not use_upstream:
        settings = copy.deepcopy(settings)
        settings["Market"]["class"] = "AdaptiveMarket"

    runner = SequentialRunner(settings=settings, prng=random.Random(seed))
    if not use_upstream:
        runner.class_register(AdaptiveMarket)
    runner._setup()
    gc.collect()

    t_sim_start = perf_counter()
    if profile_out is not None:
        prof = cProfile.Profile()
        prof.enable()
        runner._run()
        prof.disable()
        prof.dump_stats(str(profile_out))
    else:
        runner._run()
    t_sim_end = perf_counter()

    return {
        "seed": seed,
        "mode": "upstream" if use_upstream else "candidate",
        "sim_time_s": round(t_sim_end - t_sim_start, 6),
        "total_time_s": round(t_sim_end - t_total_start, 6),
        "final_price": runner.simulator.markets[0].get_market_price(),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parent / "workload_abm.json",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--upstream", action="store_true")
    parser.add_argument("--profile-out", type=Path, default=None)
    args = parser.parse_args()
    result = run_pams_timing(
        args.config, args.seed, use_upstream=args.upstream, profile_out=args.profile_out
    )
    _write_ipc_result(result)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
