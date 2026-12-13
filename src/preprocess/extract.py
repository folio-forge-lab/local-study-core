# -*- coding: utf-8 -*-
"""阶段 2 编排：inbox 会话 → work/<session_id>/ 提取产物。"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from ..common.atomic import atomic_write_text
from ..common.config import get, load_config, repo_root, resolve_path
from ..common.hashing import sha256_file
from ..common.logging import JsonlLogger
from .errors import PreprocessError
from .params import AUDIO_SUFFIXES, VIDEO_SUFFIXES, from_config
from .report import read_cache_report, write_report
from .transcribe import transcribe_video, write_transcript

SESSION_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
PIPELINE_NAME = "local_study_core.preprocess"
SCHEMA_VERSION = "1.0"


def load_meta(session_dir: Path) -> dict[str, Any]:
    meta_path = session_dir / "meta.json"
    if not meta_path.is_file():
        return {}
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PreprocessError(f"meta.json 无法解析：{exc}") from exc
    if not isinstance(data, dict):
        raise PreprocessError("meta.json 根节点必须是对象。")
    semester = data.get("semester")
    if semester is not None and not isinstance(semester, str):
        raise PreprocessError(
            "meta.semester 必须是字符串（例如 2026-2027-fall）。")
    if isinstance(semester, str):
        data["semester"] = semester.strip()
    return data


def discover_media(session_dir: Path, warnings: list[str]) -> Path:
    media: list[Path] = []
    unknowns: list[str] = []
    for entry in sorted(session_dir.iterdir()):
        if not entry.is_file() or entry.name.startswith(".") or entry.name == "meta.json":
            continue
        suffix = entry.suffix.lower()
        if suffix in VIDEO_SUFFIXES or suffix in AUDIO_SUFFIXES:
            media.append(entry)
        else:
            unknowns.append(entry.name)
    if unknowns:
        warnings.append("会话根目录存在非媒体文件，已忽略：" + "、".join(unknowns))
    if not media:
        raise PreprocessError("会话目录没有受支持的媒体文件（no_media_file）。")
    if len(media) > 1:
        raise PreprocessError(
            "会话目录存在多个媒体文件（multiple_media_files）；请拆分为多个会话。")
    return media[0]


def _require_video_deps() -> None:
    for module in ("PIL", "numpy", "rapidocr_onnxruntime"):
        if importlib.util.find_spec(module) is None:
            raise PreprocessError(
                f"视频模式缺少依赖 {module}；请安装后重试，或使用纯音频模式。")


def _resolve_work_root(cfg: Mapping[str, Any], override: str | Path | None) -> Path:
    raw = override if override is not None else get(cfg, "preprocess.work_root", "work")
    path = resolve_path(raw)
    if path is None:
        path = repo_root() / "work"
    path.mkdir(parents=True, exist_ok=True)
    return path


def extract_session(session_dir: str | Path, cfg: Mapping[str, Any] | None = None, *,
                    work_root: str | Path | None = None, force: bool = False,
                    audio_only: bool | None = None,
                    keep_work: bool | None = None,
                    logger: JsonlLogger | None = None) -> dict[str, Any]:
    cfg = dict(cfg or load_config())
    session = Path(session_dir).expanduser().resolve()
    if not session.is_dir():
        raise PreprocessError(f"会话目录不存在：{session}")
    session_id = session.name
    if not SESSION_ID_RE.fullmatch(session_id):
        raise PreprocessError(
            "session_id 只允许 ASCII 字母、数字、'-'、'_'、'.'（见 docs/inbox-contract.md）。")

    meta = load_meta(session)
    warnings: list[str] = []
    media = discover_media(session, warnings)
    suffix = media.suffix.lower()
    audio_mode = bool(audio_only) if audio_only is not None else bool(meta.get("audio_only"))
    if suffix in AUDIO_SUFFIXES:
        audio_mode = True

    out_root = _resolve_work_root(cfg, work_root)
    out_dir = out_root / session_id
    out_dir.mkdir(parents=True, exist_ok=True)
    log = logger or JsonlLogger(out_dir / "preprocess.log", session_id=session_id)
    started = datetime.now()
    log.info("extract_start", media=str(media), audio_only=audio_mode)

    source_sha = sha256_file(media)
    if not force:
        cached = read_cache_report(media, out_dir, audio_mode, source_sha)
        if cached:
            cached["cache_hit"] = True
            log.info("extract_cache_hit", sha256=source_sha)
            return cached

    try:
        params = from_config(cfg, meta)
    except (TypeError, ValueError) as exc:
        raise PreprocessError(f"提取参数无效：{exc}") from exc
    if not audio_mode:
        _require_video_deps()
    keep = bool(get(cfg, "preprocess.keep_work", False)) if keep_work is None else bool(keep_work)

    report_path = out_dir / "extraction_report.json"
    report_path.unlink(missing_ok=True)
    try:
        segments, transcription = transcribe_video(media, out_dir, cfg, params, warnings)
        write_transcript(media, out_dir, segments, transcription)

        if audio_mode:
            frames: list[dict[str, Any]] = []
            stats: dict[str, Any] = {
                "candidates": 0, "kept": 0, "duplicates": 0,
                "scene_frames": 0, "periodic_frames": 0,
                "ocr_crop": params.ocr_crop, "overview_sheets": [],
                "frame_count": 0,
            }
            atomic_write_text(out_dir / "slides_ocr.md", "纯音频素材无板书帧。\n")
        else:
            from .frames import extract_frames_and_ocr
            frames, stats = extract_frames_and_ocr(media, out_dir, cfg, params)

        if not segments:
            raise PreprocessError("转录结果为空；已保留关键帧，请检查音轨或模型。")

        report = {
            "ok": True, "task": "extract", "mode": "extract-only",
            "schema_version": SCHEMA_VERSION, "pipeline": PIPELINE_NAME,
            "generated_at": started.astimezone().isoformat(timespec="seconds"),
            "elapsed_sec": round((datetime.now() - started).total_seconds(), 2),
            "input": {"video": str(media), "size_bytes": media.stat().st_size,
                      "sha256": source_sha},
            "output": {
                "directory": str(out_dir),
                "transcript_md": str(out_dir / "transcript.md"),
                "transcript_json": str(out_dir / "transcript.json"),
                "transcript_srt": str(out_dir / "transcript.srt"),
                "slides_ocr_md": str(out_dir / "slides_ocr.md"),
                "frames_dir": str(out_dir / "frames"),
                "overview_sheets": stats["overview_sheets"],
                "report": str(report_path),
            },
            "transcription": transcription,
            "stats": {
                "transcript_segments": len(segments),
                "transcript_chars": sum(len(item["text"]) for item in segments),
                **stats,
            },
            "frames": frames,
            "warnings": warnings + [
                "ASR / OCR 仅作轻量索引；数学公式与专有名词须对照关键帧精编。"],
            "skipped": ["本地粗糙总结", "配音", "幻灯片渲染", "视频合成"],
        }
        write_report(report_path, report)
        log.info("extract_done", sha256=source_sha, segments=len(segments),
                 frames=len(frames), warnings=len(warnings))
        if not keep:
            shutil.rmtree(out_dir / "_transcribe_work", ignore_errors=True)
            shutil.rmtree(out_dir / "_frames_work", ignore_errors=True)
        return report
    except Exception as exc:  # noqa: BLE001
        failure = {
            "ok": False, "task": "extract", "mode": "extract-only",
            "schema_version": SCHEMA_VERSION, "pipeline": PIPELINE_NAME,
            "generated_at": started.astimezone().isoformat(timespec="seconds"),
            "error": str(exc), "input": {"video": str(media)},
            "output": {"directory": str(out_dir)},
            "warnings": warnings,
        }
        try:
            write_report(report_path, failure)
        except OSError:
            pass
        log.error("extract_failed", error=type(exc).__name__)
        raise
