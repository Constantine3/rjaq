"""Compare facts that must survive translation. Review translated prose separately."""

from collections import Counter
import json
import math
from pathlib import Path
import re
from statistics import median
import sys

from benchmark_charts import REPORT, charts, read_table


def section_link(path, match):
    """Compare cross-page links by section position, as for same-page links."""
    target, fragment = match.groups()
    if target.endswith(".zh-CN.md") != path.endswith(".zh-CN.md"):
        raise ValueError(f"{path} links to the wrong language: {target}")
    page = Path(path).with_name(target)
    body = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.S)
    anchors = [name.lower().replace(" ", "-") for name in re.findall(r"^#+ (.+)$", body, re.M)]
    if fragment not in anchors:
        raise ValueError(f"{path} has a broken section link {target}#{fragment}")
    target = target.replace(".zh-CN.md", ".md")
    return f"]({target}#section-{anchors.index(fragment)})"


def sections(path):
    text = Path(path).read_text(encoding="utf-8")
    blocks = []
    for block in text.split("```")[1::2]:
        lines = [line.rstrip() for line in block.splitlines()
                 if not re.match(r"^\s*#\s+[A-Za-z\u4e00-\u9fff]", line)]
        blocks.append("\n".join(lines))
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    headings = re.findall(r"^(#+) (.+)$", text, re.M)
    anchors = ["#" + name.lower().replace(" ", "-") for _, name in headings]
    for target in re.findall(r"\]\((#[^)]+)\)", text):
        if target not in anchors:
            raise ValueError(f"{path} has a broken section link {target}")
        text = text.replace(f"]({target})", f"](section-{anchors.index(target)})")
    text = re.sub(r"\]\(((?:compatibility|guide)(?:\.zh-CN)?\.md)#([^)]+)\)",
                  lambda match: section_link(path, match), text)
    # The compatibility page itself links to the other language in the switch.
    if not Path(path).name.startswith("compatibility."):
        for target in re.findall(r"\]\(((?:docs/)?compatibility(?:\.zh-CN)?\.md)\)", text):
            if target.endswith(".zh-CN.md") != path.endswith(".zh-CN.md"):
                raise ValueError(f"{path} links to the wrong language: {target}")
    text = text.replace(".zh-CN.md)", ".md)").replace(".zh-CN.svg)", ".svg)")
    facts = {"commands and examples": blocks,
             "heading levels": [level for level, _ in headings]}
    if Path(path).name.startswith("CHANGELOG."):
        facts["release headings"] = [name for _, name in headings
                                     if re.search(r"\d{4}-\d{2}-\d{2}|/releases/tag/", name)]
    for i, body in enumerate(re.split(r"^#+ .+$", text, flags=re.M)[1:]):
        facts[f"section {i} links"] = Counter(re.findall(r"\]\(([^)]+)\)", body))
        facts[f"section {i} inline code"] = Counter(re.findall(r"`([^`\n]+)`", body))
        # Compare performance rows in order so swapped columns are caught.
        facts[f"section {i} table"] = [line.split("|")[2:-1] for line in body.splitlines()
                                        if line.startswith("|") and line.count("|") >= 4]
        prose = re.sub(r"`[^`]+`|\]\([^)]+\)", "", body)
        facts[f"section {i} numbers"] = Counter(re.findall(r"\d+(?:[.,]\d+)*%?", prose))
    return facts


def compare(stem):
    en, zh = sections(stem + ".md"), sections(stem + ".zh-CN.md")
    differences = sorted(k for k in en.keys() | zh.keys() if en.get(k) != zh.get(k))
    for key in differences:
        print(f"Mismatch in {stem} {key}", file=sys.stderr)
        for doc in (en, zh):
            print(str(doc.get(key))[:500], file=sys.stderr)
    return not differences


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


def sample_figures(row):
    """Match the report's two-decimal presentation of raw time, RSS and input size."""
    times, peaks = zip(*row["samples"])
    figures = {f"{median(times):.2f} ms", f"{median(peaks):.2f} MiB"}
    if "bytes" in row:
        figures.add(f"{row['bytes'] / 2**20:.2f} MiB")
    return figures


def check_charts(measured, measurements):
    # The report owns the full gallery, even when no chart appears on the homepage.
    report = REPORT.read_text(encoding="utf-8")
    gallery = set()
    for path, expected in charts():
        gallery.add(path.as_posix())
        if f"]({path.name})" not in report:
            raise ValueError(f"{REPORT} must link {path.name}")
        if not path.is_file() or path.read_text(encoding="utf-8") != expected:
            raise ValueError(f"Regenerate {path} with python3 scripts/benchmark_charts.py")

    for suffix in ("", ".zh-CN"):
        path = Path(f"README{suffix}.md")
        prose = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
        for section in re.split(r"^#+ .+$", prose, flags=re.M):
            images = re.findall(r"!\[[^\]]*\]\((docs/[^)]+-benchmarks(?:\.zh-CN)?\.svg)\)", section)
            labels = re.findall(r"\[(rjaq [\d.]+)\]\(docs/ai-benchmarks\.md#stable-releases\)", section)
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


def check_compatibility_form():
    form = Path(".github/ISSUE_TEMPLATE/compatibility.yml")
    base = "https://github.com/Constantine3/rjaq/blob/main/docs/compatibility"
    intro = form.read_text(encoding="utf-8").partition("  - type: input")[0]
    intro = re.sub(r"<!--.*?(?:-->|$)", "", intro, flags=re.S)
    links = re.findall(r"\[([^]]+)\]\(" + re.escape(base) + r"(\.zh-CN)?\.md\)", intro)
    if (len(links) != 2 or {suffix for _, suffix in links} != {"", ".zh-CN"}
            or any(bool(re.search(r"[\u4e00-\u9fff]", label)) != bool(suffix) for label, suffix in links)):
        raise ValueError(f"{form} must link each language to its compatibility guide")


def main():
    pairs = ("README", "CONTRIBUTING", "CHANGELOG", "docs/guide", "docs/roadmap",
             "docs/scripting", "docs/release-ci", "docs/compatibility")
    checks = []
    try:
        checks.extend(compare(stem) for stem in pairs)
        check_compatibility_form()
        measured, measurements = check_release()
        check_charts(measured, measurements)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        checks.append(False)
    if not all(checks):
        return 1
    print("Bilingual documentation matches. Benchmark charts are up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
