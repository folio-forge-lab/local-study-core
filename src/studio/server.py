# -*- coding: utf-8 -*-
"""Note Studio HTTP 服务：拖拽上传、模板任务、四阶段进度与推送。"""
from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from .config import (
    DEFAULT_SETTINGS,
    StudioPaths,
    load_settings,
    public_settings,
    save_settings,
)
from .grouping import ALLOWED_SUFFIXES, DOC_SUFFIXES, group_files
from .jobs import SESSION_ID_RE, JobError, JobManager
from .page import PAGE
from .push import (
    PushError,
    build_bundle,
    create_workbench_space,
    default_course_slug,
    fetch_workbench_spaces,
    push_bundle,
)
from .templates import list_templates

MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_UPLOAD_BYTES = 8 * 1024 * 1024 * 1024
LOCAL_HOSTS = {"localhost", "::1"}
JOB_PATH_RE = re.compile(r"^/api/jobs/([A-Za-z0-9._-]+)$")
JOB_ACTION_RE = re.compile(
    r"^/api/jobs/([A-Za-z0-9._-]+)/(pdf|open-folder|push)$")


class StudioError(RuntimeError):
    pass


def _safe_upload_name(name: str) -> str:
    base = Path(str(name or "").replace("\\", "/")).name
    base = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", base).strip(" ._")
    if not base:
        raise StudioError("上传文件名为空。")
    suffix = Path(base).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise StudioError(f"不支持的文件类型：{suffix or '无扩展名'}")
    return base


