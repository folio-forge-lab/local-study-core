# synthesize · 阶段 3：笔记合成（已实现）

把「上下文包 + 模板 + 学科插件 + 路径约定」装配成一份**单回合可收口**的
Agent 请求，交给 [agent](../agent/README.md) 无头执行，并对 Agent 交付的
Markdown / TeX 做结构校验与命名收口。

```powershell
python -m src.synthesize run inbox/<session_id> --work-root work --output-root output --json
```

- CLI Agent 模式：提示词引用本地文件路径，Agent 直接写产物。
- API 兜底模式：`prompt_builder` 自动把底座、学科插件与上下文包**内联**进
  提示词，响应按 `{"markdown": "...", "tex": "..."}` 落盘。
- 若存在课后任务 sidecar 而讲义缺少「【本讲课后任务提示】」小节，
  运行器会用 sidecar 内容**静态补写**该区块，再进入结构校验。

本模块不直接调用模型，也不包含任何联网代码；模型能力完全来自本机已登录的
CLI Agent。

## 输入

| 来源 | 说明 |
| --- | --- |
| `work/<id>/context_bundle.md` | 阶段 2.5 产物（必需） |
| `work/<id>/extraction_report.json` | 缓存有效性判定（必需） |
| `work/<id>/tasks.md` / `lecture_tasks.md` | 课后任务 sidecar（可选，强制保留小节） |
| `inbox/<id>/meta.json` | `title` / `domain` / `notes_prefix` / `section` 等 |
| `prompts/session_brief.md` | 请求模板，变量见 [prompts/README.md](../../prompts/README.md) |
| `prompts/note_template.md` + `prompts/domains/<domain>.md` | 笔记底座与学科插件 |
| `agent` 路由配置 | 主用 / 备用 CLI、超时与预算 |

## 输出

1. **渲染后的请求文本**：落盘到 `work/<id>/prompt.txt`（便于排障与复现）。
2. **交给 Agent 的产物契约**（Agent 直接写入）：

```text
output/<prefix>/<session_id>/
├─ <stem>.md         完整 Markdown 笔记
├─ <stem>.tex        可独立编译的 XeLaTeX 源文件
├─ assets/           笔记引用的板书 / PPT 截图
└─ （docx 可选，由导出阶段生成）
```

3. **交付校验报告**（本模块产出，写回 `work/<id>/synthesize_check.json`）：

```json
{
  "ok": true,
  "stem": "<prefix>_<date>_第3-4节_<topic>",
  "markdown_path": "output/<prefix>/<id>/<stem>.md",
  "tex_path": "output/<prefix>/<id>/<stem>.tex",
  "checks": {
    "markdown_exists": true,
    "tex_exists": true,
    "has_metadata_block": true,
    "has_anchor_section": true,
    "has_cross_lecture_table": true,
    "has_machine_index": true,
    "has_tasks_section": true,
    "images_resolvable": true
  },
  "warnings": []
}
```

## 关键规则

### 1. 单回合收口

- 一个会话 = 一个独立的无头 Agent 回合。
- 回合内必须依序完成：读取缓存 → 精读上下文包 → 写 Markdown → 写 TeX。
- **编译与归档都不由 Agent 执行**：`export` 与 `archive` 阶段由编排器在回合结束后本地收口；
  Agent 不运行 XeLaTeX、不移动、不删除任何原始素材。
- **禁止**把写入丢到后台后提前结束回合；退出码 0 但产物缺失按失败处理。
- 若本地已预提取（推荐），请求中必须写明「禁止重复运行提取」，避免 Agent 重复烧机时。

### 2. 效率约束（写入请求模板）

- `context_bundle.md` 一次性完整读取，禁止 `offset/limit` 分页。
- Markdown 与 TeX 一次性成文；修正合并为一次批量修改。
- 单帧回看不超过 8 张，优先读 `frames_overview_*.jpg`。
- 编译由固定入口完成，最多两轮「读 Error 行 → 修复 → 重跑」。

### 3. 命名收口

```text
<notes_prefix>_<YYYY-MM-DD>_第X-Y节_<短主题>     # 有节次信息
<notes_prefix>_<YYYY-MM-DD>_<短主题>              # 无节次信息
```

- 日期与节次优先从 `meta.json` 取，缺失时从媒体文件名解析。
- 短主题从成文后的标题 / 页眉提炼，建议不超过 30 字；
  去掉课程名、日期、`_笔记`、哈希等重复后缀。
- 禁用 Windows 非法字符 `\ / : * ? " < > |`。
- 同名冲突追加 `_2`、`_3`，绝不覆盖。
- 禁止用课程编号、录制时间戳或哈希作为文件名。

### 4. 交付结构校验

Agent 交付后必须校验（只校验，不代写内容）：

- 元数据列表后存在「讲前锚点」小节（3–5 个疑问句 + 一句话结论）。
- 正文同时出现「课件/板书主干」「课堂直觉与口头补充」「考前暗示与易错点」
  三类分层框；学术框（定义/定理/例题等）不得与主干框重复承载同一内容。
- 四段正文之后存在「纵向知识网络：跨讲概念对照表」，表头逐字匹配模板。
- 文末存在机器可读索引折叠块（YAML 字段齐全、无作业时写 `[]`）。
- 若有 `lecture_tasks.md` → 文末必须保留「本讲课后任务提示」小节。
- 引用的 `assets/` 图片真实存在。

校验失败 → 不进入 `export`；把缺失项写回请求，允许一次补充回合。

### 5. 目录纪律

- Agent 只允许写 `work/<id>/` 与 `output/<prefix>/<id>/`；原素材只读（归档由阶段 5 执行）。
- 禁止访问其他会话目录与 `_archive/`。
- 禁止调用联网工具、禁止自行安装软件、禁止删除任何文件。

## 失败模式

| 症状 | 判定 |
| --- | --- |
| Agent 退出码 0 但无 `.md` / `.tex` | 失败，保留日志，下轮重试 |
| 只有 `.md` 无 `.tex` | 失败（导出硬依赖 TeX） |
| 校验项缺失 | 失败，允许一次补充回合 |
| Agent 超时 | 由 `agent` 模块按主备策略处理 |

## 实现文件

| 文件 | 职责 |
| --- | --- |
| `naming.py` | `<prefix>_<date>_<section>_<topic>`、非法字符清理、冲突后缀 |
| `prompt_builder.py` | 变量装配、CLI 模板渲染、API 内联提示词 |
| `validate.py` | 交付结构校验（锚点 / 分层框 / 对照表 / 索引 / 图片 / TeX） |
| `run.py` | 串起渲染 → Agent/API → 任务区块补写 → 校验 → 报告 |
| `cli.py` | `run` 子命令 |

测试：`python -m unittest tests.test_synthesize -v`。
