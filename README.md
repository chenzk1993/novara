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
| `LLM_MODEL` | `deepseek-flash` | 模型名；该接口现支持 `deepseek-flash`、`deepseek-v4-pro` |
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

国内服务器构建时若 pip 超时，在 `.env` 里取消注释并设置：

```bash
PIP_INDEX_URL=https://mirrors.cloud.tencent.com/pypi/simple
```

## 部署到腾讯云轻量应用服务器（Lighthouse）

1. 准备 Linux 实例（Ubuntu 22.04 / Debian 12，2 核 2G 起步），安装 Docker 与 Compose 插件。
2. 上传或拉取本项目到实例，`cp .env.example .env` 并填入 `LLM_API_KEY`；国内构建建议同时设置 `PIP_INDEX_URL=https://mirrors.cloud.tencent.com/pypi/simple`。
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
