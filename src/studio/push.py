# -*- coding: utf-8 -*-
"""把 Note Studio 产物打包推送到外部工作台网关（/api/v1/import/bundle）。"""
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
MAX_IMPORT_BYTES = int(MAX_PDF_BYTES * 4 / 3) + 16 * 1024 * 1024
MAX_TEXT_CHARS = 5 * 1024 * 1024


class PushError(RuntimeError):
    pass


def _error_text(payload: Any, *, fallback: str = "",
                status: int | None = None) -> str:
    """安全提取工作台错误文本：兼容 dict(message/code)、str 与其他结构。"""
    error = payload.get("error") if isinstance(payload, Mapping) else None
    if isinstance(error, Mapping):
        for key in ("message", "code"):
            value = error.get(key)
            if value is not None and str(value).strip():
                return str(value).strip()[:300]
    elif isinstance(error, str):
        if error.strip():
            return error.strip()[:300]
    elif error is not None:
        text = str(error).strip()
        if text:
            return text[:300]
    if isinstance(payload, Mapping):
        for key in ("message", "detail"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:300]
    elif payload is not None:
        text = str(payload).strip()
        if text and text.lower() not in ("none", "null"):
            return text[:300]
    fallback = str(fallback or "").strip()
    if fallback:
        return fallback[:300]
    return f"HTTP {status}" if status is not None else "未知错误"


