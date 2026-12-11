# -*- coding: utf-8 -*-
"""阶段 4：TeX 清洗、两遍编译与验收测试。"""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.export import UnsafeTeX, export_session, parse_log, sanitize, sanitize_file
from src.export.compile import compile_pdf
from tests.support import TEX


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


if __name__ == "__main__":
    unittest.main()
