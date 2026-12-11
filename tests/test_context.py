# -*- coding: utf-8 -*-
"""阶段 2.5 上下文包单元测试。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from src.common.config import DEFAULTS
from src.context import ContextError, build_context
from src.context.speech import compress_segments


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _make_session(root: Path) -> tuple[Path, Path]:
    session = root / "context_demo"
    work = root / "work" / "context_demo"
    (session / "docs").mkdir(parents=True)
    (work / "frames").mkdir(parents=True)
    (session / "meta.json").write_text(json.dumps({
        "session_id": "context_demo", "title": "特征值与对角化",
        "slides": {"file": "docs/slides.pdf"},
    }, ensure_ascii=False), encoding="utf-8")
    (session / "docs" / "slides.pdf").write_bytes(b"this is not a pdf")
    _write_json(work / "transcript.json", {
        "segments": [
            {"start": 0.0, "start_time": "00:00:00", "text": "嗯"},
            {"start": 1.0, "start_time": "00:00:01", "text": "今天我们讲特征值与特征向量"},
            {"start": 32.0, "start_time": "00:00:32", "text": "特征值与特征向量"},
            {"start": 61.0, "start_time": "00:01:01", "text": "下面看对角化的条件"},
        ]
    })
    gray = Image.new("RGB", (120, 80), (128, 128, 128))
    white = Image.new("RGB", (120, 80), (245, 245, 245))
    gray.save(work / "frames" / "f1.jpg")
    gray.save(work / "frames" / "f2.jpg")
    white.save(work / "frames" / "f3.jpg")
    _write_json(work / "extraction_report.json", {
        "ok": True,
        "output": {"overview_sheets": ["frames_overview_01.jpg"]},
        "frames": [
            {"time_sec": 1.0, "timestamp": "00:00:01", "path": "frames/f1.jpg",
             "ocr_text": "矩阵的特征值与特征向量定义及其几何意义"},
            {"time_sec": 2.0, "timestamp": "00:00:02", "path": "frames/f2.jpg",
             "ocr_text": "矩阵的特征值与特征向量定义及其几何意义"},
            {"time_sec": 3.0, "timestamp": "00:00:03", "path": "frames/f3.jpg",
             "ocr_text": "对角化的充要条件与判定步骤"},
        ],
    })
    return session, work


class SpeechTests(unittest.TestCase):
    def test_window_and_fillers(self) -> None:
        lines = compress_segments([
            {"start": 0, "text": "嗯"},
            {"start": 1, "text": "第一段"},
            {"start": 32, "text": "第二段"},
            {"start": 61, "text": "第三段"},
        ])
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("- [00:00:01]"))
        self.assertNotIn("嗯", " ".join(lines))


class BundleTests(unittest.TestCase):
    def test_bundle_with_corrupt_pdf_is_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session, work = _make_session(Path(tmp))
            report = build_context(session, work, DEFAULTS)
            self.assertTrue(report["ok"])
            bundle = Path(report["bundle"]).read_text(encoding="utf-8")
            self.assertIn("## ASR 时间轴", bundle)
            self.assertIn("## 板书 OCR", bundle)
            self.assertIn("## 教材与参考讲义", bundle)
            self.assertIn("## 生成警告", bundle)
            self.assertEqual(report["stats"]["board_total"], 3)
            self.assertEqual(report["stats"]["board_kept"], 2)
            self.assertTrue(any("读取失败" in item or "不存在" in item
                                for item in report["warnings"]))

    def test_missing_transcript_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session, work = _make_session(Path(tmp))
            (work / "transcript.json").unlink()
            with self.assertRaises(ContextError):
                build_context(session, work, DEFAULTS)


if __name__ == "__main__":
    unittest.main()
