# 奥克斯空调客服对话服务 — 设计规格

- 日期：2026-11-24
- 状态：待评审
- 来源：由 PowerAgent 工作流 JSON（故障排查 + 信息收集 + 会话变量）重写为可独立部署的服务

## 1. 背景与目标

原工作流运行在低代码平台中，依赖平台会话变量、内网模型网关（`pa.zkj.local`）、内网号码技能（`ibot.msxf.com`）和内部地址解析应用，无法直接脱离平台部署。

目标是实现一个**可独立部署的对话服务**：

- 对外提供 HTTP API，按会话维护对话状态；
- 附带一个简单网页聊天页，便于自测演示；
- 通过 Docker Compose 部署到腾讯云轻量应用服务器（Lighthouse）；
- 完全可移植：不再依赖任何内网服务或硬编码密钥。

## 2. 关键决策

| 决策点 | 结论 |
|---|---|
| 交付形态 | HTTP API + 演示页 + Docker |
| 模型接入 | OpenAI 兼容接口，默认 DeepSeek v4.1；地址、密钥、模型名全部环境变量配置 |
| 流程控制 | 确定性状态机控制流程，LLM 只做意图分类与信息抽取（NLU） |
| 会话存储 | 服务端会话，SQLite 持久化，存储层接口化便于替换 Redis |
| 部署目标 | 腾讯云 Lighthouse，Docker Compose 单机部署 |

## 3. 范围

### 3.1 本期包含

- 故障排查流程：过滤网清洗 → 制冷模式 → 门窗关闭，三步顺序排查；
- 信息收集流程：姓名 → 手机号 → 地址 → 购买渠道 → 空调型号；
- 输入预处理（ASR 容错）；
- 固定话术库（与原工作流逐字一致）；
- 重复话术兜底、地址核对反复兜底、转人工动作；
- 会话 API、演示页、SQLite 存储；
- Dockerfile、docker-compose、腾讯云部署说明；
- 单元测试与接口测试。

### 3.2 本期不包含

- 语音 ASR/TTS、电话线路对接；
- 真实工单系统写入（仅返回结构化 `work_order`）；
- 多租户、组织权限、管理后台；
- 流式输出（SSE/WebSocket）；
- 知识库/检索。

### 3.3 与原工作流的行为差异

| 项 | 原工作流 | 本服务 |
|---|---|---|
| 流程推进 | LLM 按 prompt 输出 JSON，后端解析 | 状态机确定性推进；LLM 只输出意图与槽位 |
| 号码抽取 | 调用 `ibot.msxf.com` 技能 | 本地归一化 + 规则校验，失败重问 |
| 地址解析 | 调用内部 LLM app | LLM 抽取五级地址 + 规则做完备性判断 |
| 语义判重 | 额外 LLM 调用判断地址话术是否重复 | 状态机计数（同阶段重复、地址核对被否定次数） |
| 模型 | `maip_qwen3-next-80b-a3b-fp8` | 可配置，默认 `deepseek-flash` |
| 密钥 | AK/SK 硬编码在代码里 | 全部环境变量注入，不写入仓库 |

## 4. 总体架构

```
HTTP 请求 ──> FastAPI 路由 ──> DialogueEngine（编排）
                                   ├─ preprocess（ASR 容错预处理）
                                   ├─ FaultDiagnosisMachine（故障排查状态机）
                                   ├─ InfoCollectionMachine（信息收集状态机）
                                   ├─ NLU（回合分析器：意图 + 槽位，一次 LLM 调用）
                                   ├─ Scripts（固定话术库）
                                   └─ SessionStore（SQLite）
                     └─> LLMClient（OpenAI 兼容，httpx）
```

### 4.1 目录结构

