from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Intent(str, Enum):
    AFFIRM = "affirm"
    DENY = "deny"
    UNCLEAR = "unclear"
    REPORT = "report"
    EMOTIONAL = "emotional"
    ACCEPT = "accept"
    REJECT = "reject"


class FaultType(str, Enum):
    COOLING_POOR = "cooling_poor"
    OTHER = "other"
    UNCLEAR = "unclear"


class Action(str, Enum):
    CONTINUE = "continue"
    FINISHED = "finished"
    TRANSFER_HUMAN = "transfer_human"


class Address(BaseModel):
    province: str = ""
    city: str = ""
    county: str = ""
    town: str = ""
    detail: str = ""


class UserInfo(BaseModel):
    name: str = ""
    number: str = ""
    address: Address = Field(default_factory=Address)
    purchase_channel: str = ""
    aircon_model: str = ""


class StateInfo(BaseModel):
    create_work_order: int = 0
    collect_info: str = "name"
    session_id: str = ""
    ask_count: int = 0
    work_order_reason: str = ""


class DiagnosisInfo(BaseModel):
    is_cleaned: int = 0
    is_set_cool_mode: int = 0
    are_windows_closed: int = 0


class Counters(BaseModel):
    same_reply_streak: int = 0
    stage_unclear_streak: int = 0
    address_deny_streak: int = 0
    model_unclear_streak: int = 0


class Message(BaseModel):
    role: str
    content: str


class Session(BaseModel):
    session_id: str
    phone_number: str = ""
    stage: str = "fault.triage"
    history: list[Message] = Field(default_factory=list)
    user_info: UserInfo = Field(default_factory=UserInfo)
    state_info: StateInfo = Field(default_factory=StateInfo)
    fault_diagnosis_info: DiagnosisInfo = Field(default_factory=DiagnosisInfo)
    counters: Counters = Field(default_factory=Counters)


class TurnAnalysis(BaseModel):
    intent: Intent = Intent.UNCLEAR
    fault_type: FaultType = FaultType.UNCLEAR
    name: str = ""
    phone: str = ""
    address: Address = Field(default_factory=Address)
    purchase_channel: str = ""
    aircon_model: str = ""


class ChatRequest(BaseModel):
    session_id: str | None = None
    text: str = Field(min_length=1)
    phone_number: str | None = None


class Collected(BaseModel):
    name: str = ""
    number: str = ""
    address: Address = Field(default_factory=Address)
    address_text: str = ""
    purchase_channel: str = ""
    aircon_model: str = ""


class WorkOrder(BaseModel):
    created: bool = False
    reason: str = ""


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    stage: str
    action: Action
    collected: Collected
    diagnosis: DiagnosisInfo
    work_order: WorkOrder
