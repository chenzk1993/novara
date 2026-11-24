import pytest

from app.dialogue import stages
from app.dialogue.collect import InfoCollectionMachine, current_question
from app.schemas import Action, Address, Intent, Session, TurnAnalysis


def run(stage, analysis, text="用户输入", phone="13800138000"):
    session = Session(session_id="s1", phone_number=phone, stage=stage)
    result = InfoCollectionMachine().step(session, analysis, text)
    return session, result


def test_name_with_phone_goes_to_confirm():
    session, result = run(stages.COLLECT_NAME, TurnAnalysis(name="张"))
    assert session.user_info.name == "张"
    assert result.next_stage == stages.COLLECT_NUMBER_CONFIRM
    assert result.reply == "请问后续是联系您本次的来电号码 13800138000 吗？"


def test_name_accepts_full_name():
    session, result = run(stages.COLLECT_NAME, TurnAnalysis(name="张三"))
    assert session.user_info.name == "张三"
    assert result.next_stage == stages.COLLECT_NUMBER_CONFIRM


def test_name_without_phone_asks_number():
    session, result = run(stages.COLLECT_NAME, TurnAnalysis(name="张"), phone="")
    assert result.next_stage == stages.COLLECT_NUMBER_INPUT
    assert result.reply == "麻烦您完整的说下联系人的 11 位手机号码"


def test_name_unclear_twice_transfers_human():
    session = Session(session_id="s1", stage=stages.COLLECT_NAME)
    machine = InfoCollectionMachine()
    first = machine.step(session, TurnAnalysis(), "嗯？")
    session.stage = first.next_stage
    second = machine.step(session, TurnAnalysis(), "嗯？")
    assert second.next_stage == stages.COLLECT_TRANSFERRED
    assert second.action == Action.TRANSFER_HUMAN


def test_number_confirm_affirm_goes_to_address():
    session, result = run(stages.COLLECT_NUMBER_CONFIRM, TurnAnalysis(intent=Intent.AFFIRM))
    assert session.user_info.number == "13800138000"
    assert result.next_stage == stages.COLLECT_ADDRESS
    assert result.reply.startswith("嗯，好的，麻烦您说下完整的维修地址")


def test_number_confirm_deny_asks_number():
    session, result = run(stages.COLLECT_NUMBER_CONFIRM, TurnAnalysis(intent=Intent.DENY))
    assert result.next_stage == stages.COLLECT_NUMBER_INPUT
    assert result.reply == "麻烦您完整的说下联系人的 11 位手机号码"


def test_number_input_accepts_chinese_digits():
    session, result = run(
        stages.COLLECT_NUMBER_INPUT,
        TurnAnalysis(),
        text="幺三八零零一三八零零零",
    )
    assert session.user_info.number == "13800138000"
    assert result.next_stage == stages.COLLECT_ADDRESS


def test_number_input_invalid_reasks():
    session, result = run(stages.COLLECT_NUMBER_INPUT, TurnAnalysis(), text="12345")
    assert result.next_stage == stages.COLLECT_NUMBER_INPUT
    assert result.reply == "麻烦您完整的说下联系人的 11 位手机号码"


def test_address_complete_goes_to_confirm():
    address = Address(province="浙江省", city="杭州市", county="余杭区", town="北干街道", detail="康都紫轩小区")
    session, result = run(stages.COLLECT_ADDRESS, TurnAnalysis(address=address))
    assert session.user_info.address == address
    assert result.next_stage == stages.COLLECT_ADDRESS_CONFIRM
    assert result.reply == (
        "我跟您核对下地址：浙江省杭州市余杭区北干街道康都紫轩小区，"
        "请问地址信息是否正确？"
    )


def test_address_incomplete_asks_missing():
    address = Address(province="浙江省", city="杭州市", county="萧山区", town="北干街道", detail="")
    session, result = run(stages.COLLECT_ADDRESS, TurnAnalysis(address=address))
    assert result.next_stage == stages.COLLECT_ADDRESS
    assert result.reply == "请问您是在浙江省杭州市萧山区北干街道具体哪个小区或道路？"


def test_address_confirm_affirm_moves_to_channel():
    session, result = run(stages.COLLECT_ADDRESS_CONFIRM, TurnAnalysis(intent=Intent.AFFIRM))
    assert result.next_stage == stages.COLLECT_PURCHASE_CHANNEL
    assert result.reply.startswith("请问一下您当时是通过什么渠道购买的呢")


def test_address_confirm_unclear_also_moves_on():
    session, result = run(stages.COLLECT_ADDRESS_CONFIRM, TurnAnalysis(intent=Intent.UNCLEAR))
    assert result.next_stage == stages.COLLECT_PURCHASE_CHANNEL


def test_address_confirm_denied_twice_across_recollection_transfers_human():
    machine = InfoCollectionMachine()
    session = Session(session_id="s1", stage=stages.COLLECT_ADDRESS_CONFIRM)
    session.user_info.address = Address(
        province="浙江省", city="杭州市", county="余杭区", town="北干街道", detail="康都紫轩小区"
    )

    first = machine.step(session, TurnAnalysis(intent=Intent.DENY), "不对")
    assert first.next_stage == stages.COLLECT_ADDRESS
    assert session.counters.address_deny_streak == 1
    assert session.user_info.address == Address()

    session.stage = stages.COLLECT_ADDRESS
    corrected = Address(
        province="浙江省", city="杭州市", county="西湖区", town="文新街道", detail="桂花城"
    )
    recollect = machine.step(
        session, TurnAnalysis(address=corrected), "浙江省杭州市西湖区文新街道桂花城"
    )
    assert recollect.next_stage == stages.COLLECT_ADDRESS_CONFIRM
    assert session.counters.address_deny_streak == 1

    session.stage = stages.COLLECT_ADDRESS_CONFIRM
    second = machine.step(session, TurnAnalysis(intent=Intent.DENY), "还是不对")
    assert second.next_stage == stages.COLLECT_TRANSFERRED
    assert second.action == Action.TRANSFER_HUMAN


