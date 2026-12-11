# -*- coding: utf-8 -*-
"""OpenAI 兼容 API 兜底：只发送文本提示词，绝不上传媒体。"""
from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Mapping

from .classify import classify_api
from .detect import api_config

SYSTEM_PROMPT = (
    "你是本地学习笔记合成器。只输出一个 JSON 对象，包含两个字符串字段："
    "markdown（完整 Markdown 笔记）与 tex（可独立编译的 XeLaTeX 源文件）。"
    "不要输出任何额外解释，不要访问网络，不要编造素材之外的内容。"
)


def _first_json_object(raw: str) -> dict[str, Any] | None:
    text = str(raw or "").strip()
    import re
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    candidates = [fence.group(1)] if fence else []
    candidates.append(text)
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    for start, char in enumerate(text):
        if char != "{":
            continue
        depth, in_str, escaped = 0, False, False
        for pos in range(start, len(text)):
            ch = text[pos]
            if in_str:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        data = json.loads(text[start:pos + 1])
                    except ValueError:
                        break
                    if isinstance(data, dict):
                        return data
                    break
    return None


def run_api(prompt: str, cfg: Mapping[str, Any], *, timeout: float | None = None,
            opener: Callable[..., Any] | None = None) -> dict[str, Any]:
    api = api_config(cfg)
    started = time.monotonic()
    if not api["ready"]:
        return {"ok": False, "reason": "api_not_configured", "backend": "api",
                "detail": "缺少：" + "、".join(api["missing"]),
                "elapsed": round(time.monotonic() - started, 3)}
    key = os.environ.get(api["api_key_env"], "")
    url = api["base_url"]
    if not url.endswith("/chat/completions"):
        url = url.rstrip("/") + "/chat/completions"
    body = {
        "model": api["model"],
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
    }
    request = urllib.request.Request(
        url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"},
        method="POST")
    timeout_value = float(timeout or api["timeout_sec"])
    try:
        response = (opener or urllib.request.urlopen)(request, timeout=timeout_value)
        status = int(getattr(response, "status", 200) or 200)
        raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace") if exc.fp else ""
        reason = classify_api(exc.code, raw)
        return {"ok": False, "reason": reason, "backend": "api", "status": exc.code,
                "detail": raw[:300], "elapsed": round(time.monotonic() - started, 3)}
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        text = str(exc)
        reason = "api_timeout" if ("timed out" in text.lower() or
                                   isinstance(exc, (socket.timeout, TimeoutError))) \
            else "api_backend_failed"
        return {"ok": False, "reason": reason, "backend": "api",
                "detail": text[:300], "elapsed": round(time.monotonic() - started, 3)}

    try:
        payload = json.loads(raw)
        content = payload["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        return {"ok": False, "reason": "api_bad_response", "backend": "api",
                "status": status, "detail": raw[:300],
                "elapsed": round(time.monotonic() - started, 3)}
    data = _first_json_object(str(content))
    if not data or not isinstance(data.get("markdown"), str) or \
            not isinstance(data.get("tex"), str) or not data["markdown"].strip():
        return {"ok": False, "reason": "api_bad_response", "backend": "api",
                "status": status, "detail": str(content)[:300],
                "elapsed": round(time.monotonic() - started, 3)}
    return {"ok": True, "reason": "", "backend": "api", "status": status,
            "markdown": data["markdown"], "tex": data["tex"],
            "stdout": str(content)[:2000], "stderr": "",
            "elapsed": round(time.monotonic() - started, 3)}
