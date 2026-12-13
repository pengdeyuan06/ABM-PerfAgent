"""Formal High-Load Multi-Seed Evaluation Harness for ABM-PerfAgent (P7 / P8 / P9 / README).

Protocol:
  1. Machine noise-floor self-check (Baseline vs identical no-op overlay, 6 seeds x 3 repeats).
  2. 4-target high-load baseline Profiler with editable call-site attribution
     (`editable_subtree_share_pct`, `editable_amdahl_inf_ceiling`).
  3. 8-seed process-isolated bit-exact determinism audit:
     6 evaluation seeds [42, 43, 44, 45, 46, 47] + 2 holdout seeds [101, 202].
  4. Paired alternating timing (6 seeds x 3 repeats = 18 pairs = 36 isolated subprocesses),
     automatically invoking Kalibera & Jones two-level hierarchical bootstrap 95% CI.
  5. Optional cross-seed multiprocessing sweep check on high-load PAMS (`sweep.py`).
  6. Clean archival of untruncated `.patch` files and `formal_benchmark_report.json` / `.md`.

Usage:
  # Stage 1 (Preflight before/alongside Dify Method-2 runs):
  python -P scripts/run_formal_benchmark.py --mode preflight

  # Stage 2 (Evaluate real Dify-generated .patch artifacts + merge preflight):
  python -P scripts/run_formal_benchmark.py --mode evaluate ^
      --patch pams_light=pams:perfagent_runs/formal_rerun/artifacts/pams-xxxx.patch ^
      --patch pams_strong=pams:perfagent_runs/formal_rerun/artifacts/pams-yyyy.patch ^
      --patch mesa_strong=mesa:perfagent_runs/formal_rerun/artifacts/mesa-zzzz.patch ^
      --patch wolf_sheep_strong=wolf_sheep:perfagent_runs/formal_rerun/artifacts/wolf_sheep-wwww.patch ^
      --patch schelling_strong=schelling:perfagent_runs/formal_rerun/artifacts/schelling-vvvv.patch
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
PAMS_VENDOR = REPO_ROOT / "vendor" / "pams"
if PAMS_VENDOR.is_dir() and str(PAMS_VENDOR) not in sys.path:
    sys.path.insert(0, str(PAMS_VENDOR))

from perfagent.benchmark import run_paired_benchmark  # noqa: E402
from perfagent.profiler import profile_target  # noqa: E402
from perfagent.sandbox import create_candidate, remove_candidate  # noqa: E402
from perfagent.schema import ABMTarget  # noqa: E402
from perfagent.verifier import verify_candidate  # noqa: E402

FORMAL_DIR = REPO_ROOT / "targets" / "formal_highload"
COREORDER_PATCH = FORMAL_DIR / "patches" / "coreorder_pams_single_point.patch"

EVAL_SEEDS = [42, 43, 44, 45, 46, 47]
HOLDOUT_SEEDS = [101, 202]
ALL_VERIFY_SEEDS = EVAL_SEEDS + HOLDOUT_SEEDS
EVAL_REPEATS = 3
TARGET_NAMES = ("pams", "mesa", "wolf_sheep", "schelling")


def _load_formal_target(name: str) -> ABMTarget:
    path = FORMAL_DIR / f"{name}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"Formal high-load target config not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return ABMTarget.model_validate(data)


def _rel_posix(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return path.name


def _git_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(REPO_ROOT),
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "unknown"


def _make_noop_patch(rel_path: str) -> str:
    orig = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
    updated = orig + ("\n" if not orig.endswith("\n") else "") + "# formal_noise_floor_noop\n"
    return "".join(
        difflib.unified_diff(
            orig.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
        )
    )


def run_noise_floor_check(target_name: str = "schelling") -> dict[str, Any]:
    print(f"\n[1/4] Machine Noise-Floor Self-Check (Baseline vs Baseline on high-load `{target_name}`, 6 seeds x 3 repeats)...")
    cfg = _load_formal_target(target_name)
    noop_diff = _make_noop_patch(cfg.editable_paths[0])
    ws = create_candidate(cfg, unified_diff=noop_diff, repo_root=REPO_ROOT)
    try:
        res = run_paired_benchmark(
            cfg,
            candidate_id=ws.candidate_id,
            seeds=EVAL_SEEDS,
            repeats=EVAL_REPEATS,
            repo_root=REPO_ROOT,
            modified_files=ws.modified_files,
        )
        lo, hi = res["ci95_sim"]
        within_target = (lo >= 0.985) and (hi <= 1.015)
        spans_one = (lo <= 1.0 <= hi)
        no_false_positive = (lo <= 1.03)
        out = {
            "target": target_name,
            "seeds": EVAL_SEEDS,
            "repeats": EVAL_REPEATS,
            "ci_method": res["ci_method"],
            "speedup_sim": res["speedup_sim"],
            "ci95_sim": res["ci95_sim"],
            "baseline_sim_median_s": res["baseline_sim_median_s"],
            "candidate_sim_median_s": res["candidate_sim_median_s"],
            "within_0985_1015": within_target,
            "ci_spans_1_0": spans_one,
            "no_false_positive_above_103": no_false_positive,
        }
        print(
            f"      => speedup_sim={out['speedup_sim']}x, 95% CI={out['ci95_sim']} "
            f"({out['ci_method']}), median={out['baseline_sim_median_s']:.4f}s, "
            f"spans_1.0={spans_one}, false_pos_free={no_false_positive}"
        )
        return out
    finally:
        remove_candidate(ws.candidate_id, repo_root=REPO_ROOT)


def run_baseline_profilers() -> dict[str, Any]:
    print("\n[2/4] High-Load Baseline Profiler + Editable Call-Site Attribution (4 targets)...")
    profiles: dict[str, Any] = {}
    for name in TARGET_NAMES:
        cfg = _load_formal_target(name)
        t0 = time.perf_counter()
        prof = profile_target(cfg, seed=42, top_k=10, repo_root=REPO_ROOT)
        dt = round(time.perf_counter() - t0, 2)
        phase_list = prof.get("abm_phase_breakdown") or []
        dom_phase = phase_list[0]["phase"] if phase_list else "unknown"
        phase_pct = {item["phase"]: item["pct"] for item in phase_list}
        profiles[name] = {
            "target": name,
            "seed": 42,
            "profile_wall_s": dt,
            "total_sim_time_s": prof["total_self_time_s"],
            "dominant_phase": dom_phase,
            "phase_breakdown_pct": phase_pct,
            "editable_subtree_share_pct": prof["editable_subtree_share_pct"],
            "editable_amdahl_4x_ceiling": prof["editable_amdahl_4x_ceiling"],
            "editable_amdahl_inf_ceiling": prof["editable_amdahl_inf_ceiling"],
            "top_editable_hotspots": prof["editable_hotspots"][:6],
        }
        print(
            f"      - {name:11s}: prof_self={prof['total_self_time_s']:.3f}s | "
            f"editable_share={prof['editable_subtree_share_pct']:.2f}% | "
            f"Amdahl_inf={prof['editable_amdahl_inf_ceiling']:.2f}x | "
            f"dominant={dom_phase}"
        )
    return profiles


def evaluate_patch(
    *,
    label: str,
    target_name: str,
    patch_path: Path,
    baseline_profile: dict[str, Any] | None = None,
    archive_dir: Path | None = None,
    source_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = _load_formal_target(target_name)
    patch_text = patch_path.read_text(encoding="utf-8")
    patch_sha = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()[:16]

    archived_rel = patch_path.as_posix()
    if archive_dir is not None:
        archive_dir.mkdir(parents=True, exist_ok=True)
        dest = archive_dir / f"{label}.patch"
        shutil.copy2(patch_path, dest)
        try:
            archived_rel = dest.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
        except ValueError:
            archived_rel = dest.as_posix()

    print(f"\n[*] Evaluating `{label}` on formal high-load `{target_name}` (patch={patch_path.name}, sha={patch_sha})...")
    ws = create_candidate(cfg, unified_diff=patch_text, repo_root=REPO_ROOT)
    try:
        # 1. Strict 8-seed process-isolated bit-exact determinism audit
        per_seed_verify: list[dict[str, Any]] = []
        all_passed = True
        for seed in ALL_VERIFY_SEEDS:
            vres = verify_candidate(
                cfg,
                candidate_id=ws.candidate_id,
                seed=seed,
                repo_root=REPO_ROOT,
                modified_files=ws.modified_files,
                multi_seed=False,
            )
            passed = bool(vres.get("passed", False))
            all_passed = all_passed and passed
            per_seed_verify.append(
                {
                    "seed": seed,
                    "split": "holdout" if seed in HOLDOUT_SEEDS else "eval",
                    "passed": passed,
                    "checked_steps": vres.get("checked_steps"),
                    "rng_matched": vres.get("rng_matched"),
                    "first_divergence_step": vres.get("first_divergence_step"),
                    "divergence_channel": vres.get("divergence_channel"),
                    "divergence_detail": vres.get("divergence_detail"),
                    "metrics": vres.get("metrics"),
                }
            )
            status_tag = "PASS" if passed else f"FAIL(step={vres.get('first_divergence_step')}, ch={vres.get('divergence_channel')})"
            print(f"      verify seed={seed:3d} ({'holdout' if seed in HOLDOUT_SEEDS else 'eval   '}): {status_tag} [steps={vres.get('checked_steps')}]")
            if not passed:
                break

        bench_res: dict[str, Any] | None = None
        if all_passed:
            print(f"      benchmarking 6 seeds x {EVAL_REPEATS} repeats (18 paired blocks = 36 isolated subprocesses)...")
            bench_res = run_paired_benchmark(
                cfg,
                candidate_id=ws.candidate_id,
                seeds=EVAL_SEEDS,
                repeats=EVAL_REPEATS,
                repo_root=REPO_ROOT,
                modified_files=ws.modified_files,
            )
            print(
                f"      => baseline={bench_res['baseline_sim_median_s']:.4f}s, "
                f"cand={bench_res['candidate_sim_median_s']:.4f}s, "
                f"speedup_sim={bench_res['speedup_sim']:.4f}x, "
                f"CI95={bench_res['ci95_sim']} ({bench_res['ci_method']})"
            )
        else:
            print("      => SKIPPED benchmark because 8-seed determinism verification failed!")

        bprof = baseline_profile or {}
        return {
            "label": label,
            "target": target_name,
            "patch_source": _rel_posix(patch_path),
            "patch_archive_path": archived_rel,
            "patch_sha256": patch_sha,
            "modified_files": ws.modified_files,
            "private_api_warnings": ws.private_api_warnings,
            "source_meta": source_meta or {},
            "verify_seeds": ALL_VERIFY_SEEDS,
            "verify_passed_count": sum(1 for r in per_seed_verify if r["passed"]),
            "verify_total_count": len(ALL_VERIFY_SEEDS),
            "verify_all_8_passed": all_passed,
            "verify_details": per_seed_verify,
            "baseline_sim_median_s": bench_res["baseline_sim_median_s"] if bench_res else None,
            "candidate_sim_median_s": bench_res["candidate_sim_median_s"] if bench_res else None,
            "speedup_sim": bench_res["speedup_sim"] if bench_res else None,
            "ci95_sim": bench_res["ci95_sim"] if bench_res else None,
            "speedup_total": bench_res["speedup_total"] if bench_res else None,
            "ci95_total": bench_res["ci95_total"] if bench_res else None,
            "ci_method": bench_res["ci_method"] if bench_res else None,
            "verdict": bench_res["verdict"] if bench_res else "VERIFY_FAILED",
            "editable_subtree_share_pct": bprof.get("editable_subtree_share_pct"),
            "editable_amdahl_inf_ceiling": bprof.get("editable_amdahl_inf_ceiling"),
            "benchmark_raw": bench_res,
        }
    finally:
        remove_candidate(ws.candidate_id, repo_root=REPO_ROOT)


def run_pams_cross_seed_sweep(workers: int = 4) -> dict[str, Any]:
    print(f"\n[4/4] Cross-Seed Multiprocessing Sweep Check on high-load PAMS (workers={workers}, 3 weights x 4 seeds = 12 runs)...")
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(REPO_ROOT), str(PAMS_VENDOR)])
    env["PYTHONHASHSEED"] = "0"
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    cmd = [
        sys.executable,
        "-P",
        "-m",
        "benchmarks.pams_abm.sweep",
        "--config",
        str(FORMAL_DIR / "pams_highload.json"),
        "--weights",
        "0.0",
        "0.5",
        "1.0",
        "--seeds-per-weight",
        "4",
        "--workers",
        str(workers),
        "--verify-against-serial",
    ]
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"sweep.py failed: {proc.stderr[-1000:]}")
    for line in reversed(proc.stdout.splitlines()):
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            data = json.loads(s)
            print(
                f"      => serial={data['serial_wall_time_s']}s, parallel({workers}w)={data['wall_time_s']}s, "
                f"speedup={data['cross_seed_speedup']}x, matched={data['trajectories_matched']}"
            )
            return data
    raise RuntimeError(f"Could not parse sweep.py JSON output: {proc.stdout[-500:]}")


def _render_markdown_summary(report: dict[str, Any]) -> str:
    lines: list[str] = [
        "# ABM-PerfAgent Formal High-Load Multi-Seed Evaluation Report",
        "",
        f"- **Generated (UTC)**: `{report['generated_utc']}`",
        f"- **Git SHA**: `{report['git_sha']}`",
        f"- **Environment**: Python `{report['environment']['python']}` on `{report['environment']['platform']}` (`{report['environment']['cpu_count']}` logical CPUs)",
        f"- **Determinism Protocol**: `{len(ALL_VERIFY_SEEDS)}` seeds (`{EVAL_SEEDS}` eval + `{HOLDOUT_SEEDS}` holdout), dual isolated subprocesses, step-by-step `float.hex()` + PRNG",
        f"- **Benchmark Protocol**: `{len(EVAL_SEEDS)}` seeds × `{EVAL_REPEATS}` paired alternating repeats = `{len(EVAL_SEEDS) * EVAL_REPEATS}` pairs (`{len(EVAL_SEEDS) * EVAL_REPEATS * 2}` isolated trace-free subprocesses), Kalibera & Jones two-level hierarchical bootstrap 95% CI",
        "",
    ]

    nf = report.get("noise_floor")
    if nf:
        lines += [
            "## 1. Machine Noise-Floor Self-Check",
            f"- Target: high-load `{nf['target']}` (`Baseline vs Baseline`, 6 seeds × 3 repeats)",
            f"- Result: **`{nf['speedup_sim']:.4f}×`**, 95% CI **`[{nf['ci95_sim'][0]:.4f}, {nf['ci95_sim'][1]:.4f}]`** (`{nf['ci_method']}`), within `[0.985, 1.015]`: `{nf['within_0985_1015']}`",
            "",
        ]

    profs = report.get("baseline_profiles") or {}
    if profs:
        lines += [
            "## 2. High-Load Baseline Profiler & Editable-Layer Attribution (for P8)",
            "| Target | Baseline Sim (s) | Dominant Phase | Editable Share (%) | Editable Amdahl 4× | Editable Amdahl ∞ Ceiling |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |",
        ]
        for name in TARGET_NAMES:
            p = profs.get(name)
            if not p:
                continue
            lines.append(
                f"| `{name}` | `{p['total_sim_time_s']:.3f}s` | `{p['dominant_phase']}` | "
                f"**`{p['editable_subtree_share_pct']:.2f}%`** | `{p['editable_amdahl_4x_ceiling']:.2f}×` | "
                f"**`{p['editable_amdahl_inf_ceiling']:.2f}×`** |"
            )
        lines.append("")

    evals = report.get("evaluations") or []
    if evals:
        lines += [
            "## 3. Candidate Evaluation Results (for P7 / P8 / README)",
            "| Label | Target | 8-Seed Determinism | Base Median (s) | Cand Median (s) | Sim Speedup | 95% CI (`hierarchical_bootstrap_95`) | Editable Share | Amdahl ∞ | Patch SHA |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
        for e in evals:
            det = f"{e['verify_passed_count']}/{e['verify_total_count']} PASS" if e["verify_all_8_passed"] else f"FAIL ({e['verify_passed_count']}/{e['verify_total_count']})"
            base_s = f"{e['baseline_sim_median_s']:.4f}" if e["baseline_sim_median_s"] is not None else "—"
            cand_s = f"{e['candidate_sim_median_s']:.4f}" if e["candidate_sim_median_s"] is not None else "—"
            sp = f"**{e['speedup_sim']:.2f}×**" if e["speedup_sim"] is not None else "—"
            ci = f"[{e['ci95_sim'][0]:.3f}, {e['ci95_sim'][1]:.3f}]" if e["ci95_sim"] else "—"
            es = f"{e['editable_subtree_share_pct']:.1f}%" if e["editable_subtree_share_pct"] is not None else "—"
            ac = f"{e['editable_amdahl_inf_ceiling']:.2f}×" if e["editable_amdahl_inf_ceiling"] is not None else "—"
            lines.append(
                f"| `{e['label']}` | `{e['target']}` | {det} | {base_s} | {cand_s} | {sp} | {ci} | {es} | {ac} | `{e['patch_sha256']}` |"
            )
        lines.append("")

    sw = report.get("pams_cross_seed_sweep")
    if sw:
        lines += [
            "## 4. Cross-Seed Multiprocessing Sweep (High-Load PAMS, for P2 / P9)",
            f"- Runs: `{sw['total_runs']}` independent simulations (`workers={sw['workers']}` vs serial)",
            f"- Serial wall time: `{sw['serial_wall_time_s']}s` → Parallel wall time: `{sw['wall_time_s']}s` → **`{sw['cross_seed_speedup']}×`** speedup, bit-exact trajectories matched: **`{sw['trajectories_matched']}`**",
            "",
        ]
    return "\n".join(lines)


def _parse_patch_spec(spec: str) -> tuple[str, str, Path]:
    # Format: label=target:path/to/file.patch
    if "=" not in spec or ":" not in spec.split("=", 1)[1]:
        raise ValueError(f"Invalid --patch spec {spec!r}; expected label=target:path/to/file.patch")
    label, rest = spec.split("=", 1)
    target, raw_path = rest.split(":", 1)
    p = Path(raw_path)
    if not p.is_absolute():
        p = (REPO_ROOT / p).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Patch file not found: {p}")
    return label.strip(), target.strip(), p


def main() -> None:
    parser = argparse.ArgumentParser(description="ABM-PerfAgent Formal High-Load Evaluation Runner")
    parser.add_argument(
        "--mode",
        choices=("preflight", "evaluate"),
        default="preflight",
        help="preflight: noise floor + 4 baseline profilers + CoreOrder control + sweep; evaluate: run formal 8-seed verify + 6x3 bench on supplied patches",
    )
    parser.add_argument(
        "--patch",
        action="append",
        default=[],
        help="Patch spec `label=target:path/to/file.patch` (repeatable)",
    )
    parser.add_argument(
        "--preflight-json",
        type=Path,
        default=REPO_ROOT / "perfagent_runs" / "formal_preflight_report.json",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
    )
    parser.add_argument(
        "--skip-sweep",
        action="store_true",
        help="Skip cross-seed multiprocessing sweep.py check in preflight mode",
    )
    parser.add_argument(
        "--sweep-workers",
        type=int,
        default=4,
    )
    args = parser.parse_args()

    out_dir = REPO_ROOT / "perfagent_runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    archive_dir = out_dir / "formal_artifacts"

    env_info = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
    }

    if args.mode == "preflight":
        noise_floor = run_noise_floor_check("schelling")
        profiles = run_baseline_profilers()
        print("\n[3/4] CoreOrder Single-Point Control (PAMS high-load, 8-seed verify + 6x3 hierarchical bootstrap)...")
        coreorder_eval = evaluate_patch(
            label="pams_coreorder_single_point",
            target_name="pams",
            patch_path=COREORDER_PATCH,
            baseline_profile=profiles.get("pams"),
            archive_dir=archive_dir,
            source_meta={"origin": "CoreOrder faithful single-point _execution incremental heappush"},
        )
        sweep_res = None if args.skip_sweep else run_pams_cross_seed_sweep(workers=args.sweep_workers)
        report = {
            "mode": "preflight",
            "generated_utc": datetime.now(timezone.utc).isoformat(),
            "git_sha": _git_sha(),
            "environment": env_info,
            "noise_floor": noise_floor,
            "baseline_profiles": profiles,
            "evaluations": [coreorder_eval],
            "pams_cross_seed_sweep": sweep_res,
        }
        out_json = args.out_json or args.preflight_json
        out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        md_path = out_json.with_suffix(".md")
        md_path.write_text(_render_markdown_summary(report), encoding="utf-8")
        print(f"\n[DONE] Preflight report saved to:\n  - {out_json}\n  - {md_path}")
        return

    # Evaluate mode: merge preflight (if present) and evaluate all provided real Agent patches
    preflight: dict[str, Any] = {}
    if args.preflight_json.is_file():
        preflight = json.loads(args.preflight_json.read_text(encoding="utf-8"))
        profiles = preflight.get("baseline_profiles") or run_baseline_profilers()
        noise_floor = preflight.get("noise_floor")
        sweep_res = preflight.get("pams_cross_seed_sweep")
        existing_evals = list(preflight.get("evaluations") or [])
    else:
        noise_floor = run_noise_floor_check("schelling")
        profiles = run_baseline_profilers()
        existing_evals = [
            evaluate_patch(
                label="pams_coreorder_single_point",
                target_name="pams",
                patch_path=COREORDER_PATCH,
                baseline_profile=profiles.get("pams"),
                archive_dir=archive_dir,
                source_meta={"origin": "CoreOrder faithful single-point _execution incremental heappush"},
            )
        ]
        sweep_res = None if args.skip_sweep else run_pams_cross_seed_sweep(workers=args.sweep_workers)

    evaluations = list(existing_evals)
    for spec in args.patch:
        label, target_name, ppath = _parse_patch_spec(spec)
        # Replace existing entry with same label if re-running
        evaluations = [e for e in evaluations if e.get("label") != label]
        ev = evaluate_patch(
            label=label,
            target_name=target_name,
            patch_path=ppath,
            baseline_profile=profiles.get(target_name),
            archive_dir=archive_dir,
            source_meta={"origin": "Dify Cloud Agent Method-2 live blind run (zero-leak RAG)"},
        )
        evaluations.append(ev)

    report = {
        "mode": "formal_final",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "git_sha": _git_sha(),
        "environment": env_info,
        "noise_floor": noise_floor,
        "baseline_profiles": profiles,
        "evaluations": evaluations,
        "pams_cross_seed_sweep": sweep_res,
    }
    out_json = args.out_json or (out_dir / "formal_benchmark_report.json")
    out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path = out_dir / "formal_benchmark_summary.md"
    md_path.write_text(_render_markdown_summary(report), encoding="utf-8")
    print(f"\n[DONE] Formal final report saved to:\n  - {out_json}\n  - {md_path}")


if __name__ == "__main__":
    main()
