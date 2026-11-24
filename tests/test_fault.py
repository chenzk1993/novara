from app.dialogue import scripts, stages
from app.dialogue.fault import FaultDiagnosisMachine, current_question
from app.schemas import Action, FaultType, Intent, Session, TurnAnalysis


def run(stage, analysis, phone="13800138000"):
    session = Session(session_id="s1", phone_number=phone, stage=stage)
    result = FaultDiagnosisMachine().step(session, analysis)
    return session, result


def test_triage_cooling_poor_starts_filter_question():
    session, result = run(
        stages.FAULT_TRIAGE, TurnAnalysis(fault_type=FaultType.COOLING_POOR)
    )
    assert result.next_stage == stages.FAULT_ASK_FILTER
    assert result.reply == "请问您最近 1 到 2 个月内过滤网清洗过吗？"
    assert result.action == Action.CONTINUE


def test_triage_other_fault_creates_work_order():
    session, result = run(
        stages.FAULT_TRIAGE, TurnAnalysis(fault_type=FaultType.OTHER)
    )
    assert result.next_stage == stages.COLLECT_NAME
    assert result.reply == "非常抱歉给您添麻烦了，我帮您安排售后处理，请问您贵姓？"
    assert session.state_info.create_work_order == 1
    assert session.state_info.work_order_reason == "non_cooling_fault"


def test_triage_report_creates_work_order():
    session, result = run(stages.FAULT_TRIAGE, TurnAnalysis(intent=Intent.REPORT))
    assert result.next_stage == stages.COLLECT_NAME
    assert session.state_info.create_work_order == 1


def test_triage_report_wins_over_cooling_poor_fault_type():
    session, result = run(
        stages.FAULT_TRIAGE,
        TurnAnalysis(fault_type=FaultType.COOLING_POOR, intent=Intent.REPORT),
    )
    assert result.next_stage == stages.COLLECT_NAME
    assert result.reply == scripts.REPORT
    assert session.state_info.create_work_order == 1
    assert session.state_info.work_order_reason == "user_report"


def test_triage_emotional_stays():
    session, result = run(stages.FAULT_TRIAGE, TurnAnalysis(intent=Intent.EMOTIONAL))
    assert result.next_stage == stages.FAULT_TRIAGE
    assert result.reply.startswith("非常理解您的心情")


def test_triage_unclear_repeats_welcome():
    session, result = run(stages.FAULT_TRIAGE, TurnAnalysis())
    assert result.next_stage == stages.FAULT_TRIAGE
    assert result.reply == "请问空调出现了什么问题呢，您可以说制冷效果差、不开机、内机或外机漏水等"


def test_filter_affirm_including_no_effect_moves_to_cool():
    session, result = run(stages.FAULT_ASK_FILTER, TurnAnalysis(intent=Intent.AFFIRM))
    assert session.fault_diagnosis_info.is_cleaned == 1
    assert result.next_stage == stages.FAULT_ASK_COOL
    assert result.reply == "空调有调整到制冷模式，温度 16℃，且高风速或强力风吗？"


def test_filter_deny_goes_to_advice():
    session, result = run(stages.FAULT_ASK_FILTER, TurnAnalysis(intent=Intent.DENY))
    assert session.fault_diagnosis_info.is_cleaned == 0
    assert result.next_stage == stages.FAULT_SUGGEST_FILTER
    assert result.reply == "你先清洗一下空调过滤网，如果效果还是不好，再致电我们维修，您看可以吗？"


def test_filter_report_creates_work_order():
    session, result = run(stages.FAULT_ASK_FILTER, TurnAnalysis(intent=Intent.REPORT))
    assert result.next_stage == stages.COLLECT_NAME
    assert session.state_info.create_work_order == 1


def test_filter_emotional_stays_with_soothe():
    session, result = run(stages.FAULT_ASK_FILTER, TurnAnalysis(intent=Intent.EMOTIONAL))
    assert result.next_stage == stages.FAULT_ASK_FILTER
    assert result.reply == (
        "非常理解您的心情，还请配合确认一下，"
        "请问您最近 1 到 2 个月内过滤网清洗过吗？"
    )


def test_filter_unclear_reasks():
    session, result = run(stages.FAULT_ASK_FILTER, TurnAnalysis(intent=Intent.UNCLEAR))
    assert result.next_stage == stages.FAULT_ASK_FILTER
    assert result.reply == "麻烦确认下，请问您最近 1 到 2 个月内过滤网清洗过吗？"


def test_cool_affirm_moves_to_windows():
    session, result = run(stages.FAULT_ASK_COOL, TurnAnalysis(intent=Intent.AFFIRM))
    assert session.fault_diagnosis_info.is_set_cool_mode == 1
    assert result.next_stage == stages.FAULT_ASK_WINDOWS


def test_cool_deny_goes_to_advice():
    session, result = run(stages.FAULT_ASK_COOL, TurnAnalysis(intent=Intent.DENY))
    assert session.fault_diagnosis_info.is_set_cool_mode == 0
    assert result.next_stage == stages.FAULT_SUGGEST_COOL


def test_windows_affirm_completes_diagnosis():
    session = Session(session_id="s1", stage=stages.FAULT_ASK_WINDOWS)
    session.fault_diagnosis_info.is_cleaned = 1
    session.fault_diagnosis_info.is_set_cool_mode = 1
    result = FaultDiagnosisMachine().step(session, TurnAnalysis(intent=Intent.AFFIRM))
    assert session.fault_diagnosis_info.are_windows_closed == 1
    assert result.next_stage == stages.COLLECT_NAME
    assert session.state_info.create_work_order == 1
    assert session.state_info.work_order_reason == "diagnosis_complete"


def test_windows_deny_goes_to_advice():
    session, result = run(stages.FAULT_ASK_WINDOWS, TurnAnalysis(intent=Intent.DENY))
    assert session.fault_diagnosis_info.are_windows_closed == 0
    assert result.next_stage == stages.FAULT_SUGGEST_WINDOWS


def test_suggest_accept_finishes_without_work_order():
    session, result = run(stages.FAULT_SUGGEST_FILTER, TurnAnalysis(intent=Intent.ACCEPT))
    assert result.next_stage == stages.FAULT_DONE
    assert result.action == Action.FINISHED
    assert session.state_info.create_work_order == 0
    assert result.reply.startswith("好的，如果还有其他问题")


def test_suggest_reject_creates_work_order():
    session, result = run(stages.FAULT_SUGGEST_COOL, TurnAnalysis(intent=Intent.REJECT))
    assert result.next_stage == stages.COLLECT_NAME
    assert session.state_info.create_work_order == 1


def test_suggest_unclear_repeats_advice():
    session, result = run(stages.FAULT_SUGGEST_WINDOWS, TurnAnalysis(intent=Intent.UNCLEAR))
    assert result.next_stage == stages.FAULT_SUGGEST_WINDOWS
    assert result.reply == "请您紧闭门窗观察使用一段时间，如果效果还是不好，再致电我们维修，您看可以吗？"


def test_current_question_mapping():
    session = Session(session_id="s1", stage=stages.FAULT_ASK_COOL)
    assert current_question(session) == "空调有调整到制冷模式，温度 16℃，且高风速或强力风吗？"
