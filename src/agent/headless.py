# -*- coding: utf-8 -*-
"""无头 CLI 调用器：stdin / {prompt_file}、进程树超时清理、失败分类。"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Mapping

from .classify import classify_cli, strip_ansi
from .detect import Slot

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HOST_STRIP_KEYS = (
    "QODER_AGENT_SDK_ENTRYPOINT",
    "QODER_SDK_ACCESS_TOKEN",
    "QODER_CLIENT_TYPE",
    "QODERCN_CLIENT_TYPE",
    "QODER_CLI_OPERATIONAL_ACTIVITY_SOURCE",
    "QODER_EXTERNAL_COMMAND_REGISTRY_FILE",
    "QODER_EXTERNAL_COMMAND_REGISTRY_URL",
    "QODER_EXTERNAL_COMMAND_EXTRA_ENV",
    "QODER_CONFIG_SERVICE_URL",
    "QODER_DISABLE_ENTERPRISE_ENDPOINTS",
    "QODER_E2E_MODEL_DIAGNOSTICS",
)
MAX_OUTPUT_CHARS = 20000


def clean_env(extra_strip: tuple[str, ...] = ()) -> dict[str, str]:
    env = dict(os.environ)
    for key in HOST_STRIP_KEYS + tuple(extra_strip or ()):
        env.pop(key, None)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _read_stream(stream, limit: int = MAX_OUTPUT_CHARS) -> str:
    try:
        stream.flush()
        stream.seek(0)
        data = stream.read(limit + 1) or b""
    except OSError:
        return ""
    text = data.decode("utf-8", "replace")
    if len(text) > limit:
        text = text[:limit] + "…"
    return strip_ansi(text)


def _kill_tree(proc: subprocess.Popen) -> bool:
    if proc.poll() is not None:
        return True
    if os.name == "nt":
        taskkill = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32" / "taskkill.exe"
        try:
            subprocess.run([str(taskkill), "/PID", str(proc.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=15, creationflags=_CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass
    try:
        proc.wait(timeout=10)
        return True
    except subprocess.TimeoutExpired:
        return False


def _expand_args(args: list[str], repo: Path, prompt_file: Path | None) -> list[str]:
    out = []
    for item in args:
        value = str(item).replace("{repo}", str(repo))
        if prompt_file is not None:
            value = value.replace("{prompt_file}", str(prompt_file))
        out.append(value)
    return out


def run_slot(prompt: str, slot: Slot, *, cwd: Path, timeout: float,
             env_extra: Mapping[str, str] | None = None) -> dict[str, Any]:
    started = time.monotonic()
    prompt_file: Path | None = None
    if any("{prompt_file}" in str(item) for item in slot.args):
        fd, name = tempfile.mkstemp(prefix="local_study_prompt_", suffix=".md")
        os.close(fd)
        prompt_file = Path(name)
        prompt_file.write_text(prompt, encoding="utf-8")
    argv = [slot.path] + _expand_args(slot.args, Path(cwd), prompt_file)

    env = clean_env()
    env.update(env_extra or {})
    stdin = tempfile.TemporaryFile()
    stdout = tempfile.TemporaryFile()
    stderr = tempfile.TemporaryFile()
    try:
        if prompt_file is None:
            stdin.write(prompt.encode("utf-8"))
            stdin.seek(0)
        proc = subprocess.Popen(
            argv, cwd=str(cwd), env=env,
            stdin=stdin if prompt_file is None else subprocess.DEVNULL,
            stdout=stdout, stderr=stderr, close_fds=True,
            creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
            start_new_session=os.name != "nt")
    except (OSError, ValueError) as exc:
        stdin.close()
        stdout.close()
        stderr.close()
        if prompt_file is not None:
            prompt_file.unlink(missing_ok=True)
        return {"ok": False, "reason": "launch_failed", "rc": None,
                "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"[:300],
                "elapsed": round(time.monotonic() - started, 3),
                "timed_out": False, "cleanup_failed": False, "backend": slot.key,
                "slot": slot.name}

    timed_out = False
    cleanup_failed = False
    try:
        rc = proc.wait(timeout=float(timeout))
    except subprocess.TimeoutExpired:
        timed_out = True
        cleanup_failed = not _kill_tree(proc)
        rc = proc.poll()

    out = _read_stream(stdout)
    err = _read_stream(stderr)
    stdout.close()
    stderr.close()
    stdin.close()
    if prompt_file is not None:
        prompt_file.unlink(missing_ok=True)

    if timed_out:
        reason = "timeout_cleanup_failed" if cleanup_failed else "timeout"
    else:
        reason = classify_cli(out, err, rc)
    ok = (not timed_out) and rc == 0 and not reason
    return {"ok": ok, "reason": reason, "rc": rc, "stdout": out, "stderr": err,
            "elapsed": round(time.monotonic() - started, 3),
            "timed_out": timed_out, "cleanup_failed": cleanup_failed,
            "backend": slot.key, "slot": slot.name}
