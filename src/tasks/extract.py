# -*- coding: utf-8 -*-
"""从逐字稿抽取课后任务：作业、阅读范围、截止表述。

严格无状态：只读 transcript.json，只写 work 目录下的 sidecar；
不触达日历、DDL 状态机或任何通知接口。
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from ..common.atomic import atomic_write_text

TASK_JSON = "tasks.json"
TASK_MD = "tasks.md"
LEGACY_JSON = "lecture_tasks.json"
LEGACY_MD = "lecture_tasks.md"
HEADING = "【本讲课后任务提示】"
SOURCE = "media_transcript"

TASK_NOUN = re.compile(
    r"(作业|习题|练习|思考题|小论文|论文|实验报告|课程论文|读书报告|报告|选题|"
    r"阅读材料|阅读|预习|上机|实验|编程|随堂测验|随堂练习|小测|测验|quiz|任务|pre|展示|汇报)",
    re.I)
TASK_NOUN_STRICT = re.compile(
    r"(作业|习题|思考题|小论文|论文|实验报告|课程论文|读书报告|报告|选题|"
    r"阅读材料|预习|随堂测验|随堂练习|小测|quiz|大作业|上机实验|实验任务|编程作业)",
    re.I)
ASSIGN_DIRECT = re.compile(
    r"((我|我们)?(给大家|给同学们|给各位|给自己)(留|布置)(了|一下|下)?"
    r".{0,16}(作业|任务|思考题|论文|报告|练习|阅读|预习)|"
    r"(布置|留)(了|下)?(一个|一些|几道|这个|今天的)?.{0,6}(作业|任务|思考题|论文|报告)|"
    r"(要求|请|让)大家.{0,14}(完成|提交|交|做|写|阅读|预习|准备|确定)|"
    r"(记得|务必).{0,10}(完成|提交|交|预习|阅读)|"
    r"(课后|课下).{0,12}(完成|做|写|看|读|准备))")
ASSIGN_TIME = re.compile(
    r"(课后|课下|下节课|下次课|下讲|下次上课|本周|这周|下周|下下周|周末|"
    r"月底|月末|周[一二三四五六日天]|星期[一二三四五六日天]|礼拜[一二三四五六日天]|"
    r"明天|(?<!然)后天|大后天)")
QUIZ_TIME = re.compile(
    r"((下周|下节课|下次课|本周|这周|明天|后天|课后|课下).{0,14}"
    r"(随堂测验|随堂练习|小测|测验|quiz)|"
    r"(随堂测验|随堂练习|小测|测验|quiz).{0,14}(下周|下节课|下次课|明天|后天|课后|课下))",
    re.I)
DEADLINE = re.compile(
    r"(截止|deadline|之前交|以前交|前交|要交|交到|交给|提交|上传|发到|交完|"
    r"\d{1,2}\s*月\s*\d{1,2}\s*[日号]|\d{1,2}\s*月份?)", re.I)
ACTION_STRICT = re.compile(
    r"(完成|做|写|交|提交|上传|交给|交到|发到|准备|阅读|预习|复习|"
    r"整理|设计|实现|编程|调研|确定|选择)")
NEGATION = re.compile(
    r"(不是.{0,8}(作业|考题|考试题)|也不是.{0,8}(作业|题)|"
    r"不允许|不能|禁止|不要|不得|不请|不让|不必|可以不交|不用交|无需|"
    r"不计入|不占分|选做|作业机器人|操作业|副作业|作业保障|作业避风|作业的部队)")
PAST = re.compile(
    r"(原本|以前|当年|曾经|我记得|我第一次|那时候|上一次|上个学期|历史上|往年|"
    r"过去|之前|上周|上节课|先前|做完|写过|讲过|布置的作业|呈现出来了|只有一周)")
FUTURE_MARK = re.compile(
    r"(下周|下节课|下次课|课后|课下|本周|这周|周末|月底|截止|提交|要交|"
    r"交给|交到|需要交)")
HYPO = re.compile(
    r"((如果|假如|要是|假设|是不是|可不可以|能不能).{0,20}(论文|作业|提交|交|AI|用)|"
    r"论文要交了写不完)")
EXAMPLE = re.compile(r"(比如说|例如|比如我|就像我|举个例子|举例来说)")
EXAMPLE_HARD = re.compile(
    r"(比如这个|比如这样的|什么叫|什么是|任务描述是这样的|任务说明是这样的)")
RECURRING = re.compile(r"(每一节课|每次课|每节课|每周|平时|日常)")
RHETORICAL_HARD = re.compile(r"(是否|为什么|怎么|什么|哪|有没有|是不是)")
CONTENT_CONTEXT = re.compile(
    r"((看|讲|介绍|回顾|分析|讨论|展示|播放).{0,10}(视频|电影|实验|案例|故事|例子)|"
    r"(视频|电影|案例|故事|例子)(的)?(内容|背景|里|中)|"
    r"(参考文献|拓展阅读))")
RHETORICAL = re.compile(
    r"(吗|呢|对吧|对不对|是不是|好不好|大家说|有没有|听懂|明白了吗|有问题吗)")

CATEGORY_RULES = (
    ("paper", re.compile(r"(小论文|论文|报告|选题|写作|pre|展示|汇报)", re.I)),
    ("lab", re.compile(r"(上机|实验|编程|代码)", re.I)),
    ("quiz", re.compile(r"(随堂测验|随堂练习|小测|测验|quiz)", re.I)),
    ("reading", re.compile(r"(预习|阅读|材料|书目|文献|第.{0,4}章)", re.I)),
    ("homework", re.compile(r"(作业|习题|练习|思考题|任务)", re.I)),
)

CN_NUM = {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
WEEKDAY = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 7, "天": 7}
LABELS = {"homework": "作业", "reading": "预习/阅读", "paper": "论文/报告",
          "lab": "上机/实验", "quiz": "随堂测验", "other": "课后任务"}


def _cn_int(text: str) -> int:
    text = str(text or "").strip()
    if text.isdigit():
        return int(text)
    if text == "十":
        return 10
    if text.startswith("十"):
        return 10 + CN_NUM.get(text[1:], 0)
    if text.endswith("十"):
        return CN_NUM.get(text[:-1], 0) * 10
    if "十" in text:
        left, right = text.split("十", 1)
        return CN_NUM.get(left, 0) * 10 + CN_NUM.get(right, 0)
    return CN_NUM.get(text, 0)


def normalize_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _clock(seconds: float) -> str:
    total = max(0, int(float(seconds)))
    return "%02d:%02d:%02d" % (total // 3600, (total % 3600) // 60, total % 60)


def load_segments(path: Path) -> list[dict[str, str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return []
    rows = data.get("segments") if isinstance(data, dict) else data
    segments: list[dict[str, str]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        stamp = str(row.get("start_time") or row.get("timestamp") or "").strip()
        if not stamp and row.get("start") is not None:
            stamp = _clock(float(row.get("start") or 0))
        segments.append({"timestamp": stamp, "text": text})
    return segments


def _looks_past(text: str) -> bool:
    return bool(PAST.search(text)) and not FUTURE_MARK.search(text)


def _looks_rhetorical(text: str) -> bool:
    return bool(RHETORICAL.search(text)) and not (
        ASSIGN_DIRECT.search(text) or DEADLINE.search(text) or ASSIGN_TIME.search(text))


def _score_window(center: dict[str, str], window: list[dict[str, str]]) -> int:
    text = " ".join(part["text"] for part in window)
    if len(re.sub(r"\W+", "", text)) < 8:
        return 0
    if not TASK_NOUN.search(text) or not TASK_NOUN.search(center["text"]):
        return 0
    if (RECURRING.search(text) or NEGATION.search(text) or HYPO.search(text) or
            CONTENT_CONTEXT.search(text) or _looks_past(text) or _looks_rhetorical(text)):
        return 0
    direct = ASSIGN_DIRECT.search(text)
    deadline = DEADLINE.search(text)
    assign_time = ASSIGN_TIME.search(text)
    quiz_time = QUIZ_TIME.search(text)
    strict_noun = TASK_NOUN_STRICT.search(text)
    if not direct and not strict_noun:
        return 0
    if EXAMPLE.search(text) and not (direct or assign_time):
        return 0
    if EXAMPLE_HARD.search(text) and not (deadline or assign_time):
        return 0
    if RHETORICAL_HARD.search(text) and not (direct or assign_time):
        return 0
    action = ACTION_STRICT.search(text)
    if not (direct or (deadline and action) or (assign_time and (action or quiz_time))
            or quiz_time):
        return 0
    score = (3 if direct else 0) + (2 if strict_noun else 0) + \
            (2 if assign_time else 0) + (2 if deadline else 0) + \
            (1 if action else 0) + (1 if quiz_time else 0)
    return max(score, 1)


def _category(text: str) -> str:
    for name, pattern in CATEGORY_RULES:
        if pattern.search(text):
            return name
    return "other"


def _clean_title(text: str, category: str, lecture_title: str = "") -> str:
    topic = re.sub(r"[\s_\-—]+", "", str(lecture_title or ""))[:20] or "本讲"
    raw = str(text or "")
    if category == "paper":
        if re.search(r"(选题|题目)", raw):
            return "确定%s论文/报告选题" % topic
        if "论文" in raw:
            return "完成%s课程论文" % topic
        if "报告" in raw:
            return "完成%s报告" % topic
    if category == "reading":
        if "预习" in raw:
            return "预习%s内容" % topic
        if re.search(r"(阅读|材料|书目|文献)", raw):
            return "阅读%s材料" % topic
    if category == "lab":
        if re.search(r"编程.{0,8}作业", raw) or "作业" in raw:
            return "完成%s编程/上机作业" % topic if "编程" in raw else "完成%s作业" % topic
        if "上机" in raw:
            return "完成%s上机任务" % topic
        if "实验" in raw:
            return "完成%s实验" % topic
    if category == "quiz":
        return "准备%s随堂测验" % topic
    if category == "homework":
        if "思考题" in raw:
            return "完成%s思考题" % topic
        if "习题" in raw:
            return "完成%s习题" % topic
        if "作业" in raw:
            return "完成%s作业" % topic
        if "练习" in raw:
            return "完成%s练习" % topic
    value = re.sub(r"[，。！？；,.!?;：:]+", " ", raw)
    value = re.sub(r"^(嗯|啊|那个|就是|然后|所以|那么|好|我们|大家|同学们|今天|这节课|接下来)+",
                   " ", value)
    value = re.sub(r"\s+", " ", value).strip(" ，。！？；,.!?;：:、-—")
    value = re.sub(r"(啊|吧|呢|哈|嘛)$", "", value).strip()
    if len(value) > 42:
        value = value[:42].rstrip(" ，。！？；,.!?;：:、-—")
    label = {"homework": "课后作业", "reading": "预习/阅读", "paper": "论文/报告",
             "lab": "上机/实验", "quiz": "随堂测验准备"}.get(category, "课后任务")
    core = re.sub(r"(课后|任务|作业|思考题|练习|习题|这个|那个|\s)+", "", value)
    if len(core) < 3:
        value = ("%s%s" % (topic, label)) if topic != "本讲" else label
    return value[:60]


def _due_from_weekday(text: str, lecture_day: date) -> date | None:
    match = re.search(
        r"(?:(本周|这周|当周|下下周|下周)\s*(?:周|星期|礼拜)?|(?:周|星期|礼拜))"
        r"\s*([一二三四五六日天])", text)
    if not match:
        return None
    weeks = {"本周": 0, "这周": 0, "当周": 0, "下下周": 2, "下周": 1}.get(match.group(1), 0)
    weekday = WEEKDAY[match.group(2)]
    return lecture_day + timedelta(days=(weekday - lecture_day.isoweekday()) % 7 + 7 * weeks)


def _due_from_now(text: str, lecture_day: date) -> date | None:
    return lecture_day if re.search(r"(现在|马上|立即|当堂|下课前|放学前)", text) else None


def _due_from_relative_day(text: str, lecture_day: date) -> date | None:
    match = re.search(r"(今天|明天|后天|大后天)", text)
    if not match:
        return None
    word = match.group(1)
    if word == "今天":
        return lecture_day if re.search(r"今天.{0,10}(课后|课下|下课前|放学前|交|提交)", text) else None
    return lecture_day + timedelta(days={"明天": 1, "后天": 2, "大后天": 3}[word])


def _due_from_next_class(text: str, lecture_day: date) -> date | None:
    if re.search(r"(下节课|下次课|下讲|下次上课|下一次课)", text):
        return lecture_day + timedelta(days=7)
    if re.search(r"(本节课后|这节课后|今天课后|课下|课后)", text):
        return lecture_day
    return None


def _due_from_absolute(text: str, lecture_day: date) -> date | None:
    match = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]", text)
    if not match:
        return None
    month, day = int(match.group(1)), int(match.group(2))
    try:
        due = date(lecture_day.year, month, day)
    except ValueError:
        return None
    if due < lecture_day - timedelta(days=60) and lecture_day.month >= 10 and month <= 3:
        try:
            due = date(lecture_day.year + 1, month, day)
        except ValueError:
            pass
    return due


def _due_from_month(text: str, lecture_day: date) -> date | None:
    matches = list(re.finditer(r"(?:到|截止|前)\s*(\d{1,2})\s*月份?", text))
    if not matches:
        matches = list(re.finditer(r"(\d{1,2})\s*月份?", text))
    if not matches:
        return None
    month = int(matches[0].group(1))
    if not 1 <= month <= 12:
        return None
    year = lecture_day.year + (1 if month < lecture_day.month - 6 else 0)
    next_month = date(year + (1 if month == 12 else 0),
                      1 if month == 12 else month + 1, 1)
    return next_month - timedelta(days=1)


def _due_from_duration(text: str, lecture_day: date) -> date | None:
    match = re.search(
        r"(给|留)(你|大家)?\s*(一|两|二|三|四|五|六|七|八|九|十|\d+)\s*(天|周|星期|个月)\s*(时间|完成|之内|以内)?",
        text)
    if not match:
        match = re.search(
            r"(一|两|二|三|四|五|六|七|八|九|十|\d+)\s*(天|周|星期|个月)\s*(内|后|之内|以内)", text)
    if not match:
        return None
    amount = _cn_int(match.group(1))
    days = amount * {"天": 1, "周": 7, "星期": 7, "个月": 30}.get(match.group(2), 0)
    return lecture_day + timedelta(days=days) if days else None


def infer_due_date(text: str, lecture_date: Any) -> str:
    lecture_day = normalize_date(lecture_date)
    if lecture_day is None:
        return ""
    raw = str(text or "")
    if re.search(r"(期末前|考试前|放假前)", raw):
        return ""
    for resolver in (_due_from_now, _due_from_absolute, _due_from_month,
                     _due_from_weekday, _due_from_next_class,
                     _due_from_relative_day, _due_from_duration):
        due = resolver(raw, lecture_day)
        if due:
            return due.strftime("%Y-%m-%d")
    if re.search(r"(本周末|这周末|周末前)", raw):
        return (lecture_day + timedelta(days=(7 - lecture_day.isoweekday()) % 7)).strftime("%Y-%m-%d")
    if re.search(r"下周末", raw):
        return (lecture_day + timedelta(
            days=(7 - lecture_day.isoweekday()) % 7 + 7)).strftime("%Y-%m-%d")
    if re.search(r"(月底|月末)", raw):
        next_month = (lecture_day.replace(day=28) + timedelta(days=4)).replace(day=1)
        return (next_month - timedelta(days=1)).strftime("%Y-%m-%d")
    return ""


def _similar(first: str, second: str) -> float:
    first = re.sub(r"\W+", "", str(first or ""))
    second = re.sub(r"\W+", "", str(second or ""))
    if not first or not second:
        return 0.0
    if first in second or second in first:
        return 1.0
    grams_a = {first[i:i + 2] for i in range(len(first) - 1)}
    grams_b = {second[i:i + 2] for i in range(len(second) - 1)}
    if not grams_a or not grams_b:
        return 0.0
    return len(grams_a & grams_b) / float(min(len(grams_a), len(grams_b)))


def extract_tasks(segments: Iterable[dict[str, str]], *,
                  lecture_date: Any = "", lecture_title: str = "") -> list[dict[str, Any]]:
    rows = list(segments or [])
    candidates: list[dict[str, Any]] = []
    for index, segment in enumerate(rows):
        score = _score_window(segment, rows[max(0, index - 1):index + 2])
        if score <= 0:
            continue
        quote_parts = rows[max(0, index - 2):index + 3]
        quote = re.sub(r"\s+", " ", " ".join(part["text"] for part in quote_parts)).strip()
        if len(quote) > 300:
            quote = quote[:300].rstrip() + "…"
        category = _category(segment["text"])
        if category == "other":
            category = _category(quote)
        title = _clean_title(quote, category, lecture_title)
        candidates.append({
            "title": title,
            "summary": title,
            "due_date": infer_due_date(quote, lecture_date),
            "timestamp": segment["timestamp"],
            "quote": quote,
            "category": category,
            "confidence": round(min(0.95, 0.5 + score * 0.05), 2),
        })
    unique: list[dict[str, Any]] = []
    for item in candidates:
        duplicate = next((kept for kept in unique
                          if _similar(item["quote"], kept["quote"]) >= 0.72), None)
        if duplicate is None:
            unique.append(item)
            continue
        if item["confidence"] > duplicate["confidence"]:
            merged = duplicate["quote"]
            duplicate.update(item)
            if item["quote"] not in merged:
                duplicate["quote"] = (merged + " " + item["quote"])[:300]
    return unique


def render_tasks_block(tasks: list[dict[str, Any]]) -> str:
    lines = [HEADING]
    if not tasks:
        lines.append("- 本讲未识别到明确课后任务。")
        return "\n".join(lines)
    for task in tasks:
        due = task.get("due_date") or "未提及"
        inferred = "（推断）" if task.get("due_date") else ""
        lines.append("- **[%s]** %s ｜ 截止：%s%s ｜ 原话：“%s” `%s`"
                     % (LABELS.get(task.get("category"), "课后任务"),
                        task.get("title"), due, inferred,
                        task.get("quote"), task.get("timestamp")))
    return "\n".join(lines)


def ensure_tasks_block(markdown_path: Path, tasks: list[dict[str, Any]]) -> bool:
    """讲义末尾缺少静态任务区块时补写；已有则不动。返回是否写入。"""
    path = Path(markdown_path)
    text = path.read_text(encoding="utf-8")
    if HEADING in text:
        return False
    block = render_tasks_block(tasks)
    atomic_write_text(path, text.rstrip() + "\n\n" + block + "\n")
    return True


def load_tasks(work_dir: Path) -> list[dict[str, Any]]:
    for name in (TASK_JSON, LEGACY_JSON):
        path = Path(work_dir) / name
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        tasks = data.get("tasks") if isinstance(data, dict) else None
        return [task for task in (tasks or []) if isinstance(task, dict)]
    return []


def extract_from_work(work_dir: str | Path, *, session_id: str = "",
                      lecture_date: Any = "", lecture_title: str = "",
                      source_name: str = "") -> dict[str, Any]:
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []
    transcript = work / "transcript.json"
    segments: list[dict[str, str]] = []
    if transcript.is_file():
        segments = load_segments(transcript)
        if not segments:
            warnings.append("transcript.json 中没有可用片段。")
    else:
        warnings.append("缺少 transcript.json，任务列表降级为空。")
    tasks: list[dict[str, Any]] = []
    if segments:
        try:
            tasks = extract_tasks(segments, lecture_date=lecture_date,
                                  lecture_title=lecture_title)
        except Exception as exc:  # noqa: BLE001  单讲解析失败不得影响主产物
            warnings.append(f"任务抽取失败（{type(exc).__name__}），已降级为空列表。")
    payload = {
        "schema_version": "1",
        "session_id": str(session_id or work.name),
        "lecture_date": str(lecture_date or ""),
        "title": str(lecture_title or ""),
        "source": transcript.name if transcript.is_file() else "",
        "source_name": str(source_name or ""),
        "task_count": len(tasks),
        "tasks": tasks,
        "warnings": warnings,
    }
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    markdown = render_tasks_block(tasks) + "\n"
    for name in (TASK_JSON, LEGACY_JSON):
        atomic_write_text(work / name, serialized)
    for name in (TASK_MD, LEGACY_MD):
        atomic_write_text(work / name, markdown)
    payload["json_path"] = str(work / TASK_JSON)
    payload["md_path"] = str(work / TASK_MD)
    return payload
