"""Check that pending entries survive a merge or move into a new release.

Reserve complete matches first. Surface uncertain rewrites for review.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from itertools import groupby
import re

import doc_pairs


PAGE = "CHANGELOG.md"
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


def snapshot(label, files):
    try:
        if not isinstance(files, Mapping) or not isinstance(files.get(PAGE), bytes):
            raise ValueError(f"expected bytes for {PAGE}")
        text = files[PAGE].decode().replace("\r\n", "\n")
        if "\r" in text:
            raise ValueError(f"{PAGE} has a bare CR")
        groups = {}
        key = None
        for part in doc_pairs.parse_sections(PAGE, text):
            if part.level <= 2:
                key = None
            if part.heading == "Unreleased":
                if part.level != 2:
                    raise ValueError("expected pending heading at level two")
                key = "pending"
            elif part.level == 2 and (match := RELEASE.fullmatch(part.heading)):
                key = match[1]
            if key:
                if part.level == 2:
                    if key in groups:
                        raise ValueError(f"duplicate section {key}")
                    groups[key] = []
                groups[key].extend(entries(part))
        if "pending" not in groups:
            raise ValueError("missing pending section")
        return groups
    except (ValueError, OSError, RecursionError) as error:
        raise ValueError(f"{label}: {error}") from error


def compare(base, candidate):
    """Compare English entries, even when the earlier tree also had translations."""
    before = snapshot("base", base)
    after = snapshot("candidate", candidate)
    eligible = after["pending"].copy()
    for tag, rows in after.items():
        if tag not in before:
            eligible.extend(rows)
    return compare_entries(before["pending"], eligible)


def compare_entries(pending, eligible):
    remaining = Counter(eligible)
    missing = []
    for index, old in enumerate(pending, 1):
        if remaining[old]:
            remaining[old] -= 1
        else:
            missing.append((index, old))

    available = list(remaining.elements())
    counts = Counter(code for old in pending for code in set(old.code))
    possible = []
    for index, old in missing:
        markers = {code for code in old.code if counts[code] == 1}
        matches = [new for new in available if markers.intersection(new.code)]
        possible.append((index, old, markers, matches))

    # A correction is safe only if the match is unique in both directions.
    uses = Counter(row for _, _, _, matches in possible for row in matches)
    findings = []
    for index, old, markers, matches in possible:
        if len(matches) == 1 and uses[matches[0]] == 1 and old.correction(matches[0]):
            continue
        kind = "review"
        if not markers:
            reason = "changed entry without unique inline code"
        elif matches:
            reason = "partial or ambiguous match for the complete entry"
        elif any(similarity(old.words, row.words) >= 0.5 for row in available):
            reason = "possible rewrite with changed identifiers"
        else:
            kind = "loss"
            reason = "distinctive inline code and wording absent from pending and new releases"
        findings.append(dict(kind=kind, path=PAGE, reason=reason, index=index, language="en",
                             section="Unreleased", entry=old.text, markers=sorted(markers)))
    return findings
