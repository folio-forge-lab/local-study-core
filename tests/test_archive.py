# -*- coding: utf-8 -*-
"""阶段 5：归档清单、校验值与幂等状态测试。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.archive import ArchiveError, archive_session, is_processed, load_state
from src.archive.state import state_path
from src.common.config import DEFAULTS, deep_merge
from tests.support import write_json


def _setup(root: Path, quarantine: bool = False) -> tuple[Path, Path, Path, dict]:
    session = root / "inbox" / "arc_demo"
    work = root / "work" / "arc_demo"
    out = root / "output" / "LA" / "arc_demo"
    session.mkdir(parents=True)
    work.mkdir(parents=True)
    (out / "PDF").mkdir(parents=True)
    (session / "meta.json").write_text(json.dumps({
        "session_id": "arc_demo", "title": "示例主题", "lecture_date": "2026-03-02",
        "section": "3-4", "domain": "math", "semester": "2026-2027-fall",
        "notes_prefix": "LA",
    }, ensure_ascii=False), encoding="utf-8")
    (session / "lecture.wav").write_bytes(b"demo-audio")
    (out / "note.md").write_text("# 笔记\n", encoding="utf-8")
    (out / "note.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    (out / "PDF" / "note.pdf").write_bytes(b"%PDF-1.4 demo")
    (out / "note.log").write_text("This is XeTeX\n", encoding="utf-8")
    (out / "assets").mkdir()
    (out / "assets" / "img.txt").write_text("asset", encoding="utf-8")
    write_json(work / "tasks.json", {
        "tasks": [{"title": "完成作业", "category": "homework",
                   "due_date": "2026-03-11", "timestamp": "00:01:00",
                   "quote": "课后完成作业", "confidence": 0.9}],
        "task_count": 1,
    })
    (work / "tasks.md").write_text("【本讲课后任务提示】\n- 完成作业\n", encoding="utf-8")
    write_json(work / "extraction_report.json", {"ok": True})
    write_json(work / "export_report.json", {
        "ok": True, "status": "ok", "rounds": 2, "log_fatal": False,
        "warnings": ["Overfull demo"],
    })
    cfg = deep_merge(DEFAULTS, {"archive": {
        "state_file": str(root / "state" / "processed.json"),
        "quarantine_source": quarantine,
    }})
    return session, work, out, cfg


class ArchiveTests(unittest.TestCase):
    def test_manifest_and_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session, work, out, cfg = _setup(root)
            report = archive_session(session, work, out, cfg)
            self.assertTrue(report["ok"])
            manifest = json.loads((out / "session_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["schema_version"], "1.0")
            self.assertEqual(manifest["session"]["session_id"], "arc_demo")
            self.assertEqual(manifest["session"]["semester"], "2026-2027-fall")
            self.assertEqual(manifest["compile"]["status"], "ok")
            self.assertEqual(manifest["tasks"]["count"], 1)
            self.assertEqual(manifest["tasks"]["categories"]["homework"], 1)
            self.assertEqual(len(manifest["source"]["sha256"]), 64)
            self.assertIn("note.md", manifest["files"])
            self.assertIn("PDF/note.pdf", manifest["files"])
            self.assertNotIn("session_manifest.json", manifest["files"])
            self.assertTrue((out / "tasks.json").is_file())
            self.assertTrue((out / "extraction_report.json").is_file())
            self.assertTrue((out / "export_report.json").is_file())
            state = load_state(state_path(cfg))
            self.assertEqual(state["records"][-1]["status"], "archived")
            self.assertTrue(is_processed(manifest["source"]["sha256"], "arc_demo",
                                         state_path(cfg)))
            again = archive_session(session, work, out, cfg)
            self.assertTrue(again.get("skipped"))

    def test_quarantine_moves_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session, work, out, cfg = _setup(root, quarantine=True)
            report = archive_session(session, work, out, cfg)
            self.assertTrue(report["ok"])
            self.assertFalse((session / "lecture.wav").exists())
            archived = session / "_archive" / "lecture.wav"
            self.assertTrue(archived.is_file())
            manifest = json.loads((out / "session_manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest["source"]["quarantined"])
            self.assertIn("_archive/lecture.wav", manifest["source"]["archive_path"])

    def test_missing_tex_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session, work, out, cfg = _setup(root)
            (out / "note.tex").unlink()
            with self.assertRaises(ArchiveError):
                archive_session(session, work, out, cfg)


if __name__ == "__main__":
    unittest.main()
