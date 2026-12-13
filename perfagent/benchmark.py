"""Seed-Stratified Paired Benchmark Engine with Hierarchical Bootstrap / Exact Student-t 95% CI.

Strictly decoupled from trace verification so snapshot I/O never contaminates timing.
Addresses small-sample percentile bootstrap degeneracy:
  - S >= 6 seeds: Kalibera & Jones two-level hierarchical bootstrap (seeds x repeats).
  - 2 <= S < 6 seeds: Exact paired-block Student-t 95% CI with explicit low-seed-power warning.
  - S < 2 seeds: Insufficient cross-seed power (auto-accept disabled).
"""

from __future__ import annotations

import json
import math
import random
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from .sandbox import (
    AntiCheatViolationError,
    build_subprocess_env,
    inject_safe_path_flag,
    verify_overlay_integrity,
)
from .schema import ABMTarget, get_repo_root

# Exact two-sided 95% Student-t critical values t_{0.975, df} for df = 1..30
_T_CRIT_95: dict[int, float] = {
    1: 12.7062,
    2: 4.3027,
    3: 3.1824,
    4: 2.7764,
    5: 2.5706,
    6: 2.4469,
    7: 2.3646,
    8: 2.3060,
    9: 2.2622,
    10: 2.2281,
    11: 2.2010,
    12: 2.1788,
    13: 2.1604,
    14: 2.1448,
    15: 2.1314,
    16: 2.1199,
    17: 2.1098,
    18: 2.1009,
    19: 2.0930,
    20: 2.0860,
    21: 2.0796,
    22: 2.0739,
    23: 2.0687,
    24: 2.0639,
    25: 2.0595,
    26: 2.0555,
    27: 2.0518,
    28: 2.0484,
    29: 2.0452,
    30: 2.0423,
}


