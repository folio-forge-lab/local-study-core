# -*- coding: utf-8 -*-
"""主备路由与熔断：quota 才整轮切换，清理失败禁止切换。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Mapping

from ..common.config import get, repo_root
from .api import run_api
from .detect import Slot, api_config, describe, resolve_slot
from .headless import run_slot

NO_FALLBACK_REASONS = {
    "timeout_cleanup_failed", "budget_exhausted", "not_logged_in", "auth_failed",
}


class AgentRouter:
    """一次运行持有一个熔断状态；跨会话复用同一个 Router 可保留整轮熔断。"""

    def __init__(self, cfg: Mapping[str, Any], *, root: Path | None = None,
                 runner: Callable[..., dict[str, Any]] | None = None,
                 api_runner: Callable[..., dict[str, Any]] | None = None) -> None:
        self.cfg = dict(cfg)
        self.root = Path(root or repo_root())
        self.primary = resolve_slot(self.cfg, "primary", self.root)
        self.backup = resolve_slot(self.cfg, "backup", self.root)
        self.api = api_config(self.cfg)
        self.primary_circuit = False
        self._runner = runner
        self._api_runner = api_runner or run_api

    def plan(self) -> str:
        if self.primary.ready or self.backup.ready:
            return "cli"
        if self.api["ready"]:
            return "api"
        return "none"

    def describe(self) -> dict[str, Any]:
        return describe(self.cfg, self.root)

    def run(self, prompt: str, *, cwd: Path | None = None,
            timeout: float | None = None) -> dict[str, Any]:
        cwd = Path(cwd or self.root)
        limit = float(timeout or get(self.cfg, "agents.per_item_timeout", 10800))
        mode = self.plan()

        if mode == "none":
            return {"ok": False, "reason": "no_agent_available", "backend": "",
                    "attempts": [], "primary_circuit": self.primary_circuit,
                    "fallback_used": False,
                    "detail": "未配置可用 CLI Agent，也未启用 API 兜底。"}
        if mode == "api":
            result = self._api_runner(prompt, self.cfg, timeout=limit)
            attempts = [{"slot": "api", "ok": result.get("ok"),
                         "reason": result.get("reason", ""),
                         "elapsed": result.get("elapsed", 0)}]
            return dict(result, attempts=attempts, primary_circuit=self.primary_circuit,
                        fallback_used=False)

        attempts: list[dict[str, Any]] = []
        fallback_used = False
        last_reason = "backend_unavailable"
        for slot in (self.primary, self.backup):
            if not slot.ready:
                attempts.append({"slot": slot.key, "skipped": slot.reason})
                continue
            if slot.key == "primary" and self.primary_circuit:
                attempts.append({"slot": slot.key, "skipped": "circuit_open"})
                continue
            if slot.key != "primary":
                fallback_used = True
            try:
                runner = self._runner or run_slot
                result = runner(prompt, slot, cwd=cwd, timeout=limit)
            except Exception as exc:  # noqa: BLE001  单次调用异常不升级为崩溃
                result = {"ok": False, "reason": "launch_failed", "rc": None,
                          "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"[:300],
                          "elapsed": 0.0}
            attempts.append({"slot": slot.key, "name": slot.name,
                             "ok": result.get("ok"),
                             "reason": result.get("reason", ""),
                             "rc": result.get("rc"),
                             "elapsed": result.get("elapsed", 0)})
            if result.get("ok"):
                return dict(result, backend=slot.key, attempts=attempts,
                            primary_circuit=self.primary_circuit,
                            fallback_used=fallback_used)
            last_reason = result.get("reason") or "backend_failed"
            if last_reason == "quota_exhausted":
                if slot.key == "primary":
                    self.primary_circuit = True
                continue
            if last_reason in NO_FALLBACK_REASONS:
                break
        return {"ok": False, "reason": last_reason, "backend": "",
                "attempts": attempts, "primary_circuit": self.primary_circuit,
                "fallback_used": fallback_used}
