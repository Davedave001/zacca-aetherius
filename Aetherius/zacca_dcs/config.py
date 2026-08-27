"""Central configuration. Loaded from environment (.env — see .env.example).

Model-agnostic by design (implementation plan §4, "Model-agnosticism") so the same
engine runs hosted or on a lender's own quantized/local model for local-agent mode.
"""

from __future__ import annotations

from enum import Enum
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class DeploymentMode(str, Enum):
    HOSTED = "hosted"
    LOCAL_AGENT = "local_agent"


class LLMProvider(str, Enum):
    LOCAL = "local"
    ANTHROPIC = "anthropic"
    OPENAI_COMPATIBLE = "openai-compatible"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ZACCA_", env_file=".env", extra="ignore")

    # Phase 0 — LLM
    llm_provider: LLMProvider = LLMProvider.LOCAL
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""

    # Phase 0/1 — escalation
    confidence_escalation_threshold: float = Field(0.65, ge=0.0, le=1.0)

    # Governance — consent hard gate (Phase 1)
    require_consent: bool = True

    # Deployment
    deployment_mode: DeploymentMode = DeploymentMode.HOSTED


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton.

    Wired into `core.agent.Agent.run` (escalation threshold) and `core.llm.build_client`
    (provider selection). `require_consent` has no corresponding runtime branch on
    purpose — the consent gate in `governance.consent` / `retrieval.connectors.base` is
    unconditional, not something a config flag can switch off (CLEANROOM.md §1); the
    field documents that policy rather than toggling it. Connector data-source wiring
    (a real pilot lender's export format/credentials) is per-pilot and still open.
    """
    return Settings()
