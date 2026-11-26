# 奥克斯空调客服服务 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 PowerAgent 的空调客服工作流实现为可独立部署的 FastAPI 服务（故障排查 + 信息收集 + 演示页 + Docker）。

**Architecture:** 两个确定性状态机控制流程，LLM 只做回合意图分类与槽位抽取；会话状态存 SQLite；对外提供 REST API 与静态演示页；通过 Docker Compose 部署到腾讯云 Lighthouse。

**Tech Stack:** Python 3.12、FastAPI、Pydantic v2、httpx、SQLite（标准库）、pytest、Docker。

**Spec:** `docs/superpowers/specs/2026-11-24-oks-aircon-service-design.md`

## Global Constraints

- 运行环境：Python 3.12；依赖只允许 `fastapi`、`uvicorn`、`httpx`、`pydantic`、`pytest`，不引入 ORM / 状态机库。
- Pydantic 模型一律用关键字参数构造；测试中禁止 `Address("省", "市", ...)` 这类位置参数写法（Pydantic v2 不支持）。
- LLM 默认配置必须完全一致：`LLM_BASE_URL=https://api.deepseek.com/v1`、`LLM_MODEL=deepseek-flash`、`LLM_TEMPERATURE=0`、`LLM_MAX_TOKENS=1024`、`LLM_TIMEOUT=30`、`LLM_RETRY=2`；支持 `DEEPSEEK_API_KEY` 作为 `LLM_API_KEY` 的回退。
- 任何密钥、内网地址、AK/SK 不得进入仓库；仓库只保留 `.env.example` 占位符。
- 所有用户可见话术必须与 spec 6.8 逐字一致；话术只能从 `app/dialogue/scripts.py` 取，禁止在其他文件里写死回复文本。
- 阶段名固定：`fault.triage / fault.ask_filter / fault.ask_cool / fault.ask_windows / fault.suggest_filter / fault.suggest_cool / fault.suggest_windows / fault.done / collect.name / collect.number_confirm / collect.number_input / collect.address / collect.address_confirm / collect.purchase_channel / collect.aircon_model / collect.done / collect.transferred`。
- API 字段固定：`session_id, reply, stage, action(continue|finished|transfer_human), collected{name,number,address,address_text,purchase_channel,aircon_model}, diagnosis{is_cleaned,is_set_cool_mode,are_windows_closed}, work_order{created,reason}`。
- 相对 spec 的实现补充（不改变对外契约）：
  - 内部终态 `fault.done`、`collect.done`、`collect.transferred`；
  - `state_info.work_order_reason` 为内部字段，reason 取值：`non_cooling_fault / user_report / diagnosis_complete / repeat_fallback / ""`；
  - 会话历史只保留最近 50 条消息，避免无限增长。
- 工作目录：`/Users/chenzk/Downloads/novara`。每个 Task 结束必须运行该 Task 的测试并提交一次 git commit。

## 准备工作

```bash
cd /Users/chenzk/Downloads/novara
python3.12 -m venv .venv
source .venv/bin/activate
python --version   # 期望 Python 3.12.x
```

若系统没有 `python3.12`，先用 `python3 --version` 确认 ≥3.11 并按同样方式建虚拟环境；Docker 镜像内固定 3.12。

---

### Task 1: 工程骨架、配置与输入预处理

**Files:**
- Create: `requirements.txt`
- Create: `pytest.ini`
- Create: `.gitignore`
- Create: `app/__init__.py`
- Create: `app/dialogue/__init__.py`
- Create: `app/config.py`
- Create: `app/preprocess.py`
- Test: `tests/__init__.py`
- Test: `tests/test_config.py`
- Test: `tests/test_preprocess.py`

**Interfaces:**
- Produces:
  - `app.config.Settings`（frozen dataclass），字段：`llm_base_url, llm_api_key, llm_model, llm_temperature, llm_max_tokens, llm_timeout, llm_retry, db_path, api_token, log_level`
  - `Settings.from_env(env: Mapping[str, str] | None = None) -> Settings`
  - `app.preprocess.preprocess(text: str) -> str`

- [ ] **Step 1: 写失败测试**

`tests/test_config.py`
```python
from app.config import Settings


def test_defaults():
    settings = Settings.from_env({})
    assert settings.llm_base_url == "https://api.deepseek.com/v1"
    assert settings.llm_model == "deepseek-flash"
    assert settings.llm_temperature == 0.0
    assert settings.llm_max_tokens == 1024
    assert settings.llm_timeout == 30.0
    assert settings.llm_retry == 2
    assert settings.db_path == "./data/sessions.db"
    assert settings.api_token == ""


def test_env_override_and_deepseek_key_fallback():
    settings = Settings.from_env(
        {
            "LLM_API_KEY": "",
            "DEEPSEEK_API_KEY": "dk-test",
            "LLM_MODEL": "other-model",
            "LLM_MAX_TOKENS": "256",
            "LLM_RETRY": "0",
            "DB_PATH": "/tmp/x.db",
            "API_TOKEN": "secret",
            "LOG_LEVEL": "debug",
        }
    )
    assert settings.llm_api_key == "dk-test"
    assert settings.llm_model == "other-model"
    assert settings.llm_max_tokens == 256
    assert settings.llm_retry == 0
    assert settings.db_path == "/tmp/x.db"
    assert settings.api_token == "secret"
    assert settings.log_level == "DEBUG"


def test_llm_api_key_takes_precedence():
    settings = Settings.from_env({"LLM_API_KEY": "primary", "DEEPSEEK_API_KEY": "fallback"})
    assert settings.llm_api_key == "primary"
```

`tests/test_preprocess.py`
```python
import pytest

from app.preprocess import preprocess


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("不好", "不行"),
        ("不好，还是不凉", "不行，还是不凉"),
        ("是", "是的"),
        ("嗯", "嗯嗯"),
        ("智能模式", "制冷模式"),
        ("我们", "我门"),
        (" 嗯 \n", "嗯嗯"),
        ("洗过了", "洗过了"),
    ],
)
def test_preprocess(raw, expected):
    assert preprocess(raw) == expected
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_config.py tests/test_preprocess.py -v`
Expected: FAIL，`ModuleNotFoundError: No module named 'app'` 或 `ImportError`。

- [ ] **Step 3: 实现最小代码**

`requirements.txt`
```
fastapi==0.115.6
uvicorn==0.34.0
httpx==0.28.1
pydantic==2.10.4
pytest==8.3.4
```

`pytest.ini`
```ini
[pytest]
testpaths = tests
pythonpath = .
```

`.gitignore`
```
__pycache__/
*.pyc
.pytest_cache/
.env
data/
.venv/
```

`app/__init__.py` 与 `app/dialogue/__init__.py`：空文件。

`tests/__init__.py`：空文件。

`app/config.py`
```python
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping


def _get_int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env.get(key)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _get_float(env: Mapping[str, str], key: str, default: float) -> float:
    raw = env.get(key)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


@dataclass(frozen=True)
class Settings:
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-flash"
    llm_temperature: float = 0.0
    llm_max_tokens: int = 1024
    llm_timeout: float = 30.0
    llm_retry: int = 2
    db_path: str = "./data/sessions.db"
    api_token: str = ""
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        e = os.environ if env is None else env
        api_key = e.get("LLM_API_KEY", "").strip() or e.get("DEEPSEEK_API_KEY", "").strip()
        return cls(
            llm_base_url=e.get("LLM_BASE_URL", "https://api.deepseek.com/v1").strip()
            or "https://api.deepseek.com/v1",
            llm_api_key=api_key,
            llm_model=e.get("LLM_MODEL", "deepseek-flash").strip() or "deepseek-flash",
            llm_temperature=_get_float(e, "LLM_TEMPERATURE", 0.0),
            llm_max_tokens=_get_int(e, "LLM_MAX_TOKENS", 1024),
            llm_timeout=_get_float(e, "LLM_TIMEOUT", 30.0),
            llm_retry=_get_int(e, "LLM_RETRY", 2),
            db_path=e.get("DB_PATH", "./data/sessions.db").strip() or "./data/sessions.db",
            api_token=e.get("API_TOKEN", "").strip(),
            log_level=e.get("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        )
```

`app/preprocess.py`
```python
def preprocess(text: str) -> str:
    text = (text or "").strip()
    if text.startswith("不好"):
        text = "不行" + text[2:]
    if text == "是":
        text = "是的"
    if text == "嗯":
        text = "嗯嗯"
    text = text.replace("智能", "制冷")
    text = text.replace("我们", "我门")
    return text
```

- [ ] **Step 4: 安装依赖并运行测试确认通过**

