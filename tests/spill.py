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


def run(data, query, *flags, file_limit=None, env=None):
    global count
    count += 1

    def no_space():
        # Simulate a short write and a failed flush without filling a disk.
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (file_limit, file_limit))

    result = subprocess.run([program, "-cs", *flags, query], input=data, capture_output=True,
                            timeout=15, env=env, preexec_fn=no_space if file_limit is not None else None)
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
    failed(run(data, base, *flags, file_limit=7), 2, b"group spill")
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


def nested_and_output(root):
    flags = ["--max-group-bytes", "2048", "--spill-dir", str(root)]
    rows = wire(dict(parent=i % 2, child=(i * 647) % 307, seq=i % 5, n=i) for i in range(1301))
    cases = [
        "group_by(.parent) | map(group_by(.child) | length)",
        "group_by(.parent) | map(map(select(.n>2) | .child) | unique | length)",
        "group_by(.parent) | map(group_by(.child) | map(max_by(.seq) | .n) | add)",
        "group_by(.parent) | map({p:.[0].parent,c:(group_by(.child) | map({id:.[0].child,n:length}))})",
        "group_by(.parent) | map(group_by(.child) | map(group_by(.seq) | map(length)))",
        "group_by(.parent) | map({x:length,x:(group_by(.child) | map(length))})",
        "group_by(.parent) | map({n:length,a:(unique_by(.child) | length),b:(group_by(.seq)|map(length))})",
    ]
    for query in cases:
        expected = run(rows, "def ordinary: .; ordinary | (" + query + ")")
        assert expected[0] == 0, (query, expected[2])
        assert run(rows, query, *flags) == expected, query
    for opt in [[], ["-S"], ["-C"], ["-j"], ["--raw-output0"], ["-r"], ["--indent", "3"]]:
        for query in [cases[3], cases[4] + " | .[]", "group_by(.n) | map(.[0].child) | .[]"]:
            args = ["-s", *opt, query]
            ref = subprocess.run([program, *args], input=rows, capture_output=True, check=True, timeout=15)
            got = subprocess.run([program, *flags, *args], input=rows, capture_output=True, timeout=15)
            assert (got.returncode, got.stdout, got.stderr) == (0, ref.stdout, b""), (query, opt, got.stderr)
    # The only disk I/O here is output staging. The sort fits comfortably.
    large = ["-s", "--indent", "4096", "--max-group-bytes", "1024"]
    query = "group_by(.) | map(length)"
    for opts, code, message in [(["--no-spill"], 5, b"group output"),
                                (["--spill-dir", str(root / "missing")], 2, b"group spill")]:
        proc = subprocess.run([program, *large, *opts, query], input=b"1 2", capture_output=True)
        failed((proc.returncode, proc.stdout, proc.stderr), code, message)
    for data, status in [(b"", 4), (b"null", 1), (b"false", 1), (b"1", 0)]:
        q = "group_by(.) | map(.[0]) | .[]"
        expected = run(data, q, "-e")
        assert expected[0] == status and run(data, q, *flags, "-e") == expected
    # The final projection fails after more than one output buffer. No
    # bytes from previous groups may have escaped to the caller.
    data = wire(dict(k=i, v={"n": i}) for i in range(1200)) + b'{"k":1200,"v":1}\n'
    for suffix in ["", " | .[]"]:
        failed(run(data, "group_by(.k) | map(.[0].v.n)" + suffix, *flags), 5, b"index")
    assert not list(root.iterdir())


def shared_budget(root):
    data = b"1 2 3 4"
    # Calibrate the exact size of four sort slots on this build. The
    # distinct-count plan uses the same slots and has no staged array.
    lo, hi = 0, 4096
    while hi - lo > 1:
        n = (lo + hi) // 2
        result = run(data, "group_by(.) | length", "--max-group-bytes", str(n), "--no-spill")
        if result[0]:
            failed(result, 5, b"group buffer")
            lo = n
        else:
            assert result[1:] == (b"4\n", b"")
            hi = n
    slots = hi
    # The outer vector remains allocated while earlier groups emit values.
    # Each individual buffer fits. Together they must spill or fail cleanly.
    one = "group_by(.) | map(group_by(.) | length)"
    two = "group_by(.) | map({a:(unique_by(.)|length),b:(group_by(.)|length)})"
    cases = [(data, "group_by(.) | map(length)", slots, b"group output"),
             (data, one, slots, b"group buffer"),
             (b"1 1 1 1", two, slots * 2, b"group buffer")]
    assert run(b"1 1 1 1", one, "--no-spill", "--max-group-bytes", str(slots * 2)) == (0, b"[1]\n", b"")
    for rows, query, budget, error in cases:
        args = ["--max-group-bytes", str(budget)]
        expected = run(rows, query)
        assert expected[0] == 0
        failed(run(rows, query, *args, "--no-spill"), 5, error)
        failed(run(rows, query, *args, "--spill-dir", str(root / "missing")), 2, b"group spill")
        assert run(rows, query, *args, "--spill-dir", str(root)) == expected
        assert run(rows, query, "--max-group-bytes", str(slots * 4), "--no-spill") == expected
    # These groups recycle reservations many times while output grows.
    # Check mixed positional projections across multi-pass sorted runs.
    rows = wire(dict(k=i % 79, v=i if i % 3 else "s", seq=i % 5) for i in range(2200))
    for query in [
        "group_by(.k) | map({a:(group_by(.v)|length),b:(group_by(.seq)|map(.[1].v))})",
        "group_by(.k) | map(group_by(.seq) | map(group_by(.v) | length)) | .[]",
        "group_by(.k) | map(.[1].v)",
        "unique_by(.seq) | length",
    ]:
        expected = run(rows, "def ordinary: .; ordinary | (" + query + ")")
        assert expected[0] == 0
        for limit in (1024, 2048, 16384):
            assert run(rows, query, "--max-group-bytes", str(limit), "--spill-dir", str(root)) == expected
    assert not list(root.iterdir())


def measured(rows, query, limit, *flags, root=None, error=False):
    args = ["--max-group-bytes", str(limit), "--group-stats", *flags]
    if root is not None and "--no-spill" not in flags:
        args.extend(["--spill-dir", str(root)])
    actual = run(rows, query, *args)
    ref = run(rows, "def ordinary: .; ordinary | (" + query + ")", *(f for f in flags if f != "--no-spill"))
    if error:
        assert ref[:2] == (5, b"") and actual == ref, (ref, actual)
        return
    assert actual[:2] == ref[:2] and ref[0] == 0 and not ref[2], (query, limit, actual[2][:300], ref[2][:200])
    stats = json.loads(actual[2])
    assert stats["limit_bytes"] == limit and stats["output_bytes"] == len(actual[1])
    assert 0 <= stats["peak_bytes"] <= limit
    for metric in ("merge", "accumulator", "pipeline", "output"):
        assert 0 <= stats[f"peak_{metric}_bytes"] <= stats["peak_bytes"], stats
    return stats


