# common · 公共能力与环境探测

为其他模块提供统一的本机工具链探测、哈希、文件锁、日志与编码处理。
所有探测均为只读，不安装软件、不修改 PATH、不访问网络。

## 1. 工具链探测契约

| 能力 | 探测方式 | 失败后果 |
| --- | --- | --- |
| Python | 必须是**真实解释器**：跳过 `%LOCALAPPDATA%\Microsoft\WindowsApps\python*.exe` 商店占位符；`sys.version_info >= (3, 10)` | 阻断全部阶段 |
| FFmpeg / ffprobe | PATH 或 `LOCAL_STUDY_FFMPEG` / `LOCAL_STUDY_FFPROBE`；执行 `-version` | 阻断阶段 2 |
| whisper.cpp | `whisper-cli` 或 `LOCAL_STUDY_WHISPER_CLI`；模型文件 `LOCAL_STUDY_WHISPER_MODEL` | 阻断阶段 2 |
| Silero VAD 模型 | `LOCAL_STUDY_WHISPER_VAD`（可选；缺失时关闭 VAD 并警告） | 降级 |
| Poppler | `pdftotext` / `pdftoppm` 或 `LOCAL_STUDY_POPPLER_BIN` | 阶段 2.5 教材切片降级 |
| 本地 OCR | `import rapidocr_onnxruntime` | 视频会话阻断阶段 2；纯音频不受影响 |
| XeLaTeX | `xelatex -version` 或部署者提供的编译入口 | 阻断阶段 4 |
| CLI Agent | 见 [agent](../agent/README.md) | 阻断阶段 3 |

探测结果输出为能力报告（stdout JSON + `state/toolchain.json`），
字段固定：`{name, found, source, version, ok, detail}`。
报告中不得出现凭据、令牌或个人信息。

## 2. 环境变量（统一口径）

| 变量 | 用途 |
| --- | --- |
| `LOCAL_STUDY_ROOT` | 仓库根目录（默认取本模块上两级） |
| `LOCAL_STUDY_PYTHON` | 真实 Python 解释器绝对路径 |
| `LOCAL_STUDY_FFMPEG` / `LOCAL_STUDY_FFPROBE` | FFmpeg 可执行文件 |
| `LOCAL_STUDY_WHISPER_CLI` | whisper.cpp 的 `whisper-cli` |
| `LOCAL_STUDY_WHISPER_MODEL` | ggml/gguf 模型路径 |
| `LOCAL_STUDY_WHISPER_VAD` | Silero VAD 模型路径（可选） |
| `LOCAL_STUDY_WHISPER_GPU` | `auto` / `0` / `1` |
| `LOCAL_STUDY_POPPLER_BIN` | Poppler `bin/` 目录 |
| `LOCAL_STUDY_XELATEX` | XeLaTeX 可执行文件或编译入口 |
| `LOCAL_STUDY_AGENT_PRIMARY` | 主用 CLI Agent 可执行文件 |
| `LOCAL_STUDY_AGENT_BACKUP` | 备用 CLI Agent 可执行文件 |
| `LOCAL_STUDY_PRIVACY_RULES` | 隐私规则文件（默认 `E:\.secrets\privacy_patterns.txt`） |

变量未设置时按探测顺序回退；探测失败立即报错并给出安装提示，
不得静默使用错误解释器或替代工具。

## 3. 其他公共能力

### 哈希

- 大文件一律流式 SHA-256（1 MB 块），禁止整文件读入内存。
- 移动 / 复制后必须复核目标哈希。

### 文件锁

- 单实例锁基于独占打开（Windows `OpenOrCreate` + `None` 共享模式）。
- 锁文件内记录 `{pid, tag, acquired_at}`，便于排查残留锁。
- 锁被占用是正常并发保护：安静退出（退出码 0），不重试、不告警。

### 日志

- 全部日志写 `logs/`（gitignore），标准输出只放人类摘要与 JSON 结果。
- 控制台按 UTF-8 重配（`sys.stdout.reconfigure(encoding="utf-8")`），
  避免中文日志乱码。
- 兼容 UTF-16 BOM 文本（计划任务 / 系统日志常见），读取时自动识别。
- 对外展示前统一脱敏：令牌、Cookie、邮箱、绝对用户目录一律打码。

### 原子写入

- 状态文件与清单：写临时文件 → `fsync`（可用时）→ `os.replace` 原子替换。
- 上下文包 / 报告：同目录临时文件 + rename，避免半写文件被下游读到。

## 规划文件（尚未实现）

- `toolchain.py`：探测与能力报告。
- `hashing.py`：流式哈希与复核。
- `locking.py`：单实例锁原语。
- `logging.py`：结构化日志与脱敏。
- `atomic.py`：原子写入与临时文件管理。
