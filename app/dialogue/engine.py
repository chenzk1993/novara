from __future__ import annotations

import logging
import time
import uuid

from app.dialogue import scripts
from app.dialogue.addresses import format_address
from app.dialogue.collect import InfoCollectionMachine, current_question as collect_question
from app.dialogue.fault import FaultDiagnosisMachine, current_question as fault_question
from app.dialogue.phone import extract_valid_mobile
from app.dialogue.stages import (
    COLLECT_DONE,
    COLLECT_NAME,
    COLLECT_TRANSFERRED,
    FAULT_DONE,
    collect_info_for,
    is_collect,
    is_fault,
)
from app.dialogue.types import MachineResult
from app.nlu import NLU
from app.preprocess import preprocess
from app.schemas import (
    Action,
    ChatRequest,
    ChatResponse,
    Collected,
    Message,
    Session,
    TurnAnalysis,
    WorkOrder,
)
from app.storage import SessionStore

MAX_HISTORY_MESSAGES = 50

logger = logging.getLogger(__name__)


class SessionNotFound(Exception):
    pass


class DialogueEngine:
    def __init__(
        self,
        store: SessionStore,
        nlu: NLU,
        fault_machine: FaultDiagnosisMachine | None = None,
        collect_machine: InfoCollectionMachine | None = None,
    ):
        self._store = store
        self._nlu = nlu
        self._fault = fault_machine or FaultDiagnosisMachine()
        self._collect = collect_machine or InfoCollectionMachine()

    @property
    def store(self) -> SessionStore:
        return self._store

    def chat(self, request: ChatRequest) -> ChatResponse:
        started = time.perf_counter()
        if request.session_id:
            session = self._store.get(request.session_id)
            if session is None:
                raise SessionNotFound(request.session_id)
        else:
            session = self._new_session(request)

        text = preprocess(request.text)
        previous_stage = session.stage
        result, llm_ok, intent = self._dispatch(session, text)

        if is_fault(previous_stage) and is_collect(result.next_stage):
            session.state_info.create_work_order = 1
            if not session.state_info.work_order_reason:
                session.state_info.work_order_reason = "user_report"

        session.stage = result.next_stage
        if is_collect(session.stage):
            session.state_info.collect_info = collect_info_for(session.stage)

        if is_fault(previous_stage) and is_collect(result.next_stage):
            session.counters.same_reply_streak = 0
        elif (
            is_fault(previous_stage)
            and result.next_stage != FAULT_DONE
            and result.action == Action.CONTINUE
        ):
            last_reply = self._last_assistant_reply(session)
            if last_reply is not None and last_reply == result.reply:
                session.counters.same_reply_streak += 1
            else:
                session.counters.same_reply_streak = 1
            if session.counters.same_reply_streak >= 3:
                session.state_info.create_work_order = 1
                session.state_info.work_order_reason = "repeat_fallback"
                session.state_info.collect_info = "name"
                session.counters.same_reply_streak = 0
                session.stage = COLLECT_NAME
                result = MachineResult(
                    COLLECT_NAME, scripts.REPORT, Action.CONTINUE
                )

        self._append_history(session, text, result.reply)
        self._store.save(session)
        latency_ms = (time.perf_counter() - started) * 1000
        logger.info(
            "turn session_id=%s stage=%s intent=%s llm_ok=%s latency_ms=%.1f",
            session.session_id,
            previous_stage,
            intent,
            llm_ok,
            latency_ms,
        )
        return self._to_response(session, result)

    def _dispatch(
        self, session: Session, text: str
    ) -> tuple[MachineResult, bool, str]:
        if session.stage == FAULT_DONE:
            return (
                MachineResult(FAULT_DONE, scripts.ENDING_SELF, Action.FINISHED),
                True,
                "none",
            )
        if session.stage == COLLECT_DONE:
            return (
                MachineResult(COLLECT_DONE, scripts.ENDING_DONE, Action.FINISHED),
                True,
                "none",
            )
        if session.stage == COLLECT_TRANSFERRED:
            return (
                MachineResult(
                    COLLECT_TRANSFERRED,
                    scripts.TRANSFER_HUMAN,
                    Action.TRANSFER_HUMAN,
                ),
                True,
                "none",
            )

        analysis, llm_ok = self._analyze(session, text)
        intent = analysis.intent.value
        if is_fault(session.stage):
            return self._fault.step(session, analysis), llm_ok, intent
        if is_collect(session.stage):
            return self._collect.step(session, analysis, text), llm_ok, intent
        return (
            MachineResult(session.stage, scripts.WELCOME, Action.CONTINUE),
            llm_ok,
            intent,
        )

    def _analyze(
        self, session: Session, text: str
    ) -> tuple[TurnAnalysis, bool]:
        question = (
            fault_question(session)
            if is_fault(session.stage)
            else collect_question(session)
        )
        try:
            analysis = self._nlu.analyze(
                session.stage,
                question,
                text,
                session.history,
                raise_on_error=True,
            )
        except Exception:
            logger.warning(
                "NLU analysis failed for session_id=%s stage=%s",
                session.session_id,
                session.stage,
                exc_info=True,
            )
            return TurnAnalysis(), False
        return analysis, True

    def _new_session(self, request: ChatRequest) -> Session:
        session_id = uuid.uuid4().hex
        session = Session(
            session_id=session_id,
            phone_number=extract_valid_mobile(request.phone_number or ""),
        )
        session.state_info.session_id = session_id
        return session

    @staticmethod
    def _last_assistant_reply(session: Session) -> str | None:
        for message in reversed(session.history):
            if message.role == "assistant":
                return message.content
        return None

    @staticmethod
    def _append_history(session: Session, user_text: str, reply: str) -> None:
        session.history.append(Message(role="user", content=user_text))
        session.history.append(Message(role="assistant", content=reply))
        if len(session.history) > MAX_HISTORY_MESSAGES:
            session.history = session.history[-MAX_HISTORY_MESSAGES:]

    def _to_response(
        self, session: Session, result: MachineResult
    ) -> ChatResponse:
        user_info = session.user_info
        return ChatResponse(
            session_id=session.session_id,
            reply=result.reply,
            stage=session.stage,
            action=result.action,
            collected=Collected(
                name=user_info.name,
                number=user_info.number,
                address=user_info.address,
                address_text=format_address(user_info.address),
                purchase_channel=user_info.purchase_channel,
                aircon_model=user_info.aircon_model,
            ),
            diagnosis=session.fault_diagnosis_info,
            work_order=WorkOrder(
                created=session.state_info.create_work_order == 1,
                reason=session.state_info.work_order_reason,
            ),
        )
