# -*- coding: utf-8 -*-
"""阶段 4 命令行入口。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..common.config import get, load_config, resolve_path
from ..common.logging import setup_console
from ..synthesize.naming import sanitize
from .compendium import CompendiumError, build_compendium
from .run import export_session
from .sanitizer import UnsafeTeX, sanitize_file


def _output_dir(args, cfg, session: Path) -> Path:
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
        prog="python -m src.export", description="阶段 4：TeX 编译与验收")
    sub = parser.add_subparsers(dest="command")

    run = sub.add_parser("run", help="编译单个会话的 TeX")
    run.add_argument("session", help="会话目录，如 inbox/<session_id>")
    run.add_argument("--output-dir", default="", help="精确指定笔记输出目录")
    run.add_argument("--output-root", default="", help="笔记输出根目录（默认 output）")
    run.add_argument("--prefix", default="", help="输出前缀目录名")
    run.add_argument("--stem", default="", help="指定 .tex 文件名（不含扩展名）")
    run.add_argument("--work-root", default="", help="中间产物根目录")
    run.add_argument("--config", default="", help="本机配置文件路径")
    run.add_argument("--json", action="store_true", help="输出 JSON")

    san = sub.add_parser("sanitize", help="只做 TeX 语法预清洗")
    san.add_argument("tex", help=".tex 路径")

    comp = sub.add_parser("compendium", help="生成跨讲全量合订本")
    comp.add_argument("--prefix", required=True, help="输出前缀目录名，如 LA")
    comp.add_argument("--output-root", default="", help="笔记输出根目录（默认 output）")
    comp.add_argument("--no-pdf", action="store_true", help="只生成 Markdown/TeX，不编译 PDF")
    comp.add_argument("--config", default="", help="本机配置文件路径")
    comp.add_argument("--json", action="store_true", help="输出 JSON")

    args = parser.parse_args(argv)
    if args.command == "sanitize":
        try:
            changed = sanitize_file(args.tex)
        except (OSError, UnicodeError, UnsafeTeX) as exc:
            print(f"清洗失败：{exc}", file=sys.stderr)
            return 1
        print("已修改" if changed else "无需修改")
        return 0
    if args.command == "compendium":
        cfg = load_config(args.config or None)
        output_root = resolve_path(args.output_root) if args.output_root \
            else resolve_path("output")
        try:
            report = build_compendium(args.prefix, output_root, cfg=cfg,
                                      build_pdf=not args.no_pdf)
        except (CompendiumError, OSError, ValueError) as exc:
            print(f"合订本失败：{exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            if report.get("locked"):
                print("合订本正在由另一个进程生成，本次跳过。")
            elif not report.get("ok"):
                print(f"合订本未生成：{report.get('reason')}")
            else:
                print(f"合订本完成：{report['prefix']}（{report['lectures']} 讲）")
                print(f"  目录：{report['outputs']['markdown']}")
                print(f"  编译：{report['compile']['status']}")
        for warning in report.get("warnings", []):
            print(f"  警告：{warning}")
        return 0 if report.get("ok") or report.get("locked") else 1
    if args.command != "run":
        parser.print_help()
        return 2

    session = Path(args.session).expanduser().resolve()
    cfg = load_config(args.config or None)
    work_root = resolve_path(args.work_root) if args.work_root else \
        resolve_path(get(cfg, "preprocess.work_root", "work"))
    out = _output_dir(args, cfg, session)
    if args.stem:
        tex = out / f"{args.stem}.tex"
    else:
        texes = sorted(out.glob("*.tex"))
        if len(texes) != 1:
            print(f"输出目录中应恰有一个 .tex，实际 {len(texes)} 个：{out}", file=sys.stderr)
            return 1
        tex = texes[0]
    report = export_session(tex, out, work_root / session.name, cfg)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"阶段 4：{report['status']}（PDF {report['pdf_bytes']} 字节）")
        print(f"  TeX 保留：{report['tex_path']}")
        print(f"  报告：{work_root / session.name / 'export_report.json'}")
        if report["error"]:
            print(f"  错误：{report['error']}")
        for warning in report["warnings"][:6]:
            print(f"  警告：{warning}")
    return 0 if report["ok"] or report["source_preserved"] else 1


if __name__ == "__main__":
    sys.exit(main())
