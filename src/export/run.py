# -*- coding: utf-8 -*-
"""阶段 4 编排：清洗 → 两遍编译 → PDF 硬验收；失败也保留完整 TeX 源码。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping

from ..common.atomic import atomic_write_text
from ..common.config import load_config
from ..common.toolchain import locate_xelatex
from .compile import compile_pdf, parse_log
from .sanitizer import UnsafeTeX, sanitize_file


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def export_session(tex_path: str | Path, output_dir: str | Path, work_dir: str | Path,
                   cfg: Mapping[str, Any] | None = None, *, stem: str | None = None,
                   compiler: Callable[..., dict[str, Any]] | None = None,
                   timeout: int = 600) -> dict[str, Any]:
    cfg = dict(cfg or load_config())
    tex = Path(tex_path).resolve()
    out = Path(output_dir).resolve()
    work = Path(work_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    stem = stem or tex.stem
    report_path = work / "export_report.json"
    report: dict[str, Any] = {
        "ok": False,
        "task": "export",
        "schema_version": "1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "tex_path": str(tex),
        "output_dir": str(out),
        "pdf_path": str(out / "PDF" / f"{stem}.pdf"),
        "stem": stem,
        "status": "",
        "rounds": 0,
        "pdf_bytes": 0,
        "log_path": str(out / f"{stem}.log"),
        "log_fatal": False,
        "warnings": [],
        "error": "",
        "sanitized": False,
        "source_preserved": True,
    }

    if not tex.is_file() or tex.suffix.lower() != ".tex":
        report.update({"status": "tex_missing", "error": f"TeX 源文件不存在：{tex}"})
        _write_json(report_path, report)
        return report

    before = tex.read_bytes()
    try:
        report["sanitized"] = sanitize_file(tex)
    except UnsafeTeX as exc:
        (out / f"{stem}.log").write_text(f"TeX sanitizer: {exc}\n", encoding="utf-8")
        report.update({"status": "sanitize_failed", "error": str(exc)[:500],
                       "log_fatal": True})
        _write_json(report_path, report)
        return report
    except (OSError, UnicodeError) as exc:
        report.update({"status": "sanitize_failed", "error": str(exc)[:500]})
        _write_json(report_path, report)
        return report
    if report["sanitized"] and tex.read_bytes() == before:
        report["sanitized"] = False

    # 清掉上一次运行留下的 PDF，避免本轮编译失败时被陈旧产物误判为成功。
    (out / "PDF" / f"{stem}.pdf").unlink(missing_ok=True)

    engine = None
    if compiler is None:
        engine = locate_xelatex(cfg)
        if engine is None:
            (out / f"{stem}.log").write_text(
                "XeLaTeX 未安装或未找到；TeX 源码已保留，可稍后重新导出。\n",
                encoding="utf-8")
            report.update({
                "status": "missing_xelatex",
                "error": "未找到 XeLaTeX。请安装 TeX 发行版并配置 LOCAL_STUDY_XELATEX。",
            })
            _write_json(report_path, report)
            return report

    try:
        if compiler is not None:
            result = compiler(tex, out, engine, cfg, timeout)
        else:
            result = compile_pdf(tex, out, engine, cfg, timeout=timeout)
    except (OSError, ValueError, RuntimeError) as exc:
        result = {"ok": False, "status": "compile_failed", "rounds": 0,
                  "pdf_path": "", "pdf_bytes": 0, "log_fatal": True,
                  "warnings": [], "error": f"{type(exc).__name__}: {exc}"[:300]}

    report.update({
        "status": result.get("status") or ("ok" if result.get("ok") else "compile_failed"),
        "rounds": int(result.get("rounds") or 0),
        "pdf_bytes": int(result.get("pdf_bytes") or 0),
        "log_fatal": bool(result.get("log_fatal")),
        "warnings": list(result.get("warnings") or []),
        "error": str(result.get("error") or ""),
        "elapsed_sec": result.get("elapsed", 0),
    })
    pdf = Path(result.get("pdf_path") or out / "PDF" / f"{stem}.pdf")
    if result.get("log_path"):
        report["log_path"] = str(result["log_path"])
    log_path = Path(report["log_path"])
    if log_path.is_file() and not report["warnings"]:
        fatal, warnings = parse_log(log_path.read_text(encoding="utf-8", errors="replace"))
        report["warnings"] = warnings
        report["log_fatal"] = report["log_fatal"] or fatal

    hard_ok = pdf.is_file() and pdf.stat().st_size > 0
    if hard_ok:
        report.update({"ok": True, "status": "ok", "pdf_path": str(pdf),
                       "pdf_bytes": pdf.stat().st_size,
                       "source_preserved": True})
    else:
        report.update({"ok": False, "pdf_path": str(pdf), "pdf_bytes": 0})
        if report["status"] == "ok":
            report["status"] = "pdf_missing"
        if not report["error"]:
            report["error"] = "PDF 不存在或为 0 字节（硬判据未通过）。"
    _write_json(report_path, report)
    return report
