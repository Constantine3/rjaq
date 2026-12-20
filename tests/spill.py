"""Exercise byte-bounded grouping, disk failures and materialized array maps."""

import json
import os
from pathlib import Path
import random
import resource
import signal
import subprocess
import sys
import tempfile


program = sys.argv[1]
count = 0


def run(data, query, *flags, full=False, env=None):
    global count
    count += 1

    def no_space():
        # Simulate a short write and a failed flush without filling a disk.
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (7, 7))

    result = subprocess.run([program, "-cs", *flags, query], input=data, capture_output=True,
                            timeout=15, env=env, preexec_fn=no_space if full else None)
    return result.returncode, result.stdout, result.stderr


def failed(result, code, message):
    if result[:2] != (code, b"") or message not in result[2]:
        raise AssertionError((code, message, result))


def wire(rows):
    return b"".join((json.dumps(row, separators=(",", ":")) + "\n").encode() for row in rows)


def groups(root):
    rng = random.Random(700)
    keys = [None, True, False, 0, -0.0, 1.0, 1, 2**53, 2**53+1, 2**63,
            "雪", "a", [1], [1.0], {"a": 1, "b": 2}, {"b": 2.0, "a": 1}]
    data = wire(dict(k=rng.choice(keys), s=i % 5, n=i, ok=i % 3 == 0) for i in range(201))
    data += (b'{"k":b"a","n":0,"n":1.50}\n{"k":"a","n":3}\n{}\n'
             b'{"k":NaN,"n":8}\n{"k":NaN,"n":9}\n{"k":[NaN]}\n{"k":[NaN]}\n')
    latest = "group_by(.k) | map(max_by(.s) | .n)"
    base = "group_by(.k) | length"
    flags = ["--max-group-bytes", "2048", "--spill-dir", str(root)]
    for query in [
        base, "unique_by(.k) | length", "map(select(.ok) | .k) | unique | length",
        "group_by(.k) | map(length)", "group_by(.k) | map(length) | sum",
        "group_by(.k) | map(min_by(.s) | .n) | reverse",
        "group_by([.k, .s]) | map({key:.[0].k,first:.[0].n,next:.[1].n,n:length})",
        "group_by(.k) | map({k:.[0].k,n:length,total:(map(.n)|add),latest:(max_by(.s)|.n)})",
        latest, latest + " | add", latest + " | length",
    ]:
        for rows in [b"", data, wire([{"k": 1, "n": x} for x in [1e30, 1.0, -1e30, 1.0]] * 31)]:
            expected = run(rows, query)
            result = run(rows, query, *flags)
            if result != expected or expected[0] != 0:
                raise AssertionError((query, expected, result))

    for bad in [data + b'{"k":', data + b'{"k":1,"ignored":"\\q"}', data + b'1\n',
                data + b'1\n{"k":', data + b'{"k":1,"s":100,"n":"bad"}']:
        assert run(bad, latest + " | add", *flags) == run(bad, latest + " | add")
    nested = "group_by(.k) | map(max_by(.s) | {k,code:.status.code})"
    spans = wire(dict(k=i % 7, s=i % 11, status={"code": i, "body": "x" * 8192}) for i in range(120))
    assert run(spans, nested, *flags) == run(spans, nested)
    ties = wire(dict(k=i % 5, s=1, n=i) for i in range(501))
    assert run(ties, latest, *flags, "--max-groups", "5") == (0, b"[500,496,497,498,499]\n", b"")
    failed(run(ties, latest, *flags, "--max-groups", "4"), 5, b"--max-groups")
    failed(run(data, base, *flags, full=True), 2, b"group spill")
    failed(run(data, base, "--max-group-bytes", "1024", "--no-spill"), 5, b"--no-spill")
    failed(run(wire([{"k": "x" * 3000}]), base, *flags), 5, b"projected row")
    failed(run(data, base, *flags, "--spill-dir", str(root / "missing")), 2, b"group spill")
    failed(run(data, base, "--max-group-bytes", "1024", env={**os.environ, "TMPDIR": str(root / "missing")}),
           2, b"group spill")
    # No file is needed for a single run. Unselected payloads do not count.
    small = wire([{"k": 1, "log": "x" * 100_000}])
    assert run(small, base, *flags, "--spill-dir", str(root / "missing")) == (0, b"1\n", b"")
    for invalid in ["0", "-1", "1MiB", "999999999999999999999999"]:
        failed(run(data, base, "--max-group-bytes", invalid), 2, b"--max-group-bytes")
    for extra in [["--spill-dir", str(root)], ["--no-spill"], [*flags, "--no-spill"]]:
        failed(run(data, base, *extra), 2, b"--")
    for q, extra in [(".", []), ("length", []), (base, ["-R"]), (base, ["--stream"])]:
        failed(run(data, q, *flags, *extra), 2, b"--max-group-bytes")
    assert not list(root.iterdir())
    # A second stage can reuse the regular evaluator after the merge.
    otel = Path(__file__).resolve().parents[1] / "examples/ai/otel.jq"
    trace = wire(dict(traceId=t, spanId=str(i), parentSpanId=str(i - 1) if i else "",
                      seq=seq, status={"code": 2 if i == 1 else 1}, name="agent")
                 for seq in [2, 1, 2] for t in range(4) for i in range(40))
    expected = run(trace, otel.read_text())
    assert expected[0] == 0 and expected[2] == b""
    assert all(t["missing_parents"] == 0 and t["errors"] == 1 and len(t["edges"]) == 39
               for t in json.loads(expected[1]))
    assert run(trace, otel.read_text(), *flags) == expected
    assert not list(root.iterdir())


