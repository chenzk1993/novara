from __future__ import annotations

from app.dialogue import scripts
from app.dialogue.addresses import ask_for_missing, format_address, is_complete
from app.dialogue.phone import extract_valid_mobile
from app.dialogue.stages import (
    COLLECT_ADDRESS,
    COLLECT_ADDRESS_CONFIRM,
    COLLECT_AIRCON_MODEL,
    COLLECT_DONE,
    COLLECT_NAME,
    COLLECT_NUMBER_CONFIRM,
    COLLECT_NUMBER_INPUT,
    COLLECT_PURCHASE_CHANNEL,
    COLLECT_TRANSFERRED,
)
from app.dialogue.types import MachineResult
from app.schemas import Action, Address, Intent, Session, TurnAnalysis

ALLOWED_MODELS = {"挂机", "柜机", "中央空调", "空气源热泵"}
UN_CLEAR_LIMIT = 2

_LABELS = {
    COLLECT_NAME: "姓名",
    COLLECT_NUMBER_CONFIRM: "联系方式",
    COLLECT_NUMBER_INPUT: "联系方式",
    COLLECT_ADDRESS: "维修地址",
    COLLECT_ADDRESS_CONFIRM: "维修地址",
    COLLECT_PURCHASE_CHANNEL: "购买渠道",
    COLLECT_AIRCON_MODEL: "空调类型",
}


