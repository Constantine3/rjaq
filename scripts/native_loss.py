"""Compare explicit Rattle tests in two in-memory source trees, without running either."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

if __package__:
    from . import contract_coverage as rt
else:
    import contract_coverage as rt


NOT_TEST = ("cfg", ("(", "not", ("(", "test", ")"), ")"))


@dataclass
class Test:
    path: str
    module: str
    test: str
    body: tuple
    calls: Counter

    def identity(self):
        return dict(path=self.path, module=self.module, test=self.test)


def arguments(group, call=True):
    """Ignore trailing list and call commas. A single-element tuple needs its comma."""
    multi = group[0] == "(" and group.count(",") > 1
    end = -2 if group[-2] == "," and (call or group[0] == "[" or multi) else -1
    for i, token in enumerate(group[1:end], 1):
        if isinstance(token, tuple):
            prev = group[i - 1]
            nested = token[0] == "(" and isinstance(prev, str) and (prev.isidentifier() or prev == "!")
            yield (token[0], *arguments(token, nested), token[-1])
        else:
            yield token


def disabled(attr):
    if attr[0] in ("cfg_attr", "path", "ignore") or (
            attr[0] == "cfg" and attr not in (NOT_TEST, ("cfg", ("(", "test", ")")))):
        raise ValueError(f"unsupported attribute {attr}")
    return attr == NOT_TEST


def checks(items):
    """Count whole calls, including their arguments, even inside loops and branches."""
    skip = False
    for i, group in enumerate(items):
        # A local definition or disabled statement can contain an identical
        # assertion without exercising it in this test.
        if skip:
            skip = group != ";" and group[0] != "{"
            continue
        if (group in ("macro_rules", "mod") or (group == "fn" and isinstance(items[i + 1], str))
                or (group == "#" and disabled(items[i + 1][1:-1]))):
            skip = True
            continue
        if not isinstance(group, tuple):
            continue
        if i >= 2 and items[i - 1] == "!":
            if items[i - 2] not in ("assert", "assert_eq", "assert_ne"):
                continue
            name = items[i - 2] + "!"
        elif (i and items[i - 1] == "check" and group[0] == "("
              and (i == 1 or items[i - 2] not in (".", "::", "fn"))):
            name = "check"
        else:
            yield from checks(group[1:-1])
            continue
        yield name, tuple(arguments(group))


def statements(body):
    """Keep each initializer and loop header together with its expression."""
    items = tuple(arguments(body, False))
    start = 0
    for i, item in enumerate(items):
        control = items[start] in ("if", "else", "for", "while", "loop", "match")
        if item == ";" or (item[0] == "{" and (i == start or control)):
            yield items[start:i + 1]
            start = i + 1
    if start < len(items):
        yield items[start:]


def extends_statement(old, new):
    if len(old) != len(new):
        return False
    for a, b in zip(old, new):
        if a == b:
            continue
        if not isinstance(a, tuple) or not isinstance(b, tuple):
            return False
        if a[0] == b[0] == "{" and extends_body(a, b):
            continue
        # Append whole list elements. Extending the final expression is a rewrite.
        if a[0] == b[0] == "[" and b[:len(a)] == (*a[:-1], ","):
            continue
        return False
    return True


def extends_body(old, new):
    def bindings(items):
        return Counter(s[2] if s[1] == "mut" else s[1] for s in items if len(s) > 2 and s[0] == "let")

    before, after = list(statements(old)), list(statements(new))
    # Another binding of the same name can change what an unchanged check sees.
    names = bindings(after)
    if any(names[name] > n for name, n in bindings(before).items() if name != "_"):
        return False
    remaining = iter(after)
    return all(any(extends_statement(a, b) for b in remaining) for a in before)


def inventory(files):
    """Resolve external and inline modules from src/main.rt, including test-only modules."""
    if not isinstance(files, Mapping):
        raise ValueError("expected a mapping of source paths to bytes")
    for path, data in files.items():
        if (not isinstance(path, str) or not path.startswith("src/") or not path.endswith(".rt")
                or str(PurePosixPath(path)) != path or ".." in path.split("/") or "\\" in path
                or not isinstance(data, bytes)):
            raise ValueError(f"invalid Rattle source entry {path!r}")
    tests = {}
    visited = set()

    def load(path, module, directory, active=True):
        if path not in files or path in visited:
            raise ValueError(f"missing or repeated module {path}")
        visited.add(path)
        try:
            items = rt.tokens(files[path].decode("utf-8"))
            visit(items, path, module, directory, active)
        except (ValueError, IndexError) as error:
            raise ValueError(f"{path}: {error}") from error

    def visit(items, path, module, directory, active):
        i = 0
        while i < len(items):
            marked = False
            enabled = active
            while items[i] == "#":
                inner = items[i + 1] == "!"
                i += 2 if inner else 1
                if items[i][0] != "[":
                    raise ValueError("invalid attribute")
                attr = items[i][1:-1]
                i += 1
                if attr == ("test",) and not inner:
                    marked = True
                elif disabled(attr):
                    if inner:
                        active = False
                    enabled = False
                if inner and i == len(items):
                    return
            if items[i] == "pub":
                i += 1
                if items[i][0] == "(":
                    i += 1
            if marked and items[i] != "fn":
                raise ValueError("expected a function after #[test]")
            if items[i] == "mod":
                name, body = items[i + 1:i + 3]
                child = f"{directory}/{name}"
                qualified = f"{module}::{name}"
                if body == ";":
                    file = child + ".rt"
                    load(file if file in files else child + "/mod.rt", qualified, child, enabled)
                elif body[0] == "{":
                    visit(body[1:-1], path, qualified, child, enabled)
                else:
                    raise ValueError(f"invalid module {name}")
                i += 3
            elif marked and enabled:
                name = items[i + 1]
                if not isinstance(name, str) or items[i + 2][0] != "(":
                    raise ValueError("invalid test declaration")
                end, _ = rt.declaration(items, i)
                body = items[end]
                if body == ";" or (module, name) in tests:
                    raise ValueError(f"missing body or duplicate test {module}::{name}")
                tests[module, name] = Test(path, module, name, body, Counter(checks(body[1:-1])))
                i = end + 1
            else:
                i += 1

    load("src/main.rt", "rjaq", "src")
    if extra := files.keys() - visited:
        raise ValueError(f"unclassified Rattle source: {min(extra)}")
    return tests


def subjects(calls):
    """A direct call under an assertion can survive a change of arguments or oracle."""
    return {args[0] for name, args in calls if name != "check" and len(args) > 1
            and isinstance(args[0], str) and args[0].isidentifier() and args[1][0] == "("}


def compare(base, candidate):
    """Return JSON-ready findings in base path, module and test order.

    Match direct checks with multiplicity. A possible replacement only prompts review.
    This does not expand macros, evaluate loops or track changes inside called helpers.
    """
    before, after = inventory(base), inventory(candidate)
    additions = {}
    for key, new in sorted(after.items()):
        old = before.get(key)
        added = new.calls - old.calls if old else new.calls
        if not old or added:
            additions[key] = added

    findings = []
    for key, old in sorted(before.items(), key=lambda pair: (pair[1].path, pair[0])):
        new = after.get(key)
        missing = old.calls - new.calls if new else old.calls
        if (new and old.path == new.path and not missing
                and (old.body == new.body or extends_body(old.body, new.body))):
            continue
        row = old.identity()
        row.update(before=rt.digest(old.body), after=rt.digest(new.body) if new else None)
        if new and missing:
            row["missing"] = sorted(f"{name}({rt.scope_name(args)})" for name, args in missing.elements())

        # Only newly introduced evidence can suggest a move. An unchanged test
        # with the same short name in another module cannot explain a deletion.
        possible = []
        for other, added in additions.items():
            target = after[other]
            if other != key and (old.body == target.body or missing & added
                                 or subjects(missing) & subjects(added)):
                possible.append(dict(**target.identity(), after=rt.digest(target.body)))
        if possible:
            row.update(kind="review", reason="possible move, rename or rewrite", candidates=possible)
        elif new and new.path != old.path:
            row.update(kind="review", reason="test moved to a different file")
        elif new and not missing:
            row.update(kind="review", reason="test body changed")
        elif new and key in additions:
            row.update(kind="review", reason="checks rewritten")
        else:
            row.update(kind="loss", reason="checks removed" if new else "test removed")
        findings.append(row)
    return findings
