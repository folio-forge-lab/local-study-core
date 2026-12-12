# -*- coding: utf-8 -*-
"""拖拽文件的聚合规则：按文件名中的日期 + 修改时间聚合成课程任务包。

聚合单位是“一天一讲”：同一天的视频/音频、课件 PDF/PPTX 与板书照片会进入
同一个任务包；多个日期自动拆成多个包。标题默认取媒体文件名清洗后的主题。
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from ..preprocess.params import AUDIO_SUFFIXES, VIDEO_SUFFIXES

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif",
                  ".tiff"}
DOC_SUFFIXES = {".pdf", ".pptx", ".ppt"}
ALLOWED_SUFFIXES = VIDEO_SUFFIXES | AUDIO_SUFFIXES | IMAGE_SUFFIXES | DOC_SUFFIXES

DATE_PATTERNS = (
    re.compile(r"(20\d{2})[-_.年](\d{1,2})[-_.月](\d{1,2})"),
    re.compile(r"(20\d{2})(\d{2})(\d{2})"),
)
NOISE_TOKENS = (
    "屏幕录制", "录屏", "录像", "回放", "直播", "完整版", "高清", "原画",
    "课堂", "录音", "音频", "视频", "课程", "网课", "lecture", "recording",
    "video", "audio", "screen", "capture", "slides", "slide", "课件",
    "讲义", "板书", "照片", "笔记", "final", "draft",
)
SEPARATORS = re.compile(r"[_\-.·\s（）()【】\[\]{}]+")


class GroupingError(ValueError):
    pass


def normalize_suffix(name: str) -> str:
    return Path(str(name or "")).suffix.lower()


def classify_suffix(name: str) -> str:
    suffix = normalize_suffix(name)
    if suffix in VIDEO_SUFFIXES:
        return "video"
    if suffix in AUDIO_SUFFIXES:
        return "audio"
    if suffix in DOC_SUFFIXES:
        return "doc"
    if suffix in IMAGE_SUFFIXES:
        return "image"
    return "other"


def _valid_date(year: str, month: str, day: str) -> str:
    try:
        value = datetime(int(year), int(month), int(day))
    except ValueError:
        return ""
    return value.strftime("%Y-%m-%d")


def _date_from_name(name: str) -> str:
    for pattern in DATE_PATTERNS:
        match = pattern.search(str(name or ""))
        if match:
            value = _valid_date(*match.groups())
            if value:
                return value
    return ""


def _date_from_mtime(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0.0
    if number <= 0:
        return ""
    if number > 1e12:  # 毫秒时间戳
        number /= 1000.0
    try:
        return datetime.fromtimestamp(number).strftime("%Y-%m-%d")
    except (OSError, OverflowError, ValueError):
        return ""


def infer_date(name: str, last_modified: Any = None, *,
               now: datetime | None = None) -> str:
    return (_date_from_name(name) or _date_from_mtime(last_modified)
            or (now or datetime.now()).strftime("%Y-%m-%d"))


def clean_topic(name: str) -> str:
    stem = Path(str(name or "")).stem
    for pattern in DATE_PATTERNS:
        stem = pattern.sub(" ", stem)
    text = stem
    for token in NOISE_TOKENS:
        text = re.sub(re.escape(token), " ", text, flags=re.I)
    text = SEPARATORS.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(" _-.")
    if not text:
        return "课程笔记"
    return text[:60].strip() or "课程笔记"


def _ascii_slug(text: str, max_len: int = 28) -> str:
    words = re.findall(r"[a-zA-Z0-9]+", str(text or "").lower())
    slug = "-".join(words)[:max_len].strip("-")
    return slug or "session"


def _file_kind_label(kind: str) -> str:
    return {"video": "视频", "audio": "音频", "doc": "课件",
            "image": "板书", "other": "其他"}[kind]


def _normalize_item(item: Any, index: int) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise GroupingError(f"第 {index} 个文件缺少元数据。")
    name = Path(str(item.get("name") or "").replace("\\", "/")).name
    if not name:
        raise GroupingError(f"第 {index} 个文件名为空。")
    suffix = normalize_suffix(name)
    if suffix not in ALLOWED_SUFFIXES:
        raise GroupingError(
            f"不支持的文件类型：{name}（可用："
            + "、".join(sorted(ALLOWED_SUFFIXES)) + "）")
    try:
        size = int(item.get("size") or 0)
    except (TypeError, ValueError):
        size = 0
    return {
        "name": name,
        "suffix": suffix,
        "kind": classify_suffix(name),
        "kind_label": _file_kind_label(classify_suffix(name)),
        "size": max(0, size),
        "last_modified": item.get("last_modified") or item.get("mtime") or 0,
    }


def group_files(items: Iterable[Any], *, now: datetime | None = None
                ) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    seen: set[tuple[str, int, str]] = set()
    for index, raw in enumerate(items, start=1):
        item = _normalize_item(raw, index)
        key = (item["name"], item["size"], str(item["last_modified"]))
        if key in seen:
            continue
        seen.add(key)
        item["date"] = infer_date(item["name"], item["last_modified"], now=now)
        item["topic"] = clean_topic(item["name"])
        normalized.append(item)

    if not normalized:
        return []

    by_date: dict[str, list[dict[str, Any]]] = {}
    for item in normalized:
        by_date.setdefault(item["date"], []).append(item)

    groups: list[dict[str, Any]] = []
    for index, date in enumerate(sorted(by_date, reverse=True), start=1):
        files = by_date[date]
        files.sort(key=lambda row: ({"video": 0, "audio": 1, "doc": 2,
                                     "image": 3, "other": 4}[row["kind"]],
                                    row["name"].casefold()))
        media = [row for row in files if row["kind"] in ("video", "audio")]
        primary = media[0] if media else None
        topic = primary["topic"] if primary else files[0]["topic"]
        if topic == "课程笔记" and len({row["topic"] for row in files}) == 1:
            topic = files[0]["topic"]
        slug = _ascii_slug(topic if topic != "课程笔记" else "")
        group_id = f"{date}_{slug}" if slug != "session" else f"{date}_session"
        groups.append({
            "group_id": group_id,
            "date": date,
            "title": topic if topic != "课程笔记" else f"{date} 课程笔记",
            "topic": topic,
            "primary_media": primary["name"] if primary else "",
            "media_kind": primary["kind"] if primary else "",
            "ready": primary is not None,
            "warnings": [] if primary else ["缺少音视频文件，无法生成笔记"],
            "counts": {
                "video": sum(1 for row in files if row["kind"] == "video"),
                "audio": sum(1 for row in files if row["kind"] == "audio"),
                "doc": sum(1 for row in files if row["kind"] == "doc"),
                "image": sum(1 for row in files if row["kind"] == "image"),
            },
            "files": files,
        })
    return groups
