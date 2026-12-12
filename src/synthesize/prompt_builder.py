# -*- coding: utf-8 -*-
"""提示词变量装配：CLI 模板渲染与 API 内联两种模式。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

from ..common.config import get, repo_root
from ..preprocess.params import AUDIO_SUFFIXES, VIDEO_SUFFIXES
from .naming import build_stem

PLACEHOLDER = re.compile(r"\{\{([A-Za-z0-9_]+)\}\}")


class PromptError(RuntimeError):
    pass


def render_template(text: str, variables: Mapping[str, Any]) -> str:
    missing: list[str] = []

    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in variables:
            missing.append(key)
            return match.group(0)
        return str(variables[key])

    rendered = PLACEHOLDER.sub(replace, text)
    if missing:
        raise PromptError("模板缺少变量：" + "、".join(sorted(set(missing))))
    return rendered


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except OSError:
        return ""


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def find_media(session: Path, meta: Mapping[str, Any],
               report: Mapping[str, Any]) -> Path:
    recorded = str((report.get("input") or {}).get("video") or "").strip()
    if recorded:
        candidate = Path(recorded)
        if candidate.is_file():
            return candidate
    for entry in sorted(session.iterdir()):
        if not entry.is_file() or entry.name.startswith(".") or entry.name == "meta.json":
            continue
        if entry.suffix.lower() in VIDEO_SUFFIXES | AUDIO_SUFFIXES:
            return entry
    return session / "<media>"


def _tasks_content(work: Path) -> tuple[str, bool]:
    for name in ("tasks.md", "lecture_tasks.md"):
        path = work / name
        if path.is_file():
            return _read(path).strip(), True
    return "", False


def _pdf_note(session: Path, meta: Mapping[str, Any]) -> str:
    items = []
    for key, default_name, label in (("slides", "slides.pdf", "课件/讲义"),
                                     ("textbook", "textbook.pdf", "教材")):
        section = meta.get(key) if isinstance(meta.get(key), Mapping) else {}
        value = str(section.get("file") or "")
        relative = value or f"docs/{default_name}"
        path = session / relative
        if path.is_file():
            offset = section.get("page_offset", 0)
            items.append(f"- {label}：`{path}`（page_offset={offset}）")
        elif value:
            items.append(f"- {label}：配置为 `{relative}`，但文件不存在。")
    return "\n".join(items) or "无本地课件或教材 PDF。"


def _style_note(meta: Mapping[str, Any]) -> str:
    """可选的笔记风格覆盖：Note Studio 的模板卡片通过 meta 传入。"""
    name = str(meta.get("note_style_name") or meta.get("note_style")
               or "").strip()
    brief = str(meta.get("style_brief") or "").strip()
    if not brief:
        return ""
    return (
        "## 本次笔记风格覆盖（优先于底座的结构偏好）\n\n"
        f"- 风格：{name or '自定义'}\n"
        f"{brief}\n\n"
        "在不删除底座固定模块、三层来源框、跨讲对照表、自测题与机器可读索引的"
        "前提下，按上述风格重新组织正文；冲突时以底座硬性约束为准。\n")


def _variables(session: Path, work: Path, output: Path, cfg: Mapping[str, Any],
               meta: Mapping[str, Any], mode: str) -> tuple[dict[str, Any], dict[str, Any]]:
    root = repo_root()
    report = _read_json(work / "extraction_report.json")
    media = find_media(session, meta, report)
    stem_info = build_stem(meta, session.name, media, output)
    tasks_text, tasks_present = _tasks_content(work)
    context = _read(work / "context_bundle.md")
    if not context.strip():
        raise PromptError("context_bundle.md 缺失或为空，请先运行阶段 2.5。")
    domain = str(meta.get("domain") or "general").strip() or "general"
    plugin = root / "prompts" / "domains" / f"{domain}.md"
    plugin_text = _read(plugin) if plugin.is_file() else ""
    sha = str((report.get("input") or {}).get("sha256") or "")
    media_kind = "audio" if (media.suffix.lower() in AUDIO_SUFFIXES or
                             bool(meta.get("audio_only"))) else "video"
    naming_rule = (
        "本次文件名固定为 `" + stem_info["stem"] + "`："
        "Markdown 与 TeX 必须同名写入输出目录，不得改名、不得使用哈希或录制时间戳。")
    cache_note = (
        "本地预提取已完成：`extraction_report.json` 的 ok=true"
        + (f"，素材 SHA-256 `{sha}`" if sha else "")
        + "。禁止再次运行提取管线。")
    tasks_note = (
        "本讲课后任务 sidecar 如下（必须在 Markdown 末尾原文保留为"
        "「【本讲课后任务提示】」小节，不得改写成测验）：\n\n```text\n"
        + tasks_text + "\n```" if tasks_present else
        "本讲未提供课后任务 sidecar；请仍保留「【本讲课后任务提示】」小节，"
        "写一行「本讲未识别到明确课后任务」。")
    variables = {
        "session_id": session.name,
        "media_path": str(media),
        "media_kind": media_kind,
        "session_dir": str(session),
        "work_dir": str(work),
        "output_dir": str(output),
        "pdf_dir": str(output / "PDF"),
        "archive_dir": str(session / "_archive"),
        "manifest_path": str(root / "state" / "processed.json"),
        "stem": stem_info["stem"],
        "title": str(meta.get("title") or stem_info["topic"]),
        "lecture_date": stem_info["date"],
        "section": stem_info["section"],
        "domain": domain,
        "domain_plugin": str(plugin) if plugin_text else "（无学科插件：只执行通用底座）",
        "note_template": str(root / "prompts" / "note_template.md"),
        "cache_note": cache_note,
        "tasks_note": tasks_note,
        "export_entry": str(get(cfg, "paths.xelatex", "") or "xelatex"),
        "slides_note": _pdf_note(session, meta),
        "naming_rule": naming_rule,
        "style_note": _style_note(meta),
        "mode": mode,
    }
    extra = {"stem_info": stem_info, "context": context, "note_template_text":
             _read(root / "prompts" / "note_template.md"),
             "plugin_text": plugin_text, "tasks_present": tasks_present,
             "media": media, "domain": domain}
    return variables, extra


def _api_prompt(variables: Mapping[str, Any], extra: Mapping[str, Any]) -> str:
    plugin = extra["plugin_text"].strip() or "（无学科插件：只执行通用底座。）"
    return f"""# 单会话笔记合成（API 直连模式）

