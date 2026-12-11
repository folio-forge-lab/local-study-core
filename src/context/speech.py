# -*- coding: utf-8 -*-
"""ASR 时间轴压缩：30 秒窗口、去语气词、邻句去重。"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable

FILLERS = {"嗯", "呃", "啊", "哦", "嗯嗯"}
ASR_NOISE = {"字幕制作贝尔", "字幕製作貝爾"}


def normalize(text: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def plain(text: str) -> str:
    return " ".join(str(text or "").split())


def clock(seconds: float) -> str:
    total = max(0, int(float(seconds)))
    hours, remainder = divmod(total, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def compress_segments(segments: Iterable[dict[str, Any]],
                      window_seconds: float = 30.0) -> list[str]:
    lines: list[str] = []
    start: float | None = None
    previous = ""
    group: list[str] = []

    def flush() -> None:
        nonlocal group
        if group:
            lines.append(f"- [{clock(start or 0)}] " + " ".join(group))
        group = []

    for segment in segments:
        text = plain(segment.get("text"))
        key = normalize(text)
        if not key or key in FILLERS or key in ASR_NOISE:
            continue
        second = float(segment.get("start") or 0.0)
        if start is None or second - start >= window_seconds:
            flush()
            start = second
        if key != previous:
            group.append(text)
        previous = key
    flush()
    return lines
