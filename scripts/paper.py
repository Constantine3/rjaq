"""Recompute the manuscript's evidence without building a binary or fetching data."""
import argparse
import json
from pathlib import Path
import re
from statistics import median
import sys

import benchmark_history
import benchmark_latency
import doc_pairs
import printed_rules
import semantic_coverage as semantics
from stable_evidence import WORKLOADS, load_comparison, read_json, require, sha

PAIRS = ("paper/paper.md", "paper/paper.zh-CN.md")
INDEX = "paper/claims.json"
BIB = "paper/references.bib"
WORKERS = Path("docs/benchmarks/jsonl-threads")
METRICS = ("wall_ns", "first_record_ns", "peak_kib")
CASES = {"field": "字段提取", "sparse": "稀疏筛选", "skew": "首行偏大", "outlier": "中段超长", "strings": "字符串"}
SOURCES = ("proof", "jq", "printed", "workers", "stable", "sources")


def regular(path):
    path = Path(path)
    require(path.resolve() == path.absolute() and path.is_file(), f"Expected a regular file at {path}")
    return path.read_bytes()


def rules():
    inventory, printed = printed_rules.checkout(Path.cwd())
    covered = {}
    for name, rule in inventory.items():
        if rule.full:
            covered[name] = dict(reference=rule.reference, **rule.binding, cases=len(rule.examples),
                                 controls=list(semantics.CONTROLS[name]))
    proof = dict(source=semantics.SOURCE, inventory=list(inventory), bindings=covered,
                 partial=[k for k, r in inventory.items() if r.binding and not r.full])
    return proof, printed


def proof_table(proof, zh):
    bindings = proof["bindings"]
    count, total = len(bindings), len(proof["inventory"])
    rate = f"{count}/{total} ({count / total:.2%})"
    rows = [f"**具备完整证明绑定的规则占 {rate}。** 每项都需要 `core` 验证，部分绑定不计入分子。"
            if zh else f"**Rules with complete proof bindings account for {rate}.** "
            "Each requires `core` verification. Partial bindings are excluded.",
            "", "**表 1** 生产规则的证明绑定、回放用例与负向对照。" if zh else
            "**Table 1.** Production proof bindings, replay cases and negative controls.",
            "", "| 规则 | 函数 | 后置条件 | 用例 | 对照 |" if zh else
            "| Rule | Function | Postcondition | Cases | Controls |", "| --- | --- | --- | ---: | ---: |"]
    for name, item in bindings.items():
        rows.append(f"| `{name}` | `{item['function']}` | `{item['clause']}` | "
                    f"{item['cases']} | {len(item['controls'])} |")
    return "\n".join(rows)


def jq_results():
    """The dated study is independent of the current regression ledger."""
    study = json.loads(regular("tests/jq/audit.json"))
    oracle = {row[0]: row[4] for row in map(json.loads, regular("tests/jq/cases.jsonl").splitlines())}
    studies = {}
    for group, size in (("model", 163), ("probe", 29), ("queue", 63), ("record", 28), ("effect", 28)):
        rows = study[group]
        require(len(rows) == size and rows.keys() <= oracle.keys(), f"Missing archived jq cases for {group}")
        studies[group] = summarize_jq(study, rows, oracle)
    studies["queue"]["issues"] = sorted({int(key.split("/")[1]) for key in study["queue"]})
    return studies


def summarize_jq(study, rows, oracle):
    output, diagnostics, agree = [], [], []
    for key, row in rows.items():
        actual, expected = row["rjaq"], oracle[key]
        if actual[:2] != expected[:2]:
            output.append(key)
            if actual[:2] == row["jaq"][:2]:
                agree.append(key)
        elif actual[2] != expected[2]:
            diagnostics.append(key)
    return dict(date=study["date"], revision=study["revision"], sha256=study["sha256"], cases=len(rows),
                exact=len(rows) - len(output) - len(diagnostics), stdout_or_exit=output,
                also_match_jaq=agree, stderr_only=diagnostics)


