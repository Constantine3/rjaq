"""Validate the recorded ujq comparison offline, or rerun it with local tools."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from stable_evidence import read_json, require, sha


TOOLS = "tests/upstream/ujq-tools.json"
RAW = "tests/upstream/ujq.jsonl"
PIN = "1c2fe14b183e65dcd2a4c58467fd68019d335a59fba2e898e131b29bc6d0301f"
REVIEW = "fcea3d73bf9d66300f5ce27ccd1edfccd629851eae0b26d4eb25fa3e3a6b96c7"
CLI = ("stable", "development", "main", "jq", "jaq")

# Cases from the pinned manual are numbered from one. The remaining probes
# use the same single null input. No rule is credited for a comparison.
EXTRA = {
    "division": '"foo,bar" / ","',
    "prefix": '(7, error("left")) | (., . + 1)',
    "protected": 'label $o | 1, (try break $o catch 9), 2',
    "truth": '. as $n | 10 | select(0,"",true,false,$n,empty)',
    "fault": '10 | select(true,error("E"),true)',
    "shadow": 'def select(p): 99; 10 | select(error("ignored"))',
    "conditional": '10 | if (true,error("E"),true) then . else empty end',
    "order": '[(1,2) + (10,20)]',
    "update": '[1,2] | .[] |= .',
    "reduce": 'reduce (1,2,3) as $x (0; . + $x)',
    "index": '7 as $x | [10,20] | .[(0,1)] | . + $x',
    "empty": '10 | if (false,.,empty) then . else empty end',
}

# Independent line sequences. Spaces separate compact values in this subset.
CASES = {
    27: ("jq.empty eval.array", "[]"),
    37: ("eval.position", "2"),
    39: ("eval.position", "null"),
    41: ("eval.position", "null"),
    42: ("eval.call eval.position", "64"),
    45: ("eval.position", "3"),
    51: ("eval.position", "[2,3]"),
    61: ("eval.position", "1 2 3"),
    80: ("eval.catch", "1"),
    81: ("eval.catch", "1"),
    83: ("eval.catch", ""),
    84: ("eval.pipe eval.identity eval.comma", "1 3 2 3"),
    85: ("eval.comma", "1 2"),
    87: ("eval.bind eval.variable", "1 0"),
    92: ("eval.bind eval.array", "[1] [2]"),
    94: ("eval.update update.position", "[2,4,6]"),
    148: ("eval.catch eval.comma", "1 43"),
    150: ("eval.label eval.break", "1"),
    151: ("eval.bind eval.label eval.variable eval.break", "0"),
    152: ("eval.label eval.break", "1 2 4"),
    153: ("eval.definition eval.call eval.break", "1"),
    161: ("eval.foreach jq.empty", ""),
    175: ("eval.call jq.empty", ""),
    176: ("eval.catch", "42"),
    249: ("jq.select eval.comparison", "0 1 2"),
    303: ("jq.map jq.select", "[2,4]"),
    "division": ("eval.arithmetic", '["foo","bar"]'),
    "prefix": ("eval.pipe eval.comma", "7 8"),
    "protected": ("eval.label eval.break eval.catch", "1"),
    "truth": ("jq.select", "10 10 10"),
    "fault": ("jq.select", "10"),
    "shadow": ("eval.definition eval.call", "99"),
    "conditional": ("eval.if", "10"),
    "order": ("eval.arithmetic eval.comma", "[11,21,12,22]"),
    "update": ("eval.update update.identity update.position", "[1,2]"),
    "reduce": ("eval.reduce", "6"),
    "index": ("lemma.index eval.position eval.bind", "17 27"),
    "empty": ("eval.if jq.empty", "10"),
}
ERRORS = {"prefix": "left", "fault": "E", "conditional": "E"}


def expected(case, tool):
    out = "".join(value + "\n" for value in CASES[case][1].split())
    if tool == "ujq":
        # Main.hs emits a quoted final diagnostic on stdout. Undefined symbols
        # are reported before evaluation and do not use that wrapper.
        if case in (41, 42):
            symbol = "null" if case == 41 else "tobytes"
            return [1, f'Error: undefined symbols ["{symbol}"]\n', ""]
        if case == 45:
            return [0, "null\n", ""]
        if case == 51 or case == "division":
            err = ("could not index [1,2,3] with Range (Just 1) (Just 3)" if case == 51
                   else 'could not divide "foo,bar" and ","')
            return [1, json.dumps("Error: Error " + json.dumps(err)) + "\n", ""]
    if tool == "jq":
        if case == 42:
            return [3, "", "jq: error: tobytes/0 is not defined at <top-level>, line 1, column 10:\n"
                    '    "@ABC" | tobytes | .[0]\n             ^^^^^^^\njq: 1 compile error\n']
        if case == "protected":
            return [0, "1\n9\n2\n", ""]
        if case == "order":
            return [0, "[11,12,21,22]\n", ""]
    if case in ERRORS:
        msg = ERRORS[case]
        if tool == "ujq":
            return [1, out + json.dumps(f'Error: Error "{msg}"') + "\n", ""]
        diagnostic = f"jq: error (at <stdin>:1): {msg}" if tool == "jq" else f'Error: "{msg}"'
        return [5, out, diagnostic + "\n"]
    return [0, out, ""]


def regular(path):
    p = Path(path)
    require(p.is_file() and p.resolve() == p.absolute(), f"Expected a regular file at {path}")
    return p.read_bytes()


def validate(rows):
    printed = read_json(regular("scripts/printed-rules.json"))["sections"]
    ids = {row["id"] for section in printed for row in section["rows"]}
    ids.update(row["id"] for row in read_json(regular("scripts/semantic-rules.json"))["rules"])
    require([r["case"] for r in rows] == list(CASES), "missing, duplicate or reordered ujq cases")
    for row in rows:
        key = row["case"]
        require(row["rules"] == CASES[key][0].split() and set(row["rules"]) <= ids, f"rule map for {key}")
        require(re.fullmatch("[0-9a-f]{64}", row["ast_sha256"]), f"missing parser evidence for {key}")
        if key in EXTRA:
            require(row["filter"] == EXTRA[key], f"wrong probe for {key}")
        require(set(row["results"]) == {*CLI, "ujq"}, f"missing or unexpected tool for {key}")
        for tool, actual in row["results"].items():
            require(actual == expected(key, tool) and type(actual[0]) is int, f"{tool} mismatch for {key}")


def check():
    manifest, raw = regular(TOOLS), regular(RAW)
    require(sha(manifest) == PIN, "ujq tool or corpus identity changed")
    rows = [read_json(line) for line in raw.splitlines()]
    validate(rows)
    # Also cover exact manual inputs, ASTs, field sets and final newlines.
    require(sha(raw) == REVIEW, "reviewed ujq rows changed")
    return read_json(manifest), rows


def manual_values(answer):
    # Arrays in the source contain spaces. Keep the boundaries between
    # top-level results, including adjacent values with no intervening LF.
    decoder = json.JSONDecoder()
    while answer:
        value, end = decoder.raw_decode(answer)
        yield json.dumps(value, separators=(",", ":"))
        answer = answer[end:].lstrip()


def programs(data, corpus):
    require(sha(data) == corpus["sha256"], "wrong upstream manual.tests")
    lines = data.decode().splitlines()
    require(len(lines) == 4 * corpus["cases"], "wrong manual inventory")
    for key in CASES:
        if key in EXTRA:
            yield key, EXTRA[key]
        else:
            start = (key - 1) * 4
            query, value, answer, end = lines[start:start+4]
            require(query and value == "null" and not end, f"unsupported manual framing at {key}")
            require(list(manual_values(answer.strip())) == CASES[key][1].split(), f"manual output at {key}")
            yield key, query


def invoke(argv, data):
    p = subprocess.run(argv, input=data, capture_output=True, timeout=10,
                       env=dict(os.environ, LC_ALL="C.UTF-8", NO_COLOR="1"))
    return [p.returncode, p.stdout.decode(), p.stderr.decode()]


def verify_builds(pins, digests, rebuilt):
    for name in CLI:
        require(digests[name] == pins["cli"][name]["sha256"], f"wrong {name} executable")
    # Debug paths in the parser and dynamic library paths in Main may vary.
    for name in ("ujq", "parse"):
        if digests[name] != pins["reference"][name + "_sha256"]:
            require(rebuilt, f"wrong {name} executable")
            print(f"Local rebuild of {name}, SHA-256 {digests[name]}", file=sys.stderr)


def replay(spec, binaries, manual, pins, *, rebuilt=False):
    ref = pins["reference"]
    for source, revision in [(spec, ref["revision"]), (spec / "jaq", ref["parser_revision"])]:
        require(invoke(["git", "-C", source, "rev-parse", "HEAD"], b"") == [0, revision + "\n", ""],
                f"wrong source revision at {source}")
        require(invoke(["git", "-C", source, "status", "--porcelain", "-uno"], b"") == [0, "", ""],
                f"modified source at {source}")
    defs = (spec / "ujq/defs.jq").read_bytes()
    require(sha(defs) == ref["defs_sha256"] and sha((spec / "jaq/Cargo.lock").read_bytes()) == ref["lock_sha256"],
            "wrong definitions or parser dependencies")
    tools = {name: binaries / name for name in CLI}
    tools.update(ujq=spec / "ujq/Main", parse=spec / "jaq/target/debug/examples/parse")

    def digests():
        return {name: sha(path.read_bytes()) for name, path in tools.items()}

    initial = digests()
    verify_builds(pins, initial, rebuilt)
    rows = []
    for key, query in programs(manual.read_bytes(), pins["corpus"]):
        code, ast, err = invoke([tools["parse"]], defs + query.encode() + b"\n")
        require(code == 0 and ast and not err, f"parser failed for {key}")
        results = {name: invoke([tools[name], "-c", query], b"null\n") for name in CLI}
        results["ujq"] = invoke([tools["ujq"]], ast.encode())
        rows.append(dict(case=key, filter=query, rules=CASES[key][0].split(), ast_sha256=sha(ast.encode()),
                         results=results))
    require(digests() == initial, "executable changed during replay")
    validate(rows)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, nargs=3, metavar=("SPEC", "BINARIES", "MANUAL"))
    parser.add_argument("--rebuilt", action="store_true", help="allow local builds of ujq and its parser")
    args = parser.parse_args()
    if args.rebuilt and not args.replay:
        parser.error("--rebuilt needs --replay")
    try:
        pins, rows = check()
        if args.replay:
            require(replay(*args.replay, pins, rebuilt=args.rebuilt) == rows, "live replay differs from reviewed data")
        print(f"Checked {len(rows)} ujq comparisons with five controls. No proof credit.")
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        sys.exit(f"ujq comparison failed: {error}")


if __name__ == "__main__":
    main()
