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


def staged_add_errors(root):
    query = "group_by(.k) | map(map(.v) | add)"

    def check(rows, limit, message, *flags, code=None):
        for mode in ([], ["--json-errors"]):
            result = run(rows, query, "--max-group-bytes", str(limit), "--group-stats", *flags, *mode,
                         env={**os.environ, "TMPDIR": str(root)})
            failed(result, 5, message)
            assert not list(root.iterdir())
            # No partial results or successful statistics on either error path.
            if mode:
                event = json.loads(result[2])
                assert (event["status"], event["category"]) == (5, "evaluation"), event
                assert event.get("code") == code and ("code" in event) == (code is not None), event
                assert plain == f"Error: {event['message']}\n".encode()
            else:
                plain = result[2]
                assert len(plain.splitlines()) == 1

    for value, count, kind in [([1, 2, 3, 4], 6, "array"), ("x" * 128, 16, "string")]:
        prefix = wire(dict(k=1, v=value) for _ in range(count))
        bad = wire([dict(k=1, v=False)])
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
    prefix = wire(dict(k=1, v="x" * 128) for _ in range(5))
    raw = prefix + b'{"k":1,"v":"\xff"}\n'
    binary = prefix + b'{"k":1,"v":b"\\xff"}\n'
    check(raw, 1024, b"mixed group accumulator", code="group_budget_exceeded")
    check(binary, 1024, b"cannot calculate string + byte string")
    check(binary, 1 << 20, b"cannot calculate")
    for mode in ([], ["--json-errors"]):
        assert run(raw, query, *mode) == (0, b'["' + b"x" * 640 + b'\xff"]\n', b"")
        measured(raw, query, 1 << 20, *mode, root=root)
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
               "--group-stats", full=True), 2, b"group spill")
    # Each file gets a fresh ledger and exactly one JSON diagnostic.
    f = root / "trace.jsonl"
    f.write_bytes(b"1 2 3")
    result = subprocess.run([program, "-cs", "--max-group-bytes", "4096", "--group-stats",
                             "group_by(.)|map(length)", f, f], capture_output=True, check=True)
    f.unlink()
    first, second = map(json.loads, result.stderr.splitlines())
    assert first == second and first["output_bytes"] * 2 == len(result.stdout)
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
        failed(run(rows * 32, query, "--max-group-bytes", "4096", full=True), 2, b"group spill")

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
    failed(run(many, base + sizes, "--max-group-bytes", str(limit), full=True), 2, b"group spill")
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
        failed(run(rows, query, "--max-group-bytes", "4096", full=True), 2, b"group spill")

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
    staged_add_errors(Path(temp))
    accounting(Path(temp))
    downstream_summaries(Path(temp))
    nested_fields(Path(temp))
    trace_joins(Path(temp))
maps()
map_columns()
print(f"Spill and map regressions passed ({count} checked CLI runs plus formatting comparisons)")
