"""ABM Phase-Aware Profiler + Amdahl Theoretical Upper Bound Guard."""

from __future__ import annotations

import pstats
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .sandbox import build_subprocess_env, inject_safe_path_flag
from .schema import ABMTarget, get_repo_root


def _classify_abm_phase(
    filename: str, func_name: str, phase_rules: dict[str, list[str]]
) -> str:
    haystack = f"{filename.replace(chr(92), '/')}:{func_name}".lower()
    for phase, patterns in phase_rules.items():
        for pat in patterns:
            if pat.lower() in haystack:
                return phase
    return "other"


def _amdahl_speedup(fraction: float, local_speedup: float | None) -> float:
    p = max(0.0, min(1.0, fraction))
    if p == 0.0:
        return 1.0
    if local_speedup is None:
        return round(1.0 / max(1.0 - p, 1e-6), 4)
    return round(1.0 / ((1.0 - p) + p / local_speedup), 4)


def _format_command(
    template: list[str], python_exe: str, seed: int, repo_root: Path
) -> list[str]:
    return [
        tok.format(python=python_exe, seed=seed, repo_root=str(repo_root))
        for tok in template
    ]


def profile_target(
    target: ABMTarget,
    candidate_id: str | None = None,
    seed: int | None = None,
    top_k: int = 12,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Run cProfile on the target ABM workload and produce an ABM 4-phase breakdown + Amdahl advice."""
    root = repo_root or get_repo_root()
    chosen_seed = seed if seed is not None else target.workload.seeds[0]
    python_exe = sys.executable
    env = build_subprocess_env(target, candidate_id=candidate_id, repo_root=root)

    with tempfile.TemporaryDirectory(prefix="perfagent_prof_") as tmpdir:
        prof_path = Path(tmpdir) / "run.prof"
        # If profile_cmd contains {prof_path}, the runner profiles strictly the simulation loop
        # (excluding Python/NumPy/Mesa import startup noise). Otherwise wrap with -m cProfile.
        if any("{prof_path}" in tok for tok in target.workload.profile_cmd):
            profiled_cmd = [
                tok.format(
                    python=python_exe,
                    seed=chosen_seed,
                    repo_root=str(root),
                    prof_path=str(prof_path),
                )
                for tok in target.workload.profile_cmd
            ]
        else:
            raw_cmd = _format_command(target.workload.profile_cmd, python_exe, chosen_seed, root)
            if Path(raw_cmd[0]).name.lower().startswith("python"):
                profiled_cmd = [raw_cmd[0], "-m", "cProfile", "-o", str(prof_path), *raw_cmd[1:]]
            else:
                profiled_cmd = [python_exe, "-m", "cProfile", "-o", str(prof_path), *raw_cmd]

        profiled_cmd = inject_safe_path_flag(profiled_cmd)
        proc = subprocess.run(
            profiled_cmd,
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            timeout=target.workload.timeout_s,
        )
        if proc.returncode != 0 or not prof_path.is_file():
            return {
                "ok": False,
                "target": target.name,
                "candidate_id": candidate_id,
                "seed": chosen_seed,
                "returncode": proc.returncode,
                "stderr": proc.stderr[-2000:],
                "stdout": proc.stdout[-1000:],
            }

        stats = pstats.Stats(str(prof_path))
        total_self_s = sum(tt for (_, _, tt, _, _) in stats.stats.values()) or 1e-9

        phase_self_s: dict[str, float] = {phase: 0.0 for phase in target.abm_phases}
        phase_self_s.setdefault("other", 0.0)

        rows: list[dict[str, Any]] = []
        for (filename, lineno, func_name), (cc, nc, tt, ct, _callers) in stats.stats.items():
            phase = _classify_abm_phase(filename, func_name, target.abm_phases)
            phase_self_s[phase] = phase_self_s.get(phase, 0.0) + tt
            short_file = filename.replace("\\", "/")
            root_posix = root.as_posix()
            if short_file.startswith(root_posix + "/"):
                short_file = short_file[len(root_posix) + 1 :]
            rows.append(
                {
                    "function": func_name,
                    "file": short_file,
                    "line": lineno,
                    "abm_phase": phase,
                    "ncalls": nc,
                    "self_time_s": round(tt, 6),
                    "cum_time_s": round(ct, 6),
                    "self_pct": round(100.0 * tt / total_self_s, 2),
                    "cum_pct": round(100.0 * ct / total_self_s, 2),
                    "amdahl_4x_ceiling": _amdahl_speedup(tt / total_self_s, 4.0),
                    "amdahl_inf_ceiling": _amdahl_speedup(tt / total_self_s, None),
                }
            )

    rows.sort(key=lambda r: r["self_time_s"], reverse=True)
    top_hotspots = rows[:top_k]

    phase_breakdown: list[dict[str, Any]] = []
    for phase, sec in sorted(phase_self_s.items(), key=lambda kv: kv[1], reverse=True):
        frac = sec / total_self_s
        phase_breakdown.append(
            {
                "phase": phase,
                "self_time_s": round(sec, 6),
                "pct": round(100.0 * frac, 2),
                "amdahl_4x_ceiling": _amdahl_speedup(frac, 4.0),
                "amdahl_inf_ceiling": _amdahl_speedup(frac, None),
            }
        )

    # Generate ABM-specific architectural advisories
    phase_pct = {item["phase"]: item["pct"] for item in phase_breakdown}
    advisories: list[str] = []
    env_pct = phase_pct.get("environment_state", 0.0)
    dec_pct = phase_pct.get("agent_decision", 0.0)
    chars = target.abm_characteristics

    if env_pct >= 35.0:
        advisories.append(
            f"[ABM Environment Bottleneck] Shared environment layer accounts for {env_pct:.1f}% "
            f"of self-time ({chars.shared_environment_type}). Prioritize algorithmic / data-structure "
            "improvements (incremental heap, lazy/set expiration, spatial indexing) before touching agent math."
        )
    if dec_pct < 10.0:
        advisories.append(
            f"[Amdahl Guard] Agent decision math is only {dec_pct:.1f}% of self-time "
            f"(4x speedup ceiling = {_amdahl_speedup(dec_pct / 100.0, 4.0)}x). "
            "Do NOT port small agent math to C++ or fine-grained threads: FFI/packing overhead will likely cause negative speedup."
        )
    if chars.intra_step_sync_barrier and chars.typical_intra_step_batch_size <= 512:
        advisories.append(
            f"[ABM Parallelism Granularity] Intra-step sync barrier caps per-step batch at ~{chars.typical_intra_step_batch_size} rows; "
            "avoid fine-grained intra-step multithreading. For multi-seed experiments, lift parallelism to lock-free cross-seed multiprocessing."
        )
    if chars.rng_decoupling_required:
        advisories.append(
            "[RNG-Compute Decoupling] Preserve exact PRNG draw sequence and submission order; "
            "any reordering risks butterfly-effect divergence across simulation steps."
        )

    md_lines = [
        f"### ABM Profile Report: `{target.name}` ({target.framework}, seed={chosen_seed})",
        f"- **Total profiled self-time**: `{total_self_s:.4f}s`",
        f"- **Editable files**: `{', '.join(target.editable_paths)}` (verbatim full source included in `editable_sources` JSON field — read it directly before patching; `symbol_edits` accepts `'ClassName.method_name'` or full `'ClassName'`)",
        "",
        "#### ABM 4-Phase Breakdown & Amdahl Ceilings",
        "| ABM Phase | Self Time (s) | Share (%) | Amdahl Ceiling (4x) | Amdahl Ceiling (inf) |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for item in phase_breakdown:
        md_lines.append(
            f"| `{item['phase']}` | {item['self_time_s']:.4f} | {item['pct']:.2f}% | "
            f"{item['amdahl_4x_ceiling']:.4f}x | {item['amdahl_inf_ceiling']:.4f}x |"
        )
    md_lines += [
        "",
        "#### Top Hotspots (by self-time)",
        "| Function | File:Line | Phase | Calls | Self % | Cum % |",
        "| :--- | :--- | :--- | ---: | ---: | ---: |",
    ]
    for h in top_hotspots[:8]:
        md_lines.append(
            f"| `{h['function']}` | `{h['file']}:{h['line']}` | `{h['abm_phase']}` | "
            f"{h['ncalls']} | {h['self_pct']:.2f}% | {h['cum_pct']:.2f}% |"
        )
    if advisories:
        md_lines += ["", "#### ABM-Specific Advisories"] + [f"- {a}" for a in advisories]

    # Build a clean natural-language RAG query (avoids raw JSON punctuation noise in Dify retrieval)
    top_funcs = ", ".join(h["function"] for h in top_hotspots[:6])
    dominant_phase = phase_breakdown[0]["phase"] if phase_breakdown else "environment_state"
    dominant_pct = phase_breakdown[0]["pct"] if phase_breakdown else 0.0
    rag_query = (
        f"ABM performance optimization analysis for {target.framework} ({target.domain}): "
        f"dominant phase {dominant_phase} ({dominant_pct:.1f}%), "
        f"agent_decision ({dec_pct:.1f}%), top hotspot functions: {top_funcs}. "
        f"Environment: {chars.shared_environment_type}. "
        f"Preserve strict determinism, PRNG draw order, and IEEE 754 semantics."
    )

    # Include verbatim editable target source files (read-only exam paper, zero spoilers)
    # so Dify Agents never hallucinate nonexistent attributes from truncated RAG chunks.
    editable_sources: dict[str, str] = {}
    for rel in target.editable_paths:
        src_path = root / rel
        if src_path.is_file():
            editable_sources[rel] = src_path.read_text(encoding="utf-8")

    return {
        "ok": True,
        "target": target.name,
        "framework": target.framework,
        "domain": target.domain,
        "candidate_id": candidate_id,
        "seed": chosen_seed,
        "total_self_time_s": round(total_self_s, 6),
        "abm_phase_breakdown": phase_breakdown,
        "top_hotspots": top_hotspots,
        "abm_advisories": advisories,
        "editable_paths": target.editable_paths,
        "protected_paths": target.protected_paths,
        "editable_sources": editable_sources,
        "rag_query": rag_query,
        "summary_markdown": "\n".join(md_lines),
    }
