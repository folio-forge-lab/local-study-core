# -*- coding: utf-8 -*-
"""阶段 2.5 命令行入口。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..common.config import get, load_config, resolve_path
from ..common.logging import setup_console
from .bundle import ContextError, build_context


def main(argv: list[str] | None = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(
        prog="python -m src.context", description="阶段 2.5：本地上下文包")
    sub = parser.add_subparsers(dest="command")
    build = sub.add_parser("build", help="为单个会话生成 context_bundle.md")
    build.add_argument("session", help="会话目录，如 inbox/<session_id>")
    build.add_argument("--work-root", default="", help="中间产物根目录（默认取配置）")
    build.add_argument("--config", default="", help="本机配置文件路径")
    build.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args(argv)
    if args.command != "build":
        parser.print_help()
        return 2

    try:
        cfg = load_config(args.config or None)
        work_root = resolve_path(args.work_root) if args.work_root else \
            resolve_path(get(cfg, "preprocess.work_root", "work"))
        session = Path(args.session).expanduser().resolve()
        report = build_context(session, work_root / session.name, cfg)
    except (ContextError, OSError, ValueError) as exc:
        print(f"上下文生成失败：{exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"上下文包：{report['bundle']}")
        print(f"  ASR 行数：{report['stats']['speech_lines']}")
        print(f"  板书保留：{report['stats']['board_kept']} / {report['stats']['board_total']}")
        for warning in report["warnings"]:
            print(f"  警告：{warning}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
