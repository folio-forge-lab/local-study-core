# agent · 本机 CLI Agent 调度与 API 兜底（已实现）

把渲染好的提示词交给**本机已安装的任意命令行 Agent** 无头执行；
当本机没有任何可用命令行 Agent 时，可选回退到使用者自行配置的
**OpenAI 兼容推理接口**。本模块不实现登录、不保存令牌、不内置任何服务地址。

```powershell
python -m src.agent probe --json      # 查看主/备/API 就绪状态
python -m src.common.doctor           # 一键体检（包含 Agent 就绪检查）
```

实现文件：`detect.py`（槽位/API 解析）、`classify.py`（失败分类）、
`headless.py`（stdin / `{prompt_file}`、进程树清理）、`api.py`（OpenAI 兼容兜底）、
`routes.py`（主备路由与熔断）、`cli.py`（probe）。

## 1. 配置来源与优先级

```text
内置默认值 < config/config.local.json < .env / 环境变量
```

- **主 / 备 CLI**：任意本地命令行工具，不限定厂商。配置字段：

```json
{
  "agents": {
    "primary": { "name": "qoder", "executable": "<可执行文件或 PATH 命令名>",
                 "args": ["-p", "-w", "{repo}", "--output-format", "text",
                          "--permission-mode", "auto", "--no-session-persistence"] },
    "backup":  { "name": "codex", "executable": "<...>",
                 "args": ["-a", "never", "exec", "--sandbox", "workspace-write",
                          "--ephemeral", "--color", "never", "-"] },
    "api": { "enabled": false, "base_url": "", "model": "",
             "api_key_env": "LOCAL_STUDY_API_KEY", "timeout_sec": 3600 }
  }
}
```

`.env` 等价写法：

```text
LOCAL_STUDY_AGENT_PRIMARY=<可执行文件>
LOCAL_STUDY_AGENT_PRIMARY_NAME=<名称>
LOCAL_STUDY_AGENT_PRIMARY_ARGS=["-p","-w","{repo}","--output-format","text"]
LOCAL_STUDY_AGENT_BACKUP=<可执行文件>
LOCAL_STUDY_AGENT_BACKUP_NAME=<名称>
LOCAL_STUDY_AGENT_BACKUP_ARGS=[...]
LOCAL_STUDY_API_ENABLED=0
LOCAL_STUDY_API_BASE_URL=
LOCAL_STUDY_API_MODEL=
LOCAL_STUDY_API_KEY=
```

`args` 必须是 JSON 数组，支持两个占位符：

| 占位符 | 含义 |
| --- | --- |
| `{repo}` | 仓库根目录绝对路径 |
| `{prompt_file}` | 提示词临时文件路径 |

- 参数中**不出现** `{prompt_file}` 时，提示词经 **stdin** 传入；
- 出现 `{prompt_file}` 时，先把提示词写入临时文件，再执行命令；
- 提示词始终同时落盘到 `work/<id>/prompt.txt`，便于排障与复现。

### 内置示例（参数以本机 CLI 的 `--help` 为准）

| 工具 | args 示例 | 备注 |
| --- | --- | --- |
| `qoder` | `-p -w {repo} --output-format text --permission-mode auto --no-session-persistence` | stdin 传提示词 |
| `codex` | `-a never exec --sandbox workspace-write --ephemeral --color never -` | stdin 传提示词 |
| `claude` | `-p` | 以本机 help 为准；必要时用 `{prompt_file}` |
| `gemini` | `-p` | 以本机 help 为准；必要时用 `{prompt_file}` |
| 任意工具 | 自定义 | 必须：非交互、退出码表达成败、能读 stdin 或 `{prompt_file}` |

主备只是两个配置槽位：`name` 仅用于日志与回执，不参与能力判断。

## 2. 探测与就绪

1. 用 `common.toolchain.locate_executable` 定位可执行文件（绝对路径 → PATH）。
2. 只调用**只读**的登录 / 可用性状态命令（各 CLI 不同，以 `--help` 为准）；
   不读取、不打印、不转发任何凭据内容。
3. 记录 `{kind, source, ready, reason}`；未就绪时说明原因（未安装 / 未登录）。
4. 若主备都未就绪且 `agents.api.enabled = true` → 进入 API 兜底（见第 5 节）；
   否则阶段 3 阻断并提示人工处理。

## 3. 失败分类

| reason | 典型信号 | 调度含义 |
| --- | --- | --- |
| `quota_exhausted` | 额度耗尽 / 403 计费 / 余额不足 | **整轮熔断**主用后端，后续会话走备用 |
| `rate_limited` | 429 / too many requests | 当前会话可换备用；不熔断整轮 |
| `not_logged_in` / `auth_failed` | 401 / unauthorized / 登录过期 | 停止自动重试，提示人工登录 |
| `timeout` | 单回合超过 `per_item_timeout` | 仅当前会话可换备用；不熔断整轮 |
| `timeout_cleanup_failed` | 超时后进程树无法确认终止 | **阻断**：禁止换后端，避免双实例写同一会话 |
| `launch_failed` / `backend_unavailable` | 可执行文件起不来 | 可换备用 |
| `backend_failed` | 其余非零退出 | 可换备用 |
| `api_not_configured` | 启用了兜底但缺 base_url / model / 密钥环境变量 | 阻断并提示补配置 |
| `api_auth_failed` | 401 / 403 鉴权失败 | 阻断，不重试 |
| `api_rate_limited` | 429 | 本会话失败，可稍后重试 |
| `api_quota_exhausted` | 余额 / 配额耗尽 | 整轮停止 API 兜底 |
| `api_timeout` | 请求超时 | 本会话失败 |
| `api_bad_response` | 响应不符合交付契约 | 本会话失败，保留原始响应日志（脱敏） |

