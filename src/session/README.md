# session · 阶段 0：会话扫描与调度

负责把 `inbox/` 中的人类输入翻译成本轮的**确定性执行计划**，并在整轮运行期间
持有单实例锁。本模块不解析媒体内容，只做分类、去重、排序与预算。

## 输入

| 来源 | 说明 |
| --- | --- |
| `inbox/<session_id>/` | 会话目录，契约见 [docs/inbox-contract.md](../../docs/inbox-contract.md) |
| `state/processed.json` | 已处理清单，提供 `archived` 记录的 `original_sha256` 集合 |
| `state/session_state.json` | 上次运行水位、失败重试计数、blocked 原因 |
| 运行参数 | 单轮会话上限、墙钟预算、置顶会话、最旧优先开关、纯音频强制开关 |

## 输出

1. **队列计划**（stdout JSON + `state/session_state.json`）：

```json
{
  "generated_at": "2026-03-05T23:30:00",
  "budget_minutes": 330,
  "max_sessions": 4,
  "selected": [
    {
      "session_id": "2026-03-05_la-12",
      "media_path": "inbox/2026-03-05_la-12/lecture12.mp4",
      "media_kind": "video",
      "sha256": "<64 hex>",
      "priority": 0,
      "pinned": false
    }
  ],
  "deferred": ["2026-03-04_cs-07"],
  "blocked": [
    { "session_id": "2026-03-01_bad", "reason": "multiple_media_files" }
  ]
}
```

2. **blocked 原因**（写入计划与日志）：`multiple_media_files`、`no_media_file`、
`unsupported_media_extension`、`invalid_meta_json`、`meta_path_escape`、
`already_processed`、`session_id_invalid`。

## 关键规则

1. **扫描范围**：仅 `inbox/` 第一层目录；忽略 `.` 前缀目录与 `_archive/`。
2. **分类**：按扩展名判定 `video` / `audio`；`meta.json` 的 `audio_only: true`
   可把视频强制降级为纯音频链路。
3. **去重**：流式计算媒体 SHA-256（大文件不整读进内存）。
   哈希出现在清单 `archived` 记录中 → `already_processed`，不重复处理。
4. **只收集、后排队**：先扫描完全部课程/会话，再统一按全局上限分配名额，
   避免第一个目录吃满预算。
5. **排序**：置顶会话 > 课节日期（默认最新优先；`oldest_first` 时最早优先）> 目录名。
6. **预算**：`max_sessions_per_run`（默认 4）与 `budget_minutes`（默认 330）双闸门；
   到点不再开启新会话，剩余进入 `deferred`。
7. **单实例锁**：`state/session.lock` 独占；锁被占用时以退出码 0 安静退出，
   不排队、不发通知。
8. **低优先级**：Windows 下整轮以 BelowNormal 启动，子进程继承；
   设置失败只记警告，不阻断。
9. **一回合一会话**：队列串行执行；每个会话交给 `synthesize` 时必须是独立的
   Agent 回合，禁止把多个会话打包进同一回合。

## 失败与重试

- 单个会话失败不终止整轮；记录 `attempts` 与 `last_reason`，下轮按策略重试。
- `blocked` 状态不自动重试，需用户修正目录结构或 `meta.json` 后人工清除。
- 失败会话不占用预算名额之外的任何全局熔断状态（额度熔断由
  [agent](../agent/README.md) 管理）。

## 规划文件（尚未实现）

- `scan.py`：目录扫描、扩展名分类、meta 解析与校验。
- `queue.py`：全局排序、置顶、预算分配。
- `state.py`：`processed.json` / `session_state.json` 的原子读写与迁移。
- `runner.py`：单实例锁、阶段编排、失败记录。
