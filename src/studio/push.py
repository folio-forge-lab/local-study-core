# -*- coding: utf-8 -*-
"""把 Note Studio 产物打包推送到学习工作台网关（/api/v1/import/bundle）。"""
from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Mapping

from ..common.config import repo_root
from .config import StudioPaths, load_settings

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
MAX_PDF_BYTES = 80 * 1024 * 1024


class PushError(RuntimeError):
    pass


def default_course_slug(title: str, date: str) -> str:
    words = re.findall(r"[a-zA-Z0-9]+", str(title or "").lower())
    slug = "-".join(words)[:40].strip("-")
    if len(re.sub(r"[^a-z0-9]", "", slug)) < 2:
        suffix = re.sub(r"[^0-9]", "", str(date or "")) or "notes"
        slug = f"note-{suffix}"
    slug = re.sub(r"-{2,}", "-", slug).strip("-._")
    if not SLUG_RE.match(slug):
        slug = "note-" + (re.sub(r"[^0-9]", "", str(date or "")) or "notes")
    return slug[:64]


def _find_output_dir(paths: StudioPaths, state: Mapping[str, Any]) -> Path:
    raw = str(state.get("output_dir") or "")
    if raw and Path(raw).is_dir():
        return Path(raw)
    session_id = str(state.get("session_id") or "")
    candidates = sorted(paths.output.glob(f"*/{session_id}"),
                        key=lambda path: path.stat().st_mtime
                        if path.exists() else 0, reverse=True)
    if not candidates:
        raise PushError("未找到产出目录，请先完成生成。")
    return candidates[0]


def _read_optional(path: Path, max_bytes: int = 8 * 1024 * 1024) -> str:
    if not path.is_file():
        return ""
    data = path.read_bytes()
    if len(data) > max_bytes:
        raise PushError(f"文件过大，无法推送：{path.name}")
    return data.decode("utf-8", errors="replace")


def build_bundle(paths: StudioPaths, state: Mapping[str, Any], *,
                 course_slug: str, course_name: str = "") -> dict[str, Any]:
    """从任务状态构建标准导入包；不包含任何本机绝对路径。"""
    slug = str(course_slug or "").strip()
    if not SLUG_RE.match(slug):
        raise PushError("课程标识非法：需小写字母/数字开头，可含 . _ -，"
                        "长度 1–64。")
    output_dir = _find_output_dir(paths, state)
    session_id = str(state.get("session_id") or output_dir.name)
    markdowns = [path for path in sorted(output_dir.glob("*.md"))
                 if path.name != "tasks.md"]
    if not markdowns:
        raise PushError("未找到 Markdown 讲义，请先完成生成。")
    markdown_path = max(markdowns, key=lambda path: path.stat().st_mtime)
    stem = markdown_path.stem
    tex_path = output_dir / f"{stem}.tex"
    manifest_path = output_dir / "session_manifest.json"
    meta_path = Path(str(state.get("session_dir") or "")) / "meta.json"

    pdf_path = Path(str(state.get("pdf_path") or ""))
    if not pdf_path.is_file():
        candidates = sorted((output_dir / "PDF").glob("*.pdf"),
                            key=lambda path: path.stat().st_mtime,
                            reverse=True)
        pdf_path = candidates[0] if candidates else Path()
    pdf_bytes = b""
    if pdf_path.is_file():
        if pdf_path.stat().st_size > MAX_PDF_BYTES:
            raise PushError("PDF 超过 80 MB，无法通过网关推送。")
        pdf_bytes = pdf_path.read_bytes()

    meta = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            meta = {}
    manifest = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(
                manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            manifest = {}

    bricks = None
    sidecars = sorted(output_dir.glob("*.bricks.json"))
    if sidecars:
        try:
            bricks = json.loads(
                sidecars[0].read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            bricks = None

    session = {
        "session_id": session_id,
        "title": str(state.get("title") or meta.get("title") or stem),
        "lecture_date": str(state.get("date") or meta.get("lecture_date") or ""),
        "section": str(meta.get("section") or ""),
    }
    notes = {
        "markdown": _read_optional(markdown_path),
        "tex": _read_optional(tex_path),
        "pdf_name": pdf_path.name if pdf_bytes else "",
        "pdf_base64": base64.b64encode(pdf_bytes).decode("ascii")
        if pdf_bytes else "",
    }
    bundle: dict[str, Any] = {
        "schema_version": "1.0",
        "source": "local-study-core/note-studio",
        "course": {
            "slug": slug,
            "display_name": str(course_name or session["title"] or slug),
            "domain": str(meta.get("domain") or state.get("domain") or ""),
        },
        "session": session,
        "notes": notes,
        "metadata": {
            "job_id": state.get("job_id", ""),
            "template": state.get("template", ""),
            "template_name": state.get("template_name", ""),
            "pipeline_version": "0.1",
            "session_manifest": manifest,
        },
    }
    if bricks:
        bundle["bricks"] = bricks
    return bundle


def push_bundle(bundle: Mapping[str, Any], settings: Mapping[str, Any], *,
                workbench_url: str = "", token: str = "",
                timeout: float = 180.0) -> dict[str, Any]:
    base = str(workbench_url or settings.get("workbench_url") or "").strip()
    if not re.match(r"^https?://", base, re.I):
        raise PushError("工作台地址必须以 http:// 或 https:// 开头。")
    url = base.rstrip("/") + "/api/v1/import/bundle"
    body = json.dumps(bundle, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    effective_token = str(token or settings.get("workbench_token") or "").strip()
    if effective_token:
        headers["Authorization"] = "Bearer " + effective_token
    request = urllib.request.Request(url, data=body, headers=headers,
                                     method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(detail)
            message = (payload.get("error") or {}).get("message") or detail
        except json.JSONDecodeError:
            message = detail[:300]
        raise PushError(f"工作台拒绝导入（HTTP {exc.code}）：{message}") from None
    except urllib.error.URLError as exc:
        raise PushError(f"无法连接工作台网关：{exc.reason}") from None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise PushError("工作台返回了非 JSON 响应。") from None
    if not payload.get("ok"):
        error = payload.get("error")
        message = error.get("message") if isinstance(error, dict) else str(error)
        raise PushError(f"工作台导入失败：{message}")
    return payload


def settings_for_push(paths: StudioPaths) -> dict[str, Any]:
    return load_settings(paths)


def project_root() -> Path:
    return repo_root()
