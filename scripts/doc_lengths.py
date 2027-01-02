"""Measure registered Markdown and enforce nonblank line limits on reader pages."""
import json
import os
from pathlib import Path
import sys

from doc_pairs import INVENTORY, discover


# A removed or renamed entry must not silently become an uncapped page.
OVERVIEW = "docs/ai-benchmarks.md"
READER_PAGES = {
    "README.md": "Move extended examples to the user guide.",
    "docs/roadmap.md": "Move task details to their tracking issues.",
    "docs/guide.md": "Move maintainer procedures to the development or release guide.",
    OVERVIEW: "Move detailed results to the comparison or history pages.",
}


def unique(fields):
    result = {}
    for name, value in fields:
        if name in result:
            raise ValueError(f"{INVENTORY.name}: duplicate key {name}")
        result[name] = value
    return result


def policy():
    data = json.loads(INVENTORY.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if (not isinstance(data, dict) or not isinstance(data.get("required"), list)
            or not all(isinstance(name, str) for name in data["required"])
            or not isinstance(data.get("bilingual"), list)):
        raise ValueError(f"{INVENTORY.name}: invalid documentation inventory")
    limits = data.get("line_limits")
    if not isinstance(limits, dict) or limits.keys() != set(READER_PAGES):
        raise ValueError(f"{INVENTORY.name}: expected line_limits for {', '.join(READER_PAGES)}")
    for name, limit in limits.items():
        if type(limit) is not int or limit <= 0:
            raise ValueError(f"{INVENTORY.name}: {name} needs a positive integer in line_limits")
        if name not in data["required"]:
            raise ValueError(f"{INVENTORY.name}: unregistered reader page {name}")
    return limits


def counts(path):
    # Universal newlines and splitlines() would also split on a lone CR or
    # Unicode separators inside a code example. A trailing CR is whitespace.
    text = Path(path).read_bytes().decode("utf-8")
    lines = sum(bool(line.strip()) for line in text.split("\n"))
    return lines, sum(not c.isspace() for c in text)


def report():
    limits = policy()
    pages, pairs = discover()
    others = sorted(name for name in pages if name not in limits and not name.endswith(".zh-CN.md"))
    print("Documentation length by locale. Characters exclude whitespace.")
    failed = False
    print("Locale  Nonblank  Characters     Limit  Margin          Path")
    for en in (*READER_PAGES, *others):
        for locale, path in [("en", en)] + ([("zh-CN", pairs[en])] if en in pairs else []):
            limit = limits.get(en)
            lines, chars = counts(path)
            margin = "uncapped"
            if limit is not None:
                margin = f"{limit - lines} left" if lines <= limit else f"{lines - limit} over"
            note = " (generated comparison)" if en == "docs/stable-comparison.md" else ""
            print(f"{locale:<6}  {lines:>8}  {chars:>10}  {limit or '-':>8}  {margin:<14}  {path}{note}")
            if limit is None or 10 * lines < 9 * limit:
                continue
            exceeds = lines > limit
            failed = failed or exceeds
            level = "error" if exceeds else "warning"
            prefix = level + ": "
            if os.environ.get("GITHUB_ACTIONS") == "true":
                prefix = f"::{level} file={path}::"
            print(f"{prefix}{path} ({locale}) has {lines} nonblank lines "
                  f"(limit {limit}, {margin}). {READER_PAGES[en]}", file=sys.stderr)
    return not failed


if __name__ == "__main__":
    try:
        if not report():
            sys.exit(1)
    except (OSError, ValueError) as error:
        sys.exit(f"Documentation length report: {error}")
