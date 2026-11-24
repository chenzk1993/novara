import pytest

from app.dialogue import stages
from app.schemas import (
    Action,
    Address,
    ChatResponse,
    Collected,
    DiagnosisInfo,
    Session,
    StateInfo,
    TurnAnalysis,
    WorkOrder,
)


def test_session_defaults():
    session = Session(session_id="s1")
    assert session.stage == stages.FAULT_TRIAGE
    assert session.state_info.create_work_order == 0
    assert session.state_info.collect_info == "name"
    assert session.user_info.address.province == ""
    assert session.fault_diagnosis_info.are_windows_closed == 0
    assert session.counters.same_reply_streak == 0


def test_turn_analysis_defaults():
    analysis = TurnAnalysis()
    assert analysis.intent.value == "unclear"
    assert analysis.fault_type.value == "unclear"
    assert analysis.address.detail == ""


def test_stage_helpers():
    assert stages.is_fault("fault.ask_filter") is True
    assert stages.is_collect("collect.address") is True
    assert stages.is_fault("collect.address") is False
    assert stages.collect_info_for(stages.COLLECT_ADDRESS_CONFIRM) == "address"
    assert stages.collect_info_for(stages.COLLECT_DONE) == "done"
    assert stages.collect_info_for("unknown") == "name"


def test_chat_response_serializes_action_as_string():
    response = ChatResponse(
        session_id="s1",
        reply="hi",
        stage="fault.triage",
        action=Action.CONTINUE,
        collected=Collected(),
        diagnosis=DiagnosisInfo(),
        work_order=WorkOrder(),
    )
    assert response.model_dump()["action"] == "continue"
    assert response.model_dump()["work_order"] == {"created": False, "reason": ""}


def test_state_info_internal_reason_field():
    state = StateInfo()
    assert state.work_order_reason == ""
