# local-study-core · 多模态笔记生产引擎

把录播视频、纯音频、课件 PDF/PPTX 与板书照片，在本机**离线编译**为结构化
Markdown / LaTeX / PDF 讲义、课后任务清单与稳定的交接清单；原始媒体不上传、不联网，
产物默认留在本机。内置 Note Studio 图形入口，拖拽即用。

> 一句话：它不只是语音转写，而是把一讲的多模态素材整理成可阅读、可编译、可交接的
> 笔记，全程本地离线完成。

> **复制即用提示词（推荐给普通用户）**
>
> 下载或克隆本仓库后，把下面整段话发给任意 AI CLI（Qoder / Codex / Claude Code）。
> AI 会完成环境检测、虚拟环境、默认配置与桌面快捷方式；安装软件前会先征求你的同意。
>
> ```text
> 请作为我的本机安装助手，阅读本仓库 README.md、AGENT_BOOTSTRAP.md 与 INSTALL_WITH_AI.md，
> 按步骤完成安装；安装任何软件前先征求我的同意，不要执行 git commit / push：
> 1) 检测 Python 3.10+、FFmpeg、XeLaTeX、Poppler、whisper.cpp 与中文字体；
> 2) 在仓库根目录创建 .venv（若不存在），并用该解释器补齐 doctor 提示的依赖；
> 3) 复制 .env.example -> .env、config/config.example.json -> config/config.local.json；
> 4) 运行 python -m src.common.doctor --strict，把缺失项与修复命令报告给我；
> 5) 运行 python create_shortcut.py，在 Windows 桌面生成 “Note Studio” 快捷方式；
> 6) 运行 pythonw app_launcher.py 做一次启动自检，确认 localhost:8768 健康；
> 7) 素材与产物只留在本机：不上传媒体、不访问云端、不写入任何凭据。
> ```

## 首屏导览

### 这是什么

一句话：把 `inbox/` 里的一讲素材，在本机加工成 `output/` 下的 Markdown / LaTeX / PDF
讲义、`tasks.json` 课后任务清单和 `session_manifest.json` 归档清单。命令行入口以
`inbox/` 契约为主；Note Studio 还支持直接把课件 PDF/PPTX 与板书照片一起拖进来，
按同一天自动聚合成一个任务包。

### 输入 → 输出

```text
inbox/<session_id>/                 视频/纯音频 + 课件（Studio 也收 PPTX/照片） + meta.json
      │  （媒体处理全程本地离线）
      ▼
output/<prefix>/<session_id>/
├─ <stem>.md / <stem>.tex            结构化讲义（可独立编译）
├─ PDF/<stem>.pdf                    编译成功时生成
├─ tasks.json / tasks.md             课后任务清单
└─ session_manifest.json             下游工作台增量消费入口

output/<prefix>/_compendium/         跨讲合订本（固定文件名覆盖更新）
```

### 两种快速开始

**方式 A：交给本机 AI Agent**

把下面这句话连同仓库路径交给 Claude Code / Cursor / Qoder 等本地 Agent：

```text
请阅读本仓库的 AGENT_BOOTSTRAP.md，按步骤完成本机环境探测与接线；
安装软件或修改系统配置前先征得我同意；最后运行 python -m src.common.doctor --strict，
把缺失项与修复建议报告给我。不要上传任何素材，不要执行 git commit / push。
```

**方式 B：手动命令行**

```powershell
python -m src.common.doctor --strict           # 一键体检（验收门禁）
python -m src.session run inbox/<session_id>   # 单会话全链路
python -m src.session batch                    # 批量扫描 inbox/
python -m src.export compendium --prefix <prefix>  # 跨讲合订本
```

素材目录规范见 [docs/inbox-contract.md](docs/inbox-contract.md)；
详细命令、配置与产物布局见第 5 节。

### Note Studio 图形界面（零门槛入口）

不想碰命令行时，用内置的 **Note Studio**：双击桌面快捷方式，或运行
`pythonw app_launcher.py`，会以 Edge/Chrome 的 App 模式打开
`http://localhost:8768`，无地址栏、无标签页；关闭窗口后自动停止后台服务。

三步操作：

1. **拖拽投喂**：把一讲的录播视频或纯音频、课件 PDF/PPTX、板书照片一起拖入；
   按文件名日期 / 修改时间自动聚合成一个任务包，多天自动拆分。
