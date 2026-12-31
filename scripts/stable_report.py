"""Build and check the two public views of a verified, offline comparison."""

from html import escape, unescape
from pathlib import Path
import re
from textwrap import wrap
from math import ceil, floor, log10
from xml.etree import ElementTree

import benchmark_latency
from benchmark_charts import STYLE
from benchmark_figures import latency_chart, workloads_chart
from doc_pairs import LINK, link_targets, sections, visible_text
from stable_evidence import DUCKDB_THREADS, TOOLS, WORKLOADS


# Keep the supplemental latency cohort separate from the stable timing groups.
CHANNEL = {"candidate": ("Release candidate", "候选版"), "stable": ("Stable release", "稳定版")}
MODE = {"same-cli": ("Same command", "相同命令"), "native": ("Native equivalents", "原生等价查询")}
INPUT = {"stdin-file": ("File redirected to stdin", "文件重定向到标准输入"),
         "file": ("File path", "文件路径"), "pipe": ("Pipe", "管道")}
STATUS = {"excluded": ("Excluded", "已排除"), "unsupported": ("Unsupported", "不支持"),
          "mismatch": ("Mismatch", "结果不符"), "failed": ("Failed", "失败")}


def caption(group, zh):
    return " · ".join((group["title"][zh], MODE[group["mode"]][zh], INPUT[group["transport"]][zh]))


def display_name(tool, zh):
    if tool in DUCKDB_THREADS:
        count = DUCKDB_THREADS[tool]
        unit = "线程" if zh else "thread" if count == 1 else "threads"
        return f"DuckDB {count} {unit}"
    if tool == "super":
        return "SuperDB"
    if tool == "tq-raised":
        return "tq (128 MiB)"
    return tool


def ordered(rows):
    """Keep the measurement order except for placing thread settings side by side."""
    rows = list(rows)
    variants = sorted((row for row in rows if row["tool"] in DUCKDB_THREADS),
                      key=lambda row: DUCKDB_THREADS[row["tool"]])
    for row in rows:
        if row["tool"] in DUCKDB_THREADS:
            yield from variants
            variants = []
        else:
            yield row


def axis(rows, key):
    """Place the complete sample range on a labelled base-10 axis."""
    low = min(row["ranges"][key][0] for row in rows)
    high = max(row["ranges"][key][1] for row in rows)
    left = floor(log10(low))
    right = max(left + 1, ceil(log10(high)))

    def position(value):
        return (log10(value) - left) * 226 / (right - left)

    step = ceil((right - left) / 3)
    ticks = list(range(left, right, step)) + [right]
    if len(ticks) > 2 and right - ticks[-2] < step:
        ticks.pop(-2)
    return [(position(10 ** power), f"{10 ** power:g}") for power in ticks], position


