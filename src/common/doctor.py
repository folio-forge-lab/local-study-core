# -*- coding: utf-8 -*-
"""一键环境体检：Python / 媒体工具 / 转写 / OCR / PDF / TeX / 中文字体 / Agent。

用法：
    python -m src.common.doctor [--json] [--strict] [--config PATH]

退出码：
    默认：只要诊断报告成功生成就返回 0（缺失工具不算进程错误）；
    --strict：存在阻断项时返回 1，用于部署验收门禁。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from .config import get, load_config
from .logging import setup_console
from .toolchain import ToolInfo, locate_executable, probe_all

ERROR = "error"
WARNING = "warning"

HINTS = {
    "python": "安装 Python 3.10+，并用 LOCAL_STUDY_PYTHON 指向真实解释器（避开 WindowsApps 占位符）。",
    "ffmpeg": "安装 FFmpeg（如 winget install Gyan.FFmpeg），或配置 LOCAL_STUDY_FFMPEG。",
    "ffprobe": "安装 FFmpeg（含 ffprobe），或配置 LOCAL_STUDY_FFPROBE。",
    "whisper_cli": "安装 whisper.cpp，并配置 LOCAL_STUDY_WHISPER_CLI。",
    "whisper_model": "准备 ggml/gguf 模型文件，并配置 LOCAL_STUDY_WHISPER_MODEL。",
    "whisper_vad_model": "可选：配置 LOCAL_STUDY_WHISPER_VAD；缺失时会自动关闭 VAD。",
    "rapidocr": "视频模式需要：pip install rapidocr-onnxruntime；纯音频可不装。",
    "pdftotext": "安装 Poppler，并配置 LOCAL_STUDY_POPPLER_BIN（指向 bin 目录）。",
    "pdftoppm": "安装 Poppler（含 pdftoppm），用于扫描版 PDF 的按页 OCR。",
    "xelatex": "安装含 XeLaTeX 的 TeX 发行版，并配置 LOCAL_STUDY_XELATEX。",
    "cjk_fonts": "安装常见中文字体（微软雅黑 / 宋体 / 思源黑体等），确保 PDF 中文正常。",
    "agent": "配置 agents.primary / agents.backup（任意 CLI），或在显式启用后配置 OpenAI 兼容 API 兜底。",
}

SEVERITY = {
    "python": ERROR,
    "ffmpeg": ERROR,
    "ffprobe": ERROR,
    "whisper_cli": ERROR,
    "whisper_model": ERROR,
    "whisper_vad_model": WARNING,
    "rapidocr": WARNING,
    "pdftotext": WARNING,
    "pdftoppm": WARNING,
    "xelatex": WARNING,
    "cjk_fonts": WARNING,
    "agent": ERROR,
}

_CJK_FONT_FILES = (
    "msyh.ttc", "msyh.ttf", "msyhbd.ttc", "simsun.ttc", "simhei.ttf",
    "Deng.ttf", "DengXian.ttf", "msjh.ttc", "NotoSansCJK-Regular.ttc",
)
_CJK_FONT_PATHS = (
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
)


def probe_cjk_fonts() -> ToolInfo:
    found: list[str] = []
    if os.name == "nt":
        windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
        fonts = Path(windir) / "Fonts"
        if fonts.is_dir():
            found = [name for name in _CJK_FONT_FILES if (fonts / name).is_file()]
    else:
        for raw in _CJK_FONT_PATHS:
            if Path(raw).is_file():
                found.append(Path(raw).name)
    if not found:
        tool = locate_executable("fc-list")
        if tool:
            try:
                cp = subprocess.run([str(tool), ":lang=zh"], timeout=10,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    stdin=subprocess.DEVNULL)
                names = (cp.stdout or b"").decode("utf-8", "replace").splitlines()
                if names:
                    return ToolInfo(name="cjk_fonts", found=True, ok=True,
                                    source="，".join(names[:3]), version=f"{len(names)} 款")
            except (OSError, subprocess.SubprocessError):
                pass
    return ToolInfo(
        name="cjk_fonts", found=bool(found), ok=bool(found),
        source="，".join(found[:4]),
        detail="" if found else "未找到常见中文字体")


def _slot_status(cfg: Mapping[str, Any], key: str) -> dict[str, Any]:
    slot = get(cfg, f"agents.{key}", {}) or {}
    executable = str(slot.get("executable") or "").strip()
    name = str(slot.get("name") or "").strip()
    target = executable or name
    path = locate_executable(target) if target else None
    args = slot.get("args") or []
    reason = ""
    if not target:
        reason = "未配置"
    elif not path:
        reason = "可执行文件不存在"
    elif not args:
        reason = "args 为空"
    return {
        "configured": bool(target),
        "found": bool(path),
        "ok": bool(path and args),
        "name": name,
        "source": str(path or ""),
        "args_configured": bool(args),
        "detail": reason,
    }


def _api_status(cfg: Mapping[str, Any]) -> dict[str, Any]:
    api = get(cfg, "agents.api", {}) or {}
    enabled = bool(api.get("enabled"))
    base_url = str(api.get("base_url") or "").strip()
    model = str(api.get("model") or "").strip()
    key_env = str(api.get("api_key_env") or "LOCAL_STUDY_API_KEY").strip()
    key_present = bool(os.environ.get(key_env, "").strip())
    missing = []
    if not base_url:
        missing.append("base_url")
    if not model:
        missing.append("model")
    if not key_present:
        missing.append(key_env)
    ready = enabled and not missing
    return {
        "enabled": enabled,
        "ready": ready,
        "base_url": base_url,
        "model": model,
        "api_key_env": key_env,
        "api_key_present": key_present,
        "missing": missing,
        "detail": ("就绪" if ready else
                   ("未启用" if not enabled else "缺少：" + "、".join(missing))),
    }


def _agent_check(cfg: Mapping[str, Any]) -> dict[str, Any]:
    primary = _slot_status(cfg, "primary")
    backup = _slot_status(cfg, "backup")
    api = _api_status(cfg)
    ready = primary["ok"] or backup["ok"] or api["ready"]
    detail = []
    if primary["ok"]:
        detail.append("主用 CLI 就绪")
    if backup["ok"]:
        detail.append("备用 CLI 就绪")
    if api["ready"]:
        detail.append("API 兜底就绪")
    return {
        "name": "agent", "found": primary["found"] or backup["found"],
        "ok": ready, "source": primary["source"] or backup["source"],
        "detail": "；".join(detail) or "没有可用的 CLI Agent，也未启用 API 兜底",
        "primary": primary, "backup": backup, "api": api,
    }


def _check_entry(info: ToolInfo | dict[str, Any], name: str) -> dict[str, Any]:
    data = info.as_dict() if isinstance(info, ToolInfo) else dict(info)
    severity = SEVERITY.get(name, WARNING)
    data["severity"] = severity
    data["hint"] = "" if data.get("ok") else HINTS.get(name, "")
    return data


def run_doctor(cfg: Mapping[str, Any] | None = None, *,
               tools: Mapping[str, ToolInfo] | None = None,
               fonts: ToolInfo | None = None,
               agent: Mapping[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    tools = tools or probe_all(cfg)
    checks: dict[str, Any] = {}
    for name in ("python", "ffmpeg", "ffprobe", "whisper_cli", "whisper_model",
                 "whisper_vad_model", "rapidocr", "pdftotext", "pdftoppm", "xelatex"):
        checks[name] = _check_entry(tools[name], name)
    checks["cjk_fonts"] = _check_entry(fonts or probe_cjk_fonts(), "cjk_fonts")
    checks["agent"] = _check_entry(dict(agent) if agent else _agent_check(cfg), "agent")

    errors = [name for name, item in checks.items()
              if item["severity"] == ERROR and not item["ok"]]
    warnings = [name for name, item in checks.items()
                if item["severity"] == WARNING and not item["ok"]]
    return {
        "ok": not errors,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
        "hints": {name: checks[name]["hint"] for name in errors + warnings
                  if checks[name]["hint"]},
    }


def _print_report(report: Mapping[str, Any]) -> None:
    print(f"{'检查项':<18} {'状态':<6} 说明 / 修复提示")
    print("-" * 86)
    for name, item in report["checks"].items():
        if item["ok"]:
            state = "OK"
        elif item["severity"] == ERROR:
            state = "FAIL"
        else:
            state = "WARN"
        note = item.get("source") or item.get("detail") or ""
        print(f"{name:<18} {state:<6} {note}")
        if not item["ok"] and item.get("hint"):
            print(f"{'':<18} {'':<6} → {item['hint']}")
    print()
    if report["errors"]:
        print("阻断项：" + "，".join(report["errors"]))
    if report["warnings"]:
        print("警告项：" + "，".join(report["warnings"]))
    print("结论：" + ("环境满足当前阶段要求。" if report["ok"]
                      else "存在阻断项，请按提示修复后重跑。"))


def main(argv: list[str] | None = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="一键环境体检")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    parser.add_argument("--strict", action="store_true",
                        help="存在阻断项时返回非零（验收门禁）")
    parser.add_argument("--config", default="", help="本机配置文件路径")
    args = parser.parse_args(argv)
    cfg = load_config(args.config or None)
    report = run_doctor(cfg)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_report(report)
    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
