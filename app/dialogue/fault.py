from __future__ import annotations

from app.dialogue import scripts
from app.dialogue.stages import (
    COLLECT_NAME,
    FAULT_ASK_COOL,
    FAULT_ASK_FILTER,
    FAULT_ASK_WINDOWS,
    FAULT_DONE,
    FAULT_SUGGEST_COOL,
    FAULT_SUGGEST_FILTER,
    FAULT_SUGGEST_WINDOWS,
    FAULT_TRIAGE,
)
from app.dialogue.types import MachineResult
from app.schemas import Action, FaultType, Intent, Session, TurnAnalysis


class FaultDiagnosisMachine:
    def step(self, session: Session, analysis: TurnAnalysis) -> MachineResult:
        stage = session.stage
        if stage == FAULT_TRIAGE:
            return self._triage(session, analysis)
        if stage == FAULT_ASK_FILTER:
            return self._ask(
                session,
                analysis,
                stage=FAULT_ASK_FILTER,
                field="is_cleaned",
                question=scripts.ASK_FILTER,
                next_stage=FAULT_ASK_COOL,
                suggest_stage=FAULT_SUGGEST_FILTER,
                advice=scripts.ADVICE_FILTER,
            )
        if stage == FAULT_ASK_COOL:
            return self._ask(
                session,
                analysis,
                stage=FAULT_ASK_COOL,
                field="is_set_cool_mode",
                question=scripts.ASK_COOL,
                next_stage=FAULT_ASK_WINDOWS,
                suggest_stage=FAULT_SUGGEST_COOL,
                advice=scripts.ADVICE_COOL,
            )
        if stage == FAULT_ASK_WINDOWS:
            return self._ask_windows(session, analysis)
        if stage in (FAULT_SUGGEST_FILTER, FAULT_SUGGEST_COOL, FAULT_SUGGEST_WINDOWS):
            advice = {
                FAULT_SUGGEST_FILTER: scripts.ADVICE_FILTER,
                FAULT_SUGGEST_COOL: scripts.ADVICE_COOL,
                FAULT_SUGGEST_WINDOWS: scripts.ADVICE_WINDOWS,
            }[stage]
            return self._suggest(session, analysis, stage, advice)
        return MachineResult(FAULT_TRIAGE, scripts.WELCOME, Action.CONTINUE)

    def _triage(self, session: Session, analysis: TurnAnalysis) -> MachineResult:
        if analysis.fault_type == FaultType.COOLING_POOR:
            return MachineResult(FAULT_ASK_FILTER, scripts.ASK_FILTER, Action.CONTINUE)
        if analysis.fault_type == FaultType.OTHER:
            return self._work_order(session, "non_cooling_fault")
        if analysis.intent == Intent.REPORT:
            return self._work_order(session, "user_report")
        if analysis.intent == Intent.EMOTIONAL:
            return MachineResult(
                FAULT_TRIAGE, scripts.soothe(scripts.WELCOME), Action.CONTINUE
            )
        return MachineResult(FAULT_TRIAGE, scripts.WELCOME, Action.CONTINUE)

    def _ask(
        self,
        session: Session,
        analysis: TurnAnalysis,
        *,
        stage: str,
        field: str,
        question: str,
        next_stage: str,
        suggest_stage: str,
        advice: str,
    ) -> MachineResult:
        if analysis.intent == Intent.AFFIRM:
            setattr(session.fault_diagnosis_info, field, 1)
            return MachineResult(next_stage, _question_for(next_stage), Action.CONTINUE)
        if analysis.intent == Intent.DENY:
            setattr(session.fault_diagnosis_info, field, 0)
            return MachineResult(suggest_stage, advice, Action.CONTINUE)
        if analysis.intent == Intent.REPORT:
            return self._work_order(session, "user_report")
        if analysis.intent == Intent.EMOTIONAL:
            return MachineResult(stage, scripts.soothe(question), Action.CONTINUE)
        return MachineResult(stage, scripts.clarify(question), Action.CONTINUE)

    def _ask_windows(
        self, session: Session, analysis: TurnAnalysis
    ) -> MachineResult:
        if analysis.intent == Intent.AFFIRM:
            session.fault_diagnosis_info.are_windows_closed = 1
            info = session.fault_diagnosis_info
            if (
                info.is_cleaned == 1
                and info.is_set_cool_mode == 1
                and info.are_windows_closed == 1
            ):
                return self._work_order(session, "diagnosis_complete")
            return MachineResult(
                FAULT_ASK_WINDOWS, scripts.ASK_WINDOWS, Action.CONTINUE
            )
        if analysis.intent == Intent.DENY:
            session.fault_diagnosis_info.are_windows_closed = 0
            return MachineResult(
                FAULT_SUGGEST_WINDOWS, scripts.ADVICE_WINDOWS, Action.CONTINUE
            )
        if analysis.intent == Intent.REPORT:
            return self._work_order(session, "user_report")
        if analysis.intent == Intent.EMOTIONAL:
            return MachineResult(
                FAULT_ASK_WINDOWS,
                scripts.soothe(scripts.ASK_WINDOWS),
                Action.CONTINUE,
            )
        return MachineResult(
            FAULT_ASK_WINDOWS, scripts.clarify(scripts.ASK_WINDOWS), Action.CONTINUE
        )

    def _suggest(
        self,
        session: Session,
        analysis: TurnAnalysis,
        stage: str,
        advice: str,
    ) -> MachineResult:
        if analysis.intent == Intent.ACCEPT:
            session.state_info.create_work_order = 0
            return MachineResult(FAULT_DONE, scripts.ENDING_SELF, Action.FINISHED)
        if analysis.intent in (Intent.REJECT, Intent.REPORT):
            return self._work_order(session, "user_report")
        if analysis.intent == Intent.EMOTIONAL:
            return MachineResult(stage, scripts.soothe(advice), Action.CONTINUE)
        return MachineResult(stage, advice, Action.CONTINUE)

    def _work_order(self, session: Session, reason: str) -> MachineResult:
        session.state_info.create_work_order = 1
        session.state_info.work_order_reason = reason
        return MachineResult(COLLECT_NAME, scripts.REPORT, Action.CONTINUE)


def _question_for(stage: str) -> str:
    return {
        FAULT_ASK_FILTER: scripts.ASK_FILTER,
        FAULT_ASK_COOL: scripts.ASK_COOL,
        FAULT_ASK_WINDOWS: scripts.ASK_WINDOWS,
    }.get(stage, scripts.WELCOME)


def current_question(session: Session) -> str:
    return {
        FAULT_TRIAGE: scripts.WELCOME,
        FAULT_ASK_FILTER: scripts.ASK_FILTER,
        FAULT_ASK_COOL: scripts.ASK_COOL,
        FAULT_ASK_WINDOWS: scripts.ASK_WINDOWS,
        FAULT_SUGGEST_FILTER: scripts.ADVICE_FILTER,
        FAULT_SUGGEST_COOL: scripts.ADVICE_COOL,
        FAULT_SUGGEST_WINDOWS: scripts.ADVICE_WINDOWS,
        FAULT_DONE: scripts.ENDING_SELF,
    }.get(session.stage, scripts.WELCOME)
