# -*- coding: utf-8 -*-
"""Note Studio 生成任务：四阶段进度、后台子进程与可恢复状态。

阶段映射：
    音视频提取      -> src.preprocess extract
    关键帧/板书 OCR -> 板书照片预 OCR + src.context
    AI 结构化编写   -> src.synthesize
    LaTeX/PDF 编译  -> src.export
"""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping

from ..common.atomic import atomic_write_json, atomic_write_text
from .config import StudioPaths
from .grouping import IMAGE_SUFFIXES, VIDEO_SUFFIXES, AUDIO_SUFFIXES
from .templates import get_template

SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
PHASES = [
    {"key": "extract", "label": "音视频提取", "hint": "音轨抽取 + 分段转写"},
    {"key": "ocr", "label": "关键帧 / 板书 OCR", "hint": "抽帧去重 + 本地 OCR"},
    {"key": "synthesize", "label": "AI 结构化编写", "hint": "CLI Agent 单回合成文"},
    {"key": "export", "label": "LaTeX / PDF 编译", "hint": "两遍 XeLaTeX + 硬验收"},
]
PHASE_RANK = {"pending": 0, "running": 1, "skipped": 2, "done": 2,
              "warn": 2, "failed": 2}


class JobError(RuntimeError):
    pass


def _stamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _python_executable() -> str:
    executable = Path(sys.executable)
    if executable.name.lower() == "pythonw.exe":
        console = executable.with_name("python.exe")
        if console.is_file():
            return str(console)
    return str(executable)


def _media_files(session: Path) -> list[Path]:
    found = []
    for path in sorted(session.iterdir()):
        if path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES | AUDIO_SUFFIXES:
            found.append(path)
    return found


def _image_files(session: Path) -> list[Path]:
    return [path for path in sorted(session.iterdir())
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES]


def _audio_only(work: Path) -> bool:
    report = _read_json(work / "extraction_report.json")
    if not report:
        return False
    source = str((report.get("input") or {}).get("video") or "")
    if Path(source).suffix.lower() in AUDIO_SUFFIXES:
        return True
    stats = report.get("stats") or {}
    return report.get("ok") is True and int(stats.get("frame_count") or 0) == 0


