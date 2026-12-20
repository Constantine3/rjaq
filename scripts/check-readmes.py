"""Compare facts that must survive translation. Review translated prose separately."""

from collections import Counter
from pathlib import Path
import re
import sys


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
    text = text.replace("](README.zh-CN.md)", "](README.md)")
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


def main():
    en, zh = sections("README.md"), sections("README.zh-CN.md")
    differences = sorted(k for k in en.keys() | zh.keys() if en.get(k) != zh.get(k))
    for key in differences:
        print(f"Mismatch in {key}", file=sys.stderr)
        for doc in (en, zh):
            print(str(doc.get(key))[:500], file=sys.stderr)
    if differences:
        return 1
    print("README commands, examples, links, inline code and figures match.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
