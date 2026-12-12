# 单文件部署蓝图（面向本机 AI Agent）

> 普通用户请优先使用 [INSTALL_WITH_AI.md](INSTALL_WITH_AI.md) 的“复制即用提示词”；
> 本文件用于需要逐项手工排障的部署者。装好后可运行 `pythonw app_launcher.py`
> 打开 `localhost:8768` 的 Note Studio。

本文件是 `local-study-core` 的**本机接线指南**，供后续部署者（人或本机 AI Agent）
按步骤探测环境、完成接线并自检。原则：

1. **只探测、不擅自安装**：任何安装动作先征得使用者同意；
2. **不写入凭据**：登录一律由使用者在终端交互完成，仓库与文档不留任何令牌；
3. **不联网抓取**：本仓库只处理使用者放入 `inbox/` 的本地素材；
4. **失败即停**：探测失败要明确报出缺什么、装到哪里，不得静默降级。

> 当前状态：**v0.1 全链路已实现**——`common`（含 `doctor`）、`preprocess`、
> `context`、`agent`、`tasks`、`synthesize`、`export`、`archive`、`session`
> 均可用并通过单元测试。配置完成后的**标准验收步骤**是：
>
> ```powershell
> python -m src.common.doctor --strict
> ```
>
> 退出码为 0（`报告 ok=true`）即视为接线完成；不带 `--strict` 时只输出诊断，
> 缺失工具不会让进程以非零退出。随后可用
> `python -m src.session run inbox/<session_id>` 跑首个会话。

---

## 0. 总览清单

| # | 能力 | 用途 | 缺失后果 |
| --- | --- | --- | --- |
| 0 | `python -m src.common.doctor --strict` | 一键体检并给出修复提示 | 发布/接线前必须跑通 |
| 1 | 真实 Python ≥ 3.10 | 工具与流水线运行时 | 全部阻断 |
| 2 | FFmpeg / ffprobe | 音轨提取、分段、抽帧 | 阶段 2 阻断 |
| 3 | whisper.cpp（`whisper-cli` + 模型） | 本地 ASR | 阶段 2 阻断 |
| 4 | rapidocr（Python 包） | 板书 OCR | 视频会话阻断；纯音频不受影响 |
| 5 | Poppler（`pdftotext` / `pdftoppm`） | 教材 / 讲义按页切片 | 阶段 2.5 降级 |
| 6 | XeLaTeX + 编译入口 | PDF 成品 | 阶段 4 阻断 |
| 7 | 本机 CLI Agent（任意命令行工具，主用 + 备用） | 笔记合成 | 阶段 3 阻断（可用 API 兜底） |
| 8 | 隐私规则文件 | 公开仓库门禁 | 发布前门禁失败 |

建议把每次探测结果汇总成能力报告（实现 `src/common` 后自动写入
`state/toolchain.json`）：

```json
{
  "python":   { "found": true, "source": "<绝对路径>", "version": "3.12.x", "ok": true },
  "ffmpeg":   { "found": true, "source": "<绝对路径>", "ok": true },
  "whisper":  { "found": true, "source": "<绝对路径>", "model": "<模型路径>", "ok": true },
  "ocr":      { "found": true, "ok": true },
  "poppler":  { "found": true, "source": "<bin 目录>", "ok": true },
  "xelatex":  { "found": true, "source": "<绝对路径>", "ok": true },
  "agents":   { "primary": { "kind": "qoder", "ready": true },
                "backup":  { "kind": "codex", "ready": false, "reason": "not_logged_in" } },
  "notes":    []
}
```

---

## 1. Python：必须绕过 WindowsApps 占位符

Windows 上 `python` 很可能解析到 `%LOCALAPPDATA%\Microsoft\WindowsApps\python*.exe`——
这是应用商店占位符，运行时会弹商店或直接失败，**不能作为运行时**。

```powershell
# 1) 列出所有候选
Get-Command python -All -ErrorAction SilentlyContinue | Select-Object Source
where.exe python 2>$null

# 2) 逐个验证：跳过 WindowsApps 占位符，打印真实解释器与版本
$real = @()
Get-Command python -All -ErrorAction SilentlyContinue | ForEach-Object {
  $p = $_.Source
  if ($p -like '*\Microsoft\WindowsApps\python*.exe') { return }   # 占位符，跳过
  try {
    $info = & $p -c "import sys; print(sys.executable); print('%d.%d' % sys.version_info[:2])" 2>$null
    if ($LASTEXITCODE -eq 0 -and $info) { $real += $p; Write-Host "OK  $p  $($info -join ' ')" }
  } catch { }
}
$real | Select-Object -First 1
```

