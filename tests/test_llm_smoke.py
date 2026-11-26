"""真实 LLM 冒烟测试，默认跳过。

运行方式：

    RUN_LLM_TESTS=1 LLM_API_KEY=sk-... pytest tests/test_llm_smoke.py -v

覆盖 spec 12 验收标准中的端到端链路。会真实调用模型，因此需要网络与密钥。
"""

from __future__ import annotations

import os

import pytest

from app.config import Settings
from app.dialogue import scripts, stages
from app.dialogue.engine import DialogueEngine
from app.llm import LLMClient
from app.nlu import NLU
from app.schemas import ChatRequest, Session
from app.storage import SQLiteSessionStore

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_LLM_TESTS") != "1"
    or not (os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY")),
    reason="set RUN_LLM_TESTS=1 and LLM_API_KEY to run real-LLM smoke tests",
)


def make_engine(db_path: str) -> DialogueEngine:
    settings = Settings.from_env({**os.environ, "DB_PATH": db_path})
    store = SQLiteSessionStore(settings.db_path)
    return DialogueEngine(store=store, nlu=NLU(LLMClient(settings)))


def send(engine: DialogueEngine, text: str, session_id: str | None = None,
         phone: str | None = None):
    return engine.chat(
        ChatRequest(session_id=session_id, text=text, phone_number=phone)
    )


def test_cooling_poor_happy_path_to_finished(tmp_path):
    engine = make_engine(str(tmp_path / "sessions.db"))

    first = send(engine, "制冷效果差", phone="13800138000")
    assert first.stage == stages.FAULT_ASK_FILTER
    assert first.diagnosis.is_cleaned == 0

    sid = first.session_id

    filtered = send(engine, "洗过滤网了，但是还是不凉快", sid)
    assert filtered.diagnosis.is_cleaned == 1
    assert filtered.stage == stages.FAULT_ASK_COOL

    cooled = send(engine, "调到了制冷模式，16 度，风速也开大了", sid)
    assert cooled.diagnosis.is_set_cool_mode == 1
    assert cooled.stage == stages.FAULT_ASK_WINDOWS

    windows = send(engine, "门窗都是关着的", sid)
    assert windows.diagnosis.are_windows_closed == 1
    assert windows.stage == stages.COLLECT_NAME
    assert windows.work_order.created is True
    assert windows.work_order.reason == "diagnosis_complete"
    assert windows.reply == scripts.REPORT

    named = send(engine, "我姓张", sid)
    assert named.collected.name == "张"
    assert named.stage == stages.COLLECT_NUMBER_CONFIRM
    assert named.reply == scripts.confirm_number("13800138000")

    confirmed = send(engine, "是的", sid)
    assert confirmed.collected.number == "13800138000"
    assert confirmed.stage == stages.COLLECT_ADDRESS

    addressed = send(engine, "浙江省杭州市余杭区北干街道康都紫轩小区", sid)
    assert addressed.stage == stages.COLLECT_ADDRESS_CONFIRM
    assert addressed.collected.address_text == (
        "浙江省杭州市余杭区北干街道康都紫轩小区"
    )

    address_ok = send(engine, "对的，没问题", sid)
    assert address_ok.stage == stages.COLLECT_PURCHASE_CHANNEL

    channelled = send(engine, "京东买的", sid)
    assert channelled.stage == stages.COLLECT_AIRCON_MODEL
    assert channelled.collected.purchase_channel == "京东"

    done = send(engine, "挂机", sid)
    assert done.stage == stages.COLLECT_DONE
    assert done.action.value == "finished"
    assert done.collected.aircon_model == "挂机"
    assert done.work_order.created is True
    assert done.reply == scripts.ENDING_DONE


def test_non_cooling_fault_skips_troubleshooting(tmp_path):
    engine = make_engine(str(tmp_path / "sessions.db"))
    response = send(engine, "空调不开机了", phone="13800138000")
    assert response.stage == stages.COLLECT_NAME
    assert response.work_order.created is True
    assert response.work_order.reason in {"non_cooling_fault", "user_report"}
    assert response.reply == scripts.REPORT


def test_denied_filter_cleaning_gives_advice(tmp_path):
    engine = make_engine(str(tmp_path / "sessions.db"))
    first = send(engine, "制冷效果差", phone="13800138000")
    response = send(engine, "没洗过", first.session_id)
    assert response.diagnosis.is_cleaned == 0
    assert response.stage == stages.FAULT_SUGGEST_FILTER
    assert response.reply == scripts.ADVICE_FILTER


def test_address_denied_twice_transfers_human(tmp_path):
    engine = make_engine(str(tmp_path / "sessions.db"))
    first = send(engine, "空调不开机了", phone="13800138000")
    sid = first.session_id
    assert first.stage == stages.COLLECT_NAME

    named = send(engine, "我姓李", sid)
    assert named.stage == stages.COLLECT_NUMBER_CONFIRM

    confirmed = send(engine, "是的", sid)
    assert confirmed.stage == stages.COLLECT_ADDRESS

    addressed = send(
        engine, "浙江省杭州市余杭区北干街道康都紫轩小区", sid
    )
    assert addressed.stage == stages.COLLECT_ADDRESS_CONFIRM

    denied = send(engine, "不对", sid)
    assert denied.stage == stages.COLLECT_ADDRESS

    corrected = send(engine, "是浙江省杭州市西湖区文新街道桂花城", sid)
    assert corrected.stage == stages.COLLECT_ADDRESS_CONFIRM

    transferred = send(engine, "还是不对", sid)
    assert transferred.stage == stages.COLLECT_TRANSFERRED
    assert transferred.action.value == "transfer_human"
    assert transferred.reply == scripts.TRANSFER_HUMAN


def test_session_survives_new_engine_instance(tmp_path):
    db_path = str(tmp_path / "sessions.db")
    first_engine = make_engine(db_path)
    first = send(first_engine, "制冷效果差", phone="13800138000")
    sid = first.session_id

    second_engine = make_engine(db_path)
    stored = second_engine.store.get(sid)
    assert stored is not None and stored.stage == stages.FAULT_ASK_FILTER

    continued = send(second_engine, "洗过滤网了，但是还是不凉快", sid)
    assert continued.diagnosis.is_cleaned == 1
    assert continued.stage == stages.FAULT_ASK_COOL


def test_terminal_session_does_not_restart(tmp_path):
    engine = make_engine(str(tmp_path / "sessions.db"))
    engine.store.save(Session(session_id="done-1", stage=stages.FAULT_DONE))
    response = send(engine, "我还有别的问题", "done-1")
    assert response.stage == stages.FAULT_DONE
    assert response.action.value == "finished"
    assert response.reply == scripts.ENDING_SELF
