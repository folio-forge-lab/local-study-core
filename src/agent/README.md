# agent · 本机 CLI Agent 探测与主备调度

把渲染好的提示词交给**本机已安装并已登录**的 CLI Agent 无头执行，并对失败做
分类与主备切换。本模块不实现登录、不保存令牌、不发起任何网络请求；
认证状态完全属于使用者与本机 CLI 自身。

## 输入

| 项 | 说明 |
| --- | --- |
| 提示词 | 由 [synthesize](../synthesize/README.md) 渲染，经 **stdin** 传入 |
| 工作目录 | 仓库根目录（Agent 按提示词中的绝对路径写产物） |
| 路由配置 | 主用后端、备用后端、每回合超时、整轮预算、本地 profile 列表 |
| 会话前置校验 | 原素材仍在、未归档、哈希未变、清单未收录、剩余预算 > 0 |

## 输出

运行回执（JSON，写入 `work/<id>/agent_receipt.json`）：

```json
{
  "backend": "primary",
  "profile": "default",
  "exit_code": 0,
  "reason": "",
  "started_at": "2026-03-05T20:10:00",
  "elapsed_sec": 0,
  "timed_out": false,
  "cleanup_failed": false,
  "stdout_log": "work/<id>/agent_stdout.log",
  "stderr_log": "work/<id>/agent_stderr.log",
  "fallback_used": false
}
```

## 1. 支持的 CLI 形态

后端以 `kind` 区分，探测顺序 = 主用 → 备用（均只查本机）：

| kind | 探测方式 | 无头调用（提示词走 stdin） |
| --- | --- | --- |
| `qoder` | PATH 中的 `qoder` / `qodercli`；或部署者指定的绝对路径 | `qodercli -p -w <repo> --output-format text --permission-mode auto --no-session-persistence` |
| `codex` | PATH 中的 `codex.exe`；或 AppX 包 `OpenAI.Codex` 安装目录下 `app\resources\codex.exe` | `codex -a never exec --sandbox workspace-write --ephemeral --color never -` |
| `generic` | 部署者配置的绝对路径与参数模板 | 任何「从 stdin 读提示词、按退出码表达成败」的 CLI |

探测只做三件事：

1. 定位可执行文件（PATH → 常见安装目录 → 配置覆盖）。
2. 调用其**只读**的登录 / 可用性状态命令（具体子命令以本机 CLI 的 help 为准），
   不读取、不打印任何凭据内容。
3. 记录 `{kind, source, ready, reason}`；`ready=false` 时不发起正式回合。

## 2. 失败分类

| reason | 典型信号 | 调度含义 |
| --- | --- | --- |
| `quota_exhausted` | 额度耗尽 / 403 计费 / 余额不足 / 限流持续 | **整轮熔断**主用后端，后续会话直接走备用 |
| `rate_limited` | 429 / too many requests | 当前会话可换备用；不熔断整轮 |
| `not_logged_in` / `auth_failed` | 401 / unauthorized / 登录过期 | 停止自动重试，提示人工完成 CLI 登录 |
| `timeout` | 单回合超过 `per_item_timeout` | 仅当前会话可换备用；不熔断整轮 |
| `timeout_cleanup_failed` | 超时后进程树无法确认终止 | **阻断**：不允许换后端，避免双实例并发写同一会话 |
| `launch_failed` / `backend_unavailable` | 可执行文件起不来 | 可换备用 |
| `backend_failed` | 其余非零退出 | 可换备用 |

失败分类只依据退出码与 stdout/stderr 的**模式识别**；日志中涉及的敏感片段
必须先脱敏再展示，判错时保留原文到本地日志（不入库）。

## 3. 主备路由规则

```text
选中会话
  │
  ├─ 本轮已熔断主用？ ──是──▶ 直接调用备用
  │
  ▼ 否
调用主用（依次尝试本地 profile）
  │
  ├─ 成功 ──▶ 结束
  ├─ quota_exhausted ──▶ 置整轮熔断；若允许则改走备用
  ├─ timeout / launch 失败 / backend_failed ──▶ 改走备用（需满足下方前置校验）
  └─ auth 失败 / cleanup 失败 ──▶ 停止，不切换
```

备用调用前置校验（全部满足才允许切换）：

1. 原素材仍存在，且未被移动 / 归档；
2. 当前 SHA-256 与会话记录一致；
3. `state/processed.json` 尚未收录该哈希；
4. 剩余预算 > 0；
5. 上一条失败不是 `timeout_cleanup_failed`（进程树未确认终止时禁止并发）。

备用每会话最多一次；备用也报 `quota_exhausted` 时同样置熔断，绝不循环互切。

## 4. 执行细节（Windows 重点）

- **提示词走 stdin**：避免命令行长度上限与转义问题；stdout/stderr 重定向到
  临时文件，防止子进程继承管道导致超时后读挂。
- **超时终止**：`taskkill /PID <pid> /T /F` 终止整棵进程树；
  无法确认终止时记 `timeout_cleanup_failed` 并阻断。
- **退出码缺失按失败处理**，不进入交付校验。
- **不持久化会话**：始终使用「无会话 / ephemeral」参数，防止上一讲上下文污染下一讲。
- **低优先级**：整轮进程使用 BelowNormal，子进程继承，避免挤压同机其他任务。
- **日志**：提示词落盘到 `work/<id>/prompt.txt`；stdout/stderr 落盘到
  `work/<id>/agent_*.log`；对外展示前统一走脱敏。

## 5. 本地 profile 轮换

- 若本机存在多个相互隔离的 CLI 配置（profile），按顺序在同一后端内重试；
- profile 以**环境目录 / 环境变量前缀**隔离，互不读取对方凭据；
- 全部 profile 失败才对外报告后端失败；
- 本仓库不创建、不复制、不读取任何 profile 内的令牌文件。

## 6. 预算

| 参数 | 建议默认 | 说明 |
| --- | --- | --- |
| `per_item_timeout` | 10800 秒 | 单个会话的 Agent 回合上限（含精读与写作） |
| `run_budget` | 19800 秒 | 整轮预算；到点不再开启新回合 |
| `probe_timeout` | 10 秒 | 登录 / 可用性探测上限 |

预算耗尽属于可预期终止：记录 `budget_exhausted`，会话保留到下一轮，不算失败重试。

## 规划文件（尚未实现）

- `detect.py`：CLI 定位与登录状态探测。
- `classify.py`：失败原因分类（正则表集中维护）。
- `headless.py`：stdin 传参、超时终止、日志采集、回执。
- `routes.py`：主备策略、整轮熔断、前置校验。
- `profiles.py`：本地 profile 枚举与隔离调用。
