"""Seed-Stratified Paired Benchmark Engine (Kalibera & Jones style + Bootstrap 95% CI).

Strictly decoupled from trace verification so snapshot I/O never contaminates timing.
"""

from __future__ import annotations

import json
import math
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .sandbox import build_subprocess_env, inject_safe_path_flag
from .schema import ABMTarget, get_repo_root


def _parse_timing_json(stdout: str, fallback_wall_s: float) -> tuple[float, float]:
    for line in reversed(stdout.splitlines()):
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                obj = json.loads(s)
                if isinstance(obj, dict) and "sim_time_s" in obj:
                    sim_t = float(obj["sim_time_s"])
                    tot_t = float(obj.get("total_time_s", fallback_wall_s))
                    return max(sim_t, 1e-9), max(tot_t, 1e-9)
            except (json.JSONDecodeError, ValueError, TypeError):
                continue
    return max(fallback_wall_s, 1e-9), max(fallback_wall_s, 1e-9)


def _run_once(
    target: ABMTarget,
    seed: int,
    candidate_id: str | None,
    repo_root: Path,
) -> tuple[float, float]:
    python_exe = sys.executable
    cmd = inject_safe_path_flag(
        [
            tok.format(python=python_exe, seed=seed, repo_root=str(repo_root))
            for tok in target.workload.bench_cmd
        ]
    )
    env = build_subprocess_env(target, candidate_id=candidate_id, repo_root=repo_root)
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        timeout=target.workload.timeout_s,
    )
    wall_s = time.perf_counter() - t0
    if proc.returncode != 0:
        raise RuntimeError(
            f"Benchmark run failed (candidate={candidate_id}, seed={seed}, exit={proc.returncode}): "
            f"{proc.stderr[-1000:]}"
        )
    return _parse_timing_json(proc.stdout, wall_s)


def _seed_level_bootstrap_ci(
    seed_log_ratios: list[float], n_resamples: int = 2000
) -> tuple[float, float, float]:
    """Equal-weight mean across seeds in log-space + seed-level bootstrap 95% CI."""
    if not seed_log_ratios:
        return 1.0, 1.0, 1.0
    point = math.exp(statistics.mean(seed_log_ratios))
    if len(seed_log_ratios) == 1:
        return round(point, 4), round(point, 4), round(point, 4)

    rng = random.Random(20261209)
    n = len(seed_log_ratios)
    samples = []
    for _ in range(n_resamples):
        draw = [seed_log_ratios[rng.randrange(n)] for _ in range(n)]
        samples.append(math.exp(statistics.mean(draw)))
    samples.sort()
    lo = samples[int(0.025 * n_resamples)]
    hi = samples[int(0.975 * n_resamples)]
    return round(point, 4), round(lo, 4), round(hi, 4)


