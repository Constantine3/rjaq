"""Offline checks for the Markdown conventions used by rjaq's reader pages."""

from collections import Counter
from dataclasses import dataclass
from html import unescape
import os
from pathlib import Path
import posixpath
import re
from urllib.parse import unquote, urlsplit


REQUIRED = {"README", "CONTRIBUTING", "CHANGELOG", "docs/guide", "docs/roadmap", "docs/scripting"}
# Exact paths only. A translation turns a shared reference into a checked pair.
SHARED = {
    "AGENTS.md", "CODE_OF_CONDUCT.md", "SECURITY.md", "THIRD_PARTY_NOTICES.md",
    ".github/PULL_REQUEST_TEMPLATE.md", "tests/upstream/README.md",
    "docs/compatibility.md", "docs/ai-benchmarks.md",
}
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
LINK = re.compile(r'(!?)\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\(\s*'
                  r'(<[^>\n]+>|(?:[^()\s]|\([^()\s]*\))+)(?:\s+"[^"]*")?\s*\)')
HTML_LINK = re.compile(r'<(a|img)\b[^>]*?\b(?:href|src)=["\']([^"\']+)["\']', re.I)
ANCHOR = re.compile(r'<a\b[^>]*?\b(?:name|id)=["\']([^"\']+)["\']', re.I)
NUMBER = re.compile(r"[+−-]?\d+(?:[.,]\d+)*%?")
MEASUREMENT = re.compile(r"[+−-]?\d+(?:[.,]\d+)*\s*(?:%|×|[KMGT]?i?B(?:/s)?|[nmµμ]?s)(?![A-Za-z])")
ITEM = re.compile(r"^( *)(?:([-*+])|(\d+)[.)])[ \t]+")


@dataclass
class Section:
    level: int
    heading: str
    body: str
    prose: str
    examples: list


