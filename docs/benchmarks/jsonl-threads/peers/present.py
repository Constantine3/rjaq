"""Display verified field and pipe results. Every cell keeps its malformed-input classification."""

import argparse
import json
import runpy
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LABELS = {
    "field": ("Field", "短记录"),
    "sparse": ("Sparse", "稀疏"),
    "skew": ("Skew", "首条偏重"),
    "outlier": ("Outlier", "超大行"),
    "tiny": ("Tiny", "小文件"),
    "repeat": ("Growth", "输出突增"),
    "strings": ("Strings", "变长字符串"),
}
ERROR = {"exact": "M", "prefix": "P", "different": "D", "success": "S", "limit": "L"}
STATUS = {"bytes": "B", "stderr": "E", "input": "I", "unstable": "U", "timeout": "L", "RSS": "L"}
METRICS = {
    "wall_ns": ("wall time in ms", "墙钟时间（毫秒）", 1e6),
    "first_ns": ("first complete result in ms", "首个完整结果耗时（毫秒）", 1e6),
    "peak_kib": ("peak RSS in KiB", "峰值 RSS（KiB）", 1),
    "core_equivalents": ("CPU time divided by wall time", "CPU 时间与墙钟时间之比", 1),
    "mib_per_s": ("input throughput in MiB/s", "输入吞吐量（MiB/s）", 1),
    "block_in": ("file system inputs", "文件系统输入计数", 1),
    "block_out": ("file system outputs", "文件系统输出计数", 1),
}
EXCLUSIONS = {
    "jqp": "交互式 jq 编辑器。",
    "jless": "交互式文档浏览器。",
    "gron": "输出路径赋值，还需额外选择和重建。",
    "jsonl-cli": "GitHub 没有正式发布包，源码构建未纳入对照。",
    "jlif": "格式化或筛选整条记录，示例另用 jq 提取字段。",
    "jsrmx": "拆分或合并对象及 NDJSON，筛选对象时保留父键。",
}


def view(meta, summary, subset):
    cases = list(LABELS)[:4] if subset == "712" else list(LABELS)
    rows = [
        dict(job=i, **result)
        for i, result in enumerate(summary["summary"])
        if meta["jobs"][i]["case"] in cases
    ]
    executable = [r for r in rows if "invalid" in r]
    matches = [r for r in executable if r["outcome"] == "match"]
    group_counts = {}
    for group in ("identical", "explicit", "native", "redirect"):
        members = [r for r in rows if meta["jobs"][r["job"]]["group"] == group]
        group_counts[group] = dict(
            total=len(members),
            executed=sum("invalid" in r for r in members),
            valid_matches=sum(r["outcome"] == "match" for r in members),
            displayed=sum(r["outcome"] == "match" and r["invalid"] in ("exact", "prefix") for r in members),
        )
    return dict(
        cases=cases,
        groups=group_counts,
        total=len(rows),
        executed=len(executable),
        checked=len(matches),
        outcomes=Counter(r["outcome"] for r in rows),
        errors=Counter(r["invalid"] for r in matches),
        rows=rows,
    )


