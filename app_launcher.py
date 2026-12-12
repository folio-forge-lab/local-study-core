# -*- coding: utf-8 -*-
"""Note Studio 无黑框启动器（配合 pythonw.exe 使用）。

行为：
1. 默认在 ``localhost:8768`` 启动 Note Studio；端口已有本服务则直接复用；
2. 用系统 Edge / Chrome 的 ``--app`` 模式打开独立窗口（无地址栏、无标签页）；
3. 浏览器窗口关闭后，优雅停止后台 HTTP 服务；
4. 首次运行自动补齐 ``.env`` 与 ``config/config.local.json``（已存在则不动）。

用法：
    pythonw app_launcher.py               # 正常桌面启动
    python app_launcher.py --no-browser   # 仅启动服务（调试）
    python app_launcher.py --check        # 仅检查 8768 是否在运行
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

HOST = "localhost"
DEFAULT_PORT = 8768
WINDOW_SIZE = "1180,780"


def repo_root() -> Path:
    return Path(__file__).resolve().parent


def health(port: int = DEFAULT_PORT) -> dict | None:
    url = f"http://{HOST}:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=0.8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - 健康检查失败只表示未就绪
        return None
    return payload if isinstance(payload, dict) else None


def studio_running(port: int = DEFAULT_PORT) -> bool:
    payload = health(port)
    return bool(payload and payload.get("service") == "note-studio")


def port_open(port: int = DEFAULT_PORT) -> bool:
    try:
        with socket.create_connection((HOST, int(port)), timeout=0.5):
            return True
    except OSError:
        return False


def wait_healthy(port: int = DEFAULT_PORT, timeout: float = 6.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if studio_running(port):
            return True
        time.sleep(0.15)
    return False


def _windows_browser_candidates() -> list[Path]:
    roots = []
    for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        value = os.environ.get(env)
        if value:
            roots.append(Path(value))
    candidates = []
    for root in roots:
        candidates += [
            root / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            root / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
    return candidates


def find_browser() -> Path | None:
    if os.name == "nt":
        for candidate in _windows_browser_candidates():
            if candidate.is_file():
                return candidate
        return None
    if sys.platform == "darwin":
        for raw in ("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"):
            path = Path(raw)
            if path.is_file():
                return path
        return None
    for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def build_browser_command(browser: str | Path, url: str, profile_dir: str | Path,
                          window_size: str = WINDOW_SIZE) -> list[str]:
    return [
        str(browser),
        f"--app={url}",
        f"--window-size={window_size}",
        f"--user-data-dir={Path(profile_dir)}",
        "--no-first-run",
        "--no-default-browser-check",
    ]


def open_app_window(browser: str | Path, url: str, profile_dir: str | Path
                    ) -> subprocess.Popen | None:
    try:
        return subprocess.Popen(
            build_browser_command(browser, url, profile_dir),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL)
    except OSError:
        return None


def ensure_local_config(root: Path) -> list[str]:
    created = []
    env_file = root / ".env"
    env_example = root / ".env.example"
    if not env_file.is_file() and env_example.is_file():
        shutil.copyfile(env_example, env_file)
        created.append(".env")
    config_dir = root / "config"
    local_config = config_dir / "config.local.json"
    example = config_dir / "config.example.json"
    if not local_config.is_file() and example.is_file():
        config_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(example, local_config)
        created.append("config/config.local.json")
    (root / "inbox").mkdir(parents=True, exist_ok=True)
    (root / "state" / "studio").mkdir(parents=True, exist_ok=True)
    return created


def _fatal(message: str) -> None:
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(  # type: ignore[attr-defined]
                None, message, "Note Studio", 0x10)
            return
        except Exception:  # noqa: BLE001
            pass
    print(message, file=sys.stderr)


def _open_external(url: str, browser: Path | None, profile: Path
                   ) -> subprocess.Popen | None:
    if browser is not None:
        process = open_app_window(browser, url, profile)
        if process is not None:
            return process
    webbrowser.open(url)
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app_launcher.py",
                                     description="Note Studio 桌面启动器")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true",
                        help="只启动后台服务，不打开应用窗口")
    parser.add_argument("--check", action="store_true",
                        help="仅检查端口健康状态")
    args = parser.parse_args(argv)

    root = repo_root()
    port = int(args.port)
    if args.check:
        payload = health(port)
        print(json.dumps(payload or {"ok": False}, ensure_ascii=False, indent=2))
        return 0 if payload and payload.get("service") == "note-studio" else 1

    created = ensure_local_config(root)
    url = f"http://{HOST}:{port}/"
    profile = root / "state" / "studio" / "browser-profile"

    if studio_running(port):
        if not args.no_browser:
            _open_external(url, find_browser(), profile)
        return 0
    if port_open(port):
        _fatal(f"端口 {port} 被其他程序占用，Note Studio 未能启动。")
        return 2

    from src.studio.server import create_studio_server  # 延迟导入，失败可提示

    try:
        server = create_studio_server(root, host=HOST, port=port)
    except OSError as exc:
        if studio_running(port):
            if not args.no_browser:
                _open_external(url, find_browser(), profile)
            return 0
        _fatal(f"无法监听 {HOST}:{port}：{exc}")
        return 2

    pid_path = root / "state" / "studio" / "launcher.pid"
    pid_path.parent.mkdir(parents=True, exist_ok=True)
    pid_path.write_text(str(os.getpid()), encoding="utf-8")

    if args.no_browser:
        try:
            print(f"Note Studio：{url}（Ctrl+C 停止）")
            if created:
                print("已创建本机配置：" + "、".join(created))
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.shutdown()
            server.server_close()
            pid_path.unlink(missing_ok=True)
        return 0

    thread = threading.Thread(target=server.serve_forever,
                              name="note-studio-http", daemon=True)
    thread.start()
    if not wait_healthy(port):
        server.shutdown()
        server.server_close()
        pid_path.unlink(missing_ok=True)
        _fatal("Note Studio 启动后未通过健康检查，请检查 Python 环境。")
        return 2

    window = _open_external(url, find_browser(), profile)
    try:
        if window is not None:
            window.wait()
        else:
            # 没有可用的 Chromium 浏览器时退回默认浏览器，无法感知关闭事件；
            # 保持服务运行，直到用户手动结束进程。
            while True:
                time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        pid_path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
