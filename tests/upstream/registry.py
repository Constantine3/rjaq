"""Check name and arity resolution against the pinned jaq source tree.

Only the compiler is being exercised here. The calls stay in a dead branch
so generators, errors, input and process-control filters can be tested alike.
"""

import argparse
from pathlib import Path
import re
import subprocess


# This inventory includes the CLI's repl and jaq-all's input_filename.
PACKAGES = ("jaq-core", "jaq-std", "jaq-json", "jaq-fmts", "jaq-all", "jaq")
EXPECTED_NAMES = 235
EXPECTED_SIGNATURES = 262
RETIRED = {("fromxml", 0), ("toxml", 0), ("fromcbor", 0), ("tocbor", 0), ("repl", 0)}

NATIVE = re.compile(r'\("([@\w]+)",\s*(f|vf|vv|v)\(([0-9]*)\),')
MATH = re.compile(r'(?:rename\("([\w]+)",\s*)?math::([if]+)_[if]+!\((\w+)\)')
DEFINITION = re.compile(r"^def\s+([@\w]+)\s*(?:\(([^)]*)\))?\s*:", re.MULTILINE)


def signatures(source):
    for package in PACKAGES:
        src = source / package / "src"
        if not src.is_dir():
            raise ValueError(f"missing source directory {src}")
        for path in src.rglob("*.rs"):
            body = path.read_text(encoding="utf-8")
            for name, kind, count in NATIVE.findall(body):
                # v(n) takes n values. f(), vf() and vv() use one slot per letter.
                yield name, int(count) if count else len(kind)
            for alias, domain, name in MATH.findall(body):
                # Unary math functions consume the input implicitly.
                yield alias or name, 0 if len(domain) == 1 else len(domain)
        for path in src.rglob("defs.jq"):
            for name, args in DEFINITION.findall(path.read_text(encoding="utf-8")):
                yield name, args.count(";") + 1 if args else 0


def probe(candidate, name, arity, defined):
    args = ";".join(["."] * arity)
    call = f"{name}({args})" if args else name
    result = subprocess.run(
        [candidate, "-nc", "--", f"if false then {call} else 0 end"],
        stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=10,
    )
    if defined:
        valid = result.returncode == 0 and result.stdout == "0\n" and not result.stderr
    else:
        valid = (result.returncode == 3 and not result.stdout
                 and "undefined filter" in result.stderr and name in result.stderr)
    if not valid:
        expected = "accepted" if defined else "rejected as undefined"
        raise AssertionError(
            f"{candidate} {name}/{arity} should be {expected}, got exit "
            f"{result.returncode} with stdout {result.stdout!r} and stderr {result.stderr!r}"
        )


def check(candidate, source):
    inventory = set(signatures(source))
    names = {name for name, _ in inventory}
    if (len(names), len(inventory)) != (EXPECTED_NAMES, EXPECTED_SIGNATURES):
        raise AssertionError(
            f"expected {EXPECTED_NAMES} names and {EXPECTED_SIGNATURES} signatures, "
            f"collected {len(names)} and {len(inventory)}"
        )
    # A candidate that defers undefined-name errors until evaluation would
    # otherwise silently accept every probe, even with an empty registry.
    probe(candidate, "rjaq_registry_undefined_filter", 1, False)
    probe(candidate, "length", 1, False)
    if RETIRED - inventory:
        raise AssertionError(f"unknown retired signatures: {RETIRED - inventory}")
    for name, arity in sorted(inventory):
        probe(candidate, name, arity, (name, arity) not in RETIRED)
    kept = inventory - RETIRED
    print(f"{candidate} resolved {len(kept)} signatures across {len({n for n, _ in kept})} names "
          f"and rejected {len(RETIRED)} retired signatures, an unknown filter and a wrong arity")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", help="path to the candidate CLI executable")
    parser.add_argument("--source", required=True, type=Path,
                        help="unpacked jaq source tree at the revision pinned in run.py")
    args = parser.parse_args()
    check(args.candidate, args.source)
