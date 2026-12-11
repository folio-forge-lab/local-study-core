# local-study-core

把课堂录像 / 录音与配套讲义，在本地加工成结构化课程笔记（Markdown + PDF）。
媒体处理全程离线；仅当使用者显式启用 OpenAI 兼容兜底时，提示词文本才会发送到其自配端点。

> **合规声明**
> 本仓库仅包含本地离线媒体处理与笔记合成工具，不包含任何网络抓取或平台认证代码，
> 用户需自行确保输入素材合规（版权、课堂录制许可与个人信息保护均须自行落实）。

## 1. 能力边界

| 本仓库负责（纯本地） | 本仓库明确不包含 |
| --- | --- |
| `inbox/` 会话扫描、分类、去重与预算调度 | 教学平台 / 邮箱 / 群聊的任何抓取或轮询 |
| FFmpeg 音轨提取、分段 ASR、关键帧抽取与去重、本地 OCR | 登录、扫码、Cookie 或会话续期的任何代码 |
| 本地上下文包：ASR 时间轴 + 板书 OCR + 教材 PDF 切片 | 微信 / IM / 邮件等通知推送与窗口自动化 |
| 通过**本机 CLI Agent**（任意命令行工具）单回合合成笔记 | 素材下载器、云端转写 API、平台登录与凭据管理 |
| 可选：使用者自配的 OpenAI 兼容接口兜底（默认关闭） | 媒体文件上传；API 兜底只发送提示词文本 |
| XeLaTeX 编译、成品验收、原素材归档与已处理清单 | 日历同步、DDL 管理、账号凭据管理 |

三条设计前提：

1. 素材由使用者自行放入 `inbox/`，原流水线中的「素材获取」阶段被有意移除。
2. 合成阶段优先调用使用者自行安装的本地 CLI Agent；本仓库不保存任何令牌。
   仅当本机没有任何可用 CLI、且使用者显式启用时，才使用自配的 OpenAI 兼容接口，
   且只发送提示词文本，绝不上传媒体。
3. 所有中间产物与成品都可由 `inbox/` 原料重建；`work/`、`output/` 随时可删。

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
        │            └─ output/<session_id>/<stem>.{md,tex,docx} + assets/
        ▼  阶段 4  src/export       TeX 清洗 + 两遍 XeLaTeX → PDF + 编译日志
        │            └─ output/<session_id>/PDF/<stem>.pdf
        ▼  阶段 5  src/archive      成品验收 → 原素材移入 _archive → 清单登记
                     └─ inbox/<session_id>/_archive/ + state/processed.json
```

侧链：`src/tasks` 在逐字稿落地后抽取「本讲课后任务」sidecar，作为阶段 3 提示词的强制保留小节。
其下游的 DDL 入池 / 通知属于私有前端，不在本仓库。

各阶段的详细输入输出契约见 [src/README.md](src/README.md) 与各模块目录下的 README。

## 3. 目录结构

```text
local-study-core/
├─ README.md                 本文件：定位、边界、链路与隐私门禁
├─ AGENT_BOOTSTRAP.md        单文件部署蓝图（探测、接线与自检）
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
│  ├─ session/               阶段 0：扫描、队列、预算、单实例锁（契约）
│  ├─ export/                阶段 4：TeX 清洗、编译与验收（契约）
│  ├─ archive/               阶段 5：归档与已处理清单（契约）
│  └─ README.md              模块契约总览与数据流
├─ prompts/                  提示词模板（会话请求 / 笔记底座 / 学科插件）
│  ├─ session_brief.md       单会话精编请求模板
│  ├─ note_template.md       通用笔记底座占位
│  └─ domains/               学科插件占位（math / physics / cs / humanities）
├─ docs/
│  └─ inbox-contract.md      inbox/<session_id>/ 标准契约全文
├─ examples/
│  └─ demo_session/          合成演示会话（1 秒合成音频 + meta.json）
├─ tests/                    common / preprocess 单元测试
├─ tools/
│  ├─ check_privacy.py       公开仓库隐私门禁（默认读取外部私有规则）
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

## 5. 快速开始

