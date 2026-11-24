import logging

from app.dialogue import scripts
from app.dialogue.engine import DialogueEngine, SessionNotFound
from app.schemas import Address, ChatRequest, FaultType, Intent, TurnAnalysis
from app.storage import SQLiteSessionStore
from tests.conftest import FakeNLU


class BrokenNLU:
    def analyze(self, stage, question, user_text, history, raise_on_error=False):
        raise RuntimeError("nlu down")


def make_engine(tmp_path, analyses):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    return DialogueEngine(store=store, nlu=FakeNLU(analyses)), store


def test_full_cooling_flow_to_finished(tmp_path):
    analyses = [
        TurnAnalysis(fault_type=FaultType.COOLING_POOR),
        TurnAnalysis(intent=Intent.AFFIRM),
        TurnAnalysis(intent=Intent.AFFIRM),
        TurnAnalysis(intent=Intent.AFFIRM),
        TurnAnalysis(name="张"),
        TurnAnalysis(intent=Intent.AFFIRM),
        TurnAnalysis(address=Address(province="浙江省", city="杭州市", county="余杭区", town="北干街道", detail="康都紫轩小区")),
        TurnAnalysis(intent=Intent.AFFIRM),
        TurnAnalysis(purchase_channel="京东"),
        TurnAnalysis(aircon_model="挂机"),
    ]
    engine, store = make_engine(tmp_path, analyses)
    texts = [
        "制冷效果差",
        "洗过但是没用",
        "调到制冷了",
        "门窗关好了",
        "张",
        "是的",
        "浙江省杭州市余杭区北干街道康都紫轩小区",
        "对的",
        "京东",
        "挂机",
    ]
    session_id = None
    responses = []
    for index, text in enumerate(texts):
        response = engine.chat(
            ChatRequest(
                session_id=session_id,
                text=text,
                phone_number="13800138000" if index == 0 else None,
            )
        )
        session_id = response.session_id
        responses.append(response)

    assert responses[0].reply == "请问您最近 1 到 2 个月内过滤网清洗过吗？"
    assert responses[0].work_order.created is False
    assert responses[4].stage == "collect.number_confirm"
    assert responses[4].work_order.created is True
    assert responses[4].work_order.reason == "diagnosis_complete"
    assert responses[-1].action.value == "finished"
    assert responses[-1].stage == "collect.done"
    assert responses[-1].collected.name == "张"
    assert responses[-1].collected.number == "13800138000"
    assert responses[-1].collected.address_text == "浙江省杭州市余杭区北干街道康都紫轩小区"
    assert responses[-1].collected.purchase_channel == "京东"
    assert responses[-1].collected.aircon_model == "挂机"

    saved = store.get(session_id)
    assert saved is not None
    assert saved.state_info.collect_info == "done"
    assert len(saved.history) == 20


def test_non_cooling_fault_skips_diagnosis(tmp_path):
    engine, _ = make_engine(
        tmp_path, [TurnAnalysis(fault_type=FaultType.OTHER)]
    )
    response = engine.chat(ChatRequest(text="空调漏水", phone_number="13800138000"))
    assert response.stage == "collect.name"
    assert response.work_order.created is True
    assert response.work_order.reason == "non_cooling_fault"
    assert response.reply == "非常抱歉给您添麻烦了，我帮您安排售后处理，请问您贵姓？"


def test_repeated_reply_falls_back_to_work_order(tmp_path):
    analyses = [
        TurnAnalysis(fault_type=FaultType.COOLING_POOR),
        TurnAnalysis(intent=Intent.UNCLEAR),
        TurnAnalysis(intent=Intent.UNCLEAR),
        TurnAnalysis(intent=Intent.UNCLEAR),
    ]
    engine, store = make_engine(tmp_path, analyses)
    first = engine.chat(ChatRequest(text="制冷效果差", phone_number="13800138000"))
    session_id = first.session_id
    assert first.stage == "fault.ask_filter"

    second = engine.chat(ChatRequest(session_id=session_id, text="嗯？"))
    assert second.stage == "fault.ask_filter"
    engine.chat(ChatRequest(session_id=session_id, text="嗯？"))
    fourth = engine.chat(ChatRequest(session_id=session_id, text="嗯？"))

    assert fourth.stage == "collect.name"
    assert fourth.work_order.created is True
    assert fourth.work_order.reason == "repeat_fallback"
    assert fourth.reply == "非常抱歉给您添麻烦了，我帮您安排售后处理，请问您贵姓？"


def test_unknown_session_raises(tmp_path):
    engine, _ = make_engine(tmp_path, [])
    try:
        engine.chat(ChatRequest(session_id="missing", text="你好"))
    except SessionNotFound:
        pass
    else:
        raise AssertionError("SessionNotFound not raised")


def test_invalid_phone_on_creation_falls_back_to_number_input(tmp_path):
    engine, _ = make_engine(
        tmp_path,
        [
            TurnAnalysis(fault_type=FaultType.OTHER),
            TurnAnalysis(name="李"),
        ],
    )
    first = engine.chat(ChatRequest(text="不开机", phone_number="12345"))
    second = engine.chat(ChatRequest(session_id=first.session_id, text="李"))
    assert second.stage == "collect.number_input"
    assert second.reply == "麻烦您完整的说下联系人的 11 位手机号码"


def test_terminal_session_replies_ending_without_restart(tmp_path):
    engine, _ = make_engine(tmp_path, [])
    session_id = None
    # 直接走完一个最短流程需要数据；这里用 SQLite 预置终态会话
    from app.schemas import Session

    store = engine.store
    store.save(Session(session_id="done-1", stage="fault.done"))
    response = engine.chat(ChatRequest(session_id="done-1", text="还有问题"))
    assert response.action.value == "finished"
    assert response.stage == "fault.done"
    assert response.reply.startswith("好的，如果还有其他问题")


def test_state_persists_across_engine_instances(tmp_path):
    analyses = [
        TurnAnalysis(fault_type=FaultType.OTHER),
        TurnAnalysis(name="王"),
    ]
    engine, _ = make_engine(tmp_path, analyses)
    first = engine.chat(ChatRequest(text="漏水", phone_number="13800138000"))

    second_engine, _ = make_engine(tmp_path, [TurnAnalysis(name="王")])
    second = second_engine.chat(ChatRequest(session_id=first.session_id, text="王"))
    assert second.stage == "collect.number_confirm"


def test_broken_nlu_falls_back_on_triage(tmp_path, caplog):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    engine = DialogueEngine(store=store, nlu=BrokenNLU())

    with caplog.at_level(logging.INFO):
        response = engine.chat(
            ChatRequest(text="空调有问题", phone_number="13800138000")
        )

    assert response.stage == "fault.triage"
    assert response.reply == scripts.WELCOME
    assert "llm_ok=False" in caplog.text