def _preflight_bundle(bundle: Mapping[str, Any]) -> bytes:
    """发送前按 workbench 契约校验文本字符数与整包 JSON 字节数。"""
    notes = bundle.get("notes") if isinstance(bundle, Mapping) else None
    if isinstance(notes, Mapping):
        for field in ("markdown", "tex"):
            length = len(str(notes.get(field) or ""))
            if length > MAX_TEXT_CHARS:
                raise PushError(
                    f"notes.{field} 超过长度上限（{MAX_TEXT_CHARS} 字符），"
                    "无法推送。")
    body = json.dumps(bundle, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_IMPORT_BYTES:
        raise PushError(
            f"导入包超过网关请求体上限（估算 {len(body)} 字节，上限 "
            f"{MAX_IMPORT_BYTES} 字节），无法推送。")
    return body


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

    manifest_session = (manifest.get("session")
                        if isinstance(manifest.get("session"), dict) else {})
    semester = str(meta.get("semester")
                   or manifest_session.get("semester")
                   or state.get("semester") or "").strip()
    session = {
        "session_id": session_id,
        "title": str(state.get("title") or meta.get("title") or stem),
        "lecture_date": str(state.get("date") or meta.get("lecture_date") or ""),
        "section": str(meta.get("section") or ""),
        "semester": semester,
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
            "semester": semester,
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
    _preflight_bundle(bundle)
    return bundle


def push_bundle(bundle: Mapping[str, Any], settings: Mapping[str, Any], *,
                workbench_url: str = "", token: str = "",
                timeout: float = 180.0) -> dict[str, Any]:
    base = str(workbench_url or settings.get("workbench_url") or "").strip()
    if not re.match(r"^https?://", base, re.I):
        raise PushError("工作台地址必须以 http:// 或 https:// 开头。")
    url = base.rstrip("/") + "/api/v1/import/bundle"
    body = _preflight_bundle(bundle)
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
        detail = exc.read().decode("utf-8", errors="replace").strip()
        fallback = f"HTTP {exc.code}"
        try:
            payload = json.loads(detail)
        except (json.JSONDecodeError, TypeError, ValueError):
            message = detail[:300] if detail else fallback
        else:
            message = _error_text(payload, fallback=fallback, status=exc.code)
        raise PushError(f"工作台拒绝导入（HTTP {exc.code}）：{message}") from None
    except urllib.error.URLError as exc:
        raise PushError(f"无法连接工作台网关：{exc.reason}") from None
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        raise PushError("工作台返回了非 JSON 响应。") from None
    if not isinstance(payload, dict):
        raise PushError("工作台返回了格式不正确的 JSON 响应。")
    if not payload.get("ok"):
        message = _error_text(payload, fallback="未知错误")
        raise PushError(f"工作台导入失败：{message}")
    return payload


def settings_for_push(paths: StudioPaths) -> dict[str, Any]:
    return load_settings(paths)


# ------------------------------------------------------------ 工作台空间 ----
SPACE_CATEGORIES = ("", "life", "project", "work", "study")
SPACE_CATEGORY_LABELS = {
    "": "通用", "life": "生活", "project": "项目",
    "work": "工作", "study": "学习",
}


def _workbench_base(settings: Mapping[str, Any], workbench_web: str = "") -> str:
    base = str(workbench_web or settings.get("workbench_web") or "").strip()
    if not re.match(r"^https?://", base, re.I):
        raise PushError("工作台界面地址必须以 http:// 或 https:// 开头。")
    return base.rstrip("/")


def _json_request(url: str, *, payload: Mapping[str, Any] | None = None,
                  token: str = "", timeout: float = 10.0) -> dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(dict(payload), ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(
        url, data=data, headers=headers,
        method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace").strip()
        fallback = f"HTTP {exc.code}"
        try:
            parsed = json.loads(detail)
        except (json.JSONDecodeError, TypeError, ValueError):
            message = detail[:300] if detail else fallback
        else:
            message = _error_text(parsed, fallback=fallback, status=exc.code)
        raise PushError(f"工作台拒绝请求（HTTP {exc.code}）：{message}") from None
    except urllib.error.URLError as exc:
        raise PushError(f"无法连接工作台界面（8765）：{exc.reason}") from None
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        raise PushError("工作台界面返回了非 JSON 响应。") from None
    if not isinstance(parsed, dict):
        raise PushError("工作台界面返回格式不正确。")
    if not parsed.get("ok"):
        message = _error_text(parsed, fallback="未知错误")
        raise PushError(f"工作台请求失败：{message}")
    return parsed


def fetch_workbench_spaces(settings: Mapping[str, Any], *,
                           workbench_web: str = "", token: str = "",
                           timeout: float = 8.0) -> dict[str, Any]:
    """读取工作台通用「空间」列表（含生活 / 项目 / 学习分类）。"""
    base = _workbench_base(settings, workbench_web)
    effective_token = str(token or settings.get("workbench_token") or "").strip()
    payload = _json_request(base + "/api/spaces", token=effective_token,
                            timeout=timeout)
    spaces = []
    for row in payload.get("spaces") or []:
        if not isinstance(row, Mapping):
            continue
        slug = str(row.get("slug") or "").strip()
        if not slug:
            continue
        category = str(row.get("category") or "").strip()
        spaces.append({
            "slug": slug,
            "name": str(row.get("name") or slug),
            "category": category,
            "category_label": str(row.get("category_label")
                                  or SPACE_CATEGORY_LABELS.get(category, category)
                                  or "通用"),
        })
    return {"ok": True, "workbench_web": base, "spaces": spaces,
            "category_labels": SPACE_CATEGORY_LABELS}


def create_workbench_space(settings: Mapping[str, Any], *, name: str,
                           slug: str = "", category: str = "",
                           domain: str = "", workbench_web: str = "",
                           token: str = "", timeout: float = 15.0) -> dict[str, Any]:
    """在工作台新建通用空间；成功后返回 slug / 名称 / 分类。"""
    name = str(name or "").strip()
    if not name:
        raise PushError("请填写新空间名称。")
    category = str(category or "").strip().lower()
    if category not in SPACE_CATEGORIES:
        raise PushError("空间分类只支持 life / project / work / study（或留空）。")
    base = _workbench_base(settings, workbench_web)
    effective_token = str(token or settings.get("workbench_token") or "").strip()
    body: dict[str, Any] = {"name": name, "category": category,
                            "domain": str(domain or "").strip()}
    slug = str(slug or "").strip()
    if slug:
        body["slug"] = slug
    payload = _json_request(base + "/api/v1/onboarding/course", payload=body,
                            token=effective_token, timeout=timeout)
    course = payload.get("course") if isinstance(payload.get("course"), dict) else {}
    created_slug = str(course.get("slug") or slug or "").strip()
    if not created_slug:
        raise PushError("工作台没有返回新空间标识。")
    return {
        "ok": True,
        "workbench_web": base,
        "space": {
            "slug": created_slug,
            "name": str(course.get("name") or name),
            "category": str(course.get("category") or category),
            "category_label": SPACE_CATEGORY_LABELS.get(
                str(course.get("category") or category), "通用"),
        },
        "warnings": payload.get("warnings") or [],
    }


def project_root() -> Path:
    return repo_root()
