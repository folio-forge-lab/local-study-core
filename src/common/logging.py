# -*- coding: utf-8 -*-
"""结构化日志：JSONL 落盘 + 敏感字段脱敏。"""
from __future__ import annotations

import json
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

REDACT_KEY_PARTS = (
    "token", "secret", "password", "passwd", "api_key", "apikey",
    "cookie", "authorization", "credential",
)


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            out[key] = "***" if any(part in lowered for part in REDACT_KEY_PARTS) else _redact(item)
        return out
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    return value


class JsonlLogger:
    def __init__(self, path: str | Path, session_id: str = "", echo: bool = False) -> None:
        self.path = Path(path)
        self.session_id = session_id
        self.echo = echo
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, level: str, event: str, **fields: Any) -> dict[str, Any]:
        record = {
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
            "level": level.upper(),
            "event": event,
            "session_id": self.session_id,
            "fields": _redact(fields),
        }
        line = json.dumps(record, ensure_ascii=False, sort_keys=True)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")
        if self.echo:
            print(f"[{record['level']}] {event} {record['fields']}", file=sys.stderr)
        return record

    def info(self, event: str, **fields: Any) -> dict[str, Any]:
        return self.log("info", event, **fields)

    def warning(self, event: str, **fields: Any) -> dict[str, Any]:
        return self.log("warning", event, **fields)

    def error(self, event: str, **fields: Any) -> dict[str, Any]:
        return self.log("error", event, **fields)


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass
