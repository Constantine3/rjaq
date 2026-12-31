"""Offline checks for the Markdown conventions used by rjaq's reader pages."""

from collections import Counter
from dataclasses import dataclass
from html import unescape
import json
import os
from pathlib import Path
import posixpath
import re
from urllib.parse import unquote, urlsplit


INVENTORY = Path(__file__).with_name("doc-pages.json")
# #334 permits only these original migrations. Finishing one frees no slot.
MIGRATIONS = {
    ".github/PULL_REQUEST_TEMPLATE.md": 382, "AGENTS.md": 381,
    "CODE_OF_CONDUCT.md": 382, "SECURITY.md": 382, "THIRD_PARTY_NOTICES.md": 383,
    "docs/ai-benchmarks.md": 342, "docs/compatibility.md": 379, "tests/upstream/README.md": 380,
}
REPOSITORY_BLOB = "https://github.com/Constantine3/rjaq/blob/"
# Checked against the named Git trees. An archived path or fragment
# cannot be inferred from the current checkout or today's translations.
ARCHIVED_BLOBS = {
    "v0.6.0": {"docs/ai-benchmarks.md#scale-with-the-number-of-groups"},
    "v0.11.0": {"docs/ai-benchmarks.md"},
    "v0.14.0": {"docs/guide.md", "docs/guide.zh-CN.md", "tests/stream_scale.py"},
    "0104ee9fde1be845faf15ed573096ef7bbee6e6e": {
        "docs/benchmarks/stable-tools.json", "docs/benchmarks/stable.json", "docs/benchmarks/stable.jsonl",
    },
    "8f7ceb33b1aa5f75acb272698345c6515fd3e58c": {
        "docs/benchmarks/stable-tools.json", "docs/benchmarks/stable.json", "docs/benchmarks/stable.jsonl",
    },
    "fe8a7f1ac78094b51746dab42eb0339182937285": {
        "docs/benchmarks/stable-tools.json", "docs/benchmarks/stable.json", "docs/benchmarks/stable.jsonl",
    },
    "5eeb86c5cc68dd8dec1fc61529e10beef377a62a": {"docs/benchmarks/v0.14.0.jsonl"},
    "a2b17535d960bd75c0a0a2071c7fb536d6c69963": {"docs/roadmap.md", "docs/roadmap.zh-CN.md"},
    "9c9ff4b46cd394f0e1d44a1a1ecef300493cb99b": {
        "scripts/bench-queries.py#L37-L65", "scripts/bench-queries.py#L67-L108",
        "src/aggregate.rt#L464-L488", "src/aggregate.rt#L507-L531",
        "src/planner.rt#L30-L84", "src/planner.rt#L90-L112",
        "src/planner/mode.rt", "src/planner/tests/reference.rt", "src/planner/view.rt",
    },
}
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
TITLE = r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\((?:\\.|[^()\\])*\))"""
# Pairs of backslashes render literally. A final unpaired one escapes the bracket.
LINK = re.compile(r'(?<!\\)(?:\\\\)*(!?)\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\(\s*'
                  rf'(<[^>\n]+>|(?:[^()\s]|\([^()\s]*\))+)(?:\s+{TITLE})?\s*\)')
# A reference link and a reference image both get their target here. Check
# definitions even if unused, without counting their hidden text as prose.
DEFINITION = re.compile(r"^ {0,3}\[(?:\\.|[^\[\]\\\n])+\]:[ \t]*(?:\n[ \t]*)?"
                        rf"(<[^<>\n]*>|[^\s<>]+)(?:(?:[ \t]+|\n[ \t]*){TITLE})?[ \t]*$", re.M)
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
    yield from parse_sections(path, Path(path).read_text(encoding="utf-8"))


def parse_sections(path, text):
    """Keep the original headings and bodies for review, including section zero."""
    level, heading, fence = 0, "", ""
    comment = False
    list_indent = 0
    body, prose, examples = [], [], []
    for line in text.splitlines(keepends=True):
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
        for name in ANCHOR.findall(visible_text(section.prose)):
            result[name] = index
    return result


def documentation_files(suffix):
    """Use the same repository boundary for pages and review records."""
    for root, directories, files in os.walk("."):
        if root == ".":
            # Git metadata and local build/test output are not documentation.
            directories[:] = [d for d in directories if d not in {".git", "out", ".rattle"}]
        for name in files:
            if name.endswith(suffix):
                yield (Path(root) / name).as_posix()


def discover(report_pending):
    # #334: move an English path from pending to required with its translation.
    # A completed pair stays required even if both files and all links vanish.
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    required, pending = inventory["required"], inventory["pending"]
    if len(set(required)) != len(required) or set(required) & pending.keys():
        raise ValueError(f"Invalid or overlapping documentation entries in {INVENTORY.name}")
    if report_pending:
        print(f"Pending translations: {len(pending)}")
        for page, issue in pending.items():
            print(f"  {page} (#{issue})")
    paths = set(documentation_files(".md"))
    pairs = {}
    for en in [*required, *pending]:
        if not en.endswith(".md") or en.endswith(".zh-CN.md"):
            raise ValueError(f"Expected an English Markdown path in {INVENTORY.name}: {en}")
        zh = en.removesuffix(".md") + ".zh-CN.md"
        if en in pending:
            if type(pending[en]) is not int or MIGRATIONS.get(en) != pending[en]:
                raise ValueError(f"Unknown pending translation: {en} (#{pending[en]})")
            if en not in paths:
                raise ValueError(f"Missing pending original {en} (#{pending[en]})")
            if zh in paths:
                raise ValueError(f"{zh} exists: move {en} from pending to required in {INVENTORY.name}")
            continue
        if en not in paths or zh not in paths:
            raise ValueError(f"Missing required documentation pair: {en} and {zh}")
        pairs[en] = zh
        pairs[zh] = en
    unknown = paths - pairs.keys() - pending.keys()
    if unknown:
        stem = min(unknown).removesuffix(".md").removesuffix(".zh-CN")
        raise ValueError(f"Unclassified pair: {stem}.md and {stem}.zh-CN.md. Register in {INVENTORY.name}")
    return {name: list(sections(name)) for name in sorted(paths)}, pairs


def switch_label(source):
    # Only the default PR template is copied into an English-only discussion.
    if source == ".github/PULL_REQUEST_TEMPLATE.md":
        return "Simplified Chinese reference"
    return "English" if source.endswith(".zh-CN.md") else "简体中文"


def resolve(source, target, label, pairs, destinations):
    """Validate a real target before normalizing its locale or fragment."""
    if (source in pairs and source in (".github/PULL_REQUEST_TEMPLATE.md", ".github/PULL_REQUEST_TEMPLATE.zh-CN.md")
            and label == switch_label(source)):
        expected = REPOSITORY_BLOB + "main/" + pairs[source]
        if target != expected:
            raise ValueError(f"{source} -> {target} must switch to {expected}")
    url = urlsplit(target)
    if target.startswith(REPOSITORY_BLOB + "main/"):
        # PR templates use absolute links. Validate every main target against
        # this checkout, including pages still awaiting their translation.
        name = posixpath.normpath(unquote(url.path.split("/", 5)[5]))
    elif url.scheme or url.netloc:
        if target.startswith(REPOSITORY_BLOB):
            revision, _, name = target.removeprefix(REPOSITORY_BLOB).partition("/")
            known = ARCHIVED_BLOBS.get(revision, set())
            if name not in known:
                raise ValueError(f"{source} -> {target} is not a checked archive target")
            if source in pairs and name.endswith(".md"):
                stem = name.removesuffix(".md").removesuffix(".zh-CN")
                en, zh = stem + ".md", stem + ".zh-CN.md"
                if en in known and zh in known:
                    expected = zh if source.endswith(".zh-CN.md") else en
                    if name != expected:
                        raise ValueError(f"{source} -> {target} must link to {expected}")
                    return REPOSITORY_BLOB + revision + "/" + en
        return target
    else:
        path = unquote(url.path)
        name = posixpath.normpath(posixpath.join(posixpath.dirname(source), path)) if path else source
    error = f"{source} -> {target}"
    if not Path(name).resolve().is_relative_to(Path.cwd()) or not Path(name).exists():
        raise ValueError(f"{error} is missing or outside the checkout")
    fragment = unquote(url.fragment)
    if name.endswith(".md"):
        if name not in destinations and name not in pairs:
            raise ValueError(f"{error} is not classified")
        if fragment:
            # An isolated pair may link to a registered page in the trusted checkout.
            if name not in destinations:
                destinations[name] = anchors(sections(name))
            if fragment not in destinations[name]:
                raise ValueError(f"{error} has a broken section link")
            fragment = destinations[name][fragment]
    if source in pairs:
        chinese = source.endswith(".zh-CN.md")
        if label == switch_label(source):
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
                name = image.with_name(base + image.suffix).as_posix()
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


def visible_text(text):
    # Never concatenate the pieces on either side into a new link or href.
    return COMMENT.sub("\ufffc", CODE.sub("\ufffc", text))


def link_targets(visible):
    # The outer link and the image have independent destinations.
    matches = [(m.start(), *m.groups()) for m in LINK.finditer(visible)]
    for offset, _, label, _ in matches.copy():
        matches.extend((offset + 1 + m.start(), *m.groups()) for m in LINK.finditer(label))
    matches.extend((m.start(), "reference", "", m[1]) for m in DEFINITION.finditer(visible))
    matches.extend((m.start(), m[1], "", m[2]) for m in HTML_LINK.finditer(visible))
    for _, kind, label, target in sorted(matches):
        yield kind, label, target.strip("<>")


def facts(section, source, pairs, destinations):
    def inline(text):
        code = CODE.findall(text)
        visible = visible_text(text)
        links = [(kind, resolve(source, target, label, pairs, destinations))
                 for kind, label, target in link_targets(visible)]
        prose = LINK.sub(r"\2", LINK.sub(r"\2", DEFINITION.sub("", visible)))
        return {"links": links, "inline code": Counter(value for _, value in code),
                "numbers": Counter(NUMBER.findall(prose))}

    lines = section.prose.splitlines()
    try:
        table = tables(lines, inline)
    except ValueError as error:
        raise ValueError(f"{source} table: {error}") from error
    return {"commands and examples": section.examples, "lists": lists(lines),
            "table": table, **inline(section.prose)}


def paired_sections(*, report_pending=False):
    """Return checked (English, Chinese) sections by stem in document order."""
    pages, pairs = discover(report_pending)
    return check_pairs(pages, pairs)


def check_pairs(pages, pairs):
    """Validate the supplied sections using the trusted map of translation targets."""
    if unpaired := pages.keys() - pairs.keys():
        raise ValueError(f"Translation required for review: {min(unpaired)}")
    destinations = {path: anchors(items) for path, items in pages.items()}
    checked = {}
    for path, items in pages.items():
        # A heading, language selector and hidden comments alone are a placeholder.
        body = "\n".join(s.prose.partition("\n")[2] if s.level else s.prose for s in items)
        body = DEFINITION.sub("", COMMENT.sub("", body))
        body = re.sub(r"<[^>]*>", "", LINK.sub(r"\2", body))
        if not re.search(r"[^\W\d_]", re.sub(r"English|简体中文|Simplified Chinese reference", "", body)):
            raise ValueError(f"{path} is an empty documentation placeholder")
        checked[path] = [facts(section, path, pairs, destinations) for section in items]
        if path in pairs and not any(("", "language switch") in row["links"] for row in checked[path]):
            raise ValueError(f"{path} must switch to {pairs[path]}")

    inventory = {}
    for en, zh in pairs.items():
        if en not in pages or en.endswith(".zh-CN.md"):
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
