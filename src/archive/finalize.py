# -*- coding: utf-8 -*-
"""阶段 5：产物归档、session_manifest.json 与已处理清单。"""
from __future__ import annotations

import json
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from ..common.atomic import atomic_write_bytes, atomic_write_text
from ..common.config import get, load_config, repo_root
from ..common.hashing import sha256_file
from ..preprocess.params import AUDIO_SUFFIXES, VIDEO_SUFFIXES
from . import state as state_store

PIPELINE_VERSION = "0.1"
SIDECARS = ("tasks.json", "tasks.md", "extraction_report.json",
            "export_report.json", "context_bundle.md", "session_report.json")
SIDECAR_FALLBACKS = {"tasks.json": "lecture_tasks.json",
                     "tasks.md": "lecture_tasks.md"}


class ArchiveError(RuntimeError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _repo_relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root()).as_posix()
    except ValueError:
        return path.name


def _state_ref(path: Path) -> str:
    """状态文件里的路径：仓库内写相对路径，仓库外写绝对路径（状态不入库）。"""
    try:
        return path.resolve().relative_to(repo_root()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _find_media(session: Path) -> Path | None:
    found = []
    for entry in sorted(session.iterdir()):
        if entry.is_file() and not entry.name.startswith(".") and entry.name != "meta.json":
            if entry.suffix.lower() in VIDEO_SUFFIXES | AUDIO_SUFFIXES:
                found.append(entry)
    return found[0] if len(found) == 1 else None


def _copy_sidecars(work: Path, output: Path, warnings: list[str]) -> None:
    for name in SIDECARS:
        source = work / name
        if not source.is_file():
            fallback = SIDECAR_FALLBACKS.get(name)
            if fallback and (work / fallback).is_file():
                source = work / fallback
            else:
                continue
        atomic_write_bytes(output / name, source.read_bytes())
    for name in ("tasks.json", "tasks.md"):
        if not (output / name).is_file():
            warnings.append(f"缺少 {name}（课后任务 sidecar 未生成）。")


def _file_entry(path: Path, base: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return {"path": path.relative_to(base).as_posix(),
            "sha256": sha256_file(path), "size_bytes": path.stat().st_size}


def _collect_files(base: Path) -> dict[str, dict[str, Any]]:
    files: dict[str, dict[str, Any]] = {}
    for path in sorted(base.rglob("*")):
        if not path.is_file() or path.name == "session_manifest.json":
            continue
        if any(part.startswith(".xelatex-") for part in path.relative_to(base).parts):
            continue
        files[path.relative_to(base).as_posix()] = {
            "sha256": sha256_file(path), "size_bytes": path.stat().st_size}
    return files


def _quarantine(session: Path, media: Path | None, quarantine_dir: str,
                warnings: list[str]) -> tuple[bool, str]:
    if media is None or not media.is_file():
        return False, ""
    target_dir = session / quarantine_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    source_sha = sha256_file(media)
    target = target_dir / media.name
    if target.exists():
        if sha256_file(target) == source_sha:
            warnings.append(f"隔离目录已有同哈希文件，源素材保留原位：{media.name}")
            return True, _archive_ref(session, target)
        target = target_dir / f"{media.stem}__{source_sha[:8]}{media.suffix}"
    try:
        shutil.move(str(media), str(target))
    except OSError as exc:
        warnings.append(f"源素材隔离失败（{type(exc).__name__}），文件保留原位。")
        return False, ""
    if sha256_file(target) != source_sha:
        warnings.append("源素材隔离后哈希复核失败，请人工核对。")
        return False, _archive_ref(session, target)
    return True, _archive_ref(session, target)


def _archive_ref(session: Path, target: Path) -> str:
    try:
        return target.resolve().relative_to(repo_root()).as_posix()
    except ValueError:
        return f"{session.name}/{target.resolve().relative_to(session.resolve()).as_posix()}"


def archive_session(session_dir: str | Path, work_dir: str | Path,
                    output_dir: str | Path, cfg: Mapping[str, Any] | None = None, *,
                    meta: Mapping[str, Any] | None = None,
                    quarantine: bool | None = None) -> dict[str, Any]:
    cfg = dict(cfg or load_config())
    session = Path(session_dir).expanduser().resolve()
    work = Path(work_dir).expanduser().resolve()
    out = Path(output_dir).expanduser().resolve()
    if not session.is_dir():
        raise ArchiveError(f"会话目录不存在：{session}")
    if not out.is_dir():
        raise ArchiveError(f"输出目录不存在：{out}")
    if meta is None:
        meta = _read_json(session / "meta.json")

    texes = sorted(out.glob("*.tex"))
    markdowns = sorted(out.glob("*.md"))
    if len(texes) != 1 or not markdowns:
        raise ArchiveError("输出目录缺少唯一的 .tex 或 Markdown 笔记，拒绝归档。")
    tex = texes[0]
    markdown = markdowns[0]
    stem = tex.stem

    media = _find_media(session)
    source_sha = sha256_file(media) if media else ""
    source_size = media.stat().st_size if media else 0
    state_file = state_store.state_path(cfg)
    if source_sha and state_store.is_processed(source_sha, session.name, state_file):
        return {"ok": True, "skipped": True, "reason": "already_archived",
                "manifest_path": ""}
    if media is None:
        archived_records = [
            item for item in state_store.load_state(state_file)["records"]
            if item.get("session_id") == session.name and item.get("status") == "archived"
            and item.get("manifest") and (repo_root() / item["manifest"]).is_file()]
        if archived_records:
            return {"ok": True, "skipped": True, "reason": "already_archived",
                    "manifest_path": str(repo_root() / archived_records[-1]["manifest"])}

    warnings: list[str] = []
    _copy_sidecars(work, out, warnings)

    quarantine_enabled = (bool(get(cfg, "archive.quarantine_source", True))
                          if quarantine is None else bool(quarantine))
    archived, archived_path = (False, "")
    if quarantine_enabled:
        archived, archived_path = _quarantine(
            session, media, str(get(cfg, "archive.quarantine_dir", "_archive") or "_archive"),
            warnings)
    elif media is not None:
        warnings.append("已禁用源素材隔离，原始媒体保留在会话目录。")

    export_report = _read_json(work / "export_report.json") or \
        _read_json(out / "export_report.json")
    pdf = out / "PDF" / f"{stem}.pdf"
    pdf_present = pdf.is_file() and pdf.stat().st_size > 0
    if export_report:
        if export_report.get("ok") and pdf_present:
            compile_status = "ok"
        elif export_report.get("ok") and not pdf_present:
            compile_status = "pdf_missing"
        else:
            compile_status = str(export_report.get("status") or "failed")
    else:
        compile_status = "ok" if pdf_present else "skipped"

    tasks = _read_json(out / "tasks.json")
    task_rows = [item for item in (tasks.get("tasks") or []) if isinstance(item, dict)]
    categories = Counter(str(item.get("category") or "other") for item in task_rows)
    with_due = sum(1 for item in task_rows if item.get("due_date"))

    artifacts = {
        "notes_markdown": _file_entry(markdown, out),
        "notes_tex": _file_entry(tex, out),
        "notes_pdf": _file_entry(pdf, out) if pdf_present else None,
        "tasks_json": _file_entry(out / "tasks.json", out),
        "tasks_markdown": _file_entry(out / "tasks.md", out),
        "extraction_report": _file_entry(out / "extraction_report.json", out),
        "export_report": _file_entry(out / "export_report.json", out),
        "context_bundle": _file_entry(out / "context_bundle.md", out),
    }
    files = _collect_files(out)
    media_kind = "audio" if (media and media.suffix.lower() in AUDIO_SUFFIXES) or \
        bool(meta.get("audio_only")) else "video"
    manifest = {
        "schema_version": "1.0",
        "pipeline": "local_study_core",
        "pipeline_version": PIPELINE_VERSION,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "session": {
            "session_id": session.name,
            "title": str(meta.get("title") or ""),
            "lecture_date": str(meta.get("lecture_date") or ""),
            "section": str(meta.get("section") or ""),
            "domain": str(meta.get("domain") or "general"),
            "semester": str(meta.get("semester") or ""),
            "notes_prefix": str(meta.get("notes_prefix") or "notes"),
            "media_kind": media_kind,
        },
        "source": {
            "name": media.name if media else "",
            "sha256": source_sha,
            "size_bytes": source_size,
            "quarantined": archived,
            "archive_path": archived_path,
        },
        "artifacts": artifacts,
        "compile": {
            "status": compile_status,
            "pdf_present": pdf_present,
            "pdf_bytes": pdf.stat().st_size if pdf_present else 0,
            "rounds": int(export_report.get("rounds") or 0),
            "log_fatal": bool(export_report.get("log_fatal")),
            "warnings": list(export_report.get("warnings") or []),
        },
        "tasks": {
            "count": len(task_rows),
            "categories": dict(sorted(categories.items())),
            "with_due_date": with_due,
        },
        "files": files,
    }
    manifest_path = out / "session_manifest.json"
    atomic_write_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    state_store.append_record({
        "session_id": session.name,
        "status": "archived",
        "source_sha256": source_sha,
        "source_name": media.name if media else "",
        "archive_dir": _state_ref(out),
        "manifest": _state_ref(manifest_path),
        "manifest_sha256": sha256_file(manifest_path),
        "compile_status": compile_status,
        "archived_at": manifest["generated_at"],
        "pipeline_version": PIPELINE_VERSION,
    }, state_file)
    return {"ok": True, "skipped": False, "manifest_path": str(manifest_path),
            "manifest": manifest, "warnings": warnings}
