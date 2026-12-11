# -*- coding: utf-8 -*-
"""Agent 无头调用、失败分类、主备熔断与 API 兜底测试。"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from src.agent.api import run_api
from src.agent.classify import classify_api, classify_cli
from src.agent.detect import Slot
from src.agent.headless import run_slot
from src.agent.routes import AgentRouter
from src.common.config import DEFAULTS, deep_merge


def _slot(key: str, args: list[str]) -> Slot:
    return Slot(key=key, name="python", executable=sys.executable,
                path=sys.executable, args=args, configured=True, ready=True)


class ClassifyTests(unittest.TestCase):
    def test_quota_and_rate_and_auth(self) -> None:
        self.assertEqual(classify_cli("", "insufficient_quota", 1), "quota_exhausted")
        self.assertEqual(classify_cli("failed (403)", "", 1), "quota_exhausted")
        self.assertEqual(classify_cli("", "429 too many requests", 1), "rate_limited")
        self.assertEqual(classify_cli("", "not logged in", 0), "not_logged_in")
        self.assertEqual(classify_cli("", "", 2), "backend_failed")
        self.assertEqual(classify_cli("", "", 0), "")

    def test_api_status(self) -> None:
        self.assertEqual(classify_api(401, "unauthorized"), "api_auth_failed")
        self.assertEqual(classify_api(429, ""), "api_rate_limited")
        self.assertEqual(classify_api(402, ""), "api_quota_exhausted")
        self.assertEqual(classify_api(200, ""), "")


class HeadlessTests(unittest.TestCase):
    def test_stdin_success(self) -> None:
        slot = _slot("primary", ["-c", "import sys; print('LEN', len(sys.stdin.read()))"])
        with tempfile.TemporaryDirectory() as tmp:
            result = run_slot("hello", slot, cwd=Path(tmp), timeout=20)
        self.assertTrue(result["ok"], result)
        self.assertIn("LEN 5", result["stdout"])

    def test_prompt_file_mode(self) -> None:
        code = ("import sys, pathlib; "
                "print(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'))")
        slot = _slot("primary", ["-c", code, "{prompt_file}"])
        with tempfile.TemporaryDirectory() as tmp:
            result = run_slot("提示词内容", slot, cwd=Path(tmp), timeout=20)
        self.assertTrue(result["ok"], result)
        self.assertIn("提示词内容", result["stdout"])

    def test_timeout_is_reported(self) -> None:
        slot = _slot("primary", ["-c", "import time; time.sleep(10)"])
        with tempfile.TemporaryDirectory() as tmp:
            result = run_slot("x", slot, cwd=Path(tmp), timeout=0.5)
        self.assertFalse(result["ok"])
        self.assertIn(result["reason"], ("timeout", "timeout_cleanup_failed"))


class _Response:
    status = 200

    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def read(self) -> bytes:
        return json.dumps(self.payload, ensure_ascii=False).encode("utf-8")


def _api_cfg() -> dict:
    return deep_merge(DEFAULTS, {"agents": {"api": {
        "enabled": True, "base_url": "https://example.com/v1", "model": "demo"}}})


class ApiTests(unittest.TestCase):
    def test_success_json(self) -> None:
        content = json.dumps({"markdown": "# 笔记", "tex": "\\documentclass{article}"},
                             ensure_ascii=False)
        payload = {"choices": [{"message": {"content": content}}]}
        with mock.patch.dict(os.environ, {"LOCAL_STUDY_API_KEY": "unit-secret"},
                             clear=False):
            result = run_api("prompt", _api_cfg(),
                             opener=lambda request, timeout: _Response(payload))
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["markdown"], "# 笔记")
        self.assertIn("documentclass", result["tex"])

    def test_auth_error(self) -> None:
        def opener(request, timeout):
            raise urllib.error.HTTPError("https://example.com", 401, "unauthorized",
                                         {}, io.BytesIO(b'{"error":"unauthorized"}'))
        with mock.patch.dict(os.environ, {"LOCAL_STUDY_API_KEY": "unit-secret"},
                             clear=False):
            result = run_api("prompt", _api_cfg(), opener=opener)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "api_auth_failed")


class RouterTests(unittest.TestCase):
    def _router(self, runner) -> AgentRouter:
        router = AgentRouter(DEFAULTS, runner=runner)
        router.primary = _slot("primary", ["-c", "pass"])
        router.backup = _slot("backup", ["-c", "pass"])
        router.api = {"ready": False, "missing": [], "enabled": False}
        return router

    def test_quota_triggers_backup_and_circuit(self) -> None:
        calls: list[str] = []

        def runner(prompt, slot, *, cwd, timeout):
            calls.append(slot.key)
            if slot.key == "primary":
                return {"ok": False, "reason": "quota_exhausted", "rc": 1}
            return {"ok": True, "reason": "", "rc": 0}

        router = self._router(runner)
        first = router.run("p")
        self.assertTrue(first["ok"])
        self.assertEqual(first["backend"], "backup")
        self.assertTrue(first["primary_circuit"])
        self.assertEqual(calls, ["primary", "backup"])

        calls.clear()
        router._runner = runner
        second = router.run("p")
        self.assertTrue(second["ok"])
        self.assertEqual(calls, ["backup"])

    def test_cleanup_failure_blocks_fallback(self) -> None:
        calls: list[str] = []

        def runner(prompt, slot, *, cwd, timeout):
            calls.append(slot.key)
            return {"ok": False, "reason": "timeout_cleanup_failed", "rc": None}

        router = self._router(runner)
        result = router.run("p")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "timeout_cleanup_failed")
        self.assertEqual(calls, ["primary"])

    def test_api_only_when_no_cli(self) -> None:
        cli_calls: list[str] = []
        api_calls: list[str] = []

        def api_runner(prompt, cfg, timeout=None):
            api_calls.append(prompt)
            return {"ok": True, "reason": "", "backend": "api",
                    "markdown": "# M", "tex": "T"}

        router = AgentRouter(DEFAULTS, runner=lambda *a, **k: {"ok": True},
                             api_runner=api_runner)
        router.primary = Slot(key="primary", ready=False, reason="not_configured")
        router.backup = Slot(key="backup", ready=False, reason="not_configured")
        router.api = {"ready": True, "missing": [], "enabled": True}
        result = router.run("p")
        self.assertTrue(result["ok"])
        self.assertEqual(result["backend"], "api")
        self.assertEqual(len(api_calls), 1)

    def test_api_not_used_when_cli_ready_but_fails(self) -> None:
        api_calls: list[str] = []

        def runner(prompt, slot, *, cwd, timeout):
            cli_calls.append(slot.key)
            return {"ok": False, "reason": "backend_failed", "rc": 1}

        cli_calls: list[str] = []
        router = AgentRouter(DEFAULTS, runner=runner,
                             api_runner=lambda *a, **k: api_calls.append("x") or {"ok": True})
        router.primary = _slot("primary", ["-c", "pass"])
        router.backup = Slot(key="backup", ready=False, reason="not_configured")
        router.api = {"ready": True, "missing": [], "enabled": True}
        result = router.run("p")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "backend_failed")
        self.assertEqual(api_calls, [])


if __name__ == "__main__":
    unittest.main()
