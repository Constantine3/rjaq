#!/usr/bin/env python3
"""Inventory hand-written Rattle contracts. This does not measure proof obligations."""

import argparse
from collections import Counter
import difflib
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "scripts/contract-baseline.tsv"

# Group balanced delimiters so a clause, function body or macro is one item.
# Preserve literal tokens in declarations, but never scan their contents as code.
TOKEN = re.compile(r'''
    (?P<skip>\s+|//[^\n]*) | (?P<block>/\*)
  | (?:b|c)?r(?P<hashes>\#*)".*?"(?P=hashes)
  | (?:b|c)?"(?:\\.|[^"\\])*"
  | b?'(?:\\(?:x\w\w|u\{[\da-fA-F_]+\}|.)|[^'\\])'
  | r\#\w+ | '\w+ | \w+ | :: | -> | => | .
''', re.VERBOSE | re.DOTALL)
COMMENT = re.compile(r"/\*|\*/")
CLOSE = {"(": ")", "[": "]", "{": "}"}
EFFECTS = {"unconfined", "never_panics", "partial", "total", "async", "unsafe", "const"}


def tokens(text):
    stack = [[]]
    pos = 0
    while pos < len(text):
        match = TOKEN.match(text, pos)
        pos = match.end()
        if match.lastgroup == "skip":
            continue
        if match.lastgroup == "block":
            depth = 1
            while depth:
                marker = COMMENT.search(text, pos)
                if not marker:
                    raise ValueError("unterminated block comment")
                pos = marker.end()
                depth += 1 if marker[0] == "/*" else -1
            continue
        word = match[0]
        if word == '"':
            raise ValueError("unterminated string")
        if word in CLOSE:
            stack.append([word])
        elif word in CLOSE.values():
            if len(stack) == 1 or word != CLOSE[stack[-1][0]]:
                raise ValueError(f"unexpected {word}")
            stack[-1].append(word)
            group = tuple(stack.pop())
            stack[-1].append(group)
        else:
            stack[-1].append(word)
    if len(stack) != 1:
        raise ValueError(f"unclosed {stack[-1][0]}")
    return stack[0]


def scope_name(items):
    """Keep trait, receiver and generic parameters in a method's identity."""
    return " ".join(t if isinstance(t, str) else t[0] + scope_name(t[1:-1]) + t[-1]
                    for t in items)


def declaration(items, start):
    """Find the body after any named or anonymous requires/ensures blocks."""
    counts = Counter()
    i = start + 1
    while i < len(items):
        word = items[i]
        if word[0] == "{" and items[i - 1] == "<":
            raise ValueError("unsupported const expression in declaration")
        if word == ";" or word[0] == "{":
            return i, counts
        if word in ("requires", "ensures"):
            counts[word] += 1
            i += 1
            if i < len(items) and items[i][0] != "{":
                i += 1  # clause label
            if i >= len(items) or items[i][0] != "{":
                raise ValueError(f"missing {word} block")
        i += 1
    raise ValueError(f"incomplete {items[start]} declaration")


def digest(tokens):
    declaration = json.dumps(tokens, ensure_ascii=False)
    return hashlib.sha256(declaration.encode()).hexdigest()


def inventory(root):
    return inventory_sources({p.relative_to(root).as_posix(): p.read_bytes()
                              for p in (root / "src").rglob("*.rt")})


