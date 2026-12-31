"""Compare facts that must survive translation. Review translated prose separately."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median
import sys

import readme_demo
from doc_reviews import check_reviews
from benchmark_charts import REPORT, TOOLS, charts, localized_tables, read_table
from doc_pairs import COMMENT, REPOSITORY_BLOB, link_targets, paired_sections, sections, visible_text
from benchmark_history import check_inventory
from benchmark_sections import check_sections
from stable_evidence import load_comparison
from stable_report import comparison


def check_release():
    versions, _ = read_table()
    measured = versions[0]
    if not re.fullmatch(r"rjaq [0-9]+\.[0-9]+\.[0-9]+", measured):
        raise ValueError(f"{REPORT} has invalid release {measured}")

    # Source builds elsewhere in the report can print the same version.
    report = REPORT.read_text(encoding="utf-8")
    section = report.partition("\n### Measurement log\n")[2]
    section = re.split(r"^#{1,3} ", section, maxsplit=1, flags=re.M)[0]
    marker = r"^<!-- release-benchmark: (current|historical) -->\n(.+)"
    match = re.search(marker, section, re.M)
    if not match or report.count("<!-- release-benchmark:") != 1:
        raise ValueError(f"{REPORT} needs one marked release log in 'Measurement log'")
    kind, line = match.groups()
    version = measured.removeprefix("rjaq ")
    link = f"benchmarks/v{version}.jsonl"
    if re.findall(r"\[(rjaq [\d.]+)\]\(([^)]+)\)", line) != [(measured, link)]:
        raise ValueError(f"{REPORT} must link [{measured}]({link}) in 'Measurement log'")
    log = REPORT.parent / link
    identities = re.findall(r"^\| `rjaq` \| ([^ |]+) \| `([0-9a-f]{64})` \|$", section, re.M)
    if len(identities) != 1 or identities[0][0] != version:
        raise ValueError(f"{REPORT} needs one release asset digest for {measured} in 'Measurement log'")
    digest = identities[0][1]
    if kind == "current":
        source = Path("src/main.rt").read_text(encoding="utf-8")
        cli = re.findall(r'^\s*println!\("(rjaq [0-9.]+)"\);', source, re.M)
        if cli != [measured]:
            raise ValueError(f"Current table reports {measured}, src/main.rt reports {cli}")
        formula = Path("Formula/rjaq.rb").read_text(encoding="utf-8")
        if re.findall(r'^  version "([^"]+)"', formula, re.M) != [version]:
            raise ValueError(f"Formula/rjaq.rb version differs from current {measured}")
        if re.findall(r'^  sha256 "([^"]+)"', formula, re.M) != [digest]:
            raise ValueError(f"Formula/rjaq.rb SHA-256 differs from current {measured}")

    if not log.is_file():
        raise ValueError(f"Missing sample log {log} for {measured}")
    measurements = []
    with log.open(encoding="utf-8") as rows:
        for number, line in enumerate(rows, 1):
            try:
                row = json.loads(line)
            except ValueError as error:
                raise ValueError(f"{log}:{number} invalid JSON") from error
            if not isinstance(row, dict) or not row.get("program"):
                raise ValueError(f"{log}:{number} missing program")
            if row["program"] != "rjaq":
                continue
            if row.get("version") != measured:
                raise ValueError(f"{log}:{number} reports {row.get('version')}, expected {measured}")
            if row.get("sha256") != digest:
                raise ValueError(f"{log}:{number} SHA-256 differs from the {measured} release asset")
            if "bytes" in row and (type(row["bytes"]) is not int or row["bytes"] < 0):
                raise ValueError(f"{log}:{number} invalid input size for {measured}")
            if not isinstance(row.get("samples"), list) or not row["samples"]:
                raise ValueError(f"{log}:{number} missing samples for {measured}")
            for i, pair in enumerate(row["samples"], 1):
                if (not isinstance(pair, list) or len(pair) != 2
                        or not all(type(v) in (int, float) and 0 <= v < math.inf for v in pair)
                        or pair[0] == 0):
                    raise ValueError(f"{log}:{number} invalid sample {i} for {measured}, "
                                     "expected positive ms and nonnegative peak RSS")
            measurements.append(row)
    if not measurements:
        raise ValueError(f"{log} has no measurements for {measured}")
    return measured, measurements


def check_archive(gallery):
    """The old report and its inputs survive even when the featured release changes."""
    archive = REPORT.parent / "benchmarks/v0.14.0.jsonl"
    data = archive.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    # A modified generator and its regenerated output can agree with each other.
    hashes = [f"{digest}  {archive.as_posix()}"]
    hashes.extend(f"{hashlib.sha256(Path(name).read_bytes()).hexdigest()}  {name}" for name in sorted(gallery))
    lock = Path(__file__).with_name("benchmark-archive.sha256")
    report = REPORT.read_text(encoding="utf-8")
    if (hashes != lock.read_text(encoding="utf-8").splitlines() or digest not in report
            or "<!-- release-benchmark: historical -->" not in report):
        raise ValueError(f"Restore the original {archive}, historical record and gallery from {lock.name}")

    versions, table = read_table()
    # The archived captions map to the raw rjaq queries in file order.
    captions = hashlib.sha256("\n".join(table).encode()).hexdigest()
    if captions != "11229657cd0257e05b3ca0553a875587aa7859367836af2457ed65d47ca05578":
        raise ValueError(f"{REPORT} changed the historical workloads or their order")
    entries = [json.loads(line) for line in data.splitlines()]
    suites = {}
    for row in entries:
        suites.setdefault(row["suite"], []).append(row)
    summary = []
    for suite, group in suites.items():
        cpu, = {r["cpu"] for r in group}
        count, = {len(r["samples"]) for r in group if r.get("samples")}
        summary.append(f"| `{suite}` | {cpu} | {len(group)} | {count} |")
    if "\n".join(summary) not in report:
        raise ValueError(f"{REPORT} changed the archived suites, CPUs or sample counts")
    identities = {r["program"]: (r["version"].replace("jq-", "jq "), r["sha256"]) for r in entries}
    for name, (label, sha) in identities.items():
        if f"| `{name}` | {label.split()[1]} | `{sha}` |" not in report:
            raise ValueError(f"{REPORT} changed the historical {name} identity")
    if versions != [identities[role][0] for role in TOOLS]:
        raise ValueError(f"{REPORT} changed the historical table header")
    rows = {(r["suite"], r["case"], r["program"]): r.get("samples", []) for r in entries
            if r["suite"] in ("public", "results", "budgets")}
    cases = [(suite, case) for suite, case, role in rows if role == "rjaq"]
    for (name, cells), (suite, case) in zip(table.items(), cases, strict=True):
        for tool, cell in zip(TOOLS, cells):
            samples = rows.get((suite, case, tool), [])
            expected = [f"{median(column):.2f}" for column in zip(*samples)] if samples else None
            if cell != expected:
                raise ValueError(f"{REPORT} historical {name} / {tool} differs from {archive}")

    translation = REPORT.with_suffix(".zh-CN.md").read_text(encoding="utf-8")
    if "<!-- release-benchmark:" in translation or digest not in translation:
        raise ValueError("Keep the historical digest in both languages and the single marker in English")
    localized_tables()


def check_development_links(pairs):
    """Keep existing bookmarks useful even when both translations change together."""
    from doc_pairs import anchors

    moved = (
        ("build", "构建"),
        ("native-rattle-requirements", "原生-rattle-要求"),
        ("formal-verification-with-rattle", "rattle-形式化验证"),
        ("examples-of-checked-contracts", "已验证的合约示例"),
        ("limits-of-the-proofs", "证明的适用范围"),
        ("tests", "测试"),
        ("compare-two-local-builds", "对比两个本地构建"),
        ("structured-events", "结构化事件"),
        ("pull-request-checks", "拉取请求检查"),
        ("offline-general-queries", "离线通用查询基准"),
        ("comparing-filter-spellings", "比较过滤器的不同写法"),
        ("local-verification-and-benchmarks", "本地验证与基准测试"),
    )
    for language, suffix in enumerate(("", ".zh-CN")):
        guide = [pair[language] for pair in pairs["docs/guide"]]
        entries = anchors(guide)
        for route in moved:
            fragment = route[language]
            target = f"development{suffix}.md#{fragment}"
            if fragment not in entries or not any(
                not kind and label.strip() and url == target
                for kind, label, url in link_targets(visible_text(guide[entries[fragment]].prose))
            ):
                raise ValueError(f"docs/guide{suffix}.md#{fragment} must link to {target}")


def check_discussion_template(path, source, intro=None):
    # Match the opening line that contributors actually see, including the follow-up rule.
    notice = "**Use English only for titles, descriptions, comments, reviews, replies, and follow-ups.**"
    if intro is not None and not intro.startswith(notice + "\n"):
        raise ValueError(f"{path} must open with the English-only discussion rule")
    if re.search(r"[\u3400-\u9fff]|either language|English or (?:Simplified )?Chinese", source, re.I):
        raise ValueError(f"{path} must use English only")


def check_community():
    """Check GitHub's default files as well as the links used in the PR editor."""
    from doc_pairs import anchors, sections, switch_label

    blob = REPOSITORY_BLOB + "main/"
    private = "https://github.com/Constantine3/rjaq/security/advisories/new"
    for page, fragment in (("CODE_OF_CONDUCT.md", "rjaq-社区行为准则"), ("SECURITY.md", "安全问题报告")):
        if fragment not in anchors(sections(page)):
            raise ValueError(f"{page} must retain #{fragment}")
    for stem in ("CODE_OF_CONDUCT", "SECURITY", ".github/PULL_REQUEST_TEMPLATE"):
        template = stem.startswith(".github/")
        for suffix, other in ((".md", ".zh-CN.md"), (".zh-CN.md", ".md")):
            path = Path(stem + suffix)
            label = switch_label(path.as_posix())
            source = path.read_text(encoding="utf-8")
            text = visible_text(source)
            if template and suffix == ".md":
                check_discussion_template(path, source, source)
            if template:
                # Authors also see raw URLs in HTML comments in the PR editor.
                for comment in re.findall(r"<!--(.*?)-->", source, re.S):
                    for url in re.findall(r"https://[^\s<>]+", comment):
                        target, _, fragment = url.removeprefix(blob).partition("#")
                        if (not url.startswith(blob) or not Path(target).resolve().is_relative_to(Path.cwd())
                                or not Path(target).is_file() or fragment and fragment not in anchors(sections(target))):
                            raise ValueError(f"{path} has a broken editor link {url}")
            links = {(name, url) for kind, name, url in link_targets(text) if not kind}
            switch = f"{blob if template else ''}{stem}{other}"
            if (label, switch) not in links:
                raise ValueError(f"{path} must include [{label}]({switch})")
            target = private if stem == "SECURITY" else blob + "SECURITY" + suffix
            if (template or stem == "SECURITY") and not any(url == target for _, url in links):
                raise ValueError(f"{path} must link to {target}")

    forms = Path(".github/ISSUE_TEMPLATE")
    config = forms / "config.yml"
    source = config.read_text(encoding="utf-8")
    check_discussion_template(config, source)
    if not re.search(rf"^\s*url: {re.escape(private)}$", source, re.M):
        raise ValueError(f"{config} must link to {private}")
    for name in ("bug", "compatibility", "feature", "performance"):
        pages = ["SECURITY"]
        if name == "feature":
            pages.append("docs/roadmap")
        if name == "compatibility":
            pages.append("docs/compatibility")
        check_form_links(forms / f"{name}.yml", [blob + page for page in pages])