2. **选择模板**：标准精讲全量版 / 考前速成 CheatSheet / 习题课复盘版 /
   快速大纲纪要版；模板只改变写作结构，公式、来源分层与自测题等硬约束不变。
3. **生成与交付**：点击开始后展示四阶段进度（音视频提取 → 关键帧/板书 OCR →
   AI 结构化编写 → LaTeX/PDF 编译），完成后左右分栏预览 PDF，并提供
   **打开所在文件夹** 与可选的 **推送到外部空间** 两个出口。

桌面快捷方式（含自定义图标）：

```powershell
python create_shortcut.py                 # 生成 %USERPROFILE%\Desktop\Note Studio.lnk
python app_launcher.py --check            # 检查 localhost:8768 是否健康
python -m src.studio --port 8768          # 仅启动 Web 服务（调试）
```

Note Studio 默认在本机 `localhost:8768` 提供服务，仅监听本机，不提供局域网监听开关。

Note Studio 本地 API 摘要：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查（`service=note-studio`） |
| GET | `/api/config` | 模板目录与本地设置 |
| POST | `/api/plan` | 按文件名/时间聚合任务包 |
| POST | `/api/upload?session_id=&name=` | 原始字节上传到 `inbox/<id>/` |
| POST | `/api/jobs` | 创建生成任务（模板 + 元数据） |
| GET | `/api/jobs/<id>` | 四阶段状态、日志尾部与产物 |
| GET | `/api/jobs/<id>/pdf` | 内嵌 PDF（支持 Range） |
| POST | `/api/jobs/<id>/open-folder` | 打开产物文件夹 |

## 1. 运行边界与设计原则

整条流水线都在本机完成，按固定阶段推进、逐段落盘、任意阶段可单独重跑：

| 阶段 | 本机处理流水线 | 主要产物 |
| --- | --- | --- |
| 入口 | `inbox/` 扫描调度：发现会话、哈希去重、排队与预算控制 | 待处理队列、`session_report.json` |
| 预处理 | FFmpeg 音轨提取 → 本地 ASR 分段转写 → 关键帧抽取与去重 → 本地 OCR | `transcript.*`、`frames/`、`slides_ocr.md` |
| 上下文 | 组装本地时间轴上下文包：ASR 轴 + 板书 OCR + 教材 PDF 页码切片 | `context_bundle.md`、`context_report.json` |
| 合成 | 本机 CLI Agent 优先合成；可选、显式启用的 OpenAI 兼容接口仅作文本兜底 | `<stem>.md`、`<stem>.tex`、`assets/` |
| 编译 | XeLaTeX 两遍编译与验收；失败时保留文本产物并如实记录降级状态 | `PDF/<stem>.pdf`、`export_report.json` |
| 交付 | 成品验收、原素材归档、稳定交接清单 | `session_manifest.json`、`state/processed.json` |

三条设计约束：

1. **输入解耦与可重建性**：素材由使用者放入 `inbox/`，不内置任何素材获取环节；
   `work/` 与 `output/` 都是可随时删除、再由 `inbox/` 原料重建的派生产物。
2. **默认离线与最小网络边界**：默认全部本地处理；只有使用者显式启用 OpenAI 兼容
   接口兜底时才会发送提示词文本，媒体文件始终留在本机。
3. **素材责任自负**：输入素材的版权、课堂录制许可与个人信息保护由使用者自行落实。

## 2. 处理链路

```text
inbox/<session_id>/            素材入口（视频或纯音频 + 可选讲义/教材 PDF）
        │
        ▼  阶段 0  src/session      扫描 / 分类 / 哈希去重 / 排队 / 预算
        │
        ▼  阶段 2  src/preprocess   音轨分段 + ASR + 关键帧抽取去重 + OCR
        │            └─ work/<session_id>/{transcript.*, frames/, slides_ocr.md,
        │                                   frames_overview_*.jpg, extraction_report.json}
        ▼  阶段 2.5 src/context     本地上下文包（ASR 轴 + 板书 OCR + 教材页码切片）
        │            └─ work/<session_id>/context_bundle.md
        ▼  阶段 3  src/synthesize   渲染提示词 → 调用 CLI Agent → Markdown + TeX
        │            └─ output/<prefix>/<session_id>/<stem>.{md,tex,docx} + assets/
        ▼  阶段 4  src/export       TeX 清洗 + 两遍 XeLaTeX → PDF + 编译日志
        │            └─ output/<prefix>/<session_id>/PDF/<stem>.pdf
        ▼  阶段 5  src/archive      成品验收 → 原素材移入 _archive → session_manifest
                     └─ output/<prefix>/<session_id>/session_manifest.json
                        + inbox/<session_id>/_archive/ + state/processed.json
```

