# -*- coding: utf-8 -*-
"""交付结构校验：只校验，不代写笔记内容。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

CALLOUTS = (
    "> [!note] 课件/板书主干",
    "> [!tip] 课堂直觉与口头补充",
    "> [!warning] 考前暗示与易错点",
)
CROSS_HEADER = "| 对比维度 / 概念 | 核心定义与特征 | 适用前提 / 触发条件 | 常见混淆点与区分技巧 |"
MACHINE_SUMMARY = "期末复习索引元数据"
YAML_KEYS = ("course_id", "lecture_topic", "exam_priority", "core_concepts",
             "key_theorems_or_formulas", "homework_or_exam_refs")
TASKS_HEADING = "【本讲课后任务提示】"
IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
ABS_PATH_RE = re.compile(r"[A-Za-z]:[\\/]|/(?:home|Users)/")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except OSError:
        return ""


def _image_checks(text: str, output_dir: Path) -> tuple[bool, list[str]]:
    warnings: list[str] = []
    ok = True
    for raw in IMAGE_RE.findall(text):
        target = raw.strip().split(" ", 1)[0].strip("<>")
        if target.startswith(("http://", "https://", "data:")):
            warnings.append(f"外链图片未校验：{target[:60]}")
            continue
        if target.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", target):
            ok = False
            warnings.append(f"图片使用了绝对路径：{target[:80]}")
            continue
        if not (output_dir / target).is_file():
            ok = False
            warnings.append(f"图片不存在：{target}")
    return ok, warnings


def validate_delivery(markdown_path: str | Path, tex_path: str | Path, *,
                      output_dir: str | Path, tasks_expected: bool) -> dict[str, Any]:
    md_path, tex_file = Path(markdown_path), Path(tex_path)
    out = Path(output_dir)
    markdown = _read(md_path)
    tex = _read(tex_file)
    warnings: list[str] = []
    checks: dict[str, bool] = {}

    checks["markdown_exists"] = bool(markdown.strip())
    checks["tex_exists"] = bool(tex.strip())
    first_line = next((line.strip() for line in markdown.splitlines() if line.strip()), "")
    checks["title"] = first_line.startswith("# ")
    checks["metadata_block"] = len(re.findall(
        r"(?m)^-\s+\*\*.+?\*\*\s*[：:]", markdown)) >= 3
    checks["anchor_section"] = bool(re.search(
        r"(?m)^##.*讲前锚点", markdown))
    checks["source_layers"] = all(item in markdown for item in CALLOUTS)
    checks["cross_lecture_table"] = CROSS_HEADER in markdown
    index_count = markdown.count(MACHINE_SUMMARY)
    checks["machine_index"] = index_count == 1 and "```yaml" in markdown and \
        all(key in markdown for key in YAML_KEYS)
    checks["self_test"] = bool(re.search(r"(?m)^##.*(?:课后复习自测题|课后自测)", markdown)) \
        and "<details>" in markdown and "参考解析" in markdown
    checks["tasks_section"] = (not tasks_expected) or TASKS_HEADING in markdown
    image_ok, image_warnings = _image_checks(markdown, out)
    checks["images_resolvable"] = image_ok
    warnings.extend(image_warnings)
    checks["tex_structure"] = ("\\documentclass" in tex and
                               "\\begin{document}" in tex and
                               "\\end{document}" in tex)

    for label, text in (("Markdown", markdown), ("TeX", tex)):
        if ABS_PATH_RE.search(text):
            warnings.append(f"{label} 中出现疑似本机绝对路径，请移除。")

    return {"ok": all(checks.values()), "checks": checks, "warnings": warnings}
