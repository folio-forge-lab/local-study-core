# -*- coding: utf-8 -*-
"""阶段 0–5 主 CLI：单会话运行与批量扫描。"""
from __future__ import annotations

import argparse
import json
import sys

from ..common.config import load_config, resolve_path
from ..common.logging import setup_console
from ..export.compendium import build_compendium
from .batch import batch_sessions
from .pipeline import run_session


def _print_session(report: dict) -> None:
    state = "成功" if report.get("ok") else "失败"
    if report.get("skipped"):
        state = "跳过"
    print(f"会话 {report.get('session_id')}：{state}")
    if report.get("reason"):
        print(f"  原因：{report['reason']}")
    for stage in report.get("stages", []):
        mark = "✔" if stage.get("ok") else "✘"
        extra = stage.get("status") or stage.get("task_count") or stage.get("stem") or ""
        print(f"  {mark} {stage['stage']} {extra}")
    compile_info = report.get("compile") or {}
    if compile_info:
        print(f"  编译：{compile_info.get('status')}（{compile_info.get('pdf_bytes')} 字节）")
    if report.get("manifest_path"):
        print(f"  归档清单：{report['manifest_path']}")
    compendium = report.get("compendium") or {}
    if compendium.get("ok"):
        print(f"  合订本：{compendium.get('prefix')}（{compendium.get('lectures')} 讲，"
              f"编译 {compendium.get('compile', {}).get('status')}）")
    elif compendium:
        print(f"  合订本：失败（{compendium.get('reason')}）")
    for warning in report.get("warnings", []):
        print(f"  警告：{warning}")


def _print_batch(report: dict) -> None:
    if report.get("locked"):
        print("已有批量任务在运行，本次退出。")
        return
    print(f"本批执行 {len(report['results'])} 个会话，"
          f"耗时 {report['elapsed_sec']} 秒。")
    for result in report["results"]:
        state = "成功" if result.get("ok") else "失败"
        print(f"  {result.get('session_id')}: {state}"
              + (f"（{result.get('reason')}）" if result.get("reason") else ""))
    for item in report["blocked"]:
        print(f"  阻断 {item['session_id']}：{item['reason']}")
    for item in report["skipped"]:
        print(f"  跳过 {item['session_id']}：{item['reason']}")
    if report["deferred"]:
        print("  留待下轮：" + "、".join(report["deferred"]))
    for compendium in report.get("compendiums", []):
        state = "成功" if compendium.get("ok") else "失败"
        print(f"  合订本 {compendium.get('prefix')}: {state}"
              + (f"（{compendium.get('reason')}）" if compendium.get("reason") else ""))


def main(argv: list[str] | None = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(
        prog="python -m src.session", description="阶段 0–5 全链路编排")
    sub = parser.add_subparsers(dest="command")

    run = sub.add_parser("run", help="运行单个会话")
    run.add_argument("session", help="会话目录，如 inbox/<session_id>")
    run.add_argument("--config", default="", help="本机配置文件路径")
    run.add_argument("--work-root", default="", help="中间产物根目录")
    run.add_argument("--output-root", default="", help="笔记输出根目录")
    run.add_argument("--force", action="store_true", help="忽略提取缓存")
    run.add_argument("--audio-only", action="store_true", help="强制纯音频链路")
    run.add_argument("--no-quarantine", action="store_true", help="不移动源素材")
    run.add_argument("--build-compendium", action="store_true",
                     help="归档后覆盖更新本前缀合订本")
    run.add_argument("--json", action="store_true", help="输出 JSON")

    batch = sub.add_parser("batch", help="扫描 inbox/ 批量运行")
    batch.add_argument("--config", default="", help="本机配置文件路径")
    batch.add_argument("--inbox", default="", help="inbox 根目录")
    batch.add_argument("--work-root", default="", help="中间产物根目录")
    batch.add_argument("--output-root", default="", help="笔记输出根目录")
    batch.add_argument("--max-sessions", type=int, default=None, help="单轮会话上限")
    batch.add_argument("--budget-minutes", type=int, default=None, help="墙钟预算（分钟）")
    batch.add_argument("--oldest-first", action="store_true", help="按课节日期从早到晚")
    batch.add_argument("--force", action="store_true", help="忽略缓存与已处理状态")
    batch.add_argument("--no-quarantine", action="store_true", help="不移动源素材")
    batch.add_argument("--build-compendium", action="store_true",
                       help="批量归档后按前缀覆盖更新合订本")
    batch.add_argument("--json", action="store_true", help="输出 JSON")

    args = parser.parse_args(argv)
    if args.command not in ("run", "batch"):
        parser.print_help()
        return 2
    cfg = load_config(args.config or None)
    if args.command == "run":
        report = run_session(
            args.session, cfg,
            work_root=args.work_root or None,
            output_root=args.output_root or None,
            force=args.force,
            audio_only=True if args.audio_only else None,
            quarantine=False if args.no_quarantine else None)
        if args.build_compendium and report.get("ok") and report.get("prefix"):
            out_root = resolve_path(args.output_root) if args.output_root \
                else resolve_path("output")
            try:
                report["compendium"] = build_compendium(
                    report["prefix"], out_root, cfg=cfg)
            except Exception as exc:  # noqa: BLE001
                report["compendium"] = {
                    "ok": False, "prefix": report.get("prefix"),
                    "reason": f"{type(exc).__name__}: {exc}"[:300]}
    else:
        report = batch_sessions(
            cfg,
            inbox_root=args.inbox or None,
            work_root=args.work_root or None,
            output_root=args.output_root or None,
            max_sessions=args.max_sessions,
            budget_minutes=args.budget_minutes,
            oldest_first=args.oldest_first,
            force=args.force,
            quarantine=False if args.no_quarantine else None,
            build_compendium=args.build_compendium)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_session(report) if args.command == "run" else _print_batch(report)
    if args.command == "run":
        return 0 if report.get("ok") or report.get("locked") else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