def sections(path):
    """Keep the original headings and bodies for review, including section zero."""
    level, heading, fence = 0, "", ""
    comment = False
    list_indent = 0
    body, prose, examples = [], [], []
    for line in Path(path).read_text(encoding="utf-8").splitlines(keepends=True):
        if fence:
            if re.fullmatch(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", line):
                fence = ""
            else:
                # A space or tab after a shell backslash changes its meaning.
                examples[-1].append(line.removesuffix("\n"))
        elif comment or line.lstrip().startswith("<!--"):
            comment = "-->" not in line
        elif match := FENCE.match(line):
            fence = match[1]
            examples.append([line[match.end():].removesuffix("\n")])
        elif match := HEADING.match(line):
            yield Section(level, heading, "".join(body), "".join(prose), examples)
            level, heading = len(match[1]), match[2]
            body, prose, examples = [], [heading + "\n"], []
            list_indent = 0
            continue
        else:
            # Inside a list, indented code starts four columns beyond
            # the item content. "10. " already occupies four columns.
            expanded = line.expandtabs(4)
            indent = len(expanded) - len(expanded.lstrip(" "))
            if line.strip() and indent >= list_indent + 4:
                examples.append([line.removesuffix("\n")])
            else:
                if item := ITEM.match(line):
                    list_indent = item.end()
                elif line.strip() and indent < list_indent:
                    list_indent = 0
                prose.append(line)
        body.append(line)
    if fence:
        raise ValueError(f"{path} has an unclosed code fence")
    yield Section(level, heading, "".join(body), "".join(prose), examples)


def anchors(items):
    """Map GitHub heading slugs to positions, including duplicate suffixes."""
    result = {}
    for index, section in enumerate(items):
        if index:
            title = LINK.sub(r"\2", section.heading)
            title = re.sub(r"<[^>]*>| +#+$", "", title)
            base = re.sub(r"[^\w -]", "", unescape(title).lower()).replace(" ", "-")
            slug = base
            suffix = 0
            while slug in result:
                suffix += 1
                slug = f"{base}-{suffix}"
            result[slug] = index
        for name in ANCHOR.findall(CODE.sub("", section.prose)):
            result[name] = index
    return result


def discover():
    paths = set()
    for root, directories, files in os.walk("."):
        if root == ".":
            # Git metadata and local build/test output are not documentation.
            directories[:] = [d for d in directories if d not in {".git", "out", ".rattle"}]
        paths.update(str(Path(root) / name) for name in files if name.endswith(".md"))
    stems = REQUIRED | {path.removesuffix(".md").removesuffix(".zh-CN") for path in paths - SHARED}
    pairs = {}
    for stem in sorted(stems):
        en, zh = stem + ".md", stem + ".zh-CN.md"
        if en not in paths or zh not in paths:
            raise ValueError(f"Missing or unclassified documentation pair: {en} and {zh}")
        pairs[en] = zh
        pairs[zh] = en
    return {name: list(sections(name)) for name in sorted(paths)}, pairs


def resolve(source, target, label, pairs, destinations):
    """Validate a real target before normalizing its locale or fragment."""
    url = urlsplit(target)
    if url.scheme or url.netloc:
        # Archived rjaq guides also have localized siblings. Never fetch them.
        if source in pairs and target.startswith("https://github.com/Constantine3/rjaq/blob/"):
            # Match /owner/repo/blob/revision/path against known pairs.
            parts = url.path.split("/", 5)
            if len(parts) == 6 and (name := unquote(parts[5])) in pairs:
                if source.endswith(".zh-CN.md") != name.endswith(".zh-CN.md"):
                    raise ValueError(f"{source} -> {target} must link to {pairs[name]}")
                parts[5] = pairs[name] if name.endswith(".zh-CN.md") else name
                return url._replace(path="/".join(parts)).geturl()
        return target
    path = unquote(url.path)
    name = posixpath.normpath(posixpath.join(posixpath.dirname(source), path)) if path else source
    error = f"{source} -> {target}"
    if not Path(name).resolve().is_relative_to(Path.cwd()) or not Path(name).exists():
        raise ValueError(f"{error} is missing or outside the checkout")
    fragment = unquote(url.fragment)
    if name.endswith(".md"):
        if name not in destinations:
            raise ValueError(f"{error} is not classified")
        if fragment:
            if fragment not in destinations[name]:
                raise ValueError(f"{error} has a broken section link")
            fragment = destinations[name][fragment]
    if source in pairs:
        chinese = source.endswith(".zh-CN.md")
        if label == ("English" if chinese else "简体中文"):
            if name != pairs[source] or url.fragment or url.query:
                raise ValueError(f"{error} must switch to {pairs[source]}")
            return "language switch"
        if name in pairs:
            if chinese != name.endswith(".zh-CN.md"):
                raise ValueError(f"{error} must link to {pairs[name]}")
            if chinese:
                name = pairs[name]
        elif Path(name).suffix.lower() in (".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif"):
            image = Path(name)
            base = image.stem.removesuffix(".zh-CN")
            localized = image.with_name(base + ".zh-CN" + image.suffix)
            if localized.exists():
                if chinese != (image == localized):
                    raise ValueError(f"{error} has the wrong image language")
                name = str(image.with_name(base + image.suffix))
    return name, url.query, fragment


def lists(lines):
    """Compare the first ordinal and the number of items in each list."""
    result = []
    indent = None
    blank = False
    for line in lines:
        item = ITEM.match(line)
        if item:
            space, bullet, start = item.groups()
            key = len(space), bool(bullet)
            if key != indent:
                result.append([key, int(start) if start else None, 0])
            result[-1][2] += 1
            indent = key
        elif blank and line and not line.startswith(" "):
            indent = None
        blank = not line
    return result


def tables(lines, inline):
    """Keep table boundaries, row and column positions, and exact measurements."""
    def cells(line):
        return [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().removeprefix("|").removesuffix("|"))]

    result = []
    for i, line in enumerate(lines):
        if not i or "|" not in line or "|" not in lines[i - 1]:
            continue
        separator = cells(line)
        if not all(re.fullmatch(r":?-+:?", cell) for cell in separator):
            continue
        rows = [cells(lines[i - 1])]
        for row in lines[i + 1:]:
            if "|" not in row:
                break
            rows.append(cells(row))
        if any(len(row) != len(separator) for row in rows):
            raise ValueError(f"Invalid table dimensions at {lines[i - 1]}")
        result.append([[(cell, inline(cell), MEASUREMENT.findall(cell)) for cell in row] for row in rows])
    return result


