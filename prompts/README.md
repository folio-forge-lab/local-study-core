# prompts · 提示词模板

本目录只存放**纯文本模板**，不包含任何业务逻辑或凭据。
模板使用 `{{variable}}` 占位符，由 `src/synthesize/prompt_builder.py`（规划中）渲染。

## 1. 文件说明

| 文件 | 作用 |
| --- | --- |
| `session_brief.md` | 单会话精编请求模板：路径、阶段、缓存、效率、命名、归档约束 |
| `note_template.md` | 通用笔记底座：结构、分层框、跨讲对照、自测题、机器可读索引 |
| `domains/<domain>.md` | 学科插件：在底座之上加严，不得删减底座模块 |
| `domains/README.md` | 学科插件的加载与覆盖规则 |

## 2. 渲染变量

| 变量 | 示例 | 来源 |
| --- | --- | --- |
| `{{session_id}}` | `2026-03-05_la-12` | 目录名 |
| `{{media_path}}` | `inbox/<id>/lecture12.mp4` | 阶段 0 扫描 |
| `{{media_kind}}` | `video` / `audio` | 扩展名或 `meta.audio_only` |
| `{{session_dir}}` | `inbox/<id>` | 契约 |
| `{{work_dir}}` | `work/<id>` | 契约 |
| `{{output_dir}}` | `output/<prefix>/<id>` | 契约 |
| `{{pdf_dir}}` | `output/<prefix>/<id>/PDF` | 契约 |
| `{{archive_dir}}` | `inbox/<id>/_archive` | 契约 |
| `{{manifest_path}}` | `state/processed.json` | 契约 |
| `{{stem}}` | `<prefix>_<date>_第3-4节_<topic>` | [src/synthesize](../src/synthesize/README.md) |
| `{{naming_rule}}` | 命名口径全文 | [src/synthesize](../src/synthesize/README.md) |
| `{{title}}` | `第12讲 特征值与对角化` | `meta.title` |
| `{{lecture_date}}` | `2026-03-05` | `meta.lecture_date` |
| `{{section}}` | `第3-4节` | `meta.section` |
| `{{domain}}` | `math` | `meta.domain` |
| `{{domain_plugin}}` | `prompts/domains/math.md` | 按 `domain` 选择 |
| `{{note_template}}` | `prompts/note_template.md` | 固定 |
| `{{cache_note}}` | 见模板 | 阶段 2 缓存状态 |
| `{{tasks_note}}` | 见模板 | `lecture_tasks.md` 是否存在 |
| `{{export_entry}}` | 部署者提供的编译入口 | 环境探测 |
| `{{slides_note}}` | 课件 / 教材路径或「无」 | `meta` + `docs/` |
| `{{mode}}` | `cli` / `api` | 渲染器 |

渲染模式：

- `cli`：`session_brief.md` 只引用本地文件路径，Agent 自行读取；
- `api`：`src/synthesize/prompt_builder.py` 生成内联提示词，把通用底座、
  学科插件与 `context_bundle.md` 全文嵌入，要求模型只返回
  `{"markdown": "...", "tex": "..."}` JSON。API 模式不需要模型访问本地文件。

## 3. 协作纪律

1. **模板不写死路径**：所有路径由变量注入，模板内只出现占位符。
2. **学科插件只加严**：`domains/*.md` 可以增加表达颗粒度、对比表要求、
   证明颗粒度等，但不得删除 `note_template.md` 的模块结构、分层框与
   机器可读索引。
3. **单回合约束写在请求里**：会话请求必须包含「单回合收口」「一次性读取」
   「一次性成文」三类硬约束，不能仅依赖 CLI 的外部超时。
4. **禁止联网指令**：任何模板都不得要求 Agent 访问网络、下载素材或调用云端 API。
5. **隐私**：模板中不得出现真实人名、机构名、课程编号或本机用户名；
   全部使用占位符或 `meta.json` 注入。
