# -*- coding: utf-8 -*-
"""src/preprocess 单元测试：参数、SRT、合并、去重与纯音频编排。"""
from __future__ import annotations

import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

from src.common.config import DEFAULTS, deep_merge
from src.preprocess import PreprocessError, extract_session
from src.preprocess.extract import load_meta
from src.preprocess.frames import is_periodic_duplicate
from src.preprocess.params import from_config
from src.preprocess.transcribe import (
    _read_srt, _write_srt, merge_chunk_transcripts,
)

REPO = Path(__file__).resolve().parents[1]
DEMO = REPO / "examples" / "demo_session"


def _write_wav(path: Path, seconds: float = 1.0, rate: int = 16000) -> None:
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(b"\x00\x00" * int(rate * seconds))


def _cfg(work_root: Path) -> dict:
    return deep_merge(DEFAULTS, {"preprocess": {
        "work_root": str(work_root), "whisper_vad": False}})


def _fake_transcribe(src, out_dir, cfg, params, warnings):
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


class MetaTests(unittest.TestCase):
    def test_semester_is_optional_string(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp)
            self.assertEqual(load_meta(session), {})
            (session / "meta.json").write_text(json.dumps({
                "title": "示例", "semester": " 2026-2027-fall ",
            }, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(load_meta(session)["semester"], "2026-2027-fall")
            (session / "meta.json").write_text(json.dumps({
                "semester": 2026,
            }), encoding="utf-8")
            with self.assertRaises(PreprocessError):
                load_meta(session)


class ParamTests(unittest.TestCase):
    def test_defaults(self) -> None:
        params = from_config(DEFAULTS)
        self.assertEqual(params.language, "zh")
        self.assertEqual(params.gpu, "auto")
        self.assertEqual(params.chunk_seconds, 1200)
        self.assertEqual(params.prompt(), "以下是课堂录音，请使用简体中文输出。")

    def test_meta_override(self) -> None:
        params = from_config(DEFAULTS, {"preprocess": {
            "whisper_language": "en", "transcribe_workers": 2}})
        self.assertEqual(params.language, "en")
        self.assertEqual(params.workers, 2)
        self.assertEqual(params.prompt(), "")

    def test_invalid_threshold(self) -> None:
        with self.assertRaises(ValueError):
            from_config(DEFAULTS, {"preprocess": {"scene_threshold": 1.5}})


class SrtTests(unittest.TestCase):
    def test_roundtrip(self) -> None:
        segments = [
            {"start": 0.0, "end": 1.25, "text": "第一段"},
            {"start": 61.5, "end": 62.0, "text": "第二段"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.srt"
            _write_srt(segments, path)
            loaded = _read_srt(path)
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0]["text"], "第一段")
        self.assertAlmostEqual(loaded[1]["start"], 61.5, places=3)

    def test_merge_offsets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wavs = [root / "chunk_000.wav", root / "chunk_001.wav"]
            for path in wavs:
                _write_wav(path)
            results = {
                0: {"segments": [{"start": 0.5, "end": 1.0, "text": "甲"}]},
                1: {"segments": [{"start": 0.5, "end": 1.0, "text": "乙"}]},
            }
            merged, _, _ = merge_chunk_transcripts(wavs, results, 1200, source_start=10.0)
        self.assertEqual([item["text"] for item in merged], ["甲", "乙"])
        self.assertAlmostEqual(merged[0]["start"], 10.5, places=3)
        self.assertAlmostEqual(merged[1]["start"], 1210.5, places=3)
        self.assertEqual(merged[1]["id"], 2)


class DedupeTests(unittest.TestCase):
    def test_identical_frames_are_duplicates(self) -> None:
        bits = np.zeros(272, dtype=bool)
        pixels = np.zeros((36, 64), dtype=np.float32)
        anchors = [(bits.copy(), pixels.copy())]
        self.assertTrue(is_periodic_duplicate(bits, pixels, anchors, 1, 0.35))

    def test_changed_frame_is_kept(self) -> None:
        bits = np.zeros(272, dtype=bool)
        pixels = np.zeros((36, 64), dtype=np.float32)
        anchors = [(bits.copy(), pixels.copy())]
        changed = np.full((36, 64), 255.0, dtype=np.float32)
        self.assertFalse(is_periodic_duplicate(bits, changed, anchors, 1, 0.35))


class AudioOnlyExtractTests(unittest.TestCase):
    def test_audio_only_pipeline_and_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work_root = Path(tmp) / "work"
            cfg = _cfg(work_root)
            with mock.patch("src.preprocess.extract.transcribe_video",
                            side_effect=_fake_transcribe):
                report = extract_session(DEMO, cfg, work_root=work_root)
            self.assertTrue(report["ok"])
            self.assertEqual(report["mode"], "extract-only")
            self.assertEqual(report["stats"]["frame_count"], 0)
            self.assertEqual(report["stats"]["transcript_segments"], 1)
            self.assertEqual(len(report["input"]["sha256"]), 64)
            out_dir = work_root / "demo_session"
            self.assertEqual(report["output"]["directory"], str(out_dir))
            self.assertTrue((out_dir / "transcript.json").is_file())
            self.assertTrue((out_dir / "transcript.srt").is_file())
            self.assertFalse((out_dir / "frames").exists())
            self.assertIn("纯音频素材无板书帧",
                          (out_dir / "slides_ocr.md").read_text(encoding="utf-8"))
            payload = json.loads((out_dir / "transcript.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["segments"][0]["text"], "合成测试文本")

            with mock.patch("src.preprocess.extract.transcribe_video",
                            side_effect=AssertionError("缓存命中时不应重新转写")):
                cached = extract_session(DEMO, cfg, work_root=work_root)
            self.assertTrue(cached.get("cache_hit"))

    def test_video_forced_audio_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "video_session"
            session.mkdir()
            (session / "clip.mp4").write_bytes(b"not-a-real-video")
            cfg = _cfg(Path(tmp) / "work")
            with mock.patch("src.preprocess.extract.transcribe_video",
                            side_effect=_fake_transcribe):
                report = extract_session(session, cfg, work_root=Path(tmp) / "work",
                                         audio_only=True)
            self.assertTrue(report["ok"])
            self.assertEqual(report["stats"]["frame_count"], 0)

    def test_multiple_media_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "demo_session"
            session.mkdir()
            (session / "a.wav").write_bytes(b"")
            (session / "b.wav").write_bytes(b"")
            with self.assertRaises(PreprocessError):
                extract_session(session, _cfg(Path(tmp) / "work"))

    def test_invalid_session_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "bad name"
            session.mkdir()
            (session / "a.wav").write_bytes(b"")
            with self.assertRaises(PreprocessError):
                extract_session(session, _cfg(Path(tmp) / "work"))


if __name__ == "__main__":
    unittest.main()