def render_chart(data, group, zh):
    """The table keeps outcomes for every tool. Plot only verified distributions."""
    rows = [row for row in ordered(group["rows"]) if row["status"] == "verified"]
    skipped = len(group["rows"]) - len(rows)
    labels = [wrap(display_name(row["tool"], zh), 18) for row in rows]
    heights = [max(44, 25 * len(label) + 14) for label in labels]
    bottom = 160 + sum(heights)
    caption_text = caption(group, zh)
    stamp = f'{CHANNEL[data["channel"]][zh]} · {data["date"]}'
    metrics = [(254, "ms", "耗时" if zh else "Wall time", "ms"),
               (620, "mib", "峰值常驻内存" if zh else "Peak RSS", "MiB")]
    note = ("对数刻度 · 圆点为中位数，线段为最小值至最大值。越靠左越好。" if zh else
            "Log scale · Dots show medians. Lines span the full range. Lower is better.")
    foot = (f"{len(rows)} 项通过，另 {skipped} 项见结果表" if zh else
            f"{len(rows)} verified · {skipped} others in table")
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {bottom + 56}" '
        f'width="960" height="{bottom + 56}" role="img" aria-labelledby="title desc">',
        f'<title id="title">{escape(caption_text)} · {stamp}</title>',
        f'<desc id="desc">{note} {foot}</desc>',
        STYLE,
        """<style>
.grid { stroke: #ded9d1; stroke-dasharray: 3 5 }
.interval { stroke: #526a77; stroke-width: 3; stroke-linecap: round }
.point { fill: #526a77 }
.interval.selected { stroke: #a73f1d }
.point.selected { fill: #a73f1d }
@media (prefers-color-scheme: dark) {
  .grid { stroke: #595753 }
  .interval { stroke: #a9c8d4 } .point { fill: #a9c8d4 }
  .interval.selected { stroke: #ffb18e } .point.selected { fill: #ffb18e }
}
</style>""",
        f'<rect class="paper" x=".5" y=".5" width="959" height="{bottom + 55}" rx="14"/>',
    ]

    def text(x, y, label, style="", align="start"):
        svg.append(f'<text x="{x}" y="{y}" class="{style}" text-anchor="{align}">{escape(label)}</text>')

    text(24, 37, group["title"][zh], "name")
    text(936, 37, stamp, "foot", "end")
    text(24, 69, f'{MODE[group["mode"]][zh]} · {INPUT[group["transport"]][zh]}', "detail")
    text(24, 112, "工具" if zh else "Tool", "heading")
    scales = {}
    for x, key, title, unit in metrics:
        text(x, 112, f"{title} ({unit})", "heading")
        ticks, scales[key] = axis(rows, key)
        for shift, label in ticks:
            px = round(x + shift, 2)
            text(px, 143, label, "unit", "middle")
            svg.append(f'<path class="grid" d="M{px} 155V{bottom}"/>')
    top = 160
    for row, label, size in zip(rows, labels, heights):
        mid = top + size // 2
        selected = row["tool"] == "rjaq"
        accent = " selected" if selected else ""
        for i, line in enumerate(label):
            text(24, mid + 6 + 25 * i - 12 * (len(label) - 1), line, "tool focus" if selected else "tool")
        for x, key, title, unit in metrics:
            lo, hi = row["ranges"][key]
            value = row[key]
            start, center, end = (x + scales[key](v) for v in (lo, value, hi))
            tooltip = f'{title} · {value:.2f} {unit} ({lo:.2f}–{hi:.2f})'
            svg.append(f'<g><title>{escape(tooltip)}</title>'
                       f'<path class="interval{accent}" d="M{start:.2f} {mid}H{end:.2f}"/>'
                       f'<circle class="point{accent}" cx="{center:.2f}" cy="{mid}" r="5.5"/></g>')
            text(x + 320, mid + 6, f"{value:.2f}", "focus" if selected else "", "end")
        top += size
    svg.append(f'<path class="rule" d="M24 {top + 4}H936"/>')
    text(24, bottom + 36, note, "foot")
    text(936, bottom + 36, foot, "foot", "end")
    return "\n".join(svg + ["</svg>", ""])


def chart_path(group, suffix):
    key = group["id"]
    if not re.fullmatch("[a-z0-9][a-z0-9-]*", key):
        raise ValueError(f"Invalid comparison group name {key}")
    return Path(f"docs/stable-{key}-benchmarks{suffix}.svg")


def survey(data, zh):
    """Describe the selected commands. Keep each measurement tied to its own verified group."""
    groups = {g["id"]: g for g in data["groups"]}
    tools = {r["tool"] for g in groups.values() for r in g["rows"]}
    excluded = {(g["workload"], r["tool"]) for g in groups.values() for r in g["rows"]
                if r["status"] == "excluded"}
    parts = []
    if "swe-outcomes" in groups:
        group = groups["swe-outcomes"]
        ms = {r["tool"]: r["ms"] for r in group["rows"] if r["status"] == "verified"}
        if group["mode"] == "same-cli" and group["transport"] == "stdin-file" and {"qj", "rjaq"} <= ms.keys():
            parts.append(f"用同一条命令从标准输入按模型汇总 SWE-smith 记录，qj 耗时中位数为 "
                         f"{ms['qj']:.2f} ms，rjaq 为 {ms['rjaq']:.2f} ms。"
                         "通过文件名读取时，另测一组 rjaq 作为对照。" if zh else
                         f"Grouping SWE-smith attempts by model with the same filter and redirected input took "
                         f"a median of {ms['qj']:.2f} ms with qj and {ms['rjaq']:.2f} ms with rjaq. "
                         "The filename group has its own rjaq baseline.")
    if {"yq", "qq", "polars", "duckdb", "qsv", "dsq"} <= tools:
        parts.append("分组时，yq 先提取 `model` 和 `resolved`。qq 用 JSON 模式一次读入全部记录，"
                     "避开 JSONL 模式的长行限制。DuckDB 和 Polars 直接读取文件，计时包括查询和输出。"
                     "qsv 和 dsq 按各自的输出格式单独核验字节和顺序。" if zh else
                     "For grouping, yq projects `model` and `resolved` first. "
                     "qq slurps JSON to avoid the JSONL reader’s line limit. "
                     "DuckDB and Polars read files directly. Timings include the query and serialization. "
                     "We check qsv and dsq bytes and order against each tool’s native output format.")
    if all((task, tool) in excluded for task in ("swe-messages", "bfcl-turns")
           for tool in ("dasel", "jp", "jql", "jj")) and ("swe-outcomes", "jg") in excluded:
        parts.append("统计总数时，dasel 和 jp 的命令要先把多条记录转成一个数组，转换后的结果未纳入对比。"
                     "jql 返回各行的索引，jj 返回各行的长度。按模型分组时，jg 提取了分组所需的字段。"
                     "这三项都还需要另行汇总。" if zh else
                     "For the two totals, dasel and jp required conversion to a single array. "
                     "We excluded the converted runs. jql returned indices and jj returned lengths per record. "
                     "For the model breakdown, jg extracted the grouping fields. "
                     "Each of the last three commands still needed a separate aggregation.")
    if {"logq", "sq", "jdx"} <= tools and {("bfcl-turns", "sq"), ("projection", "jdx")} <= excluded:
        parts.append("logq 直接读文件。sq 从标准输入读 JSONL 时会丢弃数组，因而无法统计消息数和对话轮数。"
                     "jdx 只测长记录，整数用 YAML 标量输出以保留行尾换行符。"
                     "对照小样中，jdx 的通配符返回整个数组，无法逐条提取所需的值。" if zh else
                     "logq reads files directly. The sq JSONL reader drops arrays from redirected input, "
                     "so we excluded message and turn counts. We ran jdx only on the wide record, "
                     "using YAML scalar output for the integer and its final newline. "
                     "Its wildcard returned the whole array in our JSONL probe.")
    return parts


