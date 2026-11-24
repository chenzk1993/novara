from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_deployment_assets_exist():
    assert (ROOT / "Dockerfile").exists()
    assert (ROOT / ".dockerignore").exists()
    assert (ROOT / "docker-compose.yml").exists()
    assert (ROOT / ".env.example").exists()
    assert (ROOT / "README.md").exists()


def test_env_example_has_required_keys_without_secrets():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for key in [
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "DB_PATH",
        "API_TOKEN",
    ]:
        assert key in text
    assert "sk-" not in text


def test_compose_mounts_data_volume_and_restarts():
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "./data:/app/data" in text
    assert "restart: unless-stopped" in text
    assert "8000:8000" in text