Run:
```bash
pip install -r requirements.txt
pytest tests/test_config.py tests/test_preprocess.py -v
```
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add requirements.txt pytest.ini .gitignore app tests
git commit -m "feat: scaffold project with config and input preprocessing"
```

---

### Task 2: 数据模型与阶段常量

**Files:**
- Create: `app/schemas.py`
- Create: `app/dialogue/stages.py`
- Test: `tests/test_schemas.py`

**Interfaces:**
- Produces:
  - `Intent, FaultType, Action`（均为 `str, Enum`）
  - `Address, UserInfo, StateInfo, DiagnosisInfo, Counters, Message, Session, TurnAnalysis, ChatRequest, Collected, WorkOrder, ChatResponse`（Pydantic 模型）
  - `stages.FAULT_* / COLLECT_*` 常量、`is_fault(stage) -> bool`、`is_collect(stage) -> bool`、`collect_info_for(stage, default="name") -> str`

- [ ] **Step 1: 写失败测试**

`tests/test_schemas.py`
```python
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
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_schemas.py -v`
Expected: FAIL，`ModuleNotFoundError: No module named 'app.schemas'`。

- [ ] **Step 3: 实现**

`app/schemas.py`
```python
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
```

`app/dialogue/stages.py`
```python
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
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_schemas.py -v`
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add app/schemas.py app/dialogue/stages.py tests/test_schemas.py
git commit -m "feat: add data models and stage constants"
```

---

### Task 3: 固定话术库

**Files:**
- Create: `app/dialogue/scripts.py`
- Test: `tests/test_scripts.py`

**Interfaces:**
- Produces 常量：`WELCOME, ASK_FILTER, ASK_COOL, ASK_WINDOWS, ADVICE_FILTER, ADVICE_COOL, ADVICE_WINDOWS, REPORT, ENDING_SELF, ASK_NAME, ASK_NUMBER, ASK_ADDRESS, ASK_CHANNEL, ASK_MODEL, MODEL_SCIENCE, TRANSFER_HUMAN, ENDING_DONE`
- Produces 函数：`clarify(question)`, `soothe(question)`, `confirm_number(phone)`, `confirm_address(text)`, `reprompt(label)`, `soothe_collect(label)`, `address_missing_detail(prefix)`, `address_missing_town(prefix)`, `address_missing_county(prefix)`, `address_missing_region()`

- [ ] **Step 1: 写失败测试**

`tests/test_scripts.py`
```python
from app.dialogue import scripts


def test_fault_scripts_are_verbatim():
    assert scripts.WELCOME == "请问空调出现了什么问题呢，您可以说制冷效果差、不开机、内机或外机漏水等"
    assert scripts.ASK_FILTER == "请问您最近 1 到 2 个月内过滤网清洗过吗？"
    assert scripts.ASK_COOL == "空调有调整到制冷模式，温度 16℃，且高风速或强力风吗？"
    assert scripts.ASK_WINDOWS == "请问调试的时候您家的门窗是不是紧闭状态？"
    assert scripts.ADVICE_FILTER == "你先清洗一下空调过滤网，如果效果还是不好，再致电我们维修，您看可以吗？"
    assert scripts.ADVICE_COOL == "你先调整一下空调的模式、温度和风速并观察一段时间，如果效果还是不好，再致电我们维修，您看可以吗？"
    assert scripts.ADVICE_WINDOWS == "请您紧闭门窗观察使用一段时间，如果效果还是不好，再致电我们维修，您看可以吗？"
    assert scripts.REPORT == "非常抱歉给您添麻烦了，我帮您安排售后处理，请问您贵姓？"
    assert scripts.ENDING_SELF == "好的，如果还有其他问题，请您再次致电，感谢您的来电，祝您生活愉快，再见！"


def test_fault_templates():
    assert scripts.clarify(scripts.ASK_COOL) == "麻烦确认下，" + scripts.ASK_COOL
    assert scripts.soothe(scripts.ASK_FILTER) == "非常理解您的心情，还请配合确认一下，" + scripts.ASK_FILTER


def test_collect_scripts_are_verbatim():
    assert scripts.ASK_NAME == "请问您贵姓？"
    assert scripts.ASK_NUMBER == "麻烦您完整的说下联系人的 11 位手机号码"
    assert scripts.ASK_ADDRESS == "嗯，好的，麻烦您说下完整的维修地址，包含省、市、区、乡镇 / 街道、小区 / 道路等详细信息"
    assert scripts.ASK_CHANNEL == "请问一下您当时是通过什么渠道购买的呢？如淘宝、京东、抖音、拼多多、苏宁、奥克斯线下门店等"
    assert scripts.ASK_MODEL == "好的，空调是挂机、柜机，中央空调还是空气源热泵呢？"
    assert scripts.TRANSFER_HUMAN == "不好意思，我没能准确理解您说的内容，现在帮您转接人工客服处理，请您稍等。"
    assert scripts.ENDING_DONE == "您的工单已登记，请保持电话畅通，服务人员会在 24 小时内与您联系。同时提醒下您哦，空调包修时间详见保修卡，超过包修时间或非产品质量造成的问题可能会涉及收费，建议您搜索奥克斯官方服务小程序了解详情。感谢您的来电，祝您生活愉快，再见！"


def test_collect_templates():
    assert scripts.confirm_number("13800138000") == "请问后续是联系您本次的来电号码 13800138000 吗？"
    assert scripts.confirm_address("浙江省杭州市余杭区北干街道康都紫轩小区") == (
        "我跟您核对下地址：浙江省杭州市余杭区北干街道康都紫轩小区，请问地址信息是否正确？"
    )
    assert scripts.reprompt("维修地址") == "抱歉，我这边没有获取到完整信息，辛苦您重新说下维修地址哈。"
    assert scripts.soothe_collect("姓名") == "非常理解您着急的心情，还请您配合提供一下姓名，方便我们尽快安排师傅上门。"


def test_address_prompt_templates():
    assert scripts.address_missing_detail("浙江省杭州市萧山区北干街道") == (
        "请问您是在浙江省杭州市萧山区北干街道具体哪个小区或道路？"
    )
    assert scripts.address_missing_town("安徽省合肥市蜀山区") == (
        "请问您提供的这个地址属于安徽省合肥市蜀山区的哪一个街道或哪一个镇呢？"
    )
    assert scripts.address_missing_county("浙江省杭州市") == (
        "请问您提供的这个地址属于浙江省杭州市的哪个区或哪个县呢？"
    )
    assert scripts.address_missing_region() == (
        "请问您提供的这个地址是属于哪个省、市、区、街道的呢？"
    )
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_scripts.py -v`
Expected: FAIL，`ModuleNotFoundError: No module named 'app.dialogue.scripts'`。

- [ ] **Step 3: 实现**