def reproduce(zh):
    """The replay uses local paths. They never enter the public run manifest."""
    command = (
        "mkdir -p inputs\n"
        "PYTHONPATH=scripts python3 - <<'PY'\n"
        "from pathlib import Path\n"
        "import public_data as data\n"
        "for source in (data.SWE, data.BFCL):\n"
        "    data.checked(Path('inputs'), source, True)\n"
        "PY\n"
        "jq '{channel, rjaq, release}' docs/benchmarks/stable.json > identity.json\n"
        "cpus=$(jq -r '.cpus | join(\",\")' docs/benchmarks/stable.json)\n"
        'taskset -c "$cpus" python3 scripts/stable_trials.py --identity identity.json '
        "--paths paths.json --public inputs --output new-run"
    )
    return [
        "## 复现本次对比" if zh else "## Reproduce this comparison",
        ("每轮按固定种子打乱顺序。耗时包括启动进程，峰值常驻内存由 GNU time 记录。输入转换在计时前完成。"
         "每次限 120 秒和 4 GiB 常驻内存。记录失败、超限和输出差异，均不参与排名。"
         "DuckDB 用相同的 SQL 分别设置 1、2、8 个线程，内存参数为 2 GB。"
         "原生输出格式单独核验，单核对照只给命令行组分配 1 个逻辑 CPU。" if zh else
         "A fixed seed shuffles each round. Time includes process startup. GNU time records peak RSS. "
         "Inputs are converted before timing. Each run has a 120 second and 4 GiB RSS limit. "
         "Failures, limit violations and mismatches stay visible and unranked. "
         "DuckDB runs the same SQL with 1, 2 and 8 threads and a 2 GB memory setting. "
         "Native framing is checked separately. The single-core CLI control uses 1 logical CPU."),
        ("先核对发布页、标签指向的提交和下载文件摘要，候选版则核对源提交和本地构建。"
         "离线检查只能核对所记录的证据。按工具清单准备私有的 `paths.json`，"
         "为每个工具填入 `program` 和 `files` 中各项的绝对路径，例如 `{\"jq\":{\"program\":\"/opt/bin/jq\"}}`。"
         "包含 `rjaq`，省略复用程序的 `duckdb-single`、`duckdb-eight`、`tq-raised`。" if zh else
         "Check the release page, the commit behind the tag and the downloaded digests, or the source commit and "
         "local build for a candidate. Offline checks can only validate the recorded evidence. In a private "
         "`paths.json`, map each tool to absolute paths for `program` and each key in its `files`, "
         "for example `{\"jq\":{\"program\":\"/opt/bin/jq\"}}`. Include `rjaq`. Omit the aliases "
         "`duckdb-single`, `duckdb-eight` and `tq-raised`."),
        ("在上述 Linux 环境中使用带 `hashlib.file_digest` 的 Python、DuckDB 的 Python 包、jq、"
         "curl、GNU time 和 util-linux。以下命令会下载固定输入，并复用本次记录的 CPU 编号。"
         "若本机拓扑不同，请调整 `cpus`，选取 8 个不同的物理核。指定尚不存在的输出目录。逐次核对 `wall_ns`、`peak_kib`、退出码和输出摘要。" if zh else
         "Use the Linux setup above with Python supporting `hashlib.file_digest`, the DuckDB Python package, jq, "
         "curl, GNU time and util-linux. These commands download pinned inputs and reuse the recorded CPU IDs. "
         "If your topology differs, adjust `cpus` to select 8 distinct physical cores. Use a new output directory. Inspect `wall_ns`, `peak_kib`, exit codes and output hashes "
         "for each trial."),
        f"```sh\n{command}\n```",
        ("分组的输出键依次为 `model`、`attempts`、`solved`。仅键序不同也算字节不符。"
         "要检查 gojq 的键序，可将 rjaq 的分组结果传给 `jq -cS .`，再将其摘要与 gojq 的实际摘要比较。"
         "下列命令逐项显示预期摘要、各轮退出码和实际摘要，首轮为预热。zq 的退出码也在其中。" if zh else
         "Grouping expects keys in the order `model`, `attempts`, `solved`. "
         "Even a change in key order counts as a byte mismatch. "
         "To check gojq key order, pipe the rjaq grouping result through `jq -cS .` and compare "
         "its digest with gojq’s. The command below shows each expected digest, exit code and "
         "output digest, including all zq exits. The first run is the warm-up."),
        "```sh\njq -c 'select(.group == \"swe-outcomes\") | "
        "[.tool, .expected_sha256, [.samples[] | [.exit, .stdout]]]' docs/benchmarks/stable.jsonl\n```",
    ]


