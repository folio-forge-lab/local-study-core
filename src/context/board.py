# -*- coding: utf-8 -*-
"""板书 / PPT 关键帧邻帧二次去重。"""
from __future__ import annotations

from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Iterable

from .speech import normalize, plain


def _relative_frame(path: Any, base: Path) -> Path | None:
    raw = Path(str(path or ""))
    if not raw.parts or raw.is_absolute() or raw.drive or ".." in raw.parts:
        return None
    candidate = base / raw
    try:
        candidate.resolve().relative_to(base.resolve())
    except (OSError, ValueError):
        return None
    return candidate


def _pixel_signature(path: Path) -> bytes | None:
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(path) as image:
            return image.convert("RGB").resize((64, 64), Image.Resampling.BOX).tobytes()
    except OSError:
        return None


def _mean_delta(first: bytes, second: bytes) -> float:
    if not first or not second or len(first) != len(second):
        return 0.0
    return sum(abs(a - b) for a, b in zip(first, second)) / len(first)


def frame_lines(frames: Iterable[dict[str, Any]], work_dir: Path
                ) -> tuple[list[str], dict[str, int]]:
    """返回 (markdown 行, 统计)。图片缺失时退化为纯文本去重。"""
    lines: list[str] = []
    previous: tuple[str, bytes | None] | None = None
    total = 0
    kept = 0
    for frame in sorted(frames or [], key=lambda row: float(row.get("time_sec") or 0)):
        total += 1
        relative = _relative_frame(frame.get("path", ""), work_dir)
        if relative is None:
            continue
        text = plain(frame.get("ocr_text"))
        key = normalize(text)
        pixels = _pixel_signature(relative) if relative.is_file() else None
        if previous is not None:
            old_key, old_pixels = previous
            if pixels is not None and old_pixels is not None and pixels == old_pixels:
                continue
            if len(key) >= 16 and len(old_key) >= 16 and \
                    SequenceMatcher(None, old_key, key, autojunk=False).ratio() >= 0.96:
                if pixels is None or old_pixels is None:
                    continue
                if _mean_delta(pixels, old_pixels) < 1:
                    continue
        previous = (key, pixels)
        kept += 1
        lines.append(f"- [{frame.get('timestamp', '时间待核对')}] "
                     f"{Path(frame.get('path', '')).as_posix()}  {text}".rstrip())
    return lines, {"total": total, "kept": kept}
