# common · 公共能力与环境探测（已实现）

为其他模块提供统一的配置加载、本机工具链探测、哈希、原子写入、文件锁与结构化日志。
所有探测均为只读：不安装软件、不修改 PATH、不访问网络。

## 1. 配置加载

优先级：**内置默认值 < 本机 JSON 配置 < `.env` / 环境变量**。

- 本机配置默认读 `config/config.local.json`（可用 `LOCAL_STUDY_CONFIG` 覆盖）；
  模板见 `config/config.example.json`。
- `.env` 默认读仓库根目录（可用 `LOCAL_STUDY_ENV_FILE` 覆盖）；
  已有的进程环境变量默认不被覆盖。
- 支持 `KEY=VALUE`、`export KEY=VALUE`、单双引号与 `#` 注释；
  `agents.*.args` 这类数组字段用 JSON 数组字符串注入。
- 相对路径一律相对于仓库根目录解析；仓库内不写死任何本机盘符。

已实现接口（`src/common/config.py`）：

```python
load_config()            # dict：默认值 + 本机配置 + 环境变量
get(cfg, "a.b", default)
resolve_path("work")     # -> <repo>/work
load_dotenv(path, override=False)
```

## 2. 工具链探测

| 能力 | 探测方式 | 失败后果 |
| --- | --- | --- |
| Python | 跳过 `WindowsApps` 商店占位符；要求 `sys.version_info >= (3, 10)` | 阻断全部阶段 |
| FFmpeg / ffprobe | 配置路径 → 环境变量 → PATH → WinGet 包目录；执行 `-version` | 阻断阶段 2 |
| whisper.cpp | 配置 / `LOCAL_STUDY_WHISPER_CLI` / PATH / 常见本地构建目录；`--help` 探活 | 阻断阶段 2 |
| whisper 模型 | `paths.whisper_model` / `LOCAL_STUDY_WHISPER_MODEL` | 阻断阶段 2 |
| Silero VAD | `paths.whisper_vad_model` / `LOCAL_STUDY_WHISPER_VAD` | 关闭 VAD 并警告 |
| RapidOCR | `import rapidocr_onnxruntime` | 视频会话阻断；纯音频不受影响 |
| Poppler | `pdftotext` / `pdftoppm` 或 `LOCAL_STUDY_POPPLER_BIN` | 阶段 2.5 教材切片降级 |
| XeLaTeX | 配置 / `LOCAL_STUDY_XELATEX` / MiKTeX·TinyTeX·TeX Live 常见目录 / PATH | 阶段 4 阻断（文本产物保留） |
| CLI Agent | 见 [agent](../agent/README.md) | 阶段 3 阻断（或 API 兜底） |

```powershell
python -m src.common.toolchain --json      # 能力报告（stdout JSON）
python -m src.common.toolchain --strict    # 关键能力缺失时返回非零
```

报告字段固定为 `{name, found, source, version, ok, detail}`，
不包含凭据、令牌或个人信息。探测只验证“能启动 + 能输出版本”，
不做功能级自检（首次真实提取时再暴露具体参数问题）。

## 3. 环境变量

| 变量 | 用途 |
| --- | --- |
| `LOCAL_STUDY_CONFIG` | 本机 JSON 配置路径 |
| `LOCAL_STUDY_ENV_FILE` | `.env` 路径 |
| `LOCAL_STUDY_PYTHON` | 真实 Python 解释器绝对路径 |
| `LOCAL_STUDY_FFMPEG` / `LOCAL_STUDY_FFPROBE` | FFmpeg 可执行文件 |
| `LOCAL_STUDY_WHISPER_CLI` | whisper.cpp 的 `whisper-cli` |
| `LOCAL_STUDY_WHISPER_MODEL` | ggml/gguf 模型路径 |
| `LOCAL_STUDY_WHISPER_VAD` | Silero VAD 模型路径（可选） |
| `LOCAL_STUDY_WHISPER_GPU` | `auto` / `0` / `1` |
| `LOCAL_STUDY_WORK_ROOT` | 中间产物根目录（默认 `work`） |
| `LOCAL_STUDY_POPPLER_BIN` | Poppler `bin/` 目录 |
| `LOCAL_STUDY_XELATEX` | XeLaTeX 可执行文件或编译入口 |
| `LOCAL_STUDY_AGENT_PRIMARY` / `_NAME` / `_ARGS` | 主用 CLI 槽位 |
| `LOCAL_STUDY_AGENT_BACKUP` / `_NAME` / `_ARGS` | 备用 CLI 槽位 |
| `LOCAL_STUDY_API_ENABLED` / `_BASE_URL` / `_MODEL` | API 兜底开关与端点 |
| `LOCAL_STUDY_API_KEY` | 兜底密钥（仅 agent 在读，禁止入库/入日志） |
| `LOCAL_STUDY_PRIVACY_RULES` | 隐私规则文件（默认仓库上级目录的 `.secrets/privacy_patterns.txt`） |

## 4. 已实现的基础组件

| 文件 | 能力 |
| --- | --- |
| `config.py` | 默认值合并、`.env` 解析、环境变量覆盖、路径解析 |
| `toolchain.py` | 真实 Python / FFmpeg / whisper / OCR / Poppler / XeLaTeX 探测；CLI 报告 |
| `hashing.py` | 流式 SHA-256（默认 4 MB 块） |
| `atomic.py` | 同目录临时文件 + `fsync` + `os.replace` 原子写入 |
| `locking.py` | 跨平台文件锁（Windows `msvcrt` / POSIX `fcntl`），进程内防重入 |
| `logging.py` | JSONL 结构化日志；`token` / `secret` / `password` 等字段自动脱敏 |

### 文件锁

- 锁文件保留在磁盘上，内容为 `pid / tag / 时间`，便于排查残留锁。
- 同一进程内重复获取同一路径会立即失败；跨进程由操作系统锁保证互斥。
- 锁被占用是正常并发保护：调用方按需重试或安静退出。

### 日志

- `JsonlLogger(path, session_id)` 逐行写 JSON，线程安全；
  阶段 2 写到 `work/<id>/preprocess.log`。
- 控制台统一 UTF-8（`setup_console()`），避免中文乱码。
- 对外展示前统一脱敏：令牌、Cookie、密码、API Key 一律不落日志。

## 5. 测试

```powershell
python -m unittest tests.test_common -v
```

覆盖：哈希、原子写、文件锁互斥与重入、`.env` 解析、配置优先级、
日志脱敏、WindowsApps 占位符识别与工具链报告结构。
