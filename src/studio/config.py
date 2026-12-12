# -*- coding: utf-8 -*-
"""Note Studio 的路径与设置。

所有运行期文件都落在仓库内的 ``inbox/ work/ output/ state/``，这些目录
已被 ``.gitignore`` 忽略；设置文件只保存本机工作台地址与可选 Token。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from ..common.atomic import atomic_write_json

DEFAULT_SETTINGS: dict[str, Any] = {
    "workbench_url": "http://localhost:8766",
    "workbench_web": "http://localhost:8765",
    "workbench_token": "",
    "last_course_slug": "",
    "last_course_name": "",
}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


@dataclass
class StudioPaths:
    root: Path
    inbox: Path
    output: Path
    work: Path
    state: Path

    @classmethod
    def from_root(cls, root: str | Path | None = None) -> "StudioPaths":
        base = Path(root).expanduser().resolve() if root else repo_root()
        return cls(root=base, inbox=base / "inbox", output=base / "output",
                   work=base / "work", state=base / "state")

    def ensure(self) -> "StudioPaths":
        for path in (self.inbox, self.output, self.work, self.state):
            path.mkdir(parents=True, exist_ok=True)
        (self.state / "studio" / "jobs").mkdir(parents=True, exist_ok=True)
        return self

    def job_state_dir(self) -> Path:
        return self.state / "studio" / "jobs"


def settings_path(paths: StudioPaths) -> Path:
    return paths.state / "studio_config.json"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def load_settings(paths: StudioPaths) -> dict[str, Any]:
    settings = dict(DEFAULT_SETTINGS)
    payload = _read_json(settings_path(paths))
    for key in DEFAULT_SETTINGS:
        value = payload.get(key)
        if isinstance(value, str):
            settings[key] = value.strip()
    return settings


def save_settings(paths: StudioPaths, updates: Mapping[str, Any]) -> dict[str, Any]:
    settings = load_settings(paths)
    for key in DEFAULT_SETTINGS:
        if key not in updates:
            continue
        value = updates.get(key)
        if isinstance(value, bool):
            continue
        if value is not None and isinstance(value, (str, int, float)):
            settings[key] = str(value).strip()
    paths.state.mkdir(parents=True, exist_ok=True)
    atomic_write_json(settings_path(paths), settings)
    return settings


def public_settings(paths: StudioPaths) -> dict[str, Any]:
    """返回给前端的安全视图：不直接回显 Token 明文。"""
    settings = load_settings(paths)
    return {
        **{key: value for key, value in settings.items()
           if key != "workbench_token"},
        "has_workbench_token": bool(settings.get("workbench_token")),
    }
