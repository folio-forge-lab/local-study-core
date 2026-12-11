# -*- coding: utf-8 -*-
"""CLI / API 失败分类：只在明确信号上做熔断判断。"""
from __future__ import annotations

import re

_QUOTA = (
    r"quota(?:[_ -]| (?:has been|is) )(?:exhausted|exceeded)|insufficient_quota"
    r"|credits? (?:are )?(?:exhausted|depleted)|(?:you have run )?(?:out of|insufficient) credits?"
    r"|额度(?:已)?(?:用尽|耗尽|不足)|(?:点券|余额|点数)(?:已)?不足"
    r"|pricingUrl|failed\s*\(\s*403\s*\)"
    r"|\b403\b[^\n]{0,80}(?:pricing|quota|credit|额度)"
    r"|(?:pricing|quota|credit|额度)[^\n]{0,80}\b403\b"
)
_RATE = r"rate[-_ ]limit(?:ed)?|too many requests|(?:http\s+)?429\b|限流"
_AUTH = (r"not logged in|unauthorized|authentication failed|authorization failed"
         r"|invalid (?:auth(?:entication)? )?token|expired (?:auth(?:entication)? )?token"
         r"|\b401\b|login required|please log ?in|鉴权(?:失效|失败)|请先登录")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_ERROR_PREFIX = r"(?:(?:error|fatal|request failed)\s*[:：-]\s*|\[error\]\s*)?"


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", str(text or ""))


def classify_cli(stdout: str, stderr: str, rc: int | None) -> str:
    out, err = strip_ansi(stdout or ""), strip_ansi(stderr or "")
    combined = out + "\n" + err
    if re.search(r"(?i)pricingUrl|failed\s*\(\s*403\s*\)", combined):
        return "quota_exhausted"
    if re.search(r"(?i)(?:" + _QUOTA + r")", err) or \
            re.search(r"(?im)^\s*" + _ERROR_PREFIX + r"(?:" + _QUOTA + r")(?!\w)", out):
        return "quota_exhausted"
    if re.search(r"(?i)(?:" + _RATE + r")", combined):
        return "rate_limited"
    if re.search(r"(?i)(?:" + _AUTH + r")", combined):
        return "not_logged_in"
    if rc not in (0, None):
        return "backend_failed"
    return ""


def classify_api(status: int, body: str) -> str:
    text = str(body or "")
    if re.search(r"(?i)(?:" + _QUOTA + r")", text):
        return "api_quota_exhausted"
    if status in (401, 403):
        return "api_auth_failed"
    if status == 402:
        return "api_quota_exhausted"
    if status == 429:
        return "api_rate_limited"
    if status >= 400:
        return "api_backend_failed"
    return ""
