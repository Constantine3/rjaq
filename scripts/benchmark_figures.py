"""Render the two overview SVGs from verified data using the Python standard library."""

import random
from html import escape as esc
from itertools import pairwise
from math import ceil, floor, log, log2, log10
from statistics import median

from benchmark_latency import RUNS
from stable_evidence import CLI, require
from stable_evidence import RUNS as GROUP_RUNS

TASKS = ("swe-messages", "swe-outcomes", "bfcl-turns", "projection", "wide")
W = 1440
INK = "#182530"
TEXT = "#354657"
LIGHT = "#dde3e8"
GRID = "#d3dbe1"
SOFT = "#536575"
RUST = "#b04318"
OCEAN = "#126594"
STEEL = "#435767"
BG = "#ffffff"
SANS = "Liberation Sans,Arial,Noto Sans CJK SC,Source Han Sans SC,sans-serif"
SERIF = "Liberation Serif,Times New Roman,Noto Serif CJK SC,serif"
MONO = "Liberation Mono,Consolas,monospace"


def f(v):
    return f"{v:.3f}".rstrip("0").rstrip(".") if v else "0"


class Figure:
    def __init__(self, h, title, description, locale):
        self.h = h
        self.zh = locale == "zh-CN"
        self.lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" xml:lang="{locale}" width="{W}" height="{h}" viewBox="0 0 {W} {h}" role="img" aria-labelledby="title description">',
            f'<title id="title">{esc(title)}</title>',
            f'<desc id="description">{esc(description)}</desc>',
            f'<rect width="{W}" height="{h}" fill="{BG}"/>',
        ]

    def text(self, x, y, value, size=23, color=INK, align="start", weight=400, font=SANS, rotate=0, slant=False):
        tr = f' transform="rotate({rotate} {f(x)} {f(y)})"' if rotate else ""
        style = ' font-style="italic"' if slant else ""
        self.lines.append(
            f'<text x="{f(x)}" y="{f(y)}" font-family="{font}" font-size="{size}" font-weight="{weight}" text-anchor="{align}" fill="{color}"{tr}{style}>{esc(str(value))}</text>'
        )

    def rect(self, x, y, w, h, fill=BG, opacity=1):
        self.lines.append(
            f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" fill="{fill}" opacity="{opacity}"/>'
        )

    def path(self, d, stroke=INK, width=1.8, fill="none", dash=None, opacity=1):
        pattern = f' stroke-dasharray="{dash}"' if dash else ""
        self.lines.append(
            f'<path d="{d}" stroke="{stroke}" stroke-width="{width}" stroke-linejoin="round" fill="{fill}"{pattern} opacity="{opacity}"/>'
        )

    def line(self, x0, y0, x1, y1, c=INK, lw=1.8, dash=None, opacity=1):
        self.path(f"M{f(x0)},{f(y0)}L{f(x1)},{f(y1)}", c, lw, dash=dash, opacity=opacity)

    def dot(self, x, y, r, c, opacity=1, edge="none", width=0):
        self.lines.append(
            f'<circle cx="{f(x)}" cy="{f(y)}" r="{f(r)}" fill="{c}" fill-opacity="{opacity}" stroke="{edge}" stroke-width="{width}"/>'
        )

    def marker(self, x, y, t, r=8):
        color = ink(t)
        if t == "rjaq":
            z = r * 1.35
            self.path(
                f"M{f(x)},{f(y - z)} L{f(x + z)},{f(y)} {f(x)},{f(y + z)} {f(x - z)},{f(y)}Z", BG, 1.55, color
            )
        elif t == "qj":
            z = r * 0.98
            self.path(f"M{f(x - z)},{f(y - z)} h{f(2 * z)} v{f(2 * z)} h-{f(2 * z)}Z", BG, 1.55, color)
        else:
            self.dot(x, y, r, color, 1, BG, 1.55)

    def heading(self, x, y, letter, title):
        self.text(x, y, f"({letter})", 30, INK, weight=700, font=SERIF)
        self.text(x + 46, y, title, 27 if self.zh else 29, INK, weight=700, font=SERIF)

    def group(self, label):
        self.lines.append("<g><title>" + esc(label) + "</title>")

    def endgroup(self):
        self.lines.append("</g>")

    def svg(self):
        return "\n".join(self.lines + ["</svg>", ""])


