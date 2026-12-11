# -*- coding: utf-8 -*-
"""阶段 3：命名、提示词、交付校验与编排测试。"""
from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from src.common.config import DEFAULTS
from src.synthesize import (
    SynthesizeError, build_prompt, build_stem, render_template,
    synthesize_session, validate_delivery,
)

META = {
    "session_id": "synth_demo",
    "title": "第3讲 特征值与对角化",
    "lecture_date": "2026-03-02",
    "section": "3-4",
    "domain": "math",
    "notes_prefix": "LA",
}


def delivery_markdown(title: str = "笔记") -> str:
    return f"""# {title}

- **日期**：2026-03-02
- **节次**：第3-4节
- **学科**：math

## 🧭 讲前锚点：本讲核心驱动问题

1. **特征值为什么重要？**
   结论。

## 🎯 一、考前核心重点

> [!note] 课件/板书主干
> 主干内容

> [!tip] 课堂直觉与口头补充
> 口头内容

> [!warning] 考前暗示与易错点
> 易错内容

## 📝 课后复习自测题

<details><summary>💡 点击查看参考解析</summary>解析</details>

## 🕸️ 五、纵向知识网络：跨讲概念对照表

| 对比维度 / 概念 | 核心定义与特征 | 适用前提 / 触发条件 | 常见混淆点与区分技巧 |
| :--- | :--- | :--- | :--- |

<details>
<summary>📌 期末复习索引元数据（机器可读）</summary>

```yaml
course_id: "synth_demo"
lecture_topic: "特征值"
exam_priority: "⭐⭐⭐ 必考核心"
core_concepts:
  - "特征值"
key_theorems_or_formulas:
  - "特征方程"
homework_or_exam_refs: []
```

</details>
"""


TEX = "\\documentclass{article}\n\\begin{document}\nx\n\\end{document}\n"


def _setup_session(root: Path) -> tuple[Path, Path, Path]:
    session = root / "inbox" / "synth_demo"
    work = root / "work" / "synth_demo"
    output = root / "output" / "synth_demo"
    session.mkdir(parents=True)
    work.mkdir(parents=True)
    (session / "meta.json").write_text(json.dumps(META, ensure_ascii=False),
                                       encoding="utf-8")
    (session / "lecture.mp4").write_bytes(b"demo")
    (work / "context_bundle.md").write_text("# 精选上下文\n特征值与对角化\n",
                                            encoding="utf-8")
    (work / "extraction_report.json").write_text(json.dumps({
        "ok": True,
        "input": {"sha256": "a" * 64, "video": str(session / "lecture.mp4")},
    }, ensure_ascii=False), encoding="utf-8")
    return session, work, output


class NamingTests(unittest.TestCase):
    def test_stem_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            info = build_stem(META, "synth_demo", Path("2026-03-02_lecture.mp4"),
                              Path(tmp))
        self.assertEqual(info["date"], "2026-03-02")
        self.assertEqual(info["section"], "第3-4节")
        self.assertEqual(info["topic"], "特征值与对角化")
        self.assertEqual(info["stem"], "LA_2026-03-02_第3-4节_特征值与对角化")

    def test_illegal_chars_and_collision(self) -> None:
        meta = dict(META, title='a/b:c*?"<>| 特征值')
        with tempfile.TemporaryDirectory() as tmp:
            info = build_stem(meta, "s", Path("2026-03-02_x.mp4"), Path(tmp))
            self.assertFalse(re.search(r'[\\/:*?"<>|]', info["stem"]))
            (Path(tmp) / f"{info['stem']}.md").write_text("x", encoding="utf-8")
            second = build_stem(meta, "s", Path("2026-03-02_x.mp4"), Path(tmp))
            self.assertTrue(second["stem"].endswith("_2"))

    def test_render_template(self) -> None:
        self.assertEqual(render_template("A{{x}}B", {"x": 1}), "A1B")
        with self.assertRaises(Exception):
            render_template("{{missing}}", {})


