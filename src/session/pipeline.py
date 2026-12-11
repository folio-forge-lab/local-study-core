# -*- coding: utf-8 -*-
"""阶段 0–5 单会话编排：extract → tasks → context → synthesize → export → archive。"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping

from ..archive import state as archive_state
from ..archive.finalize import archive_session
from ..common.atomic import atomic_write_text
from ..common.config import get, load_config, resolve_path
from ..common.hashing import sha256_file
from ..common.locking import FileLock
from ..context.bundle import build_context
from ..export.run import export_session
from ..preprocess.extract import extract_session
from ..preprocess.params import AUDIO_SUFFIXES, VIDEO_SUFFIXES
from ..synthesize.naming import sanitize
from ..synthesize.run import synthesize_session
from ..tasks import extract_from_work


class SessionError(RuntimeError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _find_media(session: Path) -> Path | None:
    found = []
    for entry in sorted(session.iterdir()):
        if entry.is_file() and not entry.name.startswith(".") and entry.name != "meta.json":
            if entry.suffix.lower() in VIDEO_SUFFIXES | AUDIO_SUFFIXES:
                found.append(entry)
    return found[0] if len(found) == 1 else None


def prefix_for(meta: Mapping[str, Any]) -> str:
    return sanitize(meta.get("notes_prefix") or "notes", max_len=16) or "notes"


def run_session(session_dir: str | Path, cfg: Mapping[str, Any] | None = None, *,
                work_root: str | Path | None = None,
                output_root: str | Path | None = None,
                executor: Callable[[str, Mapping[str, Any]], dict[str, Any]] | None = None,
                router=None, compiler: Callable[..., dict[str, Any]] | None = None,
                force: bool = False, audio_only: bool | None = None,
                quarantine: bool | None = None, lock: bool = True,
                timeout: float | None = None) -> dict[str, Any]:
    cfg = dict(cfg or load_config())
    session = Path(session_dir).expanduser().resolve()
    if not session.is_dir():
        raise SessionError(f"会话目录不存在：{session}")
    work_base = resolve_path(work_root) if work_root else \
        resolve_path(get(cfg, "preprocess.work_root", "work"))
    output_base = resolve_path(output_root) if output_root else resolve_path("output")
    meta = _read_json(session / "meta.json")
    prefix = prefix_for(meta)
    work = work_base / session.name
    output = output_base / prefix / session.name
    started = time.monotonic()

    lock_handle = None
    if lock:
        lock_handle = FileLock(resolve_path(get(cfg, "session.lock_file",
                                               "state/session.lock")),
                               tag="session", timeout=0.0)
        if not lock_handle.acquire():
            return {"ok": False, "locked": True, "session_id": session.name,
                    "reason": "session_lock_busy"}

    def finish(report: dict[str, Any]) -> dict[str, Any]:
        report["elapsed_sec"] = round(time.monotonic() - started, 2)
        report["stages"] = stages
        work.mkdir(parents=True, exist_ok=True)
        atomic_write_text(work / "session_report.json",
                          json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        if lock_handle is not None:
            lock_handle.release()
        return report

    stages: list[dict[str, Any]] = []
    build_time = datetime.now().astimezone().isoformat(timespec="seconds")
    report: dict[str, Any] = {
        "ok": False, "session_id": session.name, "prefix": prefix,
        "started_at": build_time, "work_dir": str(work),
        "output_dir": str(output), "warnings": [], "degraded": False,
    }
    try:
        media = _find_media(session)
        state_file = archive_state.state_path(cfg)
        if not force and media is not None:
            digest = sha256_file(media)
            if archive_state.is_processed(digest, session.name, state_file):
                report.update({"ok": True, "skipped": True, "reason": "already_archived"})
                return finish(report)
        elif media is None:
            if archive_state.has_archived_session(session.name, state_file):
                report.update({"ok": True, "skipped": True, "reason": "already_archived"})
                return finish(report)

        try:
            extract_report = extract_session(
                session, cfg, work_root=work_base, force=force, audio_only=audio_only)
            stages.append({"stage": "extract", "ok": True,
                           "cache_hit": bool(extract_report.get("cache_hit"))})
        except Exception as exc:  # noqa: BLE001  会话级异常隔离
            report.update({"reason": f"extract: {type(exc).__name__}: {exc}"[:400]})
            stages.append({"stage": "extract", "ok": False,
                           "reason": report["reason"]})
            return finish(report)

        try:
            tasks_payload = extract_from_work(
                work, session_id=session.name,
                lecture_date=meta.get("lecture_date", ""),
                lecture_title=meta.get("title", ""))
            stages.append({"stage": "tasks", "ok": True,
                           "task_count": tasks_payload.get("task_count", 0),
                           "warnings": tasks_payload.get("warnings", [])})
            report["warnings"].extend(tasks_payload.get("warnings") or [])
        except Exception as exc:  # noqa: BLE001
            stages.append({"stage": "tasks", "ok": False,
                           "reason": f"{type(exc).__name__}: {exc}"[:300]})
            report["warnings"].append("课后任务抽取失败，已降级继续。")

        try:
            build_context(session, work, cfg, meta=meta)
            stages.append({"stage": "context", "ok": True})
        except Exception as exc:  # noqa: BLE001
            report.update({"reason": f"context: {type(exc).__name__}: {exc}"[:400]})
            stages.append({"stage": "context", "ok": False,
                           "reason": report["reason"]})
            return finish(report)

        try:
            synth = synthesize_session(
                session, cfg, work_root=work_base,
                output_root=output_base,
                executor=executor, router=router, timeout=timeout)
            stages.append({"stage": "synthesize", "ok": bool(synth.get("ok")),
                           "stem": synth.get("stem", ""),
                           "reason": synth.get("reason", "")})
        except Exception as exc:  # noqa: BLE001
            report.update({"reason": f"synthesize: {type(exc).__name__}: {exc}"[:400]})
            stages.append({"stage": "synthesize", "ok": False,
                           "reason": report["reason"]})
            return finish(report)
        if not synth.get("ok"):
            report.update({"reason": "synthesize: " +
                           str(synth.get("reason") or "结构校验未通过")})
            return finish(report)

        try:
            export_report = export_session(
                synth["tex_path"], output, work, cfg, stem=synth.get("stem"),
                compiler=compiler)
            stages.append({"stage": "export", "ok": bool(export_report.get("ok")),
                           "status": export_report.get("status", ""),
                           "pdf_bytes": export_report.get("pdf_bytes", 0)})
            if not export_report.get("ok"):
                report["degraded"] = True
                report["warnings"].append(
                    f"编译未通过（{export_report.get('status')}），"
                    "已保留 TeX 源码并继续归档。")
        except Exception as exc:  # noqa: BLE001
            export_report = {"ok": False, "status": "export_error",
                             "error": f"{type(exc).__name__}: {exc}"[:300]}
            stages.append({"stage": "export", "ok": False, "status": "export_error"})
            report["degraded"] = True
            report["warnings"].append("编译阶段异常，已保留文本产物并继续归档。")

        try:
            archive_report = archive_session(
                session, work, output, cfg, meta=meta, quarantine=quarantine)
            stages.append({"stage": "archive", "ok": bool(archive_report.get("ok")),
                           "skipped": bool(archive_report.get("skipped")),
                           "manifest_path": archive_report.get("manifest_path", "")})
            report["warnings"].extend(archive_report.get("warnings") or [])
            report["manifest_path"] = archive_report.get("manifest_path", "")
        except Exception as exc:  # noqa: BLE001
            report.update({"reason": f"archive: {type(exc).__name__}: {exc}"[:400]})
            stages.append({"stage": "archive", "ok": False,
                           "reason": report["reason"]})
            return finish(report)

        report.update({
            "ok": True,
            "compile": {
                "ok": bool(export_report.get("ok")),
                "status": export_report.get("status", ""),
                "pdf_bytes": export_report.get("pdf_bytes", 0),
            },
        })
        return finish(report)
    finally:
        if lock_handle is not None and lock_handle.acquired:
            lock_handle.release()
