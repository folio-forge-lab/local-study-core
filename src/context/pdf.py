# -*- coding: utf-8 -*-
"""参考 PDF 按页切片：Poppler 优先，扫描页可选本地 OCR。

任何单页 / 单个 PDF 的失败都由调用方隔离为警告，不阻断主讲义上下文。
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Mapping

from ..common.config import get, resolve_path
from ..common.toolchain import locate_executable
from .speech import plain

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_PAGES = 8
MIN_PAGES = 3
MAX_CHARS = 6000
OCR_PAGE_BUDGET = 3


class PdfSliceError(RuntimeError):
    pass


def poppler_tool(cfg: Mapping[str, Any], name: str) -> Path | None:
    candidates: list[Path] = []
    base = get(cfg, "paths.poppler_bin", "")
    if base:
        root = resolve_path(base)
        if root:
            candidates += [root / name, root / f"{name}.exe"]
    env = os.environ.get("LOCAL_STUDY_POPPLER_BIN", "")
    if env:
        root = Path(env).expanduser()
        candidates += [root / name, root / f"{name}.exe"]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return locate_executable(name)


def _run(argv: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            argv, timeout=timeout, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, creationflags=_CREATE_NO_WINDOW)
    except FileNotFoundError as exc:
        raise PdfSliceError(f"缺少 {Path(argv[0]).name}") from exc
    except subprocess.TimeoutExpired as exc:
        raise PdfSliceError("PDF 解析超时") from exc


def pdf_page_count(path: Path, cfg: Mapping[str, Any]) -> int | None:
    tool = poppler_tool(cfg, "pdfinfo")
    if tool is None:
        return None
    try:
        cp = _run([str(tool), str(path)], timeout=30)
    except PdfSliceError:
        return None
    if cp.returncode != 0:
        return None
    match = re.search(r"(?m)^Pages:\s+(\d+)", (cp.stdout or b"").decode("utf-8", "replace"))
    return int(match.group(1)) if match else None


def extract_pages_text(path: Path, first: int, last: int,
                       cfg: Mapping[str, Any]) -> list[str]:
    tool = poppler_tool(cfg, "pdftotext")
    if tool is None:
        raise PdfSliceError("未安装 Poppler（pdftotext）")
    first = max(1, int(first))
    last = max(first, int(last))
    cp = _run([str(tool), "-enc", "UTF-8", "-layout", "-f", str(first),
               "-l", str(last), str(path), "-"])
    if cp.returncode != 0:
        tail = (cp.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise PdfSliceError("pdftotext 失败：" + (tail[-1] if tail else f"rc={cp.returncode}"))
    pages = (cp.stdout or b"").decode("utf-8", "replace").split("\f")
    if len(pages) > 1 and not pages[-1].strip():
        pages.pop()
    return pages


def _terms(topic: str) -> set[str]:
    text = plain(topic)
    terms: set[str] = set()
    for word in re.findall(r"[A-Za-z][A-Za-z0-9_+-]{2,}", text):
        terms.add(word.lower())
    for block in re.findall(r"[\u3400-\u9fff]+", text):
        if len(block) <= 4:
            terms.add(block)
        for index in range(len(block) - 1):
            terms.add(block[index:index + 2])
    return {term for term in terms if len(term) >= 2}


def _choose_page(pages: list[str], topic: str) -> tuple[int, bool]:
    terms = _terms(topic)
    if not terms or not pages:
        return 1, False
    scores = []
    for index, text in enumerate(pages, 1):
        low = text.lower()
        scores.append((sum(low.count(term) for term in terms), index))
    best_score, best_page = max(scores)
    return (best_page, True) if best_score > 0 else (1, False)


def page_ocr(path: Path, page: int, cfg: Mapping[str, Any]) -> str:
    tool = poppler_tool(cfg, "pdftoppm")
    if tool is None:
        return ""
    try:
        from PIL import Image
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:
        return ""
    with tempfile.TemporaryDirectory(prefix="local_study_pdf_") as tmp:
        prefix = Path(tmp) / "page"
        try:
            cp = _run([str(tool), "-png", "-r", "120", "-f", str(page),
                       "-l", str(page), "-singlefile", str(path), str(prefix)], timeout=90)
        except PdfSliceError:
            return ""
        image_path = prefix.with_suffix(".png")
        if cp.returncode != 0 or not image_path.is_file():
            return ""
        try:
            engine = RapidOCR()
            with Image.open(image_path) as image:
                rows, _ = engine(image.convert("RGB").copy())
        except Exception:  # noqa: BLE001
            return ""
    texts = [plain(text) for _box, text, confidence in rows or []
             if float(confidence) >= 0.5 and plain(text)]
    return " ".join(texts)


def slice_pdf(path: Path, label: str, topic: str, offset: int,
              cfg: Mapping[str, Any], warnings: list[str]) -> list[str]:
    count = pdf_page_count(path, cfg)
    intro_last = min(15, count) if count else 15
    intro = extract_pages_text(path, 1, intro_last, cfg)
    target, matched = _choose_page(intro, topic)

    if count:
        first = max(1, target - 2)
        last = min(count, target + 6)
        if last - first + 1 < MIN_PAGES:
            first = max(1, last - MIN_PAGES + 1)
        if last - first + 1 > MAX_PAGES:
            last = first + MAX_PAGES - 1
    else:
        first, last = max(1, target - 2), target + 6

    try:
        pages = extract_pages_text(path, first, last, cfg)
    except PdfSliceError:
        try:
            pages = extract_pages_text(path, target, target, cfg)
            first = target
        except PdfSliceError as exc:
            raise PdfSliceError(str(exc)) from exc

    lines = [f"### {label}：`{path.name}`"]
    if not matched and plain(topic):
        lines.append("- 未找到有证据支持的章节，已回退前几页；请核对原页。")
    if offset:
        lines.append(f"- 页码换算：印刷页 = PDF 物理页 + {offset}")
    total_chars = 0
    ocr_used = 0
    for physical, text in enumerate(pages, start=first):
        content = text.strip()
        method = "文本层"
        if len(content) < 30 and ocr_used < OCR_PAGE_BUDGET:
            ocr_used += 1
            detected = page_ocr(path, physical, cfg)
            if detected:
                content, method = detected, "本地 OCR，需核对公式"
        if not content:
            content, method = "无可提取文本，请核对原页。", "无文本层"
        if total_chars + len(content) > MAX_CHARS:
            remaining = max(0, MAX_CHARS - total_chars)
            content = content[:remaining].rstrip() + "…"
            method += "（已截断）"
        total_chars += len(content)
        printed = physical + int(offset or 0)
        lines.extend([f"- 印刷 p{printed} / PDF p{physical}（{method}）", "",
                      "  " + content.replace("\n", "\n  "), ""])
        if total_chars >= MAX_CHARS:
            break
    return lines
