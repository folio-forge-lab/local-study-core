# -*- coding: utf-8 -*-
"""批量扫描 inbox/：会话级异常隔离、数量上限与墙钟预算。"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping

from ..archive import state as archive_state
from ..common.atomic import atomic_write_text
from ..common.config import get, load_config, repo_root, resolve_path
from ..common.hashing import sha256_file
from ..common.locking import FileLock
from ..export.compendium import build_compendium as generate_compendium
from ..preprocess.errors import PreprocessError
from ..preprocess.extract import SESSION_ID_RE, load_meta
from ..preprocess.extract import discover_media
from .pipeline import run_session


def _scan(inbox: Path, cfg: Mapping[str, Any], force: bool
          ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    pending: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    state_file = archive_state.state_path(cfg)
    for entry in sorted(inbox.iterdir()):
        if not entry.is_dir() or entry.name.startswith(".") or entry.name == "_archive":
            continue
        if not SESSION_ID_RE.fullmatch(entry.name):
            blocked.append({"session_id": entry.name, "reason": "session_id_invalid"})
            continue
        try:
            meta = load_meta(entry)
            warnings: list[str] = []
            media = discover_media(entry, warnings)
        except (PreprocessError, OSError) as exc:
            if "no_media_file" in str(exc) and \
                    archive_state.has_archived_session(entry.name, state_file):
                skipped.append({"session_id": entry.name, "reason": "already_archived"})
            else:
                blocked.append({"session_id": entry.name, "reason": str(exc)[:200]})
            continue
        digest = sha256_file(media)
        if not force and archive_state.is_processed(digest, entry.name, state_file):
            skipped.append({"session_id": entry.name, "reason": "already_archived"})
            continue
        pending.append({"session": entry, "media": media, "sha256": digest,
                        "meta": meta, "warnings": warnings,
                        "date": str(meta.get("lecture_date") or "")})
    return pending, blocked, skipped


def batch_sessions(cfg: Mapping[str, Any] | None = None, *,
                   inbox_root: str | Path | None = None,
                   work_root: str | Path | None = None,
                   output_root: str | Path | None = None,
                   max_sessions: int | None = None,
                   budget_minutes: int | None = None,
                   oldest_first: bool = False, force: bool = False,
                   executor: Callable[[str, Mapping[str, Any]], dict[str, Any]] | None = None,
                   router=None, compiler: Callable[..., dict[str, Any]] | None = None,
                   quarantine: bool | None = None,
                   build_compendium: bool = False) -> dict[str, Any]:
    cfg = dict(cfg or load_config())
    started = time.monotonic()
    inbox = Path(inbox_root).expanduser().resolve() if inbox_root else repo_root() / "inbox"
    if not inbox.is_dir():
        raise FileNotFoundError(f"inbox 目录不存在：{inbox}")
    lock = FileLock(resolve_path(get(cfg, "session.lock_file", "state/session.lock")),
                    tag="session-batch", timeout=0.0)
    if not lock.acquire():
        return {"ok": True, "locked": True, "reason": "session_lock_busy",
                "results": [], "pending": [], "blocked": [], "skipped": [],
                "deferred": [], "elapsed_sec": 0.0}

    try:
        pending, blocked, skipped = _scan(inbox, cfg, force)
        pending.sort(key=lambda item: (item["date"], item["session"].name),
                     reverse=not oldest_first)
        limit = int(max_sessions if max_sessions is not None
                    else get(cfg, "session.max_sessions_per_run", 4))
        limit = max(0, limit)
        budget = float(budget_minutes if budget_minutes is not None
                       else get(cfg, "session.budget_minutes", 330)) * 60
        selected = pending[:limit]
        deferred = [item["session"].name for item in pending[limit:]]
        results: list[dict[str, Any]] = []
        for index, item in enumerate(selected):
            if index > 0 and time.monotonic() - started >= budget:
                deferred.extend(entry["session"].name for entry in selected[index:])
                selected = selected[:index]
                break
            remaining = max(1.0, budget - (time.monotonic() - started))
            timeout = min(float(get(cfg, "agents.per_item_timeout", 10800)), remaining)
            try:
                result = run_session(
                    item["session"], cfg, work_root=work_root, output_root=output_root,
                    executor=executor, router=router, compiler=compiler,
                    force=force, quarantine=quarantine, lock=False, timeout=timeout)
            except Exception as exc:  # noqa: BLE001  单会话异常不得中断整批
                result = {"ok": False, "session_id": item["session"].name,
                          "reason": f"{type(exc).__name__}: {exc}"[:400]}
            results.append(result)

        compendiums: list[dict[str, Any]] = []
        if build_compendium:
            comp_root = resolve_path(output_root) if output_root else resolve_path("output")
            prefixes = sorted({str(item.get("prefix")) for item in results
                               if item.get("ok") and item.get("prefix")})
            for prefix in prefixes:
                try:
                    compendiums.append(generate_compendium(prefix, comp_root, cfg=cfg))
                except Exception as exc:  # noqa: BLE001
                    compendiums.append({"ok": False, "prefix": prefix,
                                        "reason": f"{type(exc).__name__}: {exc}"[:300]})

        summary = {
            "ok": True, "locked": False,
            "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "elapsed_sec": round(time.monotonic() - started, 2),
            "selected": [item["session"].name for item in selected],
            "deferred": deferred,
            "blocked": blocked,
            "skipped": skipped,
            "results": results,
            "compendiums": compendiums,
        }
        state_file = resolve_path(get(cfg, "session.state_file",
                                      "state/session_state.json"))
        atomic_write_text(state_file,
                          json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
        return summary
    finally:
        lock.release()