编排入口：`python -m src.session run inbox/<id>`（单会话）或
`python -m src.session batch`（批量）；`python -m src ...` 等价。

侧链：`src/tasks` 在逐字稿落地后抽取「本讲课后任务」sidecar，作为阶段 3 提示词的强制保留小节。
其下游的 DDL 入池 / 通知属于私有前端，不在本仓库。

各阶段的详细输入输出契约见 [src/README.md](src/README.md) 与各模块目录下的 README。

## 3. 目录结构

```text
local-study-core/
├─ README.md                 本文件：定位、边界、链路与隐私门禁
├─ AGENT_BOOTSTRAP.md        单文件部署蓝图（探测、接线与自检）
├─ INSTALL_WITH_AI.md        复制即用的 AI 安装协议与环境清单
├─ app_launcher.py           Note Studio 伪原生启动器（pythonw，8768）
├─ create_shortcut.py        Windows 桌面快捷方式生成（自定义图标）
├─ assets/                   生成的图标（note_studio.ico，自动重建）
├─ .gitattributes            文本统一 LF；媒体标记为 binary
├─ .gitignore                输入 / 产物 / 凭据防火墙
├─ .env.example              本机环境变量模板（复制为 .env，后者被忽略）
├─ config/
│  └─ config.example.json    本机配置模板（复制为 config.local.json，后者被忽略）
├─ inbox/                    素材入口（除 .gitkeep 外全部忽略）
├─ src/
│  ├─ common/                ✅ 已实现：配置 / 工具链 / doctor / 哈希 / 原子写 / 锁 / 日志
│  ├─ preprocess/            ✅ 已实现：音轨 / ASR / 关键帧去重 / OCR / 报告
│  ├─ context/               ✅ 已实现：ASR 压缩 / 邻帧去重 / PDF 切片 / 上下文包
│  ├─ agent/                 ✅ 已实现：任意 CLI 主备 / 熔断 / API 兜底
│  ├─ tasks/                 ✅ 已实现：课后任务 sidecar（纯静态）
│  ├─ synthesize/            ✅ 已实现：提示词装配 / 命名 / 交付校验
│  ├─ export/                ✅ 已实现：TeX 清洗 / 两遍 XeLaTeX / PDF 验收 / 跨讲合订本
│  ├─ archive/               ✅ 已实现：归档 / session_manifest / 幂等状态
│  ├─ session/               ✅ 已实现：全链路编排 / 批量 / 锁与预算
│  ├─ studio/                ✅ 已实现：Note Studio（8768）/ 任务 / 推送 / 图标
│  └─ README.md              模块契约总览与数据流
├─ prompts/                  提示词模板（会话请求 / 笔记底座 / 学科插件）
│  ├─ session_brief.md       单会话精编请求模板
│  ├─ note_template.md       通用笔记底座
│  └─ domains/               学科插件（math / physics / cs / humanities）
├─ docs/
│  └─ inbox-contract.md      inbox/<session_id>/ 标准契约全文
├─ examples/
│  └─ demo_session/          合成演示会话（1 秒合成音频 + meta.json）
├─ tests/                    common / preprocess / studio / launcher 单元测试
├─ tools/
│  ├─ check_privacy.py       公开仓库隐私门禁（默认读取外部私有规则）
│  ├─ make_icon.py           纯 Python 生成 assets/note_studio.ico
│  └─ privacy_patterns.example.txt  规则文件格式样例（无真实值）
└─ work/ output/ state/      运行期目录，由运行器创建，全部忽略
```

## 4. inbox 契约（摘要）

每个会话一个目录，目录名即 `session_id`：

```text
inbox/<session_id>/
├─ <media>.mp4 | <media>.m4a ...   恰好一个媒体文件（视频或纯音频）
├─ docs/                            可选：当堂讲义 / 课件 / 教材 PDF
│  ├─ slides.pdf
│  └─ textbook.pdf
├─ meta.json                        可选：标题、日期、学科、教材页码偏移等
└─ _archive/                        阶段 5 成功后由流水线创建，存放原素材
```

