# -*- coding: utf-8 -*-
"""本机工具链探测：Python / FFmpeg / whisper.cpp / RapidOCR / Poppler / XeLaTeX。

只读探测，不安装、不修改 PATH。Windows 上自动识别并跳过
应用商店的 WindowsApps 占位解释器。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

from .config import get, load_config, repo_root, resolve_path
from .logging import setup_console

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MIN_PYTHON = (3, 10)


@dataclass
class ToolInfo:
    name: str
    found: bool = False
    ok: bool = False
    source: str = ""
    version: str = ""
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def is_windowsapps_stub(path: str | Path) -> bool:
    """判断是否为应用商店占位符（运行会拉起商店或直接失败）。"""
    text = str(path).replace("\\", "/").lower()
    return "/windowsapps/" in text


def _first_line(text: str, limit: int = 160) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return ""


def _run(argv: Sequence[str], timeout: int = 20) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(
            [str(item) for item in argv], timeout=timeout,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, creationflags=_CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None


def _with_exe(path: Path) -> Iterable[Path]:
    yield path
    if os.name == "nt" and path.suffix.lower() != ".exe":
        yield path.with_suffix(".exe")


def locate_executable(value: str | Path | None, root: Path | None = None) -> Path | None:
    """定位可执行文件：绝对/相对路径优先，其次按名字查 PATH。"""
    if value is None or str(value).strip() == "":
        return None
    raw = str(value).strip()
    base = root or repo_root()
    candidate = Path(os.path.expandvars(raw)).expanduser()
    if not candidate.is_absolute():
        candidate = base / candidate
    for item in _with_exe(candidate):
        if item.is_file():
            return item.resolve()
    found = shutil.which(raw)
    if not found and not any(sep in raw for sep in ("/", "\\")):
        found = shutil.which(Path(raw).name)
    return Path(found).resolve() if found else None


def _probe_path(name: str, path: Path, version_args: Sequence[str],
                timeout: int = 20) -> ToolInfo:
    info = ToolInfo(name=name, found=True, source=str(path))
    cp = _run([str(path), *version_args], timeout=timeout)
    if cp is None:
        info.detail = "无法启动（可能缺少运行库或权限不足）"
        return info
    text = (cp.stdout or b"").decode("utf-8", "replace") + "\n" + \
           (cp.stderr or b"").decode("utf-8", "replace")
    info.version = _first_line(text)
    info.ok = cp.returncode == 0 or bool(info.version)
    if not info.ok:
        info.detail = f"探测命令退出码 {cp.returncode}"
    return info


def probe_python(configured: str = "") -> ToolInfo:
    entries: list[tuple[str, tuple[str, ...]]] = []

    def add(raw: str, prefix: tuple[str, ...] = ()) -> None:
        if raw:
            entries.append((str(raw), prefix))

    add(configured)
    add(sys.executable)
    add(shutil.which("python") or "")
    add(shutil.which("python3") or "")
    launcher = shutil.which("py")
    if launcher:
        add(launcher, ("-3",))

    script = ("import sys; print(sys.executable); "
              "print('%d.%d.%d' % sys.version_info[:3])")
    skipped: list[str] = []
    seen: set[tuple[str, tuple[str, ...]]] = set()
    for raw, prefix in entries:
        path = Path(os.path.expandvars(raw)).expanduser()
        if not path.is_file():
            continue
        if is_windowsapps_stub(path):
            skipped.append(path.name)
            continue
        key = (str(path), prefix)
        if key in seen:
            continue
        seen.add(key)
        cp = _run([str(path), *prefix, "-I", "-B", "-c", script], timeout=20)
        if cp is None or cp.returncode != 0:
            continue
        lines = [line.strip() for line in
                 (cp.stdout or b"").decode("utf-8", "replace").splitlines() if line.strip()]
        if len(lines) < 2:
            continue
        executable, version = lines[-2], lines[-1]
        digits = tuple(int(part) for part in version.split(".") if part.isdigit())
        ok = digits[:2] >= MIN_PYTHON
        source = executable if Path(executable).is_file() else str(path.resolve())
        return ToolInfo(name="python", found=True, ok=ok, source=source, version=version,
                        detail="" if ok else
                        f"版本过低，需要 >= {MIN_PYTHON[0]}.{MIN_PYTHON[1]}")
    detail = "未找到真实 Python 解释器"
    if skipped:
        detail += f"（已跳过 WindowsApps 占位符：{', '.join(skipped)}）"
    detail += "；可尝试 py -3 或安装独立发行版"
    return ToolInfo(name="python", detail=detail)


def probe_executable(name: str, configured: str = "", env_var: str = "",
                     which_names: Sequence[str] = (), version_args: Sequence[str] = ("-version",),
                     fallbacks: Sequence[str | Path] = (), timeout: int = 20) -> ToolInfo:
    tried: list[str] = []
    candidates: list[str | Path] = []
    if configured:
        candidates.append(configured)
    if env_var and os.environ.get(env_var):
        candidates.append(os.environ[env_var])
    candidates.extend(fallbacks)
    for item in candidates:
        path = locate_executable(item)
        if path is None:
            tried.append(str(item))
            continue
        info = _probe_path(name, path, version_args, timeout=timeout)
        if info.ok:
            return info
        tried.append(f"{path}（{info.detail or '探测失败'}）")
    for which_name in which_names:
        path = locate_executable(which_name)
        if path is None:
            tried.append(which_name)
            continue
        info = _probe_path(name, path, version_args, timeout=timeout)
        if info.ok:
            return info
        tried.append(f"{path}（{info.detail or '探测失败'}）")
    detail = "未找到可执行文件"
    if tried:
        detail += "；已尝试：" + "，".join(tried[:6])
    return ToolInfo(name=name, detail=detail)


def _winget_ffmpeg(kind: str) -> list[str]:
    base = os.environ.get("LOCALAPPDATA")
    if os.name != "nt" or not base:
        return []
    root = Path(base) / "Microsoft" / "WinGet" / "Packages"
    if not root.is_dir():
        return []
    exe = f"{kind}.exe"
    return [str(path) for path in root.glob(f"Gyan.FFmpeg*/**/bin/{exe}")]


def _whisper_fallbacks() -> list[str]:
    exe = "whisper-cli.exe" if os.name == "nt" else "whisper-cli"
    root = repo_root()
    home = Path.home()
    return [
        str(root / "_tools" / "whisper.cpp" / "bin" / exe),
        str(home / "whisper.cpp" / "build" / "bin" / exe),
        str(home / "whisper.cpp" / "build" / "bin" / "Release" / exe),
    ]


def xelatex_fallbacks() -> list[str]:
    """常见 TeX 发行版默认安装位置；只用环境变量 / 家目录 / 系统盘，不写死用户名与盘符。"""
    home = Path.home()
    out: list[str] = []
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        roaming = os.environ.get("APPDATA")
        if local:
            base = Path(local)
            out += [
                str(base / "Programs" / "MiKTeX" / "miktex" / "bin" / "x64" / "xelatex.exe"),
                str(base / "Programs" / "MiKTeX" / "miktex" / "bin" / "xelatex.exe"),
                str(base / "TinyTeX" / "bin" / "windows" / "xelatex.exe"),
            ]
        if roaming:
            base = Path(roaming)
            out += [
                str(base / "MiKTeX" / "miktex" / "bin" / "x64" / "xelatex.exe"),
                str(base / "TinyTeX" / "bin" / "windows" / "xelatex.exe"),
            ]
        out += [
            str(home / ".TinyTeX" / "bin" / "windows" / "xelatex.exe"),
            str(repo_root() / "_tools" / "miktex" / "texmfs" / "install" /
                "miktex" / "bin" / "x64" / "xelatex.exe"),
        ]
        system_drive = os.environ.get("SystemDrive")
        if system_drive:
            texlive = Path(f"{system_drive}/texlive")
            if texlive.is_dir():
                out.extend(str(p) for p in texlive.glob("*/bin/windows/xelatex.exe"))
        for key in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
            value = os.environ.get(key)
            if value:
                texlive = Path(value) / "texlive"
                if texlive.is_dir():
                    out.extend(str(p) for p in texlive.glob("*/bin/windows/xelatex.exe"))
    elif sys.platform == "darwin":
        out += ["/Library/TeX/texbin/xelatex", "/usr/local/bin/xelatex",
                str(home / "Library" / "TinyTeX" / "bin" / "universal-darwin" / "xelatex")]
        texlive = Path("/usr/local/texlive")
        if texlive.is_dir():
            out.extend(str(p) for p in texlive.glob("*/bin/universal-darwin/xelatex"))
    else:
        out += ["/usr/bin/xelatex", "/usr/local/bin/xelatex",
                str(home / "bin" / "xelatex")]
        texlive = Path("/usr/local/texlive")
        if texlive.is_dir():
            out.extend(str(p) for p in texlive.glob("*/bin/*/xelatex"))
        tiny = home / ".TinyTeX" / "bin"
        if tiny.is_dir():
            out.extend(str(p) for p in tiny.glob("*/xelatex"))
    return out


def locate_xelatex(cfg: dict[str, Any] | None = None) -> Path | None:
    """按 配置 → LOCAL_STUDY_XELATEX → 常见发行版目录 → PATH 的顺序定位 XeLaTeX。"""
    cfg = cfg or {}
    configured = str(get(cfg, "paths.xelatex", "") or "").strip()
    candidates: list[str] = []
    if configured:
        candidates.append(configured)
    env_value = os.environ.get("LOCAL_STUDY_XELATEX", "")
    if env_value:
        candidates.append(env_value)
    candidates.extend(xelatex_fallbacks())
    candidates.append("xelatex")
    for item in candidates:
        found = locate_executable(item)
        if found:
            return found
    return None


def probe_rapidocr() -> ToolInfo:
    spec = importlib.util.find_spec("rapidocr_onnxruntime")
    if spec is None:
        return ToolInfo(name="rapidocr", detail="未安装 rapidocr_onnxruntime")
    version = ""
    try:
        from importlib import metadata
        version = metadata.version("rapidocr-onnxruntime")
    except Exception:  # noqa: BLE001
        pass
    return ToolInfo(name="rapidocr", found=True, ok=True,
                    source=str(getattr(spec, "origin", "") or ""), version=version)


def _probe_model(name: str, configured: str, required: bool) -> ToolInfo:
    path = resolve_path(configured)
    if path is None:
        return ToolInfo(name=name, ok=not required,
                        detail="未配置" if required else "未配置（可选）")
    if path.is_file():
        return ToolInfo(name=name, found=True, ok=True, source=str(path))
    return ToolInfo(name=name, source=str(path), detail="文件不存在")


def probe_all(cfg: dict[str, Any] | None = None) -> dict[str, ToolInfo]:
    cfg = cfg or load_config()
    paths = get(cfg, "paths", {}) or {}

    ffmpeg = probe_executable("ffmpeg", paths.get("ffmpeg", ""),
                              "LOCAL_STUDY_FFMPEG", ("ffmpeg",),
                              ("-version",), _winget_ffmpeg("ffmpeg"))
    ffprobe = probe_executable("ffprobe", paths.get("ffprobe", ""),
                               "LOCAL_STUDY_FFPROBE", ("ffprobe",),
                               ("-version",), _winget_ffmpeg("ffprobe"))
    whisper = probe_executable("whisper_cli", paths.get("whisper_cli", ""),
                               "LOCAL_STUDY_WHISPER_CLI", ("whisper-cli",),
                               ("--help",), _whisper_fallbacks(), timeout=30)

    poppler_bin = paths.get("poppler_bin", "")
    pdftotext_configured = ""
    pdftoppm_configured = ""
    if poppler_bin:
        base = resolve_path(poppler_bin)
        if base:
            pdftotext_configured = str(base / ("pdftotext.exe" if os.name == "nt" else "pdftotext"))
            pdftoppm_configured = str(base / ("pdftoppm.exe" if os.name == "nt" else "pdftoppm"))
    return {
        "python": probe_python(os.environ.get("LOCAL_STUDY_PYTHON", "")),
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "whisper_cli": whisper,
        "whisper_model": _probe_model("whisper_model", paths.get("whisper_model", ""), True),
        "whisper_vad_model": _probe_model("whisper_vad_model",
                                          paths.get("whisper_vad_model", ""), False),
        "rapidocr": probe_rapidocr(),
        "pdftotext": probe_executable("pdftotext", pdftotext_configured, "",
                                      ("pdftotext",), ("-v",)),
        "pdftoppm": probe_executable("pdftoppm", pdftoppm_configured, "",
                                     ("pdftoppm",), ("-v",)),
        "xelatex": probe_executable("xelatex", paths.get("xelatex", ""),
                                    "LOCAL_STUDY_XELATEX", ("xelatex",),
                                    ("-version",), xelatex_fallbacks()),
    }


def _print_table(report: dict[str, Any]) -> None:
    print(f"{'工具':<20} {'状态':<6} {'来源/说明'}")
    print("-" * 78)
    for name, info in report.items():
        if info["ok"]:
            state = "OK"
        elif info["found"]:
            state = "WARN"
        else:
            state = "MISS"
        note = info["source"] or info["detail"]
        print(f"{name:<20} {state:<6} {note}")
    critical = ("python", "ffmpeg", "ffprobe", "whisper_cli", "whisper_model")
    missing = [name for name in critical if not report[name]["ok"]]
    optional = [name for name in ("rapidocr", "pdftotext", "pdftoppm", "xelatex",
                                  "whisper_vad_model")
                if not report[name]["ok"]]
    print()
    if missing:
        print("关键能力缺失：" + "，".join(missing))
    if optional:
        print("可选能力缺失：" + "，".join(optional))


def main(argv: list[str] | None = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="本机工具链探测")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--strict", action="store_true", help="关键能力缺失时返回非零")
    parser.add_argument("--config", default="", help="本机配置文件路径")
    args = parser.parse_args(argv)

    cfg = load_config(args.config or None)
    tools = probe_all(cfg)
    report = {name: info.as_dict() for name, info in tools.items()}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_table(report)
    critical = ("python", "ffmpeg", "ffprobe", "whisper_cli", "whisper_model")
    if not report["python"]["ok"]:
        return 1
    if args.strict and any(not report[name]["ok"] for name in critical):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
