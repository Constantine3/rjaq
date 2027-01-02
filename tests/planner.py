"""Compare each planner spelling with its own whole-input CLI control."""

import argparse
import json
from pathlib import Path

from differential import compare, run_case, save_failure


# Use the query IDs from the offline benchmarks, without their large fixtures.
# Spellings need not agree on e.g. non-arrays or the first error in a fold.
QUERIES = {
    "path": {
        "direct": ".usage.total",
        "pipe": ".usage | .total",
        "parenthesized": "(.usage).total",
        "quoted": '.usage["total"]',
    },
    "indexed": {
        "zero": ".m[0].n // 0",
        "empty": ".m[0].n // empty",
        "pipe": '(.m | .[0] | .["n"]) // -1',
        "huge": ".m[9223372036854775807] // empty",
    },
    "fold": {
        "map": ".rows | map(.n) | add",
        "parenthesized": "(.rows | map(.n)) | add",
        "identity": ".rows | map(.n) | . | add",
        "collect": "[.rows[].n] | add",
        "ordinary": "def ordinary: .; ordinary | (.rows | map(.n) | add)",
        "reduce": "reduce .rows[].n as $n (0; . + $n)",
        "shadow-map": "def map(f): [42]; (.rows | map(.n)) | add",
        "shadow-add": "def add: 42; .rows | map(.n) | . | add",
        "multiple": ".rows | map(.n,.n) | . | add",
        "input": "(.rows | map(input)) | add",
    },
    "group": {
        "count": "group_by(.call_id) | length",
        "identity": "group_by(.call_id) | . | length",
        "tail": "(group_by(.call_id) | length) | .",
        "quoted": 'group_by(.["call_id"]) | length',
        "key-identity": "group_by(. | .call_id) | length",
        "ordinary": "def ordinary: .; ordinary | (group_by(.call_id) | length)",
        "shadow-length": "def length: 99; group_by(.call_id) | . | length",
        "shadow-group": "def group_by(f): []; group_by(. | .call_id) | length",
    },
    "select": {
        "direct": "select(.ok) | .n",
        "nested": "select(.ok) | .usage.total",
        "predicate": "select(.usage.total == 314) | .ok",
        "shared": 'select(.usage.total > 0 and .ok) | {n:.usage["total"],copy:.usage.total}',
        "ancestor": "select(.usage) | .usage.total",
        "descendant": "select(.usage.total) | .usage",
        "optional": "select(.ok) | .usage.total?",
        "index": "select(.ok) | .usage[0].total",
    },
}