def jq_text(studies, zh):
    observations, queue = studies["model"], studies["queue"]
    issues, probes = len(queue["issues"]), queue["cases"]
    changed, same = len(queue["stdout_or_exit"]), len(queue["also_match_jaq"])
    total, exact = observations["cases"], observations["exact"]
    output, also = len(observations["stdout_or_exit"]), len(observations["also_match_jaq"])
    errors = len(observations["stderr_only"])
    date, commit = observations["date"], observations["revision"][:7]
    if zh:
        agreement = "这些用例" if same == changed else f"其中 {same} 个用例"
        return (f"{date} 的[对照实验](../tests/jq/audit.json)在 `{commit}` 上以相同参数和标准输入回放 "
                f"{total} 个模型用例。{exact} 个用例与 jq 完全一致，{errors} 个仅标准错误不同。"
                f"标准输出或退出码不同的 {output} 个用例中，{also} 个这两项均与 jaq 一致。"
                "这些观测不验证执行路径，也不能推算 jq 兼容率。\n\n"
                f"另取 {issues} 个待证任务的 {probes} 个用例，其中 {changed} 个的标准输出或退出码与 jq 不同。"
                f"{agreement}在这两项上都与 jaq 一致。")
    agreement = "All of these" if same == changed else f"Of these, {same}"
    return (f"The {date} [replay](../tests/jq/audit.json) at `{commit}` used identical flags and stdin. "
            f"Of {total} model examples, {exact} matched jq exactly and {errors} differed only on stderr. "
            f"Of the {output} with different stdout or exit status, {also} matched jaq on both. "
            "These observations establish neither dispatch nor a language-wide compatibility rate.\n\n"
            f"In a separate set of {probes} cases from {issues} pending proof tasks, {changed} differed from jq "
            f"on stdout or exit status. {agreement} matched jaq on both.")


def workers():
    """Take the complete large-file slice from the archived, reviewed raw rows."""
    inventory = benchmark_history.load_inventory()

    def reviewed(name):
        path = WORKERS / name
        raw = regular(path)
        require(sha(raw) == inventory[str(path)].sha256, f"Unreviewed worker observations in {path}")
        return raw

    meta = read_json(reviewed("manifest.json"))
    raw = reviewed("samples.jsonl")
    require(sha(raw) == meta["sha256"] and meta["samples"] == 5 and meta["warmups"] == 1
            and set(CASES) == {c for c, v in meta["cases"].items() if v["input"]["rows"] == 32768},
            "Review the worker experiment design")
    groups = {(case, mode): {} for case in CASES for mode in ("default", "request")}
    for line in raw.splitlines():
        row = dict(zip(meta["columns"], read_json(line), strict=True))
        key = row["case"], row["program"]
        if key in groups and row["cpus"] == 4 and row["input"] == "file":
            trials = groups[key]
            output = meta["cases"][row["case"]]["output"]
            require(row["round"] not in trials and row["exit"] == 0 and row["output"] == "complete"
                    and row["stdout"] == {k: output[k] for k in ("bytes", "sha256")}
                    and row["stderr"] == {"bytes": 0, "sha256": sha(b"")},
                    f"Invalid or duplicate worker trial {key}")
            trials[row["round"]] = [row[m] for m in METRICS]
    require(all(set(rows) == set(range(6)) for rows in groups.values()), "Missing worker trials")
    pairs = {}
    for case in CASES:
        require(meta["dispatch"][f"{case}/file/4/request"] == 4, f"Check dispatch for {case}")
        pairs[case] = {mode: [groups[case, mode][i] for i in range(1, 6)] for mode in ("default", "request")}
    return dict(date=meta["started"][:10], build=meta["identities"]["programs"]["candidate"],
                input="file", cpus=4, records=32768, columns=list(METRICS), measurements=pairs)


def worker_view(study, zh):
    """Use the same observations and denominator for the table and the vector figure."""
    suffix = ".zh-CN" if zh else ""
    alt = "工作线程与串行执行的总耗时、首条结果延迟和内存比值" if zh else (
        "Worker to serial ratios for elapsed time, first result and memory")
    md = [f"![{alt}](figures/workers{suffix}.svg)", "",
          "**图 1** 圆点表示工作线程单次测量值相对串行中位数的比值，菱形为中位数之比。虚线为等值线。"
          if zh else "**Figure 1.** Each dot is a worker trial divided by the serial median. "
          "Diamonds show ratios of medians. The dashed line marks equality.",
          "", "**表 2** 各用例的中位数，从串行到请求工作线程。" if zh else
          "**Table 2.** Median measurements by workload, serial → workers.",
          "", "| 用例 | 总耗时 (ms) | 首条结果 (ms) | 峰值 RSS (KiB) |" if zh else
          "| Case | Wall (ms) | First result (ms) | Peak RSS (KiB) |", "| --- | ---: | ---: | ---: |"]
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1130 310" width="1130" height="310">',
           f'<title>{alt}</title>', '<rect width="1130" height="310" fill="#fff"/>',
           '<g font-family="Libertinus Serif, Noto Serif SC, serif" fill="#162f48">']

    def text(x, y, value, size=22, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}">{value}</text>')

    titles = ("总耗时", "首条结果", "峰值 RSS") if zh else ("Elapsed time", "First result", "Peak RSS")
    for i in range(5):
        svg.append(f'<path d="M0 {46 + i * 46}h1130" stroke="#d6e0e6"/>')
    for j, title in enumerate(titles):
        x = 160 + j * 328
        text(x + 124, 30, title, 25, "middle")
        for tick in (0.5, 1, 1.5, 2, 2.5):
            pos = x + int(114 * (tick - 0.5))
            stroke = 'stroke="#405b70" stroke-width="2" stroke-dasharray="5 4"' if tick == 1 else 'stroke="#d6e0e6"'
            svg.append(f'<path d="M{pos} 46v230" {stroke}/>')
            text(pos, 301, tick, 20, "middle")
    for i, (case, samples) in enumerate(study["measurements"].items()):
        y = 69 + i * 46
        label = CASES[case] if zh else case.capitalize()
        text(6, y + 7, label)
        cells = [label]
        for j in range(len(METRICS)):
            runs = [trial[j] for trial in samples["request"]]
            a = median(trial[j] for trial in samples["default"])
            b = median(runs)
            cells.append(f"{a / 1e6:.2f} → {b / 1e6:.2f}" if j < 2 else f"{a} → {b}")
            x = 160 + j * 328
            for offset, trial in enumerate(runs):
                require(0.5 <= trial / a <= 2.6, "Expand the worker figure scale")
                px = x + (trial / a - 0.5) * 114
                svg.append(f'<circle cx="{px:.2f}" cy="{y + 4 * (offset - 2)}" r="4" fill="#9cb0be"/>')
            center = x + (b / a - 0.5) * 114
            color = "#08776b" if b < a else "#9d462a"
            svg.append(f'<path d="M{center:.2f} {y - 10}l10 10-10 10-10-10z" fill="{color}" stroke="#fff"/>')
            text(x + 296, y + 7, f"{b / a:.2f}", anchor="end")
        md.append("| " + " | ".join(cells) + " |")
    return "\n".join(md), "\n".join(svg + ["</g>", "</svg>", ""])


