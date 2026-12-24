from __future__ import annotations

from abc import ABC, abstractmethod

from frontier_models.schemas import SystemOneRequest, SystemOneResponse


class DecisionProvider(ABC):
    backend_id: str

    @abstractmethod
    async def decide(self, request: SystemOneRequest) -> SystemOneResponse:
        raise NotImplementedError