判定标准：

- 解释器路径**不在** `WindowsApps` 下；
- `sys.version_info >= (3, 10)`；
- 能正常执行 `-c` 而非拉起商店。

若本机没有真实 Python：向使用者说明并征求同意后安装（例如 `winget install Python.Python.3.12`），
或使用本机已有发行版的绝对路径。

创建隔离环境（推荐，不污染系统）：

```powershell
& "<真实 python.exe>" -m venv .venv
& ".venv\Scripts\python.exe" -m pip install --upgrade pip
& ".venv\Scripts\python.exe" -m pip install pillow numpy rapidocr-onnxruntime
& ".venv\Scripts\python.exe" -c "import PIL, numpy, rapidocr_onnxruntime; print('ocr deps ok')"
```

记录到 `LOCAL_STUDY_PYTHON`（见第 8 节）。后续所有 `python xxx.py` 均指该解释器。

---

## 2. FFmpeg / ffprobe

```powershell
Get-Command ffmpeg, ffprobe -ErrorAction SilentlyContinue | Select-Object Name, Source
ffmpeg -hide_banner -version | Select-Object -First 1
ffprobe -hide_banner -version | Select-Object -First 1
```

若 PATH 中没有但通过 winget 安装过，可搜索常见包目录（版本号用通配符）：

```powershell
Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Directory -Filter "Gyan.FFmpeg*" |
  ForEach-Object { Join-Path $_.FullName "**\bin\ffmpeg.exe" } |
  ForEach-Object { Get-ChildItem $_ -Recurse -ErrorAction SilentlyContinue } |
  Select-Object -First 3 -ExpandProperty FullName
```

找到后写入 `LOCAL_STUDY_FFMPEG` / `LOCAL_STUDY_FFPROBE`（可指向同一 bin 目录下的两个 exe）。
验收：`ffprobe -v error -show_streams <任一本地媒体>` 能输出 JSON。

---

## 3. 转写引擎：whisper.cpp

本流水线的 ASR 契约是 **whisper.cpp 的 `whisper-cli`**（本地、离线、可分段）。

```powershell
Get-Command whisper-cli -ErrorAction SilentlyContinue | Select-Object Source
# 常见本地编译产物：whisper.cpp\build\bin\Release\whisper-cli.exe
# 模型：ggml-*.bin（如 base / small / medium，按本机算力选择）
# VAD（可选）：Silero VAD 的 ggml 模型
```

接线前必须做一次最小冒烟：

```powershell
# 生成 3 秒 16 kHz 单声道测试音（或使用使用者提供的短音频）
ffmpeg -f lavfi -i "sine=frequency=440:duration=3" -ar 16000 -ac 1 -c:a pcm_s16le test.wav
& "<whisper-cli.exe>" -m "<模型.bin>" -f test.wav -l zh -nt
```

- 退出码 0 且有输出 → 引擎可用。
- GPU：启用与否由 `LOCAL_STUDY_WHISPER_GPU`（`auto` / `0` / `1`）控制；
  流水线要求 GPU 推理单卡独占（跨进程租约），探测到多 GPU 时记录设备号。
- 模型文件体积大，**不要自动下载**；缺失时请使用者提供本地路径，
  写入 `LOCAL_STUDY_WHISPER_MODEL`。
- 首次运行可能较慢（模型加载）；用真实课程素材前先用短视频验证时间轴对齐。

---

## 4. 本地 OCR（rapidocr）

```powershell
& $env:LOCAL_STUDY_PYTHON -c "import rapidocr_onnxruntime, sys; print('rapidocr ok', sys.version)"
```

- 纯音频会话不依赖 OCR；视频会话必须可用。
- OCR 模型首次使用可能需要本地模型文件；若包内下载机制触发联网，
  预先按包文档放置离线模型，或在配置中禁用联网行为。

---

## 5. Poppler（PDF 页切片）

```powershell
Get-Command pdftotext, pdftoppm -ErrorAction SilentlyContinue | Select-Object Source
pdftotext -v 2>&1 | Select-Object -First 1
```

- 常见来源：Poppler for Windows 发行包，或 TeX 发行版自带的工具目录。
- 接线：把 `bin/` 目录写入 `LOCAL_STUDY_POPPLER_BIN`，或确保两个 exe 在 PATH。
- 缺失时阶段 2.5 的教材切片降级：上下文包仍会生成，只是没有教材页码证据。

---

## 6. XeLaTeX 与编译入口

```powershell
Get-Command xelatex -ErrorAction SilentlyContinue | Select-Object Source
xelatex -version | Select-Object -First 1
```

