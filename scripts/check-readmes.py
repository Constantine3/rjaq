"""Compare facts that must survive translation. Review translated prose separately."""

from collections import Counter
import json
import math
from pathlib import Path
import re
import sys

from benchmark_charts import REPORT, charts, read_table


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


def release_claim(path, measured):
    # Only the marked summary names the stable table. Other builds may print
    # the same version, including elsewhere in the same performance section.
    text = path.read_text(encoding="utf-8")
    marker = r"^### (.+)\n\n<!-- release-benchmark: (current|historical) -->\n(.+)"
    blocks = re.findall(marker, text, re.M)
    if len(blocks) != 1 or text.count("<!-- release-benchmark:") != 1:
        raise ValueError(f"{path} needs one marked release summary for {measured}")
    heading, kind, line = blocks[0]
    links = re.findall(r"\[(rjaq [0-9]+\.[0-9]+\.[0-9]+)\]\(([^)]+)\)", line)
    if len(links) != 1:
        raise ValueError(f"{path} needs one linked {measured} sample log")
    label, link = links[0]
    version = measured.removeprefix("rjaq ")
    if label != measured or re.findall(r"[0-9]+\.[0-9]+\.[0-9]+", heading) != [version]:
        raise ValueError(f"{path} labels '{heading}' as {label}, stable table reports {measured}")
    expected = f"docs/benchmarks/v{version}.jsonl"
    if link != expected:
        raise ValueError(f"{path} links {link} for {measured}, expected {expected}")
    return kind, Path(link)


def check_release():
    versions, _ = read_table()
    measured = versions[0]
    if not re.fullmatch(r"rjaq [0-9]+\.[0-9]+\.[0-9]+", measured):
        raise ValueError(f"{REPORT} has invalid release {measured}")
    claims = [release_claim(Path(name), measured) for name in ("README.md", "README.zh-CN.md")]
    (kind, log), (other, _) = claims
    if kind != other:
        raise ValueError(f"README.md and README.zh-CN.md disagree on current or historical {measured}")

    # A historical comparison keeps the identity recorded in its report.
    # A current one must also describe the CLI and the packaged executable.
    version = measured.removeprefix("rjaq ")
    # Source comparisons elsewhere may use the same table format and version.
    report = REPORT.read_text(encoding="utf-8")
    section = report.partition("\n### Measurement log\n")[2]
    section = re.split(r"^#{1,3} ", section, maxsplit=1, flags=re.M)[0]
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
    found = False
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
            if not isinstance(row.get("samples"), list) or not row["samples"]:
                raise ValueError(f"{log}:{number} missing samples for {measured}")
            for i, pair in enumerate(row["samples"], 1):
                if (not isinstance(pair, list) or len(pair) != 2
                        or not all(type(v) in (int, float) and 0 <= v < math.inf for v in pair)
                        or pair[0] == 0):
                    raise ValueError(f"{log}:{number} invalid sample {i} for {measured}, "
                                     "expected positive ms and nonnegative peak RSS")
            found = True
    if not found:
        raise ValueError(f"{log} has no measurements for {measured}")


def main():
    checks = [compare(stem) for stem in ("README", "CONTRIBUTING", "CHANGELOG", "docs/guide", "docs/roadmap", "docs/scripting")]
    try:
        check_release()
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        checks.append(False)
    for path, expected in charts():
        readme = Path("README.zh-CN.md" if ".zh-CN." in path.name else "README.md")
        images = re.findall(r"!\[[^\]]+\]\(([^)]+)\)", readme.read_text(encoding="utf-8"))
        if path.as_posix() not in images:
            print(f"{readme} must embed {path}", file=sys.stderr)
            return 1
        if not path.is_file() or path.read_text(encoding="utf-8") != expected:
            print(f"Regenerate {path} with python3 scripts/benchmark_charts.py", file=sys.stderr)
            return 1
    if not all(checks):
        return 1
    print("Bilingual documentation matches. Benchmark charts are up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
