# inbox 标准契约

本文件定义 `inbox/<session_id>/` 的目录结构、字段语义与生命周期。
`src/session` 只会把符合本契约的目录视为待处理会话；不合规的目录会被标记为
`blocked` 并在运行日志中给出明确原因，不会被静默跳过。

## 1. 目录形态

```text
inbox/<session_id>/
├─ <media>.<ext>          恰好 1 个媒体文件（视频或纯音频）
├─ docs/                  可选：当堂课件 / 讲义 / 教材 PDF
│  ├─ slides.pdf          当堂课件或教师讲义（优先级：课堂实录 > 课件 > 教材）
│  └─ textbook.pdf        参考教材（只按页切片，禁止整本读取）
├─ meta.json              可选：会话元数据；缺省时全部使用默认值
└─ _archive/              运行期由阶段 5 创建；原素材归档处
```

约束：

1. **单会话单媒体**：一个目录只允许一个受支持的媒体文件。同一次课有多个机位或多个片段时，
   拆成多个 `session_id`，各自独立合成。
2. **`docs/` 可选**：纯音频会话通常没有课件；视频会话建议附上当堂讲义以提高笔记质量。
3. **`meta.json` 可选**：所有字段都有默认值；但建议至少填写 `title` 与 `domain`，
   避免笔记主题与学科插件走兜底推断。
4. **`_archive/` 不参与扫描**：阶段 0 扫描时必须忽略该子目录，避免把已归档素材重新入队。

## 2. session_id 命名

- 推荐格式：`YYYY-MM-DD_<slug>`，例如 `2026-03-05_la-12`。
- 允许字符：ASCII 字母、数字、`-`、`_`、`.`；不含空格与中文，避免 FFmpeg / TeX 路径转义问题。
- 同一 `session_id` 在整个 `inbox/` 下必须唯一。
- 该名称同时作为 `work/<session_id>/` 与 `output/<prefix>/<session_id>/` 的目录名。

## 3. 媒体格式

| 类型 | 扩展名（大小写不敏感） |
| --- | --- |
| 视频 | `mp4` `mkv` `mov` `avi` `webm` `flv` `wmv` `m4v` `mpeg` `mpg` `ts` |
| 纯音频 | `m4a` `mp3` `wav` `aac` `flac` `ogg` `opus` `wma` |

- 视频文件若没有音轨，阶段 2 直接失败并在 `extraction_report.json` 中记录原因，不会产出空笔记。
- 纯音频会话等价于 `meta.json` 中的 `audio_only: true`：跳过关键帧与 OCR，
  `slides_ocr.md` 固定写入「纯音频素材无板书帧。」，统计中 `frame_count = 0`。
- 不受支持的扩展名：会话标记 `blocked`，原因 `unsupported_media_extension`。

## 4. meta.json 字段

```json
{
  "schema_version": "1",
  "session_id": "2026-03-05_la-12",
  "title": "第12讲 特征值与对角化",
  "lecture_date": "2026-03-05",
  "section": "第3-4节",
  "domain": "math",
  "semester": "2026-2027-fall",
  "notes_prefix": "LA",
  "audio_only": false,
  "language": "zh",
  "slides": { "file": "docs/slides.pdf" },
  "textbook": { "file": "docs/textbook.pdf", "page_offset": 0 }
}
```

| 字段 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `schema_version` | string | `"1"` | 契约版本 |
| `session_id` | string | 目录名 | 与目录名不一致时以目录名为准并记录警告 |
| `title` | string | 从媒体文件名推断 | 讲次主题；用于笔记标题与短主题提炼 |
| `lecture_date` | string | 从文件名 / 文件修改时间推断 | `YYYY-MM-DD`；用于命名与清单 |
| `section` | string | 空 | 节次，如 `第3-4节`；无节次信息时留空 |
| `domain` | string | `"general"` | 学科插件：`math` / `physics` / `cs` / `humanities` / `general` |
| `semester` | string | 空 | 可选学期标识（如 `2026-2027-fall`）；原样透传到 `session_manifest.json`，供下游工作台路由到学期空间 |
| `notes_prefix` | string | `notes` | 笔记文件名前缀（建议 ≤ 8 个 ASCII 字符） |
| `audio_only` | bool | 按扩展名自动判断 | 显式强制纯音频链路 |
| `language` | string | `"zh"` | ASR 主语言提示 |
| `slides.file` | string | 空 | 课件的会话内相对路径 |
| `textbook.file` | string | 空 | 教材的会话内相对路径 |
| `textbook.page_offset` | int | `0` | 教材印刷页 = PDF 物理页 + offset |

未知字段一律保留并透传，不做报错；但不得写入任何个人身份信息。

### 4.1 预处理参数覆盖（`meta.preprocess`）

