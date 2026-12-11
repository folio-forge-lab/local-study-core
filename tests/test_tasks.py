# -*- coding: utf-8 -*-
"""课后任务 sidecar 单元测试。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.tasks import (
    ensure_tasks_block, extract_from_work, extract_tasks, render_tasks_block,
)

SEGMENTS = [
    {"timestamp": "00:00:10", "text": "今天我们介绍特征值的几何意义。"},
    {"timestamp": "00:12:00",
     "text": "课后请大家完成习题 3.4 的第 2 到 6 题，下周三之前交。"},
    {"timestamp": "00:15:00", "text": "记得预习下一章第 4.1 节。"},
    {"timestamp": "00:16:00", "text": "下面进入下一部分。"},
    {"timestamp": "00:18:00", "text": "这不是作业，不用交。"},
]


class ExtractTests(unittest.TestCase):
    def test_extracts_homework(self) -> None:
        tasks = extract_tasks(SEGMENTS, lecture_date="2026-03-02",
                              lecture_title="特征值")
        self.assertGreaterEqual(len(tasks), 1)
        homework = next(item for item in tasks if item["category"] == "homework")
        self.assertEqual(homework["due_date"], "2026-03-11")
        self.assertIn("00:12:00", homework["timestamp"])
        self.assertGreater(homework["confidence"], 0.5)
        self.assertFalse(any("不用交" in item["quote"] for item in tasks))

    def test_reading_only(self) -> None:
        tasks = extract_tasks(
            [{"timestamp": "00:15:00", "text": "记得预习下一章第 4.1 节。"}],
            lecture_date="2026-03-02", lecture_title="特征值")
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["category"], "reading")

    def test_render_block(self) -> None:
        tasks = extract_tasks(SEGMENTS, lecture_date="2026-03-02")
        block = render_tasks_block(tasks)
        self.assertTrue(block.startswith("【本讲课后任务提示】"))
        self.assertIn("截止：", block)
        self.assertIn("原话", block)

    def test_work_dir_sidecar_and_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            (work / "transcript.json").write_text(json.dumps(
                {"segments": [
                    {"start": 0, "start_time": "00:00:00",
                     "text": "课后请大家完成作业，下节课交。"}]},
                ensure_ascii=False), encoding="utf-8")
            payload = extract_from_work(work, session_id="demo",
                                        lecture_date="2026-03-02")
            self.assertGreaterEqual(payload["task_count"], 1)
            self.assertTrue((work / "tasks.json").is_file())
            self.assertTrue((work / "tasks.md").is_file())
            self.assertTrue((work / "lecture_tasks.json").is_file())
            self.assertTrue((work / "lecture_tasks.md").is_file())

            empty = Path(tmp) / "empty"
            empty.mkdir()
            payload = extract_from_work(empty, session_id="empty")
            self.assertEqual(payload["task_count"], 0)
            self.assertTrue(payload["warnings"])
            self.assertIn("未识别到明确课后任务",
                          (empty / "tasks.md").read_text(encoding="utf-8"))

    def test_ensure_tasks_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            notes = Path(tmp) / "note.md"
            notes.write_text("# 笔记\n\n正文。\n", encoding="utf-8")
            tasks = [{"title": "完成作业", "category": "homework", "due_date": "",
                      "timestamp": "00:01:00", "quote": "课后完成作业"}]
            self.assertTrue(ensure_tasks_block(notes, tasks))
            text = notes.read_text(encoding="utf-8")
            self.assertIn("【本讲课后任务提示】", text)
            self.assertFalse(ensure_tasks_block(notes, tasks))


if __name__ == "__main__":
    unittest.main()
