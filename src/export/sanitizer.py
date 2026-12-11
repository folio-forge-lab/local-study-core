# -*- coding: utf-8 -*-
"""在首遍 XeLaTeX 前修复无歧义的生成式 LaTeX 语法问题。

只处理 `\\begin{document}` 之后、且不含 catcode / expl3 操作的文档；
无法安全判定时抛出 UnsafeTeX，由调用方保留源码并记录报告。
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

DOCUMENT = re.compile(r"(?m)^[ \t]*\\begin\s*\{document\}")
TOKEN = re.compile(r"\\(?:begin|end)\s*\{([^{}\r\n]+)\}|\\[a-zA-Z@]+|\\[^\r\n]|\$\$|.")
OPAQUE = {
    "verbatim", "verbatim*", "Verbatim", "lstlisting", "minted", "comment", "luacode",
    "tikzpicture", "pgfpicture", "axis", "semilogxaxis", "semilogyaxis", "loglogaxis",
}
PROSE = {"document", "center", "flushleft", "flushright", "quote", "quotation",
         "itemize", "enumerate", "description", "abstract", "proof", "theorem",
         "definition", "lemma", "proposition", "corollary", "example", "remark",
         "solution", "exercise", "minipage", "figure"}
AUTO_CLOSE = {"itemize", "enumerate", "description", "quote", "quotation", "center",
              "flushleft", "flushright"}
TEXT_COMMANDS = {r"\section", r"\subsection", r"\subsubsection", r"\paragraph", r"\textbf",
                 r"\textit", r"\textnormal", r"\textsf", r"\textrm", r"\emph", r"\caption"}
DEFINITIONS = {r"\def", r"\gdef", r"\xdef", r"\edef"}
LITERAL_ARGUMENT = {r"\url", r"\href", r"\path", r"\nolinkurl"}
BRACED_LITERAL = re.compile(r"\s*\{(?:\\[{}]|[^{}\r\n])*\}")
MATH_LAST = re.compile(r"\\(?:frac|sum|sqrt|int|lim|left|right|cdot|alpha|beta)\b|[=^_+<>]")
PROSE_PERCENT = re.compile(r"[ \t]*[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]|"
                           r"[ \t]+(?:of|more|less|higher|lower)\b")


class UnsafeTeX(ValueError):
    pass


def sanitize(text: str) -> str:
    start = DOCUMENT.search(text)
    if not start or re.search(r"\\(?:catcode|ExplSyntaxOn)\b", text[start.end():]):
        return text
    output = [text[:start.end()]]
    environments = ["document"]
    groups: list[bool] = []
    math = None
    math_output = 0
    text_command = False
    options = 0
    definition = False
    lines = text[start.end():].splitlines(keepends=True)
    start_line = text.count("\n", 0, start.end()) + 1

    def close_inline(line_number: int) -> None:
        nonlocal math
        fragment = "".join(output[math_output:]).rstrip()
        if (math != "$" or "\n" in fragment or groups or "%" in fragment or
                not MATH_LAST.search(fragment) or
                re.search(r"[\u3400-\u9fff]|[=+<>_^]$", fragment)):
            raise UnsafeTeX(f"line {line_number}: ambiguous math delimiter")
        suffix = "".join(output[math_output:])[len(fragment):]
        output[math_output:] = [fragment, "$", suffix]
        math = None

    for line_number, line in enumerate(lines, start_line):
        if environments and environments[-1] in OPAQUE:
            name = environments[-1]
            output.append(line)
            if re.match(rf"^[ \t]*\\end\s*\{{{re.escape(name)}\}}", line):
                environments.pop()
            continue
        if math and not line.strip() and line_number > start_line:
            close_inline(line_number)
        pos = 0
        while pos < len(line):
            token = TOKEN.match(line, pos)
            if token is None:
                output.append(line[pos])
                pos += 1
                continue
            raw, name = token[0], token[1]
            pos = token.end()
            prose = (not math and (not groups or all(groups)) and not options and
                     not definition and
                     all(env.rstrip("*") in PROSE for env in environments))
            if raw in LITERAL_ARGUMENT:
                argument = BRACED_LITERAL.match(line, pos)
                if argument:
                    output.append(raw + argument[0])
                    pos = argument.end()
                    continue
            if raw in (r"\verb", r"\lstinline"):
                begin = pos + (line[pos:pos + 1] == "*")
                if raw == r"\lstinline" and line[begin:begin + 1] == "[":
                    options_end = line.find("]", begin + 1)
                    if options_end < 0:
                        raise UnsafeTeX(
                            f"line {line_number}: unterminated inline listing options")
                    begin = options_end + 1
                delimiter = line[begin:begin + 1]
                end = line.find(delimiter, begin + 1) \
                    if delimiter and not delimiter.isspace() else -1
                if end < 0:
                    raise UnsafeTeX(f"line {line_number}: unterminated inline verbatim")
                output.append(raw + line[pos:end + 1])
                pos = end + 1
                continue
            if raw == "%":
                if (prose and token.start() > 0 and line[token.start() - 1].isdigit() and
                        PROSE_PERCENT.match(line, pos)):
                    output.append(r"\%")
                    continue
                output.append(line[token.start():])
                break
            if raw in DEFINITIONS and not groups and not math:
                definition = True
            if name and not groups and not options and not definition:
                if re.match(r"\\begin\b", raw):
                    environments.append(name)
                    if name in OPAQUE:
                        output.append(raw + line[pos:])
                        break
                else:
                    if math and name == "document":
                        close_inline(line_number)
                    if name in environments and environments[-1] != name:
                        parent = max(i for i, env in enumerate(environments) if env == name)
                        missing = environments[parent + 1:]
                        if not all(env in AUTO_CLOSE for env in missing) or math:
                            raise UnsafeTeX(
                                f"line {line_number}: mismatched environment {name}")
                        for env in reversed(missing):
                            output.append(f"\\end{{{env}}}\n")
                            environments.pop()
                    if not environments or environments[-1] != name:
                        raise UnsafeTeX(
                            f"line {line_number}: unexpected environment end {name}")
                    environments.pop()
                    if name == "document":
                        return "".join(output) + raw + line[pos:] + \
                            "".join(lines[line_number - start_line + 1:])
            elif raw in {"$", "$$", r"\(", r"\)", r"\[", r"\]"} and (
                    (not groups or all(groups)) and not options and not definition):
                if math is None:
                    math = {"$": "$", "$$": "$$", r"\(": r"\)", r"\[": r"\]"}.get(raw)
                    if math is None:
                        raise UnsafeTeX(
                            f"line {line_number}: unexpected math delimiter")
                    math_output = len(output) + 1
                elif raw == math:
                    math = None
                else:
                    raise UnsafeTeX(f"line {line_number}: mismatched math delimiter")
            elif raw == "{":
                groups.append(text_command and not definition and not options)
                text_command = False
                definition = False
            elif raw == "}" and groups:
                groups.pop()
            elif raw == "[" and not math and (text_command or options or
                    re.search(r"\\[a-zA-Z@]+\*?(?:[ \t]*(?:\{[^{}]*\}|\[[^\[\]]*\]))*[ \t]*$",
                              line[:token.start()])):
                options += 1
            elif raw == "]" and options:
                options -= 1
            elif raw in {"&", "_"} and prose:
                raw = "\\" + raw
                text_command = False
            elif raw.startswith("\\"):
                text_command = raw in TEXT_COMMANDS
            elif raw not in {"*", " ", "\t", "["} and not options:
                text_command = False
            output.append(raw)
    raise UnsafeTeX("missing or obscured end of document")


def sanitize_file(path: str | Path) -> bool:
    """就地清洗；返回是否发生了修改。无法安全修复时抛 UnsafeTeX，文件保持原样。"""
    target = Path(path)
    source = target.read_bytes()
    text = source.decode("utf-8")
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    clean = bom + sanitize(text.removeprefix(bom))
    if clean == text:
        return False
    with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(clean.encode("utf-8"))
    try:
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TeX 语法预清洗")
    parser.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    try:
        changed = sanitize_file(args.path)
    except (OSError, UnicodeError, UnsafeTeX) as exc:
        print(f"TeX sanitizer: {exc}", file=sys.stderr)
        return 1
    print("changed" if changed else "unchanged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