阶段 2 的参数默认来自 `config/config.local.json` 的 `preprocess` 段与环境变量；
单个会话可在 `meta.json` 中用同名字段覆盖（仅白名单字段生效，其余忽略）：

```json
{
  "preprocess": {
    "whisper_language": "zh",
    "whisper_gpu": "0",
    "whisper_vad": false,
    "transcribe_workers": 2,
    "frame_interval": 60,
    "glossary": "本讲专有名词表（≤ 220 字符）"
  }
}
```

常用字段：`whisper_language`、`whisper_gpu`、`whisper_vad`、
`transcribe_workers`、`transcribe_chunk_seconds`、`frame_interval`、
`scene_threshold`、`ocr_crop`、`ocr_min_confidence`、`dedupe_hamming`、
`dedupe_pixel_delta`、`glossary`、`initial_prompt`。完整列表见
[src/preprocess/README.md](../src/preprocess/README.md)。

运行示例：

```powershell
python -m src.preprocess extract inbox/<session_id> --work-root work --json
python -m src.preprocess extract inbox/<session_id> --audio-only --force
```

`--audio-only` 会强制视频素材也走纯音频链路（`frame_count = 0`）；
`--work-root` 覆盖默认的 `work/`；`--force` 忽略提取报告缓存。

完整流水线（v0.1）：

```powershell
python -m src.session run inbox/<session_id>
python -m src.session batch --max-sessions 2 --budget-minutes 60
```

阶段 2.5 与课后任务 sidecar：

```powershell
python -m src.context build inbox/<session_id> --work-root work --json
python -m src.tasks extract inbox/<session_id> --work-root work --json
```

## 5. 生命周期

```text
inbox/<id>/<media>                     阶段 0 发现，等待排队
        ↓ 阶段 2–4 完成（编译可降级）
inbox/<id>/_archive/<media>            阶段 5 可选迁移原素材（SHA-256 复核，绝不覆盖）
work/<id>/                             中间产物（含 session_report.json），保留供追溯
output/<prefix>/<id>/                  笔记源文件、PDF、tasks 与 session_manifest.json
state/processed.json                   追加 archived 记录
```

阶段 5 的硬性规则（v0.1）：

1. **只移动、不删除**：任何情况下都不得物理删除原素材。
2. **文本优先**：Markdown 与 `.tex` 齐全即可归档；PDF 编译失败不阻断归档，
   在 `session_manifest.json` 中如实记录 `compile.status`。
3. **同名冲突**：`_archive/` 中已存在同名文件时先比 SHA-256；
   相同则跳过并视为已处理，不同则追加短哈希后缀，严禁覆盖。
4. **幂等**：同一 `session_id` + 内容哈希已有 `archived` 记录且清单存在时，
   视为已完成并跳过。

## 6. 校验清单（阶段 0 必检）

- [ ] 目录位于 `inbox/` 第一层，且不是 `_archive`、不以 `.` 开头。
- [ ] `inbox/<id>/` 下（不含 `docs/`、`_archive/`）恰好一个受支持媒体文件。
- [ ] `session_id` 字符集合规，且与 `work/`、`output/` 中已有目录不冲突。
- [ ] `meta.json` 若存在，必须是合法 UTF-8 JSON；解析失败标记 `blocked`。
- [ ] `slides.file` / `textbook.file` 若填写，必须位于本会话目录内且真实存在。
- [ ] 媒体 SHA-256 不在 `state/processed.json` 的 `archived` 记录中。

## 7. 产物目录（与 inbox 对齐）

```text
work/<session_id>/
├─ transcript.json / transcript.md / transcript.srt
├─ frames/  frames_overview_*.jpg  slides_ocr.md
├─ extraction_report.json
├─ context_bundle.md            （阶段 2.5）
├─ context_report.json          （阶段 2.5 警告与统计）
├─ session_report.json          （阶段 0–5 各阶段结果与降级信息）
├─ tasks.json / tasks.md        （课后任务 sidecar，规范名）
└─ lecture_tasks.json / .md     （兼容别名，内容一致）

output/<prefix>/<session_id>/
├─ <stem>.md
├─ <stem>.tex
├─ <stem>.docx                                  （可选）
├─ <stem>.log                                   （阶段 4 编译日志，必须保留）
├─ assets/                                       （笔记引用的板书截图）
├─ PDF/<stem>.pdf                               （编译成功时的成品）
├─ tasks.json / tasks.md                        （课后任务 sidecar）
├─ extraction_report.json / export_report.json  （阶段报告）
├─ context_bundle.md                            （阶段 2.5 上下文包）
└─ session_manifest.json                        （下游工作台稳定接口）
```

`prefix` 来自 `meta.notes_prefix`（缺省 `notes`），
清单字段规范见 [src/archive/README.md](../src/archive/README.md)。
