# -*- coding: utf-8 -*-
"""通用配置加载：默认值 < 本机配置文件 < 环境变量。

配置文件只放路径与参数，不放任何凭据；API Key 一类敏感值
一律通过环境变量（通常由仓库外的 .env 注入）读取。
"""
from __future__ import annotations

import json
import os
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

DEFAULTS: dict[str, Any] = {
    "paths": {
        "ffmpeg": "",
        "ffprobe": "",
        "whisper_cli": "",
        "whisper_model": "",
        "whisper_vad_model": "",
        "poppler_bin": "",
        "xelatex": "",
    },
    "preprocess": {
        "work_root": "work",
        "keep_work": False,
        "whisper_language": "zh",
        "whisper_gpu": "auto",
        "whisper_device": -1,
        "whisper_vad": True,
        "whisper_vad_threshold": 0.5,
        "whisper_vad_min_speech_sec": 0.25,
        "whisper_vad_min_silence_sec": 0.5,
        "whisper_no_speech_threshold": 0.6,
        "transcribe_workers": 4,
        "transcribe_chunk_seconds": 1200,
        "transcribe_timeout_sec": 7200,
        "frame_interval": 90.0,
        "scene_threshold": 0.2,
        "ocr_crop": "0,0,1,1",
        "ocr_min_confidence": 0.25,
        "dedupe_hamming": 1,
        "dedupe_pixel_delta": 0.35,
        "glossary": "",
        "initial_prompt": "",
        "gpu_lease": "state/whisper_gpu.lease",
    },
    "agents": {
        "primary": {"name": "", "executable": "", "args": []},
        "backup": {"name": "", "executable": "", "args": []},
        "per_item_timeout": 10800,
        "run_budget": 19800,
        "api": {
            "enabled": False,
            "base_url": "",
            "model": "",
            "api_key_env": "LOCAL_STUDY_API_KEY",
            "timeout_sec": 3600,
        },
    },
    "archive": {
        "state_file": "state/processed.json",
        "quarantine_source": True,
        "quarantine_dir": "_archive",
    },
    "session": {
        "max_sessions_per_run": 4,
        "budget_minutes": 330,
        "lock_file": "state/session.lock",
        "state_file": "state/session_state.json",
    },
}

_ENV_MAP: dict[str, tuple[str, str]] = {
    "LOCAL_STUDY_FFMPEG": ("paths", "ffmpeg"),
    "LOCAL_STUDY_FFPROBE": ("paths", "ffprobe"),
    "LOCAL_STUDY_WHISPER_CLI": ("paths", "whisper_cli"),
    "LOCAL_STUDY_WHISPER_MODEL": ("paths", "whisper_model"),
    "LOCAL_STUDY_WHISPER_VAD": ("paths", "whisper_vad_model"),
    "LOCAL_STUDY_POPPLER_BIN": ("paths", "poppler_bin"),
    "LOCAL_STUDY_XELATEX": ("paths", "xelatex"),
    "LOCAL_STUDY_WORK_ROOT": ("preprocess", "work_root"),
    "LOCAL_STUDY_WHISPER_LANGUAGE": ("preprocess", "whisper_language"),
    "LOCAL_STUDY_WHISPER_GPU": ("preprocess", "whisper_gpu"),
    "LOCAL_STUDY_AGENT_PRIMARY": ("agents", "primary", "executable"),
    "LOCAL_STUDY_AGENT_PRIMARY_NAME": ("agents", "primary", "name"),
    "LOCAL_STUDY_AGENT_PRIMARY_ARGS": ("agents", "primary", "args"),
    "LOCAL_STUDY_AGENT_BACKUP": ("agents", "backup", "executable"),
    "LOCAL_STUDY_AGENT_BACKUP_NAME": ("agents", "backup", "name"),
    "LOCAL_STUDY_AGENT_BACKUP_ARGS": ("agents", "backup", "args"),
    "LOCAL_STUDY_AGENT_TIMEOUT": ("agents", "per_item_timeout"),
    "LOCAL_STUDY_AGENT_BUDGET": ("agents", "run_budget"),
    "LOCAL_STUDY_API_ENABLED": ("agents", "api", "enabled"),
    "LOCAL_STUDY_API_BASE_URL": ("agents", "api", "base_url"),
    "LOCAL_STUDY_API_MODEL": ("agents", "api", "model"),
    "LOCAL_STUDY_MAX_SESSIONS": ("session", "max_sessions_per_run"),
    "LOCAL_STUDY_BUDGET_MINUTES": ("session", "budget_minutes"),
    "LOCAL_STUDY_QUARANTINE_SOURCE": ("archive", "quarantine_source"),
}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def parse_dotenv_text(text: str) -> dict[str, str]:
    """解析 KEY=VALUE 形式的 .env 文本；忽略注释、非法键名与空键。"""
    values: dict[str, str] = {}
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            quote = value[0]
            value = value[1:-1]
            if quote == '"':
                value = value.replace("\\n", "\n").replace("\\t", "\t")
        values[key] = value
    return values


