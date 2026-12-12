# -*- coding: utf-8 -*-
"""阶段 2.5：把阶段 2 产物装配成 context_bundle.md。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from ..common.atomic import atomic_write_text
from ..common.config import load_config
from ..common.logging import JsonlLogger
from ..preprocess.params import AUDIO_SUFFIXES
from .board import frame_lines
from .pdf import slice_pdf
from .speech import compress_segments, plain


class ContextError(RuntimeError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _session_pdf(session: Path, value: str) -> Path | None:
    if not value:
        return None
    candidate = (session / value).resolve()
    try:
        candidate.relative_to(session.resolve())
    except ValueError:
        raise ContextError(f"PDF 路径越出会话目录：{value}") from None
    return candidate if candidate.suffix.lower() == ".pdf" else None


def _pdf_specs(session: Path, meta: Mapping[str, Any]) -> list[dict[str, Any]]:
    specs = []
    for key, default_name, label in (
            ("slides", "slides.pdf", "课件 / 讲义"),
            ("textbook", "textbook.pdf", "教材")):
        section = meta.get(key) if isinstance(meta.get(key), Mapping) else {}
        file_value = str(section.get("file") or "")
        explicit = bool(file_value)
        value = file_value or f"docs/{default_name}"
        path = _session_pdf(session, value)
        try:
            offset = int(section.get("page_offset") or 0)
        except (TypeError, ValueError):
            offset = 0
        specs.append({"label": label, "path": path, "offset": offset,
                      "explicit": explicit, "value": value})
    return specs


def build_context(session_dir: str | Path, work_dir: str | Path,
                  cfg: Mapping[str, Any] | None = None,
                  meta: Mapping[str, Any] | None = None,
                  logger: JsonlLogger | None = None) -> dict[str, Any]:
    cfg = dict(cfg or load_config())
    session = Path(session_dir).expanduser().resolve()
    work = Path(work_dir).expanduser().resolve()
    if not session.is_dir():
        raise ContextError(f"会话目录不存在：{session}")
    if not work.is_dir():
        raise ContextError(f"中间产物目录不存在：{work}（请先完成阶段 2）")
    if meta is None:
        meta = _read_json(session / "meta.json")

    transcript_path = work / "transcript.json"
    transcript = _read_json(transcript_path)
    segments = transcript.get("segments") if isinstance(transcript, dict) else None
    if not segments:
        raise ContextError("缺少 transcript.json 或其 segments 为空（请先完成阶段 2）。")

    warnings: list[str] = []
    report = _read_json(work / "extraction_report.json")
    frames = report.get("frames") if report.get("ok") is True else None
    if not frames:
        stats = report.get("stats") or {}
        source = str((report.get("input") or {}).get("video") or "")
        audio_source = Path(source).suffix.lower() in AUDIO_SUFFIXES
        if not (report.get("ok") is True and
                (audio_source or int(stats.get("frame_count") or 0) == 0)):
            warnings.append("未找到 extraction_report.json 的有效 frames，板书区将为空。")
        frames = []

    speech = compress_segments(segments)
    board, board_stats = frame_lines(frames, work)
    board_extra_path = work / "board_ocr.md"
    if board_extra_path.is_file():
        board_extra = board_extra_path.read_text(
            encoding="utf-8-sig", errors="replace").strip()
        if board_extra:
            board += ["", "### 上传的板书照片 OCR", "", board_extra]
    overviews = ((report.get("output") or {}).get("overview_sheets") or []) if report else []

    topic = str(meta.get("title") or meta.get("session_id") or session.name)
    references: list[str] = []
    pdf_sources = 0
    for spec in _pdf_specs(session, meta):
        path = spec["path"]
        if path is None or not path.is_file():
            if spec["explicit"]:
                warnings.append(f"{spec['label']}文件不存在：{spec['value']}，已跳过。")
            continue
        pdf_sources += 1
        try:
            references.extend(slice_pdf(path, spec["label"], topic, spec["offset"],
                                        cfg, warnings))
        except Exception as exc:  # noqa: BLE001  局部异常隔离：单个 PDF 不阻断主链路
            warnings.append(
                f"{spec['label']} `{path.name}` 读取失败（{type(exc).__name__}：{exc}），"
                "已跳过课件切片，主讲义上下文继续生成。")

    header = [
        "# 阶段 2.5 精编上下文", "",
        "> 本文件已整合 ASR 时间轴、板书 OCR 与教材页码切片。请一次性完整读取，",
        "> 禁止用 offset/limit 分页；只有 OCR 明确失真的公式才回看对应单帧。",
    ]
    if overviews:
        header.append("> 优先读总览图：" + "、".join(f"`{name}`" for name in overviews) +
                      "；整讲单帧回看不超过 8 张。")
    sections = [
        header,
        ["## ASR 时间轴", *(speech or ["暂无有效 ASR 文本。"])],
        [f"## 板书 OCR（保留 {board_stats['kept']} / {board_stats['total']} 帧）",
         *(board or ["暂无板书 OCR。"])],
        ["## 教材与参考讲义",
         *(references or ["暂无可定位的本地教材或参考讲义。"])],
    ]
    if warnings:
        sections.append(["## 生成警告", *[f"- {item}" for item in warnings]])

    bundle_path = work / "context_bundle.md"
    atomic_write_text(bundle_path, "\n\n".join("\n".join(block) for block in sections) + "\n")

    payload = {
        "ok": True,
        "schema_version": "1",
        "session_id": session.name,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "bundle": str(bundle_path),
        "inputs": {"transcript": str(transcript_path),
                   "report": str(work / "extraction_report.json"),
                   "pdf_sources": pdf_sources},
        "stats": {"speech_lines": len(speech),
                  "board_total": board_stats["total"],
                  "board_kept": board_stats["kept"]},
        "warnings": warnings,
    }
    atomic_write_text(work / "context_report.json",
                      json.dumps(payload, ensure_ascii=False, indent=2))
    if logger is not None:
        logger.info("context_done", bundle=str(bundle_path),
                    warnings=len(warnings), pdf_sources=pdf_sources)
    return payload
