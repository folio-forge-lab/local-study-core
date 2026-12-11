# src 模块契约总览

本目录按现有离线处理链路的**阶段顺序**划分模块。每个模块只通过文件系统中的
约定产物通信，不共享隐式内存状态；任何一步失败都必须留下可判读的报告文件。

> 当前状态：v0.1 全链路已实现并通过单元测试——
> `common`（含 `doctor`）、`preprocess`、`context`、`agent`、`tasks`、
> `synthesize`、`export`、`archive`、`session` 均可用。

## 1. 阶段与模块

| 阶段 | 模块 | 职责 | 输入 | 输出 |
| --- | --- | --- | --- | --- |
| 0 | [session/](session/README.md) | 扫描 `inbox/`、分类、哈希去重、排队、预算、单实例锁（✅ 已实现） | `inbox/`、`state/` | 本轮队列计划、`state/session_state.json` |
| 2 | [preprocess/](preprocess/README.md) | 音轨分段 ASR、关键帧抽取与去重、本地 OCR（✅ 已实现） | 单个媒体文件 | `work/<id>/` 全套提取产物 + `extraction_report.json` |
| 2.5 | [context/](context/README.md) | ASR 轴压缩、板书 OCR 邻帧去重、教材 PDF 页码切片（✅ 已实现） | 阶段 2 产物 + `docs/*.pdf` | `work/<id>/context_bundle.md` |
| 3 | [synthesize/](synthesize/README.md) | 渲染会话提示词、约束产物命名、校验 Agent 交付（✅ 已实现） | 上下文包 + 模板 + 路由信息 | `output/<prefix>/<id>/<stem>.md/.tex` + `assets/` |
| — | [agent/](agent/README.md) | 本机 CLI Agent 探测、无头调用、主备切换、API 兜底（✅ 已实现） | 渲染后的提示词 + 路由配置 | 运行回执（stdout/stderr 日志、退出码、失败原因） |
| 4 | [export/](export/README.md) | TeX 清洗、两遍 XeLaTeX、PDF 与日志验收（✅ 已实现） | `<stem>.tex` | `output/<prefix>/<id>/PDF/<stem>.pdf` + `<stem>.log` |
| 5 | [archive/](archive/README.md) | 成品验收、原素材归档、`session_manifest.json`（✅ 已实现） | 阶段 2–4 全部产物 + 原素材 | `output/<prefix>/<id>/` + `state/processed.json` |
| 侧链 | [tasks/](tasks/README.md) | 从逐字稿抽取课后任务 sidecar（✅ 已实现） | `transcript.json` | `tasks.json/.md`（+ 兼容别名 `lecture_tasks.*`） |
| 公共 | [common/](common/README.md) | 配置 / .env、Python/FFmpeg/Whisper 探测、哈希、原子写、锁、日志（✅ 已实现） | 本机环境 | 能力报告与可复用的基础函数 |

## 2. 全局约定

### 2.1 路径与目录

- 运行期所有路径使用**绝对路径**；仓库内文档与模板使用 `<repo>`、
  `<session_id>`、`<stem>` 等占位符。
- 输入只读区域：`inbox/<id>/`（阶段 5 移动原素材除外）。
- 中间产物：`work/<id>/`，可随时删除重建。
- 成品：`output/<prefix>/<session_id>/`，可删除后由前序阶段重建。
- 运行状态：`state/`，包含队列、会话状态与已处理清单。

### 2.2 幂等与缓存

- 提取缓存键：`源文件 SHA-256` + `ASR 指纹（引擎 / 模型 / 语言 / 分段 / VAD / 提示词）`
  + `抽帧与 OCR 参数`。键一致且产物完整时直接复用。
- 归档幂等键：`original_sha256`。原路径消失且清单已有同哈希 `archived` 记录时跳过。
- 任何阶段重跑不得覆盖不同哈希的同名产物；冲突时追加短哈希后缀。

### 2.3 失败语义

- 每个阶段结束时必须写出机器可读报告（阶段 5 写清单），失败时写明：
  `stage`、`reason`、`session_id`、`retryable`、`blocking`。
- 子进程退出码缺失按失败处理，不得当作成功继续。
- 不允许「退出码 0 但什么都没产出」：交付验收以产物文件为准，不以进程退出码单独判定。

### 2.4 并发与资源

- 整条管线一次只处理一个会话（CLI Agent 回合是独占资源）。
- 转写阶段允许并发 worker；GPU 推理必须单卡独占（跨进程租约）。
- 所有会写同一状态文件的进程必须持有单实例文件锁。

## 3. 数据流图（文件级）

```text
inbox/<id>/media ──▶ transcript.json ──▶ context_bundle.md ──▶ <stem>.md/.tex
        │                  │                     │                    │
        │                  ├─ transcript.srt     ├─ frames_overview   ▼
        │                  └─ transcript.md      └─ slides_ocr.md   PDF/<stem>.pdf
        │                                                              │
        └──────────────── 阶段 5 归档 ◀───────────────────────────────┘
                                   │
                                   ├─ output/<prefix>/<id>/session_manifest.json
                                   └─ state/processed.json
```

`extraction_report.json` 是阶段 2 的唯一权威报告；`context_bundle.md` 是阶段 3 的唯一
阅读入口（原始帧与转录仍然保留，供按时间戳回查）。
