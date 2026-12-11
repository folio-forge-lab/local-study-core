# -*- coding: utf-8 -*-
"""阶段 3 编排：渲染提示词 → Agent / API → 命名与结构校验。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping

from ..agent.routes import AgentRouter
from ..common.atomic import atomic_write_text
from ..common.config import get, load_config, repo_root, resolve_path
from ..tasks import ensure_tasks_block, load_tasks
from .naming import sanitize
from .prompt_builder import PromptError, build_prompt
from .validate import validate_delivery


class SynthesizeError(RuntimeError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def synthesize_session(session_dir: str | Path, cfg: Mapping[str, Any] | None = None, *,
                       work_root: str | Path | None = None,
                       output_root: str | Path | None = None,
                       executor: Callable[[str, Mapping[str, Any]], dict[str, Any]] | None = None,
                       router: AgentRouter | None = None,
                       timeout: float | None = None) -> dict[str, Any]:
    cfg = dict(cfg or load_config())
    session = Path(session_dir).expanduser().resolve()
    if not session.is_dir():
        raise SynthesizeError(f"会话目录不存在：{session}")
    work_base = resolve_path(work_root) if work_root else \
        resolve_path(get(cfg, "preprocess.work_root", "work"))
    output_base = resolve_path(output_root) if output_root else resolve_path("output")
    work = work_base / session.name
    meta = _read_json(session / "meta.json")
    prefix = sanitize(meta.get("notes_prefix") or "notes", max_len=16) or "notes"
    output = output_base / prefix / session.name
    output.mkdir(parents=True, exist_ok=True)
    if not (work / "context_bundle.md").is_file():
        raise SynthesizeError("缺少 context_bundle.md（请先完成阶段 2.5）。")

    router = router or (None if executor else AgentRouter(cfg))
    mode = "cli" if executor else (router.plan() if router else "none")
    if mode == "none":
        raise SynthesizeError("没有可用的 CLI Agent，也未启用 API 兜底。")

    try:
        prompt_data = build_prompt(session, work, output, cfg, meta=meta, mode=mode)
    except PromptError as exc:
        raise SynthesizeError(str(exc)) from exc
    prompt = prompt_data["prompt"]
    stem = prompt_data["stem_info"]["stem"]
    atomic_write_text(work / "prompt.txt", prompt + "\n")

    started = datetime.now()
    if executor is not None:
        result = executor(prompt, cfg)
    else:
        result = router.run(prompt, cwd=repo_root(), timeout=timeout)
    receipt = {key: result.get(key) for key in
               ("ok", "reason", "backend", "rc", "elapsed", "attempts",
                "primary_circuit", "fallback_used", "detail")}
    _write_json(work / "agent_receipt.json", receipt)

    md_path = output / f"{stem}.md"
    tex_path = output / f"{stem}.tex"
    check: dict[str, Any] = {
        "schema_version": "1",
        "session_id": session.name,
        "stem": stem,
        "mode": mode,
        "backend": result.get("backend", ""),
        "started_at": started.astimezone().isoformat(timespec="seconds"),
    }
    if not result.get("ok"):
        check.update({"ok": False, "reason": result.get("reason") or "agent_failed"})
        _write_json(work / "synthesize_check.json", check)
        return {**check, "markdown_path": str(md_path), "tex_path": str(tex_path),
                "checks": {}, "warnings": []}

    if result.get("backend") == "api":
        if not md_path.is_file() and isinstance(result.get("markdown"), str):
            atomic_write_text(md_path, result["markdown"])
        if not tex_path.is_file() and isinstance(result.get("tex"), str):
            atomic_write_text(tex_path, result["tex"])

    appended_tasks = False
    tasks_sidecar = any((work / name).is_file() for name in
                        ("tasks.json", "lecture_tasks.json", "tasks.md", "lecture_tasks.md"))
    if tasks_sidecar and md_path.is_file():
        appended_tasks = ensure_tasks_block(md_path, load_tasks(work))

    validation = validate_delivery(md_path, tex_path, output_dir=output,
                                   tasks_expected=tasks_sidecar)
    check.update({
        "ok": validation["ok"],
        "markdown_path": str(md_path),
        "tex_path": str(tex_path),
        "checks": validation["checks"],
        "warnings": validation["warnings"],
        "tasks_block_appended": appended_tasks,
    })
    _write_json(work / "synthesize_check.json", check)
    return check
