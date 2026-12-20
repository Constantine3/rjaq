"""Render the README charts from the stable-release table in docs/ai-benchmarks.md."""

from html import escape
from math import ceil, isfinite
from pathlib import Path

REPORT = Path("docs/ai-benchmarks.md")
TOOLS = ("rjaq", "jq", "jaq")
# Report row, English caption, Chinese caption. Each caption occupies two lines.
TRACES = [
    ("Select failed tool calls",
     ("Filter failed calls", "100,000 calls"), ("筛选失败调用", "100,000 次调用")),
    ("Filter tool calls by status and duration",
     ("Status + duration", "100,000 calls"), ("按状态和耗时筛选", "100,000 次调用")),
    ("Count errors in 100,000 calls",
     ("Count errors", "100,000 calls"), ("统计错误", "100,000 次调用")),
    ("Find span links and missing parents in 128 traces",
     ("Check span links", "128 traces"), ("检查父子关系", "128 条轨迹")),
]


WORKLOADS = [
    ("Read token count via `--stream` past one 64 MiB string",
     ("Read token count", "64 MiB · --stream"), ("读取 token 数", "64 MiB · --stream")),
    ("Read 4 context statistics",
     ("Model context", "4 fields & metrics"), ("模型上下文", "提取 4 项信息")),
    ("Resolve 18,432 out-of-order snapshots",
     ("Latest snapshots", "18,432 out of order"), ("取最新快照", "18,432 条乱序记录")),
    ("Sum token usage across 1,536 turns",
     ("Sum tokens", "1,536 turns"), ("汇总 token 用量", "1,536 轮对话")),
    ("Measure 4,096 MCP tool attempts",
     ("MCP tools", "4,096 attempts"), ("MCP 工具", "4,096 次调用尝试")),
]


PUBLIC = [
    ("Count messages in 3,013 SWE-smith trajectories",
     ("SWE-smith", "Count messages"), ("SWE-smith", "统计消息数")),
    ("Group SWE-smith outcomes by model",
     ("SWE-smith", "Group outcomes"), ("SWE-smith", "按模型统计结果")),
    ("Count turns in 200 BFCL tasks",
     ("BFCL", "Count turns"), ("BFCL", "统计对话轮次")),
]


BUDGETS = [
    ("Count distinct IDs in two nested groups",
     ("Nested counts", "200,000 IDs each"), ("嵌套去重计数", "每组 200,000 个 ID")),
    ("Emit 200,000 latest call objects",
     ("Result objects", "200,000 calls"), ("结果对象", "200,000 次调用")),
    ("Emit two nested arrays of 200,000 counts",
     ("Nested arrays", "200,000 items each"), ("嵌套数组", "每组 200,000 项")),
    ("Sum tokens after projecting 200,000 call objects",
     ("Sum latest tokens", "200,000 objects"), ("汇总最新 token 数", "200,000 个对象")),
    ("Group 200,000 calls again by latest token count",
     ("Regroup by tokens", "200,000 calls"), ("按 token 数再次分组", "200,000 次调用")),
    ("Join 2,048 response chunks into one 16 MiB string",
     ("Join one response", "2,048 chunks"), ("拼接单条回复", "2,048 个分片")),
    ("Compute three nested statistics and emit token arrays",
     ("Shared budget", "3 nested statistics"), ("共享预算", "3 项嵌套统计")),
]


GROUPS = [
    ("Sum latest tokens for 200,000 ordered call IDs",
     ("Ordered IDs", "200,000 calls"), ("有序数字 ID", "200,000 次调用")),
    ("Sum latest tokens for 200,000 shuffled call IDs",
     ("Shuffled IDs", "200,000 calls"), ("乱序数字 ID", "200,000 次调用")),
    ("Count 200,000 distinct shuffled call IDs",
     ("Count distinct IDs", "200,000 shuffled"), ("乱序 ID 去重计数", "200,000 次调用")),
    ("Sum latest tokens for 100,000 sparse call IDs",
     ("Sparse IDs", "100,000 calls"), ("稀疏数字 ID", "100,000 次调用")),
    ("Sum latest tokens for 100,000 string call IDs",
     ("String IDs", "100,000 calls"), ("字符串 ID", "100,000 次调用")),
    ("Sum latest tokens for 100,000 run and call ID pairs",
     ("Run + call IDs", "100,000 pairs"), ("运行与调用 ID", "100,000 对复合键")),
]


def read_table():
    section = REPORT.read_text(encoding="utf-8").split("## Stable releases\n", 1)[1]
    section = section.split("\n## ", 1)[0]
    header, *data = [[cell.strip() for cell in line.split("|")[1:-1]]
                     for line in section.splitlines() if line.startswith("| ")]
    if [v.split()[0] for v in header[1:]] != list(TOOLS):
        raise ValueError("Unexpected tool order in the stable-release table")
    rows = {}
    for name, *cells in data:
        if name in rows or len(cells) != len(TOOLS):
            raise ValueError(f"Invalid benchmark row {name}")
        rows[name] = [None if v == "—" else v.split(" / ") for v in cells]
        for pair in rows[name]:
            if pair and (len(pair) != 2 or not all(isfinite(float(v)) and float(v) >= 0 for v in pair)):
                raise ValueError(f"Invalid time or memory figure for {name}")
    return header[1:], rows