def ink(tool):
    return {"rjaq": RUST, "qj": OCEAN}.get(tool, STEEL)


def logscale(lo, hi, a, b):
    return lambda v: a + (b - a) * log(v / lo) / log(hi / lo)


def grid(fig, position, ticks, start, end, vertical=True):
    for v in ticks:
        x = position(float(v))
        if vertical:
            fig.line(x, start, x, end, GRID, 1.2, "4 5")
            fig.line(x, end, x, end + 7, INK, 1.7)
            fig.text(x, end + 32, v, 22, TEXT, "middle")
        else:
            fig.line(start, x, end, x, GRID, 1.2, "4 5")
            fig.line(start - 7, x, start, x, INK, 1.7)
            fig.text(start - 15, x + 7, v, 22, TEXT, "end")


def axis(values, low, high, ticks):
    """Keep the original scale whenever it fits and expand both panels for new extremes."""
    lo, hi = min(low, min(values) * 0.9), max(high, max(values) * 1.1)
    if (lo, hi) == (low, high):
        return lo, hi, ticks
    decades = range(floor(log10(lo)), ceil(log10(hi)))
    candidates = [m * 10**i for i in decades for m in (1, 2, 5) if lo <= m * 10**i <= hi]
    return lo, hi, [f"{v:g}" for v in candidates[::ceil(len(candidates) / 7)]]


