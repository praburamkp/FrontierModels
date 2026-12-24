from __future__ import annotations

import hashlib
import time

from frontier_models.providers.base import DecisionProvider
from frontier_models.schemas import QuestionAnswer, SystemOneRequest, SystemOneResponse, TokenUsage


def _stable_float(seed: str) -> float:
    h = hashlib.sha256(seed.encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF


class MockDecisionProvider(DecisionProvider):
    """Deterministic fake probabilities for offline POC runs."""

    def __init__(self, backend_id: str, latency_bias_ms: float = 0.0) -> None:
        self.backend_id = backend_id
        self.latency_bias_ms = latency_bias_ms

    async def decide(self, request: SystemOneRequest) -> SystemOneResponse:
        started = time.perf_counter()
        state_s = request.state if isinstance(request.state, str) else str(request.state)
        answers: dict[str, QuestionAnswer] = {}

        for name, q in request.questions.items():
            qtype = q.get("type", "noul")
            seed_base = f"{self.backend_id}:{state_s}:{name}"

            if qtype == "noul":
                p_yes = 0.35 + 0.5 * _stable_float(seed_base)
                if self.backend_id == "jev":
                    p_yes = min(0.99, p_yes + 0.03)
                answers[name] = QuestionAnswer(type="noul", noul=round(p_yes, 4))

            elif qtype == "choice":
                criteria = q.get("criteria") or {}
                keys = list(criteria.keys()) if isinstance(criteria, dict) else [str(i) for i in range(3)]
                if not keys:
                    keys = ["a", "b", "c"]
                raw = [_stable_float(f"{seed_base}:{k}") + 0.01 for k in keys]
                if self.backend_id == "microsoft_decision_1":
                    raw[0] *= 1.1
                total = sum(raw)
                probs = {k: round(v / total, 4) for k, v in zip(keys, raw)}
                answers[name] = QuestionAnswer(type="choice", choice=probs)

            elif qtype == "score":
                criteria = q.get("criteria") or ["0", "1", "2", "3"]
                keys = [str(i) for i in range(len(criteria))]
                raw = [_stable_float(f"{seed_base}:{k}") + 0.05 for k in keys]
                total = sum(raw)
                probs = {k: round(v / total, 4) for k, v in zip(keys, raw)}
                answers[name] = QuestionAnswer(type="score", score=probs)

            else:
                answers[name] = QuestionAnswer(type=qtype)

        await _sleep_ms(40 + self.latency_bias_ms + 30 * _stable_float(state_s))
        latency_ms = (time.perf_counter() - started) * 1000
        est_tokens = max(80, int(len(state_s) * 0.2) + 40 * len(request.questions))

        return SystemOneResponse(
            model=f"mock-{self.backend_id}",
            answers=answers,
            usage=TokenUsage(input_tokens=est_tokens, output_tokens=0),
            backend=self.backend_id,
            latency_ms=latency_ms,
        )


async def _sleep_ms(ms: float) -> None:
    import asyncio

    await asyncio.sleep(ms / 1000.0)