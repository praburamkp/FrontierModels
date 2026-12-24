from __future__ import annotations

import httpx

from frontier_models.settings import Settings


def create_async_client(settings: Settings) -> httpx.AsyncClient:
    timeout = httpx.Timeout(
        connect=3.0,
        read=settings.decision_timeout_ms / 1000.0,
        write=10.0,
        pool=3.0,
    )
    limits = httpx.Limits(max_connections=20, max_keepalive_connections=10)
    return httpx.AsyncClient(timeout=timeout, limits=limits)