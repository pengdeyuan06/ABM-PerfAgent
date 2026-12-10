"""Server-side Hard Termination & Budget Circuit-Breaker for Autonomous ABM-PerfAgent Loops.

Enforces 5 explicit stop conditions so an autonomous Dify Agent (ReAct / Function Calling)
can never enter an infinite retry loop or burn API quota:
  1. STOP_MAX_ATTEMPTS         — total candidate patch attempts exhausted (default: 3)
  2. STOP_CONSECUTIVE_FAILURES — 2 consecutive failures (CoreOrder BLOCKED rule)
  3. STOP_GOAL_ACHIEVED        — candidate ACCEPTED meeting target_speedup (default: 1.25x)
  4. STOP_AMDAHL_CEILING       — highest editable phase Amdahl 4x ceiling < 1.05x
  5. STOP_ANTI_CHEAT           — zero-tolerance stop on tampering with protected_paths
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class OptimizationSession:
    session_id: str
    target: str
    max_attempts: int = 3
    max_consecutive_failures: int = 2
    target_speedup: float = 1.25
    amdahl_min_ceiling: float = 1.05
    stop_on_anti_cheat: bool = True

    attempts_used: int = 0
    consecutive_failures: int = 0
    accepted_count: int = 0
    best_speedup: float = 1.0
    stopped: bool = False
    stop_reason: str | None = None
    history: list[dict[str, Any]] = field(default_factory=list)

    def status_block(self, next_hint: str | None = None) -> dict[str, Any]:
        if self.stopped:
            instruction = (
                f"STOP IMMEDIATELY ({self.stop_reason}). Do NOT call any further mutation/benchmark tools; "
                "output the final auditable summary report citing all recorded evidence."
            )
        else:
            instruction = next_hint or (
                f"CONTINUE ({self.attempts_used}/{self.max_attempts} attempts used, "
                f"{self.consecutive_failures}/{self.max_consecutive_failures} consecutive failures)."
            )
        return {
            "session_id": self.session_id,
            "should_stop": self.stopped,
            "stop_reason": self.stop_reason,
            "attempts_used": self.attempts_used,
            "max_attempts": self.max_attempts,
            "consecutive_failures": self.consecutive_failures,
            "max_consecutive_failures": self.max_consecutive_failures,
            "accepted_count": self.accepted_count,
            "best_speedup": round(self.best_speedup, 4),
            "target_speedup": self.target_speedup,
            "instruction": instruction,
        }

    def check_amdahl_ceiling(self, profile_result: dict[str, Any]) -> dict[str, Any]:
        breakdown = profile_result.get("abm_phase_breakdown", [])
        # Consider environment_state + agent_decision as optimizable phases
        ceilings = [
            float(item.get("amdahl_4x_ceiling", 1.0))
            for item in breakdown
            if item.get("phase") in ("environment_state", "agent_decision", "scheduler_rng")
        ]
        max_ceiling = max(ceilings) if ceilings else 1.0
        if max_ceiling < self.amdahl_min_ceiling:
            self.stopped = True
            self.stop_reason = "STOP_AMDAHL_CEILING"
            return self.status_block()
        return self.status_block(
            f"CONTINUE: Max optimizable phase Amdahl 4x ceiling is {max_ceiling:.3f}x (>= {self.amdahl_min_ceiling}x)."
        )

    def can_attempt_patch(self) -> tuple[bool, dict[str, Any]]:
        if self.stopped:
            return False, self.status_block()
        if self.attempts_used >= self.max_attempts:
            self.stopped = True
            self.stop_reason = "STOP_MAX_ATTEMPTS"
            return False, self.status_block()
        return True, self.status_block()

    def record_verify(self, *, passed: bool, anti_cheat_blocked: bool, candidate_id: str) -> dict[str, Any]:
        self.attempts_used += 1
        if anti_cheat_blocked and self.stop_on_anti_cheat:
            self.consecutive_failures += 1
            self.stopped = True
            self.stop_reason = "STOP_ANTI_CHEAT"
            self.history.append({"candidate_id": candidate_id, "event": "anti_cheat_blocked"})
            return self.status_block()

        if not passed:
            self.consecutive_failures += 1
            self.history.append({"candidate_id": candidate_id, "event": "verify_failed"})
            if self.consecutive_failures >= self.max_consecutive_failures:
                self.stopped = True
                self.stop_reason = "STOP_CONSECUTIVE_FAILURES"
            elif self.attempts_used >= self.max_attempts:
                self.stopped = True
                self.stop_reason = "STOP_MAX_ATTEMPTS"
            return self.status_block(
                "Call /rollback with this candidate_id, inspect first_divergence_step/divergence_detail, "
                "and either fix in the next attempt or stop if should_stop=true."
            )

        self.history.append({"candidate_id": candidate_id, "event": "verify_passed"})
        return self.status_block(
            "Determinism 100% PASSED. Next call /benchmark with this candidate_id."
        )

    def record_benchmark(self, *, should_accept: bool, speedup_sim: float, candidate_id: str) -> dict[str, Any]:
        self.history.append(
            {
                "candidate_id": candidate_id,
                "event": "benchmark",
                "should_accept": should_accept,
                "speedup_sim": speedup_sim,
            }
        )
        if should_accept:
            return self.status_block(
                f"Benchmark PASSED ({speedup_sim:.2f}x). Call /accept to record evidence and check goal completion."
            )
        # Regression or insignificant gain counts as a failed optimization attempt
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.max_consecutive_failures:
            self.stopped = True
            self.stop_reason = "STOP_CONSECUTIVE_FAILURES"
        elif self.attempts_used >= self.max_attempts:
            self.stopped = True
            self.stop_reason = "STOP_MAX_ATTEMPTS"
        return self.status_block(
            "Benchmark did NOT achieve significant speedup. Call /rollback to clean workspace and log anti-pattern lesson."
        )

    def record_accept(self, *, speedup_sim: float | None, candidate_id: str) -> dict[str, Any]:
        self.accepted_count += 1
        self.consecutive_failures = 0
        if speedup_sim is not None and speedup_sim > self.best_speedup:
            self.best_speedup = speedup_sim
        self.history.append({"candidate_id": candidate_id, "event": "accepted", "speedup_sim": speedup_sim})
        if self.best_speedup >= self.target_speedup:
            self.stopped = True
            self.stop_reason = "STOP_GOAL_ACHIEVED"
        elif self.attempts_used >= self.max_attempts:
            self.stopped = True
            self.stop_reason = "STOP_MAX_ATTEMPTS"
        return self.status_block()


class SessionManager:
    def __init__(self) -> None:
        self._sessions: dict[str, OptimizationSession] = {}

    def start(
        self,
        *,
        target: str,
        max_attempts: int = 3,
        max_consecutive_failures: int = 2,
        target_speedup: float = 1.25,
        amdahl_min_ceiling: float = 1.05,
        session_id: str | None = None,
    ) -> OptimizationSession:
        sid = session_id or f"sess-{target}-{uuid.uuid4().hex[:6]}"
        sess = OptimizationSession(
            session_id=sid,
            target=target,
            max_attempts=max(1, min(max_attempts, 10)),
            max_consecutive_failures=max(1, min(max_consecutive_failures, 5)),
            target_speedup=max(1.03, target_speedup),
            amdahl_min_ceiling=max(1.01, amdahl_min_ceiling),
        )
        self._sessions[sid] = sess
        return sess

    def get(self, session_id: str | None) -> OptimizationSession | None:
        if not session_id:
            return None
        return self._sessions.get(session_id)
