# -*- coding: utf-8 -*-
"""Agent 探测命令行：只读展示主/备/API 就绪状态。"""
from __future__ import annotations

import argparse
import json
import sys

from ..common.config import load_config
from ..common.logging import setup_console
from .detect import describe


def main(argv: list[str] | None = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(
        prog="python -m src.agent", description="CLI Agent 与 API 兜底探测")
    sub = parser.add_subparsers(dest="command")
    probe = sub.add_parser("probe", help="展示主/备/API 就绪状态")
    probe.add_argument("--config", default="", help="本机配置文件路径")
    probe.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)
    if args.command != "probe":
        parser.print_help()
        return 2
    cfg = load_config(args.config or None)
    report = describe(cfg)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"路由计划：{report['plan']}")
        for key in ("primary", "backup"):
            item = report[key]
            state = "就绪" if item["ready"] else ("未配置" if not item["configured"]
                                                  else f"不可用（{item['reason']}）")
            print(f"  {key}: {item['name'] or '-'} ｜ {state} ｜ {item['path'] or '-'}")
        api = report["api"]
        print(f"  api: {'就绪' if api['ready'] else '未启用' if not api['enabled'] else '缺少 ' + '、'.join(api['missing'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
