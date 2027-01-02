"""Propose a read-only merge of two prepend-only changes to CHANGELOG.md."""

import difflib
import re

import doc_pairs

PAGE = "CHANGELOG.md"


def validate(label, files):
    try:
        if not isinstance(files, dict) or set(files) != {PAGE}:
            raise ValueError(f"expected only {PAGE}")
        entry = files[PAGE]
        if (not isinstance(entry, tuple) or len(entry) != 2 or entry[0] not in ("100644", "100755")
                or not isinstance(entry[1], bytes)):
            raise ValueError(f"{PAGE} must be a regular Git file with a byte payload")
        text = entry[1].decode().replace("\r\n", "\n")
        if "\r" in text:
            raise ValueError(f"{PAGE} has a bare CR")
        parts = list(doc_pairs.parse_sections(PAGE, text))
        headings = [part for part in parts if part.heading == "Unreleased"]
        if len(headings) != 1 or headings[0].level != 2:
            raise ValueError("expected exactly one ## Unreleased")
        return headings[0]
    except (ValueError, RecursionError, OSError) as exc:
        raise ValueError(f"{label}: {exc}") from exc


def inserted(name, base, side):
    marker = rb"^ {0,3}##[ \t]+Unreleased[ \t]*(\r?\n)(?:\1)?"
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
    """Return the proposed Git snapshot and unified diff for human review."""
    try:
        base, = merge_bases
    except (TypeError, ValueError):
        raise ValueError("expected exactly one merge base") from None
    section = validate("base", base)
    mode, original = base[PAGE]
    body = section.body.strip("\n")
    existing = bullets(PAGE, (body + "\n").encode(), b"\n") if body else []
    seen = {" ".join(item.split()) for item in existing}
    if len(seen) != len(existing):
        raise ValueError(f"base: duplicate bullet in {PAGE}")

    combined = original
    for label, changes in (("accumulated", accumulated), ("member", member)):
        updated = validate(label, changes)
        if changes[PAGE][0] != mode:
            raise ValueError(f"{label}: changed file mode")
        try:
            start, addition, newline = inserted(PAGE, original, changes[PAGE][1])
            items = bullets(PAGE, addition, newline)
            suffix = section.body.removeprefix("\n")
            expected = addition.decode().replace("\r\n", "\n") + suffix
            if updated.body.removeprefix("\n") != expected:
                raise ValueError("insertion outside the visible pending section")
            for item in items:
                key = " ".join(item.split())
                if key in seen:
                    raise ValueError(f"duplicate bullet in {PAGE}")
                seen.add(key)
                for _, link, target in doc_pairs.link_targets(doc_pairs.visible_text(item)):
                    doc_pairs.resolve(PAGE, target, link, {}, {PAGE: {}})
        except ValueError as error:
            raise ValueError(f"{label}: {error}") from error
        combined = combined[:start] + addition + combined[start:]

    result = {PAGE: (mode, combined)}
    validate("proposal", result)
    diff = difflib.unified_diff(original.decode().splitlines(), combined.decode().splitlines(),
                                fromfile="a/" + PAGE, tofile="b/" + PAGE, lineterm="")
    return result, "\n".join(diff) + "\n"