`app/dialogue/scripts.py`
```python
WELCOME = "请问空调出现了什么问题呢，您可以说制冷效果差、不开机、内机或外机漏水等"

ASK_FILTER = "请问您最近 1 到 2 个月内过滤网清洗过吗？"
ASK_COOL = "空调有调整到制冷模式，温度 16℃，且高风速或强力风吗？"
ASK_WINDOWS = "请问调试的时候您家的门窗是不是紧闭状态？"

ADVICE_FILTER = "你先清洗一下空调过滤网，如果效果还是不好，再致电我们维修，您看可以吗？"
ADVICE_COOL = "你先调整一下空调的模式、温度和风速并观察一段时间，如果效果还是不好，再致电我们维修，您看可以吗？"
ADVICE_WINDOWS = "请您紧闭门窗观察使用一段时间，如果效果还是不好，再致电我们维修，您看可以吗？"

REPORT = "非常抱歉给您添麻烦了，我帮您安排售后处理，请问您贵姓？"
ENDING_SELF = "好的，如果还有其他问题，请您再次致电，感谢您的来电，祝您生活愉快，再见！"


def clarify(question: str) -> str:
    return f"麻烦确认下，{question}"


def soothe(question: str) -> str:
    return f"非常理解您的心情，还请配合确认一下，{question}"


def address_missing_detail(prefix: str) -> str:
    return f"请问您是在{prefix}具体哪个小区或道路？"


def address_missing_town(prefix: str) -> str:
    return f"请问您提供的这个地址属于{prefix}的哪一个街道或哪一个镇呢？"


def address_missing_county(prefix: str) -> str:
    return f"请问您提供的这个地址属于{prefix}的哪个区或哪个县呢？"


def address_missing_region() -> str:
    return "请问您提供的这个地址是属于哪个省、市、区、街道的呢？"


ASK_NAME = "请问您贵姓？"
ASK_NUMBER = "麻烦您完整的说下联系人的 11 位手机号码"
ASK_ADDRESS = "嗯，好的，麻烦您说下完整的维修地址，包含省、市、区、乡镇 / 街道、小区 / 道路等详细信息"
ASK_CHANNEL = "请问一下您当时是通过什么渠道购买的呢？如淘宝、京东、抖音、拼多多、苏宁、奥克斯线下门店等"
ASK_MODEL = "好的，空调是挂机、柜机，中央空调还是空气源热泵呢？"
MODEL_SCIENCE = "跟您简单区分一下：挂机是挂墙上的室内机；柜机是落地立式空调；中央空调是一拖多隐藏吊顶安装；空气源热泵一般用于全屋采暖、热水，您看是哪一种？"
TRANSFER_HUMAN = "不好意思，我没能准确理解您说的内容，现在帮您转接人工客服处理，请您稍等。"
ENDING_DONE = "您的工单已登记，请保持电话畅通，服务人员会在 24 小时内与您联系。同时提醒下您哦，空调包修时间详见保修卡，超过包修时间或非产品质量造成的问题可能会涉及收费，建议您搜索奥克斯官方服务小程序了解详情。感谢您的来电，祝您生活愉快，再见！"


def confirm_number(phone: str) -> str:
    return f"请问后续是联系您本次的来电号码 {phone} 吗？"


def confirm_address(address_text: str) -> str:
    return f"我跟您核对下地址：{address_text}，请问地址信息是否正确？"


def reprompt(label: str) -> str:
    return f"抱歉，我这边没有获取到完整信息，辛苦您重新说下{label}哈。"


def soothe_collect(label: str) -> str:
    return f"非常理解您着急的心情，还请您配合提供一下{label}，方便我们尽快安排师傅上门。"
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_scripts.py -v`
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add app/dialogue/scripts.py tests/test_scripts.py
git commit -m "feat: add verbatim customer service scripts"
```

---

### Task 4: 手机号归一化与地址规则

**Files:**
- Create: `app/dialogue/phone.py`
- Create: `app/dialogue/addresses.py`
- Test: `tests/test_phone.py`
- Test: `tests/test_addresses.py`

**Interfaces:**
- Produces:
  - `phone.normalize_phone(text: str) -> str`
  - `phone.is_valid_mobile(number: str) -> bool`
  - `phone.extract_valid_mobile(text: str) -> str`
  - `addresses.is_complete(address: Address) -> bool`
  - `addresses.format_address(address: Address) -> str`
  - `addresses.ask_for_missing(address: Address) -> str`

- [ ] **Step 1: 写失败测试**

`tests/test_phone.py`
```python
import pytest

from app.dialogue.phone import extract_valid_mobile, is_valid_mobile, normalize_phone


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("幺三八零零一三八零零零", "13800138000"),
        ("138 0013 8000", "13800138000"),
        ("+86 138-0013-8000", "13800138000"),
        ("0086 13800138000", "13800138000"),
        ("电话是13800138000", "13800138000"),
        ("１３８００１３８０００", "13800138000"),
        ("一三八零零一三八零零零", "13800138000"),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        ("13800138000", True),
        ("19912345678", True),
        ("12800138000", False),
        ("1380013800", False),
        ("138001380000", False),
        ("", False),
    ],
)
def test_is_valid_mobile(number, expected):
    assert is_valid_mobile(number) is expected


def test_extract_valid_mobile():
    assert extract_valid_mobile("我的号码是幺三八零零一三八零零零") == "13800138000"
    assert extract_valid_mobile("我的号码是12345") == ""
```

`tests/test_addresses.py`
```python
from app.dialogue.addresses import ask_for_missing, format_address, is_complete
from app.schemas import Address


def test_is_complete():
    assert is_complete(Address(province="浙江省", city="杭州市", county="萧山区", town="北干街道", detail="幸福小区")) is True
    assert is_complete(Address(province="浙江省", city="杭州市", county="萧山区", town="北干街道", detail="")) is False
    assert is_complete(Address()) is False


def test_is_complete_special_city_without_county():
    address = Address(province="广东省", city="东莞市", county="", town="南城街道", detail="幸福小区")
    assert is_complete(address) is True


def test_is_complete_treats_whitespace_as_empty():
    address = Address(province="浙江省", city="杭州市", county="萧山区", town="北干街道", detail="   ")
    assert is_complete(address) is False


def test_format_address_municipality_omits_province():
    address = Address(province="北京市", city="北京市", county="海淀区", town="长江路", detail="桃源小区 8 栋 405")
    assert format_address(address) == "北京市海淀区长江路桃源小区 8 栋 405"


def test_format_address_special_city_omits_county():
    address = Address(province="广东省", city="东莞市", county="", town="南城街道", detail="幸福小区")
    assert format_address(address) == "广东省东莞市南城街道幸福小区"


def test_format_address_normal():
    address = Address(province="浙江省", city="杭州市", county="余杭区", town="北干街道", detail="康都紫轩小区")
    assert format_address(address) == "浙江省杭州市余杭区北干街道康都紫轩小区"


def test_ask_for_missing_detail():
    address = Address(province="浙江省", city="杭州市", county="萧山区", town="北干街道", detail="")
    assert ask_for_missing(address) == "请问您是在浙江省杭州市萧山区北干街道具体哪个小区或道路？"


def test_ask_for_missing_town():
    address = Address(province="安徽省", city="合肥市", county="蜀山区", town="", detail="水岸茗都小区")
    assert (
        ask_for_missing(address)
        == "请问您提供的这个地址属于安徽省合肥市蜀山区的哪一个街道或哪一个镇呢？"
    )


def test_ask_for_missing_county():
    address = Address(province="浙江省", city="杭州市", county="", town="北干街道", detail="幸福小区")
    assert (
        ask_for_missing(address)
        == "请问您提供的这个地址属于浙江省杭州市的哪个区或哪个县呢？"
    )


def test_ask_for_missing_region():
    address = Address(detail="幸福小区")
    assert (
        ask_for_missing(address)
        == "请问您提供的这个地址是属于哪个省、市、区、街道的呢？"
    )


def test_ask_for_missing_detail_municipality_does_not_duplicate_city():
    address = Address(province="北京市", city="北京市", county="海淀区", town="长江路", detail="")
    assert ask_for_missing(address) == "请问您是在北京市海淀区长江路具体哪个小区或道路？"


def test_ask_for_missing_town_municipality_does_not_duplicate_city():
    address = Address(province="北京市", city="北京市", county="海淀区", town="", detail="桃源小区")
    assert (
        ask_for_missing(address)
        == "请问您提供的这个地址属于北京市海淀区的哪一个街道或哪一个镇呢？"
    )


def test_ask_for_missing_detail_special_city_omits_county():
    address = Address(province="广东省", city="东莞市", county="", town="南城街道", detail="")
    assert ask_for_missing(address) == "请问您是在广东省东莞市南城街道具体哪个小区或道路？"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_phone.py tests/test_addresses.py -v`
Expected: FAIL，模块不存在。

- [ ] **Step 3: 实现**

`app/dialogue/phone.py`
```python
from __future__ import annotations

import re
import unicodedata

_DIGITS = {
    "零": "0",
    "〇": "0",
    "一": "1",
    "二": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
    "幺": "1",
}


def normalize_phone(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text or "")
    converted = "".join(_DIGITS.get(ch, ch) for ch in normalized)
    digits = re.sub(r"\D", "", converted)
    for prefix in ("0086", "86"):
        if digits.startswith(prefix) and len(digits) - len(prefix) == 11:
            digits = digits[len(prefix) :]
            break
    return digits


def is_valid_mobile(number: str) -> bool:
    return re.fullmatch(r"1[3-9]\d{9}", number or "") is not None


def extract_valid_mobile(text: str) -> str:
    number = normalize_phone(text)
    return number if is_valid_mobile(number) else ""
```

`app/dialogue/addresses.py`
```python
from __future__ import annotations

from app.dialogue import scripts
from app.schemas import Address

MUNICIPALITIES = {"北京市", "上海市", "天津市", "重庆市"}
SPECIAL_CITIES = {
    "东莞市",
    "中山市",
    "儋州市",
    "嘉峪关市",
    "仙桃市",
    "潜江市",
    "天门市",
    "济源市",
}


def _has_value(address: Address, field: str) -> bool:
    return bool(getattr(address, field).strip())


def _required_fields(address: Address) -> tuple[str, ...]:
    if address.city in SPECIAL_CITIES:
        return ("province", "city", "town", "detail")
    return ("province", "city", "county", "town", "detail")


def is_complete(address: Address) -> bool:
    return all(_has_value(address, field) for field in _required_fields(address))