def load_dotenv(path: str | Path | None = None, *, override: bool = False) -> dict[str, str]:
    """加载 .env 到 os.environ；默认不覆盖已存在的环境变量。"""
    target = Path(path) if path else repo_root() / ".env"
    if not target.is_file():
        return {}
    loaded = parse_dotenv_text(target.read_text(encoding="utf-8-sig", errors="replace"))
    for key, value in loaded.items():
        if override or key not in os.environ:
            os.environ[key] = value
    return loaded


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(dict(base))
    for key, value in (override or {}).items():
        if isinstance(value, Mapping) and isinstance(result.get(key), Mapping):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def get(cfg: Mapping[str, Any], dotted: str, default: Any = None) -> Any:
    node: Any = cfg
    for part in dotted.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return default
        node = node[part]
    return node


def set_key(cfg: dict[str, Any], dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    node = cfg
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def _coerce(default: Any, raw: str) -> Any:
    if isinstance(default, bool):
        return str(raw).strip().lower() in ("1", "true", "yes", "on")
    if isinstance(default, int) and not isinstance(default, bool):
        return int(raw)
    if isinstance(default, float):
        return float(raw)
    if isinstance(default, list):
        data = json.loads(raw)
        if not isinstance(data, list):
            raise ValueError("需要 JSON 数组")
        return [str(item) for item in data]
    return str(raw)


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """加载配置：内置默认值 < 本机 JSON 配置 < 环境变量。"""
    root = repo_root()
    load_dotenv(os.environ.get("LOCAL_STUDY_ENV_FILE") or root / ".env")

    cfg = deepcopy(DEFAULTS)
    config_path: Path | None = None
    if path:
        config_path = Path(path).expanduser()
    elif os.environ.get("LOCAL_STUDY_CONFIG"):
        config_path = Path(os.environ["LOCAL_STUDY_CONFIG"]).expanduser()
    else:
        candidate = root / "config" / "config.local.json"
        config_path = candidate if candidate.is_file() else None

    if config_path:
        if not config_path.is_file():
            raise FileNotFoundError(f"配置文件不存在：{config_path}")
        data = json.loads(config_path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError(f"配置文件根节点必须是对象：{config_path}")
        cfg = deep_merge(cfg, data)

    for env_name, parts in _ENV_MAP.items():
        raw = os.environ.get(env_name)
        if raw is None or raw == "":
            continue
        default = get(cfg, ".".join(parts))
        try:
            set_key(cfg, ".".join(parts), _coerce(default, raw))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"环境变量 {env_name} 的值无法解析：{raw!r}（{exc}）") from exc
    return cfg


def resolve_path(value: str | Path | None, root: Path | None = None) -> Path | None:
    """把配置里的路径解析为绝对路径；相对路径以仓库根目录为基准。"""
    if value is None or str(value).strip() == "":
        return None
    p = Path(os.path.expandvars(str(value))).expanduser()
    if not p.is_absolute():
        p = (root or repo_root()) / p
    return p