# Keep the wire bytes, including duplicate keys, invalid escapes and number syntax.
SAMPLES = {
    "select": [
        b'{"ok":true,"usage":null}',
        b'{"ok":true,"usage":{"total":false}}',
        b'{"ok":false,"usage":1}',
        b'{"ok":true,"usage":[{"total":314}]}',
        br'{"ok":true,"usage":7,"\u0075sage":{"total":1,"\u0074otal":314,"extra":4}}',
        br'{"ok":true,"usage":{"total":1},"usage":{}}',
        br'{"ok":false,"usage":{"extra":"\q"}}',
        br'{"ok":true,"usage":{"total":314,"extra":[1,]}}',
    ],
    "path": [
        b'{"usage":null}',
        b'{"usage":{}}',
        b'{"usage":{"total":false}}',
        b'{"usage":{"total":null}}',
        b'{"usage":{"total":[1,"two",{}]}}',
        b'{"usage":{"total":1,"total":2}}',
        br'{"usage":{"total":7},"\u0075sage":{}}',
        b'{"usage":1,"usage":{"total":"last"}}',
        b'{"usage":7}',
        b'{"usage":[]}',
        br'{"usage":{"total":1},"skip":"\q"}',
    ],
    "indexed": [
        b'{"m":[]}',
        b'{"m":[{}]}',
        b'{"m":[{"n":null}]}',
        b'{"m":[{"n":false}]}',
        b'{"m":[{"n":0}]}',
        b'{"m":[{"n":[1,2]}]}',
        b'{"m":7}',
        b'{"m":[7]}',
        b'{"m":[[1,2]]}',
        b'{"m":{0:{"n":17},"0":{"n":3}}}',
        b'{"m":{9223372036854775807:4}}',
        br'{"m":[{"n":7}],"\u006d":[]}',
        br'{"m":7,"m":[{"n":1,"\u006e":314}]}',
        br'{"m":[{"n":314},{"skip":"\q"}]}',
        br'{"m":[{"n":314}],"skip":[1,]}',
    ],
    "fold": [
        b'{"rows":[]}',
        b'{"rows":null}',
        b'{"rows":42}',
        b'{"rows":[{},{"n":3},{"n":null}]}',
        b'{"rows":[{"n":1,"n":2}]}',
        b'{"rows":[{"n":"a"},{"n":"b"}]}',
        b'{"rows":[{"n":1},{"n":"x"},false]}',
        b'{"rows":[false,{"n":2}]}',
        b'{"rows":[false],"rows":[{"n":7}]}',
        br'{"rows":[{"n":9}],"\u0072ows":[]}',
        br'{"rows":[{"n":3,"skip":"\q"}]}',
    ],
    "group": [
        b'{"call_id":null} {}',
        b'{"call_id":false} {"call_id":true}',
        b'{"call_id":1} {"call_id":1.0} {"call_id":"1"}',
        b'{"call_id":0} {"call_id":-0.0} {"call_id":0e2}',
        b'{"call_id":9007199254740993} {"call_id":9007199254740992.0}',
        b'{"call_id":[1,2]} {"call_id":[1.0,2]}',
        b'{"call_id":{"x":1,"y":2}} {"call_id":{"y":2,"x":1}}',
        b'{"call_id":1,"call_id":"b"} {"call_id":"b"}',
        br'{"call_id":1,"\u0063all_id":2} {"call_id":1}',
        b'{"call_id":1} 7',
        br'{"call_id":"a","skip":"\q"}',
    ],
}


def fixtures(family):
    # A valid prefix exposes output order. A broken suffix tests error precedence.
    prefix = {
        "select": b'{"ok":true,"usage":{"total":314,"extra":3}}\n{"ok":false,"usage":{}}\n',
        "path": b'{"usage":{"total":2}}\n{"usage":{"total":1}}\n',
        "indexed": b'{"m":[{"n":314}]}\n',
        "fold": b'{"rows":[{"n":2}]}\n{"rows":[{"n":1}]}\n',
        "group": b'{"call_id":"b"}\n{"call_id":"a"}\n',
    }[family]
    for i, sample in enumerate([b"", b"null", b"false", b"{}", b"1"] + SAMPLES[family]):
        data = sample + b"\n" if sample else b""
        yield f"{i:02}.single", data
        yield f"{i:02}.prefix", prefix + data
        yield f"{i:02}.broken", data + b'{"broken":'


def failure(json_errors, status, category, message, code=None):
    if json_errors:
        diagnostic = dict(kind="diagnostic", file="<stdin>", category=category,
                          message=message, status=status)
        if code:
            diagnostic["code"] = code
        error = json.dumps(diagnostic, separators=(",", ":"))
    elif category == "evaluation" and code is None:
        error = f"jq: error (at <stdin>:1): {message}"
    else:
        error = f"Error: {message}"
    return status, b"", (error + "\n").encode()


