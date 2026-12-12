# -*- coding: utf-8 -*-
"""python -m src.studio：启动 Note Studio（默认 localhost:8768）。"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request

from ..common.logging import setup_console
from .config import StudioPaths
from .server import serve


def _check(port: int) -> int:
    url = f"http://localhost:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=1.5) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"未检测到 Note Studio（{url}）：{exc}")
        return 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("service") == "note-studio" else 1


def main(argv: list[str] | None = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(
        prog="python -m src.studio", description="Note Studio 图形工作台")
    parser.add_argument("--root", default="", help="仓库根目录（默认自动定位）")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--check", action="store_true",
                        help="仅检查该端口是否已有 Note Studio 在运行")
    args = parser.parse_args(argv)
    if args.check:
        return _check(args.port)
    paths = StudioPaths.from_root(args.root or None)
    return serve(paths, host=args.host, port=args.port)


if __name__ == "__main__":
    sys.exit(main())
