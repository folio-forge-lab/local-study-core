# -*- coding: utf-8 -*-
"""阶段 4：TeX 清洗、两遍编译与验收测试。"""
from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.export import UnsafeTeX, export_session, parse_log, sanitize, sanitize_file
from src.export.compendium import build_compendium
from src.export.compile import compile_pdf
from src.common.config import DEFAULTS
from src.common.locking import FileLock
from tests.support import TEX, write_json


def _fake_runner_factory(fail: bool = False):
    def runner(argv, cwd, timeout, stdout, stderr, stdin, creationflags):
        build = next(Path(arg.split("=", 1)[1]) for arg in argv
                     if arg.startswith("-output-directory="))
        stem = Path(argv[-1]).stem
        log = build / f"{stem}.log"
        if fail:
            log.write_text("! Undefined control sequence.\n", encoding="utf-8")
            return subprocess.CompletedProcess(argv, 1, b"", b"")
        log.write_text("This is XeTeX\nOutput written on demo.pdf\n", encoding="utf-8")
        (build / f"{stem}.pdf").write_bytes(b"%PDF-1.4 demo")
        return subprocess.CompletedProcess(argv, 0, b"", b"")
    return runner


class SanitizerTests(unittest.TestCase):
    def test_valid_document_unchanged(self) -> None:
        self.assertEqual(sanitize(TEX), TEX)

    def test_prose_specials_escaped(self) -> None:
        text = ("\\documentclass{article}\n\\begin{document}\n"
                "变量 a_b 与 A & B\n\\end{document}\n")
        clean = sanitize(text)
        self.assertIn(r"a\_b", clean)
        self.assertIn(r"A \& B", clean)

    def test_unterminated_math_rejected(self) -> None:
        text = "\\begin{document}\n$x +\n\\end{document}\n"
        with self.assertRaises(UnsafeTeX):
            sanitize(text)

    def test_unexpected_environment_end_rejected(self) -> None:
        text = "\\begin{document}\n\\end{itemize}\n\\end{document}\n"
        with self.assertRaises(UnsafeTeX):
            sanitize(text)

    def test_sanitize_file_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "note.tex"
            path.write_text("\\begin{document}\na_b\n\\end{document}\n", encoding="utf-8")
            self.assertTrue(sanitize_file(path))
            self.assertIn(r"a\_b", path.read_text(encoding="utf-8"))


class CompileTests(unittest.TestCase):
    def test_two_pass_success_and_pdf_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tex = root / "note.tex"
            tex.write_text(TEX, encoding="utf-8")
            result = compile_pdf(tex, root, "fake-xelatex",
                                 runner=_fake_runner_factory())
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["rounds"], 2)
            self.assertTrue((root / "PDF" / "note.pdf").is_file())
            self.assertTrue((root / "note.log").is_file())

    def test_compile_failure_keeps_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tex = root / "note.tex"
            tex.write_text(TEX, encoding="utf-8")
            result = compile_pdf(tex, root, "fake-xelatex",
                                 runner=_fake_runner_factory(fail=True))
            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "compile_failed")
            self.assertTrue((root / "note.log").is_file())
            self.assertFalse((root / "PDF" / "note.pdf").exists())

    def test_log_warnings_do_not_block(self) -> None:
        fatal, warnings = parse_log(
            "Overfull \\hbox (1.0pt too wide) in paragraph\nMissing character: X\n")
        self.assertFalse(fatal)
        self.assertEqual(len(warnings), 2)


