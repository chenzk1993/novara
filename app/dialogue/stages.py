from __future__ import annotations

FAULT_TRIAGE = "fault.triage"
FAULT_ASK_FILTER = "fault.ask_filter"
FAULT_ASK_COOL = "fault.ask_cool"
FAULT_ASK_WINDOWS = "fault.ask_windows"
FAULT_SUGGEST_FILTER = "fault.suggest_filter"
FAULT_SUGGEST_COOL = "fault.suggest_cool"
FAULT_SUGGEST_WINDOWS = "fault.suggest_windows"
FAULT_DONE = "fault.done"

COLLECT_NAME = "collect.name"
COLLECT_NUMBER_CONFIRM = "collect.number_confirm"
COLLECT_NUMBER_INPUT = "collect.number_input"
COLLECT_ADDRESS = "collect.address"
COLLECT_ADDRESS_CONFIRM = "collect.address_confirm"
COLLECT_PURCHASE_CHANNEL = "collect.purchase_channel"
COLLECT_AIRCON_MODEL = "collect.aircon_model"
COLLECT_DONE = "collect.done"
COLLECT_TRANSFERRED = "collect.transferred"

_COLLECT_INFO = {
    COLLECT_NAME: "name",
    COLLECT_NUMBER_CONFIRM: "number",
    COLLECT_NUMBER_INPUT: "number",
    COLLECT_ADDRESS: "address",
    COLLECT_ADDRESS_CONFIRM: "address",
    COLLECT_PURCHASE_CHANNEL: "purchase_channel",
    COLLECT_AIRCON_MODEL: "aircon_model",
    COLLECT_DONE: "done",
    COLLECT_TRANSFERRED: "transfer_human",
}


def is_fault(stage: str) -> bool:
    return stage.startswith("fault.")


def is_collect(stage: str) -> bool:
    return stage.startswith("collect.")


def collect_info_for(stage: str, default: str = "name") -> str:
    return _COLLECT_INFO.get(stage, default)
