"""Compare reviewed changelog snapshots from a trusted checkout.

Only new releases can account for entries leaving the pending section. Inline
code shared by the two translations can distinguish otherwise similar entries,
but many entries have no unique code. Surface uncertain rewrites for review.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from itertools import groupby
import json
import re

import doc_pairs
import doc_reviews


PAGES = {"CHANGELOG.md": "Unreleased", "CHANGELOG.zh-CN.md": "尚未发布"}
REVIEW = "CHANGELOG.i18n.json"
RELEASE = re.compile(r"\[(v\d+\.\d+\.\d+)\]\(https://github\.com/Constantine3/rjaq/releases/tag/\1\)"
                     r" · \d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class Entry:
    text: str = field(compare=False)
    words: tuple[str, ...]
    code: tuple[str, ...]

    def correction(self, other):
        # Check each sentence. A long shared prefix can hide a dropped caveat.
        def sentences(words):
            groups = groupby(words, lambda word: word in ".!?。！？")
            return [tuple(group) for end, group in groups if not end]

        if self.code != other.code or similarity(self.words, other.words) < 0.85:
            return False
        left, right = sentences(self.words), sentences(other.words)
        return len(left) == len(right) and all(similarity(a, b) >= 0.5 for a, b in zip(left, right))


def similarity(left, right):
    return SequenceMatcher(None, left, right, autojunk=False).ratio()


def entries(section):
    """Keep wrapped lines and nested items with their top-level bullet."""
    # Preserve literal comment openers inside inline code.
    body = re.sub(doc_pairs.CODE.pattern + f"|(?s:{doc_pairs.COMMENT.pattern})",
                  lambda m: m[0] if m[1] else "", section.prose.partition("\n")[2])
    lines = doc_pairs.DEFINITION.sub("", body).splitlines()
    items = []
    # A top-level marker can start in any of the first four columns. Its
    # content column sets the boundary for nested items until the next peer.
    content = 0
    blank = False
    for line in lines:
        if not line.strip():
            blank = True
            continue
        item = doc_pairs.ITEM.match(line)
        if item and (not content or len(item[1]) < content):
            items.append([line])
            content = len(item[0].expandtabs(4))
        elif content and (not blank or line.expandtabs(4).startswith(" " * content)):
            items[-1].append(line)
        else:
            content = 0
        blank = False
    for item in items:
        text = "\n".join(item)
        prose = text[doc_pairs.ITEM.match(text).end():]
        code = tuple(value for _, value in doc_pairs.CODE.findall(prose))
        # Allow reflow even between Chinese characters. Keep inline code exact.
        words = re.findall(r"[A-Za-z0-9_]+|\S", doc_pairs.CODE.sub("\ufffc", prose))
        yield Entry(text, tuple(words), code)


def snapshot(label, files, pairs):
    try:
        for path in (*PAGES, REVIEW):
            if not isinstance(files, Mapping) or not isinstance(files.get(path), bytes):
                raise ValueError(f"expected bytes for {path}")
        pages = {}
        for path in PAGES:
            text = files[path].decode().replace("\r\n", "\n")
            if "\r" in text:
                raise ValueError(f"{path} has a bare CR")
            pages[path] = list(doc_pairs.parse_sections(path, text))
        sections = doc_pairs.check_pairs(pages, pairs)["CHANGELOG"]
        doc_reviews.verify_text(files[REVIEW].decode(), doc_reviews.records(sections))
        return group_entries(sections)
    except (ValueError, OSError, RecursionError) as error:
        raise ValueError(f"{label}: {error}") from error


def group_entries(sections):
    # Key releases by tag, so editing an old date cannot promote old text.
    groups = {}
    key = None
    for en, zh in sections:
        if en.level <= 2:
            key = None
        if en.heading == PAGES["CHANGELOG.md"] or zh.heading == PAGES["CHANGELOG.zh-CN.md"]:
            if en.level != 2 or (en.heading, zh.heading) != tuple(PAGES.values()):
                raise ValueError("expected paired pending headings at level two")
            key = "pending"
        elif en.level == 2 and (match := RELEASE.fullmatch(en.heading)):
            key = match[1]
        if key:
            if en.level == 2:
                if key in groups:
                    raise ValueError(f"duplicate section {key}")
                groups[key] = []
            groups[key].extend(zip(entries(en), entries(zh), strict=True))
    if "pending" not in groups:
        raise ValueError("missing pending section")
    return groups


def compare(base, candidate):
    """Take two repo-relative path -> bytes mappings. Return JSON-ready findings.

    Require the two changelog pages and their original review file. Raise
    ValueError for invalid inputs. Do not load rules or programs from either
    mapping. Loss describes missing identifiers and wording. Reviewers
    decide whether a change was intentional.
    """
    pairs = {}
    for en in json.loads(doc_pairs.INVENTORY.read_text(encoding="utf-8"))["required"]:
        zh = en.removesuffix(".md") + ".zh-CN.md"
        pairs[en], pairs[zh] = zh, en
    before = snapshot("base", base, pairs)
    after = snapshot("candidate", candidate, pairs)
    eligible = after["pending"].copy()
    for tag, rows in after.items():
        if tag not in before:
            eligible.extend(rows)
    return compare_entries(before["pending"], eligible)


def compare_entries(pending, eligible):
    # Reserve complete bilingual matches first. A single occurrence must not
    # discharge two entries, even when their inline code is identical.
    remaining = Counter(eligible)
    missing = []
    for index, pair in enumerate(pending, 1):
        if remaining[pair]:
            remaining[pair] -= 1
        else:
            missing.append((index, pair))

    available = list(remaining.elements())
    counts = Counter(code for en, zh in pending for code in set(en.code + zh.code))
    possible = []
    for index, pair in missing:
        common = set(pair[0].code).intersection(pair[1].code)
        markers = {code for code in common if counts[code] == 1}
        matches = [row for row in available if any(old == new or markers.intersection(new.code)
                                                   for old, new in zip(pair, row))]
        possible.append((index, pair, markers, matches))

    # Splitting or combining entries can leave several plausible translations.
    # Never accept a correction on the strength of a reused candidate.
    uses = Counter(row for _, _, _, matches in possible for row in matches)
    findings = []
    for index, pair, markers, matches in possible:
        for i, (path, language) in enumerate(zip(PAGES, doc_reviews.LANGUAGES)):
            old = pair[i]
            if len(matches) == 1 and uses[matches[0]] == 1:
                new = matches[0][i]
                if old == new:
                    continue
                # Accept local corrections only with a unique bilingual match,
                # all identifiers intact and substantial surrounding context.
                if markers and old.correction(new):
                    continue
            kind = "review"
            if not markers:
                reason = "changed entry without unique shared inline code"
            elif matches:
                reason = "partial or ambiguous match for the complete entry"
            elif any(similarity(old.words, row[i].words) >= 0.5 for row in available):
                reason = "possible rewrite with changed identifiers"
            else:
                kind = "loss"
                reason = "distinctive inline code and wording absent from pending and new releases"
            findings.append(dict(kind=kind, path=path, reason=reason, index=index, language=language,
                                 section=PAGES[path], entry=old.text, markers=sorted(markers)))
    return sorted(findings, key=lambda row: (row["path"], row["index"]))
