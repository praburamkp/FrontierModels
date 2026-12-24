from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class QuestionsPayload(BaseModel):
    """SystemOne questions map (subset of types used in POC)."""

    model_config = {"extra": "allow"}

    def to_api(self) -> dict[str, Any]:
        return self.model_dump(exclude_none=True)


class SystemOneRequest(BaseModel):
    state: str | dict[str, Any] | list[Any]
    questions: dict[str, Any]
    model: str | None = None


class TokenUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0


class QuestionAnswer(BaseModel):
    type: str
    model_config = {"extra": "allow"}

    def max_probability(self) -> tuple[str, float]:
        """Return (label, probability) for noul, choice, or score answers."""
        data = self.model_dump()
        qtype = data.get("type", "")

        if qtype == "noul" and "noul" in data:
            p = float(data["noul"])
            label = "yes" if p >= 0.5 else "no"
            return label, p if p >= 0.5 else 1.0 - p

        if qtype == "choice" and "choice" in data:
            choice = data["choice"]
            if isinstance(choice, dict):
                best = max(choice.items(), key=lambda kv: float(kv[1]))
                return str(best[0]), float(best[1])
            return str(choice), 1.0

        if qtype == "score" and "score" in data:
            score = data["score"]
            if isinstance(score, dict):
                best = max(score.items(), key=lambda kv: float(kv[1]))
                return str(best[0]), float(best[1])
            return str(score), 1.0

        return "unknown", 0.0


class SystemOneResponse(BaseModel):
    model: str
    answers: dict[str, QuestionAnswer]
    usage: TokenUsage = Field(default_factory=TokenUsage)
    backend: str = ""
    latency_ms: float | None = None


class AgentAction(BaseModel):
    backend: str
    route_probability: float
    route_utility: float
    route_rationale: str = ""
    question: str
    chosen_label: str
    confidence: float
    action: str
    usage: TokenUsage
    raw_answers: dict[str, Any]
    decision_latency_ms: float | None = None
    total_elapsed_ms: float | None = None
    within_budget: bool = True
    fast_path: bool = True
    failover_used: bool = False