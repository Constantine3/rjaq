"""Verify the historical report's section map and both languages' routes to it offline.

The a40c9444 snapshot has 67 headings and 90 references to 86 files.
The map also covers later additions. Each heading slug records its level
and ordered links. Incoming routes use the English source key for both
languages, after resolving each actual URL. Keep repeated and shared links.
"""

import json
from pathlib import Path
import re
from urllib.parse import quote, urlsplit

from benchmark_history import DIRECTORY, LIVE, load_inventory
import doc_pairs as docs


MAP = Path("scripts/benchmark-sections.json")
REPORT = "docs/ai-benchmarks.md"
TEMPLATE = ".github/PULL_REQUEST_TEMPLATE.md"
FORM = ".github/ISSUE_TEMPLATE/performance.yml"
TRANSLATION = "docs/ai-benchmarks.zh-CN.md"
TOPICS = "docs/benchmark-history/"
SURVEY = docs.REPOSITORY_BLOB + "main/" + REPORT + "#choosing-comparison-tools"


def unique(pairs):
    entries = {}
    for key, value in pairs:
        if key in entries:
            raise ValueError(f"{MAP}: duplicate entry {key}")
        entries[key] = value
    return entries


def expect(where, expected, actual):
    if isinstance(expected, list) and isinstance(actual, list):
        for i in range(max(len(expected), len(actual))):
            if expected[i:i+1] != actual[i:i+1]:
                raise ValueError(f"{where} entry {i+1}: expected {expected[i:i+1]!r}, found {actual[i:i+1]!r}")
    if expected != actual:
        raise ValueError(f"{where}: expected {expected!r}, found {actual!r}")


def check_locales(mapping):
    # doc_pairs has the independently reviewed targets at each revision.
    # In particular v0.6.0 (c92bbd5a) and v0.11.0 (a8b30b4f) had no Chinese
    # report. The guide at v0.14.0 (da4a9800) had both languages.
    archives = {}
    for ref, targets in docs.ARCHIVED_BLOBS.items():
        pages = sorted(t for t in targets if t.partition("#")[0].endswith(".md"))
        if pages:
            archives[ref] = [next((p for p in pages if (".zh-CN.md" in p) == zh), None)
                             for zh in (False, True)]
    expect(f"{MAP} historical locales", archives, mapping)


def check_editor(localized):
    # These URLs are visible while drafting a PR and absent from rendered Markdown.
    comments = docs.COMMENT.findall(Path(TEMPLATE).read_text(encoding="utf-8"))
    urls = [url for text in comments for url in re.findall(r"https://[^\s<>]+", text)
            if "ai-benchmarks" in url]
    expect(f"{TEMPLATE} editor", [SURVEY], urls)

    # Only the comparisons field's literal description is displayed above the input.
    form = Path(FORM).read_text(encoding="utf-8")
    field = form.partition("\n  - type: textarea\n    id: comparisons\n    attributes:\n")[2]
    field = field.partition("\n  - type:")[0]
    description = field.partition("\n      description: |\n")[2]
    text = re.split(r"(?m)^ {0,7}\S", description, maxsplit=1)[0]
    # A complete fenced example cannot stand in for a rendered link.
    text = re.sub(r"(?ms)^ {8,11}(`{3,}|~{3,}).*?(?:^ {8,11}\1[ \t]*$|\Z)", "", text)
    links = [(label.endswith(" in Simplified Chinese"), url)
             for kind, label, url in docs.link_targets(docs.visible_text(text))
             if not kind and re.search(r"\w", label)]
    # The English form links to the translated heading using an encoded fragment.
    expect(f"{FORM} comparisons", [(False, SURVEY), (True, quote(localized, safe=":/#"))], links)


def targets(source, section, pairs, destinations, history):
    """Normalize checked localized fragments to the corresponding English heading."""
    for kind, label, target in docs.link_targets(docs.visible_text(section.prose)):
        if kind not in ("", "a") or (not kind and not label.strip()):
            continue
        value = docs.resolve(source, target, label, pairs, destinations)
        if isinstance(value, str):
            if value.startswith(docs.REPOSITORY_BLOB) and (
                    source in history or REPORT in value or source.removesuffix(".md").removesuffix(".zh-CN")
                    in ("docs/guide", "docs/roadmap")):
                if kind:
                    raise ValueError(f"{source}: expected a visible Markdown link for {target}")
                yield "@" + value.removeprefix(docs.REPOSITORY_BLOB)
            continue
        path, query, index = value
        if path in history or (Path(path).is_relative_to(DIRECTORY) and path not in LIVE):
            if kind or query or path not in history and urlsplit(target).fragment:
                raise ValueError(f"{source}: invalid benchmark target {target}")
            if source.startswith(".github/") and not target.startswith(docs.REPOSITORY_BLOB + "main/"):
                raise ValueError(f"{source}: expected an absolute main URL for {target}")
            if path in history:
                # doc_pairs.resolve checks the *actual* path and fragment before
                # returning the English page and a locale-independent position.
                slugs = list(destinations[path])
                if index and not 1 <= index <= len(slugs):
                    raise ValueError(f"{source}: inconsistent heading at {target}")
                slug = slugs[index - 1] if index else ""
                yield "#" + slug if path == REPORT else path + ("#" + slug if slug else "")
            else:
                yield path