class ExportSessionTests(unittest.TestCase):
    def test_missing_xelatex_preserves_tex(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out, work = root / "out", root / "work"
            out.mkdir()
            tex = out / "note.tex"
            tex.write_text(TEX, encoding="utf-8")
            with mock.patch("src.export.run.locate_xelatex", return_value=None):
                report = export_session(tex, out, work)
            self.assertFalse(report["ok"])
            self.assertEqual(report["status"], "missing_xelatex")
            self.assertTrue(tex.is_file())
            self.assertTrue((work / "export_report.json").is_file())

    def test_fake_compiler_success(self) -> None:
        from tests.support import fake_compiler
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out, work = root / "out", root / "work"
            out.mkdir()
            tex = out / "note.tex"
            tex.write_text(TEX, encoding="utf-8")
            report = export_session(tex, out, work, compiler=fake_compiler)
            self.assertTrue(report["ok"], report)
            self.assertEqual(report["status"], "ok")
            self.assertTrue((out / "PDF" / "note.pdf").is_file())
            self.assertTrue((out / "note.log").is_file())

    def test_fake_compiler_failure_preserves_tex(self) -> None:
        def compiler(tex_path, output_dir, engine, cfg, timeout):
            return {"ok": False, "status": "compile_failed", "rounds": 1,
                    "pdf_path": "", "pdf_bytes": 0, "log_fatal": True,
                    "warnings": [], "error": "boom"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out, work = root / "out", root / "work"
            out.mkdir()
            (out / "PDF").mkdir()
            (out / "PDF" / "note.pdf").write_bytes(b"%PDF-1.4 stale")
            tex = out / "note.tex"
            tex.write_text(TEX, encoding="utf-8")
            report = export_session(tex, out, work, compiler=compiler)
            self.assertFalse(report["ok"])
            self.assertEqual(report["status"], "compile_failed")
            self.assertTrue(tex.is_file())
            self.assertFalse((out / "PDF" / "note.pdf").exists())


def _write_lecture(root: Path, sid: str, date: str, title: str, *,
                   body: str = "正文", manifest: bool = True,
                   skipped: bool = False, empty_file: bool = False) -> Path:
    session = root / "LA" / sid
    (session / "assets").mkdir(parents=True)
    (session / "assets" / "pic.png").write_bytes(b"img")
    if empty_file:
        md_text = "   \n"
    else:
        md_text = (f"# {title}\n\n- **日期**：{date}\n\n{body}\n\n"
                   f"![图](assets/pic.png)\n")
    (session / "note.md").write_text(md_text, encoding="utf-8")
    (session / "note.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n"
        f"{body} TeX\n\\includegraphics{{assets/pic.png}}\n\\end{{document}}\n",
        encoding="utf-8")
    if manifest:
        write_json(session / "session_manifest.json", {
            "session": {"session_id": sid, "title": title, "lecture_date": date},
            "artifacts": {"notes_markdown": {"path": "note.md"},
                          "notes_tex": {"path": "note.tex"}},
            "skipped": skipped,
        })
    return session


def _compiler(content: bytes = b"%PDF-1.4 compendium", ok: bool = True):
    def compiler(tex_path, output_dir, engine, cfg, timeout):
        out = Path(output_dir)
        pdf_dir = out / "PDF"
        pdf_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(tex_path).stem
        log = out / f"{stem}.log"
        log.write_text("Overfull \\hbox demo\n", encoding="utf-8")
        if not ok:
            return {"ok": False, "status": "compile_failed", "rounds": 1,
                    "pdf_path": "", "pdf_bytes": 0, "log_path": str(log),
                    "log_fatal": True, "warnings": [], "error": "demo failure"}
        pdf = pdf_dir / f"{stem}.pdf"
        pdf.write_bytes(content)
        return {"ok": True, "status": "ok", "rounds": 2,
                "pdf_path": str(pdf), "pdf_bytes": len(content),
                "log_path": str(log), "log_fatal": False,
                "warnings": ["Overfull \\hbox demo"], "error": ""}
    return compiler


class CompendiumTests(unittest.TestCase):
    def test_sorting_and_asset_rewrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_lecture(root, "b_lecture", "2026-03-03", "第二讲", body="第二讲正文")
            _write_lecture(root, "a_lecture", "2026-03-01", "第一讲", body="第一讲正文")
            _write_lecture(root, "m_lecture", "", "无清单讲次", manifest=False)
            _write_lecture(root, "empty_lecture", "2026-03-04", "空堂", empty_file=True)
            _write_lecture(root, "skip_lecture", "2026-03-05", "跳过", skipped=True)
            report = build_compendium("LA", root, cfg=DEFAULTS,
                                      compiler=_compiler())
            self.assertTrue(report["ok"], report)
            self.assertEqual(report["lectures"], 3)
            comp = root / "LA" / "_compendium"
            markdown = (comp / "LA_compendium.md").read_text(encoding="utf-8")
            self.assertLess(markdown.find("m_lecture"), markdown.find("第一讲"))
            self.assertLess(markdown.find("第一讲"), markdown.find("第二讲"))
            self.assertNotIn("空堂", markdown)
            self.assertNotIn("skip_lecture", markdown)
            self.assertIn("../a_lecture/assets/pic.png", markdown)
            self.assertIn("../b_lecture/assets/pic.png", markdown)
            tex = (comp / "LA_compendium.tex").read_text(encoding="utf-8")
            self.assertIn("\\includegraphics{../a_lecture/assets/pic.png}", tex)
            manifest = json.loads(
                (comp / "compendium_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual([item["session_id"] for item in manifest["lectures"]],
                             ["m_lecture", "a_lecture", "b_lecture"])
            self.assertEqual(manifest["compile"]["status"], "ok")
            for name in ("LA_compendium.md", "LA_compendium.tex", "LA_compendium.pdf",
                         "LA_compendium.log", "compendium_manifest.json"):
                self.assertTrue((comp / name).is_file(), name)

    def test_second_build_overwrites_fixed_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_lecture(root, "s_lecture", "2026-03-01", "第一讲", body="旧内容")
            build_compendium("LA", root, cfg=DEFAULTS,
                             compiler=_compiler(b"%PDF-1.4 v1"))
            comp = root / "LA" / "_compendium"
            self.assertEqual((comp / "LA_compendium.pdf").read_bytes(), b"%PDF-1.4 v1")
            md_path = root / "LA" / "s_lecture" / "note.md"
            md_path.write_text(md_path.read_text(encoding="utf-8") + "\n新增内容\n",
                               encoding="utf-8")
            build_compendium("LA", root, cfg=DEFAULTS,
                             compiler=_compiler(b"%PDF-1.4 v2"))
            self.assertIn("新增内容",
                          (comp / "LA_compendium.md").read_text(encoding="utf-8"))
            self.assertEqual((comp / "LA_compendium.pdf").read_bytes(), b"%PDF-1.4 v2")

    def test_compile_failure_preserves_existing_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_lecture(root, "s_lecture", "2026-03-01", "第一讲", body="正文")
            build_compendium("LA", root, cfg=DEFAULTS,
                             compiler=_compiler(b"%PDF-1.4 old"))
            report = build_compendium("LA", root, cfg=DEFAULTS,
                                      compiler=_compiler(ok=False))
            comp = root / "LA" / "_compendium"
            self.assertTrue(report["ok"])
            self.assertEqual(report["compile"]["status"], "compile_failed")
            self.assertEqual((comp / "LA_compendium.pdf").read_bytes(), b"%PDF-1.4 old")
            manifest = json.loads((comp / "compendium_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["compile"]["status"], "compile_failed")
            self.assertTrue(manifest["compile"]["preserved_previous_pdf"])

    def test_prefix_lock_blocks_concurrent_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_lecture(root, "s_lecture", "2026-03-01", "第一讲")
            comp = root / "LA" / "_compendium"
            comp.mkdir(parents=True)
            lock = FileLock(comp / ".compendium.lock", tag="test")
            self.assertTrue(lock.acquire())
            try:
                report = build_compendium("LA", root, cfg=DEFAULTS,
                                          compiler=_compiler())
            finally:
                lock.release()
            self.assertTrue(report.get("locked"))

    def test_no_pdf_keeps_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_lecture(root, "s_lecture", "2026-03-01", "第一讲")
            build_compendium("LA", root, cfg=DEFAULTS,
                             compiler=_compiler(b"%PDF-1.4 old"))
            report = build_compendium("LA", root, cfg=DEFAULTS,
                                      build_pdf=False, compiler=_compiler())
            comp = root / "LA" / "_compendium"
            self.assertEqual(report["compile"]["status"], "skipped")
            self.assertEqual((comp / "LA_compendium.pdf").read_bytes(), b"%PDF-1.4 old")


if __name__ == "__main__":
    unittest.main()