def sample_figures(row):
    """Match the report's two-decimal presentation of raw time, RSS and input size."""
    times, peaks = zip(*row["samples"])
    figures = {f"{median(times):.2f} ms", f"{median(peaks):.2f} MiB"}
    if "bytes" in row:
        figures.add(f"{row['bytes'] / 2**20:.2f} MiB")
    return figures


def check_overview_charts():
    # A renderer that drops a figure can still reproduce its own output.
    # Check the required placements independently, including collapsed sections.
    for suffix, heading, first, second in (
        ("", "Benchmarks", "First result and completion", "Time and memory across five workloads"),
        (".zh-CN", "性能对比", "首条响应与整批完成时间", "五项任务的耗时和内存"),
    ):
        latency = f"benchmark-latency{suffix}.svg"
        workloads = f"benchmark-workloads{suffix}.svg"
        for page, expected in (
            (Path(f"README{suffix}.md"), [(heading, f"docs/{latency}")]),
            (Path(f"docs/stable-comparison{suffix}.md"), [(first, latency), (second, workloads)]),
        ):
            images = []
            for section in sections(page):
                prose = visible_text(section.prose)
                for kind, label, url in link_targets(prose):
                    if kind != "!" or not label.strip():
                        continue
                    if section.heading in (heading, first, second) or url.startswith(("benchmark-", "docs/benchmark-")):
                        if "<details" in prose.lower().split(url, 1)[0]:
                            raise ValueError(f"{page} must show {url} outside collapsed content")
                        images.append((section.heading, url))
            if images != expected:
                raise ValueError(f"{page} must show each localized overview chart once in order: {expected}")