def _unique_path(directory: Path, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / name
    if not target.exists():
        return target
    stem = target.stem
    suffix = target.suffix
    index = 2
    while True:
        candidate = directory / f"{stem}-{index}{suffix}"
        if not candidate.exists():
            return candidate
        index += 1


class StudioServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, paths: StudioPaths, jobs: JobManager) -> None:
        super().__init__(address, StudioHandler)
        self.paths = paths
        self.jobs = jobs


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "NoteStudio/1.0"

    def log_message(self, fmt, *args):
        pass

    # ------------------------------------------------------------ 响应工具 ----
    def _send(self, body: bytes, *, status: int = 200,
              content_type: str = "application/json; charset=utf-8",
              headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: dict[str, Any], status: int = 200) -> None:
        self._send(json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   status=status)

    def _error(self, message: str, *, status: int = 400,
               code: str = "request_failed") -> None:
        self._json({"ok": False,
                    "error": {"code": code, "message": str(message)}},
                   status=status)

    # ---------------------------------------------------------------- GET ----
    def do_GET(self):
        parsed = urlsplit(self.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            self._send(PAGE.encode("utf-8"),
                       content_type="text/html; charset=utf-8")
            return
        if path == "/api/health":
            self._json({"ok": True, "service": "note-studio",
                        "version": "1.0", "port": self.server.server_address[1],
                        "phases": 4})
            return
        if path == "/api/config":
            paths = self.server.paths
            self._json({
                "ok": True,
                "templates": list_templates(),
                "settings": public_settings(paths),
                "defaults": {key: DEFAULT_SETTINGS[key] for key in
                             ("workbench_url", "workbench_web")},
                "inbox_label": "inbox/",
                "output_label": "output/",
            })
            return
        if path == "/api/settings":
            self._json({"ok": True,
                        "settings": public_settings(self.server.paths)})
            return
        if path == "/api/workbench/spaces":
            query = parse_qs(parsed.query or "")
            web = (query.get("web") or [""])[0]
            settings = load_settings(self.server.paths)
            try:
                self._json(fetch_workbench_spaces(
                    settings, workbench_web=str(web or "")))
            except PushError as exc:
                self._error(str(exc), status=502,
                            code="workbench_unavailable")
            return
        if path == "/api/jobs":
            query = parse_qs(parsed.query or "")
            limit = int((query.get("limit") or ["20"])[0] or 20)
            self._json({"ok": True, "jobs": self.server.jobs.list(limit)})
            return
        match = JOB_ACTION_RE.match(path)
        if match:
            job_id, action = match.groups()
            if action == "pdf":
                self._serve_pdf(job_id)
                return
        match = JOB_PATH_RE.match(path)
        if match:
            try:
                state = self.server.jobs.get(match.group(1))
            except JobError as exc:
                self._error(str(exc), status=404, code="job_not_found")
                return
            self._json({"ok": True, "job": state})
            return
        self._error("Not Found", status=404, code="not_found")

    def _serve_pdf(self, job_id: str) -> None:
        try:
            path = self.server.jobs.pdf_path(job_id)
        except JobError as exc:
            self._error(str(exc), status=404, code="pdf_not_found")
            return
        size = path.stat().st_size
        headers = {
            "Content-Type": "application/pdf",
            "Cache-Control": "no-store",
            "Accept-Ranges": "bytes",
            "Content-Disposition": "inline; filename*=UTF-8''%s"
                                   % quote(path.name, safe=""),
        }
        start = end = None
        header = (self.headers.get("Range") or "").strip()
        if header.lower().startswith("bytes="):
            spec = header[6:].split(",", 1)[0].strip()
            left, _, right = spec.partition("-")
            try:
                if not left and right:
                    length = int(right)
                    if length > 0:
                        start = max(0, size - length)
                        end = size - 1
                elif left:
                    start = int(left)
                    end = int(right) if right else size - 1
            except ValueError:
                start = end = None
        if start is not None and 0 <= start < size:
            end = size - 1 if end is None else min(end, size - 1)
            if end >= start:
                length = end - start + 1
                self.send_response(206)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Range",
                                 f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length", str(length))
                self.end_headers()
                with path.open("rb") as stream:
                    stream.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = stream.read(min(262144, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                return
        self.send_response(200)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(size))
        self.end_headers()
        with path.open("rb") as stream:
            while True:
                chunk = stream.read(262144)
                if not chunk:
                    break
                self.wfile.write(chunk)

    # --------------------------------------------------------------- POST ----
    def do_POST(self):
        parsed = urlsplit(self.path)
        path = parsed.path
        if path == "/api/upload":
            self._upload(parsed)
            return
        payload = self._json_body(MAX_JSON_BYTES)
        if payload is None:
            return
        if path == "/api/plan":
            self._plan(payload)
            return
        if path == "/api/jobs":
            self._create_job(payload)
            return
        if path == "/api/settings":
            paths = self.server.paths
            updates: dict[str, Any] = {}
            for key in ("workbench_url", "workbench_web", "last_course_slug",
                        "last_course_name"):
                if key in payload:
                    updates[key] = payload.get(key)
            token = str(payload.get("workbench_token") or "").strip()
            if token:
                updates["workbench_token"] = token
            if payload.get("clear_token"):
                updates["workbench_token"] = ""
            settings = save_settings(paths, updates)
            self._json({"ok": True, "settings": public_settings(paths),
                        "has_token": bool(settings.get("workbench_token"))})
            return
        if path == "/api/workbench/space":
            self._create_space(payload)
            return
        match = JOB_ACTION_RE.match(path)
        if match:
            job_id, action = match.groups()
            if action == "open-folder":
                self._open_folder(job_id)
                return
            if action == "push":
                self._push(job_id, payload)
                return
        self._error("Not Found", status=404, code="not_found")

    def _json_body(self, max_bytes: int) -> dict[str, Any] | None:
        length = self.headers.get("Content-Length") or "0"
        try:
            size = int(length)
        except ValueError:
            self._error("Content-Length 无效。")
            return None
        if size <= 0 or size > max_bytes:
            self._error("请求体为空或过大。")
            return None
        raw = self.rfile.read(size)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._error("请求体不是合法 JSON。")
            return None
        if not isinstance(payload, dict):
            self._error("请求体必须是 JSON 对象。")
            return None
        return payload

    def _plan(self, payload: dict[str, Any]) -> None:
        files = payload.get("files")
        if not isinstance(files, list):
            self._error("files 必须是数组。")
            return
        try:
            groups = group_files(files)
        except ValueError as exc:
            self._error(str(exc), code="invalid_files")
            return
        self._json({"ok": True, "groups": groups})

    def _upload(self, parsed) -> None:
        query = parse_qs(parsed.query or "")
        session_id = (query.get("session_id") or [""])[0].strip()
        name = (query.get("name") or [""])[0]
        if not SESSION_ID_RE.match(session_id):
            self._error("会话 ID 非法。")
            return
        try:
            safe_name = _safe_upload_name(name)
        except StudioError as exc:
            self._error(str(exc), code="invalid_name")
            return
        length = self.headers.get("Content-Length") or "0"
        try:
            size = int(length)
        except ValueError:
            self._error("Content-Length 无效。")
            return
        if size <= 0 or size > MAX_UPLOAD_BYTES:
            self._error("文件为空或超过 8 GB 上限。")
            return
        session = self.server.paths.inbox / session_id
        session.mkdir(parents=True, exist_ok=True)
        suffix = Path(safe_name).suffix.lower()
        target_dir = session / "docs" if suffix in DOC_SUFFIXES else session
        target = _unique_path(target_dir, safe_name)
        temp = target.with_name(target.name + ".part")
        remaining = size
        try:
            with temp.open("wb") as stream:
                while remaining > 0:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise StudioError("上传中断：请求体提前结束。")
                    stream.write(chunk)
                    remaining -= len(chunk)
            temp.replace(target)
        except (OSError, StudioError) as exc:
            temp.unlink(missing_ok=True)
            self._error(f"写入失败：{exc}", status=500, code="upload_failed")
            return
        self._json({"ok": True, "session_id": session_id, "name": target.name,
                    "size": size,
                    "relative": target.relative_to(session).as_posix()})

    def _create_job(self, payload: dict[str, Any]) -> None:
        session_id = str(payload.get("session_id") or "").strip()
        template = str(payload.get("template") or "standard").strip()
        meta = {key: payload.get(key) for key in
                ("title", "date", "domain", "section", "notes_prefix")}
        meta["lecture_date"] = meta.pop("date", "")
        try:
            state = self.server.jobs.create_job(session_id, template, meta)
        except (JobError, ValueError) as exc:
            self._error(str(exc), code="job_invalid")
            return
        self._json({"ok": True, "job": state})

    def _open_folder(self, job_id: str) -> None:
        try:
            folder = self.server.jobs.open_folder(job_id)
        except (JobError, OSError) as exc:
            self._error(str(exc), status=500, code="open_failed")
            return
        self._json({"ok": True, "folder": folder})

    def _create_space(self, payload: dict[str, Any]) -> None:
        settings = load_settings(self.server.paths)
        try:
            result = create_workbench_space(
                settings,
                name=str(payload.get("name") or ""),
                slug=str(payload.get("slug") or ""),
                category=str(payload.get("category") or ""),
                domain=str(payload.get("domain") or ""),
                workbench_web=str(payload.get("web")
                                  or payload.get("workbench_web") or ""),
                token=str(payload.get("token")
                          or payload.get("workbench_token") or ""))
        except PushError as exc:
            self._error(str(exc), code="space_create_failed")
            return
        self._json(result)

    def _push(self, job_id: str, payload: dict[str, Any]) -> None:
        paths = self.server.paths
        settings = load_settings(paths)
        try:
            state = self.server.jobs.get(job_id)
        except JobError as exc:
            self._error(str(exc), status=404, code="job_not_found")
            return
        slug = str(payload.get("course_slug") or "").strip()
        if not slug:
            slug = default_course_slug(str(state.get("title") or ""),
                                       str(state.get("date") or ""))
        course_name = str(payload.get("course_name") or "").strip()
        web = str(payload.get("workbench_web")
                  or settings.get("workbench_web") or "").rstrip("/")
        try:
            bundle = build_bundle(paths, state, course_slug=slug,
                                  course_name=course_name)
            result = push_bundle(
                bundle, settings,
                workbench_url=str(payload.get("workbench_url") or ""),
                token=str(payload.get("workbench_token") or ""))
        except (PushError, OSError, ValueError) as exc:
            self._error(str(exc), code="push_failed")
            return
        updates = {"last_course_slug": slug,
                   "last_course_name": course_name or bundle["course"]["display_name"]}
        if payload.get("remember"):
            updates["workbench_url"] = str(
                payload.get("workbench_url") or settings.get("workbench_url"))
            updates["workbench_web"] = web
            if payload.get("workbench_token"):
                updates["workbench_token"] = str(payload["workbench_token"])
        save_settings(paths, updates)
        self._json({"ok": True, "import": result,
                    "workbench_web": web,
                    "bundle": {"course_slug": slug,
                               "session_id": bundle["session"]["session_id"],
                               "pdf": bool(bundle["notes"]["pdf_base64"]),
                               "markdown": bool(bundle["notes"]["markdown"]),
                               "bricks": "bricks" in bundle}})


def create_studio_server(paths: str | Path | StudioPaths | None = None, *,
                         host: str = "localhost", port: int = 8768,
                         jobs: JobManager | None = None,
                         runner=None) -> StudioServer:
    if isinstance(paths, StudioPaths):
        studio_paths = paths.ensure()
    else:
        studio_paths = StudioPaths.from_root(paths).ensure()
    manager = jobs or JobManager(studio_paths, runner=runner)
    return StudioServer((host, int(port)), studio_paths, manager)


def serve(paths: str | Path | StudioPaths | None = None, *,
          host: str = "localhost", port: int = 8768, runner=None) -> int:
    if host not in LOCAL_HOSTS:
        print("Note Studio 仅允许监听 localhost / ::1，"
              "以避免把课堂素材暴露到局域网。")
        return 2
    server = create_studio_server(paths, host=host, port=port, runner=runner)
    actual = server.server_address
    print(f"Note Studio 已启动：http://{host}:{actual[1]}/")
    print("按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止 Note Studio。")
    finally:
        server.shutdown()
        server.server_close()
    return 0


__all__ = ["StudioServer", "StudioHandler", "StudioError",
           "create_studio_server", "serve"]