def figure_path(name, suffix):
    return Path(f"docs/benchmark-{name}{suffix}.svg")


def latency_embed(suffix, *, homepage=False):
    path = figure_path("latency", suffix)
    alt = ("七种命令行工具首条响应和整批耗时的中位数与 P95" if suffix else
           "Median and P95 times to first result and completion for seven CLI tools")
    return f"![{alt}]({path if homepage else path.name})"


def latency_links(zh, directory):
    manifest, raw = f"{directory}/manifest.json", f"{directory}/samples.jsonl"
    links = (f"[延迟实验条件和程序标识]({manifest}) · [逐次测量记录]({raw})" if zh else
            f"[Latency setup and executables]({manifest}) · [Individual observations]({raw})")
    if directory != benchmark_latency.LEGACY:
        survey, changes = f"{directory}/survey.json", f"{directory}/assessment.json"
        links += (f" · [工具调研]({survey}) · [与上次测量的差异和归档]({changes})" if zh else
                  f" · [Tool survey]({survey}) · [Changes since the previous run and archive]({changes})")
    return links


def overview(latency, suffix):
    zh = bool(suffix)
    legacy = latency["directory"] == benchmark_latency.LEGACY
    difference = ("计时方式、输出去向和 jaq 构建" if legacy else "计时方式和输出去向") if zh else (
        "timing, output destination and jaq build" if legacy else "timing and output destination")
    return [
        "## 首条响应与整批完成时间" if zh else "## First result and completion",
        (f"**稳定版 · {latency['date']}** · 7 个工具使用相同参数，各运行 100 次。以 rjaq 为例，"
         "`rjaq -c .usage.total_tokens < events.jsonl`，从 40,000 条 JSONL 记录中提取词元数。"
         "每个工具先预热一次，每轮随机排序、串行运行，使用默认缓冲。" if zh else
         f"**Stable release · {latency['date']}** · We ran 7 tools 100 times each with identical arguments. The rjaq command was "
         "`rjaq -c .usage.total_tokens < events.jsonl` on 40,000 JSONL records. "
         "After one warm-up per tool, each round ran serially in shuffled order with default buffering."),
        latency_embed(suffix),
        ("从启动进程前开始计时，读取端收到输出管道中的第一个换行符时记下首条延迟，"
         "读完两个输出流并等待进程退出后记下整批耗时。每次都核对完整输出、空标准错误和成功退出码。"
         "P50 是中位数，P95 取升序第 95 项。" if zh else
         "Timing starts before launch. The reader records the first newline on the output pipe, "
         "then drains both streams and waits for exit. Every run must match all output bytes, "
         "write nothing to stderr and exit successfully. P50 is the median and P95 is the 95th "
         "ordered observation."),
        ("左图的大标记表示中位数，虚线表示帕累托前沿。阴影区内的点在两项指标上都落后于至少一种工具。"
         "右图的竖线和倒三角分别标出首条响应延迟的 P50 和 P95。" if zh else
         "On the left, large markers show medians and the dashed line marks the Pareto frontier. "
         "In the shaded area, at least one tool is faster on both measures. On the right, vertical bars "
         "and triangles mark P50 and P95 for the first result."),
        ("每个浅色点代表一次 `regular` 正式测量，所有点都参与统计。第 0 轮预热和 `pause` 组单独保留。"
         f"两次实验的{difference}不同，请在各图内比较。" if zh else
         "Each faint dot represents one measured `regular` run. All these runs count toward the percentiles. "
         "The log also retains round 0 and separate `pause` trials. "
         f"Compare within each figure. The two experiments differ in {difference}."),
        latency_links(zh, latency["directory"]),
        "## 五项任务的耗时和内存" if zh else "## Time and memory across five workloads",
    ]