def render(versions, table, workloads, title, zh):
    rows = [table[name] for name, _, _ in workloads]
    titles = ("耗时 (ms)", "峰值常驻内存 (MiB)") if zh else ("Wall time (ms)", "Peak RSS (MiB)")
    lower = "越短越好" if zh else "Shorter is better"
    missing = "不支持" if zh else "Unsupported"
    bottom = 116 + 81 * len(rows)
    relative = workloads is PUBLIC
    note = ("每行按该项最大值缩放" if zh else "Each row scales to its maximum") if relative else ""
    chart = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {bottom + 8}" width="960" height="{bottom + 8}" role="img">',
        f'<title>{escape(title)}</title>',
        '<desc>' + escape(" · ".join(versions + [*titles, lower])) + '</desc>',
        '''<style>
text { font-family: system-ui, "Noto Sans SC", sans-serif; fill: #182739; font-size: 17px; font-variant-numeric: tabular-nums }
.bg { fill: #ffffff } .rule { stroke: #dce3ea } .axis { stroke: #aab6c3 }
.label { font-weight: 700 } .note { fill: #536377; font-size: 15px }
.rjaq { fill: #008367 } .jq { fill: #4775bc } .jaq { fill: #c4751d }
@media (prefers-color-scheme: dark) {
  text { fill: #e6edf3 } .bg { fill: #0d1117 } .note { fill: #aebdce }
  .rule { stroke: #2a3645 } .axis { stroke: #526174 }
  .rjaq { fill: #49d5ae } .jq { fill: #81adff } .jaq { fill: #f5b35d }
}
</style>''',
        f'<rect class="bg" width="960" height="{bottom + 8}"/>',
    ]

    def text(x, y, value, style="", align="start"):
        chart.append(f'<text x="{x}" y="{y}" class="{style}" text-anchor="{align}">{escape(value)}</text>')

    for i, (tool, version) in enumerate(zip(TOOLS, versions)):
        x = 16 + i * 157
        chart.append(f'<rect class="{tool}" x="{x}" y="18" width="24" height="12" rx="2"/>')
        text(x + 33, 30, version, "label")
    if relative:
        text(500, 30, note, "note")
    elif workloads is BUDGETS:
        text(500, 30, "rjaq 共享 1 MiB" if zh else "rjaq · 1 MiB shared", "note")
    text(944, 30, lower, "note", "end")
    text(16, 78, "场景" if zh else "Workload", "label")
    for i, (_, en, cn) in enumerate(workloads):
        y = 116 + i * 81
        title, detail = cn if zh else en
        chart.append(f'<path class="rule" d="M16 {y}H944"/>')
        text(16, y + 36, title, "label")
        text(16, y + 59, detail, "note")
        for j, tool in enumerate(TOOLS):
            text(225, y + 24 + j * 22, tool, "note", "end")

    for metric, x in enumerate((240, 605)):
        values = [float(pair[metric]) for row in rows for pair in row if pair]
        unit = 100 if max(values) >= 1000 else 10
        step = max(1, ceil(max(values) / (4 * unit))) * unit
        text(x, 78, titles[metric], "label")
        for tick in range(5):
            pos = x + tick * 66
            text(pos, 105, f"{tick * 25}%" if relative else str(tick * step), "note", "middle")
            style = "rule" if tick else "axis"
            chart.append(f'<path class="{style}" d="M{pos} 116V{bottom}"/>')
        for i, row in enumerate(rows):
            if relative:
                step = max(float(pair[metric]) for pair in row if pair) / 4
            for j, (tool, pair) in enumerate(zip(TOOLS, row)):
                y = 134 + i * 81 + j * 22
                if pair is None:
                    chart.append(f'<rect class="bg" x="{x + 1}" y="{y - 10}" width="264" height="20"/>')
                    text(x + 8, y + 6, missing, "note")
                    continue
                value = pair[metric]
                width = 66 * float(value) / step
                chart.append(f'<rect class="{tool}" x="{x}" y="{y - 6}" width="{width:.2f}" height="12" rx="1"/>')
                text(x + 339, y + 6, value, "label" if j == 0 else "", "end")
    return "\n".join(chart + ["</svg>", ""])


def charts():
    versions, rows = read_table()
    for stem, workloads, en, cn in [
        ("trace-benchmarks", TRACES, "Trace filters and OpenTelemetry span links", "轨迹筛选和 OpenTelemetry 父子关系"),
        ("budget-benchmarks", BUDGETS, "Groups, pipelines and JSON output", "分组、流水线和 JSON 输出"),
        ("public-benchmarks", PUBLIC, "Public agent data", "公开智能体数据性能对比"),
        ("ai-benchmarks", WORKLOADS, "AI log benchmarks", "AI 日志性能对比"),
        ("group-benchmarks", GROUPS, "Grouping call snapshots", "调用快照分组性能对比"),
    ]:
        for suffix in ("", ".zh-CN"):
            path = REPORT.with_name(f"{stem}{suffix}.svg")
            yield path, render(versions, rows, workloads, cn if suffix else en, bool(suffix))


if __name__ == "__main__":
    for path, chart in charts():
        path.write_text(chart, encoding="utf-8")
        print(path)