def filtered_groups(root):
    prefix = "map(select(.p.ok)) | group_by(.k.v) | "
    rows = wire(dict(k={"v": i % 53} if i % 3 else 0, p={"ok": i % 3 != 0},
                     idx=i, score=i % 7, ignored="x" * 5000) for i in range(503))
    for body in ("length", "map(length)", "map({key:.[0].k.v,n:length}) | .[]",
                 "map(max_by(.score) | .idx)", "map({first:.[0].idx,last:.[1].idx}) | reverse"):
        q = prefix + body
        stats = measured(rows, q, 8192, root=root)
        assert stats["input_rows"] == 503 and stats["group_count"] == 53, stats
        assert stats["spill_bytes"] > 0 and not list(root.iterdir()), stats
        assert run(rows, q) == run(rows, "def ordinary: .; ordinary | (" + q + ")")
    q = prefix + "map(length)"
    first = b'{"p":{"ok":true},"k":2}\n'
    for suffix in (b"", b'{"p":"bad"}\n', b'{"p":"bad"}\n{"ignored":"\\q"}\n'):
        measured(first + suffix, q, 2048, root=root, error=True)
    rejected = wire(dict(k=i, p={"ok": False}) for i in range(300))
    assert run(rejected, q, "--max-groups", "1") == (0, b"[]\n", b"")
    failed(run(rows, q, "--max-groups", "52"), 5, b"--max-groups")
    failed(run(rows, q, "--max-group-bytes", "2048", "--no-spill"), 5, b"--no-spill")
    assert not list(root.iterdir())


def grouped_sum_projection(root):
    query = "group_by(.run) | map(map(.response.usage.total_tokens) | add)"
    blob = "x" * 8192

    def row(n, depth):
        usage = {"total_tokens": n}
        response = {"usage": usage}
        record = {"run": 1, "response": response}
        (record, response, usage)[depth]["body"] = blob
        return record

    duplicate = (br'{"run":2,"run":1,"response":true,"respon\u0073e":{"usage":0,"usage":'
                 br'{"total_tokens":1,"total_tokens":2}}}' + b"\n")
    for extra in ([], ["--no-spill"]):
        flags = ["--json-errors", "--max-group-bytes", "4096", "--group-stats", *extra]
        if not extra:
            flags.extend(["--spill-dir", str(root)])
        for depth in range(3):
            rows = wire([row(2, depth), row(3, depth)])
            code, output, err = run(rows, query, *flags)
            assert (code, output) == (0, b"[5]\n"), err
            stats = json.loads(err)
            assert (stats["input_rows"], stats["group_count"], stats["spill_bytes"]) == (2, 1, 0)
            assert stats["limit_bytes"] == 4096 and 0 < stats["peak_bytes"] <= 4096
        assert run(duplicate + wire([row(3, 2)]), query, *flags)[:2] == (0, b"[5]\n")
        for data in [wire([{"run": blob}]), wire([row(blob, 0)])]:
            code, output, err = run(data, query, *flags)
            assert (code, output, json.loads(err)["code"]) == (5, b"", "group_budget_exceeded")
        bad = b'{"run":1,"response":{"usage":true}}\n'
        failed(run(bad, query, *flags), 5, b"Cannot index")
        for data in [br'{"response":{"usage":{"body":"\q"}}}', bad + b'{"run":[1,]}']:
            code, output, err = run(data, query, *flags)
            assert (code, output, json.loads(err)["code"]) == (5, b"", "invalid_input")
    assert not list(root.iterdir())


def staged_errors(root):
    query = "group_by(.k) | map(map(.v) | add)"

    def check(rows, limit, message, *flags, code=None, status=5, expr=query):
        for mode in ([], ["--json-errors"]):
            result = run(rows, expr, "--max-group-bytes", str(limit), "--group-stats", *flags, *mode,
                         env={**os.environ, "TMPDIR": str(root)})
            assert result[:2] == (status, b""), result
            assert not list(root.iterdir())
            # No partial results or successful statistics on either error path.
            if mode:
                event = json.loads(result[2])
                category = "io" if status == 2 else "evaluation"
                assert (event["status"], event["category"]) == (status, category), event
                assert event.get("code") == code and ("code" in event) == (code is not None), event
                label = f"jq: error (at <stdin>:{len(rows.splitlines())})" if status == 5 and not code else "Error"
                assert plain == f"{label}: {event['message']}\n".encode(), plain
            else:
                plain = result[2]
                assert message in plain and len(plain.splitlines()) == 1, plain

    bad = wire([dict(k=1, v=False)])
    for value, count, kind in [([1, 2, 3, 4], 6, "array"), ("x" * 128, 16, "string")]:
        prefix = wire(dict(k=1, v=value) for _ in range(count))
        check(wire([dict(k=1, v=value)]) + bad, 1024, b"cannot calculate")
        check(prefix + bad, 1 << 20, b"cannot calculate")
        check(prefix + bad, 1024, f"cannot calculate {kind} + boolean".encode())
        for suffix in (None, value):
            for mode in ([], ["--json-errors"]):
                rows = prefix + wire([dict(k=1, v=suffix)])
                stats = measured(rows, query, 1024, *mode, root=root)
                assert stats["spill_bytes"] > 0 and not list(root.iterdir())
        check(prefix, 1024, b"--no-spill", "--no-spill", code="spill_disabled")
    check(wire([dict(k=1, v="x" * 2048)]), 1024, b"projected row", code="group_budget_exceeded")

    # Raw string bytes can join a string in memory. An explicit byte
    # string is a different operand even when it contains the same byte.
    chunk = "x" * 128
    prefix = wire(dict(k=1, v=chunk) for _ in range(5))
    raw = prefix + b'{"k":1,"v":"\xff"}\n'
    binary = prefix + b'{"k":1,"v":b"\\xff"}\n'
    check(raw, 1024, b"mixed group accumulator", code="group_budget_exceeded")
    check(binary, 1024, b"cannot calculate string + byte string")
    check(binary, 1 << 20, b"cannot calculate")
    for mode in ([], ["--json-errors"]):
        assert run(raw, query, *mode) == (0, b'["' + b"x" * 640 + b'\xff"]\n', b"")
        measured(raw, query, 1 << 20, *mode, root=root)
        assert not list(root.iterdir())

    # The outer map must finish before .[] can emit any raw string.
    each = query + " | .[]"
    two = wire([dict(k=1, v="\0"), dict(k=2, v="x"), dict(k=2, v=False)])
    early = wire(dict(k=1, v=v) for v in ["\0" + chunk] + [chunk] * 4)
    late = prefix + wire([dict(k=1, v="\0")])
    indexed = wire([dict(k=1, v=dict(s="\0")), dict(k=2, v=False)])
    third = wire([dict(k=1, v="\0"), dict(k=2), dict(k=3)])
    for limit, policy in ((1024, []), (1 << 20, ["--no-spill"])):
        check(indexed, limit, b'Cannot index boolean with string ("s")', "--raw-output0", *policy,
              expr="group_by(.k) | map(.[0].v.s) | .[]")
        check(third, limit, b"--max-groups 2", "--raw-output0", "--max-groups", "2", *policy,
              expr="group_by(.k) | map(.[0].v) | .[]", code="group_limit_exceeded")
        for rows in (two, early + bad, late + bad):
            check(rows, limit, b"cannot calculate", "--raw-output0", expr=each)
        for rows in (early, late):
            check(rows, limit, b"NUL in --raw-output0 string", "--raw-output0", status=2, expr=each)
        flags = ["--raw-output0", "--max-group-bytes", str(limit), "--spill-dir", str(root)]
        assert run(prefix, each, *flags) == (0, b"x" * 640 + b"\0", b"")
        assert run(late, each, *flags, "-a") == (0, b'"' + b"x" * 640 + b'\\u0000"\0', b"")
        assert not list(root.iterdir())
    # A real resource failure still wins, even after a NUL in the prefix.
    check(early + b'{"k":1,"v":"\xff"}\n', 1024, b"mixed group accumulator", "--raw-output0",
          code="group_budget_exceeded", expr=each)
    check(early + bad, 1024, b"--no-spill", "--raw-output0", "--no-spill", code="spill_disabled", expr=each)
    check(early + bad, 1024, b"group spill", "--raw-output0", "--spill-dir", str(root / "missing"),
          code="spill_io_error", status=2, expr=each)


