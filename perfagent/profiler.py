"""ABM Phase-Aware Profiler + Editable Call-Site Attribution + Amdahl Theoretical Upper Bound Guard."""

from __future__ import annotations

import os
import pstats
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path
from typing import Any

from .sandbox import build_subprocess_env, inject_safe_path_flag
from .schema import ABMTarget, get_repo_root


def _classify_abm_phase(
    filename: str, func_name: str, phase_rules: dict[str, list[str]]
) -> str:
    """Classify a profiled frame into an ABM semantic phase without substring collisions.

    Pass 1 matches path/file-qualified rules (containing '/', ':', or '.py') across all phases
    so explicit rules like `model.py:step` in `scheduler_rng` are never shadowed by bare names.
    Pass 2 matches bare function-name rules by EXACT function name equality (preventing
    collisions such as `'move' in 'remove'`).
    """
    norm_file = filename.replace("\\", "/").lower()
    func_lower = func_name.lower()
    haystack = f"{norm_file}:{func_lower}"

    # Pass 1: path / file-qualified rules
    for phase, patterns in phase_rules.items():
        for pat in patterns:
            p = pat.replace("\\", "/").strip().lower()
            if not p:
                continue
            if ":" in p:
                file_pat, fn_pat = p.rsplit(":", 1)
                if (file_pat in norm_file) and (func_lower == fn_pat):
                    return phase
            elif "/" in p or p.endswith(".py"):
                if p in norm_file:
                    return phase

    # Pass 2: bare function-name rules (exact equality only!)
    for phase, patterns in phase_rules.items():
        for pat in patterns:
            p = pat.replace("\\", "/").strip().lower()
            if not p or ":" in p or "/" in p or p.endswith(".py"):
                continue
            if func_lower == p or haystack.endswith(f":{p}"):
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


def _normalize_short_file(filename: str, root_posix: str) -> str:
    short_file = filename.replace("\\", "/")
    norm_root = os.path.normcase(root_posix).replace("\\", "/").rstrip("/")
    norm_short = os.path.normcase(short_file).replace("\\", "/")
    if norm_short.startswith(norm_root + "/"):
        return short_file[len(root_posix.rstrip("/")) + 1 :]
    return short_file


def _is_editable_file(short_file: str, editable_paths: list[str]) -> bool:
    sf = os.path.normcase(short_file).replace("\\", "/").lstrip("./")
    for ep in editable_paths:
        nep = os.path.normcase(ep.replace("\\", "/").strip()).replace("\\", "/").rstrip("/")
        if sf == nep or sf.startswith(nep + "/"):
            return True
    return False


def _compute_editable_attribution(
    stats_map: dict[tuple[str, int, str], tuple[Any, ...]],
    root_posix: str,
    editable_paths: list[str],
    total_self_s: float,
) -> tuple[float, list[dict[str, Any]]]:
    """Attribute downstream callee self-time back to editable call-sites via cProfile callers graph.

    Computes:
      1. `editable_cut_fraction`: total fraction of simulation self-time spent directly in OR
         transitively called from `editable_paths` (the true Amdahl ceiling for editable refactors).
      2. `editable_hotspots`: top editable functions ranked by attributed self-time so even
         lightweight LLMs immediately know which editable method drives C/framework hotspots.
    """
    editable_nodes: set[tuple[str, int, str]] = set()
    short_files: dict[tuple[str, int, str], str] = {}
    for key in stats_map:
        sf = _normalize_short_file(key[0], root_posix)
        short_files[key] = sf
        if _is_editable_file(sf, editable_paths):
            editable_nodes.add(key)

    attributed_s: dict[tuple[str, int, str], float] = {k: 0.0 for k in editable_nodes}
    editable_cut_s = 0.0

    for key, (_cc, _nc, tt, _ct, callers) in stats_map.items():
        if tt <= 0.0:
            continue
        if key in editable_nodes:
            attributed_s[key] += tt
            editable_cut_s += tt
            continue

        # Walk upward along callers to find the nearest editable ancestor(s)
        found_editable: list[tuple[tuple[str, int, str], float]] = []
        visited: set[tuple[str, int, str]] = {key}
        queue: deque[tuple[tuple[str, int, str], float]] = deque([(key, 1.0)])
        while queue:
            cur, weight = queue.popleft()
            cur_callers = stats_map.get(cur, (0, 0, 0.0, 0.0, {}))[4]
            if not cur_callers:
                continue
            # Weight by call count from each caller (pstats caller value is (cc, nc, tt, ct))
            caller_weights: list[tuple[tuple[str, int, str], float]] = []
            w_sum = 0.0
            for caller_key, cdata in cur_callers.items():
                w = float(cdata[1] if isinstance(cdata, tuple) and len(cdata) > 1 else 1.0)
                w = max(w, 1.0)
                caller_weights.append((caller_key, w))
                w_sum += w
            if w_sum <= 0.0:
                continue
            for caller_key, w in caller_weights:
                share = weight * (w / w_sum)
                if caller_key in editable_nodes:
                    found_editable.append((caller_key, share))
                elif caller_key not in visited:
                    visited.add(caller_key)
                    queue.append((caller_key, share))

        if found_editable:
            editable_cut_s += tt
            share_total = sum(w for _, w in found_editable) or 1.0
            for ed_key, w in found_editable:
                attributed_s[ed_key] += tt * (w / share_total)

    editable_hotspots: list[dict[str, Any]] = []
    for key in editable_nodes:
        _cc, nc, tt, ct, _callers = stats_map[key]
        attr_s = attributed_s.get(key, tt)
        attr_frac = attr_s / total_self_s
        editable_hotspots.append(
            {
                "function": key[2],
                "file": short_files[key],
                "line": key[1],
                "ncalls": nc,
                "direct_self_pct": round(100.0 * tt / total_self_s, 2),
                "attributed_pct": round(100.0 * attr_frac, 2),
                "cum_pct": round(100.0 * ct / total_self_s, 2),
                "amdahl_4x_ceiling": _amdahl_speedup(attr_frac, 4.0),
                "amdahl_inf_ceiling": _amdahl_speedup(attr_frac, None),
            }
        )
    editable_hotspots.sort(key=lambda r: r["attributed_pct"], reverse=True)
    return min(1.0, editable_cut_s / total_self_s), editable_hotspots


