# -*- coding: utf-8 -*-
"""Note Studio：文件聚合、四阶段任务、导出产物与工作台推送契约。"""
from __future__ import annotations

import base64
import io
import json
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import quote
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(ROOT))

from src.common.config import load_config  # noqa: E402
from src.studio.config import StudioPaths, save_settings  # noqa: E402
from src.studio.grouping import group_files  # noqa: E402
from src.studio.jobs import JobManager  # noqa: E402
from src.studio import push as push_mod  # noqa: E402
from src.studio.push import (  # noqa: E402
    PushError,
    build_bundle,
    default_course_slug,
    push_bundle,
)
from src.studio.server import create_studio_server  # noqa: E402
from src.studio.templates import get_template  # noqa: E402
from src.synthesize.prompt_builder import build_prompt  # noqa: E402

PDF_BYTES = (b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
             b"trailer\n<<>>\n%%EOF\n")


class FakeProcess:
    def __init__(self, code: int = 0) -> None:
        self.code = code

    def poll(self):
        return self.code


class StudioGroupingTests(unittest.TestCase):
    def test_same_date_bundled_and_split_by_date(self) -> None:
        groups = group_files([
            {"name": "2026-03-05_线性代数_第3讲.mp4", "size": 2048,
             "last_modified": 0},
            {"name": "2026-03-05_课件.pdf", "size": 512, "last_modified": 0},
            {"name": "IMG_20260305_板书.jpg", "size": 256, "last_modified": 0},
            {"name": "2026-03-06_线性代数_第4讲.m4a", "size": 1024,
             "last_modified": 0},
        ])
        self.assertEqual([group["date"] for group in groups],
                         ["2026-03-06", "2026-03-05"])
        first = groups[1]
        self.assertEqual(first["group_id"], "2026-03-05_3")
        self.assertEqual(first["counts"],
                         {"video": 1, "audio": 0, "doc": 1, "image": 1})
        self.assertTrue(first["ready"])
        self.assertIn("线性代数", first["title"])
        self.assertEqual(len(first["files"]), 3)

    def test_date_falls_back_to_mtime_and_rejects_unknown(self) -> None:
        stamp = int(time.mktime((2026, 4, 1, 9, 0, 0, 0, 0, -1)) * 1000)
        groups = group_files([{"name": "recording.mp3", "size": 1,
                               "last_modified": stamp}])
        self.assertEqual(groups[0]["date"], "2026-04-01")
        with self.assertRaises(ValueError):
            group_files([{"name": "notes.exe", "size": 1}])


class StudioJobTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.paths = StudioPaths.from_root(self.root).ensure()
        self.session_id = "2026-03-05_session"
        self.session = self.paths.inbox / self.session_id
        self.session.mkdir(parents=True)
        (self.session / "2026-03-05_lecture.mp4").write_bytes(b"fake-media")
        self.output = self.paths.output / "notes" / self.session_id
        self.output.mkdir(parents=True)
        (self.output / "PDF").mkdir(parents=True)

    def fake_runner(self, state):
        work = self.paths.work / state["session_id"]
        work.mkdir(parents=True, exist_ok=True)
        media = self.session / "2026-03-05_lecture.mp4"
        (work / "extraction_report.json").write_text(json.dumps({
            "ok": True, "input": {"video": str(media)},
            "stats": {"frame_count": 1},
        }), encoding="utf-8")
        (work / "context_bundle.md").write_text("# 上下文\n", encoding="utf-8")
        stem = "NOTES_2026-03-05_lecture"
        (self.output / f"{stem}.md").write_text("# 讲义\n", encoding="utf-8")
        (self.output / f"{stem}.tex").write_text("% TeX\n", encoding="utf-8")
        pdf = self.output / "PDF" / f"{stem}.pdf"
        pdf.write_bytes(PDF_BYTES)
        (work / "export_report.json").write_text(json.dumps({
            "ok": True, "status": "ok", "pdf_path": str(pdf),
        }), encoding="utf-8")
        (work / "session_report.json").write_text(json.dumps({
            "ok": True, "stages": [
                {"stage": "extract", "ok": True},
                {"stage": "context", "ok": True},
                {"stage": "synthesize", "ok": True},
                {"stage": "export", "ok": True, "status": "ok"},
            ],
            "compile": {"ok": True, "status": "ok"},
        }), encoding="utf-8")
        return FakeProcess(0)

    def wait_done(self, manager, job_id, timeout=8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = manager.get(job_id)
            if state["status"] in ("done", "warn", "failed"):
                return state
            time.sleep(0.05)
        self.fail("任务未在超时内结束")

    def test_job_phases_and_bundle(self) -> None:
        manager = JobManager(self.paths, runner=self.fake_runner,
                             poll_interval=0.05)
        job = manager.create_job(self.session_id, "cheatsheet", {
            "title": "演示第 3 讲", "date": "2026-03-05", "domain": "math",
        })
        state = self.wait_done(manager, job["job_id"])
        self.assertEqual(state["status"], "done")
        self.assertEqual([phase["status"] for phase in state["phases"]],
                         ["done", "done", "done", "done"])
        pdf = manager.pdf_path(job["job_id"])
        self.assertEqual(pdf.read_bytes(), PDF_BYTES)
        meta = json.loads((self.session / "meta.json").read_text(
            encoding="utf-8"))
        self.assertEqual(meta["note_style"], "cheatsheet")
        self.assertIn("双栏", meta["style_brief"])

        bundle = build_bundle(self.paths, state, course_slug="demo-course",
                              course_name="演示课程")
        self.assertEqual(bundle["course"]["slug"], "demo-course")
        self.assertEqual(base64.b64decode(bundle["notes"]["pdf_base64"]),
                         PDF_BYTES)
        self.assertIn("讲义", bundle["notes"]["markdown"])
        self.assertEqual(bundle["metadata"]["template"], "cheatsheet")

    def test_template_style_reaches_prompt(self) -> None:
        work = self.paths.work / "prompt"
        work.mkdir(parents=True)
        (work / "context_bundle.md").write_text(
            "## ASR 时间轴\n- 演示\n", encoding="utf-8")
        output = self.paths.output / "prompt"
        template = get_template("cheatsheet")
        meta = {"title": "演示", "lecture_date": "2026-03-05",
                "domain": "math", "note_style": template["id"],
                "note_style_name": template["name"],
                "style_brief": template["style_brief"]}
        result = build_prompt(self.session, work, output, load_config(),
                              meta=meta, mode="api")
        self.assertIn("本次笔记风格覆盖", result["prompt"])
        self.assertIn("双栏", result["prompt"])
        self.assertEqual(default_course_slug("线性代数 第3讲", "2026-03-05"),
                         "note-20260305")


class _StubGateway(BaseHTTPRequestHandler):
    captured: dict = {}

    def log_message(self, fmt, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).captured = {"path": self.path,
                               "body": body,
                               "auth": self.headers.get("Authorization", "")}
        payload = {"ok": True, "import_id": "stub-import",
                   "course_slug": body.get("course", {}).get("slug"),
                   "files": []}
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class _StubWorkbenchWeb(BaseHTTPRequestHandler):
    """工作台 8765 的只读空间接口 + 新建空间接口（离线桩）。"""

    captured: dict = {}
    spaces = [
        {"slug": "calculus-1", "name": "Calculus I (Demo)",
         "category": "study", "category_label": "学习", "domain": "math"},
        {"slug": "camping-weekend", "name": "周末露营",
         "category": "life", "category_label": "生活", "domain": "生活"},
    ]

    def log_message(self, fmt, *args):
        pass

    def _send(self, payload: dict, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path.split("?")[0] == "/api/spaces":
            self._send({"ok": True, "spaces": type(self).spaces,
                        "status_labels": {}})
            return
        self._send({"ok": False, "error": "Not Found"}, status=404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        if self.path.split("?")[0] == "/api/v1/onboarding/course":
            type(self).captured = {"path": self.path, "body": body,
                                   "auth": self.headers.get("Authorization", "")}
            slug = str(body.get("slug") or "space-1")
            self._send({"ok": True, "course": {
                "slug": slug, "name": body.get("name"),
                "category": body.get("category") or "",
                "sessions_total": 0}, "warnings": []})
            return
        self._send({"ok": False, "error": "Not Found"}, status=404)


class StudioServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.paths = StudioPaths.from_root(self.root).ensure()
        self.gateway = ThreadingHTTPServer(("localhost", 0), _StubGateway)
        gateway_thread = threading.Thread(target=self.gateway.serve_forever,
                                          daemon=True)
        gateway_thread.start()
        self.addCleanup(self.gateway.server_close)
        self.addCleanup(self.gateway.shutdown)
        self.gateway_base = f"http://localhost:{self.gateway.server_address[1]}"
        self.workbench = ThreadingHTTPServer(("localhost", 0),
                                             _StubWorkbenchWeb)
        workbench_thread = threading.Thread(
            target=self.workbench.serve_forever, daemon=True)
        workbench_thread.start()
        self.addCleanup(self.workbench.server_close)
        self.addCleanup(self.workbench.shutdown)
        self.workbench_base = (f"http://localhost:"
                               f"{self.workbench.server_address[1]}")
        save_settings(self.paths, {
            "workbench_url": self.gateway_base,
            "workbench_web": self.workbench_base,
        })
        self.output = self.paths.output / "notes"
        self.output.mkdir(parents=True)

        def runner(state):
            session = self.paths.inbox / state["session_id"]
            media = next(session.glob("*.mp4"))
            work = self.paths.work / state["session_id"]
            work.mkdir(parents=True, exist_ok=True)
            (work / "extraction_report.json").write_text(json.dumps({
                "ok": True, "input": {"video": str(media)},
                "stats": {"frame_count": 0},
            }), encoding="utf-8")
            (work / "context_bundle.md").write_text("# 上下文\n", encoding="utf-8")
            out = self.output / state["session_id"]
            out.mkdir(parents=True, exist_ok=True)
            (out / "PDF").mkdir(parents=True, exist_ok=True)
            (out / "demo.md").write_text("# 演示讲义\n", encoding="utf-8")
            (out / "demo.tex").write_text("% demo\n", encoding="utf-8")
            pdf = out / "PDF" / "demo.pdf"
            pdf.write_bytes(PDF_BYTES)
            (work / "export_report.json").write_text(json.dumps({
                "ok": True, "status": "ok", "pdf_path": str(pdf),
            }), encoding="utf-8")
            (work / "session_report.json").write_text(json.dumps({
                "ok": True, "stages": [
                    {"stage": "extract", "ok": True},
                    {"stage": "context", "ok": True},
                    {"stage": "synthesize", "ok": True},
                    {"stage": "export", "ok": True, "status": "ok"},
                ], "compile": {"ok": True, "status": "ok"},
            }), encoding="utf-8")
            return FakeProcess(0)

        manager = JobManager(self.paths, runner=runner, poll_interval=0.05)
        self.server = create_studio_server(self.paths, host="localhost", port=0,
                                           jobs=manager)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://localhost:{self.server.server_address[1]}"

    def _get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=20) as response:
            return response.status, response.read(), dict(response.headers)

    def _post(self, path, payload):
        request = urllib.request.Request(
            self.base + path, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def _upload(self, session_id, name, data):
        request = urllib.request.Request(
            f"{self.base}/api/upload?session_id={quote(session_id, safe='')}"
            f"&name={quote(name, safe='')}",
            data=data, headers={"Content-Type": "application/octet-stream"},
            method="POST")
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))

    def test_page_health_plan_and_full_flow(self) -> None:
        status, body, _ = self._get("/")
        page = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("Note Studio", page)
        self.assertIn("开始生成笔记", page)
        self.assertIn("目标空间", page)
        self.assertIn("新建空间", page)
        self.assertIn("生活", page)
        self.assertIn("学习", page)
        self.assertIn("外部工作台", page)
        self.assertNotIn("学习工作台", page)
        self.assertNotIn("课程任务包", page)
        self.assertNotIn("默认 localhost:8768", page)
        self.assertNotIn("127" ".0.0.1", page)
        health = json.loads(self._get("/api/health")[1])
        self.assertEqual(health["service"], "note-studio")

        plan = self._post("/api/plan", {"files": [
            {"name": "2026-03-05_第3讲.mp4", "size": 8,
             "last_modified": 0}]})[1]
        self.assertEqual(len(plan["groups"]), 1)
        self.assertTrue(plan["groups"][0]["ready"])

        session_id = plan["groups"][0]["group_id"]
        self._upload(session_id, "2026-03-05_第3讲.mp4", b"fake-media")
        self._upload(session_id, "2026-03-05_课件.pdf", PDF_BYTES)
        job = self._post("/api/jobs", {
            "session_id": session_id, "template": "practice",
            "title": "演示第 3 讲", "date": "2026-03-05", "domain": "math",
        })[1]["job"]
        deadline = time.monotonic() + 8
        state = job
        while time.monotonic() < deadline:
            state = json.loads(self._get(
                f"/api/jobs/{job['job_id']}")[1])["job"]
            if state["status"] in ("done", "warn", "failed"):
                break
            time.sleep(0.05)
        self.assertEqual(state["status"], "done")

        status, pdf, headers = self._get(f"/api/jobs/{job['job_id']}/pdf")
        self.assertEqual(pdf, PDF_BYTES)
        self.assertIn("application/pdf", headers.get("Content-Type", ""))

        pushed = self._post(f"/api/jobs/{job['job_id']}/push", {
            "course_slug": "demo-course", "course_name": "演示课程",
            "workbench_web": self.workbench_base, "remember": True,
        })[1]
        self.assertTrue(pushed["ok"])
        self.assertEqual(pushed["workbench_web"], self.workbench_base)
        saved = json.loads((self.paths.state / "studio_config.json").read_text(
            encoding="utf-8"))
        self.assertEqual(saved["workbench_web"], self.workbench_base)
        self.assertEqual(saved["last_course_slug"], "demo-course")
        captured = _StubGateway.captured
        self.assertTrue(captured["path"].endswith("/api/v1/import/bundle"))
        self.assertEqual(captured["body"]["course"]["slug"], "demo-course")
        self.assertEqual(base64.b64decode(
            captured["body"]["notes"]["pdf_base64"]), PDF_BYTES)
        self.assertIn("演示", captured["body"]["notes"]["markdown"])

    def test_workbench_spaces_and_create_space(self) -> None:
        spaces = json.loads(self._get("/api/workbench/spaces")[1])
        self.assertTrue(spaces["ok"])
        self.assertEqual([row["slug"] for row in spaces["spaces"]],
                         ["calculus-1", "camping-weekend"])
        self.assertEqual(spaces["spaces"][0]["category_label"], "学习")
        self.assertEqual(spaces["spaces"][1]["category"], "life")

        status, created = self._post("/api/workbench/space", {
            "name": "旅行计划", "category": "life", "domain": "生活",
        })
        self.assertEqual(status, 200)
        self.assertTrue(created["ok"])
        self.assertEqual(created["space"]["slug"], "space-1")
        self.assertEqual(created["space"]["category"], "life")
        self.assertEqual(created["space"]["category_label"], "生活")
        captured = _StubWorkbenchWeb.captured
        self.assertTrue(captured["path"].endswith("/api/v1/onboarding/course"))
        self.assertEqual(captured["body"]["name"], "旅行计划")
        self.assertEqual(captured["body"]["category"], "life")

        request = urllib.request.Request(
            self.base + "/api/workbench/space",
            data=json.dumps({"name": "非法分类", "category": "nope"}).encode(
                "utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(request, timeout=20)
        self.assertEqual(ctx.exception.code, 400)
        error = json.loads(ctx.exception.read().decode("utf-8"))
        self.assertEqual(error["error"]["code"], "space_create_failed")

    def test_invalid_template_and_unknown_job(self) -> None:
        self._upload("2026-03-05_session", "2026-03-05_第3讲.mp4",
                     b"fake-media")
        request = urllib.request.Request(
            self.base + "/api/jobs",
            data=json.dumps({"session_id": "2026-03-05_session",
                             "template": "nope"}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(request, timeout=20)
        self.assertEqual(ctx.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/jobs/not-exist")
        self.assertEqual(ctx.exception.code, 404)


class _FakeHTTPResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self) -> bytes:
        return self._body


class PushContractTests(unittest.TestCase):
    """工作台导入契约：错误文本解析、文本字符上限与整包字节预检。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.paths = StudioPaths.from_root(self.root).ensure()
        self.session_id = "2026-03-05_session"
        self.session = self.paths.inbox / self.session_id
        self.session.mkdir(parents=True)
        self.output = self.paths.output / "notes" / self.session_id
        self.output.mkdir(parents=True)
        (self.output / "PDF").mkdir(parents=True)
        self.markdown_path = self.output / "NOTES_2026-03-05_lecture.md"
        self.markdown_path.write_text("# 讲义\n", encoding="utf-8")
        self.tex_path = self.output / "NOTES_2026-03-05_lecture.tex"
        self.tex_path.write_text("% TeX\n", encoding="utf-8")
        self.pdf_path = self.output / "PDF" / "NOTES_2026-03-05_lecture.pdf"
        self.pdf_path.write_bytes(PDF_BYTES)
        self.state = {
            "session_id": self.session_id,
            "session_dir": str(self.session),
            "output_dir": str(self.output),
            "pdf_path": str(self.pdf_path),
            "title": "演示第 3 讲",
            "date": "2026-03-05",
            "domain": "math",
        }
        self.settings = {"workbench_url": "http://localhost:1"}
        self.bundle = {
            "schema_version": "1.0",
            "course": {"slug": "demo-course"},
            "notes": {"markdown": "# 讲义\n", "tex": "% TeX\n"},
        }

    def _http_error(self, body, code=400, content_type="application/json"):
        raw = body if isinstance(body, bytes) else json.dumps(
            body, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": content_type}
        return urllib.error.HTTPError(
            "http://localhost:1/api/v1/import/bundle", code,
            "Bad Request", headers, io.BytesIO(raw))

    def test_limits_match_workbench_contract(self) -> None:
        self.assertEqual(push_mod.MAX_PDF_BYTES, 83_886_080)
        self.assertEqual(push_mod.MAX_TEXT_CHARS, 5_242_880)
        self.assertEqual(push_mod.MAX_IMPORT_BYTES, 128_625_322)

    def test_http_400_string_error_is_parsed_without_attribute_error(self):
        error = self._http_error({"ok": False, "error": "请求体为空或过大"})
        with patch.object(push_mod.urllib.request, "urlopen",
                          side_effect=error):
            with self.assertRaises(PushError) as ctx:
                push_bundle(self.bundle, self.settings)
        message = str(ctx.exception)
        self.assertIn("HTTP 400", message)
        self.assertIn("请求体为空或过大", message)

    def test_http_400_dict_error_message_code_and_other_structures(self):
        cases = [
            ({"ok": False, "error": {"code": "import_invalid",
                                     "message": "课程标识非法"}},
             ["课程标识非法"]),
            ({"ok": False, "error": {"code": "bundle_conflict"}},
             ["bundle_conflict"]),
            ({"ok": False, "error": ["bad", "payload"]},
             ["bad"]),
            ({"ok": False, "error": 42}, ["42"]),
            (b"null", ["HTTP 400"]),
        ]
        for body, expected in cases:
            with self.subTest(body=body):
                error = self._http_error(body)
                with patch.object(push_mod.urllib.request, "urlopen",
                                  side_effect=error):
                    with self.assertRaises(PushError) as ctx:
                        push_bundle(self.bundle, self.settings)
                message = str(ctx.exception)
                self.assertIn("HTTP 400", message)
                for text in expected:
                    self.assertIn(text, message)

    def test_non_json_http_error_and_success_response_shapes(self):
        error = self._http_error(b"<html>gateway exploded</html>", code=502,
                                 content_type="text/html")
        with patch.object(push_mod.urllib.request, "urlopen",
                          side_effect=error):
            with self.assertRaises(PushError) as ctx:
                push_bundle(self.bundle, self.settings)
        self.assertIn("HTTP 502", str(ctx.exception))
        self.assertIn("gateway exploded", str(ctx.exception))

        with patch.object(push_mod.urllib.request, "urlopen",
                          return_value=_FakeHTTPResponse(b"not-json")):
            with self.assertRaises(PushError) as ctx:
                push_bundle(self.bundle, self.settings)
        self.assertIn("非 JSON", str(ctx.exception))

        with patch.object(push_mod.urllib.request, "urlopen",
                          return_value=_FakeHTTPResponse(b'["ok"]')):
            with self.assertRaises(PushError) as ctx:
                push_bundle(self.bundle, self.settings)
        self.assertIn("格式不正确", str(ctx.exception))

        with patch.object(
                push_mod.urllib.request, "urlopen",
                return_value=_FakeHTTPResponse(json.dumps(
                    {"ok": False, "error": "字符串型成功体错误"},
                    ensure_ascii=False).encode("utf-8"))):
            with self.assertRaises(PushError) as ctx:
                push_bundle(self.bundle, self.settings)
        self.assertIn("字符串型成功体错误", str(ctx.exception))

    def test_workbench_web_json_request_handles_string_error(self):
        error = self._http_error({"ok": False, "error": "界面错误文本"},
                                 code=400)
        with patch.object(push_mod.urllib.request, "urlopen",
                          side_effect=error):
            with self.assertRaises(PushError) as ctx:
                push_mod._json_request("http://localhost:1/api/spaces")
        self.assertIn("界面错误文本", str(ctx.exception))

    def test_build_bundle_rejects_ascii_text_over_5242881_chars(self):
        self.markdown_path.write_text("A" * 5_242_881, encoding="ascii")
        with self.assertRaises(PushError) as ctx:
            build_bundle(self.paths, self.state, course_slug="demo-course")
        message = str(ctx.exception)
        self.assertIn("notes.markdown 超过长度上限（5242880 字符）", message)

        self.markdown_path.write_text("# 讲义\n", encoding="utf-8")
        self.tex_path.write_text("B" * 5_242_881, encoding="ascii")
        with self.assertRaises(PushError) as ctx:
            build_bundle(self.paths, self.state, course_slug="demo-course")
        self.assertIn("notes.tex 超过长度上限（5242880 字符）",
                      str(ctx.exception))

    def test_push_bundle_rejects_overlong_text_before_network(self):
        for field in ("markdown", "tex"):
            with self.subTest(field=field):
                bundle = json.loads(json.dumps(self.bundle))
                bundle["notes"][field] = "A" * 5_242_881
                with patch.object(push_mod.urllib.request, "urlopen",
                                  side_effect=AssertionError("不应访问网络")):
                    with self.assertRaises(PushError) as ctx:
                        push_bundle(bundle, self.settings)
                message = str(ctx.exception)
                self.assertIn(f"notes.{field} 超过长度上限（5242880 字符）",
                              message)

    def test_total_body_size_preflight_uses_mocked_small_limit(self):
        small = {"schema_version": "1.0", "course": {"slug": "demo-course"},
                 "notes": {"markdown": "# 小讲义\n"}}
        body_size = len(json.dumps(small, ensure_ascii=False).encode("utf-8"))
        limit = max(1, body_size - 1)
        with patch.object(push_mod, "MAX_IMPORT_BYTES", limit), \
                patch.object(push_mod.urllib.request, "urlopen",
                             side_effect=AssertionError("不应访问网络")):
            with self.assertRaises(PushError) as ctx:
                push_bundle(small, self.settings)
        message = str(ctx.exception)
        self.assertIn("估算", message)
        self.assertIn(str(body_size), message)
        self.assertIn(f"上限 {limit} 字节", message)

        with patch.object(push_mod, "MAX_IMPORT_BYTES", 64):
            with self.assertRaises(PushError) as ctx:
                build_bundle(self.paths, self.state, course_slug="demo-course")
        self.assertIn("上限 64 字节", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
