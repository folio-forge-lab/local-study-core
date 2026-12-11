# -*- coding: utf-8 -*-
"""课后任务 sidecar 命令行入口。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..common.config import get, load_config, resolve_path
from ..common.logging import setup_console
from .extract import extract_from_work, load_tasks


def main(argv: list[str] | None = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(
        prog="python -m src.tasks", description="静态课后任务 sidecar")
    sub = parser.add_subparsers(dest="command")
    run = sub.add_parser("extract", help="从逐字稿抽取课后任务")
    run.add_argument("session", help="会话目录，如 inbox/<session_id>")
    run.add_argument("--work-root", default="", help="中间产物根目录（默认取配置）")
    run.add_argument("--config", default="", help="本机配置文件路径")
    run.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)
    if args.command != "extract":
        parser.print_help()
        return 2

    cfg = load_config(args.config or None)
    work_root = resolve_path(args.work_root) if args.work_root else \
        resolve_path(get(cfg, "preprocess.work_root", "work"))
    session = Path(args.session).expanduser().resolve()
    meta = {}
    try:
        meta = json.loads((session / "meta.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        pass
    work = work_root / session.name
    if not (work / "transcript.json").is_file():
        print(f"缺少逐字稿：{work / 'transcript.json'}（请先完成阶段 2）", file=sys.stderr)
        return 1
    payload = extract_from_work(
        work, session_id=session.name,
        lecture_date=meta.get("lecture_date", ""),
        lecture_title=meta.get("title", ""))
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"任务数：{payload['task_count']}")
        for task in payload["tasks"]:
            print(f"  [{task['category']}] {task['title']} ｜ {task['timestamp']} ｜ "
                  f"置信度 {task['confidence']}")
        for warning in payload["warnings"]:
            print(f"  警告：{warning}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
