"""Read-only bilingual section checks and explicit, local one-pair refreshes."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from doc_pairs import documentation_files

LANGUAGES = ("en", "zh-CN")


def digest(section):
    # doc_pairs reads UTF-8 with universal newlines. Keep the entire body,
    # including comments, code fences, images, blank lines and expected output.
    data = json.dumps([section.level, section.heading, section.body],
                      ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def records(items):
    """Use the English ancestry for identity, and hash each side independently."""
    result, stack = [], []
    occurrences = Counter()
    for english, chinese in items:
        while stack and stack[-1][0] >= english.level:
            stack.pop()
        path = [label for _, label in stack]
        if english.level:
            key = (*path, english.heading)
            occurrences[key] += 1
            path.append(f"{english.heading} [{occurrences[key]}]")
            stack.append((english.level, path[-1]))
        result.append({"path": path, "en": digest(english), "zh-CN": digest(chinese)})
    return result


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"duplicate field {key!r}")
        fields[key] = value
    return fields


def verify(path, expected):
    if not path.is_file():
        raise ValueError("missing review file")
    verify_text(path.read_text(encoding="utf-8"), expected)


def verify_text(text, expected):
    current = json.loads(text, object_pairs_hook=unique_fields)
    if not isinstance(current, list):
        raise ValueError("expected a list of section reviews")

    def location(index, row):
        return f"section {index} ({' / '.join(row['path']) or 'preamble'})"

    seen = set()
    for i, row in enumerate(current):
        if (not isinstance(row, dict) or set(row) != {"path", *LANGUAGES}
                or not isinstance(row["path"], list) or not all(isinstance(s, str) for s in row["path"])):
            raise ValueError(f"malformed record at section {i}")
        key = tuple(row["path"])
        if key in seen:
            raise ValueError(f"duplicate review at {location(i, row)}")
        seen.add(key)
        for language in LANGUAGES:
            value = row[language]
            if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
                raise ValueError(f"invalid {language} digest at {location(i, row)}")

    wanted = {tuple(row["path"]) for row in expected}
    if len(current) < len(expected):
        i, row = next((i, r) for i, r in enumerate(expected) if tuple(r["path"]) not in seen)
        raise ValueError(f"missing review for {location(i, row)}")
    if len(current) > len(expected):
        i, row = next((i, r) for i, r in enumerate(current) if tuple(r["path"]) not in wanted)
        raise ValueError(f"surplus review at {location(i, row)}")

    stale = []
    for i, (old, new) in enumerate(zip(current, expected)):
        changed = [lang for lang in LANGUAGES if old[lang] != new[lang]]
        if old["path"] != new["path"]:
            changed.append("order" if seen == wanted else "English heading path")
        if changed:
            stale.append(f"{location(i, new)} changed {', '.join(changed)}")
    if stale:
        raise ValueError("stale review\n" + "\n".join(stale))


def check_reviews(pairs, refresh=None):
    """Run only after validation of the complete document and evidence set."""
    # The checked registry defines coverage. A missing record never exempts its pair.
    names = {stem: [stem + ".md", stem + ".zh-CN.md"] for stem in pairs}
    orphaned = set(documentation_files(".i18n.json")) - {stem + ".i18n.json" for stem in names}
    if orphaned:
        raise ValueError(f"orphaned review file: {min(orphaned)}")
    target = None if refresh is None else list(refresh)
    if target is not None and target not in names.values():
        raise ValueError("specify one registered pair in English, Chinese order")
    for stem, pair in names.items():
        # Several pairs can change together. Review them one at a time, then check all.
        if target is not None and target != pair:
            continue
        path = Path(stem + ".i18n.json")
        expected = records(pairs[stem])
        try:
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError("expected a regular file")
            if target is None:
                verify(path, expected)
                continue
            data = (json.dumps(expected, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            if not path.is_file() or path.read_bytes() != data:
                with TemporaryDirectory(dir=path.parent) as tmp:
                    pending = Path(tmp) / path.name
                    pending.write_bytes(data)
                    pending.replace(path)
        except (OSError, ValueError, RecursionError) as error:
            raise ValueError(f"{path} ({pair[0]}, {pair[1]}): {error}") from error
