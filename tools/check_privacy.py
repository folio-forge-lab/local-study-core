#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""local-study-core 公开仓库隐私门禁。

用法：
    python tools/check_privacy.py             # 扫描仓库内全部公开文件
    python tools/check_privacy.py --list      # 只看检查项（值一律打码）
    python tools/check_privacy.py <路径>...   # 只扫指定文件 / 目录

规则文件默认读取仓库上级目录的 .secrets/privacy_patterns.txt，
可用 --rules 或环境变量 LOCAL_STUDY_PRIVACY_RULES 覆盖。
规则文件每行一条：

    # 注释
    literal|<字面量>        纯文本匹配，忽略大小写
    regex|<正则>            正则，区分大小写
    regex_i|<正则>          正则，忽略大小写
    allow_binary|<glob>     人工确认过的二进制文件（仓库相对路径）

扫描范围：
    * 仓库内：git ls-files --cached --others --exclude-standard
      （自动尊重 .gitignore，忽略 inbox/work/output/state 等私有目录）；
    * 非 git 环境：目录遍历，跳过运行期与缓存目录；
    * 显式传入的路径优先，不受上述过滤影响。

退出码：0 干净 / 1 有命中 / 2 规则文件缺失或格式错误。

设计取舍：
    * 命中时只打印「类别 + 打码片段 + 行号」，绝不全量回显匹配内容，
      否则检查器自己就成了泄露渠道；
    * 规则文件位于仓库之外，真实姓名 / 学号 / 机构缩写 / 本机路径只写在
      外部文件里，公开仓库源码不携带任何真值；
    * 二进制文件默认报「需人工确认」，确认为安全后在规则文件中用
      allow_binary 显式登记并写明理由。
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import re
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

DEFAULT_RULES = Path(os.environ.get(
    "LOCAL_STUDY_PRIVACY_RULES")
    or (BASE.parent / ".secrets" / "privacy_patterns.txt"))

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_FINDINGS = 300

# 非 git 遍历与显式目录扫描时跳过的目录（私有/运行期目录）。
SKIP_DIRS = {
    ".git", "__pycache__", ".venv", ".venv_video", "venv", ".qoder",
    ".qoder_profiles", ".secrets", "node_modules",
    "work", "output", "state", "logs", "tmp", "cache", "_probe", "inbox",
}

