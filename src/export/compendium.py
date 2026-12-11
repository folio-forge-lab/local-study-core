# -*- coding: utf-8 -*-
"""跨讲全量合订本：扫描 output/<prefix>/* → _compendium 固定文件覆盖更新。"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping

from ..common.atomic import atomic_write_bytes, atomic_write_text
from ..common.config import get, load_config, resolve_path
from ..common.locking import FileLock
from ..common.toolchain import locate_xelatex
from ..synthesize.naming import sanitize
from .compile import compile_pdf
from .sanitizer import UnsafeTeX, sanitize_file

SCHEMA_VERSION = "1.0"
PIPELINE_VERSION = "0.1"
COMPENDIUM_DIR = "_compendium"
MD_EXCLUDE = {"tasks.md", "lecture_tasks.md", "context_bundle.md", "README.md"}
MD_ASSET_RE = re.compile(r"(?P<pre>!\[[^\]]*\]\()\s*\.?/?assets/")
MD_HTML_ASSET_RE = re.compile(r"(?P<pre><img[^>]+src=[\"'])\s*\.?/?assets/", re.I)
TEX_ASSET_RE = re.compile(r"(?P<pre>[{\(\"'])\s*\.?/?assets/")
DOCUMENT_RE = re.compile(r"\\begin\{document\}(.*)\\end\{document\}", re.S)
HEADING_RE = re.compile(r"^(#{1,6})\s")


class CompendiumError(RuntimeError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _safe_relative(session: Path, value: str) -> Path | None:
    if not value:
        return None
    candidate = (session / value).resolve()
    try:
        candidate.relative_to(session.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _fallback_files(session: Path) -> tuple[Path | None, Path | None]:
    markdowns = [path for path in sorted(session.glob("*.md"))
                 if path.name not in MD_EXCLUDE]
    texes = sorted(session.glob("*.tex"))
    markdown = None
    if texes:
        stem = texes[0].stem
        markdown = next((path for path in markdowns if path.stem == stem), None)
    if markdown is None and markdowns:
        markdown = max(markdowns, key=lambda path: path.stat().st_size)
    return markdown, texes[0] if texes else None


def _lecture(session: Path, warnings: list[str]) -> dict[str, Any] | None:
    manifest = _read_json(session / "session_manifest.json")
    session_meta = manifest.get("session") if isinstance(manifest.get("session"), dict) else {}
    if manifest.get("skipped") is True or manifest.get("empty") is True:
        return None
    if str(manifest.get("status") or "") in ("skipped", "empty"):
        return None
    if str(session_meta.get("status") or "") in ("skipped", "empty"):
        return None
    legacy_meta = _read_json(session / "meta.json") if not manifest else {}

    artifacts = manifest.get("artifacts") if isinstance(manifest.get("artifacts"), dict) else {}
    notes = artifacts.get("notes_markdown") if isinstance(artifacts.get("notes_markdown"), dict) else {}
    tex_info = artifacts.get("notes_tex") if isinstance(artifacts.get("notes_tex"), dict) else {}
    markdown = _safe_relative(session, str(notes.get("path") or ""))
    tex = _safe_relative(session, str(tex_info.get("path") or ""))
    if markdown is None or tex is None:
        fallback_md, fallback_tex = _fallback_files(session)
        markdown = markdown or fallback_md
        tex = tex or fallback_tex
    if markdown is None:
        warnings.append(f"{session.name}：没有可用的 Markdown，已跳过。")
        return None
    try:
        content = markdown.read_text(encoding="utf-8-sig")
    except OSError as exc:
        warnings.append(f"{session.name}：Markdown 读取失败（{type(exc).__name__}），已跳过。")
        return None
    if not content.strip():
        warnings.append(f"{session.name}：空堂（Markdown 为空），已跳过。")
        return None
    return {
        "session_id": str(session_meta.get("session_id") or legacy_meta.get("session_id")
                          or session.name),
        "directory": session,
        "title": str(session_meta.get("title") or legacy_meta.get("title") or session.name),
        "lecture_date": str(session_meta.get("lecture_date")
                            or legacy_meta.get("lecture_date") or ""),
        "section": str(session_meta.get("section") or legacy_meta.get("section") or ""),
        "markdown_path": markdown,
        "markdown_rel": markdown.relative_to(session).as_posix(),
        "tex_path": tex,
        "tex_rel": tex.relative_to(session).as_posix() if tex else "",
    }


def scan_lectures(prefix_root: Path, warnings: list[str]) -> list[dict[str, Any]]:
    lectures: list[dict[str, Any]] = []
    for entry in sorted(prefix_root.iterdir()):
        if not entry.is_dir() or entry.name == COMPENDIUM_DIR:
            continue
        if entry.name.startswith(".") or entry.name.startswith("_"):
            continue
        lecture = _lecture(entry, warnings)
        if lecture is not None:
            lectures.append(lecture)
    lectures.sort(key=lambda item: (item["lecture_date"], item["session_id"]))
    return lectures


def _anchor(session_id: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", session_id).strip("-")
    return value or "lecture"


def _label(lecture: Mapping[str, Any]) -> str:
    date = str(lecture.get("lecture_date") or "").strip()
    title = str(lecture.get("title") or lecture.get("session_id") or "").strip()
    return f"{date} · {title}" if date else title


def _rewrite_md_assets(text: str, session_id: str) -> str:
    text = MD_ASSET_RE.sub(
        lambda match: f"{match.group('pre')}../{session_id}/assets/", text)
    return MD_HTML_ASSET_RE.sub(
        lambda match: f"{match.group('pre')}../{session_id}/assets/", text)


def _rewrite_tex_assets(text: str, session_id: str) -> str:
    return TEX_ASSET_RE.sub(
        lambda match: f"{match.group('pre')}../{session_id}/assets/", text)


def _markdown_body(text: str, session_id: str) -> str:
    text = _rewrite_md_assets(text, session_id)
    lines = text.splitlines()
    start = 0
    while start < len(lines) and not lines[start].strip():
        start += 1
    if start < len(lines) and lines[start].startswith("# ") and \
            not lines[start].startswith("## "):
        start += 1
        while start < len(lines) and not lines[start].strip():
            start += 1
    body: list[str] = []
    in_fence = False
    for line in lines[start:]:
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            body.append(line)
            continue
        if not in_fence:
            match = HEADING_RE.match(line)
            if match:
                line = "#" + line
        body.append(line)
    return "\n".join(body).strip()


def build_markdown(prefix: str, lectures: list[dict[str, Any]]) -> str:
    lines = [
        f"# {prefix} 讲义合订本", "",
        "> 本文件由本地流水线自动生成；固定文件名，重复构建会覆盖更新。", "",
        f"- 收录讲次：{len(lectures)}",
        f"- 生成时间：{datetime.now().astimezone().isoformat(timespec='seconds')}", "",
        "## 目录", "",
    ]
    for index, lecture in enumerate(lectures, 1):
        lines.append(f"{index}. [{_label(lecture)}](#lecture-{_anchor(lecture['session_id'])})")
    for index, lecture in enumerate(lectures, 1):
        body = _markdown_body(
            lecture["markdown_path"].read_text(encoding="utf-8-sig"),
            lecture["session_id"])
        lines += ["", "---", "",
                  f'<a id="lecture-{_anchor(lecture["session_id"])}"></a>',
                  f"## 第 {index} 讲｜{_label(lecture)}", "", body]
    return "\n".join(lines).rstrip() + "\n"


def _tex_escape(text: str) -> str:
    table = {
        "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
        "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
        "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    }
    return "".join(table.get(char, char) for char in str(text))


def build_tex(prefix: str, lectures: list[dict[str, Any]],
              warnings: list[str]) -> str | None:
    documents: list[tuple[dict[str, Any], str, str]] = []
    document_classes: set[str] = set()
    for lecture in lectures:
        tex_path = lecture.get("tex_path")
        if not tex_path:
            warnings.append(f"{lecture['session_id']}：缺少 TeX 源，未并入合订本 TeX。")
            continue
        text = Path(tex_path).read_text(encoding="utf-8-sig", errors="replace")
        match = DOCUMENT_RE.search(text)
        if not match:
            warnings.append(f"{lecture['session_id']}：TeX 缺少 document 环境，未并入。")
            continue
        preamble = text[:match.start()]
        class_match = re.search(r"\\documentclass(?:\[[^\]]*\])?\{[^}]+\}", preamble)
        if class_match:
            document_classes.add(class_match.group(0))
        body = _rewrite_tex_assets(match.group(1), lecture["session_id"]).strip()
        documents.append((lecture, preamble, body))
    if not documents:
        return None
    if len(document_classes) > 1:
        warnings.append("各讲 documentclass 不一致，合订本沿用第一讲导言区。")
    parts = [documents[0][1].rstrip(), "",
             "\\begin{document}", "\\tableofcontents", "\\clearpage", ""]
    for index, (lecture, _preamble, body) in enumerate(documents, 1):
        title = _tex_escape(f"第 {index} 讲｜{_label(lecture)}")
        parts += [f"\\section*{{{title}}}",
                  f"\\addcontentsline{{toc}}{{section}}{{{title}}}",
                  "", body, "", "\\clearpage", ""]
    parts.append("\\end{document}")
    return "\n".join(parts) + "\n"


def _prefix_root(output_root: str | Path, prefix: str) -> tuple[str, Path]:
    raw = str(prefix or "").strip()
    clean = sanitize(raw, max_len=32)
    if not clean or clean != raw or clean in (".", ".."):
        raise CompendiumError(f"非法 prefix：{prefix!r}")
    base = Path(output_root).expanduser().resolve()
    root = (base / clean).resolve()
    if root.parent != base:
        raise CompendiumError(f"prefix 越出输出根目录：{prefix!r}")
    if not root.is_dir():
        raise CompendiumError(f"输出目录不存在：{root}")
    return clean, root


def _compile_and_store(tex_path: Path, prefix_root: Path, comp_dir: Path,
                       prefix: str, cfg: Mapping[str, Any],
                       compiler: Callable[..., dict[str, Any]] | None,
                       timeout: int, warnings: list[str]) -> dict[str, Any]:
    target_pdf = comp_dir / f"{prefix}_compendium.pdf"
    target_log = comp_dir / f"{prefix}_compendium.log"
    previous_pdf = target_pdf.is_file() and target_pdf.stat().st_size > 0
    engine = None if compiler is not None else locate_xelatex(cfg)
    if compiler is None and engine is None:
        message = "未找到 XeLaTeX；合订本 PDF 未更新，保留原有可用文件。\n"
        atomic_write_text(target_log, message)
        warnings.append("未找到 XeLaTeX，合订本 PDF 保持原状。")
        return {"status": "missing_xelatex", "pdf_present": previous_pdf,
                "pdf_bytes": target_pdf.stat().st_size if previous_pdf else 0,
                "rounds": 0, "log_fatal": True, "warnings": [],
                "preserved_previous_pdf": previous_pdf}

    temp_dir = Path(tempfile.mkdtemp(prefix=".compendium-build-", dir=str(prefix_root)))
    try:
        temp_tex = temp_dir / tex_path.name
        shutil.copyfile(tex_path, temp_tex)
        try:
            if compiler is not None:
                result = compiler(temp_tex, temp_dir, engine, cfg, timeout)
            else:
                result = compile_pdf(temp_tex, temp_dir, engine, cfg, timeout=timeout)
        except (OSError, ValueError, RuntimeError) as exc:
            result = {"ok": False, "status": "compile_failed", "rounds": 0,
                      "pdf_path": "", "pdf_bytes": 0, "log_fatal": True,
                      "warnings": [], "error": f"{type(exc).__name__}: {exc}"[:300]}
        pdf = Path(str(result.get("pdf_path") or temp_dir / "PDF" / tex_path.name))
        if not pdf.is_file() or pdf.stat().st_size <= 0:
            pdf = temp_dir / "PDF" / f"{tex_path.stem}.pdf"
        log_path = Path(str(result.get("log_path") or temp_dir / f"{tex_path.stem}.log"))
        if log_path.is_file():
            atomic_write_text(target_log, log_path.read_text(encoding="utf-8",
                                                             errors="replace"))
        elif result.get("error"):
            atomic_write_text(target_log, str(result["error"]) + "\n")
        elif result.get("ok"):
            atomic_write_text(target_log, "XeLaTeX completed without a log file.\n")
        if result.get("ok") and pdf.is_file() and pdf.stat().st_size > 0:
            atomic_write_bytes(target_pdf, pdf.read_bytes())
            return {"status": "ok", "pdf_present": True,
                    "pdf_bytes": target_pdf.stat().st_size,
                    "rounds": int(result.get("rounds") or 0),
                    "log_fatal": bool(result.get("log_fatal")),
                    "warnings": list(result.get("warnings") or []),
                    "preserved_previous_pdf": False}
        warnings.append("合订本编译失败，已保留原有 PDF（如有）。")
        return {"status": str(result.get("status") or "compile_failed"),
                "pdf_present": previous_pdf,
                "pdf_bytes": target_pdf.stat().st_size if previous_pdf else 0,
                "rounds": int(result.get("rounds") or 0),
                "log_fatal": bool(result.get("log_fatal")),
                "warnings": list(result.get("warnings") or []),
                "preserved_previous_pdf": previous_pdf}
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def build_compendium(prefix: str, output_root: str | Path = "output", *,
                     cfg: Mapping[str, Any] | None = None,
                     build_pdf: bool = True,
                     compiler: Callable[..., dict[str, Any]] | None = None,
                     timeout: int = 900) -> dict[str, Any]:
    cfg = dict(cfg or load_config())
    clean, root = _prefix_root(output_root, prefix)
    comp_dir = root / COMPENDIUM_DIR
    comp_dir.mkdir(parents=True, exist_ok=True)
    lock = FileLock(comp_dir / ".compendium.lock",
                    tag=f"compendium:{clean}", timeout=0.0)
    if not lock.acquire():
        return {"ok": False, "locked": True, "prefix": clean,
                "reason": "compendium_locked"}
    try:
        warnings: list[str] = []
        lectures = scan_lectures(root, warnings)
        if not lectures:
            return {"ok": False, "locked": False, "prefix": clean,
                    "reason": "no_lectures", "warnings": warnings}
        md_name = f"{clean}_compendium.md"
        tex_name = f"{clean}_compendium.tex"
        md_path = comp_dir / md_name
        tex_path = comp_dir / tex_name
        atomic_write_text(md_path, build_markdown(clean, lectures))

        tex_built = build_tex(clean, lectures, warnings)
        tex_generated = bool(tex_built)
        if tex_built:
            atomic_write_text(tex_path, tex_built)
            try:
                sanitize_file(tex_path)
            except (OSError, UnicodeError, UnsafeTeX) as exc:
                warnings.append(f"TeX 预清洗未完成（{type(exc).__name__}），按原样编译。")

        compile_info: dict[str, Any] = {
            "status": "skipped",
            "pdf_present": False,
            "pdf_bytes": 0, "rounds": 0, "log_fatal": False, "warnings": [],
            "preserved_previous_pdf": False,
        }
        existing_pdf = comp_dir / f"{clean}_compendium.pdf"
        if existing_pdf.is_file() and existing_pdf.stat().st_size > 0:
            compile_info["pdf_present"] = True
            compile_info["pdf_bytes"] = existing_pdf.stat().st_size
        if not tex_generated:
            atomic_write_text(comp_dir / f"{clean}_compendium.log",
                              "没有可用的 TeX 源，合订本 PDF 未更新。\n")
            warnings.append("没有可用的 TeX 源，未生成合订本 PDF。")
        elif not build_pdf:
            atomic_write_text(comp_dir / f"{clean}_compendium.log",
                              "PDF build skipped (--no-pdf).\n")
        else:
            compile_info = _compile_and_store(
                tex_path, root, comp_dir, clean, cfg, compiler, timeout, warnings)
            target_pdf = comp_dir / f"{clean}_compendium.pdf"
            if target_pdf.is_file():
                compile_info["pdf_present"] = True
                compile_info["pdf_bytes"] = target_pdf.stat().st_size

        manifest = {
            "schema_version": SCHEMA_VERSION,
            "pipeline_version": PIPELINE_VERSION,
            "prefix": clean,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "lectures": [
                {"order": index, "session_id": lecture["session_id"],
                 "lecture_date": lecture["lecture_date"],
                 "title": lecture["title"],
                 "markdown": f"../{lecture['session_id']}/{lecture['markdown_rel']}",
                 "tex": (f"../{lecture['session_id']}/{lecture['tex_rel']}"
                         if lecture["tex_rel"] else None)}
                for index, lecture in enumerate(lectures, 1)
            ],
            "outputs": {
                "markdown": md_name,
                "tex": tex_name if tex_generated else None,
                "pdf": f"{clean}_compendium.pdf",
                "log": f"{clean}_compendium.log",
                "manifest": "compendium_manifest.json",
            },
            "tex_generated": tex_generated,
            "compile": compile_info,
            "warnings": warnings,
        }
        atomic_write_text(comp_dir / "compendium_manifest.json",
                          json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        return {"ok": True, "locked": False, "prefix": clean,
                "lectures": len(lectures), "outputs": manifest["outputs"],
                "compile": compile_info, "warnings": warnings,
                "manifest_path": str(comp_dir / "compendium_manifest.json")}
    finally:
        lock.release()
