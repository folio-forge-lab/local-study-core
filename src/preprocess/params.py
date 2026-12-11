# -*- coding: utf-8 -*-
"""提取参数：内置默认值 < config 的 preprocess 段 < 会话 meta.json 覆盖。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..common.config import get

VIDEO_SUFFIXES = {
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".wmv",
    ".m4v", ".mpeg", ".mpg", ".ts",
}
AUDIO_SUFFIXES = {
    ".m4a", ".mp3", ".wav", ".aac", ".flac", ".ogg", ".opus", ".wma",
}
GLOSSARY_MAX_CHARS = 220
DEFAULT_INITIAL_PROMPT = "以下是课堂录音，请使用简体中文输出。"

_FIELDS = {
    "whisper_language": "language",
    "whisper_gpu": "gpu",
    "whisper_device": "device",
    "whisper_vad": "vad",
    "whisper_vad_threshold": "vad_threshold",
    "whisper_vad_min_speech_sec": "vad_min_speech_sec",
    "whisper_vad_min_silence_sec": "vad_min_silence_sec",
    "whisper_no_speech_threshold": "no_speech_threshold",
    "transcribe_workers": "workers",
    "transcribe_chunk_seconds": "chunk_seconds",
    "transcribe_timeout_sec": "transcribe_timeout",
    "frame_interval": "frame_interval",
    "scene_threshold": "scene_threshold",
    "ocr_crop": "ocr_crop",
    "ocr_min_confidence": "ocr_min_confidence",
    "dedupe_hamming": "dedupe_hamming",
    "dedupe_pixel_delta": "dedupe_pixel_delta",
    "glossary": "glossary",
    "initial_prompt": "initial_prompt",
}

_INT_FIELDS = {"device", "workers", "chunk_seconds", "transcribe_timeout", "dedupe_hamming"}
_FLOAT_FIELDS = {"vad_threshold", "vad_min_speech_sec", "vad_min_silence_sec",
                 "no_speech_threshold", "frame_interval", "scene_threshold",
                 "ocr_min_confidence", "dedupe_pixel_delta"}


def normalize_gpu(value: Any) -> str:
    text = str(value).strip().lower()
    if text in ("auto", ""):
        return "auto"
    if text in ("1", "true", "yes", "on", "gpu"):
        return "1"
    if text in ("0", "false", "no", "off", "cpu"):
        return "0"
    raise ValueError(f"whisper_gpu 只能是 auto / 1 / 0，收到 {value!r}")


def _coerce(name: str, value: Any) -> Any:
    if name in _INT_FIELDS:
        return int(value)
    if name in _FLOAT_FIELDS:
        return float(value)
    if name == "vad":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("1", "true", "yes", "on")
    return value if isinstance(value, str) else str(value)


@dataclass(frozen=True)
class ExtractParams:
    language: str
    gpu: str
    device: int
    vad: bool
    vad_threshold: float
    vad_min_speech_sec: float
    vad_min_silence_sec: float
    no_speech_threshold: float
    workers: int
    chunk_seconds: int
    transcribe_timeout: int
    frame_interval: float
    scene_threshold: float
    ocr_crop: str
    ocr_min_confidence: float
    dedupe_hamming: int
    dedupe_pixel_delta: float
    glossary: str
    initial_prompt: str

    def prompt(self) -> str:
        if self.language != "zh":
            return ""
        text = self.glossary.strip() or self.initial_prompt.strip() or DEFAULT_INITIAL_PROMPT
        return text[:GLOSSARY_MAX_CHARS]


def _validate(params: ExtractParams) -> None:
    if params.workers < 1:
        raise ValueError("transcribe_workers 必须为正整数")
    if params.chunk_seconds <= 0:
        raise ValueError("transcribe_chunk_seconds 必须为正整数")
    if params.transcribe_timeout <= 0:
        raise ValueError("transcribe_timeout_sec 必须为正数")
    if params.frame_interval <= 0:
        raise ValueError("frame_interval 必须为正数")
    if not 0.0 <= params.scene_threshold <= 1.0:
        raise ValueError("scene_threshold 必须位于 [0,1]")
    if not 0.0 <= params.ocr_min_confidence <= 1.0:
        raise ValueError("ocr_min_confidence 必须位于 [0,1]")
    if params.dedupe_hamming < 0 or params.dedupe_pixel_delta < 0:
        raise ValueError("dedupe 阈值不能为负数")
    if params.vad and not 0.0 < params.vad_threshold <= 1.0:
        raise ValueError("whisper_vad_threshold 必须位于 (0,1]")
    if params.vad and params.vad_min_speech_sec < 0.02:
        raise ValueError("whisper_vad_min_speech_sec 不得小于 0.02")
    if params.vad and params.vad_min_silence_sec < 0:
        raise ValueError("whisper_vad_min_silence_sec 不能为负")
    parts = str(params.ocr_crop).split(",")
    if len(parts) != 4:
        raise ValueError("ocr_crop 必须是 left,top,width,height 四个比例")
    left, top, width, height = (float(part.strip()) for part in parts)
    if any(not 0.0 <= item <= 1.0 for item in (left, top, width, height)):
        raise ValueError("ocr_crop 四个比例都必须位于 [0,1]")
    if width <= 0 or height <= 0 or left + width > 1 or top + height > 1:
        raise ValueError("ocr_crop 裁切区域必须位于画面内且宽高非零")


def from_config(cfg: Mapping[str, Any], meta: Mapping[str, Any] | None = None) -> ExtractParams:
    base = dict(get(cfg, "preprocess", {}) or {})
    overrides = (meta or {}).get("preprocess")
    if isinstance(overrides, Mapping):
        base.update({key: value for key, value in overrides.items() if key in base})
    kwargs: dict[str, Any] = {}
    for cfg_key, attr in _FIELDS.items():
        kwargs[attr] = _coerce(attr, base.get(cfg_key))
    kwargs["gpu"] = normalize_gpu(base.get("whisper_gpu", "auto"))
    params = ExtractParams(
        language=str(kwargs["language"] or "zh"),
        gpu=kwargs["gpu"],
        device=int(kwargs["device"]),
        vad=bool(kwargs["vad"]),
        vad_threshold=float(kwargs["vad_threshold"]),
        vad_min_speech_sec=float(kwargs["vad_min_speech_sec"]),
        vad_min_silence_sec=float(kwargs["vad_min_silence_sec"]),
        no_speech_threshold=float(kwargs["no_speech_threshold"]),
        workers=int(kwargs["workers"]),
        chunk_seconds=int(kwargs["chunk_seconds"]),
        transcribe_timeout=int(kwargs["transcribe_timeout"]),
        frame_interval=float(kwargs["frame_interval"]),
        scene_threshold=float(kwargs["scene_threshold"]),
        ocr_crop=str(kwargs["ocr_crop"]),
        ocr_min_confidence=float(kwargs["ocr_min_confidence"]),
        dedupe_hamming=int(kwargs["dedupe_hamming"]),
        dedupe_pixel_delta=float(kwargs["dedupe_pixel_delta"]),
        glossary=str(kwargs["glossary"] or ""),
        initial_prompt=str(kwargs["initial_prompt"] or ""),
    )
    _validate(params)
    return params
