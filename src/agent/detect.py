# -*- coding: utf-8 -*-
"""Agent 槽位与 API 兜底的配置解析（只读）。"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping

from ..common.config import get, repo_root
from ..common.toolchain import locate_executable


@dataclass
class Slot:
    key: str
    name: str = ""
    executable: str = ""
    path: str = ""
    args: list[str] = field(default_factory=list)
    configured: bool = False
    ready: bool = False
    reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def resolve_slot(cfg: Mapping[str, Any], key: str, root: Path | None = None) -> Slot:
    data = get(cfg, f"agents.{key}", {}) or {}
    name = str(data.get("name") or "").strip()
    executable = str(data.get("executable") or "").strip()
    args = data.get("args") or []
    if not isinstance(args, list):
        args = [str(args)]
    args = [str(item) for item in args]
    target = executable or name
    path = locate_executable(target, root or repo_root()) if target else None
    if not target:
        reason = "not_configured"
    elif path is None:
        reason = "not_found"
    elif not args:
        reason = "args_missing"
    else:
        reason = ""
    display_name = name or (Path(target).name if target else "")
    return Slot(key=key, name=display_name,
                executable=executable, path=str(path or ""), args=args,
                configured=bool(target), ready=bool(path and args), reason=reason)


def api_config(cfg: Mapping[str, Any]) -> dict[str, Any]:
    api = get(cfg, "agents.api", {}) or {}
    enabled = bool(api.get("enabled"))
    base_url = str(api.get("base_url") or "").strip().rstrip("/")
    model = str(api.get("model") or "").strip()
    key_env = str(api.get("api_key_env") or "LOCAL_STUDY_API_KEY").strip()
    key_present = bool(os.environ.get(key_env, "").strip())
    timeout = float(api.get("timeout_sec") or 3600)
    missing = []
    if not base_url:
        missing.append("base_url")
    if not model:
        missing.append("model")
    if not key_present:
        missing.append(key_env)
    return {
        "enabled": enabled,
        "ready": enabled and not missing,
        "base_url": base_url,
        "model": model,
        "api_key_env": key_env,
        "api_key_present": key_present,
        "timeout_sec": timeout,
        "missing": missing,
    }


def plan(cfg: Mapping[str, Any], root: Path | None = None) -> str:
    primary = resolve_slot(cfg, "primary", root)
    backup = resolve_slot(cfg, "backup", root)
    if primary.ready or backup.ready:
        return "cli"
    if api_config(cfg)["ready"]:
        return "api"
    return "none"


def describe(cfg: Mapping[str, Any], root: Path | None = None) -> dict[str, Any]:
    return {
        "plan": plan(cfg, root),
        "primary": resolve_slot(cfg, "primary", root).as_dict(),
        "backup": resolve_slot(cfg, "backup", root).as_dict(),
        "api": api_config(cfg),
    }