两种典型形态：

```text
# 视频 + 讲义
inbox/2026-03-05_la-12/
├─ lecture12.mp4
├─ docs/slides.pdf
└─ meta.json

# 纯音频（无画面，不抽帧、不做 OCR）
inbox/2026-03-06_seminar/
├─ seminar.m4a
└─ meta.json
```

完整字段、校验规则与归档行为见 [docs/inbox-contract.md](docs/inbox-contract.md)。

## 5. 详细命令与产物布局（v0.1）

当前进度：v0.1 全链路闭环已完成——阶段 0–5 全部实现并通过单元测试。

```powershell
# 0) 配置完成后先跑一键体检（--strict 退出码 0 视为接线完成）
python -m src.common.doctor --strict

# 1) 单元测试（mock 外部进程与编译，不需要本机模型 / TeX）
python -m unittest discover -s tests -v

# 2) 单会话全链路：extract → tasks → context → synthesize → export → archive
python -m src.session run inbox/<session_id>

# 3) 批量扫描 inbox/（数量上限 + 墙钟预算 + 会话级异常隔离）
python -m src.session batch
python -m src.session batch --max-sessions 2 --budget-minutes 60 --oldest-first
python -m src.session batch --build-compendium   # 归档后按前缀更新合订本

# 4) 跨讲合订本（固定文件名覆盖更新，可单独运行）
python -m src.export compendium --prefix <prefix>
python -m src.export compendium --prefix <prefix> --no-pdf

# 5) 单独重跑某一阶段（排障用）
python -m src.preprocess extract inbox/<session_id> --work-root work --audio-only
python -m src.context build inbox/<session_id> --work-root work --json
python -m src.tasks extract inbox/<session_id> --work-root work --json
python -m src.synthesize run inbox/<session_id> --work-root work --output-root output --json
python -m src.export run inbox/<session_id> --work-root work --output-root output --json
python -m src.archive run inbox/<session_id> --work-root work --output-root output --json

# 6) 图形界面与桌面快捷方式
python -m src.studio --port 8768          # 仅启动 Note Studio Web
python app_launcher.py --no-browser       # 启动器调试（有控制台）
python app_launcher.py --check            # 健康检查
python create_shortcut.py                 # 生成桌面 .lnk（自定义图标）
```

### v0.1 产物布局

```text
output/<prefix>/<session_id>/
├─ <stem>.md / <stem>.tex / <stem>.log
├─ PDF/<stem>.pdf                 编译成功时存在
├─ assets/
├─ tasks.json / tasks.md          课后任务 sidecar
├─ extraction_report.json / export_report.json / context_bundle.md
└─ session_manifest.json          下游工作台增量消费的稳定接口

output/<prefix>/_compendium/
├─ <prefix>_compendium.md/.tex/.pdf/.log
└─ compendium_manifest.json       合订本清单（讲义顺序与产物指针）
```

`session_manifest.json` 的字段规范见
[src/archive/README.md](src/archive/README.md)；
编译失败或未安装 XeLaTeX 时仍保留 `.tex` 与全部文本产物，清单中如实记录
`compile.status`。

配置优先级：内置默认值 < `config/config.local.json` < `.env` / 环境变量。
两个本机文件均已被 `.gitignore` 忽略；模板见
[config/config.example.json](config/config.example.json) 与 [.env.example](.env.example)。
所有外部工具路径、Agent 命令与预处理参数都可在这两处覆盖，代码中不写死任何盘符。
若 PATH 上的 `python` 命中应用商店占位符，请改用真实解释器绝对路径
（见部署蓝图第 1 节）。

部署者（或本机 AI Agent）请按 [AGENT_BOOTSTRAP.md](AGENT_BOOTSTRAP.md) 完成：

1. 用 `python -m src.common.doctor --strict` 一键体检，按提示补齐 Python / FFmpeg /
   转写引擎 / OCR / Poppler / XeLaTeX / 中文字体；
2. 配置主 / 备 CLI Agent（qoder / codex / claude / gemini 或任意本地命令行工具）；
3. 若本机没有任何可用 CLI，可显式启用 OpenAI 兼容接口兜底（默认关闭）；
4. 以 `.env` / 本机私有配置接线，不向仓库写入任何凭据；
5. 跑通隐私门禁、单元测试与 `python -m src.session run ...` 首个会话。