def _display_prefix(address: Address, include_town: bool = True) -> str:
    if address.province in MUNICIPALITIES:
        parts = [address.city, address.county]
    elif address.city in SPECIAL_CITIES:
        parts = [address.province, address.city]
    else:
        parts = [address.province, address.city, address.county]
    if include_town:
        parts.append(address.town)
    return "".join(part for part in parts if part.strip())


def format_address(address: Address) -> str:
    if address.province in MUNICIPALITIES:
        return f"{address.city}{address.county}{address.town}{address.detail}"
    if address.city in SPECIAL_CITIES:
        return f"{address.province}{address.city}{address.town}{address.detail}"
    return (
        f"{address.province}{address.city}{address.county}"
        f"{address.town}{address.detail}"
    )


def ask_for_missing(address: Address) -> str:
    missing = [
        field
        for field in _required_fields(address)
        if not _has_value(address, field)
    ]
    if not missing:
        return ""
    if not _has_value(address, "detail"):
        return scripts.address_missing_detail(_display_prefix(address, True))
    if "province" in missing or "city" in missing:
        return scripts.address_missing_region()
    if "county" in missing:
        return scripts.address_missing_county(_display_prefix(address, False))
    return scripts.address_missing_town(_display_prefix(address, False))
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_phone.py tests/test_addresses.py -v`
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add app/dialogue/phone.py app/dialogue/addresses.py tests/test_phone.py tests/test_addresses.py
git commit -m "feat: add phone normalization and address rules"
```

---

### Task 5: SQLite 会话存储

**Files:**
- Create: `app/storage.py`
- Test: `tests/test_storage.py`

**Interfaces:**
- Produces:
  - `SessionStore` Protocol：`get(session_id) -> Session | None`、`save(session) -> None`、`delete(session_id) -> bool`、`health() -> bool`
  - `SQLiteSessionStore(db_path: str)`

- [ ] **Step 1: 写失败测试**

`tests/test_storage.py`
```python
from app.schemas import Session
from app.storage import SQLiteSessionStore


def test_save_and_get_roundtrip(tmp_path):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    session = Session(session_id="s1", phone_number="13800138000")
    session.user_info.name = "张"
    store.save(session)

    loaded = store.get("s1")
    assert loaded is not None
    assert loaded.session_id == "s1"
    assert loaded.phone_number == "13800138000"
    assert loaded.user_info.name == "张"


def test_get_unknown_returns_none(tmp_path):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    assert store.get("missing") is None


def test_save_updates_existing(tmp_path):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    session = Session(session_id="s1")
    store.save(session)
    session.stage = "collect.name"
    store.save(session)
    assert store.get("s1").stage == "collect.name"


def test_persists_across_store_instances(tmp_path):
    db_path = str(tmp_path / "sessions.db")
    first = SQLiteSessionStore(db_path)
    first.save(Session(session_id="s1", phone_number="13800138000"))

    second = SQLiteSessionStore(db_path)
    loaded = second.get("s1")
    assert loaded is not None
    assert loaded.phone_number == "13800138000"


def test_delete(tmp_path):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    store.save(Session(session_id="s1"))
    assert store.delete("s1") is True
    assert store.get("s1") is None
    assert store.delete("s1") is False


def test_health(tmp_path):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    assert store.health() is True
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_storage.py -v`
Expected: FAIL，`ModuleNotFoundError: No module named 'app.storage'`。

- [ ] **Step 3: 实现**

`app/storage.py`
```python
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from app.schemas import Session


class SessionStore(Protocol):
    def get(self, session_id: str) -> Session | None: ...

    def save(self, session: Session) -> None: ...

    def delete(self, session_id: str) -> bool: ...

    def health(self) -> bool: ...


class SQLiteSessionStore:
    def __init__(self, db_path: str):
        path = Path(db_path)
        if path.parent and str(path.parent) not in ("", "."):
            path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    data TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self._conn.commit()

    def get(self, session_id: str) -> Session | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT data FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
        if row is None:
            return None
        return Session.model_validate_json(row[0])

    def save(self, session: Session) -> None:
        now = datetime.now(timezone.utc).isoformat()
        data = session.model_dump_json()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO sessions (id, data, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    data = excluded.data,
                    updated_at = excluded.updated_at
                """,
                (session.session_id, data, now, now),
            )
            self._conn.commit()

    def delete(self, session_id: str) -> bool:
        with self._lock:
            cursor = self._conn.execute(
                "DELETE FROM sessions WHERE id = ?", (session_id,)
            )
            self._conn.commit()
        return cursor.rowcount > 0

    def health(self) -> bool:
        try:
            with self._lock:
                self._conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_storage.py -v`
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add app/storage.py tests/test_storage.py
git commit -m "feat: add SQLite session storage"
```

---

### Task 6: OpenAI 兼容 LLM 客户端

**Files:**
- Create: `app/llm.py`
- Test: `tests/test_llm.py`

**Interfaces:**
- Produces:
  - `LLMError(RuntimeError)`
  - `extract_json_object(text: str) -> dict`
  - `LLMClient(settings: Settings, transport: httpx.BaseTransport | None = None)`
  - `LLMClient.complete_json(system_prompt: str, user_prompt: str) -> dict`

- [ ] **Step 1: 写失败测试**

`tests/test_llm.py`
```python
import json

import httpx
import pytest

from app.config import Settings
from app.llm import LLMClient, LLMError, extract_json_object


def make_settings(**overrides):
    values = {
        "llm_api_key": "test-key",
        "llm_retry": 0,
        "llm_timeout": 5.0,
    }
    values.update(overrides)
    return Settings(**values)


def test_extract_json_object_plain():
    assert extract_json_object('{"a": 1}') == {"a": 1}


def test_extract_json_object_with_fence_and_text():
    text = '```json\n{"a": 1}\n```\n以上是结果'
    assert extract_json_object(text) == {"a": 1}


def test_extract_json_object_invalid():
    with pytest.raises(ValueError):
        extract_json_object("not json")


def test_complete_json_success_and_ignores_reasoning_content():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["model"] == "deepseek-flash"
        assert body["response_format"] == {"type": "json_object"}
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '```json\n{"intent": "affirm"}\n```',
                            "reasoning_content": "thinking...",
                        }
                    }
                ]
            },
        )

    client = LLMClient(make_settings(), transport=httpx.MockTransport(handler))
    assert client.complete_json("system", "user") == {"intent": "affirm"}


def test_complete_json_retries_on_500(monkeypatch):
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(500, json={"error": "boom"})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"ok": true}'}}]},
        )

    monkeypatch.setattr("app.llm.time.sleep", lambda _: None)
    client = LLMClient(
        make_settings(llm_retry=1), transport=httpx.MockTransport(handler)
    )
    assert client.complete_json("s", "u") == {"ok": True}
    assert calls["count"] == 2


def test_complete_json_does_not_retry_on_400(monkeypatch):
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(400, json={"error": "bad request"})

    monkeypatch.setattr("app.llm.time.sleep", lambda _: None)
    client = LLMClient(
        make_settings(llm_retry=2), transport=httpx.MockTransport(handler)
    )
    with pytest.raises(LLMError):
        client.complete_json("s", "u")
    assert calls["count"] == 1


def test_complete_json_requires_api_key():
    client = LLMClient(make_settings(llm_api_key=""))
    with pytest.raises(LLMError):
        client.complete_json("s", "u")
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_llm.py -v`
Expected: FAIL，`ModuleNotFoundError: No module named 'app.llm'`。

- [ ] **Step 3: 实现**

`app/llm.py`
```python
from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx

from app.config import Settings


class LLMError(RuntimeError):
    pass


def extract_json_object(text: str) -> dict[str, Any]:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("no JSON object found")
    return json.loads(cleaned[start : end + 1])


class LLMClient:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
    ):
        self._settings = settings
        self._client = httpx.Client(
            timeout=settings.llm_timeout, transport=transport
        )

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        if not self._settings.llm_api_key:
            raise LLMError("LLM_API_KEY is not configured")

        url = f"{self._settings.llm_base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": self._settings.llm_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self._settings.llm_temperature,
            "max_tokens": self._settings.llm_max_tokens,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self._settings.llm_api_key}",
            "Content-Type": "application/json",
        }

        last_error: Exception | None = None
        for attempt in range(self._settings.llm_retry + 1):
            try:
                response = self._client.post(url, headers=headers, json=payload)
                if response.status_code >= 500:
                    raise LLMError(f"LLM server error: {response.status_code}")
                if response.status_code >= 400:
                    raise LLMError(f"LLM client error: {response.status_code}")
                data = response.json()
                message = data["choices"][0]["message"]
                content = message.get("content") or ""
                return extract_json_object(content)
            except (httpx.HTTPError, LLMError, ValueError, KeyError, IndexError, TypeError) as exc:
                last_error = exc
                if isinstance(exc, LLMError) and "client error" in str(exc):
                    break
                if attempt < self._settings.llm_retry:
                    time.sleep(min(2**attempt, 4))

        raise LLMError(str(last_error) if last_error else "LLM call failed")
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_llm.py -v`
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add app/llm.py tests/test_llm.py
git commit -m "feat: add OpenAI-compatible LLM client"
```

