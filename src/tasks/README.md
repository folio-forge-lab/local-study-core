# tasks · 侧链：逐字稿课后任务抽取（已实现）

从逐字稿中抽取「本讲课后任务」sidecar，作为笔记的强制保留小节。
本模块**只做本地静态抽取**；任务入池、DDL 管理与提醒推送属于外部私有前端，不在本仓库。

```powershell
python -m src.tasks extract inbox/<session_id> --work-root work --json
```

## 输入

| 来源 | 说明 |
| --- | --- |
| `work/<id>/transcript.json` | ASR 时间轴（必需；缺失时降级为空列表并记警告） |
| `meta.json` | `title` / `lecture_date` 等上下文 |

## 输出

```text
work/<session_id>/
├─ tasks.json                规范名（结构化任务）
├─ tasks.md                  规范名（静态「课后任务提示」区块）
├─ lecture_tasks.json        兼容别名（内容与 tasks.json 一致）
└─ lecture_tasks.md          兼容别名（内容与 tasks.md 一致）
```

`tasks.json`：

```json
{
  "schema_version": "1",
  "session_id": "2026-03-02_la-05",
  "lecture_date": "2026-03-02",
  "title": "线性变换与矩阵表示",
  "source": "transcript.json",
  "task_count": 1,
  "tasks": [
    {
      "title": "完成线性变换习题",
      "summary": "完成线性变换习题",
      "due_date": "2026-03-11",
      "timestamp": "00:00:03",
      "quote": "课后请大家完成习题三点一，下周三之前交。",
      "category": "homework",
      "confidence": 0.9
    }
  ],
  "warnings": []
}
```

## 关键规则

1. **证据完整**：每条任务带时间戳与原话摘录；`due_date` 由相对/绝对表述
   推断（周几、明天/后天、下节课、X 月 X 日、N 天/周内、周末、月底），
   认不出时留空，`due_hint` 由渲染层显示「未提及」。
2. **宁可漏、不可编**：否定句、假设句、复述旧事、纯举例、课堂叙事一律过滤。
3. **类别**：`homework` / `reading` / `paper` / `lab` / `quiz` / `other`。
4. **静态区块**：`render_tasks_block()` 生成固定标题「【本讲课后任务提示】」；
   `ensure_tasks_block()` 可在讲义缺失时补写，已有则不改。
5. **完全无状态**：不写日历、不写 DDL、不发通知、不访问网络。
6. **降级**：`transcript.json` 缺失或解析异常 → 空列表 + 警告，
   仍然写出 sidecar，不影响讲义主产物。

测试：`python -m unittest tests.test_tasks -v`。
