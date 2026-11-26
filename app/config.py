from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping


def _get_int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env.get(key)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _get_float(env: Mapping[str, str], key: str, default: float) -> float:
    raw = env.get(key)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


@dataclass(frozen=True)
class Settings:
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-flash"
    llm_temperature: float = 0.0
    llm_max_tokens: int = 1024
    llm_timeout: float = 30.0
    llm_retry: int = 2
    db_path: str = "./data/sessions.db"
    api_token: str = ""
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        e = os.environ if env is None else env
        api_key = e.get("LLM_API_KEY", "").strip() or e.get("DEEPSEEK_API_KEY", "").strip()
        return cls(
            llm_base_url=e.get("LLM_BASE_URL", "https://api.deepseek.com/v1").strip()
            or "https://api.deepseek.com/v1",
            llm_api_key=api_key,
            llm_model=e.get("LLM_MODEL", "deepseek-flash").strip() or "deepseek-flash",
            llm_temperature=_get_float(e, "LLM_TEMPERATURE", 0.0),
            llm_max_tokens=_get_int(e, "LLM_MAX_TOKENS", 1024),
            llm_timeout=_get_float(e, "LLM_TIMEOUT", 30.0),
            llm_retry=_get_int(e, "LLM_RETRY", 2),
            db_path=e.get("DB_PATH", "./data/sessions.db").strip() or "./data/sessions.db",
            api_token=e.get("API_TOKEN", "").strip(),
            log_level=e.get("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        )
