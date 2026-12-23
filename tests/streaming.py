"""Compare streaming plans with ordinary evaluation, including errors and fallbacks."""

import argparse
from itertools import chain
import json
from pathlib import Path
import random
import subprocess


def wire(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def cases():
    rng = random.Random(40107)
    keys = [None, False, True, 1, 1.0, -0.5, "", "a", "雪", [2], {"a": 1}]
    rows = [{"k": rng.choice(keys), "n": rng.randint(-30, 50), "ok": rng.choice([False, True]),
             "u": {"n": i % 11}, "id": i % 17, "log": "x\n雪" * (4096 if i % 83 == 0 else 7)}
            for i in range(513)]
    raw = [wire(x) for x in rows]
    raw.extend([b'{"k":b"a","ok":true,"n":4,"n":6}', b'{"k":"a","ok":false,"\\u006fk":true}',
                b'{"k":9007199254740993,"n":3}', b'{"k":9007199254740992.0,"n":4}', b'{}'])
    arrays = [
        'map(select(.ok)) | length',
        'map(select(.ok and .n >= $min) | .u.n // 0) | add',
        'map(select(.ok or .n < 2) | .n) | sum',
        'map(select(.k == $k) | .n) | add',
        '[.[] | select(.ok | not) | .n] | add',
        'reduce (.[] | select(.ok)) as $r (3; . + $r.n)',
        'sum(.[] | select(.ok) | .n)',
        'group_by(.k) | map({k:.[0].k,n:length,s:(map(.n)|add),ok:(map(select(.ok))|length)})',
        'group_by([.k,.ok]) | map({first:.[0].id,n:length})',
        'group_by(.k) | map(length)',
        'group_by(.k) | length',
        'unique_by(.k) | length',
        'group_by(.k) | map({k:.[0].k,ids:(map(select(.ok)|.id)|unique|length)})',
        '{n:length,s:(map(.n)|add),a:.[3].n,b:.[800].n}',
    ]
    for query in arrays:
        for items in [[], raw[:3], raw, raw[::-1]]:
            yield query, b'\n'.join(items), True
            yield query, b'[' + b','.join(items) + b']', False
        for data in [b'[{"k":1,"n":3},{"k":0,"n":"x"},3]', b'[{"ok":true,"n":1,"log":"\\q"}]',
                     b'[{"k":true,"n":1},{"k":true,"n":"x"},{"k":false,"n":{}}]', b'null', b'{}']:
            yield query, data, False

    doc = b'{"messages":[' + b','.join(raw) + b'],"usage":{"total":55}}'
    for query in [
        '{n:(.messages|length),total:.usage.total,first:.messages[0].n,last:.messages[513].n}',
        '{a:(.messages|map(select(.ok)|.n)|add),b:(.messages|map(select(.ok)|.n)|length)}',
        '{rows:(.messages|map(.n)|add),usage,rows:(.messages|length)}',
        '{a:.usage.total,b:.usage.more,c:.absent}',
        '{x:(.messages|length),y:(.other|map(.n)|add)}',
        '{a:.messages,b:(.messages|length)}',
        '{x:.messages[.index],y:.usage}',
    ]:
        for data in [doc, b'{"messages":[1],"messages":[{"n":2}],"other":[]}', b'{}',
                     b'{"messages":"text","other":[{"n":3}]}', b'{"messages":1}', b'{"messages":{}}',
                     b'{"messages":[],"usage":3}', b'{"messages":[]} []', b'{"messages":[],"bad":1e+}']:
            yield query, data, False


def snapshot_cases():
    rng = random.Random(501)
    rows = [wire(dict(k=i % 65, seq=(i * 11) % 17, n=i, response={"usage": {"n": i}},
                      log="skip" * 256)) for i in range(260)]
    shuffled = rows.copy()
    rng.shuffle(shuffled)
    for query in [
        'group_by(.k) | map(max_by(.seq) | {k,n,usage:.response.usage.n})',
        'group_by(.k) | map(max_by(.seq) | .response.usage.n)',
        'group_by(.k) | map(min_by(.seq))',
        'group_by([.k,.seq]) | map(max_by(.n) | {k,n}) | group_by(.k) | map(length)',
        'group_by(.k) | map({k:.[0].k,n:length,first:(min_by(.seq)|.n),last:(max_by(.seq)|.n)})',
        'group_by(.k) | map(max_by(.seq) | .response.usage.n) | add',
        'group_by(.k) | map(max_by(.seq.x) | .n)',
        'group_by(.k) | map(max_by(.seq) | .response.usage.n) | (., inputs)',
        'group_by(.k) | map(max_by(.seq) | .n, .[0])',
        'group_by(.k) | map(max_by(.seq) | .n) | .[] | select(. > 10)',
    ]:
        for entries in [
            [], rows, rows[::-1], shuffled, shuffled + shuffled,
            sorted(rows, key=lambda x: json.loads(x)["k"]) + rows[:2],
            [b'{"seq":9,"response":0}', b'{"seq":10,"response":{"usage":{"n":5}}}'],
            [b'{"seq":1,"response":{"usage":{"n":3}},"response":{"usage":{"n":9}}}'],
            [b'{"k":"a","seq":2,"n":1}', b'{"k":b"a","seq":2,"n":2}', b'{"k":0}', b'null'],
            [b'{"seq":1,"response":true}', b'{"seq":2,"bad":"\\q"}'],
            [b'{"seq":1,"k":1}', b'false', b'{"k":3}'],
        ]:
            yield query, b'\n'.join(entries), True
            yield query, b'[' + b','.join(entries) + b']', False


def trace_cases():
    # Compact and split members, skipped invalid text, duplicate names,
    # general XJON keys and unselected rows still follow the full grammar.
    inputs = [
        b'{"k":"a","n":1}{"k":"b","n":2}\n{"k":"a","n":-1}',
        b'{"k":"b","k":"a","n":2,"n":3}\n{"k":"a","k":"b","n":4}',
        b'{"\\u006b":"a","n":+5}\n{"k":"\\u0061","n":-0.00e+1}',
        b'{"k":"a","n":9223372036854775808,"body":"\\t\\n"}',
        b'{"k":"a","n":3,"detail":{"n":7}}\n{"k":"b","detail":false}',
        b'{b"k":"a","n":3,"k":"b"}\n{"k":"a",42:0,"n":8}',
        b'{"k":"a","n":"\xff"}\n{"k":"a","n":0.1}',
        b'{"k": "a", # comment\n "n":2}\nnull\n{}',
        b'{"k":"b","n":1,"bad":"\\q"}',
        b'{"k":"a","n":3}\n{"k":"b","value":32e}',
        b'{"k":"a","n":0}\n{"k":"a","n":1,}',
        b'{"k":"b","n":3}\n{"k":"a","detail":true}',
        b'{"k":"a","n":1}\n[1,2]',
        b'{"k":"a","n":2}\nfalse',
    ]
    for size in (8176, 8183, 8191, 16382):
        inputs.append(b'{"log":"' + b'x' * size + b'","k":"a","n":101}')
    for query in [
        'select(.k == "a") | .n',
        'select(.k == $k and .n > $min) | {k,n}',
        'select(.k == $k or .detail.n > 0) | .n',
        'select((.k // "a") == "a") | .n?',
        'select(.k == "a" and .detail.n > 0) | {id:.n}',
        'select(.k == $k) | .detail.n',
        'select(.k == $k) | {n, k, n:.detail.n}',
        'select(.k == "a") | {x:(.n // 7), y:.detail.n}',
        'select(.k == $k) | .n[0]',
        'select(.k == $k) | {v:.detail.n?}',
        'select(.k == $k) | .n // false',
    ]:
        for data in inputs:
            yield query, data, False
    # Adjacent keys, a late out-of-order update and a tie. Retain the
    # latest parent, decode escaped names and skip unused nested fields.
    query = (Path(__file__).resolve().parents[1] / "examples/ai/otel.jq").read_text()
    spans = [
        dict(traceId=t, spanId=s, parentSpanId=p, seq=n, name="tool",
             status=dict(code=code, log="x" * 8192), attributes={"ignored": [1, "y"]})
        for t in ("雪", "trace-2")
        for s, p, n, code in [("a", "", 2, 1), ("a", "lost", 1, 2), ("b", "a", 1, 1),
                              ("b", "lost", 1, 2), ("c", "b", 1, 1), ("a", "", 3, 1)]
    ]
    data = b'\n'.join(map(wire, spans))
    for payload in [data, data.replace(b'"code"', b'"c\\u006fde"'),
                    data + b'\n{"status":{"code":1,"bad":"\\q"}}']:
        yield query, payload, True


def group_cases():
    # Grow the index several times after a long ordered prefix. Keep the
    # winner for a tied maximum and the first minimum in encounter order.
    rng = random.Random(602)
    ids = list(range(257))
    rows = [wire(dict(k=k, seq=2, n=k)) for k in ids[:90]]
    for seq in (2, 1, 1):
        rng.shuffle(ids)
        rows.extend(wire(dict(k=k, seq=seq, n=i, sub=k % 7)) for i, k in enumerate(ids))
    # Equal numeric spellings, reordered fields, bytes, signed zeros,
    # large adjacent timestamps and non-reflexive nested keys.
    keys = [b'1', b'1.0', b'1e0', b'-0.0', b'0', b'"a"', b'b"a"', b'null', b'false',
            b'9007199254740992', b'9007199254740993', b'9007199254740992.0',
            b'9223372036854775808', b'9223372036854775808.0', b'-9223372036854775808.0',
            b'{"a":2,"b":[1]}', b'{"b":[1.0],"a":2.0}', b'{"a":3}', b'[0.0]', b'[-0]',
            b'NaN', b'[NaN]', b'{"x":NaN}']
    mixed = [b'{"k":' + k + b',"seq":1,"n":' + wire(i) + b'}'
             for i, k in enumerate(keys + list(reversed(keys)))]
    for query in [
        'group_by(.k) | length', 'unique_by(.k) | length',
        'group_by(.k) | map(length)', 'group_by([.sub,.k]) | map(length)',
        'group_by(.k) | map(max_by(.seq) | .n)', 'group_by(.k) | map(min_by(.seq) | .n)',
        'group_by(.k) | map({k:.[0].k,n:length,s:(map(.n)|add)})',
        'group_by(.k) | map({k:.[0].k,count:(group_by(.n)|length)})',
    ]:
        for items in (rows, mixed, rows + mixed):
            yield query, b'\n'.join(items), True
            yield query, b'[' + b','.join(items) + b']', False

    # Promote a large integer table on the last few rows. Keep earlier
    # winners and their first/last tie rules across that transition.
    for op in ("min_by", "max_by"):
        query = f'group_by(.k) | map({op}(.seq) | .n)'
        base = [wire(dict(k=k, seq=4, n=k)) for k in ids]
        for extra in [
            [dict(k=7, seq=4, n="tie"), dict(k=8, seq=4, n=-1)],
            [dict(k=7, seq=4.5, n=-2), dict(k=7, seq=3.5, n=-3)],
            [dict(k="late", seq=0, n=False), dict(k=2.0, seq=4, n=-4)],
            [dict(k=1, seq=10), dict(k=1, seq=12, n="new")],
        ]:
            items = base + list(map(wire, extra))
            yield query, b'\n'.join(items), True
            yield query, b'[' + b','.join(items) + b']', False

    # Finish the groups in key order even when two groups fail. A losing
    # projection can fail, while a bad comparison key must still be reported.
    for query in ('group_by(.k) | map(max_by(.seq.x) | .out.y)',
                  'group_by(.k) | map(min_by(.seq.x) | .out.y)'):
        for items in [
            [dict(k=3, seq=9), dict(k=1, seq=7)],
            [dict(k=3, seq=9), dict(k=1, seq={}, out=False)],
            [dict(k=3, seq=dict(x=2), out=5), dict(k=1), dict(k=3, seq=dict(x=3), out=dict(y=4))],
        ]:
            yield query, b'\n'.join(map(wire, items)), True
            yield query, wire(items), False


def group_tail_cases():
    # A fused fold must keep group order, including for non-associative
    # additions. Mapping errors precede errors from add or sum.
    for end in ("length", "add", "sum"):
        for values in [[], [1.0e30, -1.0e30, 3], [2**63, 5, -2**63], [1, None, 2],
                       ["a", "c", "b"], [[1], [3], [2]], [{"a": 1}, {"a": 2}], [1, "b", 2]]:
            rows = [wire(dict(k=i, n=n)) for i, n in enumerate(values)]
            yield f'group_by(.k) | map(max_by(.k) | .n) | {end}', b'\n'.join(reversed(rows)), True
        rows = [dict(k=2, out=3), dict(k=0, out=dict(n=5)), dict(k=1, out=dict(n="x"))]
        yield f'group_by(.k) | map(max_by(.k) | .out.n) | {end}', b'\n'.join(map(wire, rows)), True
        yield f'group_by(.k) | map({{key:.[0].k}}) | {end}', b'\n'.join(map(wire, rows)), True
        yield f'group_by(.k) | length | {end}', b'\n'.join(map(wire, rows)), True


def event_cases():
    data = [b'{} [] null 0 -1.5 "str"', b'{"t":"a","t":"\\uD83D\\uDE00","a":[{},[],4]}',
            b'{"t":"' + b'x'*8183 + '雪'.encode() + b'\\n' + b'\\u263a'*3000 + b'"}',
            b'"' + b'x'*8190 + b'\xe2\x82\xac\xff\xf0\x9f"', b'{"t":true,"v":false}',
            b'{"bad":"' + b'v'*8193 + b'\\q"}\n{"t":"ok"}\n',
            b'[1,]\nnull\n"z" "a"\n{"a":}\n[{}]', b'{"t":[1,2,{"t":3}]}', b'["abc" 1]']
    for query in [
        '.[0]', '.[1]', 'length', '.[1] | length', '.[0] | length',
        'select(length == 2 and .[0] == ["t"]) | .[1]',
        'select(.[0][-1] == "t" and length == 2) | (.[1] | length)',
        'select(.[0] == ["t",2,"t"] or .[0] == [])',
        'select(.[0] == $path) | .[1]', 'select(.[0] | type == "string") | .[1]',
        'select((.[0]|type)=="string")', 'select(length == 1) | .[0]',
        'select(.[1] != null) | .[0]', 'select(.[0] == ["t"]) | (.[1], .)',
    ]:
        for raw in data:
            for mode in ["--stream", "--stream-errors"]:
                yield query, raw, mode


def events(value, path=()):
    if not isinstance(value, (list, dict)) or not value:
        yield [path, value]
        return
    for key, child in (value.items() if isinstance(value, dict) else enumerate(value)):
        yield from events(child, (*path, key))
    yield [(*path, key)]


def filter_cases():
    # jq 1.8.2 tests/man.test, then the same operations on a stream of roots.
    stream = '[[0],"a"],[[1,0],"b"],[[1,0]],[[1]]'
    yield [], f"truncate_stream({stream})", b"1", b'[[0],"b"]\n[[0]]\n'
    yield ["-n"], f"fromstream(1|truncate_stream({stream}))", b"", b'["b"]\n'
    yield [], ". as $dot|fromstream($dot|tostream)|.==$dot", b'[0,[1,{"a":1},{"b":2}]]', b"true\n"
    roots = [None, False, True, 0, -5, "", "雪", [], {}, [1, [2], 3],
             {"z": [], "a": [{"β": {}}, None], "": False}, {"foo": [[], [{}]]},
             {str(i): [i, {"id": i}] for i in range(64)}]
    values = b"".join(wire(v) + b"\n" for v in roots)
    paths = b"".join(wire(e) + b"\n" for v in roots for e in events(v))
    yield [], "tostream", values, paths
    yield [], "fromstream(tostream)", values, values
    yield ["-n"], "fromstream(inputs)", paths, values
    yield ["-n", "--stream"], "fromstream(inputs)", values, values
    yield ["-n", "--stream"], "fromstream(inputs)", b'{"k":1,"k":2}', b'{"k":2}\n'
    yield ["-n", "--stream"], "fromstream(inputs)", b'{"k":{"x":1},"k":{"y":2}}', b'{"k":{"x":1,"y":2}}\n'
    yield [], "tostream", b'{"k":1,"k":2}', b'[["k"],2]\n[["k"]]\n'
    data = b'[0,{"a":1},[],[false],{},null,{"k":[1,2]}]'
    yield ["-n", "--stream"], "fromstream(1|truncate_stream(inputs))", data, b'{"a":1}\n[false]\n{"k":[1,2]}\n'
    yield ["-n", "--stream"], "[first(fromstream(1|truncate_stream(inputs))),input]", data, b'[{"a":1},[[2],[]]]\n'
    yield ["-n"], "[first(fromstream(inputs|[[],.])),input]", b"1 2 3", b"[1,2]\n"
    yield ["-n"], "[first(0|truncate_stream(inputs|[[1],.])),input]", b"1 2 3", b"[[[1],1],2]\n"
    yield ["-n"], 'first(fromstream([[],false],error("late")))', b"", b"false\n"
    yield ["-n"], 'first(0|truncate_stream([[1]],error("late")))', b"", b"[[1]]\n"
    yield ["-n"], 'first([1,2,3]|tostream)', b"", b"[[0],1]\n"
    yield ["-n"], 'fromstream([[2],3],[[-1],4],[[2]],[[0]],[[0],5])', b"", b"[null,null,4]\nnull\n"
    yield ["-n"], 'fromstream(null,[],[[]],[[0],1],[[],false],[[0],2])', b"", b"false\n"
    yield ["-n"], 'fromstream([[1],3],[[1],4,5])', b"", b"[null,3]\n"
    yield ["-n"], 'truncate_stream(null,[],[null],[[1],1])', b"", b"[null]\n[null]\n[null]\n[[1],1]\n"
    yield [], 'truncate_stream([[1,2,3],.])', b"0 1 2 3 4 -1 -4 1.5", (
        b"[[1,2,3],null]\n[[2,3],null]\n[[3],null]\n[[3],null]\n[[1,2,3],null]\n[[2,3],null]\n")
    yield ["-ne"], "fromstream([[0],4])", b"", b"", 4
    yield ["-ne"], "fromstream([[],false])", b"", b"false\n", 1
    for query, output, message in [
        ("fromstream(0)", b"", b"Cannot index number with number (0)"),
        ("truncate_stream(42)", b"", b"Cannot index number with number (0)"),
        ('fromstream([[0],1],[["x"],2])', b"", b'Cannot index array with string ("x")'),
        ('fromstream([["a"],1],[["a","b"],2])', b"", b'Cannot index number with string ("b")'),
        ("fromstream([[null],1])", b"", b"Cannot index null with null (null)"),
        ("fromstream([[nan],1])", b"", b"Cannot set array element at NaN index"),
        ("fromstream([true,1])", b"", b"boolean (true) has no length"),
        ('fromstream(["a",1])', b"", b'array (["x"]) and string ("a") cannot be added'),
        ("fromstream([[],1],[[-1],2])", b"1\n", b"Out of bounds negative array index"),
        ("fromstream([[1],2],[[1]],true)", b"[null,2]\n", b"boolean (true) has no length"),
        ("fromstream([[999999999999],1])", b"", b"Array index too large"),
    ]:
        yield ["-n"], query, b"", output, 5, message


def check_filters(program, jq):
    def check(flags, query, data, output, status=0, error=b""):
        for exe, prefix in [(program, b"Error: "), (jq, b"jq: error (at <unknown>): ")]:
            if exe is None:
                continue
            p = subprocess.run([exe, "-c", *flags, query], input=data, capture_output=True, timeout=10)
            expected = (status, output, prefix + error + b"\n" if error else b"")
            if (p.returncode, p.stdout, p.stderr) != expected:
                raise AssertionError((exe, query, data[:100], expected[0], output[:200], error,
                                      p.returncode, p.stdout[:200], p.stderr[:200]))

    count = 0
    for case in filter_cases():
        check(*case)
        count += 1
    return count


def run(program, query, data, slurp):
    flags = ["-c", slurp] if isinstance(slurp, str) else ["-sc" if slurp else "-c"]
    proc = subprocess.run([program, *flags, "--argjson", "path", '["t"]', "--argjson", "min", "0",
                           "--arg", "k", "a", query], input=data, capture_output=True, timeout=10)
    return proc.returncode, proc.stdout, proc.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--baseline", type=Path, help="Also compare with a previous rjaq release")
    parser.add_argument("--jq", help="also check stream filter cases with jq 1.8.2")
    args = parser.parse_args()
    checked = check_filters(args.program, args.jq)
    print(f"{checked} stream filter cases passed" + (f" with {args.jq}" if args.jq else ""))
    count = 0
    for query, data, slurp in chain(cases(), snapshot_cases(), trace_cases(), group_cases(),
                                    group_tail_cases(), event_cases()):
        # A local definition keeps the control off all selective input paths.
        plain = run(args.program, "def original: .; original | (" + query + ")", data, slurp)
        fast = run(args.program, query, data, slurp)
        if fast != plain or fast[0] not in (0, 5):
            raise AssertionError((query, data[:100], slurp, str(fast)[:200], str(plain)[:200]))
        if args.baseline and fast != run(args.baseline, query, data, slurp):
            raise AssertionError(("baseline", query, data[:100], slurp))
        count += 1
    print(f"{count} streaming comparisons matched stdout, diagnostics and exit status")


if __name__ == "__main__":
    main()