def latency_chart(latency, zh):
    """The two panels show the same runs. Never crop a slow observation."""
    r = latency["samples"]
    xlo, xhi, xticks = axis([ms for t in CLI for ms in r[t]["first"]], 0.45, 15, [0.5, 1, 2, 5, 10])
    ylo, yhi, yticks = axis([ms for t in CLI for ms in r[t]["full"]], 3.6, 360, [5, 10, 20, 50, 100, 200])

    def tr(en, cn):
        return cn if zh else en

    names = sorted(CLI, key=lambda t: median(r[t]["first"]))
    med = {t: (median(r[t]["first"]), median(r[t]["full"])) for t in names}
    best = {
        t
        for t in names
        if not any(a <= med[t][0] and b <= med[t][1] and (a, b) != med[t] for a, b in med.values())
    }
    # P95 is the nearest rank, excluding the warm-up.
    p95s = {t: sorted(r[t]["first"])[RUNS * 95 // 100 - 1] for t in names}
    minima = min(a for a, b in med.values()), min(p95s.values()), min(b for a, b in med.values())
    title = tr(
        "First-result and completion latency on 40,000 JSONL records", "从 40,000 条 JSONL 记录中提取词元数"
    )
    alt = tr("Medians in ms, first result and completion. ", "单位为毫秒，依次为首条和整批的中位数。")
    alt += " · ".join(f"{t} ({a:.2f}, {b:.2f})" for t, (a, b) in med.items())
    fig = Figure(624, title, alt, "zh-CN" if zh else "en")
    fig.heading(14, 38, "a", tr("First result vs. completion", "首条响应与整批完成时间"))
    fig.heading(667, 38, "b", tr("Latency distribution and percentiles", "响应延迟分布与分位数"))
    # Equal physical distances represent equal ratios on each axis.
    xl, xr, yt, yb = 103, 600, 83, 450
    X = logscale(xlo, xhi, xl, xr)
    Y = logscale(ylo, yhi, yb, yt)
    # Trace the staircase in both directions. Its shape follows the measured
    # medians, including ties, without assuming a particular tool wins.
    frontier = sorted({(X(med[t][0]), Y(med[t][1])) for t in best})
    x0, y0 = frontier[0]
    outline = f"M{f(x0)},{yt}V{f(y0)}" + "".join(f"H{f(x)}V{f(y)}" for x, y in frontier[1:])
    shade = f"M{f(x0)},{f(y0)}V{yt}H{xr}V{f(frontier[-1][1])}"
    for current, previous in pairwise(reversed(frontier)):
        shade += f"H{f(current[0])}V{f(previous[1])}"
    fig.path(shade + "Z", "none", 0, "#f0f4f7")
    grid(fig, X, xticks, yt, yb)
    grid(fig, Y, yticks, xl, xr, False)
    fig.path(f"M{xl},{yt}V{yb}H{xr}", INK, 2.1)
    fig.path(outline + f"H{xr}", "#8999a7", 1.9, dash="8 5")
    fig.text(30, (yt + yb) / 2, tr("Completion time (ms)", "整批完成时间（ms）"), 24, INK, "middle", rotate=-90)
    fig.text((xl + xr) / 2, yb + 67, tr("Time to first result (ms)", "首条响应延迟（ms）"), 24, INK, "middle")
    # Positions are nudges in display units, never changes to the data.
    nudges = {
        "rjaq": (21, -15),
        "gojq": (21, 7),
        "jaq": (-21, -13),
        "jq": (21, 7),
        "qj": (-22, -12),
        "zq": (18, -14),
        "sjq": (15, 30),
    }
    for t in names:
        a, b = med[t]
        x, y = X(a), Y(b)
        c = ink(t)
        fig.group(f"{t} · {a:.3f} ms / {b:.3f} ms")
        for a_run, b_run in zip(r[t]["first"], r[t]["full"]):
            fig.dot(X(a_run), Y(b_run), 2.25, c, 0.23)
        fig.marker(x, y, t, 7.5 if t in best else 6)
        dx, dy = nudges[t]
        if (dx < 0 and x < xl + 84) or (dx > 0 and x > xr - 84):
            dx = -dx
        if y + dy < yt + 16 or y + dy > yb - 6:
            dy = 23 if y < yt + 25 else -16
        fig.text(
            x + dx,
            y + dy,
            t,
            25 if t in best else 24,
            c if t in best else INK,
            "start" if dx > 0 else "end",
            700 if t in best else 400,
            MONO,
        )
        fig.endgroup()
    # Identify the slowest first line, keeping its paired completion time.
    tail = max(names, key=lambda t: max(r[t]["first"]))
    outlier = max(range(RUNS), key=lambda i: r[tail]["first"][i])
    xx, yy = X(r[tail]["first"][outlier]), Y(r[tail]["full"][outlier])
    direction = 1 if yy < yt + 46 else -1
    fig.line(xx - 7, yy + direction * 7, xx - 20, yy + direction * 21, ink(tail), 1.25)
    label = tr(f"{tail}, run {outlier + 1}", f"{tail} 第 {outlier + 1} 次")
    fig.text(xx - 25, yy + direction * 29, label, 20, ink(tail), "end")
    fig.text(158, 361, tr("Better", "更优"), 22, SOFT)
    fig.path("M187,370L144,410 M145,392L144,410L162,408", SOFT, 2.2)
    # Each observation appears once. Vertical jitter is independent of latency.
    left, right = 749, 1134
    dx = logscale(xlo, xhi, left, right)
    label_y = 99
    fig.text(668, label_y, tr("Tool", "工具"), 21, SOFT)
    fig.text((left + right) / 2, label_y, tr("First result, 100 runs", "首条响应（100 次）"), 21, SOFT, "middle")
    fig.text(1234, 71, tr("First (ms)", "首条（ms）"), 21, TEXT, "middle")
    fig.text(1382, 71, tr("Total (ms)", "整批（ms）"), 21, TEXT, "middle")
    for xx, header in [(1209, "P50"), (1308, "P95"), (1426, "P50")]:
        fig.text(xx, label_y, header, 21, SOFT, "end")
    fig.line(664, 114, 1428, 114, INK, 1.65)
    grid(fig, dx, xticks, 115, yb)
    rng = random.Random(617)
    for i, t in enumerate(names):
        y = 138 + 48 * i
        c = ink(t)
        fig.line(left, y, right, y, LIGHT, 1.0)
        fig.text(669, y + 8, t, 23, c if t in best else INK, weight=700 if t in best else 400, font=MONO)
        a, b = med[t]
        p95 = p95s[t]
        fig.group(f"{t} · P50 {a:.3f} ms · P95 {p95:.3f} ms")
        coords = [(dx(timing), y + rng.uniform(-13, 13)) for timing in r[t]["first"]]
        for x, yy in coords:
            fig.dot(x, yy, 2.6, c, 0.38)
        if t == tail:
            ox, oy = coords[outlier]
            fig.text(ox - 12, oy + 5, f"{r[t]['first'][outlier]:.2f}", 19, ink(t), "end")
        fig.line(dx(a), y - 17, dx(a), y + 17, BG, 6.4)
        fig.line(dx(a), y - 17, dx(a), y + 17, c, 3.5)
        fig.endgroup()
        for j, (x, v) in enumerate([(1209, a), (1308, p95), (1426, b)]):
            win = v == minima[j]
            fig.text(x, y + 8, f"{v:.2f}", 23, c if win else INK, "end", 700 if win else 400)
    fig.line(664, yb, 1428, yb, INK, 1.65)
    fig.text(
        (left + right) / 2, yb + 67, tr("Time to first result (ms)", "首条响应延迟（ms）"), 24, INK, "middle"
    )
    fig.line(12, 541, 1428, 541, GRID, 1.5)
    fig.text(
        13,
        573,
        tr(
            "JSONL field projection  ·  40,000 records  ·  100 runs per tool  ·  Linux x86-64  ·  AMD EPYC, 8 logical CPUs  ·  "
            + latency["date"],
            "从 40,000 条 JSONL 记录中提取词元数  ·  每个工具 100 次  ·  Linux x86-64  ·  AMD EPYC，8 个逻辑 CPU  ·  "
            + latency["date"],
        ),
        22,
        INK,
        weight=700,
    )
    fig.text(
        13,
        604,
        tr(
            "Log scales. One dot per run. (a) Large symbols show medians. Shading marks times worse on both axes than at least one tool. (b) Lines show medians.",
            "时间轴采用对数刻度，每个小点为一次测量。(a) 大标记为中位数，阴影区表示两项均慢于至少一种工具。(b) 竖线为中位数。",
        ),
        20,
        TEXT,
    )
    return fig.svg()


def heat_color(ratio, step=1):
    # One monotone, continuous scale for both panels. Interpolate in log2 space.
    stops = [
        "#123c62",
        "#24698a",
        "#408ca3",
        "#64a8b7",
        "#85bfca",
        "#a6d2d9",
        "#bfdfe4",
        "#d4eaec",
        "#e2f1f2",
        "#eff6f6",
        "#f7f9fa",
    ]
    y = log2(ratio) / step
    require(-1e-8 <= y <= len(stops) - 1, "Color scale out of range")
    i = min(len(stops) - 2, int(y))
    rgb = [
        round((1 - y + i) * int(stops[i][a : a + 2], 16) + (y - i) * int(stops[i + 1][a : a + 2], 16))
        for a in (1, 3, 5)
    ]
    color = "#" + "".join(f"{v:02x}" for v in rgb)

    def linear(c):
        return c / 3294.6 if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4

    lum = sum(k * linear(n) for k, n in zip([0.2126, 0.7152, 0.0722], rgb))
    return color, ("#ffffff" if lum < 0.179 else "#08131d")


def workload_rows(data):
    """Only compare the five matching stdin-file groups. Native, pipe and CPU controls stay separate."""
    rows = {}
    for group in data["groups"]:
        task = group["id"]
        if task not in TASKS:
            continue
        cohort = {row["tool"]: row for row in group["rows"]}
        require(
            task not in rows
            and task == group["workload"]
            and group["mode"] == "same-cli"
            and group["transport"] == "stdin-file"
            and group["cores"] == data["cores"] == 8
            and group["runs"] == GROUP_RUNS == 5
            and set(cohort) == set(CLI)
            and len(group["rows"]) == len(CLI),
            f"Invalid comparison group {task}",
        )
        require(any(row["status"] == "verified" for row in cohort.values()), f"No matching outputs for {task}")
        rows[task] = cohort
    require(set(rows) == set(TASKS), "Incomplete workload matrix")
    return rows


def workloads_chart(data, zh):
    rows = workload_rows(data)
    # Expand the legend in whole powers of two if a new observation exceeds 1024×.
    step = 1
    for group in rows.values():
        for metric in ("ms", "mib"):
            values = [r[metric] for r in group.values() if r["status"] == "verified"]
            step = max(step, ceil(log2(max(values) / min(values)) / 10))

    def tr(en, cn):
        return cn if zh else en

    names = ("rjaq", *sorted(set(CLI) - {"rjaq"}))
    headings = [
        ("SWE-smith", tr("Messages", "统计消息")),
        ("SWE-smith", tr("By model", "按模型分组")),
        ("BFCL", tr("Turns", "统计轮数")),
        ("JSONL", tr("Projection", "提取词元数")),
        ("64 MiB", tr("Skip field", "跳过尾字段")),
    ]
    title = tr("Run time and memory across five JSON workloads", "五个 JSON 任务的耗时和峰值内存")
    desc = tr(
        "Median wall time and peak RSS by task. Underlined figures are minima.",
        "每项任务的耗时和峰值常驻内存中位数。下划线标注各列最小值。",
    )
    fig = Figure(630, title, desc, "zh-CN" if zh else "en")
    fig.heading(12, 39, "a", tr("Elapsed time (ms)", "整批耗时（ms）"))
    fig.heading(753, 39, "b", tr("Peak resident memory (MiB)", "峰值常驻内存（MiB）"))
    w = 121
    h = 48
    top = 128
    for side, x0 in enumerate((101, 829)):
        for i, name in enumerate(names):
            cy = top + (i + 0.5) * h
            fig.text(
                x0 - 16,
                cy + 8,
                name,
                24,
                RUST if name == "rjaq" else INK,
                "end",
                700 if name == "rjaq" else 400,
                MONO,
            )
        for j, task in enumerate(TASKS):
            x = x0 + w * j
            center = x + w / 2
            a, b = headings[j]
            fig.text(center, 86, a, 21, TEXT, "middle")
            fig.text(center, 115, b, 21, INK, "middle", 700)
            metric = ("ms", "mib")[side]
            values = [rows[task][n] for n in names]
            low = min(row[metric] for row in values if row["status"] == "verified")
            for i, (name, row) in enumerate(zip(names, values)):
                y = top + h * i
                if row["status"] != "verified":
                    require(row["status"] in ("mismatch", "failed"), "Review unranked workload outcome")
                    fig.rect(x + 1, y + 1, w - 2, h - 2, "#f4f4f4")
                    label = (
                        tr("Mismatch", "输出不符") if row["status"] == "mismatch" else tr("Failed", "执行失败")
                    )
                    fig.text(center, y + 31, label, 19, SOFT, "middle", slant=not zh)
                    continue
                v = row[metric]
                winner = v == low
                bg, fg = heat_color(v / low, step)
                fig.group(f"{name} · {a} {b} · {v:.2f} {'ms' if side == 0 else 'MiB'}")
                fig.rect(x + 1, y + 1, w - 2, h - 2, bg)
                label = f"{v:.2f}"
                fig.text(center, y + 31, label, 23.5, fg, "middle", 700 if winner else 400)
                if winner:
                    dx = (len(label) - 0.5) * 6.5
                    fig.line(center - dx, y + 36, center + dx, y + 36, fg, 1.75)
                fig.endgroup()
    fig.text(12, 511, tr("Relative to each column minimum", "相对各列最小值的倍数"), 22, INK)
    x0, x1 = (375 if not zh else 277), 1385
    fig.lines.append('<defs><linearGradient id="ratio">')
    for i in range(11):
        fig.lines.append(f'<stop offset="{10 * i}%" stop-color="{heat_color(2**i)[0]}"/>')
    fig.lines.append("</linearGradient></defs>")
    fig.rect(x0, 489, x1 - x0, 17, "url(#ratio)")
    for i in range(11):
        x = x0 + (x1 - x0) * i / 10
        fig.line(x, 506, x, 512, INK, 1.2)
        exponent = i * step
        legend = f"{2**exponent}×" if exponent <= 20 else f"2^{exponent}×"
        fig.text(x, 534, legend, 19, TEXT, "middle")
    fig.line(12, 552, 1428, 552, GRID, 1.5)
    fig.text(
        13,
        583,
        tr(
            "Same command per task  ·  5 runs per tool  ·  Linux x86-64  ·  AMD EPYC, 8 logical CPUs  ·  "
            + data["date"],
            "同一任务使用相同命令  ·  每个工具 5 次  ·  Linux x86-64  ·  AMD EPYC，8 个逻辑 CPU  ·  "
            + data["date"],
        ),
        22,
        INK,
        weight=700,
    )
    fig.text(
        13,
        614,
        tr(
            "Cells show medians. Lower is better. Underlining marks the best verified result in each column. Color encodes ratios on a log scale.",
            "单元格显示实测中位数，越低越好。下划线标记各列最优值。颜色按对数刻度表示相对倍数，输出不符或执行失败的结果不参与比较。",
        ),
        20,
        TEXT,
    )
    return fig.svg()
