from __future__ import annotations

import time

import httpx

from frontier_models.providers.base import DecisionProvider
from frontier_models.schemas import QuestionAnswer, SystemOneRequest, SystemOneResponse, TokenUsage
from frontier_models.settings import Settings


class JevProvider(DecisionProvider):
    backend_id = "jev"

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._client = client

    async def decide(self, request: SystemOneRequest) -> SystemOneResponse:
        body = request.model_dump(exclude_none=True)
        body["model"] = body.get("model") or self.settings.jev_model

        headers = {
            "Authorization": f"Bearer {self.settings.typesafe_api_key}",
            "Content-Type": "application/json",
        }
        started = time.perf_counter()
        if self._client is None:
            raise RuntimeError("JevProvider requires a shared httpx.AsyncClient (use AgentDecisionOrchestrator.open)")
        resp = await self._client.post(self.settings.jev_endpoint, json=body, headers=headers)
        resp.raise_for_status()
        data = resp.json()

        latency_ms = (time.perf_counter() - started) * 1000
        usage_raw = data.get("usage") or {}
        answers = {k: QuestionAnswer.model_validate(v) for k, v in (data.get("answers") or {}).items()}
        return SystemOneResponse(
            model=str(data.get("model", self.settings.jev_model)),
            answers=answers,
            usage=TokenUsage(
                input_tokens=int(usage_raw.get("input_tokens", 0)),
                output_tokens=int(usage_raw.get("output_tokens", 0)),
            ),
            backend=self.backend_id,
            latency_ms=latency_ms,
        )