def test_address_recollection_does_not_merge_denied_fields():
    machine = InfoCollectionMachine()
    session = Session(session_id="s1", stage=stages.COLLECT_ADDRESS_CONFIRM)
    session.user_info.address = Address(
        province="浙江省", city="杭州市", county="余杭区", town="北干街道", detail="康都紫轩小区"
    )

    machine.step(session, TurnAnalysis(intent=Intent.DENY), "不对")
    session.stage = stages.COLLECT_ADDRESS
    partial = Address(province="浙江省", city="杭州市", county="西湖区")
    result = machine.step(session, TurnAnalysis(address=partial), "浙江省杭州市西湖区")

    assert session.user_info.address.town == ""
    assert session.user_info.address.detail == ""
    assert result.next_stage == stages.COLLECT_ADDRESS


def test_number_confirm_unclear_then_deny_then_invalid_does_not_transfer():
    machine = InfoCollectionMachine()
    session = Session(
        session_id="s1",
        phone_number="13800138000",
        stage=stages.COLLECT_NUMBER_CONFIRM,
    )

    first = machine.step(session, TurnAnalysis(), "嗯？")
    assert first.next_stage == stages.COLLECT_NUMBER_CONFIRM
    assert session.counters.stage_unclear_streak == 1

    deny = machine.step(session, TurnAnalysis(intent=Intent.DENY), "不是")
    assert deny.next_stage == stages.COLLECT_NUMBER_INPUT
    assert session.counters.stage_unclear_streak == 0

    session.stage = stages.COLLECT_NUMBER_INPUT
    invalid = machine.step(session, TurnAnalysis(), "12345")
    assert invalid.next_stage == stages.COLLECT_NUMBER_INPUT
    assert session.counters.stage_unclear_streak == 1


def test_channel_goes_to_model():
    session, result = run(
        stages.COLLECT_PURCHASE_CHANNEL, TurnAnalysis(purchase_channel="京东")
    )
    assert session.user_info.purchase_channel == "京东"
    assert result.next_stage == stages.COLLECT_AIRCON_MODEL
    assert result.reply.startswith("好的，空调是挂机、柜机")


def test_channel_unclear_twice_transfers_human():
    machine = InfoCollectionMachine()
    session = Session(session_id="s1", stage=stages.COLLECT_PURCHASE_CHANNEL)
    first = machine.step(session, TurnAnalysis(), "嗯")
    assert first.next_stage == stages.COLLECT_PURCHASE_CHANNEL
    second = machine.step(session, TurnAnalysis(), "嗯")
    assert second.next_stage == stages.COLLECT_TRANSFERRED


def test_model_valid_finishes():
    session, result = run(
        stages.COLLECT_AIRCON_MODEL, TurnAnalysis(aircon_model="挂机")
    )
    assert session.user_info.aircon_model == "挂机"
    assert result.next_stage == stages.COLLECT_DONE
    assert result.action == Action.FINISHED
    assert result.reply.startswith("您的工单已登记")


def test_model_unclear_first_time_gives_science():
    session, result = run(stages.COLLECT_AIRCON_MODEL, TurnAnalysis())
    assert result.next_stage == stages.COLLECT_AIRCON_MODEL
    assert result.reply == (
        "跟您简单区分一下：挂机是挂墙上的室内机；柜机是落地立式空调；"
        "中央空调是一拖多隐藏吊顶安装；空气源热泵一般用于全屋采暖、热水，您看是哪一种？"
    )


def test_model_unclear_twice_transfers_human():
    machine = InfoCollectionMachine()
    session = Session(session_id="s1", stage=stages.COLLECT_AIRCON_MODEL)
    first = machine.step(session, TurnAnalysis(), "不知道")
    second = machine.step(session, TurnAnalysis(), "不知道")
    assert second.next_stage == stages.COLLECT_TRANSFERRED


@pytest.mark.parametrize(
    "stage",
    [
        stages.COLLECT_NAME,
        stages.COLLECT_NUMBER_CONFIRM,
        stages.COLLECT_NUMBER_INPUT,
        stages.COLLECT_ADDRESS,
        stages.COLLECT_ADDRESS_CONFIRM,
        stages.COLLECT_PURCHASE_CHANNEL,
        stages.COLLECT_AIRCON_MODEL,
    ],
)
def test_report_transfers_from_every_collection_stage(stage):
    session, result = run(stage, TurnAnalysis(intent=Intent.REPORT))
    assert result.next_stage == stages.COLLECT_TRANSFERRED
    assert result.action == Action.TRANSFER_HUMAN


@pytest.mark.parametrize(
    "stage",
    [
        stages.COLLECT_NAME,
        stages.COLLECT_NUMBER_CONFIRM,
        stages.COLLECT_NUMBER_INPUT,
        stages.COLLECT_ADDRESS,
        stages.COLLECT_ADDRESS_CONFIRM,
        stages.COLLECT_PURCHASE_CHANNEL,
        stages.COLLECT_AIRCON_MODEL,
    ],
)
def test_emotional_stays_at_every_collection_stage(stage):
    session, result = run(stage, TurnAnalysis(intent=Intent.EMOTIONAL))
    assert result.next_stage == stage
    assert result.reply.startswith("非常理解您着急的心情")


def test_current_question_uses_stored_phone():
    session = Session(session_id="s1", phone_number="13800138000", stage=stages.COLLECT_NUMBER_CONFIRM)
    assert current_question(session) == "请问后续是联系您本次的来电号码 13800138000 吗？"
