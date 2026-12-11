# -*- coding: utf-8 -*-
"""笔记产物命名：<prefix>_<date>_<section>_<topic>。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping

INVALID = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
HASHY = re.compile(r"(?<![0-9a-f])[0-9a-f]{8,}(?![0-9a-f])", re.I)
DATE_RE = re.compile(r"(20\d{2})[-_.年](\d{1,2})[-_.月](\d{1,2})")


def parse_date(value: Any) -> str:
    match = DATE_RE.search(str(value or ""))
    if not match:
        return ""
    year, month, day = (int(part) for part in match.groups())
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return ""
    return f"{year:04d}-{month:02d}-{day:02d}"


def normalize_section(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    match = re.search(r"第?\s*(\d{1,2})\s*[-–—~,，、]\s*(\d{1,2})\s*节?", text)
    if match:
        return f"第{int(match.group(1))}-{int(match.group(2))}节"
    match = re.search(r"第?\s*(\d{1,2})\s*节", text)
    if match:
        return f"第{int(match.group(1))}节"
    return ""


def sanitize(value: Any, *, max_len: int = 24) -> str:
    text = INVALID.sub("", str(value or ""))
    text = re.sub(r"\s+", "", text)
    text = HASHY.sub("", text)
    text = text.strip("._-— ")
    return text[:max_len].strip("._-— ")


def _topic_source(meta: Mapping[str, Any], media_path: Path) -> str:
    title = str(meta.get("title") or "").strip()
    if title:
        return title
    return media_path.stem


def _clean_topic(raw: str, meta: Mapping[str, Any], date: str, section: str) -> str:
    text = str(raw or "")
    for token in (date, date.replace("-", ""), section):
        if token:
            text = text.replace(token, " ")
    prefix = str(meta.get("notes_prefix") or "")
    if prefix:
        text = text.replace(prefix, " ")
    for key in ("course", "course_name", "course_alias"):
        course = str(meta.get(key) or "").strip()
        if course:
            text = text.replace(course, " ")
    text = re.sub(r"[（(]?笔记[)）]?", " ", text)
    text = re.sub(r"第\s*\d{1,2}\s*讲", " ", text)
    text = re.sub(r"\b(?:v\d+|final|draft)\b", " ", text, flags=re.I)
    topic = sanitize(text)
    return topic or "未命名"


def unique_stem(directory: Path, stem: str) -> str:
    if not (directory / f"{stem}.md").exists() and not (directory / f"{stem}.tex").exists():
        return stem
    index = 2
    while True:
        candidate = f"{stem}_{index}"
        if not (directory / f"{candidate}.md").exists() and \
                not (directory / f"{candidate}.tex").exists():
            return candidate
        index += 1


def build_stem(meta: Mapping[str, Any], session_id: str, media_path: Path,
               output_dir: Path | None = None) -> dict[str, str]:
    prefix = sanitize(meta.get("notes_prefix") or "notes", max_len=16) or "notes"
    date = parse_date(meta.get("lecture_date")) or parse_date(media_path.name) or ""
    section = normalize_section(meta.get("section")) or normalize_section(media_path.name)
    topic = _clean_topic(_topic_source(meta, media_path), meta, date, section)
    parts = [prefix]
    if date:
        parts.append(date)
    if section:
        parts.append(section)
    parts.append(topic)
    stem = "_".join(parts)
    if output_dir is not None:
        stem = unique_stem(output_dir, stem)
    return {"stem": stem, "prefix": prefix, "date": date,
            "section": section, "topic": topic, "session_id": session_id}
