from __future__ import annotations

import time

import httpx

from frontier_models.providers.base import DecisionProvider
from frontier_models.schemas import QuestionAnswer, SystemOneRequest, SystemOneResponse, TokenUsage
from frontier_models.settings import Settings


class MicrosoftDecisionProvider(DecisionProvider):
    """
    Microsoft Decision-1 via Azure AI Foundry systemone-compatible route.

    Path pattern (Foundry): {endpoint}/providers/microsoft/v1/systemone
  """

    backend_id = "microsoft_decision_1"

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._client = client

    @property
    def _url(self) -> str:
        base = (self.settings.azure_openai_endpoint or "").rstrip("/")
        return f"{base}/providers/microsoft/v1/systemone"

    async def decide(self, request: SystemOneRequest) -> SystemOneResponse:
        body = request.model_dump(exclude_none=True)
        body["model"] = body.get("model") or self.settings.azure_decision_deployment

        headers = {
            "api-key": self.settings.azure_openai_api_key or "",
            "Content-Type": "application/json",
        }
        params = {"api-version": self.settings.azure_openai_api_version}

        started = time.perf_counter()
        if self._client is None:
            raise RuntimeError(
                "MicrosoftDecisionProvider requires a shared httpx.AsyncClient (use AgentDecisionOrchestrator.open)"
            )
        resp = await self._client.post(self._url, json=body, headers=headers, params=params)
        resp.raise_for_status()
        data = resp.json()

        latency_ms = (time.perf_counter() - started) * 1000
        usage_raw = data.get("usage") or {}
        answers = {k: QuestionAnswer.model_validate(v) for k, v in (data.get("answers") or {}).items()}
        return SystemOneResponse(
            model=str(data.get("model", self.settings.azure_decision_deployment)),
            answers=answers,
            usage=TokenUsage(
                input_tokens=int(usage_raw.get("input_tokens", 0)),
                output_tokens=int(usage_raw.get("output_tokens", 0)),
            ),
            backend=self.backend_id,
            latency_ms=latency_ms,
        )