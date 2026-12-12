# -*- coding: utf-8 -*-
"""在 Windows 桌面生成 Note Studio 快捷方式（自定义图标 + pythonw 静默启动）。

用法：
    python create_shortcut.py
    python create_shortcut.py --name "Note Studio" --dry-run
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from src.studio.icon import ensure_icon

DEFAULT_NAME = "Note Studio"
DESCRIPTION = "Note Studio · 本地课程笔记工作台"


def repo_root() -> Path:
    return Path(__file__).resolve().parent


def pythonw_executable() -> Path:
    executable = Path(sys.executable)
    if executable.name.lower() == "pythonw.exe":
        return executable
    candidate = executable.with_name("pythonw.exe")
    return candidate if candidate.is_file() else executable


def desktop_dir() -> Path:
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            buffer = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_DESKTOPDIRECTORY = 0x10
            result = ctypes.windll.shell32.SHGetFolderPathW(  # type: ignore[attr-defined]
                None, 0x10, None, 0, buffer)
            if result == 0 and buffer.value:
                return Path(buffer.value)
        except Exception:  # noqa: BLE001 - 退回常见目录
            pass
    candidates = [
        Path.home() / "Desktop",
        Path.home() / "OneDrive" / "Desktop",
        Path.home() / "OneDrive" / "桌面",
        Path.home() / "桌面",
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return Path.home() / "Desktop"


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def build_shortcut_script(shortcut: str | Path, target: str | Path,
                          arguments: str, working_dir: str | Path,
                          icon: str | Path, description: str = DESCRIPTION
                          ) -> str:
    icon_value = f"{icon},0"
    return "\n".join([
        "$W = New-Object -ComObject WScript.Shell",
        f"$S = $W.CreateShortcut({_ps_quote(str(shortcut))})",
        f"$S.TargetPath = {_ps_quote(str(target))}",
        f"$S.Arguments = {_ps_quote(arguments)}",
        f"$S.WorkingDirectory = {_ps_quote(str(working_dir))}",
        f"$S.IconLocation = {_ps_quote(icon_value)}",
        f"$S.Description = {_ps_quote(description)}",
        "$S.Save()",
    ])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="create_shortcut.py",
                                     description="生成 Note Studio 桌面快捷方式")
    parser.add_argument("--name", default=DEFAULT_NAME)
    parser.add_argument("--icon", default="")
    parser.add_argument("--desktop", default="",
                        help="桌面目录（默认自动检测）")
    parser.add_argument("--dry-run", action="store_true",
                        help="只打印 PowerShell 脚本，不创建文件")
    args = parser.parse_args(argv)
    if os.name != "nt":
        print("该脚本用于生成 Windows .lnk 快捷方式；当前系统不是 Windows。",
              file=sys.stderr)
        return 2

    root = repo_root()
    launcher = root / "app_launcher.py"
    if not launcher.is_file():
        print(f"缺少启动器：{launcher}", file=sys.stderr)
        return 2
    icon = Path(args.icon) if args.icon else root / "assets" / "note_studio.ico"
    try:
        ensure_icon(icon)
    except OSError as exc:
        print(f"图标生成失败：{exc}", file=sys.stderr)
        return 2
    desktop = Path(args.desktop) if args.desktop else desktop_dir()
    desktop.mkdir(parents=True, exist_ok=True)
    name = args.name if args.name.lower().endswith(".lnk") else args.name + ".lnk"
    shortcut = desktop / name
    target = pythonw_executable()
    arguments = f'"{launcher}"'
    script = build_shortcut_script(shortcut, target, arguments, root, icon)
    if args.dry_run:
        print(script)
        return 0
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-Command", script],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if completed.returncode != 0:
        print("创建快捷方式失败：", file=sys.stderr)
        print(completed.stderr or completed.stdout, file=sys.stderr)
        return 1
    print(f"已创建桌面快捷方式：{shortcut}")
    print(f"目标：{target} \"{launcher}\"")
    return 0


if __name__ == "__main__":
    sys.exit(main())
