# -*- coding: utf-8 -*-
"""外部命令与媒体探测的薄封装。"""
from __future__ import annotations

import json
import os
import subprocess
import wave
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..common.config import get
from ..common.toolchain import locate_executable
from .errors import PreprocessError

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run_cmd(cmd: Sequence[str], *, cwd: Path | None = None, timeout: int = 900,
            check: bool = True) -> subprocess.CompletedProcess:
    argv = [str(item) for item in cmd]
    try:
        cp = subprocess.run(
            argv, cwd=str(cwd) if cwd else None, timeout=timeout,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, creationflags=_CREATE_NO_WINDOW)
    except FileNotFoundError as exc:
        raise PreprocessError(f"命令不存在：{argv[0]}（{exc}）") from exc
    except subprocess.TimeoutExpired as exc:
        raise PreprocessError(f"命令超时（{timeout}s）：{' '.join(argv[:4])}…") from exc
    if check and cp.returncode != 0:
        err = (cp.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        tail = " | ".join(err[-4:]) if err else "(无 stderr)"
        raise PreprocessError(
            f"命令失败（{cp.returncode}）：{' '.join(argv[:6])}…\n  {tail}")
    return cp


def _winget_ffmpeg(kind: str) -> list[str]:
    base = os.environ.get("LOCALAPPDATA")
    if os.name != "nt" or not base:
        return []
    root = Path(base) / "Microsoft" / "WinGet" / "Packages"
    if not root.is_dir():
        return []
    return [str(path) for path in root.glob(f"Gyan.FFmpeg*/**/bin/{kind}.exe")]


def locate_ffmpeg(cfg: Mapping[str, Any], kind: str) -> Path:
    if kind not in ("ffmpeg", "ffprobe"):
        raise ValueError(f"未知的 FFmpeg 工具：{kind}")
    paths = get(cfg, "paths", {}) or {}
    env_name = "LOCAL_STUDY_FFMPEG" if kind == "ffmpeg" else "LOCAL_STUDY_FFPROBE"
    candidates: list[str] = []
    configured = str(paths.get(kind) or "").strip()
    if configured:
        candidates.append(configured)
    if os.environ.get(env_name):
        candidates.append(os.environ[env_name])
    candidates.extend(_winget_ffmpeg(kind))
    for item in candidates:
        found = locate_executable(item)
        if found:
            return found
    found = locate_executable(kind)
    if found:
        return found
    raise PreprocessError(
        f"找不到 {kind}。请安装 FFmpeg，或在配置 / {env_name} 中指定可执行文件路径。")


def ffprobe_json(path: Path, cfg: Mapping[str, Any]) -> dict[str, Any]:
    exe = locate_ffmpeg(cfg, "ffprobe")
    cp = run_cmd([str(exe), "-v", "error", "-print_format", "json",
                  "-show_format", "-show_streams", str(path)])
    try:
        return json.loads((cp.stdout or b"").decode("utf-8", "replace") or "{}")
    except json.JSONDecodeError as exc:
        raise PreprocessError(f"ffprobe 输出不是合法 JSON：{path}") from exc


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as stream:
        rate = stream.getframerate()
        return stream.getnframes() / float(rate) if rate else 0.0