- 需要中文支持（`ctex` 或等价宏包）与模板所需宏包；
  用最小文档做冒烟，确认字体与中文正常。
- 阶段 4 期望一个**固定编译入口**：优先使用部署者提供的脚本
  （如 `tools/export_notes.ps1`，后续实现），默认行为为「两遍 XeLaTeX +
  PDF 输出到 `output/<prefix>/<id>/PDF/` + 同名日志」。
- 写入 `LOCAL_STUDY_XELATEX`；不得静默切换发行版（TeX Live / MiKTeX 混用会污染日志）。

---

## 7. 本机 CLI Agent（任意命令行工具 + API 兜底）

主用 / 备用只是两个**可自由配置的槽位**，不绑定厂商：`qoder`、`codex`、
`claude`、`gemini` 或任何「非交互、按退出码表达成败、能读提示词」的本地命令均可。
配置既可用 `config/config.local.json`，也可用 `.env` 注入；
完整契约见 [src/agent/README.md](src/agent/README.md)。

### 7.1 探测可执行文件

```powershell
Get-Command qodercli, qoder, codex.exe, claude, gemini -ErrorAction SilentlyContinue |
  Select-Object Name, Source
# codex 若来自应用商店包装：
Get-AppxPackage -Name 'OpenAI.Codex' -ErrorAction SilentlyContinue |
  ForEach-Object { Join-Path $_.InstallLocation 'app\resources\codex.exe' } |
  Where-Object { Test-Path -LiteralPath $_ }
```

### 7.2 配置主 / 备命令

`config/config.local.json`（本机私有，已被 `.gitignore` 忽略）：

```json
{
  "agents": {
    "primary": { "name": "qoder", "executable": "<可执行文件或命令名>",
                 "args": ["-p", "-w", "{repo}", "--output-format", "text",
                          "--permission-mode", "auto", "--no-session-persistence"] },
    "backup":  { "name": "codex", "executable": "<可执行文件或命令名>",
                 "args": ["-a", "never", "exec", "--sandbox", "workspace-write",
                          "--ephemeral", "--color", "never", "-"] }
  }
}
```

`.env` 等价写法（`args` 必须是 JSON 数组）：

```text
LOCAL_STUDY_AGENT_PRIMARY=<可执行文件>
LOCAL_STUDY_AGENT_PRIMARY_NAME=<名称>
LOCAL_STUDY_AGENT_PRIMARY_ARGS=["-p","-w","{repo}","--output-format","text"]
LOCAL_STUDY_AGENT_BACKUP=<可执行文件>
LOCAL_STUDY_AGENT_BACKUP_NAME=<名称>
LOCAL_STUDY_AGENT_BACKUP_ARGS=["-a","never","exec","--color","never","-"]
```

参数占位符：

- `{repo}`：仓库根目录绝对路径；
- `{prompt_file}`：提示词临时文件路径。

不写 `{prompt_file}` 时，提示词经 **stdin** 传入；写了则先落盘再调用。
`claude` / `gemini` 的参数形态以本机 `--help` 为准，必要时改用 `{prompt_file}`。

### 7.3 登录状态（只读探测，不读凭据内容）

- 运行各 CLI 的只读状态子命令（如 `login status` / `status`，以本机 help 为准），
  只看「已登录 / 未登录」结论。
- 未登录：请使用者在该 CLI 的终端里交互完成登录；**不要**代替用户输入账号、
  不要把令牌写进 `.env`、配置文件或仓库。

### 7.4 就绪判定与主备

| 状态 | 处理 |
| --- | --- |
| 主用就绪 | 正常执行 |
| 主用未就绪、备用就绪 | 直接走备用，并在日志写明原因 |
| 主备都未就绪、API 兜底已启用 | 进入 API 兜底（7.5） |
| 主备都未就绪、API 未启用 | 阶段 3 阻断，提示人工完成登录或安装 |
| 主用额度耗尽 | 整轮熔断主用，后续会话走备用 |
| 超时 / 启动失败 | 仅当前会话可换备用；清理失败则阻断 |

### 7.5 OpenAI 兼容 API 兜底（可选、默认关闭）

仅当**本机没有任何可用 CLI Agent**、且使用者显式开启时使用：

```text
LOCAL_STUDY_API_ENABLED=1
LOCAL_STUDY_API_BASE_URL=https://<你的端点>/v1
LOCAL_STUDY_API_MODEL=<模型名>
LOCAL_STUDY_API_KEY=<密钥，只放 .env，绝不入仓库>
```

