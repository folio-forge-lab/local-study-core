# INSTALL_WITH_AI · 让 AI 帮你在本机装好 Note Studio

本文件面向**普通用户**：不需要懂 Python、FFmpeg 或 LaTeX。把下面的提示词
整段复制给任意本地 AI CLI（Qoder / Codex / Claude Code / Cursor 等），
它就会按协议完成环境检测、默认配置、桌面快捷方式与首次启动自检。

> 前提：AI 已获得本仓库目录的读写权限；安装软件或修改系统配置前，
> 它必须先征求你的同意。素材与产物永远只留在本机。

## 1. 复制即用提示词

```text
请作为我的本机安装助手，依次阅读本仓库 README.md、AGENT_BOOTSTRAP.md
和 INSTALL_WITH_AI.md，然后严格按下面步骤执行：
1) 检测 Python 3.10+、FFmpeg/ffprobe、XeLaTeX、Poppler（pdftotext/pdftoppm）、
   whisper.cpp（或可替换的本地转写引擎）、RapidOCR 与中文字体；
   逐项报告“已找到 / 缺失 / 建议安装命令”，安装前先征求我的同意。
2) 在仓库根目录创建 .venv（若不存在），优先使用真实解释器的绝对路径，
   避免 Windows 应用商店占位符；用该解释器安装 doctor 提示的缺失依赖。
3) 复制 .env.example -> .env，复制 config/config.example.json ->
   config/config.local.json；只填写本机路径，不写入任何密钥。
4) 运行 python -m src.common.doctor --strict，
   把阻断项、警告项与修复建议整理成清单给我。
5) 运行 python create_shortcut.py，
   在 Windows 桌面生成名为 “Note Studio” 的 .lnk 快捷方式（带自定义图标）。
6) 运行 pythonw app_launcher.py 做一次启动自检，
   访问 http://localhost:8768/api/health，确认 service=note-studio，
   然后关闭窗口，确认后台进程已优雅退出。
7) 最后报告：桌面快捷方式完整路径、8768 健康检查结果、
   仍需我手工处理的事项。
约束：不上传任何媒体，不访问云端转写/云端 OCR，不执行 git commit / git push，
不修改仓库之外的文件（创建快捷方式与虚拟环境除外）。
```

## 2. AI 会替你完成什么

| 阶段 | 动作 | 验收点 |
| --- | --- | --- |
| 环境探测 | Python / FFmpeg / XeLaTeX / Poppler / whisper / OCR / 字体 | `doctor --strict` 无阻断项 |
| 隔离环境 | 创建 `.venv` 并安装缺失依赖 | `python -m src.common.doctor` 可运行 |
| 本机配置 | 生成 `.env` 与 `config/config.local.json` | 两文件均被 `.gitignore` 忽略 |
| 桌面入口 | `create_shortcut.py` 生成 `.lnk` + 图标 | 双击打开无地址栏的 App 窗口 |
| 启动自检 | `app_launcher.py` 启动 `localhost:8768` | `/api/health` 返回 `note-studio` |

## 3. 环境清单（缺什么补什么）

- **Python 3.10+**：仓库以标准库为主；视频链路需要
  `Pillow`、`numpy`，视频关键帧 OCR 需要 `rapidocr-onnxruntime`。
- **FFmpeg / ffprobe**：音轨提取与抽帧。Windows 可用
  `winget install Gyan.FFmpeg`，并在 `.env` 中设置 `LOCAL_STUDY_FFMPEG`。
- **whisper.cpp**：本地转写；需要 `ggml`/`gguf` 模型路径。
  用 `LOCAL_STUDY_WHISPER_CLI` 与 `LOCAL_STUDY_WHISPER_MODEL` 指向真实文件。
- **Poppler**：`pdftotext` / `pdftoppm`，用于课件与教材切片；
  用 `LOCAL_STUDY_POPPLER_BIN` 指向其 `bin` 目录。
- **XeLaTeX**：PDF 编译；缺失时流水线会保留 `.tex` 并降级，
  Note Studio 会显示“完成（编译降级）”。
- **中文字体**：微软雅黑 / 宋体 / 思源黑体等，确保 PDF 中文正常。
- **本地 CLI Agent**（任选其一）：Qoder / Codex / Claude / Gemini 或任意
  可非交互调用的命令行工具；在 `config.local.json` 的 `agents` 段配置。

## 4. 手工安装（AI 不可用时）

```powershell
# 1) 体检
python -m src.common.doctor --strict

# 2) 配置
Copy-Item .env.example .env
Copy-Item config\config.example.json config\config.local.json

# 3) 图形入口
python create_shortcut.py
python app_launcher.py --check
```

启动后：

1. 拖入一讲的视频/音频、课件 PDF/PPTX、板书照片；
2. 选择四种模板之一；
3. 点击“开始生成笔记”，等待四阶段完成；
4. 预览 PDF，选择“打开所在文件夹”或“一键推送到学习工作台”。

## 5. 桌面快捷方式说明

- 目标程序：与当前 Python 同目录的 `pythonw.exe`（无黑框）；
- 参数：`app_launcher.py` 的绝对路径；
- 工作目录：仓库根目录；
- 图标：`assets/note_studio.ico`（由 `create_shortcut.py` 自动生成）；
- 若桌面被 OneDrive 重定向，脚本会自动识别真实 Desktop 目录。

重新生成：

```powershell
python create_shortcut.py --name "Note Studio"
python tools/make_icon.py        # 只重绘图标
```

## 6. 与服务仓库对接

- Note Studio：`http://localhost:8768`
- 学习工作台 Web：`http://localhost:8765`
- 学习工作台网关：`http://localhost:8766`
- 标准导入接口：`POST http://localhost:8766/api/v1/import/bundle`

如果工作台启用了 Bearer Token，在 Note Studio 的“工作台连接设置”里填入；
Token 只保存在本机 `state/studio_config.json`，不会进入版本库。

## 7. 常见问题

| 现象 | 处理 |
| --- | --- |
| 双击快捷方式没有窗口 | 运行 `python app_launcher.py --check`；若 8768 被占用，先结束占用进程 |
| 8768 已有实例 | 启动器会直接复用并打开窗口，不会重复开服务 |
| PDF 预览空白 | 检查 `/api/jobs/<id>/pdf` 是否 404；失败时查看任务日志尾部 |
| 编译降级 | 未安装 XeLaTeX；补装后重新生成，或直接使用已有的 `.md` / `.tex` |
| 推送 401 | 工作台启用了 Token，在连接设置中填写同一个 Token |
| 推送 409 | 同一 import_id 已存在；换课程/日期重新生成，或在网关显式覆盖 |

## 8. 隐私边界

- Note Studio 只监听 `localhost`，不提供局域网监听开关；
- 媒体只写入本机 `inbox/`，中间产物在 `work/`，成品在 `output/`；
- 这些目录与 `state/` 均被 `.gitignore` 忽略；
- 不包含云端转写、云端 OCR 或媒体上传逻辑。