```
app/
  main.py            # FastAPI 应用、路由注册、静态演示页挂载
  config.py          # 环境变量配置（pydantic-settings）
  schemas.py         # 请求/响应 Pydantic 模型
  llm.py             # OpenAI 兼容客户端、JSON 模式、稳健解析
  nlu.py             # 回合分析器 prompt 与结果校验
  preprocess.py      # 文本预处理
  storage.py         # SessionStore 接口 + SQLite 实现
  dialogue/
    engine.py        # 会话编排、分支判断、变量落库
    fault.py         # 故障排查状态机
    collect.py       # 信息收集状态机
    scripts.py       # 固定话术
    addresses.py     # 地址拼接/完备性规则
    phone.py         # 号码归一化与校验
web/index.html       # 演示聊天页
tests/               # pytest
Dockerfile
docker-compose.yml
.env.example
requirements.txt
README.md
docs/superpowers/specs/  # 本文件
```

## 5. 配置

全部通过环境变量（支持 `.env`）：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 兼容地址 |
| `LLM_API_KEY` | 无（必填） | DeepSeek API Key；兼容 `DEEPSEEK_API_KEY` |
| `LLM_MODEL` | `deepseek-flash` | 模型名；该接口现支持 `deepseek-flash`、`deepseek-v4-pro` |
| `LLM_TEMPERATURE` | `0` | 分类/抽取要求确定性 |
| `LLM_MAX_TOKENS` | `1024` | 单次输出上限 |
| `LLM_TIMEOUT` | `30` | 秒 |
| `LLM_RETRY` | `2` | 失败重试次数 |
| `DB_PATH` | `./data/sessions.db` | SQLite 路径 |
| `API_TOKEN` | 空 | 可选；非空时 `/api/*` 需 `Authorization: Bearer <token>` |
| `LOG_LEVEL` | `INFO` | 日志级别 |

> 说明：原工作流中的内网 AK/SK、内网地址、号码技能 token 均不进入本服务与仓库。

## 6. 对话引擎

### 6.1 会话状态

每个会话保存：

```json
{
  "session_id": "uuid",
  "phone_number": "来电号码，可空",
  "stage": "fault.ask_filter",
  "history": [{"role": "user|assistant", "content": "..."}],
  "user_info": {"name": "", "number": "", "address": {"province": "", "city": "", "county": "", "town": "", "detail": ""}, "purchase_channel": "", "aircon_model": ""},
  "state_info": {"create_work_order": 0, "collect_info": "name", "session_id": "", "ask_count": 0},
  "fault_diagnosis_info": {"is_cleaned": 0, "is_set_cool_mode": 0, "are_windows_closed": 0},
  "counters": {"same_reply_streak": 0, "stage_unclear_streak": 0, "address_deny_streak": 0, "model_unclear_streak": 0}
}
```

### 6.2 输入预处理

保留原工作流逻辑：

- 以「不好」开头 → 替换为「不行」；
- 整句等于「是」→「是的」；整句等于「嗯」→「嗯嗯」；
- 「智能」→「制冷」；
- 「我们」→「我门」（保留原样，避免同音误判）。

### 6.3 回合分析器（NLU）

每轮一次 LLM 调用。输入：当前阶段、当前问题原文、用户原话、最近 6 条历史。使用 JSON 模式，要求输出：

```json
{
  "intent": "affirm|deny|unclear|report|emotional|accept|reject",
  "fault_type": "cooling_poor|other|unclear",
  "name": "",
  "phone": "",
  "address": {"province": "", "city": "", "county": "", "town": "", "detail": ""},
  "purchase_channel": "",
  "aircon_model": ""
}
```

规则：

- 只填当前阶段相关字段，其余留空；
- 服务端做二次校验（枚举、空值、号码格式、地址五级），LLM 输出不可信；
- 解析失败先尝试正则兜底，仍失败则按 `intent=unclear` 处理；
- 响应中若存在 `reasoning_content`，只取 `content`；
- 语气词（啊、呀、吧、呢、嘛、喂）与 ASR 错字由 prompt 容错处理，不单列为无效回答。

### 6.4 故障排查状态机