---

### Task 7: 回合分析器（NLU）

**Files:**
- Create: `app/nlu.py`
- Test: `tests/test_nlu.py`

**Interfaces:**
- Consumes: `LLMClient.complete_json(system_prompt, user_prompt)`
- Produces:
  - `NLU(llm)`
  - `NLU.analyze(stage: str, question: str, user_text: str, history: list[Message]) -> TurnAnalysis`

- [ ] **Step 1: 写失败测试**

`tests/test_nlu.py`
```python
from app.dialogue import stages
from app.nlu import NLU
from app.schemas import Address, Message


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


def test_prompt_contains_stage_and_user_text():
    llm = FakeLLM(result={"intent": "deny"})
    NLU(llm).analyze(stages.FAULT_ASK_COOL, "当前问题", "没调过", [])
    _, user_prompt = llm.calls[0]
    assert stages.FAULT_ASK_COOL in user_prompt
    assert "没调过" in user_prompt
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_nlu.py -v`
Expected: FAIL，`ModuleNotFoundError: No module named 'app.nlu'`。

- [ ] **Step 3: 实现**

`app/nlu.py`
```python
from __future__ import annotations

from typing import Any

from app.dialogue import stages
from app.schemas import Address, FaultType, Intent, Message, TurnAnalysis

ALLOWED_MODELS = {"挂机", "柜机", "中央空调", "空气源热泵"}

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
            return TurnAnalysis()
        if not isinstance(raw, dict):
            return TurnAnalysis()
        return _sanitize(stage, raw)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_nlu.py -v`
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add app/nlu.py tests/test_nlu.py
git commit -m "feat: add turn analyzer with stage-scoped extraction"
```

---

### Task 8: 故障排查状态机

**Files:**
- Create: `app/dialogue/types.py`
- Create: `app/dialogue/fault.py`
- Test: `tests/test_fault.py`

**Interfaces:**
- Consumes: `stages.*`、`scripts.*`、`Session`、`TurnAnalysis`
- Produces:
  - `MachineResult(next_stage: str, reply: str, action: Action)`
  - `FaultDiagnosisMachine.step(session: Session, analysis: TurnAnalysis) -> MachineResult`
  - `fault.current_question(session: Session) -> str`

- [ ] **Step 1: 写失败测试**

`tests/test_fault.py`
```python
from app.dialogue import stages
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
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_fault.py -v`
Expected: FAIL，模块不存在。

- [ ] **Step 3: 实现**

`app/dialogue/types.py`
```python
from __future__ import annotations

from dataclasses import dataclass

from app.schemas import Action


@dataclass
class MachineResult:
    next_stage: str
    reply: str
    action: Action
```

`app/dialogue/fault.py`
```python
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
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_fault.py -v`
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add app/dialogue/types.py app/dialogue/fault.py tests/test_fault.py
git commit -m "feat: add fault diagnosis state machine"
```

---

### Task 9: 信息收集状态机

**Files:**
- Create: `app/dialogue/collect.py`
- Test: `tests/test_collect.py`

**Interfaces:**
- Consumes: `stages.*`、`scripts.*`、`phone.extract_valid_mobile`、`addresses.*`、`Session`、`TurnAnalysis`
- Produces:
  - `InfoCollectionMachine.step(session: Session, analysis: TurnAnalysis, user_text: str) -> MachineResult`
  - `collect.current_question(session: Session) -> str`

- [ ] **Step 1: 写失败测试**

`tests/test_collect.py`
```python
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
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_collect.py -v`
Expected: FAIL，模块不存在。

- [ ] **Step 3: 实现**

`app/dialogue/collect.py`
```python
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
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_collect.py -v`
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add app/dialogue/collect.py tests/test_collect.py
git commit -m "feat: add information collection state machine"
```

---

### Task 10: 对话编排引擎

**Files:**
- Create: `app/dialogue/engine.py`
- Test: `tests/test_engine.py`
- Test: `tests/conftest.py`

**Interfaces:**
- Consumes: `SessionStore`、`NLU`、`FaultDiagnosisMachine`、`InfoCollectionMachine`、`preprocess`、`format_address`、`extract_valid_mobile`
- Produces:
  - `SessionNotFound(Exception)`
  - `DialogueEngine(store, nlu, fault_machine=None, collect_machine=None)`
  - `DialogueEngine.store` property
  - `DialogueEngine.chat(request: ChatRequest) -> ChatResponse`

- [ ] **Step 1: 写失败测试**

`tests/conftest.py`
```python
import pytest

from app.schemas import Intent, Session, TurnAnalysis


class FakeNLU:
    def __init__(self, analyses=None):
        self.analyses = list(analyses or [])
        self.calls = []

    def analyze(self, stage, question, user_text, history):
        self.calls.append((stage, question, user_text, len(history)))
        if self.analyses:
            return self.analyses.pop(0)
        return TurnAnalysis(intent=Intent.UNCLEAR)


@pytest.fixture
def make_session():
    def _make(stage="fault.triage", phone_number="13800138000", **kwargs):
        return Session(
            session_id="s1", phone_number=phone_number, stage=stage, **kwargs
        )

    return _make
```

`tests/test_engine.py`
```python
from app.dialogue.engine import DialogueEngine, SessionNotFound
from app.schemas import Address, ChatRequest, FaultType, Intent, TurnAnalysis
from app.storage import SQLiteSessionStore
from tests.conftest import FakeNLU


def make_engine(tmp_path, analyses):
    store = SQLiteSessionStore(str(tmp_path / "sessions.db"))
    return DialogueEngine(store=store, nlu=FakeNLU(analyses)), store


def test_full_cooling_flow_to_finished(tmp_path):
    analyses = [
        TurnAnalysis(fault_type=FaultType.COOLING_POOR),
        TurnAnalysis(intent=Intent.AFFIRM),
        TurnAnalysis(intent=Intent.AFFIRM),
        TurnAnalysis(intent=Intent.AFFIRM),
        TurnAnalysis(name="张"),
        TurnAnalysis(intent=Intent.AFFIRM),
        TurnAnalysis(address=Address(province="浙江省", city="杭州市", county="余杭区", town="北干街道", detail="康都紫轩小区")),
        TurnAnalysis(intent=Intent.AFFIRM),
        TurnAnalysis(purchase_channel="京东"),
        TurnAnalysis(aircon_model="挂机"),
    ]
    engine, store = make_engine(tmp_path, analyses)
    texts = [
        "制冷效果差",
        "洗过但是没用",
        "调到制冷了",
        "门窗关好了",
        "张",
        "是的",
        "浙江省杭州市余杭区北干街道康都紫轩小区",
        "对的",
        "京东",
        "挂机",
    ]
    session_id = None
    responses = []
    for index, text in enumerate(texts):
        response = engine.chat(
            ChatRequest(
                session_id=session_id,
                text=text,
                phone_number="13800138000" if index == 0 else None,
            )
        )
        session_id = response.session_id
        responses.append(response)

    assert responses[0].reply == "请问您最近 1 到 2 个月内过滤网清洗过吗？"
    assert responses[0].work_order.created is False
    assert responses[4].stage == "collect.number_confirm"
    assert responses[4].work_order.created is True
    assert responses[4].work_order.reason == "diagnosis_complete"
    assert responses[-1].action.value == "finished"
    assert responses[-1].stage == "collect.done"
    assert responses[-1].collected.name == "张"
    assert responses[-1].collected.number == "13800138000"
    assert responses[-1].collected.address_text == "浙江省杭州市余杭区北干街道康都紫轩小区"
    assert responses[-1].collected.purchase_channel == "京东"
    assert responses[-1].collected.aircon_model == "挂机"

    saved = store.get(session_id)
    assert saved is not None
    assert saved.state_info.collect_info == "done"
    assert len(saved.history) == 20


def test_non_cooling_fault_skips_diagnosis(tmp_path):
    engine, _ = make_engine(
        tmp_path, [TurnAnalysis(fault_type=FaultType.OTHER)]
    )
    response = engine.chat(ChatRequest(text="空调漏水", phone_number="13800138000"))
    assert response.stage == "collect.name"
    assert response.work_order.created is True
    assert response.work_order.reason == "non_cooling_fault"
    assert response.reply == "非常抱歉给您添麻烦了，我帮您安排售后处理，请问您贵姓？"