def run_paired_benchmark(
    target: ABMTarget,
    candidate_id: str,
    seeds: list[int] | None = None,
    repeats: int | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Run paired baseline vs candidate blocks stratified by random seed."""
    root = repo_root or get_repo_root()
    eval_seeds = seeds if seeds else list(target.workload.seeds)
    eval_repeats = repeats if repeats else target.workload.repeats

    per_seed_details: list[dict[str, Any]] = []
    seed_sim_log_ratios: list[float] = []
    seed_tot_log_ratios: list[float] = []
    all_base_sim: list[float] = []
    all_cand_sim: list[float] = []
    all_base_tot: list[float] = []
    all_cand_tot: list[float] = []

    for seed in eval_seeds:
        pair_sim_logs: list[float] = []
        pair_tot_logs: list[float] = []
        base_sims: list[float] = []
        cand_sims: list[float] = []

        for rep in range(eval_repeats):
            # Alternate order across repeats to cancel thermal / frequency drift
            if rep % 2 == 0:
                b_sim, b_tot = _run_once(target, seed, None, root)
                c_sim, c_tot = _run_once(target, seed, candidate_id, root)
            else:
                c_sim, c_tot = _run_once(target, seed, candidate_id, root)
                b_sim, b_tot = _run_once(target, seed, None, root)

            pair_sim_logs.append(math.log(b_sim / c_sim))
            pair_tot_logs.append(math.log(b_tot / c_tot))
            base_sims.append(b_sim)
            cand_sims.append(c_sim)
            all_base_sim.append(b_sim)
            all_cand_sim.append(c_sim)
            all_base_tot.append(b_tot)
            all_cand_tot.append(c_tot)

        seed_med_sim_log = statistics.median(pair_sim_logs)
        seed_med_tot_log = statistics.median(pair_tot_logs)
        seed_sim_log_ratios.append(seed_med_sim_log)
        seed_tot_log_ratios.append(seed_med_tot_log)

        per_seed_details.append(
            {
                "seed": seed,
                "baseline_sim_median_s": round(statistics.median(base_sims), 6),
                "candidate_sim_median_s": round(statistics.median(cand_sims), 6),
                "paired_sim_speedup": round(math.exp(seed_med_sim_log), 4),
                "paired_total_speedup": round(math.exp(seed_med_tot_log), 4),
            }
        )

    sim_speedup, sim_lo, sim_hi = _seed_level_bootstrap_ci(seed_sim_log_ratios)
    tot_speedup, tot_lo, tot_hi = _seed_level_bootstrap_ci(seed_tot_log_ratios)

    if sim_lo > 1.03:
        verdict = "SIGNIFICANT_SPEEDUP"
        should_accept = True
    elif sim_hi < 0.98:
        verdict = "PERFORMANCE_REGRESSION"
        should_accept = False
    else:
        verdict = "NO_RELIABLE_GAIN"
        should_accept = False

    base_sim_med = round(statistics.median(all_base_sim), 6)
    cand_sim_med = round(statistics.median(all_cand_sim), 6)
    base_tot_med = round(statistics.median(all_base_tot), 6)
    cand_tot_med = round(statistics.median(all_cand_tot), 6)

    md_lines = [
        f"### Seed-Stratified Paired Benchmark: `{target.name}` (`{candidate_id}`)",
        f"- **Protocol**: {len(eval_seeds)} seeds × {eval_repeats} paired repeats (alternating order, trace-free timing)",
        f"- **Verdict**: `{verdict}` (`should_accept={should_accept}`)",
        f"- **Simulation Phase Speedup**: **{sim_speedup:.2f}x** (95% CI: `[{sim_lo:.3f}, {sim_hi:.3f}]`; median `{base_sim_med:.4f}s` → `{cand_sim_med:.4f}s`)",
        f"- **Full Process Speedup**: **{tot_speedup:.2f}x** (95% CI: `[{tot_lo:.3f}, {tot_hi:.3f}]`; median `{base_tot_med:.4f}s` → `{cand_tot_med:.4f}s`)",
        "",
        "| Seed | Baseline Sim (s) | Candidate Sim (s) | Paired Sim Speedup |",
        "| ---: | ---: | ---: | ---: |",
    ]
    for row in per_seed_details:
        md_lines.append(
            f"| {row['seed']} | {row['baseline_sim_median_s']:.4f} | "
            f"{row['candidate_sim_median_s']:.4f} | {row['paired_sim_speedup']:.3f}x |"
        )

    return {
        "ok": True,
        "target": target.name,
        "candidate_id": candidate_id,
        "seeds": eval_seeds,
        "repeats": eval_repeats,
        "verdict": verdict,
        "should_accept": should_accept,
        "baseline_sim_median_s": base_sim_med,
        "candidate_sim_median_s": cand_sim_med,
        "speedup_sim": sim_speedup,
        "ci95_sim": [sim_lo, sim_hi],
        "baseline_total_median_s": base_tot_med,
        "candidate_total_median_s": cand_tot_med,
        "speedup_total": tot_speedup,
        "ci95_total": [tot_lo, tot_hi],
        "per_seed": per_seed_details,
        "summary_markdown": "\n".join(md_lines),
    }
