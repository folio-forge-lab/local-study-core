# archive · 阶段 5：验收归档与已处理清单

负责会话的**收口**：确认成品有效、学习资产齐全后，把原始素材移动到会话内的
`_archive/`，并向全局清单登记。任何一步不满足都保持原状并如实报告阻断原因。

## 输入

| 来源 | 说明 |
| --- | --- |
| `inbox/<id>/<media>` | 原始素材（仍然存在且哈希未变） |
| `output/<id>/PDF/<stem>.pdf` | 阶段 4 成品 |
| `output/<id>/<stem>.md/.tex/.log` + `assets/` | 笔记源文件与编译旁证 |
| `work/<id>/` | 转录、关键帧、OCR、上下文包、sidecar |
| `state/processed.json` | 全局已处理清单（唯一一份） |

## 输出

1. **移动原素材**：`inbox/<id>/<media>` → `inbox/<id>/_archive/<media>`。
2. **清单记录**（追加到 `state/processed.json`）：

```json
{
  "schema_version": "1",
  "records": [
    {
      "session_id": "2026-03-05_la-12",
      "status": "archived",
      "original_name": "lecture12.mp4",
      "original_sha256": "<64 hex>",
      "size_bytes": 0,
      "archive_path": "inbox/2026-03-05_la-12/_archive/lecture12.mp4",
      "pdf_path": "output/2026-03-05_la-12/PDF/<stem>.pdf",
      "pdf_bytes": 0,
      "completed_at": "2026-03-05T23:59:00",
      "engine": { "asr": "whisper.cpp", "ocr": "rapidocr" },
      "warnings": []
    }
  ]
}
```

3. **归档回执**（stdout JSON）：已移动列表、跳过列表（含原因）、阻断列表（含原因）。

## 验收前提（全部满足才允许移动）

- [ ] 对应 PDF 存在、位于 `output/<id>/PDF/`、字节数 > 0、页数 > 0。
- [ ] Markdown / TeX / 编译日志齐全。
- [ ] 关键帧、总览图、`transcript.*`、`slides_ocr.md`、`extraction_report.json`
      、`context_bundle.md` 完整保留在 `work/<id>/`。
      纯音频会话按「本无板书帧」通过，不得因 `frame_count = 0` 阻断。
- [ ] 素材与讲次的对应关系唯一（`session_id` + 媒体文件名 + 哈希），
      禁止只按修改时间猜测。
- [ ] 原始素材仍存在，当前 SHA-256 与阶段 0 记录一致。

## 移动规则

1. **只移动、不删除**：本模块永远不允许物理删除任何文件。
2. **先验收、后移动**：禁止「先移动再补检查」。
3. **同名冲突**：`_archive/` 已有同名文件时先比 SHA-256：
   - 相同 → 跳过移动，仍视为已处理（幂等）；
   - 不同 → 目标文件名追加短哈希后缀（如 `name__a1b2c3d4.mp4`），严禁覆盖。
4. **跨盘移动**：先复制到目标临时名 → 校验哈希 → 原子改名 → 再删除源文件；
   任一步失败保持源文件不动。
5. **清单写入顺序**：移动成功且目标哈希复核一致后才写清单；
   清单写入使用临时文件 + 原子替换，避免半写。

## 幂等

- 原路径已不存在，且清单中存在同 `original_sha256` 的 `archived` 记录
  → 视为已完成，跳过并记 `already_archived`。
- `_archive/` 中的文件永远不会被阶段 0 重新当作待处理素材。

## 失败与阻断

| 症状 | 处理 |
| --- | --- |
| PDF 缺失 / 0 字节 | 阻断，原素材不动 |
| 学习资产缺失 | 阻断，列出缺失项 |
| 同名不同哈希且无法追加后缀 | 阻断 |
| 哈希复核失败 | 阻断，保留复制临时文件供排查 |
| 清单写入失败 | 阻断（素材可能已移动，报告需给出实际路径） |

## 规划文件（尚未实现）

- `finalize.py`：验收、移动、回执。
- `manifest.py`：清单 schema、原子读写、幂等查询。
- `safe_move.py`：跨盘移动与同名冲突处理。