def table_order(tables, translation):
    # A translated row need not share any prose. Keep cells such as tool names
    # when they occur on both sides, as well as links, code and numeric facts.
    common = {cell for table in translation for row in table for cell, _, _ in row}
    return [[[(cell if cell in common else None, facts, units)
              for cell, facts, units in row] for row in table] for table in tables]


def link_targets(visible):
    # The outer link and the image have independent destinations.
    matches = [(m.start(), *m.groups()) for m in LINK.finditer(visible)]
    for offset, _, label, _ in matches.copy():
        matches.extend((offset + 1 + m.start(), *m.groups()) for m in LINK.finditer(label))
    matches.extend((m.start(), m[1], "", m[2]) for m in HTML_LINK.finditer(visible))
    for _, kind, label, target in sorted(matches):
        yield kind, label, target.strip("<>")


def facts(section, source, pairs, destinations):
    def inline(text):
        code = CODE.findall(text)
        visible = CODE.sub("", text)
        links = [(kind, resolve(source, target, label, pairs, destinations))
                 for kind, label, target in link_targets(visible)]
        prose = LINK.sub(r"\2", LINK.sub(r"\2", visible))
        return {"links": links, "inline code": Counter(value for _, value in code),
                "numbers": Counter(NUMBER.findall(prose))}

    lines = section.prose.splitlines()
    try:
        table = tables(lines, inline)
    except ValueError as error:
        raise ValueError(f"{source} table: {error}") from error
    return {"commands and examples": section.examples, "lists": lists(lines),
            "table": table, **inline(section.prose)}


def paired_sections():
    """Return checked (English, Chinese) sections by stem in document order."""
    pages, pairs = discover()
    destinations = {path: anchors(items) for path, items in pages.items()}
    checked = {}
    for path, items in pages.items():
        checked[path] = [facts(section, path, pairs, destinations) for section in items]
        if path in pairs and not any(("", "language switch") in row["links"] for row in checked[path]):
            raise ValueError(f"{path} must switch to {pairs[path]}")

    inventory = {}
    for en, zh in pairs.items():
        if en.endswith(".zh-CN.md"):
            continue
        stem = en.removesuffix(".md")
        error = f"Mismatch in {stem}"
        if [s.level for s in pages[en]] != [s.level for s in pages[zh]]:
            raise ValueError(f"{error} heading levels ({en}, {zh})")
        if stem == "CHANGELOG":
            releases = [[s.heading for s in pages[path] if re.search(r"\d{4}-\d{2}-\d{2}|/releases/tag/", s.heading)]
                        for path in (en, zh)]
            if releases[0] != releases[1]:
                raise ValueError(f"{error} release headings ({en}, {zh})")
        for index, (left, right) in enumerate(zip(checked[en], checked[zh])):
            left["table"], right["table"] = (table_order(left["table"], right["table"]),
                                             table_order(right["table"], left["table"]))
            for key in left:
                if left[key] != right[key]:
                    a, b = left[key], right[key]
                    if isinstance(a, Counter):
                        a, b = a - b, b - a
                    raise ValueError(f"{error} section {index} {key}\n"
                                     f"{en}: {str(a)[:500]}\n{zh}: {str(b)[:500]}")
        inventory[stem] = list(zip(pages[en], pages[zh]))
    return inventory