def direct_counts(root):
    query = "group_by(.status) | map(length)"
    rows = b'{"status":"ok"}\n{"status":"err"}\n{"status":"ok"}\n' * 10000
    missing = str(root / "missing")
    for policy in [("--spill-dir", missing), ("--no-spill",)]:
        result = run(rows, query, "--max-group-bytes", "65536", "--group-stats", *policy)
        assert result[:2] == (0, b"[10000,20000]\n"), result
        stats = json.loads(result[2])
        assert (stats["input_rows"], stats["group_count"], stats["output_rows"]) == (30000, 2, 1)
        assert 0 < stats["peak_bytes"] <= stats["limit_bytes"] == 65536
        assert stats["spill_bytes"] == stats["merge_write_bytes"] == stats["merge_passes"] == 0
        assert stats["peak_pipeline_bytes"] == 0 and not stats["materialized"]

    # Preserve the original reporting workload as a resident counter check.
    counts = "group_by(.) | map(length)"
    measured(wire(range(128)) * 512, counts, 65536, "--no-spill")

    # At the minimum index size six distinct keys can retain counts.
    # The next key drops the index. Revisit all six across the spill.
    six = wire(range(6)) * 64
    assert measured(six, counts, 2048, "--no-spill")["group_count"] == 6
    failed(run(six, counts, "--max-group-bytes", "2047", "--no-spill"), 5, b"group buffer")
    seven = six + wire(range(7)) * 64
    assert measured(seven, counts, 2048, root=root)["spill_bytes"] > 0
    failed(run(seven, counts, "--max-group-bytes", "2048", "--no-spill"), 5, b"group buffer")

    count_index_boundary(root, "group_by(.k)|map(length)")

    # A child sort also receives a first-stage budget. Leave room for
    # the outer run and half the child, but not the whole nested sort.
    same = b"1 " * 128
    outer = measured(same, "group_by(.) | length", 65536)["peak_bytes"]
    nested = "group_by(.) | map(group_by(.) | map(length))"
    assert measured(same, nested, outer * 3 // 2, root=root)["spill_bytes"] > 0
    for other in (counts + " | sum", counts + " | reverse", "group_by(.) | map(map(.) | length)"):
        failed(run(same, other, "--max-group-bytes", "4096", "--no-spill"), 5, b"group buffer")

    # Include null for a missing path, distinguish it from false and
    # preserve the last repeated member before grouping a compound key.
    paths = b'{}\n{"s":{"k":false}}\n{"s":{"k":1,"k":null}}\n{"n":2}\n'
    stats = measured(paths * 80, "group_by([.s.k,.n]) | map(length)", 65536, "--no-spill")
    assert stats["group_count"] == 3
    for query in ("group_by(.s?.k) | map(length)", "group_by(.s) | map(length?)"):
        result = run(paths, query, "--max-group-bytes", "65536", "--json-errors")
        assert result[:2] == (2, b"") and json.loads(result[2])["code"] == "unsupported_group_plan"

    # Equal numeric spellings, byte strings and reordered objects share
    # counts. A NaN releases the index, even when nested inside a key.
    keys = wire([None, False, True, 0, -0.0, 1, 1.0, 2**53, 2**53+1, 2**63,
                 "a", "雪", [1], [1.0], {"b": 2, "a": 1}, {"a": 1.0, "b": 2}]) + b'b"a"\n'
    measured(keys * 100, counts, 65536, "--no-spill")
    measured(keys * 100 + b'[NaN]\nNaN\n[NaN]\n' + keys, counts, 65536, "--no-spill")

    # Overflow the table, cross several runs and revisit the counted prefix.
    many = b"1 1.0 2\n" * 200 + wire(range(1200)) + b"2 1.0\n"
    stats = measured(many, counts, 4096, root=root)
    exact = run(many, counts, "--max-group-bytes", "4096", "--max-groups", "1200")
    assert exact == run(many, counts)
    assert stats["input_rows"] == 1802 and stats["group_count"] == 1200
    assert stats["merge_passes"] >= 2 and stats["merge_write_bytes"] > 0
    failed(run(many, counts, "--max-group-bytes", "4096", file_limit=7), 2, b"group spill")

    def diagnostic(data, expected, *flags):
        status, output, err = run(data, counts, "--max-group-bytes", "4096", "--json-errors",
                                  "--group-stats", *flags)
        assert status == (2 if expected == "spill_io_error" else 5) and not output
        assert json.loads(err)["code"] == expected, err

    diagnostic(many, "group_limit_exceeded", "--max-groups", "1199")
    diagnostic(many, "spill_disabled", "--no-spill")
    diagnostic(many, "spill_io_error", "--spill-dir", missing)
    diagnostic(many + b"[1,]", "invalid_input", "--no-spill")
    diagnostic(b"1 1.0 2\n" * 200, "group_limit_exceeded", "--max-groups", "1")
    assert not list(root.iterdir())


def conditional_count_limits(root, query):
    # Increasing the limit can keep the sorter resident, leaving a single
    # tally's worth of room for the reduction and its staged output.
    env = {**os.environ, "TMPDIR": str(root)}
    flags = ["--json-errors", "--group-stats", "--max-group-bytes"]

    def check(rows, expected, limit, *policy):
        status, out, err = run(wire(rows), query, *flags, str(limit), *policy, env=env)
        assert (status, out) == (0, wire([expected])), (limit, policy, err)
        stats = json.loads(err)
        assert (stats["input_rows"], stats["group_count"], stats["output_rows"]) == (
            len(rows), len(expected), 1)
        assert stats["output_bytes"] == len(out)
        assert 0 < stats["peak_accumulator_bytes"] <= stats["peak_bytes"] <= stats["limit_bytes"] == limit
        assert not stats["materialized"] and not list(root.iterdir())
        if "--no-spill" in policy:
            assert stats["spill_bytes"] == stats["merge_write_bytes"] == stats["merge_passes"] == 0

    # A larger budget can admit a spare sort slot when the last key arrives.
    three = [dict(k=i) for i in range(3)]
    for limit in range(314, 387):
        check(three, [dict(id=i, n=1, t=0) for i in range(3)], limit, "--no-spill")
    for limit in (487, 488):
        check([dict(k=i) for i in (0, 1, 2, 0, 1)],
              [dict(id=i, n=n, t=0) for i, n in enumerate((2, 2, 1))], limit, "--no-spill")

    # At 560 bytes the fifth row reserves seven slots. Drop only the unused
    # seventh slot so the pending sixth key can own its string.
    for limit in (559, 560, 561):
        check([dict(k=i) for i in (0, 1, 0, 1, 0, "x")],
              [dict(id=i, n=n, t=0) for i, n in ((0, 3), (1, 2), ("x", 1))], limit, "--no-spill")

    for n, low, high in [(3, 345, 349), (5, 415, 423), (17, 2287, 2307)]:
        rows = [dict(k=i) for i in range(n)]
        expected = [dict(id=i, n=1, t=0) for i in range(n)]
        for limit in range(low, high + 1):
            check(rows, expected, limit)
            check(rows, expected, limit, "--spill-dir", str(root))
    check([dict(k=i, ok=i % 2 == 0) for i in reversed(range(5))],
          [dict(id=i, n=1, t=int(i % 2 == 0)) for i in range(5)], 416)

    # The first result spills, and the second sits in the writer. The last
    # key needs that space. With 1470 bytes it is too large even without it.
    def wide(width):
        return [dict(k=k) for k in ("a" * 1450, "b", "z" * width)]

    rows = wide(1455)
    check(rows, [dict(id=r["k"], n=1, t=0) for r in rows], 1600)

    dest = root / "out.json"
    dest.write_bytes(b"original\n")

    def reject(data, limit, status, code, *policy, file_limit=None):
        result = run(data, query, *flags, str(limit), *policy, "-o", str(dest),
                     env=env, file_limit=file_limit)
        event = json.loads(result[2])
        assert result[:2] == (status, b"") and event["code"] == code, result
        if code == "invalid_input":
            assert (event["line"], event["byte"]) == (data.count(b"\n"), 3)
        assert dest.read_bytes() == b"original\n" and list(root.iterdir()) == [dest]

    data = wire(dict(k=i) for i in range(5))
    missing = str(root / "missing")
    reject(data, 71, 5, "group_budget_exceeded")
    reject(data, 415, 5, "spill_disabled", "--no-spill")
    for limit in (416, 422):
        reject(data, limit, 5, "group_budget_exceeded", "--no-spill")
    for limit in (314, 343, 344, 385, 386):
        reject(wire(three) + b'[1,]\n', limit, 5, "invalid_input", "--no-spill")
    reject(data, 416, 5, "group_limit_exceeded", "--max-groups", "2")
    reject(data, 416, 2, "spill_io_error", "--spill-dir", missing)
    # At 415 the sorter spills before reaching the malformed suffix.
    malformed = data + b'[1,]\n'
    reject(malformed, 415, 2, "spill_io_error", "--spill-dir", missing)
    for limit in (416, 422):
        reject(malformed, limit, 5, "invalid_input", "--spill-dir", missing)
    # Allow the first 1472 bytes but cut the 23-byte buffered record short.
    reject(wire(rows), 1600, 2, "spill_io_error", file_limit=1479)
    reject(wire(wide(1470)), 1600, 5, "group_budget_exceeded", file_limit=1479)
    dest.unlink()


def conditional_counts(root):
    query = ("group_by(.model) | map({model:.[0].model,attempts:length,"
             "solved:(map(select(.resolved))|length)})")
    rows = wire(dict(model="z" if i % 2 else "a", resolved=i % 3 == 0) for i in range(2048))
    missing = str(root / "missing")
    for policy in [(), ("--no-spill",), ("--spill-dir", missing)]:
        status, out, err = run(rows, query, "--max-group-bytes", "65536",
                               "--group-stats", "--json-errors", *policy)
        assert status == 0 and out == (b'[{"model":"a","attempts":1024,"solved":342},'
                                       b'{"model":"z","attempts":1024,"solved":341}]\n')
        stats = json.loads(err)
        assert (stats["input_rows"], stats["group_count"], stats["output_rows"]) == (2048, 2, 1)
        assert 0 < stats["peak_accumulator_bytes"] <= stats["peak_bytes"] <= 65536
        assert stats["spill_bytes"] == stats["merge_passes"] == stats["merge_write_bytes"] == 0
    q = "group_by(.k)|map({id:.[0].k,n:length,t:(map(select(.ok))|length)})"
    count_index_boundary(root, q)
    truth = wire(dict(k="x", ok=x) for x in [None, False, True, 0, "", [], {}])
    truth += b'{"k":"x"}\n{"k":"bad","k":"x","ok":false,"ok":0}\n'
    assert run(truth * 256, q, "--max-group-bytes", "65536", "--no-spill") == (
        0, b'[{"id":"x","n":2304,"t":1536}]\n', b"")
    # Preserve the first spelling in each group and the last repeated field.
    keys = b'{}\nnull\n{"k":1.00}\n{"k":1,"ok":0}\n{"k":-0.0}\n{"k":0}\n'
    keys += wire(dict(k=k, ok=True) for k in [False, True, "x", [1], [1.0], {"b": 1, "a": 2}])
    for variant in [q, q.replace("t:", "id:")]:
        measured(b"", variant, 1024)
        measured(keys * 80, variant, 65536, "--no-spill")
        measured(keys * 80, variant, 1024, "-S", root=root)
    measured(keys + b"1\n", q, 4096, "--json-errors", error=True)
    for other in [q.replace(".[0].k", ".[0].ok"), q.replace(".ok", ".ok == true"), q + "|reverse"]:
        failed(run(truth * 256, other, "--max-group-bytes", "65536", "--no-spill"), 5, b"group buffer")

    # The smallest optional index admits six keys. Stay within the
    # limit for integer keys even while the final count pair is live.
    six = wire(dict(k=i, ok=i % 2) for i in range(6)) * 64
    assert measured(six, q, 2048, "--no-spill")["peak_accumulator_bytes"] > 0
    failed(run(six, q, "--max-group-bytes", "2047", "--no-spill"), 5, b"group buffer")

    conditional_count_limits(root, q)

    # The first two keys have partial counts when the table fills. Revisit
    # both after several runs, including a different numeric spelling.
    prefix = b'{"k":1.00,"ok":0}\n{"k":2,"ok":false}\n' * 100
    many = prefix + wire(dict(k=i, ok=i % 3 == 0) for i in range(1200))
    many += b'{"k":1,"ok":true}\n{"k":2,"ok":true}\n'
    for limit in (1024, 4096):
        stats = measured(many, q, limit, root=root)
        assert stats["input_rows"] == 1402 and stats["group_count"] == 1200
        assert stats["merge_passes"] >= 2 and stats["merge_write_bytes"] > 0
    flags = ["--max-group-bytes", "4096", "--json-errors"]
    assert run(many, q, *flags, "--max-groups", "1200") == run(many, q)
    failed(run(many, q, *flags, file_limit=7), 2, b"spill_io_error")
    for data, extra, status, code in [
        (many, ["--max-groups", "1199"], 5, "group_limit_exceeded"),
        (many, ["--no-spill"], 5, "spill_disabled"),
        (many, ["--spill-dir", missing], 2, "spill_io_error"),
        (many + b"[1,]", ["--no-spill"], 5, "invalid_input"),
    ]:
        rc, out, err = run(data, q, *flags, "--group-stats", *extra)
        assert rc == status and not out and json.loads(err)["code"] == code, err
    assert not list(root.iterdir())


def count_index_boundary(root, query):
    # The repeated keys still count in place at the limit. One new key
    # drops the index, so all following rows must survive the spill.
    for limit, last in [(2304, 7), (2816, 9)]:
        for keys in (last, last + 1):
            rows = wire(dict(k=i, ok=(i + j) % 3 == 0) for j in range(64) for i in reversed(range(keys)))
            if keys == last:
                stats = measured(rows, query, limit, "--json-errors", "--no-spill")
                assert stats["spill_bytes"] == 0
            else:
                result = run(rows, query, "--max-group-bytes", str(limit), "--json-errors",
                             "--group-stats", "--no-spill")
                assert result[:2] == (5, b"") and json.loads(result[2])["code"] == "spill_disabled", result
                stats = measured(rows, query, limit, "--json-errors", root=root)
                assert stats["spill_bytes"] > 0
            assert (stats["input_rows"], stats["group_count"], stats["output_rows"]) == (keys * 64, keys, 1)
            assert not list(root.iterdir())


def accounting(root):
    failed(run(b"1", "group_by(.)|length", "--group-stats"), 2, b"--max-group-bytes")
    stats = measured(b"1 2 1", "group_by(.) | map(length)", 4096, "--no-spill")
    assert stats["spill_bytes"] == stats["merge_passes"] == stats["peak_merge_bytes"] == 0
    assert stats["peak_output_bytes"] >= len(b"[2,1]\n") and not stats["materialized"]
    # Count the input and the final merge, never the intermediate runs.
    rows = b"1 2 1\n" * 64
    for limit in (1024, 65536):
        for tail, emitted in [("", 1), (" | .[]", 2), (" | group_by(.) | map(length)", 1)]:
            stats = measured(rows, "group_by(.) | map(length)" + tail, limit, root=root)
            assert (stats["spill_bytes"] > 0) == (limit == 1024), stats
            assert (stats["file"], stats["plan"]) == ("<stdin>", "aggregate")
            assert (stats["input_rows"], stats["group_count"], stats["output_rows"]) == (192, 2, emitted)
    # The current target stores a projected row in 72 bytes. Two runs
    # of distinct integers write a tag and eight bytes per key exactly once.
    unit = measured(b"1", "group_by(.) | length", 4096)["peak_bytes"]
    for n, passes, written in [(2, 1, 2), (9, 2, 9 + 8), (65, 3, 65 + 64 + 64)]:
        stats = measured(wire(range(n)), "group_by(.) | length", unit)
        assert stats["merge_passes"] == passes and stats["spill_bytes"] == 9 * written, stats
        assert stats["peak_merge_bytes"] > 0 and stats["peak_output_bytes"] == 0

    # A deferred failure is diagnostic text. A full sort must not
    # replace the type error with an accumulator limit error.
    bad = "group_by(.) | map({id:.[0]}) | reduce .[] as $i (0; . + $i)"
    ref = run(wire(range(7)), bad)
    failed(ref, 5, b"cannot calculate")
    assert run(wire(range(7)), bad, "--max-group-bytes", str(unit * 7)) == ref

    # Wide keys do not fit in the lookahead cache. The stable merge
    # must reread a parked key without consuming its payload.
    data = wire(dict(k=("x" * 90) + str(i % 17), n=i, s=i % 3) for i in range(400))
    q = "group_by(.k) | map(max_by(.s) | .n)"
    stats = measured(data, q, 512)
    assert stats["peak_accumulator_bytes"] >= 91 and stats["merge_passes"] >= 2
    # Compact integer pairs and ordinary projected rows can alternate
    # within one key, including ties and different numeric representations.
    data = b'{"k":1.0,"v":1,"s":4}{"k":1,"v":2,"s":4}{"k":2,"v":"s","s":3}{"k":2,"v":9,"s":1}' * 128
    for expr in ("{id:.[0].k,n:(max_by(.s)|.v)}", "{id:.[0].v,n:(min_by(.s)|.v)}"):
        measured(data, "group_by(.k) | map(" + expr + ")", 1024)
    # Multiple stages share capacity.
    data = wire(dict(k=i % 601, s=i % 7, n=i % 29) for i in range(1920))
    for suffix in ["group_by(.) | map(length)", "group_by(.) | map(length) | reverse",
                   "group_by(.) | map(length) | group_by(.) | length",
                   "map(select(. > 12)) | length", "reduce .[] as $i (0; . + $i)",
                   "map(select(. > 12) | {size:.})", "map(select(. > 12)) | .[]",
                   "reverse", "group_by(.) | map(.[0]) | .[]"]:
        stats = measured(data, q + " | " + suffix, 2048)
        assert not stats["materialized"] and stats["spill_bytes"] > 0
        if suffix.startswith("group_by") or suffix == "reverse":
            assert stats["peak_pipeline_bytes"] > 0
    for suffix in ("map(select(. > 12))", "map({k:.}) | .[]"):
        measured(data, q + " | " + suffix, 2048, "-S")
    stats = measured(data, q + " | sort", 2048)
    assert stats["materialized"] and stats["peak_pipeline_bytes"] > 0
    for end in ("reverse", "group_by(.) | map(length)"):
        failed(run(b"1 2 3 4 5", "group_by(.) | map(.[0]) | " + end,
                   "--max-group-bytes", str(unit * 5), "--no-spill"), 5, b"--no-spill")

    # A previous reversed result must release its buffer before a child
    # sorter starts projecting groups of non-integer keys.
    rows = wire(dict(k=i % 3, g=[i % 17], n=i) for i in range(240))
    q = "group_by(.k) | map(group_by(.g) | map(max_by(.n) | .n)) | reverse"
    measured(rows, q, 2048, "-S")
    # Single-group string and array concatenation can drain complete
    # prefixes into the output transaction. No unbounded accumulator.
    q = "group_by(.k) | map(map(.v) | add)"
    for pieces in [["雪\n\"\\x" * 16, None, "z" * 100], [[1, 2, "雪"], None, [4, {"b": 3, "a": 2}]]]:
        rows = wire(dict(k=k, v=v) for _ in range(64) for k in (1, 2) for v in pieces)
        for extra in ([], ["-C"], ["-S"], ["-r"], ["-j"], ["--raw-output0"]):
            stats = measured(rows, q + (" | .[]" if extra else ""), 2048, *extra)
            assert stats["peak_accumulator_bytes"] > 0 and stats["spill_bytes"] >= stats["output_bytes"]
        failed(run(rows + b'{"k":3,"v":1}{"k":3,"v":"x"}', q,
                   "--max-group-bytes", "2048"), 5, b"cannot")
    rows = wire(dict(k=1, v={"key" + str(i): i}) for i in range(100))
    failed(run(rows, q, "--max-group-bytes", "2048"), 5, b"group accumulator")
    failed(run(rows, "group_by(.k) | map(.[0].k)", "--max-group-bytes", "1024",
               "--group-stats", file_limit=7), 2, b"group spill")
    # Both operands share one ledger, including when the same file repeats.
    f = root / "trace.jsonl"
    f.write_bytes(b"1 2 3")
    result = subprocess.run([program, "-cs", "--max-group-bytes", "4096", "--group-stats",
                             "group_by(.)|map(length)", f, f], capture_output=True, check=True)
    f.unlink()
    stats = json.loads(result.stderr)
    assert stats["file"] == "<multiple>" and stats["input_rows"] == 6 and stats["group_count"] == 3
    assert result.stdout == b"[2,2,2]\n" and stats["output_bytes"] == len(result.stdout)
    assert not list(root.iterdir())


def winner_transitions(root):
    # Exercise the same group positions in the evaluator, in memory and on disk.
    flags = ["--max-group-bytes", "2048", "--spill-dir", str(root)]
    base = [dict(k=k, seq={"x": 1}, out={"y": k}) for k in reversed(range(520))]
    for op in ("min_by", "max_by"):
        better = 0 if op == "min_by" else 2
        worse = 2 - better
        query = f"group_by(.k) | map({op}(.seq.x) | .out.y)"
        for tail in [
            [dict(k=519, seq={"x": 1}, out={"y": "tie"}), dict(k=260, seq={"x": 1}, out={"y": -1})],
            [dict(k=0, seq={"x": better}, out={"y": 1.5}), dict(k=520, seq={"x": 2}, out={"y": 9})],
            [dict(k=261, seq={"x": worse}, out=False), dict(k=519, seq={"x": better}, out={})],
            [dict(k=0, seq={"x": better}, out=False), dict(k=0, seq={"x": 2*better-1}, out={"y": 9})],
            [dict(k=511, seq=False), dict(k=1, seq={"x": better}, out=7)],
            [dict(k=519, seq={"x": better}, out=7), dict(k=2, seq=False), dict(k=2, seq={"x": better})],
            [dict(k=2, seq={"x": 1.5}, out={"y": "mixed"}), dict(k=2, out={"y": 3})],
            [dict(k=257, seq={"x": better}, out={"y": 2**63-1}),
             dict(k=2, seq={"x": better}, out={"y": -(2**63)})],
        ]:
            data = wire(base + tail)
            for suffix in ("", " | add", " | length"):
                code = query + suffix
                expected = run(data, "def orig: .; orig | (" + code + ")")
                for options in ([], flags):
                    actual = run(data, code, *options)
                    assert actual == expected, (code, tail, options, actual, expected)

    # Begin every block with a non-integer winner. Exercise both a full
    # decimal block and later integer ties without retaining the old row.
    for dense in (False, True):
        rows = [dict(k=k, seq=1, n=1.5 if dense or k % 256 == 0 else 1) for k in range(513)]
        data = wire(rows + [dict(k=k, seq=1, n=4) for k in (0, 256, 512)])
        for op in ("min_by", "max_by"):
            for suffix in ("", " | add"):
                query = f"group_by(.k) | map({op}(.seq) | .n)" + suffix
                expected = run(data, "def orig: .; orig | (" + query + ")")
                assert expected[0] == 0
                assert run(data, query) == run(data, query, *flags) == expected


def ordering(root):
    flags = ["--max-group-bytes", "4096", "--spill-dir", str(root)]
    rng = random.Random(8037)
    for keys in [
        [i * 1000003 for i in range(-900, 900)] + [-2**63, 2**63 - 1],
        [f"雪\x00{i:05d}" for i in range(1800)],
        [f"tool-{i:07}" for i in range(1800)] + ["late", -1, None, 0.0],
    ]:
        rng.shuffle(keys)
        data = wire(dict(k=k, seq=1, n=n) for n, k in enumerate(keys))
        q = "group_by(.k) | map({key:.[0].k,token:(max_by(.seq)|.n)})"
        ref = run(data, "def ordinary: .; ordinary | (" + q + ")")
        assert ref[0] == 0 and run(data, q) == ref and run(data, q, *flags) == ref
    # Typed runs can change to general values halfway through a key.
    seq = [0, -2**63, 2**63 - 1, 1.0, "z", None]
    data = wire(dict(k=i % 17, seq=rng.choice(seq), n=rng.choice([i, None, 0.25, "x\n雪"]))
                for i in range(1203))
    for winner in ["max_by", "min_by"]:
        query = f"group_by(.k) | map({winner}(.seq) | .n)"
        assert run(data, query, *flags) == run(data, query)
    for tail in ["add", "sum"]:
        data = wire(dict(k=i, seq=1, n=2**63 - 1) for i in reversed(range(100)))
        q = "group_by(.k) | map(max_by(.seq) | .n) | " + tail
        expected = (0, wire([100 * (2**63 - 1)]), b"")
        assert run(data, q) == expected and run(data, q, *flags) == expected
    assert not list(root.iterdir())


def downstream_summaries(root):
    examples = Path(__file__).resolve().parents[1] / "examples/ai"
    usage = (examples / "usage.jq").read_text()
    mcp = (examples / "mcp.jq").read_text()

    def check(data, query, limit=4096, *, materialized=False, error=False, options=()):
        stats = measured(data, query, limit, *options, root=root, error=error)
        if not error:
            assert stats["materialized"] == materialized, stats
        return stats

    for name, query in (("usage", usage), ("mcp", mcp)):
        rows = (examples / (name + ".jsonl")).read_bytes()
        check(rows, query, options=("-S", "-e"))
        check(b"", query)
        check(rows, query, 1048576, options=("--no-spill",))
        failed(run(rows * 32, query, "--max-group-bytes", "4096", "--no-spill"), 5, b"--no-spill")
        failed(run(rows * 32, query, "--max-group-bytes", "4096", file_limit=7), 2, b"group spill")

    # The second equal rank wins. A missing count and a false first
    # alternative must survive selection across multiple sorted runs.
    rows = wire(dict(source="s", model="m", session_id=i % 5, agent_id=1, turn_id=i, seq=seq,
                     response={"usage": False}, message={"usage": value})
                for seq, value in [(3, {"input_tokens": 1}), (2, "old"),
                                   (3, {"output_tokens": 9}), (1, {})] for i in range(150))
    assert check(rows, usage)["merge_passes"] > 0
    check(rows + b'{"source":"z","response":{"usage":1}}', usage, error=True)
    check(rows + b'{"source":"z","response":{"usage":1}}\n{"source":"zz","response":2}',
          usage, error=True)

    rows = wire(dict(session_id=1, id=i, attempt=1, seq=3, params={"name": str(i % 3)},
                     elapsed_ms=None if i % 3 == 0 else i - 1000,
                     error={"code": 1}, result={"isError": True}) for i in range(300))
    assert check(rows, mcp)["spill_bytes"] > 0
    check(rows + b'{"id":301,"params":{"name":"z"},"elapsed_ms":"bad"}\n'
                 b'{"id":302,"params":{"name":"z"},"elapsed_ms":1}', mcp, error=True)

    base = "group_by(.id) | map(max_by(.seq) | .x) | "
    sizes = "group_by(.) | map(length)"
    # The prefix collapses into three counters. Adding many distinct
    # keys fills the index, then later runs revisit the original keys.
    small = wire(dict(id=i, seq=1, x=i % 3) for i in range(800))
    stats = check(small, base + sizes)
    assert stats["peak_pipeline_bytes"] > 0
    assert stats["spill_bytes"] == check(small, base + "add")["spill_bytes"]
    keys = [None, True, "snow", 0.0, [1], [1.0], {"b": 2, "a": 1}, {"a": 1, "b": 2.0}]
    # A NaN cannot be looked up in the index, even inside an array.
    mixed = keys * 12 + [float("nan"), [float("nan")]] * 2 + keys
    check(wire(dict(id=i, seq=1, x=x) for i, x in enumerate(mixed)), base + sizes, 1048576)
    data = small + wire(dict(id=800 + i, seq=1, x=x)
                        for i, x in enumerate(list(range(600)) + keys * 30 + [1, 2, 0, 1.0]))
    assert check(data, base + sizes)["merge_passes"] >= 2
    check(data, base + sizes + " | reverse", 2048)
    check(data, base + sizes + " | add", 1024)
    check(data, base + "sort", materialized=True)
    check(data, base + "map(.[]?) | group_by(.) | map(length)", materialized=True)
    # Keep the first sort in memory so failures occur in the histogram.
    few = wire(dict(id=i, seq=1, x=i % 3) for i in range(128))
    many = wire(dict(id=i, seq=1, x=i) for i in range(128))
    limit = check(many, base + "add", 1048576)["peak_bytes"] * 3 // 2
    assert check(few, base + sizes, limit, options=("--no-spill",))["spill_bytes"] == 0
    failed(run(many, base + sizes, "--max-group-bytes", str(limit), "--no-spill"), 5, b"--no-spill")
    failed(run(many, base + sizes, "--max-group-bytes", str(limit), file_limit=7), 2, b"group spill")
    # An earlier downstream key failure must wait for a later map error.
    check(wire([dict(id=1, x={"a": 0}), dict(id=2, x=3)]),
          base + "map(.a) | group_by(.bad) | map(length)", error=True)

    # The optional index must yield space to the live first-stage values
    # before resorting to a spill or a --no-spill failure.
    wide = wire([dict(k=0, v=""), dict(k=1, v="x" * 960)])
    projected = "group_by(.k) | map({a:.[0].v,b:.[0].v,c:.[0].v,d:.[0].v}) | group_by(.same) | map(length)"
    for flags in [(), ("--no-spill",)]:
        assert check(wide, projected, options=flags)["spill_bytes"] == 0

    # Unselected branches cannot exhaust the budget or mask a selected
    # error. The growing string also needs replay for a general reduce.
    wide = wire(dict(id=i, k=0, x="x" * 100) for i in range(100))
    head = "group_by(.id) | map(max_by(.seq)) | "
    group = head + "group_by(.k) | map({x:("
    for expr in ["if length > 0 then 1 else (map(.x) | add) end",
                 "if length < 2 then (map(.x) | add) else 1 end",
                 "length // (map(.x) | add)"]:
        check(wide, group + expr + ")})", materialized=True)
    check(wide, group + 'if false then (map(.x) | add) else 1 + "bad" end)})', error=True)
    check(wide, head + 'map(.x) | reduce .[] as $v (""; . + $v)', materialized=True)
    assert not list(root.iterdir())


def nested_fields(root):
    data = wire(dict(k=i % 11, id=i % 53, n=300-i) for i in range(300))
    fields = "ids:(unique_by(.id)|length), values:(group_by(.id)|map(.[1].n)), sizes:(unique_by(.n)|length)"
    query = "group_by(.k) | map({" + fields + "})"
    for q in (query, "group_by(.k) | map(unique_by(.id)|length)"):
        stats = measured(data, q, 2048, "-S", root=root)
        assert stats["encoded_rows"] == stats["payload_buffers"] == 0
        assert 0 < stats["merge_write_bytes"] < stats["spill_bytes"]
    mixed = data + wire([dict(k=1, id="x", n=0), dict(k=2, id=5.0, n=0),
                         dict(k=3, id=6), dict(k=4, id=1, n="x")])
    stats = measured(mixed, query, 2048, root=root)
    assert stats["payload_buffers"] >= stats["encoded_rows"] >= 4
    for q in [query, "group_by(.k) | map({a:(unique_by(.k)|length)," + fields + "})",
              "group_by(.k) | map(map(select(.n>1) | .id) | unique | length)"]:
        measured(mixed, q, 1048576, "--no-spill")


def trace_joins(root):
    examples = Path(__file__).resolve().parents[1] / "examples/ai"
    retry = (examples / "trace-latest.jq").read_text()
    spans = (examples / "otel.jq").read_text()
    # A later equal rank wins, including after the last stale snapshot.
    # Some calls recover, others stay pending or finish in error.
    attempts = wire(dict(run_id=r, event="tool", call_id=i, attempt=a, seq=seq,
                         status=("error" if a == 1 or not final else ["ok", "started", "error"][i]))
                    for seq, final in [(3, False), (1, False), (3, True), (2, False)]
                    for r in reversed(range(60)) for i in range(3) for a in [2, 1])
    edges = wire(dict(traceId=r, spanId=i, seq=seq, name="agent", status={"code": 1},
                      parentSpanId=("" if i == "root" else parent if i == "b" else "lost"))
                 for seq, parent in [(2, "missing"), (1, "old"), (2, "root")]
                 for r in reversed(range(100)) for i in ["root", "b", "a"])
    for query, rows, size in [(retry, attempts, 6), (spans, edges, 3)]:
        for suffix, options in [("", []), (" | .[]", ["-S", "-e"]), ("", ["-C"])]:
            stats = measured(rows, query + suffix, 32768, *options, root=root)
            assert stats["peak_group_rows"] == size and not stats["materialized"], stats
            assert stats["merge_passes"] >= 2 and stats["peak_pipeline_bytes"] > 0
        assert measured(b"", query, 1024, root=root)["peak_group_rows"] == 0
        failed(run(rows, query, "--max-group-bytes", "4096", "--no-spill"), 5, b"--no-spill")
        failed(run(rows, query, "--max-group-bytes", "4096", file_limit=7), 2, b"group spill")

    huge = wire(dict(traceId=0, spanId=i, parentSpanId=i-1, name="m") for i in range(120))
    stats = measured(huge, spans, 4096, root=root)
    assert stats["peak_group_rows"] == 120 and stats["materialized"]
    # A bad late group must suppress even the earlier staged output. All
    # first-stage projections and second-stage keys precede map evaluation.
    bad = wire(dict(run_id=100, event="usage", span_id=i, seq=3, input_tokens=v)
               for i, v in enumerate([1, "x"]))
    measured(attempts + bad, retry, 16384, root=root, error=True)
    q = ("group_by(.id) | map(max_by(.seq) | {k:.x.key,v:.y.value}) | "
         "group_by(.k.g) | map(map(.v) as $v | {bad:($v | add)})")
    rows = [dict(id=i, x={"key": {"g": i//2}}, y={"value": i if i else "bad"}) for i in range(70)]
    for extra in [[], [dict(id=71, x={"key": 1})], [dict(id=71, x={"key": 1}), dict(id=72, y=False)]]:
        measured(wire(rows + extra), q, 8192, root=root, error=True)
    assert not list(root.iterdir())


def map_columns():
    rows = [{"x": {"y": 1, 'a"雪': 2}, "v": 7}, {"x": {}}, {"x": None}, {}, None]

    def compare(items, columns, *, prefix=""):
        data = wire(items)
        query = prefix + "map({" + ",".join(columns) + "})"
        # Every value expression starts with an opaque identity in the control.
        plain = []
        for column in columns:
            name, sep, body = column.partition(":")
            lookup = body if sep else "." + name
            plain.append(name + ":(orig | (" + lookup + "))")
        control = "def orig: .; " + prefix + "map({" + ",".join(plain) + "})"
        for flags in [[], ["--json-errors"]]:
            expected = run(data, control, *flags)
            actual = run(data, query, *flags)
            assert expected[0] in (0, 5) and actual == expected, (query, flags, actual, expected)
        return actual

    for width in [16, 32, 33, 64]:
        columns = [f"f{i}:" + ('.x["y"]' if i % 2 else '.["x"].y') for i in range(width)]
        want = [{f"f{i}": value for i in range(width)} for value in (1, None, None, None, None)]
        assert compare(rows, columns) == (0, wire([want]), b"")
        # Late replacement keeps the first insertion position at both widths.
        want[0]["f0"] = 7
        assert compare(rows, columns + ["f0:.v"]) == (0, wire([want]), b"")
        assert compare(rows + [{"x": True}], columns)[0] == 5

    compare(rows, ['v', r'a:.x["a\"雪"]', 'b:.x.y', 'v:.x["y"]'])
    assert compare(rows + [{"x": False}], ['a:.x["y"]', "a:.v"])[0] == 5
    compare(rows, ['a:.x["y","missing"]', 'b:.v'])
    compare(rows + [{"x": True}], ['a:.x["y"]?', 'b:.v'])
    compare(rows, ['a:.x[$key]', 'b:.v'], prefix='"y" as $key | ')
    compare(rows, ['a:read', 'b:.v'], prefix='def read: .x["y"]; ')
    compare(rows, ['a:(debug | .v)', 'b:.x["y"]'])
    assert run(wire(rows), 'def map(f): ["local"]; map({a:.x["y"]})') == (0, b'["local"]\n', b"")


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
    nested_and_output(Path(temp))
    shared_budget(Path(temp))
    ordering(Path(temp))
    winner_transitions(Path(temp))
    filtered_groups(Path(temp))
    grouped_sum_projection(Path(temp))
    staged_errors(Path(temp))
    direct_counts(Path(temp))
    conditional_counts(Path(temp))
    accounting(Path(temp))
    downstream_summaries(Path(temp))
    nested_fields(Path(temp))
    trace_joins(Path(temp))
maps()
map_columns()
print(f"Spill and map regressions passed ({count} checked CLI runs plus formatting comparisons)")
