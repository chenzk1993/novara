from app.schemas import Session
from app.storage import SQLiteSessionStore


def test_save_and_get_roundtrip(tmp_path):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    session = Session(session_id="s1", phone_number="13800138000")
    session.user_info.name = "张"
    store.save(session)

    loaded = store.get("s1")
    assert loaded is not None
    assert loaded.session_id == "s1"
    assert loaded.phone_number == "13800138000"
    assert loaded.user_info.name == "张"


def test_get_unknown_returns_none(tmp_path):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    assert store.get("missing") is None


def test_save_updates_existing(tmp_path):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    session = Session(session_id="s1")
    store.save(session)
    session.stage = "collect.name"
    store.save(session)
    assert store.get("s1").stage == "collect.name"


def test_persists_across_store_instances(tmp_path):
    db_path = str(tmp_path / "sessions.db")
    first = SQLiteSessionStore(db_path)
    first.save(Session(session_id="s1", phone_number="13800138000"))

    second = SQLiteSessionStore(db_path)
    loaded = second.get("s1")
    assert loaded is not None
    assert loaded.phone_number == "13800138000"


def test_delete(tmp_path):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    store.save(Session(session_id="s1"))
    assert store.delete("s1") is True
    assert store.get("s1") is None
    assert store.delete("s1") is False


def test_health(tmp_path):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    assert store.health() is True
