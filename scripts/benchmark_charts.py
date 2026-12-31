"""Render the archived gallery, full comparison and localized README charts from local evidence."""

from hashlib import sha256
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
     ("SWE-smith", "Group by model"), ("SWE-smith", "按模型统计结果")),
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


def localized_tables(write=False):
    """Render the archived values once from the English source, with reviewed Chinese labels."""
    translated = REPORT.with_suffix(".zh-CN.md")
    english = [line for line in REPORT.read_text(encoding="utf-8").splitlines() if line.startswith("|")]
    lines = translated.read_text(encoding="utf-8").splitlines()
    table = [i for i, line in enumerate(lines) if line.startswith("|")]
    if len(english) != len(table):
        raise ValueError(f"{translated} must retain all archived rows")
    headers = {
        "| Suite | CPU | Rows | Runs per successful row |": "| 套件 | CPU | 行数 | 每个成功用例的实测次数 |",
        "| Role | Version | Executable SHA-256 |": "| 角色 | 版本 | 可执行文件 SHA-256 |",
    }
    captions = []
    workloads = False
    for line, index in zip(english, table):
        expected = headers.get(line, line)
        if line.startswith("| Workload |"):
            workloads = True
            expected = line.replace("| Workload |", "| 负载 |", 1)
        elif workloads and line.startswith("| "):
            caption = lines[index].split("|", 2)[1]
            captions.append(caption.strip())
            expected = "|" + caption + "|" + line.split("|", 2)[2]
        if lines[index] != expected:
            if not write:
                raise ValueError(f"{translated}:{index + 1} differs from {REPORT}")
            lines[index] = expected
    if sha256("\n".join(captions).encode()).hexdigest() != "5cd993d2f647a1bbc0c0b0d940ef9d7efff938f6c49a6930f4ff351651aaa4f4":
        raise ValueError(f"{translated} changed the historical workloads or their order")
    if write:
        translated.write_text("\n".join(lines) + "\n", encoding="utf-8")


def column_limit(rows, metric):
    """Retain the original upper bound of four equal intervals per metric."""
    maximum = max((float(pair[metric]) for row in rows for pair in row if pair), default=0)
    unit = 100 if maximum >= 1000 else 10
    return max(1, ceil(maximum / (4 * unit))) * 4 * unit


# The logo's terracotta marks rjaq in every chart. Darker text keeps small values legible.
STYLE = """<style>
text { font: 18px system-ui, "Noto Sans CJK SC", sans-serif; font-variant-numeric: tabular-nums; fill: #252421 }
.paper { fill: #faf9f5; stroke: #ded9d1 }
.band { fill: #f2efe9 } .rule { stroke: #e2ded6 }
.heading { font-size: 17px; font-weight: 600 }
.tool { font-family: ui-monospace, "Liberation Mono", monospace }
.name, .focus { font-weight: 700 }
.detail, .unit, .foot { fill: #615c55; font-size: 16px }
.foot { font-size: 15px }
.focus { fill: #8f472f }
.track, .bar { stroke-linecap: round; stroke-width: 9 }
.track { stroke: #f1ede7 } .bar { stroke: #86817a } .accent { stroke: #b8745d }
.icon { fill: none; stroke: #8f472f; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round }
@media (max-width: 600px) {
  text { font-family: Arial, "Liberation Sans", "Noto Sans CJK SC", sans-serif; font-size: 23px }
  .heading, .name, .unit, .detail { font-size: 20px }
  .foot { font-size: 18px }
}
@media (prefers-color-scheme: dark) {
  text { fill: #f6f3ed } .paper { fill: #1e1c1a; stroke: #48433f }
  .band { fill: #2b2724 } .rule { stroke: #403b36 }
  .detail, .unit, .foot { fill: #bfb8af } .icon { stroke: #d9957e }
  .focus { fill: #efb8a4 }
  .track { stroke: #37322d } .bar { stroke: #9e978f } .accent { stroke: #d9957e }
}
</style>"""


