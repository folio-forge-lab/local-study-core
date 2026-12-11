# -*- coding: utf-8 -*-
"""关键帧候选抽取、保守去重与总览图。"""
from __future__ import annotations

import math
import re
import shutil
from pathlib import Path
from typing import Any

from .errors import PreprocessError
from .media import run_cmd
from .params import ExtractParams


def crop_ratios(value: str) -> tuple[float, float, float, float]:
    try:
        ratios = tuple(float(part.strip()) for part in str(value).split(","))
    except ValueError as exc:
        raise PreprocessError("ocr_crop 必须是 left,top,width,height 四个比例") from exc
    if len(ratios) != 4 or any(not 0.0 <= part <= 1.0 for part in ratios):
        raise PreprocessError("ocr_crop 四个比例都必须位于 [0,1]")
    left, top, width, height = ratios
    if width <= 0 or height <= 0 or left + width > 1 or top + height > 1:
        raise PreprocessError("ocr_crop 裁切区域必须位于画面内且宽高非零")
    return ratios  # type: ignore[return-value]


def crop_for_ocr(image, ratios: tuple[float, float, float, float]):
    left, top, width, height = ratios
    box = (round(image.width * left), round(image.height * top),
           round(image.width * (left + width)), round(image.height * (top + height)))
    return image.crop(box)


def frame_signature(path: Path, ratios: tuple[float, float, float, float]):
    from PIL import Image
    import numpy as np

    with Image.open(path) as source:
        image = crop_for_ocr(source.convert("L"), ratios)
        pixels = np.asarray(image.resize((64, 36), Image.Resampling.LANCZOS), dtype=np.float32)
        hash_image = image.resize((17, 16), Image.Resampling.LANCZOS)
        hash_array = np.asarray(hash_image, dtype=np.float32)
        bits = (hash_array[:, 1:] > hash_array[:, :-1]).flatten()
    return bits, pixels


def is_periodic_duplicate(bits, pixels, anchors, hamming: int,
                          pixel_delta: float) -> bool:
    """周期帧去重：与最近锚点同时满足 dHash 距离与平均像素差阈值才判重。

    允许「文字相同但公式已变」的帧保留下来。
    """
    import numpy as np

    for old_bits, old_pixels in anchors:
        distance = int(np.count_nonzero(bits != old_bits))
        mean_delta = float(np.mean(np.abs(pixels - old_pixels)))
        if distance <= int(hamming) and mean_delta <= float(pixel_delta):
            return True
    return False


