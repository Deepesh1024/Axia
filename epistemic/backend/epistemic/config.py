"""Environment-based configuration. No secrets are ever hard-coded.

Every setting is read from environment variables (optionally a `.env` file in
the backend directory). See DEVELOPMENT.md for the full list.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent


def _load_dotenv() -> None:
    # Load backend/.env first, then workspace-root .env as fallback without overriding explicit env vars.
    for env_file in (BACKEND_DIR / ".env", PROJECT_DIR.parent / ".env"):
        if not env_file.exists():
            continue
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def _bool(name: str, default: bool = False) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _default_llm_provider() -> str:
    explicit = os.environ.get("EPISTEMIC_LLM_PROVIDER")
    if explicit:
        return explicit
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    return "none"


@dataclass(frozen=True)
class Settings:
    # Storage
    database_url: str = field(default_factory=lambda: os.environ.get(
        "EPISTEMIC_DATABASE_URL", f"sqlite:///{PROJECT_DIR / 'data' / 'epistemic.db'}"))
    object_store_dir: Path = field(default_factory=lambda: Path(os.environ.get(
        "EPISTEMIC_OBJECT_STORE_DIR", str(PROJECT_DIR / "data" / "objects"))))
    # Providers
    sec_user_agent: str = field(default_factory=lambda: os.environ.get(
        "SEC_USER_AGENT", "EPISTEMIC-research-client/0.1 (research prototype; set SEC_USER_AGENT)"))
    sec_max_rps: float = field(default_factory=lambda: float(os.environ.get("SEC_MAX_RPS", "5")))
    tiingo_api_key: str | None = field(default_factory=lambda: os.environ.get("TIINGO_API_KEY") or None)
    alphavantage_api_key: str | None = field(default_factory=lambda: os.environ.get("ALPHAVANTAGE_API_KEY") or None)
    fred_api_key: str | None = field(default_factory=lambda: os.environ.get("FRED_API_KEY") or None)
    allow_network: bool = field(default_factory=lambda: _bool("EPISTEMIC_ALLOW_NETWORK", True))
    # LLM (model-agnostic; "none" = deterministic template engine, no LLM)
    llm_provider: str = field(default_factory=_default_llm_provider)
    llm_model: str | None = field(default_factory=lambda: os.environ.get("EPISTEMIC_LLM_MODEL") or os.environ.get("GEMINI_MODEL") or "gemini-3.8-flash")
    llm_api_key: str | None = field(default_factory=lambda: os.environ.get("EPISTEMIC_LLM_API_KEY") or os.environ.get("GEMINI_API_KEY") or None)
    # Gemini specialized model roles
    gemini_api_key: str | None = field(default_factory=lambda: os.environ.get("GEMINI_API_KEY") or os.environ.get("EPISTEMIC_LLM_API_KEY") or None)
    gemini_model: str = field(default_factory=lambda: os.environ.get("GEMINI_MODEL", "gemini-3.8-flash"))
    gemini_pro_model: str = field(default_factory=lambda: os.environ.get("GEMINI_PRO_MODEL", "gemini-3.1-pro-preview"))
    gemini_fast_model: str = field(default_factory=lambda: os.environ.get("GEMINI_FAST_MODEL", "gemini-3.8-flash"))
    gemini_decision_model: str = field(default_factory=lambda: os.environ.get("GEMINI_DECISION_MODEL", "gemini-decision-1"))
    gemini_tts_model: str = field(default_factory=lambda: os.environ.get("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts"))
    gemini_research_model: str = field(default_factory=lambda: os.environ.get("GEMINI_RESEARCH_MODEL", "deep-research-preview-04-2026"))
    gemini_research_max_model: str = field(default_factory=lambda: os.environ.get("GEMINI_RESEARCH_MAX_MODEL", "deep-research-max-preview-04-2026"))
    gemini_embedding_model: str = field(default_factory=lambda: os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-2"))
    gemini_embedding_text_model: str = field(default_factory=lambda: os.environ.get("GEMINI_EMBEDDING_TEXT_MODEL", "gemini-embedding-001"))
    # Security
    api_token: str | None = field(default_factory=lambda: os.environ.get("EPISTEMIC_API_TOKEN") or None)
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        os.environ.get("EPISTEMIC_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")))
    # Research execution sandbox
    sandbox_timeout_s: int = field(default_factory=lambda: int(os.environ.get("EPISTEMIC_SANDBOX_TIMEOUT_S", "600")))
    sandbox_isolated: bool = field(default_factory=lambda: _bool("EPISTEMIC_SANDBOX_ISOLATED", True))
    # Tracking
    mlflow_tracking_uri: str | None = field(default_factory=lambda: os.environ.get("MLFLOW_TRACKING_URI") or None)
    log_level: str = field(default_factory=lambda: os.environ.get("EPISTEMIC_LOG_LEVEL", "INFO"))


settings = Settings()
settings.object_store_dir.mkdir(parents=True, exist_ok=True)
(PROJECT_DIR / "data").mkdir(parents=True, exist_ok=True)
