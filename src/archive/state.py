# -*- coding: utf-8 -*-
"""已处理清单：内容指纹 + session_id 幂等。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from ..common.atomic import atomic_write_text
from ..common.config import get, load_config, repo_root, resolve_path


def state_path(cfg: Mapping[str, Any] | None = None) -> Path:
    cfg = cfg or load_config()
    return resolve_path(get(cfg, "archive.state_file", "state/processed.json"))


def load_state(path: str | Path | None = None) -> dict[str, Any]:
    target = Path(path) if path else state_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    records = data.get("records")
    return {"schema_version": str(data.get("schema_version") or "1"),
            "records": [item for item in (records or []) if isinstance(item, dict)]}


def write_state(state: Mapping[str, Any], path: str | Path | None = None) -> None:
    target = Path(path) if path else state_path()
    atomic_write_text(target, json.dumps(state, ensure_ascii=False, indent=2) + "\n")


def manifest_path_for(record: Mapping[str, Any]) -> Path | None:
    raw = str(record.get("manifest") or "")
    if not raw:
        return None
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = repo_root() / candidate
    return candidate if candidate.is_file() else None


def has_archived_session(session_id: str, path: str | Path | None = None) -> bool:
    target = Path(path) if path else state_path()
    state = load_state(target)
    for record in state["records"]:
        if record.get("status") == "archived" and \
                str(record.get("session_id") or "") == session_id and \
                manifest_path_for(record) is not None:
            return True
    return False


def is_processed(source_sha256: str, session_id: str,
                 path: str | Path | None = None) -> bool:
    target = Path(path) if path else state_path()
    state = load_state(target)
    for record in state["records"]:
        if (record.get("status") == "archived" and
                str(record.get("session_id") or "") == session_id and
                str(record.get("source_sha256") or "").lower() ==
                str(source_sha256 or "").lower()):
            if manifest_path_for(record) is not None:
                return True
    return False


def append_record(record: Mapping[str, Any], path: str | Path | None = None) -> None:
    target = Path(path) if path else state_path()
    state = load_state(target)
    key = (str(record.get("session_id") or ""), str(record.get("source_sha256") or ""))
    state["records"] = [item for item in state["records"]
                        if (str(item.get("session_id") or ""),
                            str(item.get("source_sha256") or "")) != key]
    state["records"].append(dict(record))
    write_state(state, target)