def profile_target(
    target: ABMTarget,
    candidate_id: str | None = None,
    seed: int | None = None,
    top_k: int = 12,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Run cProfile on the target ABM workload and produce 4-phase + editable call-site attribution."""
    root = (repo_root or get_repo_root()).resolve()
    chosen_seed = seed if seed is not None else target.workload.seeds[0]
    python_exe = sys.executable
    env = build_subprocess_env(target, candidate_id=candidate_id, repo_root=root)

    with tempfile.TemporaryDirectory(prefix="perfagent_prof_") as tmpdir:
        prof_path = Path(tmpdir) / "run.prof"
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
        try:
            proc = subprocess.run(
                profiled_cmd,
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                timeout=target.workload.timeout_s,
            )
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "target": target.name,
                "candidate_id": candidate_id,
                "seed": chosen_seed,
                "error": f"Profiler timed out after {target.workload.timeout_s}s.",
            }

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
        root_posix = root.as_posix()

        phase_self_s: dict[str, float] = {phase: 0.0 for phase in target.abm_phases}
        phase_self_s.setdefault("other", 0.0)

        rows: list[dict[str, Any]] = []
        for (filename, lineno, func_name), (_cc, nc, tt, ct, _callers) in stats.stats.items():
            phase = _classify_abm_phase(filename, func_name, target.abm_phases)
            phase_self_s[phase] = phase_self_s.get(phase, 0.0) + tt
            short_file = _normalize_short_file(filename, root_posix)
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

        editable_cut_frac, editable_hotspots = _compute_editable_attribution(
            stats.stats, root_posix, target.editable_paths, total_self_s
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

    editable_amdahl_4x = _amdahl_speedup(editable_cut_frac, 4.0)
    editable_amdahl_inf = _amdahl_speedup(editable_cut_frac, None)

    phase_pct = {item["phase"]: item["pct"] for item in phase_breakdown}
    advisories: list[str] = []
    env_pct = phase_pct.get("environment_state", 0.0)
    dec_pct = phase_pct.get("agent_decision", 0.0)
    chars = target.abm_characteristics

    if env_pct >= 25.0:
        advisories.append(
            f"[ABM Environment Bottleneck] Shared environment layer accounts for {env_pct:.1f}% "
            f"of self-time ({chars.shared_environment_type}). Prioritize algorithmic / data-structure "
            "improvements before micro-tuning low-share arithmetic."
        )
    if dec_pct < 10.0:
        advisories.append(
            f"[Amdahl Guard] Agent decision self-time is only {dec_pct:.1f}% "
            f"(4x speedup ceiling = {_amdahl_speedup(dec_pct / 100.0, 4.0)}x). "
            "Avoid porting small agent math to C++ or fine-grained threads where FFI/sync overhead dominates."
        )
    if chars.intra_step_sync_barrier and chars.typical_intra_step_batch_size <= 512:
        advisories.append(
            f"[ABM Parallelism Granularity] Intra-step sync barrier caps per-step batch at ~{chars.typical_intra_step_batch_size} rows; "
            "avoid fine-grained intra-step multithreading. Lift multi-seed parallelism to cross-seed multiprocessing."
        )
    if chars.rng_decoupling_required:
        advisories.append(
            "[RNG-Compute Decoupling] Preserve exact PRNG draw sequence and submission order; "
            "any reordering risks butterfly-effect divergence across simulation steps."
        )

    md_lines = [
        f"### ABM Profile Report: `{target.name}` ({target.framework}, seed={chosen_seed})",
        f"- **Total profiled self-time**: `{total_self_s:.4f}s`",
        f"- **Editable-Cut Reachable Share**: `{100.0 * editable_cut_frac:.2f}%` "
        f"(Amdahl 4x ceiling `{editable_amdahl_4x:.3f}x`, ∞ ceiling `{editable_amdahl_inf:.3f}x`)",
        f"- **Editable files**: `{', '.join(target.editable_paths)}` "
        "(use `symbol_edits` with `'ClassName.method_name'`, `'ClassName'`, or `action='add_import'`/`'add_method'`)",
        "",
        "#### Editable Call-Site Attribution (Where You Can Actually Edit)",
        "| Editable Function | File:Line | Calls | Direct Self % | Attributed Subtree % | Amdahl ∞ Ceiling |",
        "| :--- | :--- | ---: | ---: | ---: | ---: |",
    ]
    for eh in editable_hotspots[:8]:
        md_lines.append(
            f"| `{eh['function']}` | `{eh['file']}:{eh['line']}` | {eh['ncalls']} | "
            f"{eh['direct_self_pct']:.2f}% | {eh['attributed_pct']:.2f}% | {eh['amdahl_inf_ceiling']:.3f}x |"
        )
    md_lines += [
        "",
        "#### ABM 4-Phase Breakdown (Flat Self-Time)",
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
        "#### Top Hotspots (by flat self-time)",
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

    top_funcs = ", ".join(h["function"] for h in top_hotspots[:6])
    dominant_phase = phase_breakdown[0]["phase"] if phase_breakdown else "environment_state"
    dominant_pct = phase_breakdown[0]["pct"] if phase_breakdown else 0.0
    rag_query = (
        f"ABM performance optimization analysis for {target.framework} ({target.domain}): "
        f"dominant phase {dominant_phase} ({dominant_pct:.1f}%), "
        f"editable subtree share {100.0 * editable_cut_frac:.1f}%, "
        f"agent_decision ({dec_pct:.1f}%), top hotspot functions: {top_funcs}. "
        f"Environment: {chars.shared_environment_type}. "
        f"Preserve strict determinism, PRNG draw order, and IEEE 754 semantics."
    )

    editable_sources: dict[str, str] = {}
    total_src_chars = 0
    for rel in target.editable_paths:
        src_path = root / rel
        if src_path.is_file():
            content = src_path.read_text(encoding="utf-8")
            if total_src_chars + len(content) <= 24_000:
                editable_sources[rel] = content
                total_src_chars += len(content)
            else:
                editable_sources[rel] = (
                    f"[Omitted from inline profile due to size ({len(content)} chars); "
                    f"call POST /read_source with path='{rel}' to inspect specific symbols or line ranges.]"
                )

    return {
        "ok": True,
        "target": target.name,
        "framework": target.framework,
        "domain": target.domain,
        "candidate_id": candidate_id,
        "seed": chosen_seed,
        "total_self_time_s": round(total_self_s, 6),
        "editable_subtree_share_pct": round(100.0 * editable_cut_frac, 2),
        "editable_amdahl_4x_ceiling": editable_amdahl_4x,
        "editable_amdahl_inf_ceiling": editable_amdahl_inf,
        "editable_hotspots": editable_hotspots[:top_k],
        "abm_phase_breakdown": phase_breakdown,
        "top_hotspots": top_hotspots,
        "abm_advisories": advisories,
        "editable_paths": target.editable_paths,
        "protected_paths": target.protected_paths,
        "editable_sources": editable_sources,
        "rag_query": rag_query,
        "summary_markdown": "\n".join(md_lines),
    }
