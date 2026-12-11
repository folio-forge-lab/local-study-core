# -*- coding: utf-8 -*-
"""阶段 5 命令行入口。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..common.config import get, load_config, resolve_path
from ..common.logging import setup_console
from ..synthesize.naming import sanitize
from .finalize import ArchiveError, archive_session


def _output_dir(args, session: Path) -> Path:
    if args.output_dir:
        return Path(args.output_dir).expanduser().resolve()
    output_root = resolve_path(args.output_root) if args.output_root else resolve_path("output")
    meta = {}
    try:
        meta = json.loads((session / "meta.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        pass
    prefix = args.prefix or sanitize(meta.get("notes_prefix") or "notes", max_len=16) or "notes"
    return output_root / prefix / session.name


def main(argv: list[str] | None = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(
        prog="python -m src.archive", description="阶段 5：归档与 session_manifest")
    sub = parser.add_subparsers(dest="command")
    run = sub.add_parser("run", help="归档单个会话")
    run.add_argument("session", help="会话目录，如 inbox/<session_id>")
    run.add_argument("--output-dir", default="", help="精确指定笔记输出目录")
    run.add_argument("--output-root", default="", help="笔记输出根目录（默认 output）")
    run.add_argument("--prefix", default="", help="输出前缀目录名")
    run.add_argument("--work-root", default="", help="中间产物根目录")
    run.add_argument("--config", default="", help="本机配置文件路径")
    run.add_argument("--no-quarantine", action="store_true", help="不移动源素材")
    run.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)
    if args.command != "run":
        parser.print_help()
        return 2

    session = Path(args.session).expanduser().resolve()
    cfg = load_config(args.config or None)
    work_root = resolve_path(args.work_root) if args.work_root else \
        resolve_path(get(cfg, "preprocess.work_root", "work"))
    out = _output_dir(args, session)
    try:
        report = archive_session(session, work_root / session.name, out, cfg,
                                 quarantine=False if args.no_quarantine else None)
    except (ArchiveError, OSError, ValueError) as exc:
        print(f"归档失败：{exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if report.get("skipped"):
            print(f"已归档，跳过：{report.get('reason')}")
        else:
            manifest = report["manifest"]
            print(f"归档完成：{report['manifest_path']}")
            print(f"  产物文件：{len(manifest['files'])}")
            print(f"  编译状态：{manifest['compile']['status']}")
            print(f"  任务数：{manifest['tasks']['count']}")
        for warning in report.get("warnings", []):
            print(f"  警告：{warning}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