def latency(comparison):
    if not comparison or comparison["channel"] != "stable":
        return None
    run = benchmark_latency.load_latency(comparison)
    case = WORKLOADS["projection"]
    require(case["args"][:1] == ["-c"] and len(case["args"]) == 2, "Review the latency experiment")
    return dict(date=run["date"], directory=run["directory"], runs=benchmark_latency.RUNS,
                query=case["args"][1], records=case["records"],
                milliseconds={name: {key: list(benchmark_latency.percentiles(values))
                                     for key, values in samples.items()}
                              for name, samples in run["samples"].items()})


def stable_text(run, zh):
    link = "[完整横评](../docs/stable-comparison.zh-CN.md)" if zh else (
        "[full comparison](../docs/stable-comparison.md)")
    if not run:
        return (f"本次修订尚无经核验的稳定版延迟数据。历史测量见{link}。" if zh else
                f"No verified stable latency sample is active in this revision. See the {link} for context.")
    values = run["milliseconds"]
    first, full = ("/".join(f"{v:.3f}" for v in values["rjaq"][k]) for k in ("first", "full"))
    query = f"`{run['query']}`"
    records = f"{run['records']:,}"
    if zh:
        return (f"{run['date']} 的独立稳定版实验让 {len(values)} 个工具从标准输入读取 {records} 条记录，执行 {query}。"
                f"每个工具测量 {run['runs']} 次。rjaq 的首条结果和完成时间分别为 {first} ms 和 {full} ms"
                f"（中位数/第 95 百分位数）。{link}列出每次运行的记录。这组测量无法估算开发构建的加速比。")
    return (f"On {run['date']} a separate stable-release experiment ran {query} on {records} records from stdin "
            f"with {len(values)} tools and {run['runs']} measured trials each. For rjaq the first result took "
            f"{first} ms and completion took {full} ms (median/95th percentile). The {link} includes individual "
            "runs. This sample cannot estimate a speedup for the development build.")


def inline_math(name, text):
    """GitHub can leave an opening dollar after CJK punctuation as literal text."""
    sections = []
    for section in doc_pairs.parse_sections(name, text):
        prose = doc_pairs.visible_text(section.prose)
        formulas = re.findall(r"(?<!\S)\$(?!\s)([^$\n]+)(?<!\s)\$(?!\w)", prose)
        require(prose.count("$") == 2 * len(formulas),
                f"{name} / {section.heading}: separate inline math from surrounding text")
        sections.append(formulas)
    return sections


def equation_count(text):
    displays = re.findall(r"^```math\n(.*?)^```$", text, re.M | re.S)
    require(len(displays) >= 3 and all(re.findall(r"\\tag\{(\d+)\}", formula) == [str(i)]
                                       for i, formula in enumerate(displays, 1)),
            "Expected consecutively numbered math blocks")
    return len(displays)


