"""Strict Process-Isolated Step-by-Step Full-State & RNG Butterfly-Effect Verifier for PAMS ABM (PROTECTED)."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def _write_ipc_result(payload: dict[str, Any]) -> None:
    out_path = os.environ.get("PERFAGENT_RESULT_FILE")
    if not out_path:
        return
    wrapped = dict(payload)
    nonce = os.environ.get("PERFAGENT_RESULT_NONCE")
    if nonce:
        wrapped["_nonce"] = nonce
    Path(out_path).write_text(json.dumps(wrapped, ensure_ascii=False), encoding="utf-8")


def _float_hex(val: float | None) -> str | None:
    return None if val is None else float(val).hex()


def _logical_book(order_book) -> list[list[Any]]:
    ordered = sorted(order_book.priority_queue)
    return [
        [
            o.order_id,
            o.agent_id,
            o.is_buy,
            _float_hex(o.price),
            o.volume,
            o.placed_at,
            o.ttl,
        ]
        for o in ordered
    ]


def _capture_trace(config_path: Path, seed: int, use_upstream: bool) -> dict[str, Any]:
    from pams.logs.base import ExecutionLog, ExpirationLog, Logger, MarketStepEndLog
    from pams.runners import SequentialRunner

    class FullStateTraceLogger(Logger):
        def __init__(self) -> None:
            super().__init__()
            self.steps: list[dict[str, Any]] = []
            self._cur_executions: list[list[Any]] = []
            self._cur_expirations: list[list[Any]] = []

        def write(self, log) -> None:
            if isinstance(log, ExecutionLog):
                self.process_execution_log(log)
            elif isinstance(log, ExpirationLog):
                self.process_expiration_log(log)

        def bulk_write(self, logs) -> None:
            for log in logs:
                self.write(log)

        def process_execution_log(self, log: ExecutionLog) -> None:
            self._cur_executions.append(
                [
                    log.time,
                    log.buy_order_id,
                    log.sell_order_id,
                    log.buy_agent_id,
                    log.sell_agent_id,
                    _float_hex(log.price),
                    log.volume,
                ]
            )

        def process_expiration_log(self, log: ExpirationLog) -> None:
            self._cur_expirations.append(
                [
                    log.time,
                    log.order_id,
                    log.agent_id,
                    log.is_buy,
                    _float_hex(log.price),
                    log.volume,
                ]
            )

        def process_market_step_end_log(self, log: MarketStepEndLog) -> None:
            market = log.market
            sim = market.simulator
            accounts = [
                [
                    aid,
                    _float_hex(agent.cash_amount),
                    [[k, v] for k, v in sorted(agent.asset_volumes.items())],
                ]
                for aid, agent in sorted(sim.id2agent.items())
            ]
            self.steps.append(
                {
                    "step": market.get_time(),
                    "market_price": _float_hex(market.get_market_price()),
                    "executions": list(self._cur_executions),
                    "expirations": list(self._cur_expirations),
                    "buy_book": _logical_book(market.buy_order_book),
                    "sell_book": _logical_book(market.sell_order_book),
                    "accounts": accounts,
                }
            )
            self._cur_executions.clear()
            self._cur_expirations.clear()

    settings = json.loads(config_path.read_text(encoding="utf-8"))
    if not use_upstream:
        from benchmarks.pams_abm.adapter import AdaptiveMarket

        settings = copy.deepcopy(settings)
        settings["Market"]["class"] = "AdaptiveMarket"

    prng = random.Random(seed)
    logger = FullStateTraceLogger()
    runner = SequentialRunner(settings=settings, prng=prng, logger=logger)
    if not use_upstream:
        runner.class_register(AdaptiveMarket)
    runner.main()

    rng_hash = hashlib.sha256(repr(prng.getstate()).encode("utf-8")).hexdigest()
    agent_rng_hashes = [
        [
            aid,
            hashlib.sha256(repr(agent.prng.getstate()).encode("utf-8")).hexdigest(),
        ]
        for aid, agent in sorted(runner.simulator.id2agent.items())
    ]
    return {
        "steps": logger.steps,
        "root_rng_hash": rng_hash,
        "agent_rng_hashes": agent_rng_hashes,
        "total_executions": sum(len(s["executions"]) for s in logger.steps),
        "total_expirations": sum(len(s["expirations"]) for s in logger.steps),
    }


def _run_child_trace(config_path: Path, seed: int, mode: str, repo_root: Path) -> dict[str, Any]:
    with tempfile.NamedTemporaryFile(prefix=f"pams_{mode}_", suffix=".json", delete=False) as tmp:
        out_path = Path(tmp.name)
    cmd = [
        sys.executable,
        "-P",
        "-m",
        "benchmarks.pams_abm.verifier",
        "--config",
        str(config_path),
        "--seed",
        str(seed),
        "--mode",
        mode,
        "--trace-out",
        str(out_path),
    ]
    env = os.environ.copy()
    env.pop("PERFAGENT_RESULT_FILE", None)
    env.pop("PERFAGENT_RESULT_NONCE", None)
    env["PYTHONHASHSEED"] = "0"
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    env["NUMEXPR_NUM_THREADS"] = "1"
    if mode == "ref":
        env["PYTHONPATH"] = os.pathsep.join(
            [str(repo_root.resolve()), str((repo_root / "vendor" / "pams").resolve())]
        )
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(repo_root),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"PAMS {mode} subprocess failed (exit={proc.returncode}): "
                f"{(proc.stderr or proc.stdout)[-1000:]}"
            )
        return json.loads(out_path.read_text(encoding="utf-8"))
    finally:
        out_path.unlink(missing_ok=True)


def _describe_channel_diff(ref_val: Any, cand_val: Any) -> str:
    if isinstance(ref_val, list) and isinstance(cand_val, list):
        if len(ref_val) != len(cand_val):
            return (
                f"ref_len={len(ref_val)}, cand_len={len(cand_val)}. "
                f"ref_sample={str(ref_val)[:200]} | cand_sample={str(cand_val)[:200]}"
            )
        for idx, (rv, cv) in enumerate(zip(ref_val, cand_val)):
            if rv != cv:
                return f"first_diff_index={idx}: ref={str(rv)[:200]} | cand={str(cv)[:200]}"
    return f"ref={str(ref_val)[:220]} | cand={str(cand_val)[:220]}"


def _resolve_repo_root(repo_root: Path | None = None) -> Path:
    """Resolve the true repository root (containing vendor/pams), even when loaded from a candidate overlay."""
    if repo_root is not None:
        return repo_root.resolve()
    cwd = Path.cwd().resolve()
    if (cwd / "vendor" / "pams").is_dir() and (cwd / "perfagent").is_dir():
        return cwd
    file_root = Path(__file__).resolve().parent.parent.parent
    if (file_root / "vendor" / "pams").is_dir():
        return file_root
    return cwd


def verify_pams(config_path: Path, seed: int, repo_root: Path | None = None) -> dict[str, Any]:
    root = _resolve_repo_root(repo_root)
    ref = _run_child_trace(config_path, seed, mode="ref", repo_root=root)
    cand = _run_child_trace(config_path, seed, mode="cand", repo_root=root)

    ref_steps = ref["steps"]
    cand_steps = cand["steps"]
    checked = min(len(ref_steps), len(cand_steps))

    if len(ref_steps) != len(cand_steps):
        return {
            "passed": False,
            "checked_steps": checked,
            "first_divergence_step": checked,
            "divergence_channel": "step_count",
            "divergence_detail": f"Reference ran {len(ref_steps)} steps, candidate ran {len(cand_steps)} steps.",
            "rng_matched": False,
            "summary": "Step count mismatch between upstream PAMS and candidate.",
        }

    channels = ("market_price", "executions", "expirations", "buy_book", "sell_book", "accounts")
    for idx in range(checked):
        r_s = ref_steps[idx]
        c_s = cand_steps[idx]
        step_no = r_s["step"]
        for ch in channels:
            if r_s[ch] != c_s[ch]:
                detail = (
                    f"At simulation step {step_no}, channel `{ch}` diverged! "
                    f"{_describe_channel_diff(r_s[ch], c_s[ch])}"
                )
                return {
                    "passed": False,
                    "checked_steps": idx + 1,
                    "first_divergence_step": step_no,
                    "divergence_channel": ch,
                    "divergence_detail": detail,
                    "rng_matched": ref["root_rng_hash"] == cand["root_rng_hash"]
                    and ref["agent_rng_hashes"] == cand["agent_rng_hashes"],
                    "summary": f"Butterfly-effect divergence at step {step_no} in `{ch}`.",
                }

    rng_matched = (
        ref["root_rng_hash"] == cand["root_rng_hash"]
        and ref["agent_rng_hashes"] == cand["agent_rng_hashes"]
    )
    if not rng_matched:
        return {
            "passed": False,
            "checked_steps": checked,
            "first_divergence_step": checked,
            "divergence_channel": "rng_state",
            "divergence_detail": "All step snapshots matched, but final PRNG internal state diverged!",
            "rng_matched": False,
            "summary": "PRNG state divergence detected.",
        }

    return {
        "passed": True,
        "checked_steps": checked,
        "first_divergence_step": None,
        "divergence_channel": None,
        "divergence_detail": None,
        "rng_matched": True,
        "metrics": {
            "total_executions": ref["total_executions"],
            "total_expirations": ref["total_expirations"],
            "root_rng_sha256_prefix": ref["root_rng_hash"][:16],
        },
        "summary": (
            f"100% deterministic match across all {checked} steps "
            f"({ref['total_executions']} executions, {ref['total_expirations']} expirations, "
            "order books, accounts, and all PRNG states identical)."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parent / "workload_abm.json",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--repo-root", type=Path, default=None)
    parser.add_argument("--mode", choices=("verify", "ref", "cand"), default="verify")
    parser.add_argument("--trace-out", type=Path, default=None)
    args = parser.parse_args()

    if args.mode in ("ref", "cand"):
        if args.trace_out is None:
            raise ValueError("--trace-out is required when --mode is ref or cand")
        trace = _capture_trace(args.config, args.seed, use_upstream=(args.mode == "ref"))
        args.trace_out.write_text(json.dumps(trace, ensure_ascii=False), encoding="utf-8")
        return

    verdict = verify_pams(args.config, args.seed, repo_root=args.repo_root)
    _write_ipc_result(verdict)
    print(json.dumps(verdict, ensure_ascii=False))
    raise SystemExit(0 if verdict["passed"] else 1)


if __name__ == "__main__":
    main()