阶段：`TRIAGE → ASK_FILTER → ASK_COOL → ASK_WINDOWS`，以及建议阶段 `SUGGEST_FILTER / SUGGEST_COOL / SUGGEST_WINDOWS`。

| 当前阶段 | 意图/输入 | 动作与跳转 |
|---|---|---|
| TRIAGE | fault_type=cooling_poor | → ASK_FILTER，回复话术 1 |
| TRIAGE | fault_type=other | `create_work_order=1` → 信息收集 NAME，回复报修话术 |
| TRIAGE | report | `create_work_order=1` → 信息收集 NAME，回复报修话术 |
| TRIAGE | emotional | 安抚前缀 + 欢迎语，停留 TRIAGE |
| TRIAGE | unclear | 欢迎语重问，停留 TRIAGE |
| ASK_FILTER | affirm | `is_cleaned=1` → ASK_COOL，回复话术 2 |
| ASK_FILTER | deny | `is_cleaned=0` → SUGGEST_FILTER，回复话术 4 |
| ASK_COOL | affirm | `is_set_cool_mode=1` → ASK_WINDOWS，回复话术 3 |
| ASK_COOL | deny | `is_set_cool_mode=0` → SUGGEST_COOL，回复话术 5 |
| ASK_WINDOWS | affirm | `are_windows_closed=1`；三项均为 1 → 报修话术，`create_work_order=1` → 信息收集 NAME |
| ASK_WINDOWS | deny | `are_windows_closed=0` → SUGGEST_WINDOWS，回复话术 6 |
| SUGGEST_* | accept | 回复结束语，`action=finished`，`create_work_order=0` |
| SUGGEST_* | reject / report | `create_work_order=1` → 信息收集 NAME，回复报修话术 |
| 任意 ASK_* / SUGGEST_* | report | `create_work_order=1` → 信息收集 NAME，回复报修话术 |
| 任意 ASK_* | emotional | 回复「安抚前缀 + 当前提问」，停留当前阶段 |
| 任意 | unclear | 回复「麻烦确认下，{当前提问}」，停留当前阶段 |

补充规则：

- 「洗过但没用 / 调了制冷仍不凉 / 关窗后仍不行」属于 affirm，状态置 1 后继续下一项；
- 禁止跳项：当前项未确认不得进入下一项；
- 同一回复连续第 3 次（`same_reply_streak >= 3`）→ 强制 `create_work_order=1` → 信息收集 NAME，回复报修话术（对应原后处理兜底）；
- 故障排查结束进入信息收集时，`state_info.collect_info=name`。

### 6.5 信息收集状态机

阶段：`NAME → NUMBER_CONFIRM → NUMBER_INPUT → ADDRESS → ADDRESS_CONFIRM → PURCHASE_CHANNEL → AIRCON_MODEL → DONE`。

| 当前阶段 | 输入 | 动作与跳转 |
|---|---|---|
| NAME | 抽取到姓名（全名或姓氏均可） | 存入 user_info.name；有来电号 → NUMBER_CONFIRM，否则 → NUMBER_INPUT |
| NAME | 无有效姓名 | 重问「请问您贵姓？」；连续 2 次 → 转人工 |
| NUMBER_CONFIRM | affirm | number=来电号 → ADDRESS，回复话术 3（地址首次收集） |
| NUMBER_CONFIRM | deny | → NUMBER_INPUT，回复「麻烦您完整的说下联系人的 11 位手机号码」 |
| NUMBER_CONFIRM | unclear | 重问确认；连续 2 次 → 转人工 |
| NUMBER_INPUT | 号码归一化后匹配 `^1[3-9]\d{9}$` | 存入 number → ADDRESS，回复话术 3 |
| NUMBER_INPUT | 不合法/模糊 | 重问；连续 2 次 → 转人工 |
| ADDRESS | 抽取地址，五级齐全 | 地址更新到 user_info → ADDRESS_CONFIRM，回复话术 5（地址确认） |
| ADDRESS | 五级不齐 | 按缺失项追问（规则见 6.6），停留 ADDRESS |
| ADDRESS_CONFIRM | affirm / 口语肯定 / 模糊 | → PURCHASE_CHANNEL，回复话术 6 |
| ADDRESS_CONFIRM | deny（地址错误） | 回到 ADDRESS 重新收集；`address_deny_streak` +1；连续 2 次 → 转人工 |
| PURCHASE_CHANNEL | 抽取到渠道 | 存入 → AIRCON_MODEL，回复话术 7 |
| PURCHASE_CHANNEL | 无有效渠道 | 重问；连续 2 次 → 转人工 |
| AIRCON_MODEL | 命中四枚举 | 存入 → DONE，回复结束语 |
| AIRCON_MODEL | 无法分辨 | 回复机型科普话术后重问；连续 2 次 → 转人工 |
| DONE | 任意输入 | 回复「工单已登记」结束语，`action=finished` |