# 内置兜底规则：形态上就不该出现在公开仓库的通用敏感信息。
# 与个人强相关的真值（姓名、学号、机构缩写、本机路径）只写在外部规则文件。
BUILTIN_PATTERNS = [
    ("本机用户目录", re.compile(r"[A-Za-z]:\\\\?Users\\\\?[^\\\s\"'<>|]+", re.I)),
    ("POSIX 用户目录", re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+")),
    ("访问令牌形态", re.compile(
        r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16})\b")),
    ("身份证号形态", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
    ("邮箱地址", re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")),
]

# 邮箱类只报「个人地址」；示例域名与服务域名不算泄露。
EMAIL_ALLOWED_DOMAINS = {
    "example.com", "example.org", "example.net", "example.invalid",
    "localhost", "github.com",
}


def mask(value: str) -> str:
    """打码：只留头 2 与尾 2 个字符，长度不精确暴露。"""
    v = str(value)
    if len(v) <= 4:
        return "*" * len(v)
    return "%s…%s(%d)" % (v[:2], v[-2:], len(v))


class Rules:
    def __init__(self) -> None:
        self.literals: list[str] = []
        self.regexes: list[tuple[str, re.Pattern[str]]] = []
        self.allow_binary: list[str] = []


def load_rules(path: Path) -> Rules:
    rules = Rules()
    errors: list[str] = []
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SystemExit(
            "!! 无法读取隐私规则文件：%s\n    原因：%s\n"
            "    请复制 tools/privacy_patterns.example.txt 到该路径并按本机情况填写，\n"
            "    或用 --rules / LOCAL_STUDY_PRIVACY_RULES 指向已有规则文件。" %
            (path, exc))
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "|" not in line:
            errors.append("L%d：缺少 '|' 分隔符" % lineno)
            continue
        kind, payload = (part.strip() for part in line.split("|", 1))
        kind = kind.lower()
        if not payload:
            errors.append("L%d：内容为空" % lineno)
        elif kind == "literal":
            if len(payload) < 2:
                errors.append("L%d：literal 至少 2 个字符，避免大量误报" % lineno)
            else:
                rules.literals.append(payload)
        elif kind in ("regex", "regex_i"):
            flags = re.I if kind == "regex_i" else 0
            try:
                rules.regexes.append(("外部正则", re.compile(payload, flags)))
            except re.error as exc:
                errors.append("L%d：正则编译失败（%s）" % (lineno, exc))
        elif kind == "allow_binary":
            rules.allow_binary.append(payload)
        else:
            errors.append("L%d：未知类型 %r" % (lineno, kind))
    if errors:
        print("!! 规则文件格式错误：%s" % path)
        for item in errors:
            print("    " + item)
        raise SystemExit(2)
    if not rules.literals and not rules.regexes and not rules.allow_binary:
        print("!! 规则文件为空：%s（至少要有一条 literal / regex）" % path)
        raise SystemExit(2)
    return rules


def git_public_files() -> list[str] | None:
    """用 git 枚举公开文件：已跟踪 + 未跟踪但未被忽略。"""
    try:
        cp = subprocess.run(
            ["git", "-C", str(BASE), "ls-files", "-z", "--cached",
             "--others", "--exclude-standard"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if cp.returncode != 0:
        return None
    names = [n for n in cp.stdout.decode("utf-8", "replace").split("\0") if n]
    return names or None


def walk_files(root: Path) -> list[str]:
    out: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            rel = os.path.relpath(os.path.join(dirpath, name), BASE)
            out.append(rel.replace(os.sep, "/"))
    return out


def resolve_targets(args: list[str]) -> list[str]:
    if args:
        picked: list[str] = []
        for raw in args:
            path = (BASE / raw).resolve() if not os.path.isabs(raw) else Path(raw).resolve()
            try:
                path.relative_to(BASE.resolve())
            except ValueError:
                raise SystemExit("!! 只允许扫描仓库内的路径：%s" % raw)
            if path.is_dir():
                picked.extend(walk_files(path))
            elif path.is_file():
                picked.append(path.relative_to(BASE.resolve()).as_posix())
            else:
                print("!! 目标不存在：%s" % raw)
        return picked
    found = git_public_files()
    if found is None:
        found = walk_files(BASE)
    return found


def read_text(path: Path) -> str | None:
    """容忍 UTF-16 BOM / UTF-8 BOM / GB18030；二进制返回 None。"""
    raw = path.read_bytes()
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            return None
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    if b"\x00" in raw[:8192]:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return raw.decode("gb18030")
        except UnicodeDecodeError:
            return raw.decode("utf-8", errors="replace")


def scan_text(text: str, rules: Rules) -> list[tuple[str, str, int, str]]:
    """返回 [(类别, 打码片段, 行号, 来源)]。"""
    findings: list[tuple[str, str, int, str]] = []
    lines = text.splitlines()
    lower_text = "\n".join(lines).lower()

    for value in rules.literals:
        if value.lower() not in lower_text:
            continue
        for lineno, line in enumerate(lines, 1):
            if value.lower() in line.lower():
                findings.append(("外部字面量", mask(value), lineno, "literal"))
                break

    for label, pattern in list(rules.regexes) + BUILTIN_PATTERNS:
        per_pattern = 0
        for lineno, line in enumerate(lines, 1):
            if per_pattern >= 5:
                break
            for match in pattern.finditer(line):
                matched = match.group(0)
                if label == "邮箱地址":
                    domain = (match.group(1) or "").lower()
                    if domain in EMAIL_ALLOWED_DOMAINS:
                        continue
                findings.append((label, mask(matched), lineno, "regex"))
                per_pattern += 1
                if per_pattern >= 5:
                    break
    return findings


def scan_file(rel: str, rules: Rules) -> list[tuple[str, str, int, str]]:
    path = BASE / rel
    try:
        size = path.stat().st_size
    except OSError as exc:
        return [("<读取失败>", "%s(%s)" % (type(exc).__name__, exc.errno), 0, "io")]
    if size > MAX_FILE_BYTES:
        return [("文件过大未扫描", mask(rel), 0, "%d bytes" % size)]
    try:
        text = read_text(path)
    except OSError as exc:
        return [("<读取失败>", type(exc).__name__, 0, "io")]
    if text is None:
        if any(fnmatch.fnmatch(rel, pat) for pat in rules.allow_binary):
            return []
        return [("二进制文件需人工确认", mask(rel), 0, "binary")]
    return scan_text(text, rules)


def list_rules(rules_path: Path, rules: Rules) -> int:
    print("规则文件：%s" % rules_path)
    print("外部字面量（值已打码）：")
    if not rules.literals:
        print("  （无）")
    for value in rules.literals:
        print("  %s" % mask(value))
    print("外部正则：%d 条（内容不回显）" % len(rules.regexes))
    print("人工确认的二进制：%d 条" % len(rules.allow_binary))
    print("内置兜底规则：")
    for label, _ in BUILTIN_PATTERNS:
        print("  %s" % label)
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass

    ap = argparse.ArgumentParser(description="公开仓库隐私门禁")
    ap.add_argument("targets", nargs="*", help="只扫描指定文件/目录（默认扫描整个仓库）")
    ap.add_argument("--rules", default=str(DEFAULT_RULES), help="外部私有规则文件路径")
    ap.add_argument("--list", action="store_true", help="只列出检查项，不扫文件")
    args = ap.parse_args(argv)

    rules_path = Path(args.rules).expanduser()
    if not rules_path.is_file():
        print("!! 规则文件不存在：%s" % rules_path)
        print("   请复制 tools/privacy_patterns.example.txt 到该路径并按本机情况填写。")
        return 2
    rules = load_rules(rules_path)

    if args.list:
        return list_rules(rules_path, rules)

    targets = resolve_targets(args.targets)
    if not targets:
        print("!! 没有找到可扫描的文件。")
        return 2

    total = 0
    dirty_files = 0
    truncated = False
    for rel in targets:
        if total >= MAX_FINDINGS:
            truncated = True
            break
        findings = scan_file(rel, rules)
        if not findings:
            continue
        dirty_files += 1
        print("✘ %s —— %d 处命中，禁止对外：" % (rel, len(findings)))
        for label, masked, lineno, how in findings:
            print("    L%-5d %-18s %s  [%s]" % (lineno, label, masked, how))
            total += 1
            if total >= MAX_FINDINGS:
                truncated = True
                break

    print()
    if total == 0:
        print("结论：扫描 %d 个文件，0 处命中，可以提交或发布。" % len(targets))
        return 0
    print("结论：扫描 %d 个文件，%d 个文件共 %d 处命中%s。请先清除再提交。" % (
        len(targets), dirty_files, total, "（已截断）" if truncated else ""))
    return 1


if __name__ == "__main__":
    sys.exit(main())
