"""Propose a bilingual changelog merge from supplied Git blobs, without writing.

Run from a trusted checkout. Only its own documentation rules and registered
link targets are used. The caller supplies the complete merge-base set and
decides whether the proposed entries have the same meaning in both languages.
"""

import difflib
import json
import re

import doc_pairs
import doc_reviews


PAGES = {"CHANGELOG.md": "Unreleased", "CHANGELOG.zh-CN.md": "尚未发布"}
REVIEW = "CHANGELOG.i18n.json"


def read_pair(files, pairs):
    pages = {}
    for name in PAGES:
        text = files[name][1].decode("utf-8").replace("\r\n", "\n")
        if "\r" in text:
            raise ValueError(f"{name} has a bare CR, expected LF or CRLF")
        pages[name] = list(doc_pairs.parse_sections(name, text))
    sections = doc_pairs.check_pairs(pages, pairs)["CHANGELOG"]
    pending = []
    for name, title in PAGES.items():
        matches = [i for i, part in enumerate(pages[name]) if part.heading == title]
        if len(matches) != 1 or pages[name][matches[0]].level != 2:
            raise ValueError(f"{name} needs exactly one ## {title}")
        pending.append(matches[0])
    if pending[0] != pending[1]:
        raise ValueError("pending headings do not line up")
    reviews = doc_reviews.records(sections)
    return pages, pending[0], reviews


def validate(label, files, pairs):
    try:
        if not isinstance(files, dict) or files.keys() != {*PAGES, REVIEW}:
            raise ValueError("expected exactly the two changelogs and their review file")
        for name, entry in files.items():
            if (not isinstance(entry, tuple) or len(entry) != 2 or entry[0] not in ("100644", "100755")
                    or not isinstance(entry[1], bytes)):
                raise ValueError(f"{name} must be a regular Git file with a byte payload")
        pages, index, reviews = read_pair(files, pairs)
        doc_reviews.verify_text(files[REVIEW][1].decode("utf-8"), reviews)
        return pages, index, reviews[index]
    except (ValueError, RecursionError, OSError) as exc:
        raise ValueError(f"{label}: {exc}") from exc


def update_review(original, before, after):
    # Preserve even the spelling and spacing of unrelated JSON. The record
    # was already verified, so only these two unambiguous values can change.
    for language in doc_reviews.LANGUAGES:
        old = json.dumps(before[language]).encode()
        if original.count(old) != 1:
            raise ValueError(f"{REVIEW} has no unique literal {language} pending digest")
        original = original.replace(old, json.dumps(after[language]).encode())
    return original


def inserted(name, base, side):
    marker = rb"^ {0,3}##[ \t]+" + PAGES[name].encode() + rb"[ \t]*(\r?\n)(?:\1)?"
    matches = list(re.finditer(marker, base, re.M))
    if len(matches) != 1:
        raise ValueError(f"{name} has an ambiguous pending heading")
    start = matches[0].end()
    amount = len(side) - len(base)
    if amount <= 0 or side[:start] != base[:start] or side[start + amount:] != base[start:]:
        raise ValueError(f"{name} must only prepend bullets to the pending section")
    return start, side[start:start + amount], matches[0][1]


def bullets(name, addition, newline):
    if not addition.endswith(newline):
        raise ValueError(f"{name} incomplete final bullet")
    items = []
    blank = True
    for line in addition.removesuffix(newline).split(newline):
        if not line and not blank:
            blank = True
            continue
        text = line.decode("utf-8")
        prefix, body = text[:2], text[2:]
        if (not body or body[0].isspace() or any(ord(c) < 32 for c in text) or text.splitlines() != [text]
                or doc_pairs.ITEM.match(body) or doc_pairs.HEADING.match(body) or doc_pairs.FENCE.match(body)
                or re.fullmatch(r"(?:#{1,6}|\+|[0-9]{1,9}[.)]) *", body)
                or body.startswith(">") or re.match(r"<(?![0-9 ])", body)
                or "<!--" in body or re.fullmatch(r"[-=*_ ]+", body)):
            raise ValueError(f"{name} expected a complete top-level bullet or wrapped prose")
        if prefix == "- ":
            items.append(text)
        elif prefix == "  " and not blank:
            items[-1] += "\n" + text
        else:
            raise ValueError(f"{name} expected a top-level '- ' bullet or two-space continuation")
        blank = False
    if any(doc_pairs.DEFINITION.search(item[2:]) for item in items):
        raise ValueError(f"{name} expected a visible bullet, found a reference definition")
    return items