def _t_critical_95(df: int) -> float:
    if df <= 0:
        return 12.7062
    if df in _T_CRIT_95:
        return _T_CRIT_95[df]
    # Cornish-Fisher approximation for df > 30
    return 1.95996 + 2.372 / df + 2.82 / (df * df)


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
    modified_files: list[str] | None = None,
) -> tuple[float, float]:
    python_exe = sys.executable
    cmd = inject_safe_path_flag(
        [
            tok.format(python=python_exe, seed=seed, repo_root=str(repo_root))
            for tok in target.workload.bench_cmd
        ]
    )
    env = build_subprocess_env(target, candidate_id=candidate_id, repo_root=repo_root)

    with tempfile.TemporaryDirectory(prefix="perfagent_bench_") as tmp_dir:
        nonce = uuid.uuid4().hex
        result_file = Path(tmp_dir) / f"timing_{nonce[:8]}.json"
        env["PERFAGENT_RESULT_FILE"] = str(result_file)
        env["PERFAGENT_RESULT_NONCE"] = nonce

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
        if candidate_id and modified_files is not None:
            verify_overlay_integrity(target, candidate_id, modified_files, repo_root=repo_root)

        if result_file.is_file():
            obj = json.loads(result_file.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                file_nonce = obj.pop("_nonce", None)
                if file_nonce != nonce:
                    raise AntiCheatViolationError(
                        "ANTI-CHEAT BLOCKED: Benchmark IPC timing file nonce mismatch."
                    )
                if "sim_time_s" in obj:
                    sim_t = float(obj["sim_time_s"])
                    tot_t = float(obj.get("total_time_s", wall_s))
                    return max(sim_t, 1e-9), max(tot_t, 1e-9)

    return _parse_timing_json(proc.stdout, wall_s)


def _compute_paired_ci(
    per_seed_log_lists: list[list[float]],
    n_resamples: int = 2000,
) -> tuple[float, float, float, str, str | None]:
    """Compute statistically sound 95% CI from stratified per-seed paired log-speedup lists.

    Returns `(point, ci_lo, ci_hi, ci_method, statistical_warning)`.
    """
    non_empty = [lst for lst in per_seed_log_lists if lst]
    n_seeds = len(non_empty)
    flat_pairs = [x for lst in non_empty for x in lst]
    n_pairs = len(flat_pairs)

    if n_seeds == 0 or n_pairs == 0:
        return 1.0, 1.0, 1.0, "insufficient_samples", "No paired benchmark samples collected."

    # Equal-weight geometric mean across seeds
    seed_means = [statistics.mean(lst) for lst in non_empty]
    point = math.exp(statistics.mean(seed_means))

    if n_seeds == 1:
        if n_pairs >= 2:
            sd = statistics.stdev(flat_pairs)
            se = sd / math.sqrt(n_pairs)
            t_val = _t_critical_95(n_pairs - 1)
            lo = math.exp(statistics.mean(flat_pairs) - t_val * se)
            hi = math.exp(statistics.mean(flat_pairs) + t_val * se)
            return (
                round(point, 4),
                round(lo, 4),
                round(hi, 4),
                "single_seed_insufficient",
                "Only 1 seed evaluated: cannot establish cross-seed generalization; auto-accept disabled.",
            )
        return (
            round(point, 4),
            round(point, 4),
            round(point, 4),
            "single_seed_insufficient",
            "Only 1 seed x 1 repeat evaluated: zero degrees of freedom; auto-accept disabled.",
        )

    if n_seeds < 6:
        # Exact paired-block Student-t 95% CI across all S * R paired blocks (avoids n=2,3 bootstrap degeneracy!)
        if n_pairs >= 2:
            mean_log = statistics.mean(flat_pairs)
            sd_log = statistics.stdev(flat_pairs)
            se_log = sd_log / math.sqrt(n_pairs)
            t_val = _t_critical_95(n_pairs - 1)
            lo = math.exp(mean_log - t_val * se_log)
            hi = math.exp(mean_log + t_val * se_log)
        else:
            lo = hi = point
        warning = (
            f"Low seed count (n_seeds={n_seeds} < 6): used exact paired-block Student-t 95% CI "
            f"(df={max(n_pairs - 1, 0)}, {n_pairs} paired runs) instead of seed-level percentile bootstrap "
            f"(which degenerates to [min, max] for n<=3). Use >=6 seeds for hierarchical bootstrap."
        )
        return round(point, 4), round(lo, 4), round(hi, 4), "paired_student_t_95", warning

    # S >= 6: Kalibera & Jones two-level hierarchical bootstrap (resample seeds, then repeats within seed)
    rng = random.Random(20261209)
    samples: list[float] = []
    for _ in range(n_resamples):
        sampled_seed_means: list[float] = []
        for _ in range(n_seeds):
            seed_lst = non_empty[rng.randrange(n_seeds)]
            m = len(seed_lst)
            resamp_rep = [seed_lst[rng.randrange(m)] for _ in range(m)]
            sampled_seed_means.append(statistics.mean(resamp_rep))
        samples.append(math.exp(statistics.mean(sampled_seed_means)))
    samples.sort()
    lo = samples[int(0.025 * n_resamples)]
    hi = samples[int(0.975 * n_resamples)]
    return round(point, 4), round(lo, 4), round(hi, 4), "hierarchical_bootstrap_95", None


def run_paired_benchmark(
    target: ABMTarget,
    candidate_id: str,
    seeds: list[int] | None = None,
    repeats: int | None = None,
    repo_root: Path | None = None,
    modified_files: list[str] | None = None,
) -> dict[str, Any]:
    """Run paired baseline vs candidate blocks stratified by random seed."""
    root = repo_root or get_repo_root()
    eval_seeds = seeds if seeds else list(target.workload.seeds)
    eval_repeats = repeats if repeats else target.workload.repeats

    per_seed_details: list[dict[str, Any]] = []
    per_seed_sim_logs: list[list[float]] = []
    per_seed_tot_logs: list[list[float]] = []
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
                c_sim, c_tot = _run_once(target, seed, candidate_id, root, modified_files)
            else:
                c_sim, c_tot = _run_once(target, seed, candidate_id, root, modified_files)
                b_sim, b_tot = _run_once(target, seed, None, root)

            pair_sim_logs.append(math.log(b_sim / c_sim))
            pair_tot_logs.append(math.log(b_tot / c_tot))
            base_sims.append(b_sim)
            cand_sims.append(c_sim)
            all_base_sim.append(b_sim)
            all_cand_sim.append(c_sim)
            all_base_tot.append(b_tot)
            all_cand_tot.append(c_tot)

        per_seed_sim_logs.append(pair_sim_logs)
        per_seed_tot_logs.append(pair_tot_logs)
        seed_med_sim_log = statistics.median(pair_sim_logs)
        seed_med_tot_log = statistics.median(pair_tot_logs)

        per_seed_details.append(
            {
                "seed": seed,
                "baseline_sim_median_s": round(statistics.median(base_sims), 6),
                "candidate_sim_median_s": round(statistics.median(cand_sims), 6),
                "paired_sim_speedup": round(math.exp(seed_med_sim_log), 4),
                "paired_total_speedup": round(math.exp(seed_med_tot_log), 4),
            }
        )

    sim_speedup, sim_lo, sim_hi, ci_method, stat_warning = _compute_paired_ci(per_seed_sim_logs)
    tot_speedup, tot_lo, tot_hi, _, _ = _compute_paired_ci(per_seed_tot_logs)

    if ci_method in ("single_seed_insufficient", "insufficient_samples"):
        verdict = "INSUFFICIENT_SEEDS"
        should_accept = False
    elif sim_lo > 1.03:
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
        f"- **Protocol**: {len(eval_seeds)} seeds × {eval_repeats} paired repeats (alternating order, trace-free timing, CI method: `{ci_method}`)",
        f"- **Verdict**: `{verdict}` (`should_accept={should_accept}`)",
        f"- **Simulation Phase Speedup**: **{sim_speedup:.2f}x** (95% CI: `[{sim_lo:.3f}, {sim_hi:.3f}]`; median `{base_sim_med:.4f}s` → `{cand_sim_med:.4f}s`)",
        f"- **Full Process Speedup**: **{tot_speedup:.2f}x** (95% CI: `[{tot_lo:.3f}, {tot_hi:.3f}]`; median `{base_tot_med:.4f}s` → `{cand_tot_med:.4f}s`)",
    ]
    if stat_warning:
        md_lines.append(f"- **Statistical Note**: {stat_warning}")
    md_lines += [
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
        "ci_method": ci_method,
        "statistical_warning": stat_warning,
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
