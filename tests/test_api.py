from fastapi.testclient import TestClient

from app.config import Settings
from app.dialogue.engine import DialogueEngine
from app.main import create_app
from app.schemas import FaultType, Intent, TurnAnalysis
from app.storage import SQLiteSessionStore
from tests.conftest import FakeNLU


def make_client(tmp_path, analyses=None, api_token=""):
    settings = Settings(
        llm_api_key="test-key",
        db_path=str(tmp_path / "sessions.db"),
        api_token=api_token,
    )
    store = SQLiteSessionStore(settings.db_path)
    engine = DialogueEngine(store=store, nlu=FakeNLU(analyses or []))
    return TestClient(create_app(engine, settings))


def test_chat_creates_session_and_returns_contract(tmp_path):
    client = make_client(tmp_path, [TurnAnalysis(fault_type=FaultType.OTHER)])
    response = client.post(
        "/api/v1/chat", json={"text": "空调漏水", "phone_number": "13800138000"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["session_id"]
    assert data["stage"] == "collect.name"
    assert data["action"] == "continue"
    assert data["work_order"] == {"created": True, "reason": "non_cooling_fault"}
    assert set(data["collected"]) == {
        "name",
        "number",
        "address",
        "address_text",
        "purchase_channel",
        "aircon_model",
    }
    assert data["diagnosis"] == {
        "is_cleaned": 0,
        "is_set_cool_mode": 0,
        "are_windows_closed": 0,
    }


def test_get_and_delete_session(tmp_path):
    client = make_client(tmp_path, [TurnAnalysis(fault_type=FaultType.OTHER)])
    created = client.post("/api/v1/chat", json={"text": "漏水"}).json()
    session_id = created["session_id"]

    fetched = client.get(f"/api/v1/sessions/{session_id}")
    assert fetched.status_code == 200
    assert fetched.json()["session_id"] == session_id

    deleted = client.delete(f"/api/v1/sessions/{session_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/sessions/{session_id}").status_code == 404


def test_unknown_session_returns_404(tmp_path):
    client = make_client(tmp_path)
    response = client.post(
        "/api/v1/chat", json={"session_id": "missing", "text": "你好"}
    )
    assert response.status_code == 404


def test_validation_error_returns_400(tmp_path):
    client = make_client(tmp_path)
    response = client.post("/api/v1/chat", json={"text": ""})
    assert response.status_code == 400


def test_api_token_required_when_configured(tmp_path):
    client = make_client(tmp_path, api_token="secret")
    unauthorized = client.post("/api/v1/chat", json={"text": "漏水"})
    assert unauthorized.status_code == 401

    authorized = client.post(
        "/api/v1/chat",
        json={"text": "漏水"},
        headers={"Authorization": "Bearer secret"},
    )
    assert authorized.status_code == 200


def test_healthz(tmp_path):
    client = make_client(tmp_path)
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "db": "ok",
        "llm_configured": True,
    }


class FailingHealthStore:
    def get(self, session_id):
        return None

    def save(self, session):
        pass

    def delete(self, session_id):
        return False

    def health(self):
        return False


def test_healthz_returns_503_when_db_unhealthy(tmp_path):
    settings = Settings(
        llm_api_key="test-key",
        db_path=str(tmp_path / "sessions.db"),
    )
    engine = DialogueEngine(store=FailingHealthStore(), nlu=FakeNLU())
    client = TestClient(create_app(engine, settings))

    response = client.get("/healthz")
    assert response.status_code == 503
    assert response.json() == {
        "status": "error",
        "db": "error",
        "llm_configured": True,
    }


def test_demo_page_served(tmp_path):
    client = make_client(tmp_path)
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "奥克斯空调客服" in response.text
