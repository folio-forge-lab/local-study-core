# -*- coding: utf-8 -*-
"""v0.1 端到端：inbox → 提取 → 任务 → 上下文 → 合成 → 编译 → 归档。"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.archive import is_processed
from src.archive.state import state_path
from src.common.config import DEFAULTS, deep_merge
from src.common.hashing import sha256_file
from src.common.locking import FileLock
from src.session import batch_sessions, run_session
from tests.support import fake_compiler, fake_executor, fake_transcribe

REPO = Path(__file__).resolve().parents[1]
DEMO = REPO / "examples" / "demo_session"


def _cfg(root: Path) -> dict:
    return deep_merge(DEFAULTS, {
        "preprocess": {"work_root": str(root / "work")},
        "archive": {
            "state_file": str(root / "state" / "processed.json"),
            "quarantine_source": False,
        },
        "session": {
            "lock_file": str(root / "state" / "session.lock"),
            "state_file": str(root / "state" / "session_state.json"),
        },
    })


def _copy_demo(root: Path, name: str = "demo_session") -> Path:
    target = root / "inbox" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(DEMO, target)
    return target


class EndToEndTests(unittest.TestCase):
    def test_full_pipeline_to_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = _copy_demo(root)
            cfg = _cfg(root)
            with mock.patch("src.preprocess.extract.transcribe_video",
                            side_effect=fake_transcribe):
                report = run_session(
                    session, cfg, work_root=root / "work",
                    output_root=root / "output",
                    executor=fake_executor, compiler=fake_compiler,
                    quarantine=False)
            self.assertTrue(report["ok"], report)
            self.assertFalse(report["degraded"])
            self.assertEqual([stage["stage"] for stage in report["stages"]],
                             ["extract", "tasks", "context", "synthesize",
                              "export", "archive"])
            out = root / "output" / "DEMO" / "demo_session"
            manifest_path = out / "session_manifest.json"
            self.assertTrue(manifest_path.is_file())
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["session"]["session_id"], "demo_session")
            self.assertEqual(manifest["compile"]["status"], "ok")
            self.assertTrue(manifest["compile"]["pdf_present"])
            self.assertEqual(manifest["tasks"]["count"], 0)
            for name in ("tasks.json", "tasks.md", "extraction_report.json",
                         "export_report.json", "session_manifest.json"):
                self.assertTrue((out / name).is_file(), name)
            self.assertTrue((out / "PDF").is_dir())
            notes_rel = manifest["artifacts"]["notes_markdown"]["path"]
            notes_path = out / notes_rel
            self.assertTrue(notes_path.is_file())
            recorded = manifest["files"][notes_rel]["sha256"]
            self.assertEqual(recorded, sha256_file(notes_path))
            self.assertTrue(is_processed(manifest["source"]["sha256"], "demo_session",
                                         state_path(cfg)))
            self.assertTrue((root / "work" / "demo_session" / "session_report.json").is_file())

            with mock.patch("src.preprocess.extract.transcribe_video",
                            side_effect=AssertionError("已归档会话不应重新提取")):
                again = batch_sessions(
                    cfg, inbox_root=root / "inbox", work_root=root / "work",
                    output_root=root / "output", max_sessions=5,
                    quarantine=False)
            self.assertTrue(again["ok"])
            self.assertEqual(again["results"], [])
            self.assertEqual(again["skipped"][0]["session_id"], "demo_session")

    def test_single_run_skips_processed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = _copy_demo(root)
            cfg = _cfg(root)
            with mock.patch("src.preprocess.extract.transcribe_video",
                            side_effect=fake_transcribe):
                run_session(session, cfg, work_root=root / "work",
                            output_root=root / "output",
                            executor=fake_executor, compiler=fake_compiler,
                            quarantine=False)
            with mock.patch("src.preprocess.extract.transcribe_video",
                            side_effect=AssertionError("不应重新提取")):
                report = run_session(session, cfg, work_root=root / "work",
                                     output_root=root / "output",
                                     executor=fake_executor, compiler=fake_compiler,
                                     quarantine=False)
            self.assertTrue(report.get("skipped"))

    def test_missing_xelatex_still_archives_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = _copy_demo(root)
            cfg = _cfg(root)
            with mock.patch("src.preprocess.extract.transcribe_video",
                            side_effect=fake_transcribe), \
                    mock.patch("src.export.run.locate_xelatex", return_value=None):
                report = run_session(
                    session, cfg, work_root=root / "work",
                    output_root=root / "output",
                    executor=fake_executor, quarantine=False)
            self.assertTrue(report["ok"], report)
            self.assertTrue(report["degraded"])
            out = root / "output" / "DEMO" / "demo_session"
            manifest = json.loads((out / "session_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["compile"]["status"], "missing_xelatex")
            self.assertFalse(manifest["compile"]["pdf_present"])
            self.assertTrue(any(out.glob("*.tex")))
            self.assertTrue(any(out.glob("*.md")))


class BatchTests(unittest.TestCase):
    def test_isolation_and_blocked_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _copy_demo(root, "alpha_session")
            broken = root / "inbox" / "broken_session"
            broken.mkdir(parents=True)
            (broken / "a.wav").write_bytes(b"")
            (broken / "b.wav").write_bytes(b"")
            cfg = _cfg(root)
            with mock.patch("src.preprocess.extract.transcribe_video",
                            side_effect=fake_transcribe), \
                    mock.patch("src.export.compendium.locate_xelatex",
                               return_value=None):
                report = batch_sessions(
                    cfg, inbox_root=root / "inbox", work_root=root / "work",
                    output_root=root / "output", max_sessions=5,
                    budget_minutes=60, executor=fake_executor,
                    compiler=fake_compiler, quarantine=False,
                    build_compendium=True)
            self.assertTrue(report["ok"])
            self.assertEqual(len(report["results"]), 1)
            self.assertTrue(report["results"][0]["ok"])
            self.assertEqual(report["blocked"][0]["session_id"], "broken_session")
            self.assertTrue(report["compendiums"])
            compendium_md = root / "output" / "DEMO" / "_compendium" / "DEMO_compendium.md"
            self.assertTrue(compendium_md.is_file())

    def test_max_sessions_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _copy_demo(root, "s1_session")
            _copy_demo(root, "s2_session")
            cfg = _cfg(root)
            with mock.patch("src.preprocess.extract.transcribe_video",
                            side_effect=fake_transcribe):
                report = batch_sessions(
                    cfg, inbox_root=root / "inbox", work_root=root / "work",
                    output_root=root / "output", max_sessions=1,
                    budget_minutes=60, executor=fake_executor,
                    compiler=fake_compiler, quarantine=False)
            self.assertEqual(len(report["results"]), 1)
            self.assertEqual(len(report["deferred"]), 1)

    def test_budget_defers_remaining(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _copy_demo(root, "b1_session")
            _copy_demo(root, "b2_session")
            cfg = _cfg(root)
            with mock.patch("src.preprocess.extract.transcribe_video",
                            side_effect=fake_transcribe):
                report = batch_sessions(
                    cfg, inbox_root=root / "inbox", work_root=root / "work",
                    output_root=root / "output", max_sessions=5,
                    budget_minutes=0, executor=fake_executor,
                    compiler=fake_compiler, quarantine=False)
            self.assertEqual(len(report["results"]), 1)
            self.assertEqual(len(report["deferred"]), 1)

    def test_single_instance_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _copy_demo(root)
            cfg = _cfg(root)
            lock = FileLock(Path(cfg["session"]["lock_file"]), tag="test")
            self.assertTrue(lock.acquire())
            try:
                report = batch_sessions(cfg, inbox_root=root / "inbox",
                                        work_root=root / "work",
                                        output_root=root / "output")
            finally:
                lock.release()
            self.assertTrue(report.get("locked"))
            self.assertEqual(report["results"], [])


if __name__ == "__main__":
    unittest.main()