def render(versions, table, workloads, title, zh):
    rows = [table[name] for name, _, _ in workloads]
    headers = (("场景", "工具", "耗时", "峰值常驻内存") if zh else
               ("Workload", "Tool", "Wall time", "Peak RSS"))
    units = ("ms", "MiB")
    if workloads is PUBLIC:
        # Different input sizes make a single scale unreadable on the small BFCL control.
        limits = (None, None)
        note = ("数值越小越好。各场景的耗时和内存分别按最大值缩放。" if zh else
                "Lower is better. Each metric scales to the maximum per task.")
    else:
        limits = tuple(column_limit(rows, metric) for metric in range(2))
        note = ("数值越小越好。每列共用同一刻度。" if zh else
                "Lower is better. Each column uses one scale.")
    if workloads is BUDGETS:
        note += " rjaq 的共享预算为 1 MiB。" if zh else " rjaq uses a shared 1 MiB budget."

    row_height, bar_width = 108, 180
    bottom = 50 + row_height * len(rows)
    height = bottom + 46
    chart = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 936 {height}" width="936" height="{height}" role="img">',
        f'<title>{escape(title)}</title>',
        f'<desc>{headers[2]} (ms) · {headers[3]} (MiB) · {escape(" · ".join(versions))} · {note}</desc>',
        STYLE,
        f'<rect class="paper" x=".5" y=".5" width="935" height="{height - 1}" rx="13"/>',
        '<path class="band" d="M1 50V13Q1 1 13 1H923Q935 1 935 13V50Z"/>',
        '<circle class="icon" cx="321" cy="25" r="9"/><path class="icon" d="M321 20V25L325 27"/>',
        '<path class="icon" d="M638 18H658V30H638ZM642 22V26M647 22V26M652 22V26M642 30V33M648 30V33M654 30V33"/>',
    ]

    def text(x, y, value, style="", align="start"):
        chart.append(f'<text x="{x}" y="{y}" class="{style}" text-anchor="{align}">{escape(value)}</text>')

    for x, heading in zip((24, 240, 340, 668), headers):
        text(x, 31, heading, "heading")
    # Left endpoint of each track and right edge of its numeric label.
    columns = ((316, 606), (642, 912))
    for (_, end), unit, limit in zip(columns, units, limits):
        text(end, 31, f"0–{limit} {unit}" if limit else unit, "unit", "end")

    for i, ((_, en, cn), row) in enumerate(zip(workloads, rows)):
        label, detail = cn if zh else en
        top = 50 + i * row_height
        chart.append(f'<path class="rule" d="M1 {top}H935"/>')
        text(24, top + 46, label, "name")
        text(24, top + 76, detail, "detail")
        for j, tool in enumerate(TOOLS):
            text(240, top + 30 + 30 * j, tool, "tool focus" if j == 0 else "tool")
        for metric, (x, end) in enumerate(columns):
            maximum = limits[metric]
            if maximum is None:
                maximum = max((float(pair[metric]) for pair in row if pair), default=0)
            for j, pair in enumerate(row):
                y = top + 24 + 30 * j
                if pair is None:
                    text(end, y + 6, "不支持" if zh else "Unsupported", "detail", "end")
                    continue
                value = pair[metric]
                width = bar_width * float(value) / maximum if maximum else 0
                # Round caps leave a visible point even for subpixel measurements.
                chart.append(f'<path class="track" d="M{x} {y}h{bar_width}"/>')
                style = "bar accent" if j == 0 else "bar"
                chart.append(f'<path class="{style}" d="M{x} {y}h{width:.2f}"/>')
                text(end, y + 6, value, "focus" if j == 0 else "", "end")
    chart.append(f'<path class="rule" d="M1 {bottom}H935"/>')
    text(24, bottom + 28, note, "foot")
    text(912, bottom + 28, " · ".join(versions), "foot", "end")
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
    import paper
    from stable_evidence import load_comparison
    from stable_report import comparison, figure_path

    data = load_comparison(Path.cwd())
    comparison(data, write=True)
    paper.update(data, write=True)
    if data and data["channel"] == "stable":
        for suffix in ("", ".zh-CN"):
            for name in ("latency", "workloads"):
                print(figure_path(name, suffix))
    localized_tables(write=True)
    for path, chart in charts():
        path.write_text(chart, encoding="utf-8")
        print(path)
