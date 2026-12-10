"""Cross-Seed Lock-Free Multiprocessing Sweep Runner for PAMS (P20 Evolution).

Demonstrates the ABM Dual-Granularity Parallelism insight:
- Intra-step multithreading fails on small per-step batches (sync barrier overhead).
- Inter-seed multiprocessing across independent Monte Carlo seeds achieves near-linear speedup
  while preserving 100% per-seed deterministic trajectories.
"""

from __future__ import annotations

import argparse
import copy
import json
import random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import perf_counter

from pams.runners import SequentialRunner

from benchmarks.pams_abm.adapter import AdaptiveMarket


def _run_one_condition(task: tuple[str, float, int, bool]) -> dict:
    config_text, chart_weight, seed, use_upstream = task
    settings = json.loads(config_text)
    settings["FCNAgents"]["chartWeight"] = {"expon": [chart_weight]}
    if not use_upstream:
        settings["Market"]["class"] = "AdaptiveMarket"

    runner = SequentialRunner(settings=settings, prng=random.Random(seed))
    if not use_upstream:
        runner.class_register(AdaptiveMarket)
    runner.main()

    market = runner.simulator.markets[0]
    prices = [market.get_market_price(t) for t in range(market.get_time() + 1)]
    return {
        "chart_weight": chart_weight,
        "seed": seed,
        "final_price": prices[-1],
        "price_hex_digest": [None if p is None else float(p).hex() for p in prices],
    }


def run_sweep(
    config_path: Path,
    weights: list[float],
    num_seeds: int,
    workers: int,
    use_upstream: bool = False,
) -> dict:
    config_text = config_path.read_text(encoding="utf-8")
    tasks = [
        (config_text, w, 1000 + s, use_upstream)
        for w in weights
        for s in range(num_seeds)
    ]

    t0 = perf_counter()
    if workers <= 1:
        results = [_run_one_condition(t) for t in tasks]
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_run_one_condition, tasks))
    elapsed = perf_counter() - t0

    # Deterministic order guaranteed by pool.map preserving input task order
    return {
        "mode": "upstream" if use_upstream else "candidate",
        "workers": workers,
        "total_runs": len(tasks),
        "wall_time_s": round(elapsed, 4),
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Cross-seed parallel PAMS parameter sweep")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parent / "workload_abm.json",
    )
    parser.add_argument("--weights", nargs="+", type=float, default=[0.0, 0.25, 0.5, 1.0, 2.0])
    parser.add_argument("--seeds-per-weight", type=int, default=4)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--upstream", action="store_true")
    parser.add_argument("--verify-against-serial", action="store_true")
    args = parser.parse_args()

    out = run_sweep(
        args.config,
        weights=args.weights,
        num_seeds=args.seeds_per_weight,
        workers=args.workers,
        use_upstream=args.upstream,
    )
    summary = {k: v for k, v in out.items() if k != "results"}
    if args.verify_against_serial:
        serial = run_sweep(
            args.config,
            weights=args.weights,
            num_seeds=args.seeds_per_weight,
            workers=1,
            use_upstream=args.upstream,
        )
        matched = sum(
            1
            for a, b in zip(out["results"], serial["results"])
            if a["price_hex_digest"] == b["price_hex_digest"]
        )
        summary["serial_wall_time_s"] = serial["wall_time_s"]
        summary["cross_seed_speedup"] = round(serial["wall_time_s"] / max(out["wall_time_s"], 1e-9), 3)
        summary["trajectories_matched"] = f"{matched}/{len(out['results'])}"
        summary["all_matched"] = matched == len(out["results"])

    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