class PromptTests(unittest.TestCase):
    def test_cli_and_api_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session, work, output = _setup_session(Path(tmp))
            cli = build_prompt(session, work, output, DEFAULTS, meta=META, mode="cli")
            self.assertNotIn("{{", cli["prompt"])
            self.assertIn("math.md", cli["prompt"])
            self.assertIn("LA_2026-03-02_第3-4节_特征值与对角化", cli["prompt"])
            api = build_prompt(session, work, output, DEFAULTS, meta=META, mode="api")
            self.assertIn("无法读取本地文件", api["prompt"])
            self.assertIn("特征值与对角化", api["prompt"])

    def test_missing_context_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session, work, output = _setup_session(Path(tmp))
            (work / "context_bundle.md").unlink()
            from src.synthesize.prompt_builder import PromptError
            with self.assertRaises(PromptError):
                build_prompt(session, work, output, DEFAULTS, meta=META)


class ValidateTests(unittest.TestCase):
    def test_valid_delivery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md = root / "note.md"
            tex = root / "note.tex"
            md.write_text(delivery_markdown(), encoding="utf-8")
            tex.write_text(TEX, encoding="utf-8")
            result = validate_delivery(md, tex, output_dir=root, tasks_expected=False)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["checks"]["machine_index"])

    def test_missing_anchor_or_image_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md = root / "note.md"
            tex = root / "note.tex"
            tex.write_text(TEX, encoding="utf-8")
            md.write_text(delivery_markdown().replace("讲前锚点", "前言"), encoding="utf-8")
            self.assertFalse(validate_delivery(md, tex, output_dir=root,
                                               tasks_expected=False)["ok"])
            md.write_text(delivery_markdown() + "\n![x](assets/missing.jpg)\n",
                          encoding="utf-8")
            result = validate_delivery(md, tex, output_dir=root, tasks_expected=False)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["images_resolvable"])


class RunTests(unittest.TestCase):
    def test_synthesize_with_executor_appends_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session, work, output = _setup_session(Path(tmp))
            (work / "tasks.json").write_text(json.dumps({
                "tasks": [{"title": "完成作业", "category": "homework",
                           "due_date": "", "timestamp": "00:12:00",
                           "quote": "课后完成作业", "confidence": 0.8}],
                "task_count": 1,
            }, ensure_ascii=False), encoding="utf-8")
            (work / "tasks.md").write_text("【本讲课后任务提示】\n- 完成作业\n",
                                           encoding="utf-8")

            def executor(prompt: str, cfg) -> dict:
                stem = re.search(r"文件名固定为 `([^`]+)`", prompt).group(1)
                out_dir = Path(re.search(r"- 笔记输出目录：(.+)", prompt).group(1).strip())
                (out_dir / f"{stem}.md").write_text(delivery_markdown(stem),
                                                    encoding="utf-8")
                (out_dir / f"{stem}.tex").write_text(TEX, encoding="utf-8")
                return {"ok": True, "reason": "", "backend": "primary", "rc": 0,
                        "elapsed": 0.1, "attempts": []}

            report = synthesize_session(session, DEFAULTS, work_root=Path(tmp) / "work",
                                        output_root=Path(tmp) / "output",
                                        executor=executor)
            self.assertTrue(report["ok"], report)
            self.assertTrue(report["tasks_block_appended"])
            markdown = Path(report["markdown_path"]).read_text(encoding="utf-8")
            self.assertIn("【本讲课后任务提示】", markdown)
            self.assertTrue((work / "prompt.txt").is_file())
            self.assertTrue((work / "synthesize_check.json").is_file())

    def test_missing_context_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session, work, output = _setup_session(Path(tmp))
            (work / "context_bundle.md").unlink()
            with self.assertRaises(SynthesizeError):
                synthesize_session(session, DEFAULTS, work_root=Path(tmp) / "work",
                                   output_root=Path(tmp) / "output",
                                   executor=lambda prompt, cfg: {"ok": True})


if __name__ == "__main__":
    unittest.main()