def report(data, suffix, latency):
    zh = bool(suffix)
    parts = ["# 性能对比" if zh else "# Benchmark comparison",
             "[English](stable-comparison.md) | 简体中文" if zh else
             "English | [简体中文](stable-comparison.zh-CN.md)"]
    if latency:
        parts.extend(overview(latency, suffix))
    if not data:
        parts.append("当前稳定版还没有经过核验的横评结果。下方归档保留了早期版本的测试条件和原始数据。" if zh else
                     "We have no verified comparison for the current stable release. "
                     "The archive below preserves earlier results and their test conditions.")
        parts.append(f'[{"查看对照工具和查询" if zh else "Review the tools and queries"}]({TOOLS})')
    else:
        parts.append(f'**{CHANNEL[data["channel"]][zh]} · {data["date"]}** · {data["platform"]} · '
                     f'{data["cores"]} {"个可用核心" if zh else "available cores"} · {data["cpu"]}')
        parts.append("每项先预热一次，耗时和峰值常驻内存分别取中位数。仅统计输出通过校验的工具。"
                     "相同命令和原生等价查询分开列出，请在各组内比较。" if zh else
                     "After one warm-up, we report separate medians for wall time and peak RSS for verified outputs. "
                     "Compare tools within each group. Identical commands and native equivalents run separately.")
        if latency:
            matrix = figure_path("workloads", suffix).name
            parts.append(("每列使用相同命令，文件重定向到标准输入。单元格显示 5 次测量的中位数。"
                          "下划线标出各列最小值，颜色按对数刻度表示相对该值的倍数。输出不符或执行失败的结果不参与排名。"
                          if zh else "Each column uses the same command with a file redirected to stdin. "
                          "Cells show medians of 5 runs. Underlining marks column minima. Color shows the ratio "
                          "to each minimum on a log scale. Mismatches and failures remain visible and unranked."))
            parts.append(f"![五项任务的整批耗时与峰值常驻内存中位数]({matrix})" if zh else
                         f"![Median elapsed time and peak RSS across five workloads]({matrix})")
        parts.append(f'[{"测量条件" if zh else "Run details"}]({data["manifest"]}) · '
                     f'[{"程序和命令" if zh else "Programs and commands"}]({TOOLS}) · '
                     f'[{"全部样本和失败记录" if zh else "All samples and failures"}]({data["raw"]})')
        parts.append("按任务展开各组，查看命令、所有结果和排除原因。分布图只绘制已核验的结果，圆点为中位数，"
                     "线段为最小值至最大值，横轴使用对数刻度。" if zh else
                     "Expand a group for its command, all results and exclusions. The plots show verified medians "
                     "as dots and the full range as lines on logarithmic axes.")
        parts.extend(survey(data, zh))
        for key in dict.fromkeys(g["workload"] for g in data["groups"]):
            case = WORKLOADS[key]
            parts.append(f'## {case["title"][zh]}')
            records = "1 record" if case["records"] == 1 else f'{case["records"]:,} records'
            parts.append(f'{case["records"]:,} 条记录 · {case["bytes"]:,} 字节' if zh else
                         f'{records} · {case["bytes"]:,} bytes')
            for group in (g for g in data["groups"] if g["workload"] == key):
                cores = group["cores"]
                label = f"{cores} 核" if zh else "1 core" if cores == 1 else f"{cores} cores"
                mode = f'{MODE[group["mode"]][zh]} · {INPUT[group["transport"]][zh]} · {label}'
                passed = sum(row["status"] == "verified" for row in group["rows"])
                summary = f'{mode} · {passed}/{len(group["rows"])} {"项通过" if zh else "verified"}'
                parts.append(f"<details><summary>{summary}</summary>")
                parts.append(f'```sh\n{group["query"]}\n```')
                chart = chart_path(group, suffix).name
                parts.append(f'[{group["runs"]} 次测量的耗时与内存分布图]({chart})' if zh else
                             f'[Time and memory distribution over {group["runs"]} runs]({chart})')
                if latency and group["id"] == "swe-outcomes":
                    # Preserve the previous homepage chart and its public URL.
                    label = "峰值常驻内存对比" if zh else "Peak RSS comparison"
                    parts.append(f"[{label}]({memory_path(suffix).name})")
                table = ["| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |" if zh else
                         "| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |", "|---|---:|---:|---|"]
                for row in ordered(group["rows"]):
                    detail = row["detail"][zh]
                    if row["status"] == "verified":
                        times = f'{row["ms"]:.2f} | {row["mib"]:.2f}'
                    else:
                        times = "— | —"
                        detail = STATUS[row["status"]][zh] + " · " + detail
                    table.append(f'| {display_name(row["tool"], zh)} | {times} | {detail} |')
                parts.extend(["\n".join(table), "</details>"])
        parts.extend(reproduce(zh))
    if not latency:
        previous = latency_links(zh, benchmark_latency.active_directory())
        parts.append(("历史延迟实验 · " if zh else "Previous latency study · ") + previous)
    parts.extend(["## 历史数据" if zh else "## Archive",
                  "[历史对比](ai-benchmarks.zh-CN.md#历史稳定版) · "
                  "[原始样本](ai-benchmarks.zh-CN.md#测量记录) · "
                  "[复现方法](ai-benchmarks.zh-CN.md#复现对比)" if zh else
                  "[Historical comparison](ai-benchmarks.md#stable-releases) · "
                  "[Raw samples](ai-benchmarks.md#measurement-log) · "
                  "[Reproduction steps](ai-benchmarks.md#reproduce-the-comparison)"])
    return "\n\n".join(parts) + "\n"


