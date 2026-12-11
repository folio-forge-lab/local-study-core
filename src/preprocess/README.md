# preprocess · 阶段 2：媒体提取（音轨 / ASR / 关键帧 / OCR）

把单个媒体文件提取成**可回查、可缓存**的学习素材：转录稿、关键帧、板书 OCR 与
提取报告。本模块不调用任何网络服务，ASR 使用本地 whisper.cpp，OCR 使用本地
rapidocr（onnxruntime）。

> **实现状态：已实现并通过单元测试。** 入口：
>
> ```powershell
> python -m src.preprocess extract inbox/<session_id> --work-root work --json
> python -m src.preprocess extract inbox/<session_id> --audio-only --force
> python -m src.preprocess doctor --json
> ```
>
> 所有路径与参数来自 `config/config.local.json`、`.env` 或会话 `meta.json`，
> 代码中不写死任何盘符、课程名或机构标识。视频 / 纯音频双模式共用同一条链路。

## 输入

| 项 | 说明 |
| --- | --- |
| 媒体文件 | 视频或纯音频；视频必须含音轨 |
| `whisper_model` | 本地 ggml/gguf 模型路径（必填） |
| `whisper_language` | 默认 `zh`；简体提示词，Windows 下对识别文本做简体规范化 |
| VAD | 默认开启 Silero VAD；模型未配置时自动关闭并写入警告 |
| `transcribe_chunk_seconds` | 默认 1200 秒；16 kHz 单声道 PCM 分段 |
| `transcribe_workers` | 默认 4；GPU 模式强制 1 |
| `frame_interval` | 周期兜底抽帧，默认 90 秒 |
| `scene_threshold` | 场景切换阈值，默认 0.20 |
| `ocr_crop` | OCR 裁切比例 `left,top,width,height`，默认 `0,0,1,1` |
| `ocr_min_confidence` | 默认 0.25 |
| `dedupe_hamming` | 周期帧 dHash 汉明距离阈值，默认 1 |
| `dedupe_pixel_delta` | 周期帧平均像素差阈值，默认 0.35 |
| `force` | 忽略提取报告缓存强制重算（分段级 SRT 指纹缓存仍生效） |

参数覆盖优先级：内置默认值 < `config.local.json` 的 `preprocess` 段 <
会话 `meta.json` 的 `preprocess` 段（仅白名单字段）< CLI 开关（`--audio-only` /
`--work-root` / `--force` / `--keep-work`）。未知 meta 字段被忽略。

支持的元数据覆盖字段（`meta.preprocess`）：
`whisper_language`、`whisper_gpu`、`whisper_device`、`whisper_vad`、
`whisper_vad_threshold`、`whisper_vad_min_speech_sec`、
`whisper_vad_min_silence_sec`、`whisper_no_speech_threshold`、
`transcribe_workers`、`transcribe_chunk_seconds`、`transcribe_timeout_sec`、
`frame_interval`、`scene_threshold`、`ocr_crop`、`ocr_min_confidence`、
`dedupe_hamming`、`dedupe_pixel_delta`、`glossary`、`initial_prompt`。

## 输出（`work/<session_id>/`）

| 产物 | 内容 |
| --- | --- |
| `transcript.json` | 权威转录数据，见下方 schema |
| `transcript.md` | 按 10 分钟窗口分组的可读转录稿 |
| `transcript.srt` | 标准字幕 |
| `frames/frame_XXXX_MMmSSs.jpg` | 去重后的关键帧（编号 + 时间戳命名） |
| `frames_overview_NN.jpg` | 每 24 张一页的带标签总览图 |
| `slides_ocr.md` | 每帧 OCR 文本汇总（含置信度与「以原始帧为准」提示） |
| `extraction_report.json` | 阶段 2 唯一权威报告 |

`transcript.json` 核心结构：

```json
{
  "schema_version": "1.0",
  "source_video": "<绝对路径>",
  "generated_at": "2026-03-05T23:45:00",
  "transcription": {
    "fingerprint": "<缓存指纹>",
    "engine": "whisper.cpp",
    "model": "<模型路径>",
    "language": "zh",
    "chunk_seconds": 1200,
    "chunks": 3,
    "workers": 4,
    "gpu_active": false,
    "vad": { "enabled": true },
    "offset_strategy": "source_start_plus_index_times_chunk_seconds"
  },
  "segments": [
    { "id": 1, "start": 0.0, "end": 3.2,
      "start_time": "00:00:00", "end_time": "00:00:03", "text": "…" }
  ]
}
```

`extraction_report.json` 核心字段：