失败分类只依据退出码与 stdout/stderr / HTTP 状态码的模式识别；
日志中的令牌、Cookie 与 Authorization 头必须先脱敏。

## 4. 主备路由

```text
选中会话
  │
  ├─ 本轮已熔断主用？ ──是──▶ 尝试备用
  │
  ▼
调用主用（可轮换本地 profile）
  │
  ├─ 成功 ──▶ 结束
  ├─ quota_exhausted ──▶ 置整轮熔断；允许时改走备用
  ├─ timeout / launch 失败 / backend_failed ──▶ 改走备用（需前置校验）
  └─ auth 失败 / cleanup 失败 ──▶ 停止，不切换
        │
        ▼ 主备均不可用且 api.enabled
   API 兜底（单次、无会话状态）
```

备用调用前置校验（全部满足）：

1. 原素材仍存在，且未被移动 / 归档；
2. 当前 SHA-256 与会话记录一致；
3. `state/processed.json` 尚未收录该哈希；
4. 剩余预算 > 0；
5. 上一条失败不是 `timeout_cleanup_failed`。

备用每会话最多一次；备用也报 `quota_exhausted` 时同样置熔断，绝不循环互切。
**API 兜底只在本机没有任何可用 CLI Agent 时启用**，不作为普通失败后的静默切换。

## 5. OpenAI 兼容 API 兜底

仅当 `agents.api.enabled = true` 且主备 CLI 均未就绪时使用：

| 项 | 约定 |
| --- | --- |
| 端点 | `{base_url}/chat/completions`（OpenAI 兼容） |
| 认证 | `Authorization: Bearer <api_key_env 指向的环境变量>`；密钥不落盘、不写日志 |
| 请求 | `model` + 系统消息 + 用户消息（渲染后的完整提示词）；不带媒体文件 |
| 响应 | `choices[0].message.content` 必须是 JSON 对象：`{"markdown": "...", "tex": "..."}` |
| 落盘 | 由本地运行器写 `output/<prefix>/<id>/<stem>.md` 与 `.tex`，随后走正常编译与验收 |
| 超时 | `agents.api.timeout_sec`；超时按 `api_timeout` 处理 |

限制与风险：

- 首版为**单次生成**，不做多轮工具调用；超长讲义可能因上下文窗口被截断，
  应在日志中标记 `degraded: true`，不得伪装成完整成功。
- 启用后，**提示词文本（含转录与 OCR）会离开本机**，发送到使用者指定的端点；
  必须由使用者显式开启，且应自行确认端点与数据合规性。
- 媒体文件、原始音视频与 `inbox/` 内容**永远不随请求上传**。
- 未配置 `base_url` / `model` / 密钥环境变量时，视为未就绪并给出明确错误。

## 6. 执行细节（Windows 重点）

- **提示词传递**：stdin 或 `{prompt_file}`；stdout/stderr 重定向到临时文件，
  防止子进程继承管道导致超时后读挂。
- **超时终止**：`taskkill /PID <pid> /T /F` 终止进程树；无法确认终止时记
  `timeout_cleanup_failed` 并阻断。
- **退出码缺失按失败处理**，不进入交付校验。
- **无会话持久化**：使用各 CLI 的 ephemeral / no-session 参数，防止串讲污染。
- **低优先级**：整轮 BelowNormal，子进程继承。
- **日志**：提示词、stdout/stderr、回执全部写 `work/<id>/`；对外展示前脱敏。

## 7. 预算

| 参数 | 建议默认 | 说明 |
| --- | --- | --- |
| `per_item_timeout` | 10800 秒 | 单会话 Agent 回合上限 |
| `run_budget` | 19800 秒 | 整轮预算；到点不再开新回合 |
| `probe_timeout` | 10 秒 | 登录 / 可用性探测上限 |

预算耗尽属于可预期终止：记录 `budget_exhausted`，会话保留到下一轮，不算失败重试。

## 实现文件（已完成）

| 文件 | 职责 |
| --- | --- |
| `detect.py` | 主/备槽位解析、API 就绪判定、路由计划 |
| `classify.py` | CLI / API 失败分类（quota / rate / auth / timeout …） |
| `headless.py` | stdin 或 `{prompt_file}` 投喂、磁盘缓冲、进程树终止 |
| `api.py` | OpenAI 兼容 `/chat/completions`、JSON 交付契约解析 |
| `routes.py` | 主备轮换、quota 整轮熔断、cleanup 失败阻断 |
| `cli.py` | `probe` 子命令 |

测试：`python -m unittest tests.test_agent -v`。