def layout(mapping, pairs):
    """Each section has one owner. The overview retains every original bookmark."""
    topics = mapping.get("topics")
    expected = mapping.get("sections")
    if not isinstance(expected, dict) or not isinstance(topics, dict) or REPORT not in topics:
        raise ValueError(f"{MAP}: missing topics or sections")
    if "choosing-comparison-tools" not in expected:
        raise ValueError(f"{MAP}: missing comparison survey")
    for slug, row in expected.items():
        if (not isinstance(row, list) or not row or type(row[0]) is not int or not 1 <= row[0] <= 6
                or not all(isinstance(value, str) for value in row[1:])):
            raise ValueError(f"{MAP}: invalid section {slug}")
    owners, translated = {}, {}
    for page, rows in topics.items():
        if (page not in pairs or page.endswith(".zh-CN.md") or page != REPORT and not page.startswith(TOPICS)
                or not isinstance(rows, dict) or not rows):
            raise ValueError(f"{MAP}: missing or invalid topic pair {page}")
        for slug, localized in rows.items():
            if slug in owners or not isinstance(localized, str) or not localized:
                raise ValueError(f"{MAP}: invalid or duplicate destination for {slug}")
            owners[slug], translated[slug] = page, localized
    expect(f"{MAP} topics", sorted(expected), sorted(owners))
    expect(f"{MAP} registered topics", sorted(page for page in pairs if page.startswith(TOPICS)),
           sorted(p for page in topics if page != REPORT for p in (page, pairs[page])))
    return owners, translated


def check_sections(inventory=None):
    """Use the checked-in map, never the current checkout as the expected inventory."""
    if inventory is None:
        inventory = load_inventory()
    mapping = json.loads(MAP.read_text(encoding="utf-8"), object_pairs_hook=unique)
    keys = {"report", "archives", "unlinked", "sections", "incoming", "topics"}
    if not isinstance(mapping, dict) or set(mapping) != keys:
        raise ValueError(f"{MAP}: expected a section map")
    expect(f"{MAP} report", {"en": REPORT, "zh-CN": TRANSLATION}, mapping.get("report"))
    check_locales(mapping.get("archives"))
    pages, pairs = docs.discover(False)
    destinations = {name: docs.anchors(items) for name, items in pages.items()}
    owners, translated = layout(mapping, pairs)
    topics, expected = mapping["topics"], mapping["sections"]
    history = set(topics) | {pairs[name] for name in topics}

    def links(page, section):
        return list(targets(page, section, pairs, destinations, history))

    linked = []
    for en in topics:
        overview = en == REPORT
        slugs = [s for s in expected if overview or owners[s] == en]
        for page in (en, pairs[en]):
            items = pages[page]
            start = 1 if overview else 2
            aliases = [s if page == en else translated[s] for s in slugs]
            expect(f"{page} headings", aliases, list(destinations[page])[start - 1:])
            expect(f"{page} heading count", len(aliases) + start, len(items))
            expect(f"{page} preamble", [], links(page, items[0]))
            if not overview:
                if "<!-- release-benchmark:" in Path(page).read_text(encoding="utf-8"):
                    raise ValueError(f"{page}: the release marker belongs only in {REPORT}")
                expect(f"{page} title", [1, "#"], [items[1].level, *links(page, items[1])])
            for index, (slug, alias) in enumerate(zip(slugs, aliases), start):
                where = f"{page}#{alias}"
                expect(where, index, destinations[page][alias])
                row, owner = expected[slug], owners[slug]
                if owner != en:
                    # A moved heading must take readers to this exact topic section.
                    row = [row[0], owner + "#" + slug]
                elif overview and index == 1:
                    row = [*row, *(name for name in topics if name != REPORT)]
                actual = links(page, items[index])
                expect(where, row, [items[index].level, *actual])
                if not overview:
                    # A translated heading or a URL alone is not a translated section.
                    body = docs.visible_text(items[index].prose.partition("\n")[2])
                    prose = docs.LINK.sub(r"\2", body)
                    if not re.search(r"[A-Za-z]" if page == en else r"[\u4e00-\u9fff]", prose):
                        raise ValueError(f"{where}: missing localized section text")
                if page == en:
                    linked.extend(link for link in actual if link.startswith(f"{DIRECTORY}/"))
    expect(f"{MAP} unlinked files", mapping.get("unlinked"), sorted(inventory.keys() - set(linked)))
    if extra := set(linked) - inventory.keys():
        raise ValueError(f"{REPORT}: unregistered data {sorted(extra)}")

    incoming = mapping.get("incoming")
    if not isinstance(incoming, dict):
        raise ValueError(f"{MAP}: missing incoming links")
    for source in incoming:
        if source not in pairs or source.endswith(".zh-CN.md") or source in history:
            raise ValueError(f"{MAP}: missing source pair for {source}")
    for source, items in pages.items():
        if source in history:
            continue
        en = pairs[source] if source.endswith(".zh-CN.md") else source
        routes = [link for item in items for link in links(source, item)]
        # A verified homepage highlight links via the localized comparison page,
        # which always retains the three routes into the historical report.
        if en == "README.md" and not routes and (DIRECTORY / "stable.json").is_file():
            page = "docs/stable-comparison" + source.removeprefix("README")
            if any(not kind and label.strip() and target == page for item in items
                   for kind, label, target in docs.link_targets(docs.visible_text(item.prose))):
                continue
        expect(source, incoming.get(en, []), routes)
    check_editor(docs.REPOSITORY_BLOB + "main/" + TRANSLATION + "#" + translated["choosing-comparison-tools"])
    return len(expected), len(linked), len(set(linked))
