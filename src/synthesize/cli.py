# -*- coding: utf-8 -*-
"""阶段 3 命令行入口。"""
from __future__ import annotations

import argparse
import json
import sys

from ..common.config import load_config
from ..common.logging import setup_console
from .run import SynthesizeError, synthesize_session


def main(argv: list[str] | None = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(
        prog="python -m src.synthesize", description="阶段 3：笔记合成与交付校验")
    sub = parser.add_subparsers(dest="command")
    run = sub.add_parser("run", help="为单个会话装配提示词并调用 Agent")
    run.add_argument("session", help="会话目录，如 inbox/<session_id>")
    run.add_argument("--work-root", default="", help="中间产物根目录")
    run.add_argument("--output-root", default="", help="笔记输出根目录")
    run.add_argument("--config", default="", help="本机配置文件路径")
    run.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args(argv)
    if args.command != "run":
        parser.print_help()
        return 2
    try:
        cfg = load_config(args.config or None)
        report = synthesize_session(
            args.session, cfg,
            work_root=args.work_root or None,
            output_root=args.output_root or None)
    except (SynthesizeError, OSError, ValueError) as exc:
        print(f"合成失败：{exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        state = "成功" if report.get("ok") else f"失败（{report.get('reason', '结构校验未通过')}）"
        print(f"阶段 3 {state}：{report.get('stem')}")
        print(f"  Markdown：{report.get('markdown_path')}")
        print(f"  TeX：{report.get('tex_path')}")
        for name, passed in (report.get("checks") or {}).items():
            print(f"  {'✔' if passed else '✘'} {name}")
        for warning in report.get("warnings", []):
            print(f"  警告：{warning}")
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
