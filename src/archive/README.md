# archive · 阶段 5：归档与下游工作台契约（已实现）

把一讲的产物统一落到 `output/<prefix>/<session_id>/`，生成稳定的
`session_manifest.json`，供后续独立的复习 / 刷题工作台仓库增量消费。

```powershell
python -m src.archive run inbox/<session_id> --work-root work --output-root output --json
python -m src.archive run inbox/<session_id> --no-quarantine   # 不移动源素材
```

## 归档目录

```text
output/<prefix>/<session_id>/
├─ <stem>.md                     笔记 Markdown
├─ <stem>.tex                    XeLaTeX 源码
├─ <stem>.log                    编译日志（保留）
├─ assets/                       笔记引用图片
├─ PDF/<stem>.pdf                编译成功时的成品
├─ tasks.json / tasks.md         课后任务 sidecar
├─ extraction_report.json        阶段 2 报告
├─ export_report.json            阶段 4 报告
├─ context_bundle.md             阶段 2.5 上下文包
└─ session_manifest.json         下游消费的唯一入口
```

## `session_manifest.json`（schema_version 1.0）

```json
{
  "schema_version": "1.0",
  "pipeline": "local_study_core",
  "pipeline_version": "0.1",
  "generated_at": "2026-03-02T21:30:00+08:00",
  "session": {
    "session_id": "2026-03-02_la-05",
    "title": "线性变换与矩阵表示",
    "lecture_date": "2026-03-02",
    "section": "3-4",
    "domain": "math",
    "semester": "2026-2027-fall",
    "notes_prefix": "LA",
    "media_kind": "video"
  },
  "source": {
    "name": "lecture.mp4",
    "sha256": "<64 hex>",
    "size_bytes": 123456789,
    "quarantined": true,
    "archive_path": "inbox/<session_id>/_archive/lecture.mp4"
  },
  "artifacts": {
    "notes_markdown": { "path": "<stem>.md", "sha256": "<64 hex>", "size_bytes": 1234 },
    "notes_tex":      { "path": "<stem>.tex", "sha256": "<64 hex>", "size_bytes": 5678 },
    "notes_pdf":      { "path": "PDF/<stem>.pdf", "sha256": "<64 hex>", "size_bytes": 9012 },
    "tasks_json":     { "path": "tasks.json", "sha256": "<64 hex>", "size_bytes": 456 },
    "tasks_markdown": { "path": "tasks.md", "sha256": "<64 hex>", "size_bytes": 123 },
    "extraction_report": { "path": "extraction_report.json", "sha256": "<64 hex>", "size_bytes": 2345 },
    "export_report":  { "path": "export_report.json", "sha256": "<64 hex>", "size_bytes": 345 },
    "context_bundle": { "path": "context_bundle.md", "sha256": "<64 hex>", "size_bytes": 6789 }
  },
  "compile": {
    "status": "ok",
    "pdf_present": true,
    "pdf_bytes": 9012,
    "rounds": 2,
    "log_fatal": false,
    "warnings": ["Overfull \\hbox ..."]
  },
  "tasks": { "count": 1, "categories": { "homework": 1 }, "with_due_date": 1 },
  "files": {
    "<stem>.md": { "sha256": "<64 hex>", "size_bytes": 1234 },
    "PDF/<stem>.pdf": { "sha256": "<64 hex>", "size_bytes": 9012 },
    "assets/frame_0001.jpg": { "sha256": "<64 hex>", "size_bytes": 4567 }
  }
}
```

### 字段规范（下游必须按此消费）

| 字段 | 稳定语义 |
| --- | --- |
| `schema_version` | 清单结构版本；目前 `1.0` |
| `pipeline_version` | 本项目版本；v0.1 |
| `session.*` | 会话元数据，全部来自 `meta.json`，缺失写空串；`session.semester` 为可选学期标识，原样透传 |
| `source.sha256` | 原始媒体内容指纹；幂等与去重依据 |
| `source.archive_path` | 仓库相对路径或 `<session>/_archive/...`；未隔离时为空串 |
| `artifacts.*` | 关键产物指针；缺失产物为 `null` |
| `compile.status` | `ok` / `failed` 系列 / `skipped`（未执行导出） |
| `files` | 归档目录内**全部**文件的相对路径与 SHA-256（不含 manifest 自身） |
| `tasks.count` | 课后任务条数；`categories` 为类别直方图 |

- 所有路径均为**相对路径**（POSIX 风格），禁止写入本机绝对路径。
- 增量消费建议：定期读取 `state/processed.json` 中 `status=archived` 的记录，
  对比 `manifest_sha256` 或 `generated_at` 决定是否重新导入。
- 清单文件本身不进入 `files`，避免自引用哈希。

## 幂等状态（`state/processed.json`）

```json
{
  "schema_version": "1",
  "records": [
    {
      "session_id": "...",
      "status": "archived",
      "source_sha256": "<64 hex>",
      "source_name": "lecture.mp4",
      "archive_dir": "output/LA/<session_id>",
      "manifest": "output/LA/<session_id>/session_manifest.json",
      "manifest_sha256": "<64 hex>",
      "compile_status": "ok",
      "archived_at": "2026-03-02T21:30:00+08:00",
      "pipeline_version": "0.1"
    }
  ]
}
```

- 幂等键：`session_id + source_sha256`；清单文件存在才算已归档。
- 同一会话换素材（哈希变化）会作为新版本重新归档并更新同名记录。
- 仓库内路径写相对路径；会话/输出在仓库外时写绝对路径（状态文件不入库）。

## 源素材隔离（可选）

- 默认开启（`archive.quarantine_source = true`），移动到
  `inbox/<session_id>/_archive/`，等同于 `_to_delete` 的会话级隔离；
- SHA-256 复核；同名同哈希跳过移动，同名不同哈希追加短哈希后缀；
- 只移动、不删除；隔离失败只记警告，不阻断文本产物归档；
- 用 `--no-quarantine` 或配置关闭。

## 验收前提

- 输出目录中存在唯一的 `.tex` 与至少一个 Markdown；
- 缺少笔记源文件 → 抛 `ArchiveError`，不写清单、不写状态；
- PDF 缺失不阻断归档，`compile.status` 如实记录。

测试：`python -m unittest tests.test_archive -v`。
