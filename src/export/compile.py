# -*- coding: utf-8 -*-
"""两遍 XeLaTeX 编译与日志诊断（PDF > 0 字节为硬判据）。"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Mapping

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FATAL_RE = re.compile(
    r"(?m)^!|Fatal error|Emergency stop|LaTeX Error|Undefined control sequence")
WARNING_RE = re.compile(
    r"(?m)^(?:Overfull \\[hv]box|Underfull \\[hv]box|LaTeX Font Warning|"
    r"Package .* Warning|Missing character)")


def parse_log(text: str) -> tuple[bool, list[str]]:
    log = str(text or "")
    fatal = bool(FATAL_RE.search(log))
    warnings = []
    for match in WARNING_RE.finditer(log):
        line = log[match.start():log.find("\n", match.start()) if log.find("\n", match.start()) >= 0 else None]
        line = line.strip()
        if line and line not in warnings:
            warnings.append(line[:200])
        if len(warnings) >= 20:
            break
    return fatal, warnings


def compile_pdf(tex_path: str | Path, output_dir: str | Path, engine: str | Path,
                cfg: Mapping[str, Any] | None = None, timeout: int = 600,
                runner: Callable[..., subprocess.CompletedProcess] | None = None) -> dict[str, Any]:
    tex = Path(tex_path).resolve()
    out = Path(output_dir).resolve()
    engine_path = Path(engine)
    out.mkdir(parents=True, exist_ok=True)
    stem = tex.stem
    log_path = out / f"{stem}.log"
    build_dir = Path(tempfile.mkdtemp(prefix=".xelatex-", dir=str(out)))
    pdf_dir = out / "PDF"
    run = runner or subprocess.run
    argv = [str(engine_path), "-interaction=nonstopmode", "-halt-on-error",
            "-no-shell-escape", f"-output-directory={build_dir}", tex.name]
    if (engine_path.parent / "miktex.exe").is_file():
        argv.insert(1, "-disable-installer")
    started = time.monotonic()
    rounds = 0
    try:
        for pass_index in range(1, 3):
            rounds = pass_index
            build_log = build_dir / f"{stem}.log"
            build_log.unlink(missing_ok=True)
            try:
                cp = run(argv, cwd=str(tex.parent), timeout=timeout,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         stdin=subprocess.DEVNULL, creationflags=_CREATE_NO_WINDOW)
            except subprocess.TimeoutExpired:
                log_path.write_text(f"XeLaTeX pass {pass_index} timed out after {timeout}s\n",
                                    encoding="utf-8")
                return {"ok": False, "status": "timeout", "rounds": rounds,
                        "log_path": str(log_path), "pdf_path": "", "pdf_bytes": 0,
                        "log_fatal": True, "warnings": [], "error": "编译超时",
                        "elapsed": round(time.monotonic() - started, 2)}
            except OSError as exc:
                log_path.write_text(f"XeLaTeX launch failed: {exc}\n", encoding="utf-8")
                return {"ok": False, "status": "launch_failed", "rounds": rounds,
                        "log_path": str(log_path), "pdf_path": "", "pdf_bytes": 0,
                        "log_fatal": True, "warnings": [], "error": str(exc)[:300],
                        "elapsed": round(time.monotonic() - started, 2)}
            if build_log.is_file():
                shutil.copyfile(build_log, log_path)
            else:
                fallback = (cp.stdout or b"") + b"\n" + (cp.stderr or b"")
                log_path.write_text(fallback.decode("utf-8", "replace"), encoding="utf-8")
            if cp.returncode != 0:
                log_text = log_path.read_text(encoding="utf-8", errors="replace")
                _, warnings = parse_log(log_text)
                return {"ok": False, "status": "compile_failed", "rounds": rounds,
                        "log_path": str(log_path), "pdf_path": "", "pdf_bytes": 0,
                        "log_fatal": True, "warnings": warnings,
                        "error": f"XeLaTeX 第 {pass_index} 遍失败（退出码 {cp.returncode}）",
                        "elapsed": round(time.monotonic() - started, 2)}

        build_pdf = build_dir / f"{stem}.pdf"
        if not build_pdf.is_file() or build_pdf.stat().st_size <= 0:
            log_text = log_path.read_text(encoding="utf-8", errors="replace")
            fatal, warnings = parse_log(log_text)
            return {"ok": False, "status": "pdf_missing", "rounds": rounds,
                    "log_path": str(log_path), "pdf_path": "", "pdf_bytes": 0,
                    "log_fatal": fatal, "warnings": warnings,
                    "error": "XeLaTeX 未产出有效 PDF",
                    "elapsed": round(time.monotonic() - started, 2)}
        pdf_dir.mkdir(parents=True, exist_ok=True)
        target = pdf_dir / f"{stem}.pdf"
        pending = pdf_dir / f".{stem}.{os.getpid()}.pdf.tmp"
        try:
            shutil.copyfile(build_pdf, pending)
            os.replace(pending, target)
        finally:
            pending.unlink(missing_ok=True)
        log_text = log_path.read_text(encoding="utf-8", errors="replace")
        fatal, warnings = parse_log(log_text)
        return {"ok": True, "status": "ok", "rounds": rounds,
                "log_path": str(log_path), "pdf_path": str(target),
                "pdf_bytes": target.stat().st_size, "log_fatal": fatal,
                "warnings": warnings, "error": "",
                "elapsed": round(time.monotonic() - started, 2)}
    finally:
        shutil.rmtree(build_dir, ignore_errors=True)
