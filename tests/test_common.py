# -*- coding: utf-8 -*-
"""src/common 单元测试：哈希、原子写、锁、配置、日志、工具链探测。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

from src.common.atomic import atomic_write_bytes, atomic_write_text
from src.common.config import (
    DEFAULTS, deep_merge, get, load_config, load_dotenv, parse_dotenv_text,
)
from src.common.hashing import sha256_bytes, sha256_file
from src.common.locking import FileLock
from src.common.logging import JsonlLogger
from src.common.toolchain import (
    is_windowsapps_stub, locate_executable, locate_xelatex, probe_python, probe_rapidocr,
)

KNOWN_ABC_SHA256 = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


class HashingTests(unittest.TestCase):
    def test_sha256_bytes(self) -> None:
        self.assertEqual(sha256_bytes(b"abc"), KNOWN_ABC_SHA256)

    def test_sha256_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.bin"
            path.write_bytes(b"abc")
            self.assertEqual(sha256_file(path), KNOWN_ABC_SHA256)


class AtomicWriteTests(unittest.TestCase):
    def test_text_and_bytes_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            text_path = Path(tmp) / "nested" / "note.txt"
            atomic_write_text(text_path, "第一行\n第二行\n")
            self.assertEqual(text_path.read_text(encoding="utf-8"), "第一行\n第二行\n")
            bin_path = Path(tmp) / "blob.bin"
            atomic_write_bytes(bin_path, b"\x00\x01\x02")
            self.assertEqual(bin_path.read_bytes(), b"\x00\x01\x02")
            leftovers = [p for p in text_path.parent.iterdir() if p.name.endswith(".tmp")]
            self.assertEqual(leftovers, [])


class FileLockTests(unittest.TestCase):
    def test_second_holder_is_rejected_until_release(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.lock"
            first = FileLock(path, tag="unit")
            second = FileLock(path, tag="unit")
            self.assertTrue(first.acquire())
            self.assertFalse(second.acquire())
            first.release()
            self.assertTrue(second.acquire())
            second.release()

    def test_context_manager(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.lock"
            with FileLock(path):
                self.assertTrue(path.is_file())
            with FileLock(path):
                pass


class ConfigTests(unittest.TestCase):
    def test_parse_dotenv(self) -> None:
        text = "\n".join([
            "# comment",
            "export LOCAL_STUDY_DEMO=1",
            'LOCAL_STUDY_QUOTED="a b"',
            "LOCAL_STUDY_SINGLE='c d'",
            "INVALID-KEY=1",
            "NO_SEPARATOR",
        ])
        values = parse_dotenv_text(text)
        self.assertEqual(values["LOCAL_STUDY_DEMO"], "1")
        self.assertEqual(values["LOCAL_STUDY_QUOTED"], "a b")
        self.assertEqual(values["LOCAL_STUDY_SINGLE"], "c d")
        self.assertNotIn("INVALID-KEY", values)

    def test_load_dotenv_into_environment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("LOCAL_STUDY_UNIT_FLAG=on\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("LOCAL_STUDY_UNIT_FLAG", None)
                load_dotenv(path, override=True)
                self.assertEqual(os.environ.get("LOCAL_STUDY_UNIT_FLAG"), "on")
                os.environ.pop("LOCAL_STUDY_UNIT_FLAG", None)

    def test_config_file_and_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps(
                {"preprocess": {"work_root": "custom-work"}}), encoding="utf-8")
            clean_env = {k: v for k, v in os.environ.items()
                         if not k.startswith("LOCAL_STUDY_")}
            with mock.patch.dict(os.environ, clean_env, clear=True):
                # 本机可能已存在仓库根 .env；显式指向不存在的文件保证测试隔离。
                os.environ["LOCAL_STUDY_ENV_FILE"] = str(
                    Path(tmp) / "missing.env")
                cfg = load_config(path)
                self.assertEqual(get(cfg, "preprocess.work_root"), "custom-work")
                os.environ["LOCAL_STUDY_WORK_ROOT"] = "env-work"
                cfg = load_config(path)
                self.assertEqual(get(cfg, "preprocess.work_root"), "env-work")

    def test_deep_merge(self) -> None:
        merged = deep_merge({"a": {"b": 1, "c": 2}}, {"a": {"b": 3}, "d": 4})
        self.assertEqual(merged, {"a": {"b": 3, "c": 2}, "d": 4})
        self.assertEqual(DEFAULTS["preprocess"]["whisper_language"], "zh")


class LoggerTests(unittest.TestCase):
    def test_redacts_secret_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "log.jsonl"
            logger = JsonlLogger(path, session_id="unit")
            record = logger.info("probe", api_key="plain-value", token="abc",
                                 nested={"password": "pw", "ok": 1})
            self.assertEqual(record["fields"]["api_key"], "***")
            self.assertEqual(record["fields"]["token"], "***")
            self.assertEqual(record["fields"]["nested"]["password"], "***")
            loaded = json.loads(path.read_text(encoding="utf-8").strip())
            self.assertEqual(loaded["event"], "probe")
            self.assertEqual(loaded["session_id"], "unit")


class ToolchainTests(unittest.TestCase):
    def test_windowsapps_stub_detection(self) -> None:
        stub = PureWindowsPath("C:/", "Users", "demo", "AppData", "Local",
                               "Microsoft", "WindowsApps", "python.exe")
        self.assertTrue(is_windowsapps_stub(stub))
        self.assertFalse(is_windowsapps_stub(PureWindowsPath("D:/tools/python.exe")))

    def test_locate_executable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo-tool.exe"
            path.write_bytes(b"")
            self.assertEqual(locate_executable(path), path.resolve())

    def test_locate_xelatex_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "xelatex"
            path.write_bytes(b"")
            with mock.patch.dict(os.environ, {"LOCAL_STUDY_XELATEX": str(path)},
                                 clear=False):
                self.assertEqual(locate_xelatex({}), path.resolve())

    def test_probe_python_returns_real_interpreter(self) -> None:
        info = probe_python()
        self.assertTrue(info.ok, info.detail)
        self.assertFalse(is_windowsapps_stub(info.source))

    def test_probe_rapidocr_structure(self) -> None:
        info = probe_rapidocr()
        self.assertEqual(info.name, "rapidocr")
        self.assertIsInstance(info.ok, bool)


if __name__ == "__main__":
    unittest.main()
