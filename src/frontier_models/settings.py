from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    typesafe_api_key: str | None = None
    jev_model: str = "jev-latest"
    jev_endpoint: str = "https://api.typesafe.ai/v1/systemone"

    azure_openai_endpoint: str | None = None
    azure_openai_api_key: str | None = None
    azure_decision_deployment: str = "Microsoft-Decision-1"
    azure_openai_api_version: str = "2024-12-01-preview"

    latency_profile: str = "generic_internet"
    frontier_use_mock: bool = True

    # Fast decision-making defaults (Microsoft-Decision-1 / Jev are decision-scoring models)
    fast_decision_mode: bool = True
    decision_timeout_ms: float = 1500.0
    failover_on_timeout: bool = True
    max_questions_per_call: int = 3

    config_dir: Path = Path(__file__).resolve().parents[2] / "config"

    @property
    def jev_configured(self) -> bool:
        return bool(self.typesafe_api_key)

    @property
    def azure_decision_configured(self) -> bool:
        return bool(self.azure_openai_endpoint and self.azure_openai_api_key)

    def use_mock(self) -> bool:
        if not self.frontier_use_mock:
            return False
        return not (self.jev_configured or self.azure_decision_configured)