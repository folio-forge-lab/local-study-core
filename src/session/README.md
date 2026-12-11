# session · 阶段 0–5 全链路编排（已实现）

串联 `extract → tasks → context → synthesize → export → archive`，
支持单会话运行与 `inbox/` 批量扫描；批量具备单实例锁、数量上限、墙钟预算与
会话级异常隔离。

```powershell
# 单会话
python -m src.session run inbox/<session_id>

# 批量（也可用 python -m src batch）
python -m src.session batch
python -m src.session batch --max-sessions 2 --budget-minutes 60 --oldest-first
```

## 单会话流程

| 阶段 | 模块 | 失败处理 |
| --- | --- | --- |
| 0 扫描 / 幂等 | archive 状态 | 已归档会话直接 `skipped` |
| 2 提取 | `src/preprocess` | 失败即终止本会话 |
| 侧链 任务 | `src/tasks` | 失败降级为空列表并警告，继续 |
| 2.5 上下文 | `src/context` | 失败即终止（无上下文不合成） |
| 3 合成 | `src/synthesize` | 失败即终止（无文本产物不归档） |
| 4 编译 | `src/export` | 失败只降级：保留 `.tex`，继续归档 |
| 5 归档 | `src/archive` | 失败标记本会话失败 |

- 每个阶段的结果写入 `work/<session_id>/session_report.json`；
- 编译失败不丢弃文本讲义，`degraded=true` 且清单 `compile.status` 如实记录；
- 输出布局：`output/<prefix>/<session_id>/`。

## 批量队列

1. 扫描 `inbox/` 第一层目录（忽略 `.` 前缀与 `_archive`）；
2. 校验 `session_id`、`meta.json`、媒体文件；损坏会话进入 `blocked`，不中断整批；
3. 已处理（`session_id + sha256` 且清单存在）进入 `skipped`；
4. 按课节日期排序（默认最新优先，`--oldest-first` 反转）；
5. 数量上限 `session.max_sessions_per_run`（默认 4）与墙钟预算
   `session.budget_minutes`（默认 330）双闸门；超限进入 `deferred` 留待下轮；
6. 每个会话独立 try/except，任何异常只记入结果，不终止队列；
7. 汇总写入 `state/session_state.json`。

## 并发与预算

- 单实例锁：`session.lock_file`（默认 `state/session.lock`）；
  批量与单会话共用同一把锁，锁被占用时安静退出（退出码 0）。
- 单会话回合超时取 `agents.per_item_timeout` 与剩余预算的较小值。
- 预算耗尽属于正常结束，不记失败。

## CLI 参数

| 命令 | 关键参数 |
| --- | --- |
| `run` | `--config` `--work-root` `--output-root` `--force` `--audio-only` `--no-quarantine` `--build-compendium` `--json` |
| `batch` | 同上，另加 `--inbox` `--max-sessions` `--budget-minutes` `--oldest-first` |

`--build-compendium`：归档成功后对本轮涉及的 `notes_prefix` 调用
`src.export.compendium`，覆盖更新 `output/<prefix>/_compendium/` 下的合订本；
单会话失败或合订本失败只记录在结果中，不影响其余会话。

## 状态文件

| 文件 | 内容 |
| --- | --- |
| `state/processed.json` | 归档幂等记录（见 archive README） |
| `state/session_state.json` | 最近一批的选择 / 阻断 / 跳过 / 留待结果 |
| `state/session.lock` | 单实例锁 |

测试：`python -m unittest tests.test_session -v`（含端到端、批量隔离、上限、预算与锁）。
