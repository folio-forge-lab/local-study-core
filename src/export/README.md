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

## 跨讲合订本（`compendium.py`）

```powershell
python -m src.export compendium --prefix <prefix>
python -m src.export compendium --prefix <prefix> --no-pdf
```

- 扫描 `output/<prefix>/*`，跳过 `_compendium`、隐藏目录与下划线目录；
  优先读取 `session_manifest.json`，缺失时兼容仅含 `.md/.tex` 的目录；
  跳过空堂与标记 `skipped/empty` 的会话。
- 按 `(lecture_date, session_id)` 升序聚合，生成统一目录、显式锚点与分隔标题；
  Markdown 标题整体下移一级，图片 `assets/...` 重写为 `../<session_id>/assets/...`
  （不复制图片）；TeX 的 `\includegraphics{assets/...}` 同样重写。
- 固定文件名覆盖更新到 `output/<prefix>/_compendium/`：

```text
<prefix>_compendium.md
<prefix>_compendium.tex        （复用 sanitizer 预清洗）
<prefix>_compendium.pdf        （成功时原子覆盖旧文件）
<prefix>_compendium.log
compendium_manifest.json
```

- PDF 先在 `output/<prefix>/.compendium-build-*` 临时目录编译；
  成功才通过 `common/atomic.py` 原子覆盖旧 PDF。未安装 TeX、编译失败或
  `--no-pdf` 时保留原有可用 PDF，并在清单 `compile.status` 记录降级状态。
- 同一 prefix 使用 `_compendium/.compendium.lock` 互斥，防止并发写冲突。
- 会话侧：`python -m src.session run ... --build-compendium` 与
  `python -m src.session batch --build-compendium` 会在归档完成后按本轮涉及的
  prefix 自动覆盖更新合订本。

测试：`python -m unittest tests.test_export -v`（含排序、图片重写、
二次构建覆盖、编译失败保护与并发锁）。
