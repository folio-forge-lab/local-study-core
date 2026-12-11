# -*- coding: utf-8 -*-
"""阶段 2 命令行入口：extract / doctor。"""
from __future__ import annotations

import argparse
import json
import sys

from ..common.config import load_config
from ..common.logging import setup_console
from .errors import PreprocessError
from .extract import extract_session


def _print_summary(report: dict) -> None:
    print(f"会话提取完成：{report['input']['video']}")
    print(f"  输出目录：{report['output']['directory']}")
    print(f"  转录片段：{report['stats']['transcript_segments']}")
    print(f"  关键帧数：{report['stats']['frame_count']}")
    if report.get("cache_hit"):
        print("  缓存命中：未重新转录")
    for warning in report.get("warnings", []):
        print(f"  警告：{warning}")


def main(argv: list[str] | None = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(
        prog="python -m src.preprocess",
        description="本地离线预处理：ASR + 关键帧 + OCR")
    sub = parser.add_subparsers(dest="command")

    extract_parser = sub.add_parser("extract", help="处理 inbox 中的单个会话")
    extract_parser.add_argument("session", help="会话目录，如 inbox/<session_id>")
    extract_parser.add_argument("--config", default="", help="本机配置文件路径")
    extract_parser.add_argument("--work-root", default="",
                                help="中间产物根目录（默认取配置 work_root）")
    extract_parser.add_argument("--force", action="store_true", help="忽略提取缓存")
    extract_parser.add_argument("--audio-only", action="store_true",
                                help="强制纯音频模式（跳过抽帧与 OCR）")
    extract_parser.add_argument("--keep-work", action="store_true",
                                help="保留 _transcribe_work / _frames_work")
    extract_parser.add_argument("--json", action="store_true", help="输出 JSON 报告")

    doctor_parser = sub.add_parser("doctor", help="探测本机工具链")
    doctor_parser.add_argument("--config", default="", help="本机配置文件路径")
    doctor_parser.add_argument("--json", action="store_true", help="输出 JSON")

    args = parser.parse_args(argv)
    if args.command == "doctor":
        from ..common import toolchain
        forwarded: list[str] = []
        if args.config:
            forwarded += ["--config", args.config]
        if args.json:
            forwarded.append("--json")
        return toolchain.main(forwarded)
    if args.command != "extract":
        parser.print_help()
        return 2

    try:
        cfg = load_config(args.config or None)
        report = extract_session(
            args.session, cfg,
            work_root=args.work_root or None,
            force=args.force,
            audio_only=True if args.audio_only else None,
            keep_work=True if args.keep_work else None,
        )
    except (PreprocessError, OSError, ValueError) as exc:
        print(f"提取失败：{exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_summary(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