def check_charts(measured, measurements):
    # Both localized galleries must be visible, even when the homepage has no chart.
    gallery = set()
    for path, expected in charts():
        gallery.add(path.as_posix())
        if not path.is_file() or path.read_text(encoding="utf-8") != expected:
            raise ValueError(f"Regenerate {path} with python3 scripts/benchmark_charts.py")

    for suffix in ("", ".zh-CN"):
        report = REPORT.with_suffix(f"{suffix}.md")
        expected = {Path(name).name for name in gallery if name.endswith(".zh-CN.svg") == bool(suffix)}
        items = list(sections(report))
        current = f"stable-comparison{suffix}.md"
        if len(items) < 2 or not any(not kind and label.strip() and url == current
                   for kind, label, url in link_targets(visible_text(items[1].prose))):
            raise ValueError(f"{report} must link the full comparison at {current}")
        pictures = [url for item in items
                    for kind, label, url in link_targets(visible_text(item.prose))
                    if kind == "!" and label.strip() and url.endswith(".svg")]
        if missing := expected - set(pictures):
            raise ValueError(f"{report} must link {min(missing)}")
        if len(pictures) != len(expected):
            raise ValueError(f"{report} must show each localized chart exactly once")
        path = Path(f"README{suffix}.md")
        target = report.as_posix() + ("#历史稳定版" if suffix else "#stable-releases")
        prose = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
        for section in re.split(r"^#+ .+$", prose, flags=re.M):
            images = re.findall(r"!\[[^\]]*\]\((docs/[^)]+-benchmarks(?:\.zh-CN)?\.svg)\)", section)
            labels = re.findall(r"\[(rjaq [\d.]+)\]\(" + re.escape(target) + r"\)", section)
            if not images and not labels:
                continue
            for image in images:
                if not image.endswith(f"-benchmarks{suffix}.svg") or image not in gallery:
                    raise ValueError(f"{path} has an invalid localized chart {image}")
            if labels != [measured]:
                raise ValueError(f"{path} must link the benchmark to the {measured} comparison")
            # A highlighted result should describe one query, even when both
            # translations repeat the same typo or mix the best of two rows.
            figures = set(re.findall(r"\d+(?:\.\d+)? (?:ms|MiB)\b", section))
            if figures and not any(figures <= sample_figures(row) for row in measurements):
                raise ValueError(f"{path} benchmark figures do not match a single {measured} sample row")

    return gallery


