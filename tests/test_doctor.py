# -*- coding: utf-8 -*-
"""doctor 一键体检单元测试。"""
from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from src.common.config import DEFAULTS, deep_merge
from src.common.doctor import main, run_doctor
from src.common.toolchain import ToolInfo

TOOL_NAMES = ("python", "ffmpeg", "ffprobe", "whisper_cli", "whisper_model",
              "whisper_vad_model", "rapidocr", "pdftotext", "pdftoppm", "xelatex")


def fake_tools(**overrides) -> dict[str, ToolInfo]:
    tools = {name: ToolInfo(name=name, found=True, ok=True, source=f"fake/{name}")
             for name in TOOL_NAMES}
    for name, ok in overrides.items():
        tools[name] = ToolInfo(name=name, found=bool(ok), ok=bool(ok),
                               source=f"fake/{name}" if ok else "")
    return tools


def ok_agent() -> dict:
    return {"name": "agent", "found": True, "ok": True, "source": "fake-agent",
            "detail": "主用 CLI 就绪"}


class DoctorTests(unittest.TestCase):
    def test_ok_report(self) -> None:
        report = run_doctor(DEFAULTS, tools=fake_tools(),
                            fonts=ToolInfo("cjk_fonts", found=True, ok=True,
                                           source="fake-font"),
                            agent=ok_agent())
        self.assertTrue(report["ok"])
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["warnings"], [])

    def test_missing_ffmpeg_has_hint(self) -> None:
        report = run_doctor(DEFAULTS, tools=fake_tools(ffmpeg=False),
                            fonts=ToolInfo("cjk_fonts", found=True, ok=True),
                            agent=ok_agent())
        self.assertFalse(report["ok"])
        self.assertIn("ffmpeg", report["errors"])
        self.assertIn("FFmpeg", report["hints"]["ffmpeg"])
        self.assertEqual(report["checks"]["ffmpeg"]["severity"], "error")

    def test_api_readiness_without_leaking_key(self) -> None:
        cfg = deep_merge(DEFAULTS, {"agents": {"api": {
            "enabled": True,
            "base_url": "https://example.com/v1",
            "model": "demo-model",
        }}})
        with mock.patch.dict(os.environ, {"LOCAL_STUDY_API_KEY": "unit-secret-value"},
                             clear=False):
            report = run_doctor(cfg, tools=fake_tools(),
                                fonts=ToolInfo("cjk_fonts", found=True, ok=True),
                                agent=None)
        serialized = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("unit-secret-value", serialized)
        api = report["checks"]["agent"]["api"]
        self.assertTrue(api["ready"])
        self.assertTrue(api["api_key_present"])

    def test_no_agent_is_error(self) -> None:
        cfg = deep_merge(DEFAULTS, {"agents": {
            "primary": {"executable": "definitely-not-installed-tool"},
            "backup": {"executable": ""},
            "api": {"enabled": False},
        }})
        report = run_doctor(cfg, tools=fake_tools(),
                            fonts=ToolInfo("cjk_fonts", found=True, ok=True),
                            agent=None)
        self.assertFalse(report["ok"])
        self.assertIn("agent", report["errors"])

    def test_cli_exit_codes(self) -> None:
        report = {"ok": False, "checks": {}, "errors": ["ffmpeg"],
                  "warnings": [], "hints": {}}
        with mock.patch("src.common.doctor.load_config", return_value=DEFAULTS), \
                mock.patch("src.common.doctor.run_doctor", return_value=report), \
                mock.patch("sys.stdout"):
            self.assertEqual(main(["--json"]), 0)
            self.assertEqual(main(["--json", "--strict"]), 1)


if __name__ == "__main__":
    unittest.main()
