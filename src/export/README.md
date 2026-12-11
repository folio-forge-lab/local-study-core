# export · 阶段 4：TeX 编译与验收（已实现）

把 Agent 交付的 `<stem>.tex` 清洗后编译两遍 XeLaTeX，PDF 存在且大于 0 字节
是唯一硬判据；排版 warning 只进报告，不阻断交付。

```powershell
python -m src.export run inbox/<session_id> --work-root work --output-root output --json
python -m src.export sanitize output/<prefix>/<session_id>/<stem>.tex
```

## 输入 / 输出

| 项 | 说明 |
| --- | --- |
| 输入 | `output/<prefix>/<session_id>/<stem>.tex` |
| 输出 PDF | `output/<prefix>/<session_id>/PDF/<stem>.pdf` |
| 编译日志 | `output/<prefix>/<session_id>/<stem>.log` |
| 机器报告 | `work/<session_id>/export_report.json` |
| 清理中间件 | 构建目录 `.xelatex-*` 用后即删；`.tex` 源码始终保留 |

## XeLaTeX 定位

顺序：`paths.xelatex` → `LOCAL_STUDY_XELATEX` → 常见发行版目录 → PATH。
常见目录由 [src/common/toolchain.py](../common/toolchain.py) 的
`xelatex_fallbacks()` 生成，全部基于环境变量与家目录（MiKTeX、TinyTeX、
TeX Live 的常见安装位置），不写死用户名或盘符。

## 预清洗（`sanitizer.py`）

只修复无歧义问题，无法安全判定时抛 `UnsafeTeX` 并保留源码：

- 正文环境中未转义的 `_` 与 `&` 转义（数学环境不受影响）；
- 可安全闭合的行内 `$...$`（跨行 / 含中文 / 以运算符结尾等歧义情况拒绝修复）；
- 可自动闭合的列表 / 引用 / 对齐类环境；
- 不触碰 `verbatim` / `lstlisting` / `tikzpicture` 等不透明环境；
- 含 `\catcode` / `\ExplSyntaxOn` 的文档直接跳过。

## 编译与验收

- `xelatex -interaction=nonstopmode -halt-on-error -no-shell-escape` 两遍；
- 便携 MiKTeX 自动附加 `-disable-installer`；
- 构建在独立临时目录，成功后才原子复制到 `PDF/`；
- **通过硬判据**：两遍退出码为 0 且 PDF > 0 字节；
- warning（Overfull/Underfull/Missing character 等）只写入报告；
- 未安装 XeLaTeX / 编译失败：保留 `.tex`、写出报告，返回
  `status = missing_xelatex | compile_failed | pdf_missing | sanitize_failed`；
  会话编排仍会继续归档文本产物。

## `export_report.json`

```json
{
  "ok": true,
  "status": "ok",
  "rounds": 2,
  "pdf_path": ".../PDF/<stem>.pdf",
  "pdf_bytes": 12345,
  "log_path": ".../<stem>.log",
  "log_fatal": false,
  "warnings": ["Overfull \\hbox ..."],
  "sanitized": false,
  "source_preserved": true,
  "error": ""
}
```

测试：`python -m unittest tests.test_export -v`。
