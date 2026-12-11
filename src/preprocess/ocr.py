# -*- coding: utf-8 -*-
"""本地 OCR（RapidOCR）与幻灯片文本汇总。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..common.atomic import atomic_write_text
from .errors import PreprocessError


def create_engine():
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as exc:
        raise PreprocessError(
            "缺少 rapidocr_onnxruntime，无法执行视频关键帧 OCR；"
            "请在运行环境中安装该依赖，或使用纯音频模式。") from exc
    return RapidOCR()


def recognize(image_array, engine, min_confidence: float) -> tuple[list[str], str, float | None]:
    result, _ = engine(image_array)
    rows: list[tuple[float, float, str, float]] = []
    for box, text, confidence in result or []:
        if float(confidence) >= float(min_confidence) and str(text).strip():
            top = min(point[1] for point in box)
            left = min(point[0] for point in box)
            rows.append((top, left, str(text).strip(), float(confidence)))
    rows.sort(key=lambda row: (round(row[0] / 12), row[1]))
    lines = [row[2] for row in rows]
    mean = round(sum(row[3] for row in rows) / len(rows), 4) if rows else None
    return lines, "\n".join(lines), mean


def ocr_frame(out_dir: Path, frame: dict[str, Any], ratios, engine,
              min_confidence: float) -> None:
    from PIL import Image
    import numpy as np

    from .frames import crop_for_ocr

    with Image.open(out_dir / frame["path"]) as source:
        crop = crop_for_ocr(source.convert("RGB"), ratios)
        lines, text, mean = recognize(np.asarray(crop), engine, min_confidence)
    frame["ocr_lines"] = lines
    frame["ocr_text"] = text
    frame["ocr_mean_confidence"] = mean


def write_summary(src_name: str, out_dir: Path, frames: list[dict[str, Any]],
                  params, stats: dict[str, Any]) -> None:
    lines = [
        "# 板书 / PPT 关键帧 OCR 汇总", "",
        f"- **源文件**：`{src_name}`",
        f"- **抽帧**：场景变化 + {params.frame_interval:g}s 周期兜底",
        f"- **OCR 裁切比例（left, top, width, height）**：`{params.ocr_crop}`",
        f"- **候选帧 / 保留 / 去重**：{stats['candidates']} / {stats['kept']} / "
        f"{stats['duplicates']}",
        "", "> OCR 对手写数学符号可能产生误识别。任何定义、定理、矩阵和上下标都应以"
        "链接中的原始关键帧为准。", "",
    ]
    for frame in frames:
        lines += [
            f"## {frame['timestamp']} · `{Path(frame['path']).name}`", "",
            f"![关键帧 {frame['index']}]({frame['path']})", "",
        ]
        if frame["ocr_text"]:
            confidence = frame["ocr_mean_confidence"]
            lines += [f"**OCR 文本（平均置信度 {confidence:.1%}）**", "",
                      "```text", frame["ocr_text"], "```", ""]
        else:
            lines += ["**未识别到达到阈值的文字，请直接查看关键帧。**", ""]
    atomic_write_text(out_dir / "slides_ocr.md", "\n".join(lines))