def fold_answers(json_errors):
    empty = b'{"rows":[]}\n'
    mixed = b'{"rows":[{"n":1},{"n":"s"},false]}\n'
    map_error = failure(json_errors, 5, "evaluation", 'Cannot index boolean with string ("n")')
    add_error = failure(json_errors, 5, "evaluation", 'cannot calculate 1 + "s"')
    # A bad sibling prevents this record from emitting even a mapper error.
    broken = b'{"rows":[{"n":2}]}\n' + br'{"rows":[{"n":1},{"n":"s"},false],"extra":"\q"}'
    error = (b'{"kind":"diagnostic","line":2,"byte":44,"file":"<stdin>","category":"input",'
             b'"message":"input starting at line 2: invalid string escape at byte 44","status":5,"code":"invalid_input"}\n'
             if json_errors else b'Error: input starting at line 2: invalid string escape at byte 44\n')
    values = (b'{"rows":[{},{"n":3},{"n":null}]}\n{"rows":[{"n":"a"},{"n":"b"}]}\n'
              b'{"rows":[{"n":[1]},{"n":[2,3]}]}\n{"rows":[false],"rows":[{"n":7}]}\n'
              b'{"rows":[false],"rows":{"k":{"n":3}}}\n')
    for variant in ("map", "parenthesized", "identity", "collect", "ordinary"):
        yield "fold", variant, "empty", empty, (1 if json_errors else 0, b"null\n", b"")
        yield "fold", variant, "mixed", mixed, map_error
        yield "fold", variant, "malformed-second", broken, (5, b"2\n", error)
        yield "fold", variant, "values", values, (0, b'3\n"ab"\n[1,2,3]\n7\n3\n', b"")
    yield "fold", "reduce", "empty", empty, (0, b"0\n", b"")
    yield "fold", "reduce", "mixed", mixed, add_error
    rows = b'{"rows":[{"n":1},{"n":3}]}\n'
    for variant in ("shadow-map", "shadow-add"):
        yield "fold", variant, "shadow", rows, (0, b"42\n", b"")
    yield "fold", "multiple", "twice", rows, (0, b"8\n", b"")
    yield "fold", "input", "consume", rows + b"4\n8\n", (0, b"12\n", b"")


def answers(json_errors):
    """Pin both streams and the status independently of the shared evaluator."""
    false_status = 1 if json_errors else 0
    yield "path", "direct", "success", b'{"usage":{"total":314}}\n', (0, b"314\n", b"")
    yield "path", "direct", "false", b'{"usage":{"total":false}}\n', (false_status, b"false\n", b"")
    yield "path", "direct", "null", b'{}\n', (false_status, b"null\n", b"")
    for variant in ("zero", "empty"):
        yield "indexed", variant, "numeric-key", b'{"m":{0:{"n":17},"0":{"n":3}}}', (0, b"17\n", b"")
        yield "indexed", variant, "wrong-type", b'{"m":[7]}', failure(
            json_errors, 5, "evaluation", 'Cannot index number with string ("n")')
    yield "indexed", "zero", "replaced", br'{"m":[{"n":7}],"\u006d":[]}', (0, b"0\n", b"")
    yield "indexed", "empty", "false", b'{"m":[{"n":false}]}', (4 if json_errors else 0, b"", b"")
    yield "indexed", "huge", "miss", b'{"m":[1]}', (4 if json_errors else 0, b"", b"")
    yield "indexed", "huge", "numeric-key", b'{"m":{9223372036854775807:4}}', (0, b"4\n", b"")
    yield "select", "direct", "empty", b'{"ok":false,"n":3}\n', (4 if json_errors else 0, b"", b"")
    yield "fold", "map", "ordered", b'{"rows":[{"n":1},{"n":2}]}\n{"rows":[]}\n', (
        false_status, b"3\nnull\n", b"")
    yield from fold_answers(json_errors)
    mixed = (b'{"call_id":1} {"call_id":1.0} {"call_id":"1"} {"call_id":1}\n'
             b'{"call_id":null} {} {"call_id":7,"call_id":"1"}\n')
    yield "group", "shadow-length", "mixed", mixed, (0, b"99\n", b"")
    yield "group", "shadow-group", "mixed", mixed, (0, b"0\n", b"")
    # Slurp must report the malformed final record before a bad key on line 2.
    broken = b'{"call_id":1}\n7\n{"call_id":'
    error = (b'{"kind":"diagnostic","line":3,"byte":11,"file":"<stdin>","category":"input",'
             b'"message":"input starting at line 3: expected JSON value at byte 11","status":5,"code":"invalid_input"}\n'
             if json_errors else b'jq: parse error: Unfinished JSON term at EOF at line 3, column 11\n')
    for variant in ("count", "quoted", "identity", "tail", "key-identity"):
        yield "group", variant, "mixed", mixed, (0, b"3\n", b"")
        yield "group", variant, "malformed-final", broken, (5, b"", error)

    # Report the evaluation error, then the terminal parse error on the next record.
    data = b'{"usage":{"total":2}}\n{"usage":7}\n{"bad":'
    error = (b'{"kind":"diagnostic","file":"<stdin>","category":"evaluation",'
             b'"message":"Cannot index number with string (\\"total\\")","status":5}\n'
             b'{"kind":"diagnostic","line":3,"byte":7,"file":"<stdin>","category":"input",'
             b'"message":"input starting at line 3: expected JSON value at byte 7","status":5,"code":"invalid_input"}\n'
             if json_errors else b'jq: error (at <stdin>:2): Cannot index number with string ("total")\n'
             b'jq: parse error: Unfinished JSON term at EOF at line 3, column 7\n')
    yield "path", "direct", "evaluation", data, (5, b"2\n", error)
    data = br'{"usage":{"total":1},"skip":"\q"}'
    error = (b'{"kind":"diagnostic","line":1,"byte":30,"file":"<stdin>","category":"input",'
             b'"message":"input starting at line 1: invalid string escape at byte 30","status":5,"code":"invalid_input"}\n'
             if json_errors else b'Error: input starting at line 1: invalid string escape at byte 30\n')
    yield "path", "direct", "malformed", data, (5, b"", error)

    # The second target is valid, but a skipped sibling invalidates its record.
    data = b'{"usage":{"total":314}}\n' + br'{"usage":{"total":1,"skip":"\q"}}'
    error = (b'{"kind":"diagnostic","line":2,"byte":29,"file":"<stdin>","category":"input",'
             b'"message":"input starting at line 2: invalid string escape at byte 29","status":5,"code":"invalid_input"}\n'
             if json_errors else b'Error: input starting at line 2: invalid string escape at byte 29\n')
    for variant in ("pipe", "parenthesized"):
        yield "path", variant, "malformed-second", data, (5, b"314\n", error)