你无法读取本地文件；以下材料已全部内联，请直接基于这些文本完成一讲笔记。
不要访问网络，不要编造材料之外的内容，不要上传或请求任何媒体文件。

## 会话
- 会话：{variables['session_id']}
- 标题：{variables['title']}
- 日期：{variables['lecture_date']}
- 节次：{variables['section']}
- 学科：{variables['domain']}

## 通用笔记底座（必须完整执行）
{extra['note_template_text']}

## 学科插件
{plugin}

{variables['style_note']}

## 精选上下文包（ASR 时间轴 + 板书 OCR + 参考 PDF 切片）
{extra['context']}

## 课后任务
{variables['tasks_note']}

## 输出契约
1. 只输出一个 JSON 对象：{{"markdown": "<完整 Markdown>", "tex": "<完整 XeLaTeX>"}}；
2. Markdown 必须包含底座要求的全部模块、三类来源分层框、讲前锚点、跨讲对照表、
   固定 7 道自测题与文末机器可读索引；
3. 文件名固定为 `{variables['stem']}`，由本地运行器落盘，你无需也无法写文件；
4. 一次性写完整，不得省略章节；若材料不足，明确标注「待核对」，不得编造。
"""


def build_prompt(session_dir: str | Path, work_dir: str | Path,
                 output_dir: str | Path, cfg: Mapping[str, Any], *,
                 meta: Mapping[str, Any] | None = None, mode: str = "cli"
                 ) -> dict[str, Any]:
    session = Path(session_dir).expanduser().resolve()
    work = Path(work_dir).expanduser().resolve()
    output = Path(output_dir).expanduser().resolve()
    if meta is None:
        meta = _read_json(session / "meta.json")
    variables, extra = _variables(session, work, output, cfg, meta, mode)
    if mode == "api":
        prompt = _api_prompt(variables, extra)
    else:
        template = _read(repo_root() / "prompts" / "session_brief.md")
        if not template.strip():
            raise PromptError("缺少 prompts/session_brief.md。")
        prompt = render_template(template, variables)
        if variables.get("style_note"):
            prompt = prompt.rstrip() + "\n\n" + variables["style_note"]
    return {"prompt": prompt, "variables": variables, "mode": mode,
            "stem_info": extra["stem_info"], "tasks_present": extra["tasks_present"]}
