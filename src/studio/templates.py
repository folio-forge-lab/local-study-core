# -*- coding: utf-8 -*-
"""可视化模板卡片目录：把命令行参数翻译成四种一键可选的笔记风格。"""
from __future__ import annotations

from typing import Any

TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "standard",
        "name": "标准精讲全量版",
        "tagline": "完整公式推导 + 口述补充 + 关键帧截图",
        "accent": "blue",
        "diagram": "standard",
        "bullets": [
            "保留全部学术框、证明与例题",
            "课件 / 口述 / 易错三层来源分栏",
            "自动引用关键帧与板书截图",
        ],
        "style_brief": (
            "按通用底座完整展开：每个定义、定理、命题与例题都要有推导或证明；"
            "口述补充与课件主干分层呈现；关键结论附关键帧或板书截图引用；"
            "篇幅不设上限，优先保证可复习的完整链路。"),
    },
    {
        "id": "cheatsheet",
        "name": "考前速成 CheatSheet",
        "tagline": "双栏高密度排版，提炼定理、公式与易错点",
        "accent": "amber",
        "diagram": "cheatsheet",
        "bullets": [
            "双栏高密度表格与公式对照",
            "只保留考点、条件、结论与陷阱",
            "适合考前 1–2 天快速过一遍",
        ],
        "style_brief": (
            "输出高密度速查表：以双栏或紧凑表格组织，优先列「条件 → 结论 → 使用信号 → "
            "易错点」四元组；定理只保留适用条件与结论，证明压缩为一行思路；"
            "公式集中成对照表；删除叙事性长段与重复例子。仍保留 7 道自测题，"
            "但题目应短小、直击公式与条件。"),
    },
    {
        "id": "practice",
        "name": "习题课复盘版",
        "tagline": "题干 → 破题思路 → 完整解答 → 坑点总结",
        "accent": "teal",
        "diagram": "practice",
        "bullets": [
            "按题目组织，而非按教材章节",
            "每题都有破题信号与完整解答",
            "单列坑点与检验清单",
        ],
        "style_brief": (
            "按习题课复盘组织正文：每道题固定四段——题干、破题思路（信号 → 第一步 → "
            "为什么）、完整解答（含关键推导与检验）、坑点总结（错因与避免方式）。"
            "优先保留课堂讲过的例题与变式；理论定义只在破题需要时简要回顾。"),
    },
    {
        "id": "outline",
        "name": "快速大纲纪要版",
        "tagline": "极速提取结构化 Markdown / PDF 脉络",
        "accent": "violet",
        "diagram": "outline",
        "bullets": [
            "只保留章节骨架与核心结论",
            "适合课后 10 分钟回顾",
            "可后续增量补全为精讲版",
        ],
        "style_brief": (
            "输出结构化大纲：按「本讲目标 → 章节骨架 → 每个知识点的条件与结论 → "
            "与前后讲的连接 → 待补全清单」组织；每点不超过两行，不写完整证明，"
            "但必须保留可检索的关键词、公式与页码线索。"),
    },
]

TEMPLATE_INDEX = {item["id"]: item for item in TEMPLATES}


class TemplateError(ValueError):
    pass


def list_templates() -> list[dict[str, Any]]:
    return [dict(item) for item in TEMPLATES]


def get_template(template_id: str) -> dict[str, Any]:
    item = TEMPLATE_INDEX.get(str(template_id or "").strip())
    if item is None:
        raise TemplateError(f"未知模板：{template_id!r}（可选 "
                            + "、".join(TEMPLATE_INDEX) + "）")
    return dict(item)