补充规则：

- 信息收集阶段用户要求转人工 → `action=transfer_human`，回复转人工话术；
- 用户情绪差 → 回复「安抚前缀 + 当前采集项」，停留当前阶段；
- 五项全部采集完成：`state_info.collect_info=done`，`action=finished`；
- 转人工时保留已收集信息，`action=transfer_human`；
- 所有 `*_streak` 计数在阶段推进或采集到有效信息时清零，只统计「连续」无效轮次；
- 首次创建会话时传入的 `phone_number` 也需通过 6.7 归一化与校验，非法则视为未提供（走 NUMBER_INPUT）。

### 6.6 地址规则

完备性：`province / city / county / town / detail` 五级均非空；**特殊市例外**——county 可为空，按 `province / city / town / detail` 判定。空白字符串视为空。

展示与核对拼接：

- 直辖市（北京市、上海市、天津市、重庆市）：`city + county + town + detail`（省略 province）；
- 特殊市（东莞市、中山市、儋州市、嘉峪关市、仙桃市、潜江市、天门市、济源市）：`province + city + town + detail`（省略 county）；
- 其他：`province + city + county + town + detail`。

缺失追问：

- detail 存在但省/市/区/街道缺失：按话术 4a 询问缺失层级；缺街道/乡镇时问「哪一个街道或哪一个镇」，缺区县时问「哪个区或哪个县」；
- detail 缺失：沿已确定层级按话术 4b 追问具体小区/道路；
- 追问中已确定层级的前缀复用展示拼接规则（直辖市不重复省市、特殊市不重复 county）。

### 6.7 号码归一化

- 全角转半角；中文数字与「幺」转阿拉伯数字（零〇一二三四五六七八九幺）；
- 去除空格、横线、括号、`+86`/`86` 前缀；
- 校验 `^1[3-9]\d{9}$`，通过后按 11 位存储。

### 6.8 固定话术（原文保留）

**故障排查**

1. 过滤网：请问您最近 1 到 2 个月内过滤网清洗过吗？
2. 制冷模式：空调有调整到制冷模式，温度 16℃，且高风速或强力风吗？
3. 门窗：请问调试的时候您家的门窗是不是紧闭状态？
4. 未清洗建议：你先清洗一下空调过滤网，如果效果还是不好，再致电我们维修，您看可以吗？
5. 制冷建议：你先调整一下空调的模式、温度和风速并观察一段时间，如果效果还是不好，再致电我们维修，您看可以吗？
6. 门窗建议：请您紧闭门窗观察使用一段时间，如果效果还是不好，再致电我们维修，您看可以吗？
7. 模糊重问：麻烦确认下，{当前提问原文}
8. 报修：非常抱歉给您添麻烦了，我帮您安排售后处理，请问您贵姓？
9. 安抚：非常理解您的心情，还请配合确认一下，{当前提问原文}
10. 自行排查结束语：好的，如果还有其他问题，请您再次致电，感谢您的来电，祝您生活愉快，再见！

**信息收集**