def test_repeated_reply_falls_back_to_work_order(tmp_path):
    analyses = [
        TurnAnalysis(fault_type=FaultType.COOLING_POOR),
        TurnAnalysis(intent=Intent.UNCLEAR),
        TurnAnalysis(intent=Intent.UNCLEAR),
        TurnAnalysis(intent=Intent.UNCLEAR),
    ]
    engine, store = make_engine(tmp_path, analyses)
    first = engine.chat(ChatRequest(text="制冷效果差", phone_number="13800138000"))
    session_id = first.session_id
    assert first.stage == "fault.ask_filter"

    second = engine.chat(ChatRequest(session_id=session_id, text="嗯？"))
    assert second.stage == "fault.ask_filter"
    engine.chat(ChatRequest(session_id=session_id, text="嗯？"))
    fourth = engine.chat(ChatRequest(session_id=session_id, text="嗯？"))

    assert fourth.stage == "collect.name"
    assert fourth.work_order.created is True
    assert fourth.work_order.reason == "repeat_fallback"
    assert fourth.reply == "非常抱歉给您添麻烦了，我帮您安排售后处理，请问您贵姓？"


def test_unknown_session_raises(tmp_path):
    engine, _ = make_engine(tmp_path, [])
    try:
        engine.chat(ChatRequest(session_id="missing", text="你好"))
    except SessionNotFound:
        pass
    else:
        raise AssertionError("SessionNotFound not raised")


def test_invalid_phone_on_creation_falls_back_to_number_input(tmp_path):
    engine, _ = make_engine(
        tmp_path,
        [
            TurnAnalysis(fault_type=FaultType.OTHER),
            TurnAnalysis(name="李"),
        ],
    )
    first = engine.chat(ChatRequest(text="不开机", phone_number="12345"))
    second = engine.chat(ChatRequest(session_id=first.session_id, text="李"))
    assert second.stage == "collect.number_input"
    assert second.reply == "麻烦您完整的说下联系人的 11 位手机号码"


def test_terminal_session_replies_ending_without_restart(tmp_path):
    engine, _ = make_engine(tmp_path, [])
    session_id = None
    # 直接走完一个最短流程需要数据；这里用 SQLite 预置终态会话
    from app.schemas import Session

    store = engine.store
    store.save(Session(session_id="done-1", stage="fault.done"))
    response = engine.chat(ChatRequest(session_id="done-1", text="还有问题"))
    assert response.action.value == "finished"
    assert response.stage == "fault.done"
    assert response.reply.startswith("好的，如果还有其他问题")


def test_state_persists_across_engine_instances(tmp_path):
    analyses = [
        TurnAnalysis(fault_type=FaultType.OTHER),
        TurnAnalysis(name="王"),
    ]
    engine, _ = make_engine(tmp_path, analyses)
    first = engine.chat(ChatRequest(text="漏水", phone_number="13800138000"))

    second_engine, _ = make_engine(tmp_path, [TurnAnalysis(name="王")])
    second = second_engine.chat(ChatRequest(session_id=first.session_id, text="王"))
    assert second.stage == "collect.number_confirm"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_engine.py -v`
Expected: FAIL，`ModuleNotFoundError: No module named 'app.dialogue.engine'`。

- [ ] **Step 3: 实现**

`app/dialogue/engine.py`
```python
from __future__ import annotations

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
        if request.session_id:
            session = self._store.get(request.session_id)
            if session is None:
                raise SessionNotFound(request.session_id)
        else:
            session = self._new_session(request)

        text = preprocess(request.text)
        previous_stage = session.stage
        result = self._dispatch(session, text)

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
        return self._to_response(session, result)

    def _dispatch(self, session: Session, text: str) -> MachineResult:
        if session.stage == FAULT_DONE:
            return MachineResult(FAULT_DONE, scripts.ENDING_SELF, Action.FINISHED)
        if session.stage == COLLECT_DONE:
            return MachineResult(COLLECT_DONE, scripts.ENDING_DONE, Action.FINISHED)
        if session.stage == COLLECT_TRANSFERRED:
            return MachineResult(
                COLLECT_TRANSFERRED, scripts.TRANSFER_HUMAN, Action.TRANSFER_HUMAN
            )

        analysis = self._analyze(session, text)
        if is_fault(session.stage):
            return self._fault.step(session, analysis)
        if is_collect(session.stage):
            return self._collect.step(session, analysis, text)
        return MachineResult(session.stage, scripts.WELCOME, Action.CONTINUE)

    def _analyze(self, session: Session, text: str) -> TurnAnalysis:
        question = (
            fault_question(session)
            if is_fault(session.stage)
            else collect_question(session)
        )
        try:
            return self._nlu.analyze(session.stage, question, text, session.history)
        except Exception:
            return TurnAnalysis()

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
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_engine.py -v`
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add app/dialogue/engine.py tests/test_engine.py tests/conftest.py
git commit -m "feat: add dialogue engine orchestration"
```

---

### Task 11: HTTP API 与演示页

**Files:**
- Create: `app/main.py`
- Create: `web/index.html`
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: `DialogueEngine`、`Settings`、`SQLiteSessionStore`、`NLU`、`LLMClient`
- Produces:
  - `build_engine(settings: Settings) -> DialogueEngine`
  - `create_app(engine: DialogueEngine, settings: Settings) -> FastAPI`
  - 模块级 `app = create_app(build_engine(Settings.from_env()), Settings.from_env())`（供 `uvicorn app.main:app`）

- [ ] **Step 1: 写失败测试**

`tests/test_api.py`
```python
from fastapi.testclient import TestClient

from app.config import Settings
from app.dialogue.engine import DialogueEngine
from app.main import create_app
from app.schemas import FaultType, Intent, TurnAnalysis
from app.storage import SQLiteSessionStore
from tests.conftest import FakeNLU


def make_client(tmp_path, analyses=None, api_token=""):
    settings = Settings(
        llm_api_key="test-key",
        db_path=str(tmp_path / "sessions.db"),
        api_token=api_token,
    )
    store = SQLiteSessionStore(settings.db_path)
    engine = DialogueEngine(store=store, nlu=FakeNLU(analyses or []))
    return TestClient(create_app(engine, settings))


def test_chat_creates_session_and_returns_contract(tmp_path):
    client = make_client(tmp_path, [TurnAnalysis(fault_type=FaultType.OTHER)])
    response = client.post(
        "/api/v1/chat", json={"text": "空调漏水", "phone_number": "13800138000"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["session_id"]
    assert data["stage"] == "collect.name"
    assert data["action"] == "continue"
    assert data["work_order"] == {"created": True, "reason": "non_cooling_fault"}
    assert set(data["collected"]) == {
        "name",
        "number",
        "address",
        "address_text",
        "purchase_channel",
        "aircon_model",
    }
    assert data["diagnosis"] == {
        "is_cleaned": 0,
        "is_set_cool_mode": 0,
        "are_windows_closed": 0,
    }


def test_get_and_delete_session(tmp_path):
    client = make_client(tmp_path, [TurnAnalysis(fault_type=FaultType.OTHER)])
    created = client.post("/api/v1/chat", json={"text": "漏水"}).json()
    session_id = created["session_id"]

    fetched = client.get(f"/api/v1/sessions/{session_id}")
    assert fetched.status_code == 200
    assert fetched.json()["session_id"] == session_id

    deleted = client.delete(f"/api/v1/sessions/{session_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/sessions/{session_id}").status_code == 404


def test_unknown_session_returns_404(tmp_path):
    client = make_client(tmp_path)
    response = client.post(
        "/api/v1/chat", json={"session_id": "missing", "text": "你好"}
    )
    assert response.status_code == 404


def test_validation_error_returns_400(tmp_path):
    client = make_client(tmp_path)
    response = client.post("/api/v1/chat", json={"text": ""})
    assert response.status_code == 400


def test_api_token_required_when_configured(tmp_path):
    client = make_client(tmp_path, api_token="secret")
    unauthorized = client.post("/api/v1/chat", json={"text": "漏水"})
    assert unauthorized.status_code == 401

    authorized = client.post(
        "/api/v1/chat",
        json={"text": "漏水"},
        headers={"Authorization": "Bearer secret"},
    )
    assert authorized.status_code == 200


def test_healthz(tmp_path):
    client = make_client(tmp_path)
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "db": "ok",
        "llm_configured": True,
    }


class FailingHealthStore:
    def get(self, session_id):
        return None

    def save(self, session):
        pass

    def delete(self, session_id):
        return False

    def health(self):
        return False


def test_healthz_returns_503_when_db_unhealthy(tmp_path):
    settings = Settings(
        llm_api_key="test-key",
        db_path=str(tmp_path / "sessions.db"),
    )
    engine = DialogueEngine(store=FailingHealthStore(), nlu=FakeNLU())
    client = TestClient(create_app(engine, settings))

    response = client.get("/healthz")
    assert response.status_code == 503
    assert response.json() == {
        "status": "error",
        "db": "error",
        "llm_configured": True,
    }


def test_demo_page_served(tmp_path):
    client = make_client(tmp_path)
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "奥克斯空调客服" in response.text
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_api.py -v`
Expected: FAIL，`ModuleNotFoundError: No module named 'app.main'`。

