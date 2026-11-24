from __future__ import annotations

import logging
from typing import Any

from app.dialogue import stages
from app.schemas import Address, FaultType, Intent, Message, TurnAnalysis

ALLOWED_MODELS = {"挂机", "柜机", "中央空调", "空气源热泵"}

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是奥克斯空调客服对话的回合分析器。只输出一个 JSON 对象，不要输出解释、markdown、代码块。

任务：结合当前阶段、当前客服问题、最近对话和用户当前输入，判断用户意图，并抽取当前阶段需要的字段。

intent 取值：
- affirm：用户确认已经做了当前操作（如“洗过、调到制冷了、关了、是的、试了没用、弄过了”）。带“但没用/没效果/还是不行”仍然是 affirm。
- deny：用户明确没做当前操作（如“没洗过、没有、还没关、没操作、没调”）。
- unclear：答非所问、无法判断、或只有噪声。
- report：用户要求报修、转人工、找师傅。
- emotional：用户明显不满、急躁、抱怨。
- accept：用户接受建议，愿意自行尝试。
- reject：用户拒绝自行尝试。
ASR 容错：忽略“啊、阿、呀、吧、呢、嘛、喂”等语气词；同音错字按上下文还原；识别碎片不要当作否定。

fault_type 取值（仅 fault.triage 阶段填写）：
- cooling_poor：制冷效果差、不凉、不够冷、不制冷。
- other：不开机、漏水、噪音、异味、跳闸等非制冷效果问题。
- unclear：无法判断。

字段抽取（只填当前阶段需要的字段，其余必须为空字符串或空对象）：
- name：用户姓名或姓氏。只回答单个姓氏（张、吴、李、陈）也要识别。
- phone：用户说出的手机号原文，保留用户说法。
- address：对象，字段 province/city/county/town/detail；只填用户明确说出的层级，不要编造。
- purchase_channel：购买渠道原文，如京东、淘宝、拼多多、抖音、苏宁、奥克斯线下门店。
- aircon_model：必须是【挂机、柜机、中央空调、空气源热泵】之一；其他说法一律空字符串。

输出 JSON 结构：
{"intent":"", "fault_type":"", "name":"", "phone":"", "address":{"province":"","city":"","county":"","town":"","detail":""}, "purchase_channel":"", "aircon_model":""}
"""


def _as_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _as_intent(value: Any) -> Intent:
    try:
        return Intent(_as_str(value))
    except ValueError:
        return Intent.UNCLEAR


def _as_fault_type(value: Any) -> FaultType:
    try:
        return FaultType(_as_str(value))
    except ValueError:
        return FaultType.UNCLEAR


def _as_address(value: Any) -> Address:
    if not isinstance(value, dict):
        return Address()
    return Address(
        province=_as_str(value.get("province")),
        city=_as_str(value.get("city")),
        county=_as_str(value.get("county")),
        town=_as_str(value.get("town")),
        detail=_as_str(value.get("detail")),
    )


def _sanitize(stage: str, raw: dict[str, Any]) -> TurnAnalysis:
    analysis = TurnAnalysis(intent=_as_intent(raw.get("intent")))
    if stage == stages.FAULT_TRIAGE:
        analysis.fault_type = _as_fault_type(raw.get("fault_type"))
    elif stage == stages.COLLECT_NAME:
        analysis.name = _as_str(raw.get("name"))
    elif stage in (stages.COLLECT_NUMBER_CONFIRM, stages.COLLECT_NUMBER_INPUT):
        analysis.phone = _as_str(raw.get("phone"))
    elif stage in (stages.COLLECT_ADDRESS, stages.COLLECT_ADDRESS_CONFIRM):
        analysis.address = _as_address(raw.get("address"))
    elif stage == stages.COLLECT_PURCHASE_CHANNEL:
        analysis.purchase_channel = _as_str(raw.get("purchase_channel"))
    elif stage == stages.COLLECT_AIRCON_MODEL:
        model = _as_str(raw.get("aircon_model"))
        analysis.aircon_model = model if model in ALLOWED_MODELS else ""
    return analysis


class NLU:
    def __init__(self, llm):
        self._llm = llm

    def analyze(
        self,
        stage: str,
        question: str,
        user_text: str,
        history: list[Message],
        raise_on_error: bool = False,
    ) -> TurnAnalysis:
        history_text = "\n".join(
            f"{message.role}: {message.content}" for message in history[-6:]
        )
        user_prompt = (
            f"当前阶段：{stage}\n"
            f"当前客服问题：{question}\n"
            f"最近对话：\n{history_text}\n"
            f"用户当前输入：{user_text}"
        )
        try:
            raw = self._llm.complete_json(SYSTEM_PROMPT, user_prompt)
        except Exception:
            if raise_on_error:
                raise
            logger.warning("NLU analyze failed; returning empty analysis", exc_info=True)
            return TurnAnalysis()
        if not isinstance(raw, dict):
            return TurnAnalysis()
        return _sanitize(stage, raw)
