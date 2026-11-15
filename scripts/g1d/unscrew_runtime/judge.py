"""Fail-closed, ordered, dwell-based episode judge. Inputs are backend measurements.

The policy never receives this object. A stage is credited only once, in order;
final invariants must still be true when success is declared. Missing/nonfinite
measurements do not pass. Safety failures latch and cannot be repaired by reset
of a single metric. reset() is required for every new episode.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any


def lookup(frame: dict, key: str) -> Any:
    value: Any = frame
    for part in key.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def compare(frame: dict, rule: dict) -> bool:
    value = lookup(frame, rule["metric"])
    if value is None:
        return False
    op, target = rule["op"], rule["value"]
    if op == "eq":
        return type(value) is type(target) and value == target
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return False
    if op == "ge":
        return value >= target
    if op == "le":
        return value <= target
    if op == "between":
        return target[0] <= value <= target[1]
    raise ValueError(f"Unknown comparison {op!r}")


@dataclass
class Judge:
    spec: dict
    stage: int = 0
    consecutive: int = 0
    terminal: bool = False
    success: bool = False
    reason: str | None = None
    events: list = field(default_factory=list)
    last_step: int = -1
    peak_score: float = 0.0
    final_count: int = 0

    def reset(self):
        fresh = type(self)(self.spec)
        self.__dict__.update(fresh.__dict__)

    def update(self, frame: dict, step: int) -> dict:
        if self.terminal:
            return self.result()
        if not isinstance(step, int) or step != self.last_step + 1:
            raise ValueError("Exactly one measurement per consecutive control step is required")
        self.last_step = step
        # Required sensors are checked independently of stage predicates: missing
        # safety telemetry must not silently disable safety checks.
        missing = [k for k in self.spec["required_metrics"] if lookup(frame, k) is None]
        if missing:
            return self.fail("missing_telemetry:" + ",".join(missing))
        for key in self.spec["required_metrics"]:
            value = lookup(frame, key)
            if isinstance(value, float | int) and not isinstance(value, bool) and not math.isfinite(value):
                return self.fail("nonfinite_telemetry:" + key)
        for rule in self.spec["failure_rules"]:
            if compare(frame, rule):
                return self.fail(rule["reason"])
        if self.stage < len(self.spec["stages"]):
            stage = self.spec["stages"][self.stage]
            good = all(compare(frame, r) for r in stage["all"])
            self.consecutive = self.consecutive + 1 if good else 0
            if self.consecutive >= stage["hold_steps"]:
                self.events.append({"stage": stage["id"], "step": step})
                self.stage += 1
                self.consecutive = 0
                self.peak_score = 100 * sum(s["weight"] for s in self.spec["stages"][: self.stage])
        if self.stage == len(self.spec["stages"]):
            good = all(compare(frame, r) for r in self.spec["final_all"])
            self.final_count = self.final_count + 1 if good else 0
            if self.final_count >= self.spec["final_hold_steps"]:
                self.success = self.terminal = True
        if not self.terminal and step + 1 >= self.spec["max_steps"]:
            self.fail("timeout")
        return self.result()

    def fail(self, reason: str) -> dict:
        self.terminal, self.success, self.reason = True, False, reason
        return self.result()

    def result(self) -> dict:
        score = self.peak_score
        if self.stage == len(self.spec["stages"]) and not self.success:
            score = 100 * sum(s["weight"] for s in self.spec["stages"][:-1])
        return {
            "success": self.success,
            "terminal": self.terminal,
            "score": round(score, 6),
            "completed_stages": self.stage,
            "failure_reason": self.reason,
            "steps": self.last_step + 1,
            "stage_events": list(self.events),
        }