def memory_path(suffix):
    return Path(f"docs/readme-peak-rss{suffix}.svg")


def memory_chart(data, group, rows, zh):
    """Use a shared zero baseline. The dots keep even subpixel values visible."""
    title = "峰值常驻内存 (MiB)" if zh else "Peak RSS (MiB)"
    note = (f"{group['runs']} 次测量的中位数 · 越低越好" if zh else
            f"Median of {group['runs']} runs · Lower is better")
    workload = group["title"][zh]
    values = " · ".join(f'{display_name(row["tool"], zh)} ({row["mib"]:,.2f} MiB)' for row in rows)
    height = 100 + 46 * len(rows)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="760" height="{height}" '
        f'viewBox="0 0 760 {height}" role="img" aria-labelledby="title desc">',
        f'<title id="title">{title} · {escape(workload)} · {data["date"]}</title>',
        f'<desc id="desc">{note} · {escape(values)}</desc>',
        STYLE,
        """<style>
.metric { font-size: 25px; font-weight: 700 }
.reading { font-size: 22px }
.stem { stroke: #526a77; stroke-width: 5 }
.dot { fill: #526a77 }
.selected .stem { stroke: #a73f1d } .selected .dot { fill: #a73f1d }
@media (prefers-color-scheme: dark) {
  .stem { stroke: #a9c8d4 } .dot { fill: #a9c8d4 }
  .selected .stem { stroke: #ffb18e } .selected .dot { fill: #ffb18e }
}
</style>""",
        f'<rect class="paper" x=".5" y=".5" width="759" height="{height - 1}" rx="14"/>',
        f'<text x="24" y="39" class="metric">{title}</text>',
        f'<text x="736" y="38" class="detail" text-anchor="end">{note}</text>',
        f'<text x="24" y="69" class="detail">{escape(workload)}</text>',
        f'<text x="736" y="69" class="detail" text-anchor="end">{data["date"]}</text>',
        '<path class="rule" d="M24 86H736"/>',
    ]
    maximum = max(row["mib"] for row in rows)
    for index, row in enumerate(rows):
        y = 116 + 46 * index
        x = 132 + 464 * row["mib"] / maximum
        selected = row["tool"] == "rjaq"
        style = "reading focus" if selected else "reading"
        name = escape(display_name(row["tool"], zh))
        svg.extend([
            '<g class="selected">' if selected else "<g>",
            f'<text x="24" y="{y + 7}" class="tool {style}">{name}</text>',
            f'<path class="rule" d="M132 {y}H596"/>',
            f'<path class="stem" d="M132 {y}H{x:.2f}"/>',
            f'<circle class="dot" cx="{x:.2f}" cy="{y}" r="7"/>',
            f'<text x="736" y="{y + 7}" class="{style}" text-anchor="end">{row["mib"]:,.2f}</text>',
            "</g>",
        ])
    return "\n".join(svg + ["</svg>", ""])