1. 姓名：请问您贵姓？
2. 号码确认：请问后续是联系您本次的来电号码 {phone_number} 吗？
3. 号码索取：麻烦您完整的说下联系人的 11 位手机号码
4. 地址首次：嗯，好的，麻烦您说下完整的维修地址，包含省、市、区、乡镇 / 街道、小区 / 道路等详细信息
5. 地址缺失（detail 在）：请问您提供的这个地址属于{省}{市}{区/县}的哪一个街道或哪一个镇呢？
5a. 地址缺失（区/县无）：请问您提供的这个地址属于{省}{市}的哪个区或哪个县呢？
5b. 地址缺失（省/市无）：请问您提供的这个地址是属于哪个省、市、区、街道的呢？
6. 地址缺失（detail 无）：请问您是在{已确定地址前缀}具体哪个小区或道路？
7. 地址确认：我跟您核对下地址：{完整地址}，请问地址信息是否正确？
8. 购买渠道：请问一下您当时是通过什么渠道购买的呢？如淘宝、京东、抖音、拼多多、苏宁、奥克斯线下门店等
9. 空调型号：好的，空调是挂机、柜机，中央空调还是空气源热泵呢？
10. 机型科普：跟您简单区分一下：挂机是挂墙上的室内机；柜机是落地立式空调；中央空调是一拖多隐藏吊顶安装；空气源热泵一般用于全屋采暖、热水，您看是哪一种？
11. 无效重问：抱歉，我这边没有获取到完整信息，辛苦您重新说下{待采集项}哈。
12. 转人工：不好意思，我没能准确理解您说的内容，现在帮您转接人工客服处理，请您稍等。
13. 情绪安抚：非常理解您着急的心情，还请您配合提供一下{待采集项}，方便我们尽快安排师傅上门。
14. 结束语：您的工单已登记，请保持电话畅通，服务人员会在 24 小时内与您联系。同时提醒下您哦，空调包修时间详见保修卡，超过包修时间或非产品质量造成的问题可能会涉及收费，建议您搜索奥克斯官方服务小程序了解详情。感谢您的来电，祝您生活愉快，再见！

## 7. API 设计

### 7.1 发送消息

`POST /api/v1/chat`

请求：

```json
{
  "session_id": "可选；缺省则新建",
  "text": "用户输入",
  "phone_number": "可选；来电号码，首次创建时传入"
}
```

响应：

```json
{
  "session_id": "uuid",
  "reply": "客服回复文本",
  "stage": "fault.ask_filter",
  "action": "continue|finished|transfer_human",
  "collected": {
    "name": "", "number": "",
    "address": {"province": "", "city": "", "county": "", "town": "", "detail": ""},
    "address_text": "", "purchase_channel": "", "aircon_model": ""
  },
  "diagnosis": {"is_cleaned": 0, "is_set_cool_mode": 0, "are_windows_closed": 0},
  "work_order": {"created": false, "reason": ""}
}
```

状态码：200 成功；400 参数错误；401 token 错误；404 会话不存在；502 LLM 调用失败且无法兜底。

### 7.2 其他接口

- `GET /api/v1/sessions/{session_id}`：返回会话完整状态；不存在 404。
- `DELETE /api/v1/sessions/{session_id}`：删除会话，204。
- `GET /healthz`：数据库正常时返回 200 `{"status":"ok","db":"ok","llm_configured":true}`；数据库异常时返回 503 `{"status":"error","db":"error","llm_configured":true}`（compose 健康检查以非 2xx 视为失败）。
- `GET /`：演示页。

### 7.3 鉴权

设置 `API_TOKEN` 后，`/api/*` 要求 `Authorization: Bearer <token>`；未设置则不校验（仅建议内网/演示使用）。

## 8. 存储

SQLite 表：

```sql
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  data TEXT NOT NULL,          -- 会话状态 JSON
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
```

`SessionStore` 接口：`get(id)`、`save(session)`、`delete(id)`、`health()`。SQLite 实现使用标准库 `sqlite3`，写操作加事务；`DB_PATH` 目录自动创建。

