# 单文件部署蓝图（面向本机 AI Agent）

本文件是 `local-study-core` 的**本机接线指南**，供后续部署者（人或本机 AI Agent）
按步骤探测环境、完成接线并自检。原则：

1. **只探测、不擅自安装**：任何安装动作先征得使用者同意；
2. **不写入凭据**：登录一律由使用者在终端交互完成，仓库与文档不留任何令牌；
3. **不联网抓取**：本仓库只处理使用者放入 `inbox/` 的本地素材；
4. **失败即停**：探测失败要明确报出缺什么、装到哪里，不得静默降级。

> 当前仓库处于骨架阶段：模块契约已就位，尚无完整可执行管线。
> 本指南先覆盖「环境探测 + 隐私门禁 + 目录自检」；业务代码搬运后，
> 各阶段运行命令以对应模块 README 为准。

---

## 0. 总览清单

| # | 能力 | 用途 | 缺失后果 |
| --- | --- | --- | --- |
| 1 | 真实 Python ≥ 3.10 | 工具与流水线运行时 | 全部阻断 |
| 2 | FFmpeg / ffprobe | 音轨提取、分段、抽帧 | 阶段 2 阻断 |
| 3 | whisper.cpp（`whisper-cli` + 模型） | 本地 ASR | 阶段 2 阻断 |
| 4 | rapidocr（Python 包） | 板书 OCR | 视频会话阻断；纯音频不受影响 |
| 5 | Poppler（`pdftotext` / `pdftoppm`） | 教材 / 讲义按页切片 | 阶段 2.5 降级 |
| 6 | XeLaTeX + 编译入口 | PDF 成品 | 阶段 4 阻断 |
| 7 | 本机 CLI Agent（主用 + 备用） | 笔记合成 | 阶段 3 阻断 |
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
  PDF 输出到 `output/<id>/PDF/` + 同名日志」。
- 写入 `LOCAL_STUDY_XELATEX`；不得静默切换发行版（TeX Live / MiKTeX 混用会污染日志）。

---

## 7. 本机 CLI Agent（主用 + 备用）

### 7.1 探测

```powershell
# 主用候选
Get-Command qodercli, qoder -ErrorAction SilentlyContinue | Select-Object Name, Source
# 备用候选
Get-Command codex.exe -ErrorAction SilentlyContinue | Select-Object Source
Get-AppxPackage -Name 'OpenAI.Codex' -ErrorAction SilentlyContinue |
  ForEach-Object { Join-Path $_.InstallLocation 'app\resources\codex.exe' } |
  Where-Object { Test-Path -LiteralPath $_ }
```

### 7.2 登录状态（只读探测，不读凭据内容）

- `qoder` 系：运行 CLI 的只读状态子命令（以本机 help 为准，如 `login status` /
  `status`），只看「已登录 / 未登录」结论。
- `codex`：`<codex.exe> login status`；退出码 0 视为就绪。
- 未登录：请使用者在该 CLI 的终端里交互完成登录；**不要**代替用户输入账号、
  不要把令牌写进 `.env`、配置文件或仓库。

### 7.3 无头调用契约

| kind | 参数骨架 | 说明 |
| --- | --- | --- |
| `qoder` | `-p -w <repo> --output-format text --permission-mode auto --no-session-persistence` | 提示词走 stdin；不持久化会话 |
| `codex` | `-a never exec --sandbox workspace-write --ephemeral --color never -` | 提示词走 stdin；工作区写入沙箱 |
| `generic` | 部署者模板 | 必须：stdin 读提示词、退出码表达成败、无交互 |

共同要求：

- 工作目录 = 仓库根目录；
- stdout / stderr 重定向到文件，避免管道悬挂；
- 超时用进程树终止（Windows `taskkill /T /F`）；
- 主备切换策略见 [src/agent/README.md](src/agent/README.md)。

### 7.4 就绪判定与主备

| 状态 | 处理 |
| --- | --- |
| 主用就绪 | 正常执行 |
| 主用未就绪、备用就绪 | 直接走备用，并在日志写明原因 |
| 都未就绪 | 阶段 3 阻断，提示人工完成登录或安装 |
| 主用额度耗尽 | 整轮熔断主用，后续会话走备用 |
| 超时 / 启动失败 | 仅当前会话可换备用；清理失败则阻断 |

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
| `LOCAL_STUDY_AGENT_PRIMARY` | 是 | 主用 CLI 可执行文件 |
| `LOCAL_STUDY_AGENT_BACKUP` | 否 | 备用 CLI 可执行文件 |
| `LOCAL_STUDY_PRIVACY_RULES` | 是 | 隐私规则文件（默认 `E:\.secrets\privacy_patterns.txt`） |

建议用「用户级环境变量」或本机启动脚本注入；仓库内不得出现任何本机绝对路径。

---

## 9. 部署自检（按顺序执行）

1. **隐私门禁**

   ```powershell
   & $env:LOCAL_STUDY_PYTHON tools\check_privacy.py
   ```

   退出码必须为 0；命中时按报告逐条清除后重跑。

2. **版本库脏检查**

   ```powershell
   git status --short
   ```

   确认 `inbox/`、`work/`、`output/`、`state/`、媒体与 PDF 均未出现在待提交列表。

3. **探测矩阵**：把第 1–7 节的探测结果填入能力报告；未就绪项写明原因与下一步。

4. **首个会话演练**（业务代码就位后）：

   - 在 `inbox/` 建一个测试会话，放入**使用者有权处理**的短素材；
   - 运行阶段 0 → 2 → 2.5，确认 `work/<id>/` 产物结构与
     [docs/inbox-contract.md](docs/inbox-contract.md) 一致；
   - 再运行阶段 3 → 4 → 5，核对 PDF、日志、归档与清单；
   - 全程检查日志中无凭据、无其他会话内容。

5. **清理**：测试产物可整目录删除；`inbox/<id>/_archive/` 中的测试素材由使用者决定去留。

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

---

## 11. 安全红线（Agent 必须遵守）

1. 不把任何媒体、PDF、截图、转录稿或聊天记录复制进仓库跟踪目录；
2. 不读取、不打印、不转发 `.env`、令牌、Cookie、浏览器配置等凭据文件；
3. 不代替使用者完成平台登录，不做扫码 / 验证码自动化；
4. 不访问网络抓取素材，不调用云端转写或云端模型 API；
5. 安装软件、修改系统环境变量、注册计划任务前必须征得使用者同意；
6. 发现疑似泄露（真实姓名、账号、私有路径）时立即停止提交并报告。