def grouping_chart(data, zh):
    group = next(g for g in data["groups"] if g["id"] == "swe-outcomes")
    rows = sorted((row for row in group["rows"] if row["status"] == "verified"), key=lambda row: row["mib"])
    return memory_chart(data, group, rows, zh)


def highlight(data, suffix, latency):
    target = f"docs/stable-comparison{suffix}.md"
    if not latency:
        return (f"[查看性能对比]({target})或查阅[历史测试和原始样本](docs/ai-benchmarks.zh-CN.md#历史稳定版)。"
                if suffix else f"[Compare the tools]({target}) or browse the [earlier runs and raw samples]"
                "(docs/ai-benchmarks.md#stable-releases).")
    count = f'{WORKLOADS["projection"]["records"]:,}'
    p50, p95 = benchmark_latency.percentiles(latency["samples"]["rjaq"]["first"])
    runs = benchmark_latency.RUNS
    chart = latency_embed(suffix, homepage=True)
    conditions = f'{latency["date"]} · {data["platform"]} · {data["cpu"]}'
    if suffix:
        return (f"从 {count} 条 JSONL 记录提取 `.usage.total_tokens` 时，稳定版 rjaq 返回首条完整结果的"
                f"延迟中位数为 **{p50:.2f} ms**，P95 为 **{p95:.2f} ms**（{runs} 次测量）。\n\n{chart}\n\n"
                f"{conditions} · {data['cores']} 个逻辑 CPU · 文件输入，管道输出，默认缓冲。"
                f"[完整对比、命令和原始样本]({target})")
    return (f"Extracting `.usage.total_tokens` from {count} JSONL records, stable rjaq returned the first "
            f"complete line in a median of **{p50:.2f} ms** (P95 **{p95:.2f} ms** over {runs} runs).\n\n{chart}\n\n"
            f"{conditions} · {data['cores']} logical CPUs · File input, piped output, default buffering. "
            f"[Full comparison, commands and samples]({target})")


def versionless(path, text):
    if re.search(r"\d+\.\d+\.\d+|\bv\d+\.\d+|(?:rjaq|jq|jaq)[ -]\d+\.\d+", unescape(text)):
        raise ValueError(f"{path} exposes a version in the comparison or its artwork")


def check_svg(path, text):
    # Check rendered and accessible text independently of regeneration.
    try:
        svg = ElementTree.fromstring(text)
    except ElementTree.ParseError as error:
        raise ValueError(f"{path} is invalid SVG: {error}") from error
    for node in svg.iter():
        if node.tag.rsplit("}", 1)[-1] in ("title", "desc", "text"):
            versionless(path, "".join(node.itertext()))
        for key in ("aria-label", "aria-description", "title", "alt"):
            versionless(path, node.get(key, ""))