当前进度：`src/common`（含一键体检 `doctor`）、`src/preprocess`、`src/context`、
`src/agent`、`src/tasks` 与 `src/synthesize` 已实现并通过单元测试；
阶段 0 / 4 / 5 仍是契约骨架。

```powershell
# 0) 配置完成后先跑一键体检（标准验收步骤）
python -m src.common.doctor

# 1) 工具链 / Agent 探测
python -m src.common.toolchain --json
python -m src.agent probe --json

# 2) 单元测试（mock 外部进程，不需要本机模型）
python -m unittest discover -s tests -v

# 3) 阶段 2：提取（合成演示；真实 ASR 可能返回空并按契约失败，属预期）
python -m src.preprocess extract examples/demo_session --work-root work --audio-only

# 4) 阶段 2.5：上下文包
python -m src.context build inbox/<session_id> --work-root work --json

# 5) 课后任务 sidecar（纯静态，不触达任何外部系统）
python -m src.tasks extract inbox/<session_id> --work-root work --json

# 6) 阶段 3：提示词装配 + Agent/API + 交付校验
python -m src.synthesize run inbox/<session_id> --work-root work --output-root output --json
```

配置优先级：内置默认值 < `config/config.local.json` < `.env` / 环境变量。
两个本机文件均已被 `.gitignore` 忽略；模板见
[config/config.example.json](config/config.example.json) 与 [.env.example](.env.example)。
所有外部工具路径、Agent 命令与预处理参数都可在这两处覆盖，代码中不写死任何盘符。
若 PATH 上的 `python` 命中应用商店占位符，请改用真实解释器绝对路径
（见部署蓝图第 1 节）。

部署者（或本机 AI Agent）请按 [AGENT_BOOTSTRAP.md](AGENT_BOOTSTRAP.md) 完成：

1. 用 `python -m src.common.doctor` 一键体检，按提示补齐 Python / FFmpeg /
   转写引擎 / OCR / Poppler / XeLaTeX / 中文字体；
2. 配置主 / 备 CLI Agent（qoder / codex / claude / gemini 或任意本地命令行工具）；
3. 若本机没有任何可用 CLI，可显式启用 OpenAI 兼容接口兜底（默认关闭）；
4. 以 `.env` / 本机私有配置接线，不向仓库写入任何凭据；
5. 跑通隐私门禁与单元测试后，再继续实现后续阶段。

## 6. 隐私门禁

```powershell
python tools/check_privacy.py          # 默认读取 E:\.secrets\privacy_patterns.txt
python tools/check_privacy.py --list   # 只看会检查哪些类别（值一律打码）
```

- 规则文件位于**仓库之外**，格式见 [tools/privacy_patterns.example.txt](tools/privacy_patterns.example.txt)；
  支持 `literal|`（忽略大小写字面量）、`regex|` / `regex_i|`（正则）与 `allow_binary|`（人工确认的二进制文件）。
- 扫描范围：仓库内全部受版本控制的文件 + 未跟踪但未被忽略的文件（自动尊重 `.gitignore`）。
- 内置兜底规则：本机用户目录绝对路径、常见令牌形态、身份证号、个人邮箱地址。
- 退出码：`0` 干净 / `1` 有命中 / `2` 规则文件缺失或格式错误。
- 提交或发布前必须确认**零命中**；命中时报告只显示打码后的片段与行号，不回显原文。
- `.gitignore` 已屏蔽 `inbox/*`、`work/`、`output/`、`state/`、全部音视频 / PDF / 图片 / Office 产物、
  `.env`、令牌与私有规则文件，确保门禁扫描不到也不泄露任何素材。
- `.env.example` 与 `config/config.example.json` 只含占位符，允许入库；
  真实的 `.env` / `config.local.json` 永远不入库。

## 7. 免责声明

- 输入素材的版权、课堂录制许可与其中涉及的个人信息，由使用者自行取得授权并承担全部责任。
- 请勿将任何未脱敏的课堂内容、个人信息或平台凭据提交到公开仓库。
- 本仓库不提供任何破解、绕过平台限制或批量抓取能力；工具输出仅供个人学习参考。
