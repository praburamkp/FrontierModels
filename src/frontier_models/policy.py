from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PolicyConfig:
    act_threshold: float = 0.85
    defer_threshold: float = 0.55


def decide_action(confidence: float, cfg: PolicyConfig) -> str:
    """
    Map model confidence to agent control signal.

    - act: proceed with automated action
    - review: human or stronger model
    - clarify: ask user / gather more state
    """
    if confidence >= cfg.act_threshold:
        return "act"
    if confidence >= cfg.defer_threshold:
        return "review"
    return "clarify"