## 6. 隐私门禁

```powershell
python tools/check_privacy.py          # 默认读取仓库上级目录的 .secrets/privacy_patterns.txt
python tools/check_privacy.py --list   # 只看会检查哪些类别（值一律打码）
```

- 规则文件位于**仓库之外**，格式见 [tools/privacy_patterns.example.txt](tools/privacy_patterns.example.txt)；
  支持 `literal|`（忽略大小写字面量）、`regex|` / `regex_i|`（正则）与 `allow_binary|`（人工确认的二进制文件）。
- 扫描范围：仓库内全部受版本控制的文件 + 未跟踪但未被忽略的文件（自动尊重 `.gitignore`）。
- 内置兜底规则：本机用户目录绝对路径、常见令牌形态、身份证号、个人邮箱地址。
- 退出码：`0` 干净 / `1` 有命中 / `2` 规则文件缺失或格式错误。
- 提交或发布前必须确认**零命中**；命中时报告只显示打码后的片段与行号，不回显原文。
- `.gitignore` 已屏蔽 `inbox/*`、`work/`、`output/`、`state/`、全部音视频 / PDF / 图片 / Office 产物、
  `.env`、令牌与私有规则文件，确保门禁扫描不到也不泄露任何素材；
  Note Studio 的 `assets/note_studio.ico` 也属于生成物，由
  `create_shortcut.py` / `tools/make_icon.py` 自动重建，不进入版本库。
- 所有新增服务与文档统一使用 `localhost` 表述，不出现回环 IP 字面量；
  服务只监听本机，不提供任何局域网监听开关。
- `.env.example` 与 `config/config.example.json` 只含占位符，允许入库；
  真实的 `.env` / `config.local.json` 永远不入库。

## 7. 免责声明

- 输入素材的版权、课堂录制许可与其中涉及的个人信息，由使用者自行取得授权并承担全部责任。
- 请勿将任何未脱敏的课堂内容、个人信息或平台凭据提交到公开仓库。
- 本仓库不提供任何破解、绕过平台限制或批量抓取能力；工具输出仅供个人学习参考。

## 生态衔接：框架 + 插件架构

本项目的产出围绕 `session_manifest.json` 与 `tasks.json` 两个稳定契约组织，
生态按三层解耦：

```text
local-study-core                 无状态离线处理引擎（本仓库）
        │  session_manifest.json / tasks.json / Markdown / PDF
        ▼
local-study-workbench            轻量化宿主框架
        │  · 本地优先的 Web 工作台与数据契约
        │  · 版本隔离的 host_api 插件沙箱（启停 / 熔断 / 分发）
        ▼
核心插件                         已落地，可独立启停
        · quick_inbox            灵感与通知剪藏
        · study_pack             知识砖看板 / 间隔复习 / 模考 / 速查表
        · habit_pulse            日常习惯打卡
```

- **引擎层（本仓库）**：只负责把素材编译为结构化讲义与交接清单，不保存任何
  工作台状态；产物既可由 Note Studio 一键推送，也可由任意工具按契约消费。
- **宿主层（`local-study-workbench`）**：三基础标签与插件中心构成轻量内核，
  负责数据契约、检索、日程与通知、本地网关，并通过 `host_api` 版本校验
  隔离插件代码；插件启用或停用不会触碰用户数据。
- **插件层**：`quick_inbox`、`study_pack`、`habit_pulse` 已作为官方核心插件落地，
  分别覆盖剪藏、学习复习与习惯场景；第三方可按插件规范自行构建、修改并挂载。

后续演进方向聚焦两件事：

- **跨讲浓缩速查表（Cheat Sheet）插件**：按学期 / 课程聚合高频考点与公式对照，
  一键生成考前速查手册，并通过统一契约回传给宿主与笔记页；
- **开放插件脚手架与兼容性校验生态**：完善 `create_plugin` 脚手架、`host_api`
  版本矩阵与自动化兼容性校验，让社区插件可安全安装、可预测升级。

欢迎通过 **GitHub Issues / Discussions** 反馈使用体验、提交插件或分享同类工具；
涉及具体素材、账号与私有环境的信息请勿写入公开仓库。
