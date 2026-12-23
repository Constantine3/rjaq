"""Compare facts that must survive translation. Review translated prose separately."""

from collections import Counter
from pathlib import Path
import re
import sys

from benchmark_charts import charts, read_table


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


def main():
    checks = [compare(stem) for stem in ("README", "docs/guide", "docs/roadmap")]
    versions, _ = read_table()
    rjaq = versions[0]
    if f'println!("{rjaq}")' not in Path("src/main.rt").read_text(encoding="utf-8"):
        print(f"Benchmark table still reports {rjaq}. Rerun benchmarks for the CLI version.", file=sys.stderr)
        return 1
    images = {}
    for name in ("README.md", "README.zh-CN.md"):
        text = Path(name).read_text(encoding="utf-8")
        # A release mentioned in the introduction can coexist with stale results.
        performance = next((block for block in re.split(r"^## ", text, flags=re.M)
                            if "docs/budget-benchmarks" in block), "")
        if rjaq not in re.findall(r"rjaq \d+\.\d+\.\d+", performance):
            print(f"Refresh {name} performance results for {rjaq}", file=sys.stderr)
            return 1
        images[name] = re.findall(r"!\[[^\]]+\]\(([^)]+)\)", text)
    for path, expected in charts():
        readme = "README.zh-CN.md" if ".zh-CN." in path.name else "README.md"
        if path.as_posix() not in images[readme]:
            print(f"{readme} must embed {path}", file=sys.stderr)
            return 1
        if not path.is_file() or path.read_text(encoding="utf-8") != expected:
            print(f"Regenerate {path} with python3 scripts/benchmark_charts.py", file=sys.stderr)
            return 1
    if not all(checks):
        return 1
    print("README, guide and roadmap facts match. Benchmark charts are up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