def _clock(timestamp: float) -> str:
    seconds = max(0, int(round(float(timestamp))))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def extract_frame_candidates(src: Path, workdir: Path, ffmpeg: Path,
                             params: ExtractParams) -> list[tuple[Path, float, str, float]]:
    candidates = workdir / "candidates"
    if candidates.exists():
        shutil.rmtree(candidates)
    candidates.mkdir(parents=True)
    pattern = candidates / "candidate_%04d.jpg"
    select = (f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{params.frame_interval})"
              f"+gt(scene,{params.scene_threshold})',metadata=print")
    cp = run_cmd([str(ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "info", "-y",
                  "-i", str(src), "-vf", select, "-fps_mode", "vfr",
                  "-q:v", "2", str(pattern)], timeout=3600)
    log = (cp.stderr or b"").decode("utf-8", "replace")
    times = [float(value) for value in
             re.findall(r"Parsed_metadata_\d+.*?pts_time:([0-9.]+)", log)]
    scores = [float(value) for value in
              re.findall(r"Parsed_metadata_\d+.*?lavfi\.scene_score=([0-9.]+)", log)]
    files = sorted(candidates.glob("candidate_*.jpg"))
    if not files:
        raise PreprocessError("场景 / 周期抽帧没有产生任何画面。")
    if len(times) != len(files) or len(scores) != len(files):
        raise PreprocessError(
            f"关键帧时间戳 / 场景分数数量不一致：frames={len(files)}, "
            f"pts={len(times)}, scores={len(scores)}；拒绝伪造时间戳。")
    return [(path, timestamp, "scene" if score >= params.scene_threshold else "periodic",
             score) for path, timestamp, score in zip(files, times, scores)]


def write_contact_sheets(frames: list[dict[str, Any]], out_dir: Path) -> list[str]:
    from PIL import Image, ImageDraw

    sheet_paths: list[str] = []
    per_sheet, columns, thumb_w, thumb_h, label_h = 24, 4, 320, 180, 24
    for page, start in enumerate(range(0, len(frames), per_sheet), 1):
        group = frames[start:start + per_sheet]
        rows = math.ceil(len(group) / columns)
        sheet = Image.new("RGB", (columns * thumb_w, rows * (thumb_h + label_h)), "white")
        draw = ImageDraw.Draw(sheet)
        for index, frame in enumerate(group):
            with Image.open(out_dir / frame["path"]) as source:
                thumb = source.convert("RGB").resize((thumb_w, thumb_h),
                                                     Image.Resampling.LANCZOS)
            x = (index % columns) * thumb_w
            y = (index // columns) * (thumb_h + label_h)
            sheet.paste(thumb, (x, y))
            draw.text((x + 6, y + thumb_h + 4),
                      f"{frame['index']:04d}  {frame['timestamp']}", fill="black")
        name = f"frames_overview_{page:02d}.jpg"
        sheet.save(out_dir / name, quality=88)
        sheet_paths.append(name)
    return sheet_paths


def extract_frames_and_ocr(src: Path, out_dir: Path, cfg, params: ExtractParams
                           ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    try:
        from PIL import Image  # noqa: F401
        import numpy as np  # noqa: F401
    except ImportError as exc:
        raise PreprocessError(
            "缺少 Pillow / numpy，无法执行关键帧提取；请安装后重试，或使用纯音频模式。") from exc
    from . import ocr
    from .media import locate_ffmpeg

    engine = ocr.create_engine()
    ratios = crop_ratios(params.ocr_crop)
    frames_dir = out_dir / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True)
    workdir = out_dir / "_frames_work"
    workdir.mkdir(parents=True, exist_ok=True)

    candidates = extract_frame_candidates(src, workdir, locate_ffmpeg(cfg, "ffmpeg"), params)
    kept: list[dict[str, Any]] = []
    anchors: list[tuple[Any, Any]] = []
    duplicates = 0
    for candidate, timestamp, kind, scene_score in candidates:
        bits, pixels = frame_signature(candidate, ratios)
        duplicate = kind == "periodic" and is_periodic_duplicate(
            bits, pixels, anchors[-4:], params.dedupe_hamming, params.dedupe_pixel_delta)
        if duplicate:
            duplicates += 1
            candidate.unlink(missing_ok=True)
            continue
        if kind == "periodic":
            anchors.append((bits, pixels))
        index = len(kept) + 1
        minutes = int(timestamp // 60)
        seconds = int(round(timestamp)) % 60
        name = f"frame_{index:04d}_{minutes:02d}m{seconds:02d}s.jpg"
        destination = frames_dir / name
        candidate.replace(destination)
        kept.append({"index": index, "time_sec": round(timestamp, 3),
                     "timestamp": _clock(timestamp), "path": f"frames/{name}",
                     "kind": kind, "scene_score": round(scene_score, 6)})
    if not kept:
        raise PreprocessError("关键帧去重后为空。")

    for frame in kept:
        ocr.ocr_frame(out_dir, frame, ratios, engine, params.ocr_min_confidence)
    stats = {
        "candidates": len(candidates), "kept": len(kept), "duplicates": duplicates,
        "scene_frames": sum(frame["kind"] == "scene" for frame in kept),
        "periodic_frames": sum(frame["kind"] == "periodic" for frame in kept),
        "ocr_crop": params.ocr_crop,
        "overview_sheets": write_contact_sheets(kept, out_dir),
        "frame_count": len(kept),
    }
    ocr.write_summary(src.name, out_dir, kept, params, stats)
    return kept, stats