def render(meta, data, metric, zh):
    def local(en, cn):
        return cn if zh else en

    commands = runpy.run_path(str(ROOT / "commands.py"))
    sources = json.loads((ROOT / "programs.json").read_bytes())
    notes = {
        key: local(en, cn)
        for key, en, cn in (line.split("\t") for line in (ROOT / "decisions.tsv").read_text().splitlines())
    }
    assert set(notes) == set(commands["PROFILES"])
    result = {}
    for row in data["rows"]:
        job = meta["jobs"][row["job"]]
        result[job["profile"], job["mode"], job["case"]] = row

    def cell(name, mode, case):
        row = result[name, mode, case]
        status = row["outcome"]
        if status in ("repeat", "sibling"):
            return "–"
        suffix = ERROR[row["invalid"]]
        if status == "match":
            return (f"{row[metric] / METRICS[metric][2]:.3f} " if suffix in ("M", "P") else "") + suffix
        code = f"X{row['exit']}" if status == "exit" else STATUS[status]
        return code + "/" + suffix

    lines = []
    add = lines.append
    add(local("# Ordered JSONL commands on files and pipes", "# 文件和管道上的有序 JSONL 命令对照"))
    add("")
    add(
        local(
            "English | [简体中文](comparison.zh-CN.md) · [Method](README.md) · [Raw samples](samples.jsonl)",
            "[English](comparison.md) | 简体中文 · [测量方法](README.zh-CN.md) · [原始样本](samples.jsonl)",
        )
    )
    add("")
    total, ran, passed = data["total"], data["executed"], data["checked"]
    add(
        local(
            f"2026-12-31. Of {total} combinations, {ran} have a direct command and {passed} passed all valid-input checks.",
            f"2026-12-31。共 {total} 个组合，{ran} 个有可执行的命令，{passed} 个通过了全部合法输入检查。",
        )
    )
    add("")
    if len(data["cases"]) == 4:
        add(
            local(
                "The short-record view uses four cases. The tool notes refer to the full seven-case survey.",
                "短记录视图只列四个用例，工具说明还涵盖完整调研中的其他三个用例。",
            )
        )
        add("")
    external = data["errors"]
    add(
        local(
            f"Of those, {external['exact']} reproduced the full error, {external['prefix']} preserved the prefix and signaled an error, "
            f"{external['different']} failed with a different prefix or diagnostic behavior, and {external['success']} returned success on malformed input.",
            f"其中 {external['exact']} 个的错误输出完全一致，{external['prefix']} 个保留正确前缀并报错，"
            f"{external['different']} 个报错时的前缀或诊断行为不同，{external['success']} 个遇到坏行仍返回成功。",
        )
    )
    add("")
    add(
        local(
            f"Read each cell as **file · pipe**. Numbers show the median {METRICS[metric][0]} on valid input after one warm-up and five measured runs. "
            "Only M and P show numbers. The [full metrics](summary.json) retain valid-input observations for every matching command.",
            f"每格按**文件 · 管道**排列。数值为合法输入上预热一次后五次测得的{METRICS[metric][1]}中位数。"
            "只对 M 和 P 显示数值。[完整指标](summary.json)保留所有合法输入匹配命令的观测值。",
        )
    )
    add("")
    add(
        local(
            "- M matches the released CLI’s prefix, status and diagnostic on the malformed record. P retains the prefix with a nonzero exit and stderr. The status or message differs.",
            "- M 表示坏行前的输出、退出码和诊断均与正式版 CLI 一致。P 表示前缀正确、退出码非零且有错误信息，但退出码或内容不同。",
        )
    )
    add(
        local(
            "- D signals failure but changes the prefix or lacks a diagnostic on stderr. S exits successfully on the bad input. Neither supports an error-handling comparison.",
            "- D 表示运行失败，但前缀不同或标准错误流缺少诊断。S 表示遇到坏行仍正常退出。两者均不纳入错误处理对照。",
        )
    )
    add(
        local(
            "- A code before the slash reports a failed valid-input check. B means different bytes, E extra stderr, X an exit code, U an unstable run and L a resource limit. A dash marks no direct expression for string repetition or selection by a sibling key.",
            "- 斜杠前的代码表示合法输入检查失败。B 为输出字节不同，E 为额外诊断，X 后跟退出码，U 为结果不稳定，L 为资源超限。短横线表示未找到直接重复字符串或按同级字段筛选的写法。",
        )
    )
    add("")
    add(
        local(
            "The tool links lead to upstream documentation. [Program identities](programs.json) record the exact releases and sources.",
            "工具链接指向上游文档。[程序清单](programs.json)记录精确版本和来源。",
        )
    )
    for names, title in [
        (commands["IDENTICAL"], local("Identical arguments", "相同参数")),
        (commands["OPT_IN"], local("Explicit worker requests", "显式请求工作线程")),
        (
            [n for n in commands["NATIVE"] if n not in commands["REDIRECT"]],
            local("Native queries with a file argument", "文件名作为参数的原生命令"),
        ),
        (
            [n for n in commands["NATIVE"] if n in commands["REDIRECT"]],
            local("Native queries with file redirection", "从普通文件重定向输入的原生命令"),
        ),
    ]:
        add("")
        add("## " + title)
        add("")
        headings = [
            local("Tool", "工具"),
            *[LABELS[k][zh] for k in data["cases"]],
            local("Scope and decision", "范围与取舍"),
        ]
        add("| " + " | ".join(headings) + " |")
        add("| " + " | ".join(["---", *(["---:"] * len(data["cases"])), "---"]) + " |")
        for n in names:
            link = sources["programs"][n.removesuffix("-8")]["documentation"]
            display = n.replace("-8", " (8)")
            cells = [f"[{display}]({link})"]
            for case in data["cases"]:
                cells.append(" · ".join(cell(n, t, case) for t in ("file", "pipe")))
            cells.append(notes[n])
            add("| " + " | ".join(cells) + " |")
    add("")
    add(local("## Other tools reviewed", "## 其他已核对的工具"))
    add("")
    for name, t in sources["excluded"].items():
        add(
            f"- [{name}]({t['documentation']}) · [{local('releases', '发布页')}]({t['release']}) · "
            + local(t["reason"], EXCLUSIONS[name])
        )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results", type=Path, default=ROOT)
    p.add_argument("--subset", choices=["308", "712"], default="308")
    p.add_argument("--metric", choices=list(METRICS), default="wall_ns")
    p.add_argument("--zh", action="store_true")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    meta = json.loads((a.results / "evidence.json").read_bytes())
    summary = json.loads((a.results / "summary.json").read_bytes())
    data = view(meta, summary, a.subset)
    if a.json:
        print(json.dumps(data, separators=(",", ":")))
    else:
        print(render(meta, data, a.metric, a.zh), end="")
