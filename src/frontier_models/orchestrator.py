from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import yaml

from frontier_models.http_client import create_async_client
from frontier_models.policy import PolicyConfig, decide_action
from frontier_models.providers.base import DecisionProvider
from frontier_models.providers.jev import JevProvider
from frontier_models.providers.microsoft_decision import MicrosoftDecisionProvider
from frontier_models.providers.mock import MockDecisionProvider
from frontier_models.router import BackendId, Router
from frontier_models.schemas import AgentAction, SystemOneRequest, SystemOneResponse
from frontier_models.settings import Settings


class AgentDecisionOrchestrator:
    """
    Fast decision path for agentic control:
    1. Deterministic frontier route (latency-weighted in fast mode).
    2. Single SystemOne HTTP round-trip (batched questions, capped count).
    3. Optional failover to the other backend on timeout.
    4. Map calibrated probabilities → act / review / clarify without LLM chains.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        router: Router | None = None,
        providers: dict[BackendId, DecisionProvider] | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
        owns_client: bool = False,
    ) -> None:
        self.settings = settings or Settings()
        self.router = router or Router(self.settings)
        self._http_client = http_client
        self._owns_client = owns_client

        if providers is not None:
            self._providers = providers
        else:
            self._providers = self._build_providers()

        with (self.settings.config_dir / "router_weights.yaml").open(encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        policy_raw = cfg.get("policy", {})
        fast_raw = cfg.get("fast_decision", {})
        self._policy = PolicyConfig(
            act_threshold=float(policy_raw.get("act_threshold", 0.85)),
            defer_threshold=float(policy_raw.get("defer_threshold", 0.55)),
        )
        self._budget_ms = float(
            fast_raw.get("timeout_ms", self.settings.decision_timeout_ms)
        )

    @classmethod
    @asynccontextmanager
    async def open(cls, settings: Settings | None = None) -> AsyncIterator[AgentDecisionOrchestrator]:
        s = settings or Settings()
        client = create_async_client(s)
        orch = cls(settings=s, http_client=client, owns_client=True)
        try:
            yield orch
        finally:
            await orch.aclose()

    async def aclose(self) -> None:
        if self._owns_client and self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None

    def _build_providers(self) -> dict[BackendId, DecisionProvider]:
        if self.settings.use_mock():
            return {
                BackendId.JEV: MockDecisionProvider("jev", latency_bias_ms=15),
                BackendId.MICROSOFT_DECISION_1: MockDecisionProvider(
                    "microsoft_decision_1",
                    latency_bias_ms=0,
                ),
            }

        providers: dict[BackendId, DecisionProvider] = {}
        if self.settings.jev_configured:
            providers[BackendId.JEV] = JevProvider(self.settings, client=self._http_client)
        if self.settings.azure_decision_configured:
            providers[BackendId.MICROSOFT_DECISION_1] = MicrosoftDecisionProvider(
                self.settings, client=self._http_client
            )

        if not providers:
            return {
                BackendId.JEV: MockDecisionProvider("jev", latency_bias_ms=15),
                BackendId.MICROSOFT_DECISION_1: MockDecisionProvider(
                    "microsoft_decision_1",
                    latency_bias_ms=0,
                ),
            }
        return providers

    @staticmethod
    def _other_backend(backend: BackendId) -> BackendId:
        return (
            BackendId.JEV
            if backend == BackendId.MICROSOFT_DECISION_1
            else BackendId.MICROSOFT_DECISION_1
        )

    def _trim_questions(self, questions: dict[str, Any]) -> dict[str, Any]:
        cap = self.settings.max_questions_per_call
        if len(questions) <= cap:
            return questions
        items = list(questions.items())[:cap]
        return dict(items)

    async def _call_with_budget(
        self,
        backend: BackendId,
        request: SystemOneRequest,
    ) -> SystemOneResponse:
        provider = self._providers.get(backend)
        if provider is None:
            provider = MockDecisionProvider(backend.value)

        timeout_s = self._budget_ms / 1000.0
        return await asyncio.wait_for(provider.decide(request), timeout=timeout_s)

    async def run_fast_decision(
        self,
        state: str,
        questions: dict[str, Any],
        *,
        focus_question: str | None = None,
        force_backend: BackendId | None = None,
    ) -> AgentAction:
        """Primary entry: one fast SystemOne call for agent routing / gating."""
        started = time.perf_counter()
        trimmed = self._trim_questions(questions)
        request = SystemOneRequest(state=state, questions=trimmed)

        route = self.router.choose(force_backend=force_backend)
        failover_used = False
        response: SystemOneResponse

        try:
            response = await self._call_with_budget(route.backend, request)
        except TimeoutError:
            if not self.settings.failover_on_timeout:
                raise
            fallback = self._other_backend(route.backend)
            response = await self._call_with_budget(fallback, request)
            route = self.router.choose(force_backend=fallback)
            failover_used = True

        fq = focus_question or next(iter(response.answers.keys()))
        if fq not in response.answers:
            fq = next(iter(response.answers.keys()))

        label, confidence = response.answers[fq].max_probability()
        action = decide_action(confidence, self._policy)
        total_ms = (time.perf_counter() - started) * 1000
        within = total_ms <= self._budget_ms

        raw = {k: v.model_dump() for k, v in response.answers.items()}
        return AgentAction(
            backend=response.backend,
            route_probability=route.probability,
            route_utility=route.utility,
            route_rationale=route.rationale,
            question=fq,
            chosen_label=label,
            confidence=confidence,
            action=action if within else "review",
            usage=response.usage,
            raw_answers=raw,
            decision_latency_ms=response.latency_ms,
            total_elapsed_ms=total_ms,
            within_budget=within,
            fast_path=self.settings.fast_decision_mode,
            failover_used=failover_used,
        )

    async def run_agent_step(
        self,
        state: str,
        questions: dict,
        *,
        focus_question: str = "route",
        force_backend: BackendId | None = None,
    ) -> AgentAction:
        return await self.run_fast_decision(
            state,
            questions,
            focus_question=focus_question,
            force_backend=force_backend,
        )

    def explain_routing(self) -> str:
        ranked = self.router.rank()
        mode = "fast (latency-weighted, deterministic)" if self.settings.fast_decision_mode else "balanced"
        fastest = self.router.fastest_backend().value
        lines = [
            f"Routing mode: {mode}",
            f"Latency profile: {self.settings.latency_profile}",
            f"Budget: {self._budget_ms:.0f} ms per decision call",
            f"Fastest backend (latency axis): {fastest}",
            "Utilities:",
        ]
        for backend, util in ranked:
            lines.append(f"  {backend.value}: {util:.3f}")
        return "\n".join(lines)