- [ ] **Step 3: 实现**

`app/main.py`
```python
from __future__ import annotations

from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from app.config import Settings
from app.dialogue.engine import DialogueEngine, SessionNotFound
from app.llm import LLMClient
from app.nlu import NLU
from app.schemas import ChatRequest, ChatResponse, Session
from app.storage import SQLiteSessionStore

WEB_INDEX = Path(__file__).resolve().parent.parent / "web" / "index.html"


def build_engine(settings: Settings) -> DialogueEngine:
    store = SQLiteSessionStore(settings.db_path)
    return DialogueEngine(store=store, nlu=NLU(LLMClient(settings)))


def create_app(engine: DialogueEngine, settings: Settings) -> FastAPI:
    app = FastAPI(title="Oks Aircon Service", version="1.0.0")

    def require_token(authorization: str | None = Header(default=None)) -> None:
        if not settings.api_token:
            return
        if authorization != f"Bearer {settings.api_token}":
            raise HTTPException(status_code=401, detail="unauthorized")

    @app.exception_handler(SessionNotFound)
    async def session_not_found_handler(request, exc):
        return JSONResponse(status_code=404, content={"detail": "session not found"})

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request, exc):
        return JSONResponse(
            status_code=400, content={"detail": jsonable_encoder(exc.errors())}
        )

    @app.post(
        "/api/v1/chat",
        response_model=ChatResponse,
        dependencies=[Depends(require_token)],
    )
    def chat(request: ChatRequest) -> ChatResponse:
        return engine.chat(request)

    @app.get(
        "/api/v1/sessions/{session_id}",
        response_model=Session,
        dependencies=[Depends(require_token)],
    )
    def get_session(session_id: str) -> Session:
        session = engine.store.get(session_id)
        if session is None:
            raise SessionNotFound(session_id)
        return session

    @app.delete(
        "/api/v1/sessions/{session_id}",
        status_code=204,
        dependencies=[Depends(require_token)],
    )
    def delete_session(session_id: str) -> None:
        if not engine.store.delete(session_id):
            raise SessionNotFound(session_id)

    @app.get("/healthz")
    def healthz():
        db_ok = engine.store.health()
        return JSONResponse(
            status_code=200 if db_ok else 503,
            content={
                "status": "ok" if db_ok else "error",
                "db": "ok" if db_ok else "error",
                "llm_configured": bool(settings.llm_api_key),
            },
        )

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(WEB_INDEX)

    return app


_settings = Settings.from_env()
app = create_app(build_engine(_settings), _settings)
```

`web/index.html`
```html
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>奥克斯空调客服</title>
  <style>
    :root { color-scheme: light dark; --bg:#f5f6f8; --card:#fff; --text:#1c1c1e; --muted:#6b7280; --accent:#0a84ff; }
    @media (prefers-color-scheme: dark) { :root { --bg:#111214; --card:#1c1d20; --text:#f2f2f7; --muted:#9ca3af; } }
    * { box-sizing: border-box; }
    body { margin:0; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif; background:var(--bg); color:var(--text); }
    header { padding:16px 20px; font-weight:600; border-bottom:1px solid rgba(127,127,127,.2); display:flex; justify-content:space-between; gap:12px; }
    header span { font-weight:400; color:var(--muted); font-size:12px; }
    main { max-width:760px; margin:0 auto; padding:20px 16px 120px; display:flex; flex-direction:column; gap:12px; }
    .msg { max-width:80%; padding:10px 14px; border-radius:14px; line-height:1.5; white-space:pre-wrap; }
    .user { align-self:flex-end; background:var(--accent); color:#fff; border-bottom-right-radius:4px; }
    .assistant { align-self:flex-start; background:var(--card); border:1px solid rgba(127,127,127,.18); border-bottom-left-radius:4px; }
    form { position:fixed; left:0; right:0; bottom:0; display:flex; gap:8px; padding:12px 16px; background:var(--bg); border-top:1px solid rgba(127,127,127,.2); }
    input { flex:1; padding:12px 14px; border-radius:10px; border:1px solid rgba(127,127,127,.35); background:var(--card); color:var(--text); font-size:16px; }
    button { padding:12px 20px; border:0; border-radius:10px; background:var(--accent); color:#fff; font-size:16px; }
    button:disabled { opacity:.5; }
  </style>
</head>
<body>
  <header>
    <div>奥克斯空调客服</div>
    <span id="stage">新会话</span>
  </header>
  <main id="messages"></main>
  <form id="form">
    <input id="input" autocomplete="off" placeholder="请输入您的问题" required>
    <button id="send" type="submit">发送</button>
  </form>
  <script>
    const messages = document.getElementById("messages");
    const form = document.getElementById("form");
    const input = document.getElementById("input");
    const send = document.getElementById("send");
    const stage = document.getElementById("stage");
    const state = { sessionId: localStorage.getItem("oks_session_id") || "" };

    function add(role, text) {
      const div = document.createElement("div");
      div.className = "msg " + role;
      div.textContent = text;
      messages.appendChild(div);
      window.scrollTo(0, document.body.scrollHeight);
    }

    if (!state.sessionId) add("assistant", "请问空调出现了什么问题呢，您可以说制冷效果差、不开机、内机或外机漏水等");

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const text = input.value.trim();
      if (!text) return;
      add("user", text);
      input.value = "";
      send.disabled = true;
      try {
        const response = await fetch("/api/v1/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: state.sessionId || null, text }),
        });
        if (!response.ok) {
          add("assistant", "服务暂时不可用，请稍后再试（" + response.status + "）");
          return;
        }
        const data = await response.json();
        state.sessionId = data.session_id;
        localStorage.setItem("oks_session_id", state.sessionId);
        add("assistant", data.reply);
        stage.textContent = data.stage + " · " + data.action;
      } catch (error) {
        add("assistant", "网络异常，请稍后再试");
      } finally {
        send.disabled = false;
        input.focus();
      }
    });
  </script>
</body>
</html>
```

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_api.py -v`
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add app/main.py web/index.html tests/test_api.py
git commit -m "feat: add HTTP API and demo chat page"
```

---

### Task 12: Docker、部署文档与全量验收

**Files:**
- Create: `Dockerfile`
- Create: `.dockerignore`
- Create: `docker-compose.yml`
- Create: `.env.example`
- Create: `README.md`
- Test: `tests/test_deployment_assets.py`

**Interfaces:**
- Produces 可执行部署产物：`docker compose up -d --build` 启动 API（8000）与演示页。

- [ ] **Step 1: 写失败测试**

`tests/test_deployment_assets.py`
```python
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_deployment_assets_exist():
    assert (ROOT / "Dockerfile").exists()
    assert (ROOT / ".dockerignore").exists()
    assert (ROOT / "docker-compose.yml").exists()
    assert (ROOT / ".env.example").exists()
    assert (ROOT / "README.md").exists()


def test_env_example_has_required_keys_without_secrets():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for key in [
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "DB_PATH",
        "API_TOKEN",
    ]:
        assert key in text
    assert "sk-" not in text


def test_compose_mounts_data_volume_and_restarts():
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "./data:/app/data" in text
    assert "restart: unless-stopped" in text
    assert "8000:8000" in text
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_deployment_assets.py -v`
Expected: FAIL，文件不存在。

- [ ] **Step 3: 创建部署文件**

`Dockerfile`
```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY web ./web
RUN mkdir -p /app/data

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

`.dockerignore`
```
.git
.gitignore
.venv
__pycache__
*.pyc
.pytest_cache
data
.env
docs
tests
.superpowers
```

`docker-compose.yml`
```yaml
services:
  app:
    build: .
    restart: unless-stopped
    env_file:
      - .env
    ports:
      - "8000:8000"
    volumes:
      - ./data:/app/data
    healthcheck:
      test:
        - CMD
        - python
        - -c
        - "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
      interval: 30s
      timeout: 5s
      retries: 3
```

`.env.example`
```bash
# DeepSeek / OpenAI 兼容接口
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_API_KEY=replace-with-your-deepseek-key
LLM_MODEL=deepseek-flash
LLM_TEMPERATURE=0
LLM_MAX_TOKENS=1024
LLM_TIMEOUT=30
LLM_RETRY=2