## 9. 错误处理与兜底

- LLM 超时/失败：重试 `LLM_RETRY` 次；仍失败时，排查阶段回退为「安抚/重问」类安全话术并记录错误，不中断会话；信息收集阶段回退为无有效回复重问。
- JSON 解析失败：正则兜底（沿用原代码思路）→ 仍失败按 `unclear`。
- 会话不存在：404，不自动创建（避免脏数据）。
- 演示页异常：后端错误以 `reply` 为空的 JSON 返回并附 `error` 字段（仅开发模式暴露详情）。
- 日志：结构化输出 `session_id / stage / intent / latency / llm_ok`，不记录明文手机号与地址（脱敏为后四位/省略）。

## 10. 部署（腾讯云 Lighthouse）

### 10.1 构建与启动

```bash
# 1. 上传/拉取代码到实例
# 2. 配置
cp .env.example .env && vim .env        # 填入 LLM_API_KEY 等
# 3. 启动
docker compose up -d --build
# 4. 检查
curl http://127.0.0.1:8000/healthz
```

### 10.2 腾讯云侧配置

- 实例系统：Ubuntu 22.04 / Debian 12（推荐），安装 Docker 与 Compose 插件；
- 控制台「防火墙」放行 TCP 8000（如用 Nginx 反代则放行 80/443）；
- 出站需可访问 `https://api.deepseek.com`（默认放行）；
- 数据目录 `./data` 通过 volume 挂载到容器 `/app/data`，重启不丢会话；
- 容器 `restart: unless-stopped`，实例重启自动拉起；
- 可选：Nginx/Caddy 反向代理 + 域名 + HTTPS（文档给出示例，不入代码）。

### 10.3 资源建议

Lighthouse 2 核 2G 起步即可；CPU 峰值主要来自并发 LLM 调用，服务本身无重计算。

## 11. 测试策略

- **状态机单测**：注入 Fake NLU，覆盖 6.4/6.5 每个转移分支，包括「洗过但没用」「三项全 affirm」「地址核对被否定两次转人工」「同一回复三次兜底」。
- **规则单测**：号码归一化（中文数字/幺/分隔符/非法号）、地址完备性、直辖市与特殊市拼接、预处理替换。
- **NLU 解析单测**：合法 JSON、带 markdown 围栏、截断 JSON、含 `reasoning_content`、非法枚举的服务端校验。
- **接口测试**：`TestClient` 走通「制冷差 → 三步 affirm → 报修 → 采集五项 → 结束」完整链路；鉴权开关；404/400。
- **LLM 冒烟测试**：默认跳过，设置 `RUN_LLM_TESTS=1` 且提供密钥时执行。

## 12. 验收标准

1. `docker compose up -d --build` 后 `/healthz` 返回正常，演示页可打开并完成一轮对话。
2. 用户首句「制冷效果差」→ 依次询问过滤网、制冷模式、门窗；三项确认后进入姓名采集。
3. 用户首句「不开机」或「漏水」→ 跳过三步排查，直接报修并采集信息。
4. 「洗过过滤网了，但是还是不凉快」→ `is_cleaned=1` 且继续问制冷模式。
5. 「没洗过」→ 回复清洗建议，不继续后续排查。
6. 信息收集顺序固定；号码非法时重问；地址不全时追问缺失层级；地址核对被否定两次转人工。
7. 五项采完回复结束语，`action=finished`，`create_work_order=1`。
8. 重启服务后，原会话状态仍可查询并继续对话。
9. 仓库中不出现任何密钥；仅 `.env.example` 提供占位符。

## 13. 后续可扩展

- Redis 会话存储与多实例部署；
- 接入 ASR/TTS 与电话网关；
- 工单系统写入与回调；
- 管理后台与对话质检；
- 知识库/FAQ 检索。

## 14. 待确认

无。所有本期范围、接口字段与部署目标已在上文明确。