def inventory_sources(sources, *, declarations=None):
    """Follow module edges from main.rt, carrying the test scope into child files."""
    modules = {}
    functions = {}
    ghosts = {}

    def module(path, test):
        file = path.as_posix()
        if file not in sources:
            raise ValueError(f"missing Rattle source: {file}")
        if file in modules:
            raise ValueError(f"duplicate module {file}")
        modules[file] = []
        directory = path.parent if path.name in ("main.rt", "mod.rt") else path.with_suffix("")
        try:
            visit(tokens(sources[file].decode("utf-8")), file, directory, (), test)
        except ValueError as error:
            raise ValueError(f"{file}: {error}") from error

    def visit(items, file, directory, scope, test):
        i = 0
        attrs = []
        while i < len(items):
            word = items[i]
            if word == "#":
                inner = items[i + 1] == "!"
                i += 2 if inner else 1
                attr = items[i][1:-1]
                if inner and scope and (attr[0] == "cfg" or attr[0] in EFFECTS):
                    raise ValueError("use an outer attribute on the item")
                if attr == ("cfg", ("(", "not", ("(", "test", ")"), ")")):
                    i += 1
                    continue
                if attr[0] in ("path", "cfg_attr") or (
                        attr[0] == "cfg" and attr != ("cfg", ("(", "test", ")"))):
                    raise ValueError(f"unsupported conditional or path attribute {attr}")
                if inner:
                    test |= attr[0] == "cfg"
                else:
                    attrs.append(attr[0])
                i += 1
                continue
            if word == "extern":
                raise ValueError("unsupported extern declaration")
            if word in ("pub", "async", "unsafe") or (word == "const" and items[i + 1] == "fn"):
                i += 1
                if word != "pub":
                    attrs.append(word)
                elif items[i][0] == "(":
                    i += 1
                continue
            conditional = "cfg" in attrs or "test" in attrs
            if conditional and word[0] != "{" and word not in (
                    "const", "static", "struct", "enum", "use", "impl", "fn", "mod", "trait", "ghost"):
                raise ValueError(f"unsupported test-only item {word}")
            excluded = test or conditional
            attributes, attrs = attrs, []
            if word in ("const", "static"):
                end = items.index(";", i)
                visit(items[i + 2:end], file, directory, (*scope, word + " " + items[i + 1]), excluded)
                i = end + 1
            elif word == "macro_rules" and items[i + 1] == "!":
                i += 4  # macro_rules ! name { ... }
            elif (isinstance(word, str) and word.isidentifier() and i + 2 < len(items)
                  and word not in ("if", "while", "return", "match", "let", "else")
                  and items[i + 1] == "!" and isinstance(items[i + 2], tuple)):
                i += 3  # macro invocation
            elif word == "ghost" and i + 2 < len(items) and items[i + 2] in (":", "="):
                # A weaker field invariant or a changed Model can alter an
                # unchanged postcondition. Track these separately from functions.
                if items[i + 3][0] != "{":
                    raise ValueError("unsupported ghost definition")
                if not excluded:
                    symbol = "::".join((*scope, "ghost " + items[i + 1]))
                    key = (file, symbol)
                    if key in ghosts:
                        raise ValueError(f"ambiguous definition {symbol}")
                    ghosts[key] = dict(file=file, symbol=symbol, sha256=digest(items[i:i + 4]))
                i += 4
            elif word in ("fn", "mod", "impl", "trait", "struct", "enum"):
                if word == "fn" and items[i + 1][0] == "(":
                    i += 2  # function pointer type
                    continue
                end, counts = declaration(items, i)
                body = items[end]
                name = items[i + 1]
                if word == "mod" and body == ";":
                    child = directory / (name + ".rt")
                    module(child if child.as_posix() in sources else directory / name / "mod.rt", excluded)
                elif body != ";":
                    if word in ("impl", "trait", "struct", "enum"):
                        name = scope_name(items[i:end])
                    nested = (*scope, name)
                    if word == "fn" and not excluded:
                        symbol = "::".join(nested)
                        key = (file, symbol)
                        if key in functions:
                            raise ValueError(f"ambiguous function {symbol}")
                        total = "total" in attributes
                        row = dict(file=file, function=symbol, requires=counts["requires"],
                                   ensures=counts["ensures"], total=total)
                        if counts or total:
                            effects = sorted(EFFECTS.intersection(attributes))
                            row["sha256"] = digest([effects, items[i:end]])
                        if declarations is not None:
                            declarations[key] = (items[i:end], body)
                        functions[key] = row
                        modules[file].append(row)
                    if word != "fn" or not excluded:
                        subdir = directory / name if word == "mod" else directory
                        visit(body[1:-1], file, subdir, nested, excluded)
                i = end + 1
            else:
                if isinstance(word, tuple):
                    visit(word[1:-1], file, directory, scope, excluded)
                i += 1

    module(PurePosixPath("src/main.rt"), False)
    extra = sources.keys() - modules.keys()
    if extra:
        raise ValueError("unclassified Rattle source: " + ", ".join(sorted(extra)))
    all_rows = [functions[k] for k in sorted(functions)]
    return dict(schema=1, production=summary(all_rows),
                modules={k: summary(modules[k]) for k in sorted(modules)},
                functions=all_rows, ghosts=[ghosts[k] for k in sorted(ghosts)])


def summary(rows):
    counts = dict(functions=len(rows), total=sum(r["total"] for r in rows))
    for kind in ("ensures", "requires"):
        counts[kind] = sum(r[kind] for r in rows)
        counts["with_" + kind] = sum(r[kind] > 0 for r in rows)
    return counts


def baseline(report):
    # No line numbers or body hashes. Require review for edits to the guarantee
    # even when a different clause or method would bring the totals back up.
    lines = ["file\tsymbol\trequires\tensures\ttotal\tdeclaration_sha256\n"]
    for r in report["functions"]:
        if "sha256" in r:
            lines.append(f"{r['file']}\t{r['function']}\t{r['requires']}\t{r['ensures']}\t"
                         f"{int(r['total'])}\t{r['sha256']}\n")
    for r in report["ghosts"]:
        lines.append(f"{r['file']}\t{r['symbol']}\t\t\t\t{r['sha256']}\n")
    return "".join(lines)


def check(report, path):
    actual = baseline(report)
    expected = path.read_bytes().decode("utf-8")
    if expected != actual:
        diff = difflib.unified_diff(expected.splitlines(keepends=True), actual.splitlines(keepends=True),
                                    fromfile=path.name, tofile="current declarations", n=0)
        sys.stderr.writelines(diff)
        raise ValueError("Rattle contract mismatch. Restore lost guarantees or review the "
                         "baseline diff (docs/development.md).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="include per-module and per-function data")
    mode.add_argument("--baseline", action="store_true", help="print a proposed baseline for review")
    mode.add_argument("--check", action="store_true", help="check the reviewed declarations")
    args = parser.parse_args()
    try:
        report = inventory(ROOT)
        if args.check:
            check(report, BASELINE)
    except (OSError, ValueError, IndexError) as error:
        sys.exit(f"Contract inventory failed: {error}")
    if args.baseline:
        sys.stdout.write(baseline(report))
        return
    if args.json:
        print(json.dumps(report, indent=2))
        return
    stats = report["production"]
    count = stats["functions"]
    share = f"{stats['with_ensures'] / count:.2%}" if count else "n/a"
    print(f"Rattle production contracts in {len(report['modules'])} source files")
    print(f"  ensures   {stats['with_ensures']}/{count} functions ({share}), {stats['ensures']} clauses")
    print(f"  requires  {stats['with_requires']}/{count} functions, {stats['requires']} clauses")
    print(f"  #[total]  {stats['total']}/{count} functions")
    print(f"  ghost     {len(report['ghosts'])} named fields and model definitions")
    print("Counts describe explicit declarations only. Proof obligations are checked separately.")


if __name__ == "__main__":
    main()
