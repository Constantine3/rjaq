"""Expected JSONL replay cells, independent of the case generator and peer adapters."""

from collections import Counter
import hashlib
import json
from pathlib import Path


# The reviewed observations supply input hashes and unsupported cells. Keep
# filter spellings, source selection and CLI modes independent of both drivers.
QUERIES = dict.fromkeys((
    "keys", "last-null", "whitespace", "wide-first", "bad-tail", "truncated",
    "two-input-errors", "input-first", "evaluation-first", "unreadable", "missing", "closed",
), ".v")
QUERIES.update({"empty": "empty", "many": ".v[]", "empty-tail": "select(.emit) | .v",
                "partial-filter": ".v, .v[]"})
SOURCES = {"unreadable": ("unreadable.jsonl",), "missing": ("missing.jsonl",)}
COLUMNS = ("serial", "public", "jq", "jaq", "gojq", "qj", "sjq", "zq", "yq", "jj")
FLAGS = {"ordinary": [], "exit": ["-e"], "structured": ["--json-errors"]}
EXPECTED = {(name, source, mode) for name in QUERIES
            for source in SOURCES.get(name, ("rows.jsonl", "<stdin>")) for mode in FLAGS}


def exact(label, expected, observed):
    counts = Counter(iter(observed))
    missing = sorted(expected - counts.keys())
    extra = sorted(counts.keys() - expected)
    repeated = sorted(key for key, count in counts.items() if count != 1)
    if missing or extra or repeated:
        raise AssertionError(f"{label}: missing {missing}, unexpected {extra}, repeated {repeated}")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AssertionError(f"duplicate evidence key {key}")
        result[key] = value
    return result


def validate_evidence(data):
    if tuple(data["columns"]) != COLUMNS:
        raise AssertionError("unexpected replay columns or order")
    exact("inputs", set(QUERIES), data["input_sha256"])
    exact("observations", {"/".join(key) for key in EXPECTED}, data["observations"])
    exact("columns", set(data["tools"]), data["columns"])
    for index, result in enumerate(data["results"]):
        if (type(result) is not list or len(result) != 3 or type(result[0]) is not int
                or not all(isinstance(value, str) for value in result[1:])):
            raise AssertionError(f"invalid result tuple at index {index}")
    for key, row in data["observations"].items():
        if len(row) != len(data["columns"]):
            raise AssertionError(f"{key}: wrong column count")
        name, _, mode = key.split("/")
        for tool, index in zip(COLUMNS, row):
            limited = tool in ("yq", "jj")
            unsupported = limited and (QUERIES[name] != ".v" or mode == "structured"
                                       or (tool == "jj" and mode == "exit"))
            if (index is None) != unsupported:
                raise AssertionError(f"{key}/{tool}: changed support")
            if index is not None and (type(index) is not int or not 0 <= index < len(data["results"])):
                raise AssertionError(f"{key}: invalid observation index {index!r}")


def evidence():
    data = json.loads(Path(__file__).with_name("jsonl_order.json").read_text(encoding="utf-8"),
                      object_pairs_hook=unique)
    validate_evidence(data)
    return data


def check_cases(fixtures, modes, data):
    if modes != FLAGS:
        raise AssertionError(f"unexpected replay modes {modes}")
    exact("fixtures", set(QUERIES), (case.name for case in fixtures))
    for case in fixtures:
        name = case.name
        if (case.query != QUERIES[name] or case.closed != (name == "closed")
                or case.path != SOURCES.get(name, ("rows.jsonl",))[0]
                or hashlib.sha256(case.data).hexdigest() != data["input_sha256"][name]):
            raise AssertionError(f"{name}: unexpected filter, source or input")
    exact("replay cells", EXPECTED, ((case.name, source, mode) for case in fixtures
                                     for source in case.sources() for mode in modes))

    # A valid index can still point to another fixture's first error. Check
    # both historical rjaq columns independently of the peer observations.
    by_name = {case.name: case for case in fixtures}
    for name, source, mode in sorted(EXPECTED):
        key = f"{name}/{source}/{mode}"
        expected = by_name[name].expected(source, mode)
        for tool in ("serial", "public"):
            index = data["observations"][key][COLUMNS.index(tool)]
            status, out, err = data["results"][index]
            if (status, out.encode(), err.encode()) != (expected.status, expected.stdout, expected.stderr):
                raise AssertionError(f"{key}/{tool}: recorded result differs from fixture")


def check_invocation(key, tool, prefix, args, case, source):
    name, expected_source, mode = key
    if key not in EXPECTED or case.name != name or case.query != QUERIES[name] or source != expected_source:
        raise AssertionError(f"{key}: wrong fixture, query or source")
    path = [] if source == "<stdin>" else [source]
    if tool == "jj":
        expected = [*prefix, "-n", *(["-i", source] if path else []), "v"]
    elif tool == "yq":
        expected = [*prefix, *FLAGS[mode], "-p", "json", "-o", "json", "-I=0", QUERIES[name], *path]
    else:
        expected = [*prefix, *FLAGS[mode], "-c", QUERIES[name], *path]
    if args != expected:
        raise AssertionError(f"{key}/{tool}: wrong invocation, expected {expected!r}, got {args!r}")


def check_input(case, source, root, data):
    if source == "<stdin>":
        if data != case.data:
            raise AssertionError(f"{case.name}: wrong stdin bytes")
        return
    path = root / source
    if data != b"":
        raise AssertionError(f"{case.name}: unexpected stdin for {source}")
    if case.name == "missing":
        if path.exists() or path.is_symlink():
            raise AssertionError(f"{case.name}: expected a missing path")
    elif case.name == "unreadable":
        if not path.is_dir():
            raise AssertionError(f"{case.name}: expected a directory")
    elif not path.is_file() or path.read_bytes() != case.data:
        raise AssertionError(f"{case.name}: wrong file bytes for {source}")