class JobManager:
    def __init__(self, paths: StudioPaths, *,
                 runner: Callable[[dict[str, Any]], Any] | None = None,
                 poll_interval: float = 0.8) -> None:
        self.paths = paths.ensure()
        self.poll_interval = max(0.1, float(poll_interval))
        self.runner = runner or self._default_runner
        self._lock = threading.RLock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._load_existing()

    # ------------------------------------------------------------ 状态存取 ----
    def _state_file(self, job_id: str) -> Path:
        return self.paths.job_state_dir() / f"{job_id}.json"

    def _persist(self, state: Mapping[str, Any]) -> None:
        atomic_write_json(self._state_file(str(state["job_id"])), dict(state))

    def _load_existing(self) -> None:
        directory = self.paths.job_state_dir()
        if not directory.is_dir():
            return
        for path in directory.glob("*.json"):
            payload = _read_json(path)
            job_id = str(payload.get("job_id") or path.stem)
            if not job_id:
                continue
            if payload.get("status") in ("queued", "running"):
                payload["status"] = "failed"
                payload["error"] = "服务重启，任务已中断；请重新生成。"
                payload["finished_at"] = _stamp()
                self._persist(payload)
            self._jobs[job_id] = payload

    def get(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            state = self._jobs.get(str(job_id))
            if state is not None:
                return json.loads(json.dumps(state, ensure_ascii=False))
            payload = _read_json(self._state_file(str(job_id)))
            if not payload:
                raise JobError(f"未找到任务：{job_id}")
            return payload

    def list(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = sorted(self._jobs.values(),
                          key=lambda item: item.get("created_at") or "",
                          reverse=True)
            return [json.loads(json.dumps(item, ensure_ascii=False))
                    for item in rows[:max(1, int(limit))]]

    def active_for(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            for state in self._jobs.values():
                if state.get("session_id") == session_id and \
                        state.get("status") in ("queued", "running"):
                    return state
        return None

    # ------------------------------------------------------------ 创建任务 ----
    def create_job(self, session_id: str, template_id: str,
                   meta: Mapping[str, Any] | None = None) -> dict[str, Any]:
        session_id = str(session_id or "").strip()
        if not SESSION_ID_RE.match(session_id):
            raise JobError("会话 ID 非法：只允许字母/数字开头，可含 . _ -，"
                           "长度不超过 80。")
        session = self.paths.inbox / session_id
        if not session.is_dir():
            raise JobError(f"会话目录不存在：inbox/{session_id}")
        if not _media_files(session):
            raise JobError("会话缺少音视频文件，无法生成笔记。")
        template = get_template(template_id)
        if self.active_for(session_id) is not None:
            raise JobError("该会话已有生成任务在运行。")

        meta_payload = _read_json(session / "meta.json")
        incoming = dict(meta or {})
        for key in ("title", "lecture_date", "section", "domain",
                    "notes_prefix"):
            value = incoming.get(key)
            if value is not None and str(value).strip():
                meta_payload[key] = str(value).strip()
        meta_payload.setdefault("title", session_id)
        meta_payload.update({
            "note_style": template["id"],
            "note_style_name": template["name"],
            "style_brief": template["style_brief"],
        })
        atomic_write_json(session / "meta.json", meta_payload)

        job_id = (datetime.now().strftime("%Y%m%d-%H%M%S")
                  + "-" + secrets.token_hex(3))
        state: dict[str, Any] = {
            "schema_version": "1.0",
            "job_id": job_id,
            "session_id": session_id,
            "session_dir": str(session),
            "template": template["id"],
            "template_name": template["name"],
            "title": str(meta_payload.get("title") or session_id),
            "date": str(meta_payload.get("lecture_date") or ""),
            "domain": str(meta_payload.get("domain") or "general"),
            "status": "queued",
            "created_at": _stamp(),
            "started_at": "",
            "finished_at": "",
            "log_path": str(self.paths.job_state_dir() / f"{job_id}.log"),
            "phases": [dict(phase, status="pending", detail="")
                       for phase in PHASES],
            "pdf_path": "",
            "output_dir": "",
            "report": {},
            "error": "",
            "log_tail": "",
        }
        with self._lock:
            self._jobs[job_id] = state
            self._persist(state)
        thread = threading.Thread(target=self._run, args=(job_id,),
                                  name=f"studio-job-{job_id}", daemon=True)
        thread.start()
        return json.loads(json.dumps(state, ensure_ascii=False))

    # ------------------------------------------------------------ 执行任务 ----
    def _default_runner(self, state: dict[str, Any]) -> subprocess.Popen:
        log_path = Path(state["log_path"])
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_stream = log_path.open("ab")
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        kwargs: dict[str, Any] = {
            "cwd": str(self.paths.root),
            "stdout": log_stream,
            "stderr": subprocess.STDOUT,
            "stdin": subprocess.DEVNULL,
            "env": env,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(
                subprocess, "CREATE_NO_WINDOW", 0x08000000)
        process = subprocess.Popen(
            [_python_executable(), "-m", "src.session", "run",
             f"inbox/{state['session_id']}", "--json"], **kwargs)
        process._studio_log = log_stream  # type: ignore[attr-defined]
        return process

    def _phase(self, state: dict[str, Any], key: str) -> dict[str, Any]:
        for phase in state["phases"]:
            if phase["key"] == key:
                return phase
        raise KeyError(key)

    def _advance(self, state: dict[str, Any], key: str, status: str,
                 detail: str = "") -> None:
        phase = self._phase(state, key)
        if PHASE_RANK.get(status, 0) >= PHASE_RANK.get(phase["status"], 0):
            phase["status"] = status
            if detail:
                phase["detail"] = detail

    def _start_next(self, state: dict[str, Any]) -> None:
        for phase in state["phases"]:
            if phase["status"] == "pending":
                phase["status"] = "running"
                return

    def _probe(self, state: dict[str, Any]) -> None:
        session = Path(state["session_dir"])
        work = self.paths.work / state["session_id"]
        output_dirs = sorted(
            (self.paths.output).glob(f"*/{state['session_id']}"),
            key=lambda path: path.stat().st_mtime if path.exists() else 0,
            reverse=True)
        output_dir = output_dirs[0] if output_dirs else None
        if output_dir is not None:
            state["output_dir"] = str(output_dir)

        extraction_report = _read_json(work / "extraction_report.json")
        if extraction_report:
            source = str((extraction_report.get("input") or {}).get("video") or "")
            kind = "音频" if Path(source).suffix.lower() in AUDIO_SUFFIXES \
                else "视频"
            self._advance(state, "extract", "done", f"提取完成（{kind}）")
            self._start_next(state)
        if (work / "context_bundle.md").is_file():
            if _audio_only(work) and not _image_files(session):
                self._advance(state, "ocr", "skipped", "纯音频：跳过抽帧与 OCR")
            else:
                self._advance(state, "ocr", "done", "上下文包已生成")
            self._start_next(state)
        if output_dir is not None:
            markdowns = [path for path in output_dir.glob("*.md")
                         if path.name not in ("tasks.md",)]
            if markdowns:
                self._advance(state, "synthesize", "done",
                              f"Markdown：{markdowns[0].name}")
                self._start_next(state)
        export_report = _read_json(work / "export_report.json")
        if export_report:
            status = str(export_report.get("status") or "")
            pdf_path = str(export_report.get("pdf_path") or "")
            if status == "ok" and pdf_path and Path(pdf_path).is_file():
                state["pdf_path"] = pdf_path
                self._advance(state, "export", "done",
                              f"PDF：{Path(pdf_path).name}")
            else:
                self._advance(state, "export", "warn",
                              export_report.get("error") or status or "编译未通过")
        self._persist(state)

    def _run(self, job_id: str) -> None:
        with self._lock:
            state = self._jobs[job_id]
            state.update({"status": "running", "started_at": _stamp()})
            self._advance(state, "extract", "running", "准备提取…")
            self._persist(state)

        session = Path(state["session_dir"])
        images = _image_files(session)
        if images:
            try:
                from ..preprocess.ocr import ocr_image_files
                self._advance(state, "ocr", "running",
                              f"正在 OCR {len(images)} 张板书照片…")
                self._persist(state)
                work = self.paths.work / state["session_id"]
                work.mkdir(parents=True, exist_ok=True)
                result = ocr_image_files(
                    images, work / "board_ocr.md", min_confidence=0.25)
                self._advance(state, "ocr", "running",
                              f"板书照片 OCR：{result['lines']} 行文本")
            except Exception as exc:  # noqa: BLE001 - OCR 失败不阻断主链路
                self._advance(state, "ocr", "running",
                              f"板书照片 OCR 不可用：{exc}"[:200])
            self._persist(state)

        process = None
        try:
            process = self.runner(state)
            while True:
                self._probe(state)
                code = process.poll()
                if code is not None:
                    break
                time.sleep(self.poll_interval)
            self._finalize(state, int(code or 0))
        except Exception as exc:  # noqa: BLE001 - 任务级异常隔离
            with self._lock:
                state["status"] = "failed"
                state["error"] = f"{type(exc).__name__}: {exc}"[:400]
                state["finished_at"] = _stamp()
                for phase in state["phases"]:
                    if phase["status"] in ("pending", "running"):
                        phase["status"] = "failed"
                        if not phase["detail"]:
                            phase["detail"] = state["error"]
                self._persist(state)
        finally:
            log_stream = getattr(process, "_studio_log", None)
            if log_stream is not None:
                try:
                    log_stream.close()
                except OSError:
                    pass

    def _finalize(self, state: dict[str, Any], returncode: int) -> None:
        work = self.paths.work / state["session_id"]
        report = _read_json(work / "session_report.json")
        export_report = _read_json(work / "export_report.json")
        state["report"] = {
            "ok": bool(report.get("ok")),
            "skipped": bool(report.get("skipped")),
            "reason": str(report.get("reason") or ""),
            "stages": report.get("stages") or [],
            "compile": report.get("compile") or {},
            "manifest_path": report.get("manifest_path") or "",
        }
        stages = {str(stage.get("stage")): stage
                  for stage in report.get("stages") or []
                  if isinstance(stage, dict)}
        if "extract" in stages:
            ok = bool(stages["extract"].get("ok"))
            self._advance(state, "extract", "done" if ok else "failed",
                          "" if ok else str(stages["extract"].get("reason") or ""))
        for key, stage_name in (("ocr", "context"), ("synthesize", "synthesize"),
                                ("export", "export")):
            stage = stages.get(stage_name)
            if stage is None:
                continue
            if key == "ocr" and stage.get("ok"):
                session = Path(state["session_dir"])
                if _audio_only(work) and not _image_files(session):
                    self._advance(state, "ocr", "skipped",
                                  "纯音频：跳过抽帧与 OCR")
                    continue
            status = "done" if stage.get("ok") else "failed"
            if key == "export" and not stage.get("ok"):
                status = "warn"
            self._advance(state, key, status,
                          str(stage.get("status") or stage.get("reason") or ""))

        compile_info = report.get("compile") or {}
        pdf_path = str(export_report.get("pdf_path") or "")
        if pdf_path and Path(pdf_path).is_file():
            state["pdf_path"] = pdf_path
        if not state["pdf_path"]:
            output_dir = Path(state["output_dir"]) if state.get("output_dir") else None
            if output_dir and output_dir.is_dir():
                candidates = sorted((output_dir / "PDF").glob("*.pdf"),
                                    key=lambda path: path.stat().st_mtime,
                                    reverse=True)
                if candidates:
                    state["pdf_path"] = str(candidates[0])
        log_path = Path(state["log_path"])
        if log_path.is_file():
            try:
                text = log_path.read_text(encoding="utf-8", errors="replace")
                state["log_tail"] = text[-6000:]
            except OSError:
                state["log_tail"] = ""
        ok = bool(report.get("ok"))
        compile_ok = bool(compile_info.get("ok")) and bool(state["pdf_path"])
        if ok and compile_ok:
            state["status"] = "done"
            self._advance(state, "export", "done",
                          f"PDF：{Path(state['pdf_path']).name}")
        elif ok:
            state["status"] = "warn"
            state["error"] = (str(compile_info.get("status") or "")
                              or "编译未通过，已保留 TeX 源码")
        else:
            state["status"] = "failed"
            state["error"] = (str(report.get("reason") or "")
                              or f"流水线退出码 {returncode}")
            for phase in state["phases"]:
                if phase["status"] in ("pending", "running"):
                    phase["status"] = "failed"
                    if not phase["detail"]:
                        phase["detail"] = state["error"][:200]
        state["finished_at"] = _stamp()
        self._persist(state)

    # ------------------------------------------------------------ 产物操作 ----
    def pdf_path(self, job_id: str) -> Path:
        state = self.get(job_id)
        raw = str(state.get("pdf_path") or "")
        if not raw:
            raise JobError("任务尚未产出 PDF。")
        path = Path(raw).resolve()
        try:
            path.relative_to(self.paths.output.resolve())
        except ValueError:
            raise JobError("PDF 路径越出 output 目录。") from None
        if not path.is_file():
            raise JobError("PDF 文件不存在。")
        return path

    def open_folder(self, job_id: str) -> str:
        state = self.get(job_id)
        raw = str(state.get("pdf_path") or "")
        folder = Path(raw).parent if raw else Path(
            str(state.get("output_dir") or state["session_dir"]))
        if not folder.is_dir():
            folder = Path(state["session_dir"])
        if os.name == "nt":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(folder)])
        else:
            subprocess.Popen(["xdg-open", str(folder)])
        return str(folder)
