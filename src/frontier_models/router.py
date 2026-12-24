from __future__ import annotations

import math
import random
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import yaml

from frontier_models.settings import Settings


class BackendId(str, Enum):
    JEV = "jev"
    MICROSOFT_DECISION_1 = "microsoft_decision_1"


@dataclass(frozen=True)
class RouteDecision:
    backend: BackendId
    probability: float
    utility: float
    utilities: dict[BackendId, float]
    rationale: str


class Router:
    """Scores Jev vs Microsoft-Decision-1 and picks a backend (optionally stochastic)."""

    def __init__(self, settings: Settings, weights_path: Path | None = None) -> None:
        self.settings = settings
        path = weights_path or (settings.config_dir / "router_weights.yaml")
        with path.open(encoding="utf-8") as f:
            self._cfg: dict[str, Any] = yaml.safe_load(f)

    def _weight_table(self) -> dict[str, float]:
        if self.settings.fast_decision_mode:
            return self._cfg.get("fast_decision", {}).get("weights", self._cfg["weights"])
        return self._cfg["weights"]

    def _utility(self, backend: BackendId) -> float:
        w = self._weight_table()
        b = self._cfg["backends"][backend.value]
        profile = self.settings.latency_profile
        latency = b["latency"].get(profile, b["latency"]["generic_internet"])
        return (
            w["cost"] * b["cost"]
            + w["latency"] * latency
            + w["performance"] * b["performance"]
            + w["open_deploy"] * b["open_deploy"]
        )

    def fastest_backend(self) -> BackendId:
        """Backend with highest latency axis score for the active profile."""
        profile = self.settings.latency_profile
        best: BackendId = BackendId.MICROSOFT_DECISION_1
        best_score = -1.0
        for backend in BackendId:
            b = self._cfg["backends"][backend.value]
            score = float(b["latency"].get(profile, b["latency"]["generic_internet"]))
            if score > best_score:
                best_score = score
                best = backend
        return best

    def rank(self) -> list[tuple[BackendId, float]]:
        scored = [(b, self._utility(b)) for b in BackendId]
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored

    def _softmax(self, utilities: dict[BackendId, float], temperature: float) -> dict[BackendId, float]:
        if temperature <= 0:
            best = max(utilities.items(), key=lambda x: x[1])
            return {k: 1.0 if k == best[0] else 0.0 for k in utilities}

        scaled = {k: v / temperature for k, v in utilities.items()}
        max_u = max(scaled.values())
        exps = {k: math.exp(v - max_u) for k, v in scaled.items()}
        total = sum(exps.values())
        return {k: exps[k] / total for k in exps}

    def choose(
        self,
        *,
        rng: random.Random | None = None,
        force_backend: BackendId | None = None,
    ) -> RouteDecision:
        if force_backend is not None:
            u = self._utility(force_backend)
            return RouteDecision(
                backend=force_backend,
                probability=1.0,
                utility=u,
                utilities={b: self._utility(b) for b in BackendId},
                rationale="forced_backend",
            )

        utilities = {b: self._utility(b) for b in BackendId}
        ranked = sorted(utilities.items(), key=lambda x: x[1], reverse=True)
        gap = ranked[0][1] - ranked[1][1]
        routing = self._cfg["routing"]
        temperature = float(routing["temperature"])
        det_gap = float(routing["deterministic_if_gap_above"])

        fast_cfg = self._cfg.get("fast_decision", {})
        if self.settings.fast_decision_mode and fast_cfg.get("deterministic_routing", True):
            return RouteDecision(
                backend=ranked[0][0],
                probability=1.0,
                utility=ranked[0][1],
                utilities=utilities,
                rationale=f"fast_decision deterministic (gap {gap:.3f}, latency-weighted)",
            )

        if gap >= det_gap:
            probs = {b: (1.0 if b == ranked[0][0] else 0.0) for b in BackendId}
            rationale = f"deterministic (utility gap {gap:.3f} >= {det_gap})"
        else:
            probs = self._softmax(utilities, temperature)
            rationale = f"softmax sample (gap {gap:.3f}, T={temperature})"

        rng = rng or random.Random()
        roll = rng.random()
        cumulative = 0.0
        chosen = ranked[0][0]
        for backend, p in sorted(probs.items(), key=lambda x: x[1], reverse=True):
            cumulative += p
            if roll <= cumulative:
                chosen = backend
                break

        return RouteDecision(
            backend=chosen,
            probability=probs[chosen],
            utility=utilities[chosen],
            utilities=utilities,
            rationale=rationale,
        )