def propose(merge_bases, accumulated, member):
    """Return (proposed snapshot, bilingual diff), or raise ValueError.

    Each input and output snapshot maps the three exact paths to (Git mode,
    bytes) pairs, e.g. ("100644", data). Pass the result as accumulated for
    the next step. No checkout, Git command or review refresh is performed.
    """
    try:
        base, = merge_bases
    except (TypeError, ValueError):
        raise ValueError("expected exactly one merge base") from None
    pairs = {}
    for en in json.loads(doc_pairs.INVENTORY.read_text(encoding="utf-8"))["required"]:
        zh = en.removesuffix(".md") + ".zh-CN.md"
        pairs[en], pairs[zh] = zh, en

    # Do not allow synthesis of a new digest to bless any unreviewed input.
    pages, index, old = validate("base", base, pairs)
    left = validate("accumulated", accumulated, pairs)
    right = validate("member", member, pairs)
    result = dict(base)
    seen = {}
    for name, parts in pages.items():
        # Applying the same grammar to the suffix avoids overlooking indented
        # items or turning an existing paragraph into a new continuation.
        body = parts[index].body.strip("\n")
        existing = bullets(name, (body + "\n").encode(), b"\n") if body else []
        seen[name] = {" ".join(item.split()) for item in existing}
        if len(seen[name]) != len(existing):
            raise ValueError(f"base: duplicate bullet in {name}")
    for label, files, (parsed, _, review) in (("accumulated", accumulated, left), ("member", member, right)):
        if any(files[name][0] != base[name][0] for name in base):
            raise ValueError(f"{label}: changed file mode")
        if update_review(base[REVIEW][1], old, review) != files[REVIEW][1]:
            raise ValueError(f"{label}: {REVIEW} changed outside the two pending digests")
        destinations = {name: doc_pairs.anchors(items) for name, items in parsed.items()}
        facts = []
        for name in PAGES:
            try:
                start, addition, newline = inserted(name, base[name][1], files[name][1])
                items = bullets(name, addition, newline)
                # The byte match must be at the start of the parsed pending body.
                suffix = pages[name][index].body.removeprefix("\n")
                expected = addition.decode("utf-8").replace("\r\n", "\n") + suffix
                if parsed[name][index].body.removeprefix("\n") != expected:
                    raise ValueError(f"{name} insertion outside the visible pending section")
            except ValueError as error:
                raise ValueError(f"{label}: {error}") from error
            rows = []
            for item in items:
                key = " ".join(item.split())
                if key in seen[name]:
                    raise ValueError(f"{label}: duplicate bullet in {name}")
                seen[name].add(key)
                part = doc_pairs.Section(0, "", item, item, [])
                rows.append(doc_pairs.facts(part, name, pairs, destinations))
            facts.append(rows)
            mode, current = result[name]
            result[name] = mode, current[:start] + addition + current[start:]
        if facts[0] != facts[1]:
            raise ValueError(f"{label}: mismatched bilingual bullets")

    _, pending, reviews = read_pair(result, pairs)
    record = update_review(base[REVIEW][1], old, reviews[pending])
    doc_reviews.verify_text(record.decode("utf-8"), reviews)
    result[REVIEW] = base[REVIEW][0], record
    diff = []
    for name in PAGES:
        diff.extend(difflib.unified_diff(base[name][1].decode().splitlines(),
                                         result[name][1].decode().splitlines(),
                                         fromfile="a/" + name, tofile="b/" + name, lineterm=""))
    return result, "\n".join(diff) + "\n"
