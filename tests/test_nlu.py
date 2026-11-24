from app.dialogue import stages
from app.nlu import NLU
from app.schemas import Address, Message

import pytest


class FakeLLM:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def complete_json(self, system_prompt, user_prompt):
        self.calls.append((system_prompt, user_prompt))
        if self.error:
            raise self.error
        return self.result


def analyze(stage, result, text="用户输入", error=None):
    nlu = NLU(FakeLLM(result=result, error=error))
    return nlu.analyze(stage, "当前问题", text, [Message(role="assistant", content="历史")])


def test_triage_keeps_fault_type():
    analysis = analyze(stages.FAULT_TRIAGE, {"fault_type": "cooling_poor", "intent": "unclear"})
    assert analysis.fault_type.value == "cooling_poor"


def test_ask_stage_keeps_intent():
    analysis = analyze(stages.FAULT_ASK_FILTER, {"intent": "affirm", "name": "张"})
    assert analysis.intent.value == "affirm"
    assert analysis.name == ""


def test_collect_name_keeps_only_name():
    analysis = analyze(
        stages.COLLECT_NAME,
        {
            "name": "张",
            "address": {"province": "浙江省", "city": "杭州市"},
            "purchase_channel": "京东",
            "aircon_model": "挂机",
            "phone": "13800138000",
        },
    )
    assert analysis.name == "张"
    assert analysis.address == Address()
    assert analysis.purchase_channel == ""
    assert analysis.aircon_model == ""
    assert analysis.phone == ""


def test_number_stage_keeps_phone():
    analysis = analyze(stages.COLLECT_NUMBER_INPUT, {"phone": "幺三八零零一三八零零零"})
    assert analysis.phone == "幺三八零零一三八零零零"


def test_address_stage_keeps_address():
    analysis = analyze(
        stages.COLLECT_ADDRESS,
        {"address": {"province": "浙江省", "city": "杭州市", "county": "余杭区"}},
    )
    assert analysis.address.province == "浙江省"
    assert analysis.address.city == "杭州市"
    assert analysis.address.county == "余杭区"
    assert analysis.address.town == ""


def test_channel_stage_keeps_channel():
    analysis = analyze(stages.COLLECT_PURCHASE_CHANNEL, {"purchase_channel": "京东"})
    assert analysis.purchase_channel == "京东"


def test_model_stage_keeps_valid_model_only():
    valid = analyze(stages.COLLECT_AIRCON_MODEL, {"aircon_model": "挂机"})
    invalid = analyze(stages.COLLECT_AIRCON_MODEL, {"aircon_model": "壁挂式"})
    assert valid.aircon_model == "挂机"
    assert invalid.aircon_model == ""


def test_invalid_intent_becomes_unclear():
    analysis = analyze(stages.FAULT_ASK_FILTER, {"intent": "not-an-intent"})
    assert analysis.intent.value == "unclear"


def test_llm_error_returns_unclear():
    analysis = analyze(stages.FAULT_ASK_FILTER, None, error=RuntimeError("boom"))
    assert analysis.intent.value == "unclear"


def test_llm_error_reraises_when_requested():
    nlu = NLU(FakeLLM(result=None, error=RuntimeError("boom")))
    with pytest.raises(RuntimeError, match="boom"):
        nlu.analyze(
            stages.FAULT_ASK_FILTER,
            "当前问题",
            "用户输入",
            [],
            raise_on_error=True,
        )


def test_prompt_contains_stage_and_user_text():
    llm = FakeLLM(result={"intent": "deny"})
    NLU(llm).analyze(stages.FAULT_ASK_COOL, "当前问题", "没调过", [])
    _, user_prompt = llm.calls[0]
    assert stages.FAULT_ASK_COOL in user_prompt
    assert "没调过" in user_prompt