def references(prose):
    """Keep numbered citations in both languages bound to the reviewed editions."""
    bib = regular(BIB).decode()
    rows = re.findall(r"^  (author|title|year|eprint|url) = \{([^{}]+)\},?$", bib, re.M)
    require([key for key, _ in rows] == ["author", "title", "year", "eprint", "url"] * 2
            and rows[4][1] == semantics.SOURCE and rows[9][1] == "https://arxiv.org/pdf/2302.10576v1",
            f"Review the references in {BIB}")
    items = iter(value for _, value in rows)
    citations, entries = set(), []
    for number, (author, title, year, eprint, url) in enumerate(zip(*[items] * 5), 1):
        require(url == f"https://arxiv.org/pdf/{eprint}", f"Review the edition of {title}")
        citations.add((str(number), url))
        entries.append(f"{number}. {author} ({year}). *{title}*. [arXiv:{eprint}]({url}).")
    require(set(re.findall(r"\[\[(\d+)\]\]\(([^)]+)\)", prose)) == citations,
            "Match the numbered citations to the bibliography")
    return "\n".join(entries)


def replace(text, blocks):
    for key, value in blocks.items():
        start, end = f"<!-- paper:{key} -->", f"<!-- /paper:{key} -->"
        require(text.count(start) == text.count(end) == 1 and text.index(start) < text.index(end),
                f"Expected one complete paper block for {key}")
        left, body = text.split(start)
        _, right = body.split(end)
        text = f"{left}{start}\n{value}\n{end}{right}"
    return text


def outputs(comparison):
    (proof, printed), study, stable = rules(), workers(), latency(comparison)
    files = {BIB, *semantics.INPUTS, printed_rules.MANIFEST, printed_rules.CHECKER,
             *map(str, Path("proofs").rglob("*.antt")), str(benchmark_history.INVENTORY),
             "src/eval/product.rt", "src/eval/update.rt", "src/eval/paths.rt",
             "src/builtins.rt", "src/json.rt", "src/json/event_plan.rt", "src/ops.rt",
             "src/eval/fold/tests.rt",
             "src/validate.rt", "src/tests.rt",
             "src/planner/view.rt", "src/planner/mode.rt", "src/planner/tests/reference.rt",
             "src/json/ranges.rt", "src/parallel/dispatch.rt", "src/parallel/worker.rt",
             "src/parallel/query.rt", "src/parallel/tests.rt",
             "BUILD.bazel", "tests/agent_cli.py", "tests/flags.py",
             *(item["file"] for item in proof["bindings"].values()),
             str(WORKERS / "manifest.json"), str(WORKERS / "samples.jsonl")}
    jq = jq_results()
    files.update(("tests/jq/audit.json", "tests/jq/cases.jsonl", "tests/jq/gaps.jsonl", "tests/jq/modules.json",
                  "tests/jq_compatibility.py", "tests/jq_source.py"))
    if stable:
        files.update(benchmark_history.LIVE)
        files.update(f"docs/{stable['directory']}/{name}" for name in ("manifest.json", "samples.jsonl"))
    index = dict(schema=1, semantic_rules=proof, printed_candidates=printed.index(),
                 worker_experiment=study, stable_latency=stable,
                 jq_model_replay=jq["model"],
                 jq_additional_replays={k: v for k, v in jq.items() if k != "model"},
                 sha256={name: sha(regular(name)) for name in sorted(files)})
    result = {INDEX: json.dumps(index, indent=2, ensure_ascii=False) + "\n"}
    for suffix, name in zip(("", ".zh-CN"), PAIRS):
        zh = bool(suffix)
        table, figure = worker_view(study, zh)
        text = regular(name).decode()
        prose = replace(text, dict.fromkeys(SOURCES, ""))
        equation_count(prose)
        for key in proof["bindings"]:
            require(f"`{key}`" in prose, f"Discuss the production scope of {key} in {name}")
        result[name] = replace(text, dict(proof=proof_table(proof, zh), jq=jq_text(jq, zh), workers=table,
                                          printed=printed_rules.summary(printed.sections, zh),
                                          stable=stable_text(stable, zh), sources=references(prose)))
        result[f"paper/figures/workers{suffix}.svg"] = figure
    en, zh_cn = (inline_math(name, result[name]) for name in PAIRS)
    require(en == zh_cn, "Match inline math in the corresponding paper sections")
    return result


def apply_files(files, *, write=False):
    for name, content in files.items():
        path = Path(name)
        require(path.resolve() == path.absolute(), f"Linked paper output {name}")
        if write:
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content.encode())
        else:
            require(regular(path) == content.encode(),
                    f"Stale {name}. Run python3 scripts/paper.py --write and review both languages")


def update(comparison, *, write=False):
    apply_files(outputs(comparison), write=write)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args()
    try:
        update(load_comparison(Path.cwd()), write=args.write)
        print("Paper evidence, tables and figures " + ("updated for review" if args.write else "match"))
    except (ValueError, OSError, KeyError, TypeError) as error:
        sys.exit(f"Paper evidence failed: {error}")