def check_other_claims(path, heading):
    # Code examples and explicit buffer budgets aren't measured results. Keep
    # the rest of the introduction independent of the generated figures.
    amount = r"\d+(?:[.,]\d+)?\s*[KMGT]i?B"
    duration = r"\d+(?:[.,]\d+)?\s*(?:ms|µs|ns|毫秒)"
    budget = r"(?:input |output |memory )?(?:budget|limit|cap|buffers?)|预算|上限|限额|缓冲区"
    rank = (r"\b(?:fastest|quickest|(?:least|lowest) (?:peak )?(?:memory|RSS)"
            r"|(?:wins?|won) on (?:elapsed |wall )?(?:time|speed))\b"
            r"|最快|最省内存|耗时最短|(?:内存|耗时|RSS)\s*(?:占用)?\s*最低")
    subject = (r"(?<![a-z])rjaq(?![a-z])|\b(?:our|tool|overall|benchmark)\b"
               r"|^\s*(?:the )?fastest|同类|所有场景|工具|^\s*(?:速度)?最快")
    for section in sections(path):
        if section.level == 2 and section.heading == heading:
            continue
        prose = re.sub(rf"`(rjaq|{amount}|{duration})`", r"\1", section.prose)
        prose = unescape(LINK.sub(r"\2", visible_text(prose))).replace("*", "")
        prose = re.sub(rf"{amount}\s*(?:{budget})|(?:{budget})\s*(?:of|is|为)?\s*{amount}", "", prose, flags=re.I)
        if re.search(rf"(?:{amount}|{duration})(?![a-z])", prose, re.I):
            raise ValueError(f"{path} has a measurement outside the benchmark section")
        # A filter can find the fastest request in a log.
        prose = re.sub(r"\b(?:fastest|quickest) (?:tool )?(?:call|request|trace)s?\b"
                       r"|最快的?(?:工具)?(?:调用|请求|轨迹)", "", prose, flags=re.I)
        for sentence in re.split(r"[。！？]|[.!?]\s+|\n\s*\n", prose):
            if re.search(rank, sentence, re.I) and re.search(subject, sentence, re.I):
                raise ValueError(f"{path} has an unsupported benchmark ranking")


def home(data, suffix, latency=None):
    path = Path(f"README{suffix}.md")
    source = path.read_text(encoding="utf-8")
    start, end = ("性能对比", "智能体工作流") if suffix else ("Benchmarks", "Agent workflows")
    header, next_section = f"\n## {start}\n\n", f"\n\n## {end}\n"
    if source.count(header) != 1 or source.count(next_section) != 1:
        raise ValueError(f"{path} needs one benchmark section before {end}")
    before, _, rest = source.partition(header)
    _, sep, after = rest.partition(next_section)
    if not sep:
        raise ValueError(f"{path} needs {start} before {end}")
    check_other_claims(path, start)
    chart_path = figure_path("latency", suffix)
    chart = latency_chart(latency, bool(suffix)) if latency else None
    content = highlight(data, suffix, latency)
    page = before + header + content + sep + after
    versionless(path, LINK.sub(r"\2", page))
    # Markdown images and responsive HTML pictures, including the shared banner.
    visible = visible_text(page)
    images = {url for kind, _, url in link_targets(visible) if kind in ("!", "img", "reference")}
    images.update(re.findall(r'\bsrcset=["\x27]([^"\x27]+)', visible))
    for name in sorted(images):
        if name.endswith(".svg"):
            image = Path(name)
            if not image.resolve().is_relative_to(Path.cwd()):
                raise ValueError(f"{path} links an image outside the checkout")
            # The generated image might not exist yet on a clean checkout.
            check_svg(image, chart if image == chart_path and chart else image.read_text(encoding="utf-8"))
    return {path: page, chart_path: chart}


def comparison_files(data):
    stable = data and data["channel"] == "stable"
    if data and not stable and data["highlight"] is not None:
        raise ValueError("Homepage requires verified stable data")
    latency = benchmark_latency.load_latency(data) if stable else None
    for suffix in ("", ".zh-CN"):
        yield from home(data, suffix, latency).items()
        matrix = figure_path("workloads", suffix)
        memory = memory_path(suffix)
        if stable:
            for path, renderer in ((matrix, workloads_chart), (memory, grouping_chart)):
                svg = renderer(data, bool(suffix))
                check_svg(path, svg)
                yield path, svg
        else:
            yield matrix, None
            yield memory, None
        page = Path(f"docs/stable-comparison{suffix}.md")
        body = report(data, suffix, latency)
        versionless(page, LINK.sub(r"\2", body))
        yield page, body
        for group in data["groups"] if data else []:
            path = chart_path(group, suffix)
            svg = render_chart(data, group, bool(suffix))
            check_svg(path, svg)
            yield path, svg


def comparison(data, *, write=False):
    outputs = dict(comparison_files(data))
    stale = set(Path("docs").glob("stable-*-benchmarks*.svg")) - outputs.keys()
    if stale:
        raise ValueError(f"Archive stale comparison charts: {sorted(map(str, stale))}")
    for path, expected in outputs.items():
        if expected is None:
            # Candidate runs and missing evidence must not leave a previous stable chart.
            if write:
                path.unlink(missing_ok=True)
            elif path.exists():
                raise ValueError(f"Remove stale comparison chart {path}")
        elif write:
            path.write_text(expected, encoding="utf-8")
        elif not path.is_file() or path.read_text(encoding="utf-8") != expected:
            raise ValueError(f"Regenerate {path} with python3 scripts/benchmark_charts.py")