def maps():
    data = wire([{"a": "left", "n": 1}, {"a": "right", "n": 2}, {}, None])
    for query, expected in [
        ("map(.a)", ["left", "right", None, None]),
        ("map({a, x:.a, x:.n})", [{"a": "left", "x": 1}, {"a": "right", "x": 2},
                                  {"a": None, "x": None}, {"a": None, "x": None}]),
        ("map(select(.a != null and .n > 1))", [{"a": "right", "n": 2}]),
        ("def select(f): 7; map(select(.n == 1))", [7] * 4),
        ("def length: 9; map(select((.a | length) == 9)) | map(.n)", [1, 2, None, None]),
        ("def not: false; map(select(.a | not))", []),
    ]:
        assert run(data, query) == (0, wire([expected]), b""), query
    join = 'map(.a as $p | select(($ids | index($p)) == null)) | map(.a)'
    for prefix, rows, query, expected in [
        ('["left", "left"] as $ids | ', ["left", "right"], join, ["right"]),
        ('["left"] as $ids | ', ["left", "right"], join.replace("==", "!="), ["left"]),
        ('["left"] as $ids | ', ["left", "right", None], join, ["right", None]),
        ('[1,2,3] as $ids | ', [[1, 2], [2, 1]], join, [[2, 1]]),
        ('def index(x): null; ["a"] as $ids | ', ["a"], join, ["a"]),
        ('def select(x): .; ["a"] as $ids | ', ["a"], join, ["a"]),
        ('["b"] as $ids | ', ["a"], join.replace("$p", "$ids"), []),
    ]:
        result = run(wire({"a": x} for x in rows), prefix + query)
        assert result == (0, wire([expected]), b""), (prefix, query, result)
    assert run(b'{"x":2}\n1\n', "map(.x?)") == (0, b"[2]\n", b"")
    failed(run(b'{"x":2}\n1\n', "map(.x)"), 5, b"index")


with tempfile.TemporaryDirectory(prefix="rjaq-spill-") as temp:
    groups(Path(temp))
maps()
print(f"Spill and map regressions passed ({count} CLI runs)")
