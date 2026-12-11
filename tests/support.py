# -*- coding: utf-8 -*-
"""测试共用夹具：交付样例、假转写、假 Agent 与假编译器。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

META = {
    "session_id": "synth_demo",
    "title": "第3讲 特征值与对角化",
    "lecture_date": "2026-03-02",
    "section": "3-4",
    "domain": "math",
    "notes_prefix": "LA",
}

TEX = "\\documentclass{article}\n\\begin{document}\nx\n\\end{document}\n"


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


def fake_transcribe(src, out_dir, cfg, params, warnings):
    segments = [{"id": 1, "start": 0.0, "end": 0.5, "start_time": "00:00:00",
                 "end_time": "00:00:00", "text": "合成测试文本"}]
    metadata = {
        "engine": "whisper.cpp", "model": "local-model.bin", "language": "zh",
        "fingerprint": "unit-fingerprint", "initial_prompt": "",
        "glossary_chars": 0, "chunk_seconds": 1200, "chunks": 1, "workers": 1,
        "threads_per_worker": 1, "gpu_available": False, "gpu_active": False,
        "gpu_name": "", "gpu_device": None, "vad": None, "queue_seconds": 0,
        "reused_chunks": 0, "gpu_states": [None],
        "offset_strategy": "unit", "source_start_sec": 0.0,
        "source_audio_duration_sec": 1.0, "decoded_pcm_duration_sec": 1.0,
        "duration_covered_sec": 1.0,
    }
    return segments, metadata


def fake_executor(prompt: str, cfg: Mapping[str, Any]) -> dict[str, Any]:
    stem = re.search(r"文件名固定为 `([^`]+)`", prompt).group(1)
    out_dir = Path(re.search(r"- 笔记输出目录：(.+)", prompt).group(1).strip())
    (out_dir / f"{stem}.md").write_text(delivery_markdown(stem), encoding="utf-8")
    (out_dir / f"{stem}.tex").write_text(TEX, encoding="utf-8")
    return {"ok": True, "reason": "", "backend": "primary", "rc": 0,
            "elapsed": 0.01, "attempts": []}


def fake_compiler(tex_path, output_dir, engine, cfg, timeout) -> dict[str, Any]:
    tex = Path(tex_path)
    out = Path(output_dir)
    pdf_dir = out / "PDF"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    pdf = pdf_dir / f"{tex.stem}.pdf"
    pdf.write_bytes(b"%PDF-1.4 demo")
    log = out / f"{tex.stem}.log"
    log.write_text("This is XeTeX, Version demo\nOverfull \\hbox (1.0pt too wide) demo\n",
                   encoding="utf-8")
    return {"ok": True, "status": "ok", "rounds": 2, "pdf_path": str(pdf),
            "pdf_bytes": pdf.stat().st_size, "log_path": str(log),
            "log_fatal": False,
            "warnings": ["Overfull \\hbox (1.0pt too wide) demo"],
            "error": "", "elapsed": 0.01}


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
