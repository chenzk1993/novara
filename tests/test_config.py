from app.config import Settings


def test_defaults():
    settings = Settings.from_env({})
    assert settings.llm_base_url == "https://api.deepseek.com/v1"
    assert settings.llm_model == "deepseek-flash"
    assert settings.llm_temperature == 0.0
    assert settings.llm_max_tokens == 1024
    assert settings.llm_timeout == 30.0
    assert settings.llm_retry == 2
    assert settings.db_path == "./data/sessions.db"
    assert settings.api_token == ""


def test_env_override_and_deepseek_key_fallback():
    settings = Settings.from_env(
        {
            "LLM_API_KEY": "",
            "DEEPSEEK_API_KEY": "dk-test",
            "LLM_MODEL": "other-model",
            "LLM_MAX_TOKENS": "256",
            "LLM_RETRY": "0",
            "DB_PATH": "/tmp/x.db",
            "API_TOKEN": "secret",
            "LOG_LEVEL": "debug",
        }
    )
    assert settings.llm_api_key == "dk-test"
    assert settings.llm_model == "other-model"
    assert settings.llm_max_tokens == 256
    assert settings.llm_retry == 0
    assert settings.db_path == "/tmp/x.db"
    assert settings.api_token == "secret"
    assert settings.log_level == "DEBUG"


def test_llm_api_key_takes_precedence():
    settings = Settings.from_env({"LLM_API_KEY": "primary", "DEEPSEEK_API_KEY": "fallback"})
    assert settings.llm_api_key == "primary"