- 端点按 OpenAI 兼容的 `/chat/completions` 调用；
- 请求只包含渲染后的提示词文本（含转录与 OCR），**绝不上传媒体文件**；
- 响应必须是 JSON：`{"markdown": "...", "tex": "..."}`，由本地运行器落盘；
- 密钥只从 `api_key_env` 指定的环境变量读取，日志中一律脱敏；
- 首版为单次生成、无多轮工具调用；超长讲义可能被截断，必须标记 `degraded`；
- 启用意味着提示词文本会离开本机，使用者须自行确认端点与数据合规性。

失败分类与预算约束见 [src/agent/README.md](src/agent/README.md)；
任何情况下都不得把 API 兜底当作普通失败后的静默切换。

---

## 8. 接线表（环境变量）

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `LOCAL_STUDY_PYTHON` | 是 | 真实解释器绝对路径（非 WindowsApps） |
| `LOCAL_STUDY_FFMPEG` | 是 | `ffmpeg.exe` |
| `LOCAL_STUDY_FFPROBE` | 是 | `ffprobe.exe` |
| `LOCAL_STUDY_WHISPER_CLI` | 是 | `whisper-cli.exe` |
| `LOCAL_STUDY_WHISPER_MODEL` | 是 | ggml/gguf 模型 |
| `LOCAL_STUDY_WHISPER_VAD` | 否 | Silero VAD 模型 |
| `LOCAL_STUDY_WHISPER_GPU` | 否 | `auto`（默认）/ `0` / `1` |
| `LOCAL_STUDY_POPPLER_BIN` | 否 | Poppler `bin/` 目录 |
| `LOCAL_STUDY_XELATEX` | 是 | XeLaTeX 或编译入口 |
| `LOCAL_STUDY_AGENT_PRIMARY` | 是* | 主用 CLI 可执行文件（*或配置 API 兜底） |
| `LOCAL_STUDY_AGENT_PRIMARY_NAME` | 否 | 主用槽位名称（仅日志） |
| `LOCAL_STUDY_AGENT_PRIMARY_ARGS` | 否 | 主用参数，JSON 数组，支持 `{repo}` / `{prompt_file}` |
| `LOCAL_STUDY_AGENT_BACKUP` | 否 | 备用 CLI 可执行文件 |
| `LOCAL_STUDY_AGENT_BACKUP_NAME` | 否 | 备用槽位名称 |
| `LOCAL_STUDY_AGENT_BACKUP_ARGS` | 否 | 备用参数，JSON 数组 |
| `LOCAL_STUDY_AGENT_TIMEOUT` | 否 | 单会话 Agent 回合上限（秒，默认 10800） |
| `LOCAL_STUDY_AGENT_BUDGET` | 否 | 整轮预算（秒，默认 19800） |
| `LOCAL_STUDY_API_ENABLED` | 否 | `1` 时允许 API 兜底（默认关闭） |
| `LOCAL_STUDY_API_BASE_URL` | 否 | OpenAI 兼容端点 |
| `LOCAL_STUDY_API_MODEL` | 否 | 模型名 |
| `LOCAL_STUDY_API_KEY` | 否 | 兜底密钥；只放 `.env`，绝不入库 |
| `LOCAL_STUDY_PRIVACY_RULES` | 是 | 隐私规则文件（默认仓库上级目录的 `.secrets/privacy_patterns.txt`） |

建议用「用户级环境变量」或本机 `.env` 注入；仓库内不得出现任何本机绝对路径。
`.env` 与 `config/config.local.json` 均已被 `.gitignore` 忽略，模板见
`.env.example` 与 `config/config.example.json`。

---

## 9. 部署自检（按顺序执行）

1. **标准验收：一键体检**

   ```powershell
   & $env:LOCAL_STUDY_PYTHON -m src.common.doctor --strict
   ```

   必须退出码为 0（`报告 ok=true`）。该命令一次性检查：真实 Python、
   FFmpeg/ffprobe、whisper-cli 与模型、RapidOCR、Poppler、XeLaTeX、
   常用中文字体、主/备 CLI 与 API 兜底；缺失项会给出明确修复提示。
   需要机器可读报告时加 `--json`（CI 会在纯净环境用非严格模式校验 JSON 结构）。

2. **隐私门禁**

   ```powershell
   & $env:LOCAL_STUDY_PYTHON tools\check_privacy.py
   ```

   退出码必须为 0；命中时按报告逐条清除后重跑。

3. **版本库脏检查**

   ```powershell
   git status --short
   ```

   确认 `inbox/`、`work/`、`output/`、`state/`、媒体与 PDF 均未出现在待提交列表。

