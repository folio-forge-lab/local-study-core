# -*- coding: utf-8 -*-
"""extraction_report.json 的写入与缓存校验。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..common.atomic import atomic_write_text

REQUIRED_FILES = ("transcript.md", "transcript.json", "transcript.srt", "slides_ocr.md")


def write_report(path: Path, payload: dict[str, Any]) -> None:
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2))


def read_cache_report(src: Path, out_dir: Path, audio_only: bool,
                      source_sha256: str) -> dict[str, Any] | None:
    """只有报告、输入哈希与全部必需产物都成立时才复用。"""
    report_path = out_dir / "extraction_report.json"
    try:
        report = json.loads(report_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    if report.get("ok") is not True or report.get("mode") != "extract-only":
        return None
    info = report.get("input") or {}
    try:
        recorded = Path(str(info.get("video", ""))).expanduser().resolve()
    except (OSError, ValueError):
        return None
    if os.path.normcase(str(recorded)) != os.path.normcase(str(src)):
        return None
    try:
        if int(info.get("size_bytes") or -1) != src.stat().st_size:
            return None
    except OSError:
        return None
    if str(info.get("sha256") or "").lower() != source_sha256.lower():
        return None
    for name in REQUIRED_FILES:
        path = out_dir / name
        if not path.is_file() or path.stat().st_size == 0:
            return None
    if not audio_only:
        frames = out_dir / "frames"
        if not frames.is_dir() or next(frames.glob("*.jpg"), None) is None:
            return None
        if int((report.get("stats") or {}).get("kept") or 0) <= 0:
            return None
    return report