class InfoCollectionMachine:
    def step(
        self, session: Session, analysis: TurnAnalysis, user_text: str
    ) -> MachineResult:
        stage = session.stage
        if stage in (COLLECT_DONE, COLLECT_TRANSFERRED):
            return self._terminal(stage)
        if analysis.intent == Intent.REPORT:
            return self._transfer()
        if analysis.intent == Intent.EMOTIONAL:
            return MachineResult(
                stage,
                f"{scripts.soothe_collect(_LABELS.get(stage, '信息'))}{current_question(session)}",
                Action.CONTINUE,
            )
        if stage == COLLECT_NAME:
            return self._name(session, analysis)
        if stage == COLLECT_NUMBER_CONFIRM:
            return self._number_confirm(session, analysis)
        if stage == COLLECT_NUMBER_INPUT:
            return self._number_input(session, analysis, user_text)
        if stage == COLLECT_ADDRESS:
            return self._address(session, analysis)
        if stage == COLLECT_ADDRESS_CONFIRM:
            return self._address_confirm(session, analysis)
        if stage == COLLECT_PURCHASE_CHANNEL:
            return self._channel(session, analysis)
        if stage == COLLECT_AIRCON_MODEL:
            return self._model(session, analysis)
        return self._terminal(COLLECT_TRANSFERRED)

    def _terminal(self, stage: str) -> MachineResult:
        if stage == COLLECT_DONE:
            return MachineResult(COLLECT_DONE, scripts.ENDING_DONE, Action.FINISHED)
        return MachineResult(COLLECT_TRANSFERRED, scripts.TRANSFER_HUMAN, Action.TRANSFER_HUMAN)

    def _transfer(self) -> MachineResult:
        return MachineResult(COLLECT_TRANSFERRED, scripts.TRANSFER_HUMAN, Action.TRANSFER_HUMAN)

    def _advance(self, session: Session) -> None:
        session.counters.stage_unclear_streak = 0

    def _unclear(self, session: Session, reply: str) -> MachineResult:
        session.counters.stage_unclear_streak += 1
        if session.counters.stage_unclear_streak >= UN_CLEAR_LIMIT:
            return self._transfer()
        return MachineResult(session.stage, reply, Action.CONTINUE)

    def _name(self, session: Session, analysis: TurnAnalysis) -> MachineResult:
        name = analysis.name.strip()
        if not name:
            return self._unclear(session, scripts.ASK_NAME)
        session.user_info.name = name
        self._advance(session)
        phone = extract_valid_mobile(session.phone_number)
        if phone:
            session.phone_number = phone
            return MachineResult(
                COLLECT_NUMBER_CONFIRM,
                scripts.confirm_number(phone),
                Action.CONTINUE,
            )
        return MachineResult(COLLECT_NUMBER_INPUT, scripts.ASK_NUMBER, Action.CONTINUE)

    def _number_confirm(
        self, session: Session, analysis: TurnAnalysis
    ) -> MachineResult:
        phone = extract_valid_mobile(session.phone_number)
        if analysis.intent == Intent.AFFIRM:
            if not phone:
                return MachineResult(
                    COLLECT_NUMBER_INPUT, scripts.ASK_NUMBER, Action.CONTINUE
                )
            session.user_info.number = phone
            self._advance(session)
            return MachineResult(COLLECT_ADDRESS, scripts.ASK_ADDRESS, Action.CONTINUE)
        if analysis.intent == Intent.DENY:
            self._advance(session)
            return MachineResult(COLLECT_NUMBER_INPUT, scripts.ASK_NUMBER, Action.CONTINUE)
        return self._unclear(session, scripts.confirm_number(session.phone_number))

    def _number_input(
        self, session: Session, analysis: TurnAnalysis, user_text: str
    ) -> MachineResult:
        number = extract_valid_mobile(analysis.phone) or extract_valid_mobile(user_text)
        if not number:
            return self._unclear(session, scripts.ASK_NUMBER)
        session.user_info.number = number
        self._advance(session)
        return MachineResult(COLLECT_ADDRESS, scripts.ASK_ADDRESS, Action.CONTINUE)

    def _address(self, session: Session, analysis: TurnAnalysis) -> MachineResult:
        target = session.user_info.address
        changed = False
        for field in ("province", "city", "county", "town", "detail"):
            value = getattr(analysis.address, field).strip()
            if value and value != getattr(target, field):
                setattr(target, field, value)
                changed = True
        if is_complete(target):
            self._advance(session)
            return MachineResult(
                COLLECT_ADDRESS_CONFIRM,
                scripts.confirm_address(format_address(target)),
                Action.CONTINUE,
            )
        reply = ask_for_missing(target)
        if changed:
            self._advance(session)
            return MachineResult(COLLECT_ADDRESS, reply, Action.CONTINUE)
        return self._unclear(session, reply)

    def _address_confirm(
        self, session: Session, analysis: TurnAnalysis
    ) -> MachineResult:
        if analysis.intent in (Intent.AFFIRM, Intent.UNCLEAR):
            self._advance(session)
            session.counters.address_deny_streak = 0
            return MachineResult(
                COLLECT_PURCHASE_CHANNEL, scripts.ASK_CHANNEL, Action.CONTINUE
            )
        if analysis.intent == Intent.DENY:
            self._advance(session)
            session.counters.address_deny_streak += 1
            if session.counters.address_deny_streak >= UN_CLEAR_LIMIT:
                return self._transfer()
            session.user_info.address = Address()
            return MachineResult(COLLECT_ADDRESS, scripts.ASK_ADDRESS, Action.CONTINUE)
        return self._unclear(
            session,
            scripts.confirm_address(format_address(session.user_info.address)),
        )

    def _channel(self, session: Session, analysis: TurnAnalysis) -> MachineResult:
        channel = analysis.purchase_channel.strip()
        if not channel:
            return self._unclear(session, scripts.ASK_CHANNEL)
        session.user_info.purchase_channel = channel
        self._advance(session)
        return MachineResult(COLLECT_AIRCON_MODEL, scripts.ASK_MODEL, Action.CONTINUE)

    def _model(self, session: Session, analysis: TurnAnalysis) -> MachineResult:
        model = analysis.aircon_model.strip()
        if model in ALLOWED_MODELS:
            session.user_info.aircon_model = model
            self._advance(session)
            session.counters.model_unclear_streak = 0
            return MachineResult(COLLECT_DONE, scripts.ENDING_DONE, Action.FINISHED)
        session.counters.model_unclear_streak += 1
        if session.counters.model_unclear_streak >= UN_CLEAR_LIMIT:
            return self._transfer()
        return MachineResult(COLLECT_AIRCON_MODEL, scripts.MODEL_SCIENCE, Action.CONTINUE)


def current_question(session: Session) -> str:
    stage = session.stage
    if stage == COLLECT_NAME:
        return scripts.ASK_NAME
    if stage == COLLECT_NUMBER_CONFIRM:
        return scripts.confirm_number(session.phone_number)
    if stage == COLLECT_NUMBER_INPUT:
        return scripts.ASK_NUMBER
    if stage == COLLECT_ADDRESS:
        return scripts.ASK_ADDRESS
    if stage == COLLECT_ADDRESS_CONFIRM:
        return scripts.confirm_address(format_address(session.user_info.address))
    if stage == COLLECT_PURCHASE_CHANNEL:
        return scripts.ASK_CHANNEL
    if stage == COLLECT_AIRCON_MODEL:
        return scripts.ASK_MODEL
    if stage == COLLECT_DONE:
        return scripts.ENDING_DONE
    return scripts.TRANSFER_HUMAN
