# -*- coding: utf-8 -*-
"""伪原生启动器、桌面快捷方式与图标生成的离线测试。"""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(ROOT))

import app_launcher  # noqa: E402
import create_shortcut  # noqa: E402
from src.studio.icon import SIZES, ensure_icon  # noqa: E402


class _HealthHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        raw = json.dumps({"ok": True, "service": "note-studio"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class LauncherTests(unittest.TestCase):
    def test_browser_command_is_app_mode(self) -> None:
        command = app_launcher.build_browser_command(
            "msedge.exe", "http://localhost:8768/",
            "C:/tmp/profile")
        self.assertEqual(command[0], "msedge.exe")
        self.assertIn("--app=http://localhost:8768/", command)
        self.assertIn("--window-size=1180,780", command)
        self.assertTrue(any(arg.startswith("--user-data-dir=")
                            for arg in command))
        self.assertNotIn("127" ".0.0.1", " ".join(command))

    def test_health_detection(self) -> None:
        server = ThreadingHTTPServer(("localhost", 0), _HealthHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        self.assertTrue(app_launcher.studio_running(port))
        self.assertTrue(app_launcher.wait_healthy(port, timeout=2))

    def test_local_config_bootstrap(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / ".env.example").write_text("A=1\n", encoding="utf-8")
            (root / "config").mkdir()
            (root / "config" / "config.example.json").write_text(
                "{}\n", encoding="utf-8")
            created = app_launcher.ensure_local_config(root)
            self.assertIn(".env", created)
            self.assertTrue((root / ".env").is_file())
            self.assertTrue((root / "config" / "config.local.json").is_file())
            self.assertTrue((root / "inbox").is_dir())
            self.assertEqual(app_launcher.ensure_local_config(root), [])


class ShortcutTests(unittest.TestCase):
    def test_shortcut_script_quotes_and_targets(self) -> None:
        script = create_shortcut.build_shortcut_script(
            "C:/data/Desktop/Note Studio.lnk",
            "C:/Python/pythonw.exe",
            '"C:/repo/app_launcher.py"',
            "C:/repo",
            "C:/repo/assets/note_studio.ico",
            description="it's demo")
        self.assertIn("WScript.Shell", script)
        self.assertIn("pythonw.exe", script)
        self.assertIn("app_launcher.py", script)
        self.assertIn("note_studio.ico,0", script)
        self.assertIn("it''s demo", script)

    def test_pythonw_path_name(self) -> None:
        executable = create_shortcut.pythonw_executable()
        self.assertTrue(executable.name.lower() in ("pythonw.exe", "python.exe"))

    def test_icon_is_valid_ico(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            target = ensure_icon(Path(raw) / "note_studio.ico")
            data = target.read_bytes()
            reserved, kind, count = struct.unpack("<HHH", data[:6])
            self.assertEqual((reserved, kind, count), (0, 1, len(SIZES)))
            first = struct.unpack("<BBBBHHII", data[6:22])
            self.assertEqual(first[0], 16)
            self.assertEqual(first[1], 16)
            offset = first[7]
            self.assertEqual(data[offset:offset + 8],
                             b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