def check_form_links(form, bases):
    text = form.read_text(encoding="utf-8")
    # Only the first Markdown field's literal value is the contributor-facing introduction.
    header = "\nbody:\n  - type: markdown\n    attributes:\n      value: |\n"
    value = text.partition(header)[2]
    markdown = re.split(r"(?m)^ {0,7}\S", value, maxsplit=1)[0]
    check_discussion_template(form, text, markdown.removeprefix(" " * 8))
    links = [(label, url) for kind, label, url in link_targets(visible_text(markdown)) if not kind]
    for base in bases:
        localized = [(label, url) for label, url in links if url.startswith(base)]
        if ([url for _, url in localized] != [base + ".md", base + ".zh-CN.md"]
                or any(not re.search(r"\w", label)
                       or label.endswith(" in Simplified Chinese") != url.endswith(".zh-CN.md")
                       for label, url in localized)):
            raise ValueError(f"{form} must link each language to its own {base} page")


def check_notices(sections):
    quotes = []
    for english, chinese in sections:
        for page in (english, chinese):
            text = COMMENT.sub("", page.prose)
            quotes.append([line for line in text.splitlines() if line.startswith(">")])
    if not any(quotes) or quotes[::2] != quotes[1::2]:
        raise ValueError("Keep the Rattle attribution identical in both third-party notices")


def main(refresh=None):
    success = True
    try:
        pairs = paired_sections(report_pending=True)
        check_development_links(pairs)
        check_notices(pairs["THIRD_PARTY_NOTICES"])
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        success = False
    try:
        check_community()
        measured, measurements = check_release()
        gallery = check_charts(measured, measurements)
        check_archive(gallery)
        check_sections(check_inventory())
        data = load_comparison(Path.cwd())
        comparison(data)
        if data and data["channel"] == "stable":
            check_overview_charts()
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        success = False
    if not success:
        return 1
    try:
        readme_demo.main(["--check"])
        check_reviews(pairs, refresh)
        if refresh is None:
            print(f"Checked {len(pairs)} bilingual review files, {sum(map(len, pairs.values()))} sections")
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print("Bilingual documentation matches. Benchmark charts are up to date.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--refresh", action="append", nargs=2, metavar=("ENGLISH", "CHINESE"),
                        help="refresh one reviewed pair after all offline checks pass")
    args = parser.parse_args()
    if args.refresh and len(args.refresh) != 1:
        parser.error("specify --refresh only once")
    sys.exit(main(args.refresh[0] if args.refresh else None))
