# export · 阶段 4：TeX 编译与成品验收

把 Agent 产出的 `<stem>.tex` 编译为最终 PDF，并完成可机器判定的验收。
编译入口由部署者提供（默认本机 XeLaTeX 两遍），本模块不内置任何 TeX 发行版假设。

## 输入

| 来源 | 说明 |
| --- | --- |
| `output/<id>/<stem>.tex` | Agent 写出的 XeLaTeX 源文件 |
| `output/<id>/assets/` | 正文引用的图片 |
| 编译入口 | 部署者确认的脚本或命令（见 AGENT_BOOTSTRAP.md） |
| `xelatex` | 本机 TeX 发行版；必须支持中文与模板所需宏包 |

## 输出

```text
output/<session_id>/
├─ PDF/<stem>.pdf     最终成品（验收目标）
├─ <stem>.log         编译日志（验收旁证，必须保留）
└─ <stem>.docx        可选：Word 版本（不参与硬验收）
```

验收报告写入 `work/<id>/export_report.json`：

```json
{
  "ok": true,
  "tex_path": "output/<id>/<stem>.tex",
  "pdf_path": "output/<id>/PDF/<stem>.pdf",
  "pdf_bytes": 0,
  "compile_rounds": 2,
  "log_present": true,
  "log_fatal": false,
  "warnings": []
}
```

## 关键规则

### 1. 编译前清洗

- 先跑本地 TeX 预清洗：检查 `$$` 成对、数学环境闭合、花括号平衡、
  表格内竖线未被误转义、Unicode 与全角字符未进入公式环境。
- 清洗只做**文本层修复**，不得改动模板导言区与宏包集合，
  不得靠修改编译脚本绕过源文件错误。

### 2. 编译策略

- XeLaTeX **两遍**（目录 / 交叉引用需要第二遍）。
- 每份最多两轮「编译 → 只读 `.log` 的 Error 行 → 修复源文件 → 重跑」，
  不允许整篇重读日志。
- 编译失败时必须保留失败日志，并在报告中摘录前若干条 Error 行。
- 不得静默切换到其他 TeX 引擎或发行版；入口失效应报环境错误而非降级。

### 3. 验收判定

硬判据（全部满足才算成功）：

1. 编译入口退出码为 0；
2. `output/<id>/PDF/<stem>.pdf` 存在且字节数 > 0；
3. PDF 可打开且页数 > 0（可用 `pdfinfo` 或等价库读取）；
4. 同名 `.log` 存在且不含致命错误（`Fatal error`、`Emergency stop`、
   `LaTeX Error`、`Undefined control sequence`）。

非阻断项：

- `.log` 缺失：只记警告，不阻断归档与后续流程。
- PDF 体积偏小（例如 < 100 KB）：只作质量提示，不判失败。

### 4. 图片与资源

- `\includegraphics` 引用的文件必须存在于 `output/<id>/assets/`
  或 TeX 可解析的相对路径；缺失图片 = 验收失败。
- 编译产生的 `.aux` / `.toc` / `.out` 等临时文件可清理；
  `.log` 必须保留。

## 失败模式

| 症状 | 判定 |
| --- | --- |
| 两轮修复后仍编译失败 | 失败，保留 `.log`，不进入归档 |
| PDF 为 0 字节 | 失败 |
| PDF 缺失但日志显示成功 | 失败（以产物为准） |
| 图片缺失 | 失败，回到 `synthesize` 补充 |

## 规划文件（尚未实现）

- `sanitize.py`：TeX 文本层预清洗。
- `compile.py`：两遍 XeLaTeX、超时与日志采集。
- `verify.py`：PDF / 页数 / 日志致命行验收。
- `docx.py`：可选 Word 导出（不参与硬判据）。
