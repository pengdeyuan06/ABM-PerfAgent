"""Strict Step-by-Step Full-State & RNG Butterfly-Effect Verifier for PAMS ABM (PROTECTED)."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
from pathlib import Path
from typing import Any

from pams.logs.base import ExecutionLog, ExpirationLog, Logger, MarketStepEndLog
from pams.runners import SequentialRunner

from benchmarks.pams_abm.adapter import AdaptiveMarket


def _float_hex(val: float | None) -> str | None:
    return None if val is None else float(val).hex()


def _logical_book(order_book) -> list[tuple]:
    # Sort logically by priority order (exact same sequence as repeated heappop)
    ordered = sorted(order_book.priority_queue)
    return [
        (
            o.order_id,
            o.agent_id,
            o.is_buy,
            _float_hex(o.price),
            o.volume,
            o.placed_at,
            o.ttl,
        )
        for o in ordered
    ]


class FullStateTraceLogger(Logger):
    """Read-only step-by-step trace collector for butterfly-effect verification."""

    def __init__(self) -> None:
        super().__init__()
        self.steps: list[dict[str, Any]] = []
        self._cur_executions: list[tuple] = []
        self._cur_expirations: list[tuple] = []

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
            (
                log.time,
                log.buy_order_id,
                log.sell_order_id,
                log.buy_agent_id,
                log.sell_agent_id,
                _float_hex(log.price),
                log.volume,
            )
        )

    def process_expiration_log(self, log: ExpirationLog) -> None:
        self._cur_expirations.append(
            (
                log.time,
                log.order_id,
                log.agent_id,
                log.is_buy,
                _float_hex(log.price),
                log.volume,
            )
        )

    def process_market_step_end_log(self, log: MarketStepEndLog) -> None:
        market = log.market
        sim = market.simulator
        accounts = [
            (
                aid,
                _float_hex(agent.cash_amount),
                tuple(sorted(agent.asset_volumes.items())),
            )
            for aid, agent in sorted(sim.id2agent.items())
        ]
        # Sort expirations only if order within same expiry batch is irrelevant?
        # Keep exact emitted order to guarantee strict log equivalence!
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


def _capture_trace(config_path: Path, seed: int, use_upstream: bool) -> dict[str, Any]:
    settings = json.loads(config_path.read_text(encoding="utf-8"))
    if not use_upstream:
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
        (
            aid,
            hashlib.sha256(repr(agent.prng.getstate()).encode("utf-8")).hexdigest(),
        )
        for aid, agent in sorted(runner.simulator.id2agent.items())
    ]
    return {
        "steps": logger.steps,
        "root_rng_hash": rng_hash,
        "agent_rng_hashes": agent_rng_hashes,
        "total_executions": sum(len(s["executions"]) for s in logger.steps),
        "total_expirations": sum(len(s["expirations"]) for s in logger.steps),
    }


def verify_pams(config_path: Path, seed: int) -> dict[str, Any]:
    ref = _capture_trace(config_path, seed, use_upstream=True)
    cand = _capture_trace(config_path, seed, use_upstream=False)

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
                    f"ref_len={len(r_s[ch]) if isinstance(r_s[ch], list) else 1}, "
                    f"cand_len={len(c_s[ch]) if isinstance(c_s[ch], list) else 1}. "
                    f"ref_sample={str(r_s[ch])[:240]} | cand_sample={str(c_s[ch])[:240]}"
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
    args = parser.parse_args()
    verdict = verify_pams(args.config, args.seed)
    print(json.dumps(verdict, ensure_ascii=False))
    raise SystemExit(0 if verdict["passed"] else 1)


if __name__ == "__main__":
    main()
