# -*- coding: utf-8 -*-
"""音轨分段转写：whisper.cpp（VAD、GPU 租约、指纹缓存）。"""
from __future__ import annotations

import concurrent.futures
import ctypes
import hashlib
import json
import os
import re
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from ..common.atomic import atomic_write_text
from ..common.config import get, repo_root, resolve_path
from ..common.locking import FileLock
from ..common.toolchain import locate_executable
from .errors import PreprocessError
from .media import ffprobe_json, locate_ffmpeg, run_cmd, wav_seconds
from .params import ExtractParams

ENGINE = "whisper.cpp"
BEAM_SIZE = 1
BEST_OF = 1
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_VULKAN_RE = re.compile(r"^\s*ggml_vulkan:\s*(\d+)\s*=\s*(.+?)\s*\|")


def _clock(seconds: float) -> str:
    milliseconds = max(0, int(round(float(seconds) * 1000)))
    hours, remainder = divmod(milliseconds, 3600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, _ = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _srt_clock(seconds: float) -> str:
    milliseconds = max(0, int(round(float(seconds) * 1000)))
    hours, remainder = divmod(milliseconds, 3600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, ms = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def _srt_seconds(value: str) -> float:
    match = re.fullmatch(r"(\d+):(\d+):(\d+)[,.](\d{1,3})", value.strip())
    if not match:
        raise PreprocessError(f"无法解析字幕时间戳：{value}")
    hours, minutes, seconds, ms = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(ms.ljust(3, "0")) / 1000


def _read_srt(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    segments: list[dict[str, Any]] = []
    for block in re.split(r"\r?\n\s*\r?\n", text.strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        start_raw, end_raw = (part.strip() for part in lines[1].split("-->", 1))
        spoken = " ".join(lines[2:]).strip()
        if spoken:
            segments.append({"start": _srt_seconds(start_raw),
                             "end": _srt_seconds(end_raw), "text": spoken})
    return segments


def _write_srt(segments: list[dict[str, Any]], path: Path) -> None:
    blocks = []
    for index, segment in enumerate(segments, 1):
        blocks.append(f"{index}\n{_srt_clock(segment['start'])} --> "
                      f"{_srt_clock(segment['end'])}\n{segment['text']}")
    atomic_write_text(path, "\n\n".join(blocks) + "\n")


def _simplify_chinese(text: str) -> str:
    if not text or os.name != "nt":
        return text
    simplified_chinese = 0x02000000
    convert = ctypes.windll.kernel32.LCMapStringEx
    size = convert("zh-CN", simplified_chinese, text, -1, None, 0, None, None, 0)
    if not size:
        raise PreprocessError("简体中文转换失败。")
    output = ctypes.create_unicode_buffer(size)
    if not convert("zh-CN", simplified_chinese, text, -1, output, size, None, None, 0):
        raise PreprocessError("简体中文转换失败。")
    return output.value


def find_whisper_cli(cfg: Mapping[str, Any]) -> Path:
    paths = get(cfg, "paths", {}) or {}
    configured = str(paths.get("whisper_cli") or "").strip()
    env_value = os.environ.get("LOCAL_STUDY_WHISPER_CLI", "")
    exe_name = "whisper-cli.exe" if os.name == "nt" else "whisper-cli"
    fallbacks = [
        Path.home() / "whisper.cpp" / "build" / "bin" / exe_name,
        Path.home() / "whisper.cpp" / "build" / "bin" / "Release" / exe_name,
    ]
    for candidate in (configured, env_value):
        if candidate:
            found = locate_executable(candidate)
            if found:
                return found
    for candidate in fallbacks:
        if candidate.is_file():
            return candidate.resolve()
    found = locate_executable("whisper-cli")
    if found:
        return found
    raise PreprocessError(
        "找不到 whisper-cli。请安装 whisper.cpp，或在配置 / LOCAL_STUDY_WHISPER_CLI 中指定路径。")


def find_whisper_model(cfg: Mapping[str, Any]) -> Path:
    paths = get(cfg, "paths", {}) or {}
    configured = str(paths.get("whisper_model") or "").strip()
    if not configured:
        raise PreprocessError("未配置 whisper 模型（paths.whisper_model / LOCAL_STUDY_WHISPER_MODEL）。")
    model = resolve_path(configured)
    if model is None or not model.is_file():
        raise PreprocessError(f"whisper 模型文件不存在：{model}")
    return model


def resolve_vad(cfg: Mapping[str, Any], params: ExtractParams,
                warnings: list[str]) -> dict[str, Any] | None:
    if not params.vad:
        return None
    paths = get(cfg, "paths", {}) or {}
    configured = str(paths.get("whisper_vad_model") or "").strip()
    path = resolve_path(configured) if configured else None
    if path is None or not path.is_file():
        warnings.append("Silero VAD 模型未配置或缺失，已关闭 VAD。")
        return None
    return {
        "path": str(path),
        "threshold": params.vad_threshold,
        "min_speech_sec": params.vad_min_speech_sec,
        "min_silence_sec": params.vad_min_silence_sec,
    }


def detect_whisper_gpu(exe: Path) -> dict[str, Any] | None:
    try:
        result = subprocess.run(
            [str(exe), "--help"], cwd=str(exe.parent), timeout=20,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, creationflags=_CREATE_NO_WINDOW)
    except Exception:  # noqa: BLE001
        return None
    text = (result.stdout + result.stderr).decode("utf-8", "replace")
    devices: list[tuple[int, str]] = []
    for line in text.splitlines():
        match = _VULKAN_RE.match(line)
        if match:
            devices.append((int(match.group(1)), match.group(2).strip()))
    if not devices:
        return None
    chosen = next(((idx, name) for idx, name in devices if "nvidia" in name.lower()),
                  devices[0])
    return {"name": chosen[1], "device": chosen[0], "backend": "vulkan"}


def resolve_workers(requested: int, chunk_count: int, gpu_active: bool,
                    cpu_count: int | None = None) -> tuple[int, int]:
    available = cpu_count or os.cpu_count() or 4
    workers = min(max(1, requested), max(1, chunk_count), available)
    if gpu_active:
        workers = 1
    threads = min(8, max(1, available // workers))
    return workers, threads


def transcribe_chunk(wav_path: Path, exe: Path, model: Path, params: ExtractParams,
                     vad: dict[str, Any] | None, threads: int,
                     gpu_device: int | None, prompt: str) -> dict[str, Any]:
    srt_path = wav_path.with_suffix(".srt")
    if srt_path.is_file():
        return {"segments": _read_srt(srt_path), "reused": True, "gpu": None}

    pending = wav_path.with_name(f"{wav_path.stem}.{uuid.uuid4().hex}.pending")
    pending_srt = Path(f"{pending}.srt")
    command = [str(exe), "--model", str(model), "--language", params.language,
               "--threads", str(threads), "--no-speech-thold", str(params.no_speech_threshold),
               "--beam-size", str(BEAM_SIZE), "--best-of", str(BEST_OF),
               "--output-srt", "--output-file", pending.name, "--file", wav_path.name]
    if gpu_device is not None:
        command += ["--device", str(gpu_device)]
    if params.language == "zh":
        command += ["--prompt", prompt, "--carry-initial-prompt"]
    if vad:
        command += ["--vad", "--vad-model", vad["path"],
                    "--vad-threshold", str(vad["threshold"]),
                    "--vad-min-speech-duration-ms", str(round(vad["min_speech_sec"] * 1000)),
                    "--vad-min-silence-duration-ms", str(round(vad["min_silence_sec"] * 1000))]
    use_gpu = gpu_device is not None
    try:
        for gpu in ((True, False) if use_gpu else (False,)):
            pending_srt.unlink(missing_ok=True)
            argv = command if gpu else [*command, "--no-gpu"]
            try:
                result = run_cmd(argv, cwd=wav_path.parent,
                                 timeout=params.transcribe_timeout, check=False)
            except PreprocessError:
                raise PreprocessError(
                    f"whisper-cli 无法执行或转录超时（{params.transcribe_timeout}s）。") from None
            if result.returncode or not pending_srt.is_file():
                continue
            diagnostic = result.stderr or b""
            if vad and (b"VAD is enabled" not in diagnostic or
                        re.search(rb"(?im)^.*(?:failed|error).*vad", diagnostic)):
                continue
            segments = _read_srt(pending_srt)
            if params.language == "zh":
                for item in segments:
                    item["text"] = _simplify_chinese(item["text"])
            _write_srt(segments, pending_srt)
            pending_srt.replace(srt_path)
            used_gpu = gpu and b"whisper_backend_init_gpu: using " in diagnostic
            return {"segments": segments, "reused": False, "gpu": used_gpu}
        raise PreprocessError(f"whisper-cli 转录失败（{wav_path.stem}）；请检查程序、模型与 VAD。")
    finally:
        pending_srt.unlink(missing_ok=True)


def fingerprint(src: Path, model: Path, exe: Path, params: ExtractParams,
                vad: dict[str, Any] | None) -> str:
    def file_identity(path: Path) -> tuple[str, int, int]:
        stat = path.stat()
        return str(path), stat.st_size, stat.st_mtime_ns

    vad_identity = {**vad, "path": file_identity(Path(vad["path"]))} if vad else None
    runtime_libs = []
    for pattern in ("*.dll", "*.so", "*.dylib"):
        for path in sorted(exe.parent.glob(pattern)):
            if path.name.startswith(("ggml", "whisper", "cublas", "cudart")):
                runtime_libs.append(file_identity(path))
    identity = {
        "engine": ENGINE,
        "source": file_identity(src),
        "model": file_identity(model),
        "binary": file_identity(exe),
        "runtime_libraries": runtime_libs,
        "language": params.language,
        "initial_prompt": params.prompt(),
        "glossary_chars": len(params.glossary.strip()),
        "carry_initial_prompt": params.language == "zh",
        "text_normalization": ("windows-nls-simplified"
                               if params.language == "zh" and os.name == "nt" else ""),
        "no_speech_threshold": params.no_speech_threshold,
        "beam_size": BEAM_SIZE,
        "best_of": BEST_OF,
        "vad": vad_identity,
        "chunk_seconds": params.chunk_seconds,
        "whisper_gpu": params.gpu != "0",
        "whisper_device": params.device,
        "offset_strategy": "source_segment_boundaries_v1",
    }
    return hashlib.sha256(
        json.dumps(identity, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def merge_chunk_transcripts(chunks: list[Path], results: dict[int, dict[str, Any]],
                            chunk_seconds: int, source_start: float = 0.0
                            ) -> tuple[list[dict[str, Any]], float, float]:
    merged: list[dict[str, Any]] = []
    pcm_total = 0.0
    for index, wav in enumerate(chunks):
        offset = source_start + index * chunk_seconds
        for segment in results[index]["segments"]:
            start = offset + float(segment["start"])
            end = offset + float(segment["end"])
            merged.append({"id": len(merged) + 1,
                           "start": round(start, 3), "end": round(end, 3),
                           "start_time": _clock(start), "end_time": _clock(end),
                           "text": segment["text"]})
        pcm_total += wav_seconds(wav)
    timeline_end = source_start + (len(chunks) - 1) * chunk_seconds + wav_seconds(chunks[-1])
    return merged, pcm_total, timeline_end


def transcribe_video(src: Path, out_dir: Path, cfg: Mapping[str, Any],
                     params: ExtractParams, warnings: list[str]
                     ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    workdir = out_dir / "_transcribe_work"
    workdir.mkdir(parents=True, exist_ok=True)
    model = find_whisper_model(cfg)
    exe = find_whisper_cli(cfg)
    vad = resolve_vad(cfg, params, warnings)
    digest = fingerprint(src, model, exe, params, vad)
    prompt = params.prompt()

    final_transcript = out_dir / "transcript.json"
    try:
        final_payload = json.loads(final_transcript.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        final_payload = {}
    final_metadata = final_payload.get("transcription", {})
    if (final_payload.get("source_video") == str(src) and
            final_metadata.get("fingerprint") == digest and
            final_payload.get("segments")):
        metadata = dict(final_metadata)
        metadata["reused_final_transcript"] = True
        return final_payload["segments"], metadata

    manifest_path = workdir / "transcription_manifest.json"
    try:
        previous_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        previous_manifest = {}
    if previous_manifest.get("fingerprint") != digest:
        for stale in workdir.glob("chunk_*.srt"):
            stale.unlink()
    atomic_write_text(manifest_path, json.dumps({
        "fingerprint": digest, "source_video": str(src), "model": str(model),
        "language": params.language, "chunk_seconds": params.chunk_seconds,
    }, ensure_ascii=False, indent=2))

    media_info = ffprobe_json(src, cfg)
    audio_info = next((stream for stream in media_info.get("streams", [])
                       if stream.get("codec_type") == "audio"), None)
    if audio_info is None:
        raise PreprocessError("输入媒体没有可转录的音轨。")
    source_start = float(audio_info.get("start_time") or 0.0)
    source_duration = float(audio_info.get("duration") or 0.0)

    for old in workdir.glob("chunk_*.wav"):
        old.unlink()
    ffmpeg = locate_ffmpeg(cfg, "ffmpeg")
    run_cmd([str(ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
             "-i", str(src), "-map", "0:a:0", "-vn", "-sn", "-dn",
             "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
             "-f", "segment", "-segment_time", str(params.chunk_seconds),
             "-reset_timestamps", "1", str(workdir / "chunk_%03d.wav")], timeout=1800)
    chunks = sorted(workdir.glob("chunk_*.wav"))
    if not chunks:
        raise PreprocessError("输入媒体没有可转录的音轨。")

    gpu = detect_whisper_gpu(exe) if params.gpu != "0" else None
    if gpu and params.device >= 0:
        gpu = {**gpu, "device": params.device}
    pending_inference = [wav for wav in chunks if not wav.with_suffix(".srt").is_file()]
    lease = None
    gpu_active = bool(gpu)
    if gpu and pending_inference:
        lease_path = resolve_path(get(cfg, "preprocess.gpu_lease", "state/whisper_gpu.lease"))
        if lease_path is None:
            lease_path = repo_root() / "state" / "whisper_gpu.lease"
        lease = FileLock(lease_path, tag="whisper-gpu", timeout=0.0)
        if lease.acquire():
            warnings.append(f"GPU 推理：{gpu['name']}（设备 {gpu['device']}），单卡独占。")
        else:
            warnings.append("GPU 已被其他提取进程占用，本路回退 CPU。")
            gpu_active = False
    elif gpu:
        warnings.append("全部分段已有字幕缓存，跳过模型加载。")

    workers, threads = resolve_workers(params.workers, len(chunks), gpu_active)
    if gpu_active and params.workers > 1:
        warnings.append(f"GPU 模式强制 worker=1（请求 {params.workers}）。")
    results: dict[int, dict[str, Any]] = {}
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(transcribe_chunk, wav, exe, model, params, vad,
                                threads, gpu["device"] if gpu_active else None,
                                prompt): index
                for index, wav in enumerate(chunks)
            }
            for future in concurrent.futures.as_completed(futures):
                results[futures[future]] = future.result()
    finally:
        if lease is not None:
            lease.release()

    reused = sum(int(result["reused"]) for result in results.values())
    gpu_states = [results[index]["gpu"] for index in range(len(chunks))]
    merged, pcm_total, timeline_end = merge_chunk_transcripts(
        chunks, results, params.chunk_seconds, source_start)
    metadata = {
        "engine": ENGINE, "model": str(model), "language": params.language,
        "fingerprint": digest, "initial_prompt": prompt,
        "glossary_chars": len(params.glossary.strip()),
        "chunk_seconds": params.chunk_seconds, "chunks": len(chunks),
        "workers": workers, "threads_per_worker": threads,
        "gpu_available": bool(gpu), "gpu_active": gpu_active,
        "gpu_name": gpu["name"] if gpu else "", "gpu_device": gpu["device"] if gpu else None,
        "vad": vad, "queue_seconds": 0, "reused_chunks": reused, "gpu_states": gpu_states,
        "offset_strategy": "source_start_plus_index_times_chunk_seconds",
        "source_start_sec": round(source_start, 6),
        "source_audio_duration_sec": round(source_duration, 6),
        "decoded_pcm_duration_sec": round(pcm_total, 6),
        "duration_covered_sec": round(timeline_end, 6),
    }
    return merged, metadata


def write_transcript(src: Path, out_dir: Path, segments: list[dict[str, Any]],
                     metadata: dict[str, Any]) -> None:
    payload = {
        "schema_version": "1.0",
        "source_video": str(src),
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "transcription": metadata,
        "segments": segments,
    }
    atomic_write_text(out_dir / "transcript.json",
                      json.dumps(payload, ensure_ascii=False, indent=2))
    _write_srt(segments, out_dir / "transcript.srt")

    lines = [
        "# 媒体自动转录稿", "",
        f"- **源文件**：`{src.name}`",
        f"- **转录引擎**：{metadata['engine']}（`{Path(metadata['model']).name}`）",
        f"- **分段策略**：{metadata['chunks']} 段，{metadata['workers']} 路并行",
        "", "> 自动语音识别可能误写教师用语、数学符号与专有名词；精编时必须结合板书 / PPT 关键帧核对。",
    ]
    current_window = -1
    for segment in segments:
        window = int(segment["start"] // 600)
        if window != current_window:
            current_window = window
            lines += ["", f"## {_clock(window * 600)} – {_clock((window + 1) * 600)}", ""]
        lines.append(f"- **{segment['start_time']} → {segment['end_time']}**　{segment['text']}")
    atomic_write_text(out_dir / "transcript.md", "\n".join(lines) + "\n")