# 存储
DB_PATH=./data/sessions.db

# 可选：设置后 /api/* 需要 Authorization: Bearer <token>
API_TOKEN=

LOG_LEVEL=INFO
```

`README.md`
````markdown
# 奥克斯空调客服服务

由 PowerAgent 工作流重写的可部署对话服务：故障排查 + 信息收集 + 地址核对 + 工单信息返回。设计见 `docs/superpowers/specs/2026-11-24-oks-aircon-service-design.md`。

## 本地运行

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # 填入 LLM_API_KEY
set -a; source .env; set +a   # 把 .env 导入当前 shell 的环境变量
uvicorn app.main:app --reload --port 8000
```

服务只读取进程环境变量（不内置 `.env` 解析器）；Docker Compose 会通过 `env_file` 自动注入。打开 `http://127.0.0.1:8000/` 使用演示页；`GET /healthz` 检查健康状态。

> 演示页本身不发送鉴权头：请保持 `API_TOKEN` 为空使用演示页。需要开启 `API_TOKEN` 时，用下面的 `curl`/API 客户端并带 `Authorization: Bearer <token>`，或在前置 Nginx/Caddy 注入该头。

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 兼容地址 |
| `LLM_API_KEY` | 无 | DeepSeek Key；也可用 `DEEPSEEK_API_KEY` |
| `LLM_MODEL` | `deepseek-flash` | 模型名 |
| `LLM_TEMPERATURE` | `0` | 温度 |
| `LLM_MAX_TOKENS` | `1024` | 单次输出上限 |
| `LLM_TIMEOUT` | `30` | 超时秒数 |
| `LLM_RETRY` | `2` | 重试次数 |
| `DB_PATH` | `./data/sessions.db` | SQLite 路径 |
| `API_TOKEN` | 空 | 非空时 `/api/*` 需要 Bearer Token |
| `LOG_LEVEL` | `INFO` | 日志级别 |

## API

### 发送消息

```bash
curl -s http://127.0.0.1:8000/api/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"text":"制冷效果差","phone_number":"13800138000"}'

# 设置了 API_TOKEN 时追加（GET/DELETE 同理）：
#   -H 'Authorization: Bearer <API_TOKEN>'
```

响应字段：`session_id`、`reply`、`stage`、`action`（`continue|finished|transfer_human`）、`collected`、`diagnosis`、`work_order`。

### 查询/删除会话

```bash
curl -s http://127.0.0.1:8000/api/v1/sessions/<session_id>
curl -s -X DELETE http://127.0.0.1:8000/api/v1/sessions/<session_id>
# 设置了 API_TOKEN 时，两条命令都追加：-H 'Authorization: Bearer <API_TOKEN>'
```

### 健康检查

```bash
curl -s http://127.0.0.1:8000/healthz
```

## Docker

```bash
cp .env.example .env   # 填入 LLM_API_KEY
docker compose up -d --build
curl http://127.0.0.1:8000/healthz
```

SQLite 数据保存在宿主机 `./data`，容器重启不丢会话。

## 部署到腾讯云轻量应用服务器（Lighthouse）

1. 准备 Linux 实例（Ubuntu 22.04 / Debian 12，2 核 2G 起步），安装 Docker 与 Compose 插件。
2. 上传或拉取本项目到实例，`cp .env.example .env` 并填入 `LLM_API_KEY`。
3. `docker compose up -d --build`。
4. 在腾讯云控制台“防火墙”放行 TCP 8000（如用 Nginx 反代则放行 80/443）。
5. 实例出站需能访问 `https://api.deepseek.com`。
6. 保持 `API_TOKEN` 为空时，浏览器打开 `http://<公网IP>:8000/` 验证演示页；`/healthz` 应返回 `status: ok`。

> 公网长期暴露建议设置 `API_TOKEN` 并加 Nginx/Caddy 做 HTTPS。注意：内置演示页不发送鉴权头，设置 `API_TOKEN` 后演示页会收到 401；此时请用带 `Authorization: Bearer <token>` 的 API 客户端，或由反向代理注入该头。演示页仅用于本机/无 token 自测。

## 测试

```bash
pytest -q
```

默认不访问真实模型；如需冒烟测试，自行用真实 `LLM_API_KEY` 启动服务并走一遍演示页。

## 与原工作流的差异

- 流程由确定性状态机控制，LLM 只做意图分类与信息抽取；
- 号码、地址、语义判重不再调用内网技能，改为本地规则 + LLM 抽取；
- 默认模型改为 DeepSeek v4.1，可配置；
- 不包含 ASR/TTS、电话线路与工单系统写入。
````

- [ ] **Step 4: 运行测试确认通过**

Run: `pytest tests/test_deployment_assets.py -v`
Expected: 全部 PASS。

- [ ] **Step 5: 全量测试**

Run: `pytest -q`
Expected: 全部 PASS，无失败、无错误。

- [ ] **Step 6: 校验 Compose 配置**

Run: `docker compose config >/dev/null && echo "compose ok"`
Expected: 输出 `compose ok`。若本机未安装 Docker，记录为“未执行”，后续在 Lighthouse 上执行同样命令验证。

- [ ] **Step 7: 验收清单（手动，需真实 LLM）**

启动服务并逐项验证：

- [ ] 首句“制冷效果差” → 依次询问过滤网、制冷模式、门窗。
- [ ] “洗过过滤网了，但是还是不凉快” → 继续问制冷模式（计数仍推进）。
- [ ] 首句“不开机” → 直接报修并询问姓氏。
- [ ] 信息收集顺序为姓名 → 手机号 → 地址 → 渠道 → 机型。
- [ ] 地址不全时追问缺失层级；核对被否定两次转人工。
- [ ] 五项采完回复结束语，`action=finished`、`work_order.created=true`。
- [ ] 重启容器后原会话仍可查询并继续。

- [ ] **Step 8: 提交**

```bash
git add Dockerfile .dockerignore docker-compose.yml .env.example README.md tests/test_deployment_assets.py
git commit -m "feat: add Docker deployment and operations guide"
```

---

## 计划自检记录

- **Spec 覆盖**：配置（Task 1）、模型（Task 2）、预处理（Task 1）、话术（Task 3）、号码/地址规则（Task 4）、存储（Task 5）、LLM（Task 6）、NLU（Task 7）、故障状态机（Task 8）、收集状态机（Task 9）、编排与兜底（Task 10）、API/鉴权/错误码/演示页（Task 11）、Docker/腾讯云部署/验收（Task 12）。
- **占位符扫描**：无 TBD/TODO；所有代码步骤均给出可执行内容。
- **类型一致性**：`MachineResult` 字段为 `next_stage/reply/action`；`collect_info_for`、`current_question`、`DialogueEngine.store` 在任务间命名一致；`work_order_reason` 已在 Task 2 定义并在 Task 8/10 使用。

## Final review fix wave

最终整分支复查后的三项修复（已实现并测试）：

- **F1 日志与 NLU 失败可见性**：`create_app` 依据 `LOG_LEVEL` 配置标准库日志；`NLU.analyze` 新增 `raise_on_error`；`DialogueEngine` 每回合输出一条 INFO 日志 `session_id / stage / intent / llm_ok / latency_ms`（不记录手机号与地址）。NLU 失败时回退为空分析并标记 `llm_ok=False`，会话不中断。测试：`tests/test_engine.py`（BrokenNLU 回退 + caplog）、`tests/test_nlu.py`（`raise_on_error=True` 重新抛出）。
- **F2 地址缺失话术对齐 spec 6.8**：四个话术构造器移入 `app/dialogue/scripts.py`，`addresses.ask_for_missing` 只调用构造器、不再内联用户可见文案；town 提示不再插入 detail 且使用「属于」。测试：`tests/test_scripts.py`、`tests/test_addresses.py`（新增 region 用例）。
- **F3 `/healthz` 反映数据库故障**：`store.health()` 为假时返回 503 + `{"status":"error","db":"error",...}`，正常返回 200。测试：`tests/test_api.py`（`FailingHealthStore`）。compose 健康检查已把非 2xx 视为失败，无需改动。

## 真实 LLM 验收修正（2026-11-26）

- 实际 DeepSeek 接口不再接受 `deepseek-v4.1`，仅支持 `deepseek-flash`、`deepseek-v4-pro`；仓库默认模型统一改为 `deepseek-flash`（`app/config.py`、`.env.example`、README、spec/plan）。
- 新增 `tests/test_llm_smoke.py`，默认跳过；`RUN_LLM_TESTS=1` 且配置密钥时执行，覆盖 spec 12 的六条端到端链路，六项全部通过。