4. **探测矩阵（可选）**

   ```powershell
   & $env:LOCAL_STUDY_PYTHON -m src.common.toolchain --json
   & $env:LOCAL_STUDY_PYTHON -m src.agent probe --json
   ```

5. **单元测试与合成演示（当前可用）**

   ```powershell
   & $env:LOCAL_STUDY_PYTHON -m unittest discover -s tests -v
   ```

   `examples/demo_session/` 含 1 秒合成音频与标准 `meta.json`；单元测试会
   mock 转写结果，验证编排、缓存与报告契约，不依赖本机 whisper 模型。
   若要跑真实预处理（需要已配置 FFmpeg / whisper.cpp / 模型）：

   ```powershell
   & $env:LOCAL_STUDY_PYTHON -m src.preprocess extract examples/demo_session --work-root work --audio-only
   ```

   合成音没有语音内容，真实 ASR 可能返回空结果并如实报错；这是预期行为。

6. **首个真实会话**（v0.1 已可用）：

   - 在 `inbox/` 建一个测试会话，放入**使用者有权处理**的短素材；
   - 运行全链路：

     ```powershell
     & $env:LOCAL_STUDY_PYTHON -m src.session run inbox\<session_id>
     ```

   - 检查 `output/<prefix>/<session_id>/session_manifest.json`、
     `tasks.json`、`PDF/*.pdf` 与 `inbox/<session_id>/_archive/`；
     编译失败时确认 `.tex` 与文本产物仍完整保留；
   - 批量演练：`python -m src.session batch --max-sessions 1`，
     验证 `state/session_state.json` 与幂等跳过。

7. **清理**：测试产物可整目录删除；`inbox/<id>/_archive/` 中的测试素材由使用者决定去留。

---

## 10. 常见坑

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `python` 一运行就弹商店 | PATH 命中 WindowsApps 占位符 | 按第 1 节改用真实解释器绝对路径 |
| 计划任务里找不到 `ffmpeg` | 任务环境的 PATH 不含用户级路径 | 用绝对路径写 `LOCAL_STUDY_FFMPEG` |
| 中文日志乱码 | 控制台代码页非 UTF-8 | 运行时 `chcp 65001` 并重配 stdout 为 UTF-8 |
| Whisper 时间轴整体偏移 | 音轨 `start_time` 非 0 | 合并时按「源起始时间 + 段序号 × 段长」映射（阶段 2 契约） |
| 多进程抢 GPU 爆显存 | 并发加载模型 | GPU 单卡独占租约；GPU 模式 worker 强制为 1 |
| 抽帧时间戳与画面数不一致 | 滤镜输出解析异常 | 直接失败，禁止伪造时间戳 |
| 同名笔记互相覆盖 | 同日同节重复处理 | 归档命名冲突追加 `_2` / `_3` |
| Agent 回一句「稍后继续」就退出 | 回合被提前交回 | 单回合收口约束 + 以产物验收，不以退出码单独判成功 |
| 隐私门禁误报 | 规则过宽（如裸数字规则） | 用外部规则文件精确维护，按 `--list` 核对类别 |
| 备份文件混入仓库 | `*.bak` 未忽略 | `.gitignore` 已覆盖；仍建议提交前人工过一遍 `git status` |
| `.env` 里 Agent 参数不生效 | `ARGS` 必须写成 JSON 数组 | 用双引号包裹整行值，或改用 `config/config.local.json` |
| `claude` / `gemini` 参数报错 | 各版本 CLI 参数不同 | 以本机 `--help` 为准；无法 stdin 时用 `{prompt_file}` |
| API 兜底意外产生外发 | 未确认就开启了 `LOCAL_STUDY_API_ENABLED` | 默认关闭；只发送提示词文本，绝不上传媒体 |

---

## 11. 安全红线（Agent 必须遵守）

1. 不把任何媒体、PDF、截图、转录稿或聊天记录复制进仓库跟踪目录；
2. 不读取、不打印、不转发 `.env`、令牌、Cookie、浏览器配置等凭据文件；
3. 不代替使用者完成平台登录，不做扫码 / 验证码自动化；
4. 不访问网络抓取素材；除使用者显式启用的 OpenAI 兼容兜底外，不调用任何云端模型 API；
   兜底只发送提示词文本，绝不上传媒体；
5. API 密钥只从环境变量读取，不打印、不进日志、不写入配置或仓库；
6. 安装软件、修改系统环境变量、注册计划任务前必须征得使用者同意；
7. 发现疑似泄露（真实姓名、账号、私有路径）时立即停止提交并报告。