def cases(json_errors):
    yield from answers(json_errors)
    for family in SAMPLES:
        for fixture, data in fixtures(family):
            for variant in QUERIES[family]:
                yield family, variant, fixture, data, None


def group_limit_cases(mode, flags):
    # A whole-record wrapper cannot enforce either limit. Check the CLI directly.
    json_errors = "--json-errors" in flags
    data = b'{"call_id":0}\n{"call_id":1}\n'
    exceeded = failure(json_errors, 5, "evaluation", "streaming group limit exceeded (--max-groups 1)",
                       "group_limit_exceeded")
    for option, value, canonical in [("--max-group-bytes", "1048576", (0, b"2\n", b"")),
                                     ("--max-groups", "1", exceeded)]:
        usage = failure(json_errors, 2, "usage", f"{option} requires -s and a streamable JSON group or distinct count",
                        "unsupported_group_plan")
        group = QUERIES["group"]
        for variant, query, expected in [
            ("count", group["count"], canonical), ("quoted", group["quoted"], canonical),
            # Without parentheses, the last identity is an existing group tail.
            ("trailing-identity", "group_by(.call_id) | length | .", canonical),
            ("identity", group["identity"], usage), ("tail", group["tail"], usage),
            ("key-identity", group["key-identity"], usage),
        ]:
            report = dict(case=f"group.{variant}.{option[2:]}.{mode}",
                          direct=[*flags, "-s", option, value, query])
            yield report, data, expected


def check_group_limit(program, output, report, data, expected):
    actual = run_case(program, report, "direct", data)
    if actual != expected:
        save_failure(program, output, report, data, {"direct": actual}, expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--output", type=Path, default=Path("out/planner"))
    args = parser.parse_args()
    count = exact = 0
    for mode, flags in [("compact", ["-c"]), ("json", ["--json-errors", "-ce"])]:
        statuses = (0, 1, 4, 5) if mode == "json" else (0, 5)
        for family, variant, fixture, data, expected in cases(mode == "json"):
            query = QUERIES[family][variant]
            argv = flags + (["-s"] if family == "group" else [])
            report = dict(case=f"{family}.{variant}.{fixture}.{mode}", fixture=f"{family}.{fixture}",
                          ordinary=[*argv, f"def original: .; original | ({query})"],
                          optimized=[*argv, query])
            compare(args.program, args.output, report, data, statuses, expected)
            count += 1
            exact += expected is not None
        for report, data, expected in group_limit_cases(mode, flags):
            check_group_limit(args.program, args.output, report, data, expected)
    print(f"{count} planner comparisons matched stdout, stderr and status, including {exact} exact answers")
    print("Group limit diagnostics matched in compact and JSON modes")


if __name__ == "__main__":
    main()