```json
{
  "ok": true,
  "task": "extract",
  "mode": "extract-only",
  "input": { "video": "<绝对路径>", "size_bytes": 0, "sha256": "<64 hex>" },
  "output": {
    "directory": "work/<session_id>",
    "transcript_md": "…", "transcript_json": "…", "transcript_srt": "…",
    "slides_ocr_md": "…", "frames_dir": "…",
    "overview_sheets": ["frames_overview_01.jpg"],
    "context_bundle": "…"
  },
  "transcription": { "…": "同 transcript.json 的 transcription 段" },
  "stats": {
    "transcript_segments": 0, "transcript_chars": 0,
    "candidates": 0, "kept": 0, "duplicates": 0,
    "scene_frames": 0, "periodic_frames": 0
  },
  "frames": [ { "index": 1, "time_sec": 12.3, "timestamp": "00:00:12",
                "path": "frames/frame_0001_00m12s.jpg",
                "kind": "scene", "scene_score": 0.31,
                "ocr_lines": ["…"], "ocr_text": "…",
                "ocr_mean_confidence": 0.9 } ],
  "warnings": [],
  "skipped": [],
  "cache_hit": false
}
```

## 关键算法与规则

### 1. 音轨分段与指纹缓存

- 提取 `16 kHz / 单声道 / pcm_s16le` 音轨，按 `transcribe_chunk_seconds` 切段。
- 缓存指纹 = 源 SHA-256 + 模型 + 语言 + 分段长度 + VAD 参数 + 术语提示词。
  指纹一致且 `transcript.json` 完整 → 直接复用，不重新解码。
- 分段级缓存：已有 `chunk_XXX.srt` 且指纹未变时跳过该段的模型推理。
- **时间戳必须真实**：合并时用「源音轨起始时间 + 段序号 × 分段长度」映射回原轴；
  如果抽帧时间戳与场景分数数量不一致，直接失败，禁止伪造时间戳。

### 2. 关键帧抽取

- FFmpeg 滤镜同时做两件事：`isnan(prev_selected_t)` 起首帧、
  周期兜底（`t - prev_selected_t >= interval`）与场景切换（`scene > threshold`）。
- 产出 `candidate_*.jpg` 与每帧的 `pts_time`、`lavfi.scene_score`。

### 3. 关键帧去重（核心）

- 每帧生成两种签名：灰度裁切后缩到 `64×36` 的像素矩阵，与 `17×16` dHash
  （256 bit）。
- **场景帧始终保留**，只对 `kind == "periodic"` 的周期帧去重。
- 周期帧与最近 4 个周期锚点比较：`汉明距离 <= dedupe_hamming`
  **且** `平均绝对像素差 <= dedupe_pixel_delta` → 判重删除。
- 去重后为空 → 整体失败（不允许产出空帧集）。
- 该策略允许「文字相同但公式已变」的画面通过（像素差会拉开），
  避免把换了公式的黑板帧误删。

### 4. OCR

- 对去重后的帧按 `ocr_crop` 裁切，本地 rapidocr 识别；
  低于 `ocr_min_confidence` 的文本丢弃。
- 文本按「行簇 + 横向位置」排序后写入每帧的 `ocr_lines`。
- `slides_ocr.md` 必须带免责提示：OCR 对手写数学符号可能误识别，
  定义 / 定理 / 矩阵与上下标以原始关键帧为准。

### 5. 纯音频模式

- `audio_only` 或音频扩展名 → 跳过抽帧、去重与 OCR。
- `slides_ocr.md` 固定写「纯音频素材无板书帧。」；
  `stats` 中 `candidates/kept/duplicates/scene_frames/periodic_frames` 全部为 0。
- 下游阶段 5 的「板书帧保留」检查按「本无帧可留」通过，不得因此阻断归档。

### 6. 缓存复用

- 缓存键 = 源路径 + 大小 + SHA-256 + 产物完整性（transcript / frames / OCR / 报告）。
- 命中时刷新 `context_bundle` 并返回 `cache_hit: true`；
  不重跑 ASR、抽帧与 OCR。

## 失败模式

| 症状 | 处理 |
| --- | --- |
| 无音轨 | 失败，报告写明「输入没有可转录的音轨」 |
| ASR 结果为空 | 失败，但保留已抽出的关键帧供排查 |
| 时间戳 / 场景分数数量不一致 | 失败，拒绝伪造 |
| 缺 rapidocr 依赖 | 失败，提示安装本地 OCR 依赖 |
| 去重后帧为空 | 失败 |

## 实现文件

| 文件 | 职责 |
| --- | --- |
| `extract.py` | 会话发现、媒体校验、双模式编排、缓存、报告落盘 |
| `transcribe.py` | whisper-cli 调用、VAD、GPU 租约、指纹缓存、时间轴合并、转录稿写出 |
| `frames.py` | 候选抽帧、dHash + 像素差去重、总览图 |
| `ocr.py` | RapidOCR 识别与 `slides_ocr.md` 汇总 |
| `report.py` | `extraction_report.json` 写入与缓存校验 |
| `params.py` | 配置 / meta 参数合并与校验、纯音频 / 视频后缀表 |
| `media.py` | FFmpeg / ffprobe 定位、命令执行、WAV 时长 |
| `cli.py` | `extract` / `doctor` 子命令 |

测试：

```powershell
python -m unittest tests.test_preprocess -v
```

覆盖：参数校验、SRT 往返、分段偏移合并、帧去重、纯音频编排与缓存命中、
多媒体 / 非法会话名拒绝。
