"""Compare streaming plans with ordinary evaluation, including errors and fallbacks."""

import argparse
from itertools import chain
import json
from pathlib import Path
import random
import subprocess


def wire(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def slurped_lengths():
    for field in ("messages", "question", "turns"):
        query = f"map(.{field} | length) | add"
        for value in (None, True, False, -2, -1.25, "雪🀄", {"a": 3}, [], [0, [1, 2], {"x": []}]):
            yield query, wire({field: value}), True
        yield query, b"\n".join([wire({field: [0, 1]}), b"{}", wire({field: []})]), True

    query = "map(.messages | length) | add"
    yield query, b"", True
    for raw in [
        br'{"messages":true,"messag\u0065s":[1,2]}',
        br'{"messages":[1,2],"\u006dessages":false}',
        br'{"messages":[1,2],"messages":{"a":1,"a":2}}',
        br'{"messages":[1,2],"messages":"\u2603"}',
        br'{"messages":[{"x":"\q"}],"messages":[]}',
        b'{"messages":[[]],"extra":[1,]}',
        b'{"messages":true}\n{"messages":[1,[2,]]}',
        b'{"messages":false}\n{"extra":1e+}',
    ]:
        yield query, raw, True
        yield query, raw, ("-s", "--json-errors")
    # Split an escape in a counted child across the input buffer.
    for size in (8191, 8192, 8193):
        prefix = b'{"messages":["'.ljust(size - 1, b'x')
        for suffix in (br'\u2603",null]}', br'\u260z"]}'):
            yield query, prefix + suffix, ("-s", "--json-errors")
    for other in [
        "map(.messages | length) | sum", "add(.[] | .messages | length)",
        "map(select(.ok) | .messages | length) | add",
        "map(.messages? | length) | add", "map(.messages[] | length) | add",
        "map(.messages | length) | length",
    ]:
        yield other, b'{"messages":[1,[2,3]],"ok":true}\n{"messages":[4]}', True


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

    for predicate in [".ok", ".ok == false", "true == .ok"]:
        query = f"map(select({predicate}) | .response.usage.total_tokens) | add"
        for data in [
            br'{"ok":true,"response":{"usage":true},"\u006fk":false}',
            br'{"ok":true,"response":0,"respon\u0073e":{"usage":{"total_tokens":3}}}',
            b'{"response":{"usage":false,"usage":{"total_tokens":1,"total_tokens":2}},"ok":true}',
            b'{"ok":true,"response":{"usage":[3]}}', b'{"ok":true,"response":null}',
            br'{"ok":false,"response":{"usage":{},"content":"\q"}}',
            b'{"ok":true,"response":{"usage":false}}\n{"response":{"body":[1,]}}',
        ]:
            yield query, data, True
            yield query, b"[" + data.replace(b"\n", b",") + b"]", False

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

    # Put the flag after the lookup too. Only the last flag can decide
    # whether a wrong type at the selected position is an error.
    for predicate in [".ok", ".ok == false"]:
        for index in [0, 1, 3, 9223372036854775807]:
            query = f"select({predicate}) | .messages[{index}].usage.total_tokens"
            for data in [
                b'{"ok":true,"messages":[{},{"usage":{"total_tokens":314}}]}',
                b'{"messages":[],"ok":true}', b'{"ok":true}', b'{"ok":true,"messages":false}',
                b'{"ok":true,"messages":[{"usage":true},42],"ok":false}',
                br'{"ok":false,"messages":[{"usage":true},42],"\u006fk":true}',
                br'{"messages":[42],"messag\u0065s":[{"usage":{"total_tokens":0}}],"ok":true}',
                b'{"messages":[{},{"usage":3,"usage":{"total_tokens":7}}],"ok":false}',
                b'{"ok":true,"messages":[{"usage":[1,2]}]}',
                b'{"ok":true,"messages":{1:{"usage":{"total_tokens":5}}}}',
                b'{"ok":false,"messages":[{"usage":false}],"messages":null}',
                br'{"ok":true,"messages":[{"content":"\q"}]}',
                b'{"ok":true,"messages":[{},[1,]]}',
                b'{"ok":false,"messages":[0],"tail":1e+}',
            ]:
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


def summary_cases():
    query = "{tokens:(.messages[0].usage.total_tokens // 7)}"
    for data in [
        b'{"messages":true}', b'{"messages":[0]}', b'{"messages":[{"usage":[3]}]}',
        br'{"messages":[false],"messag\u0065s":[]}',
        b'{"messages":[],"messages":[false]}',
        b'{"messages":[{"usage":true,"usage":{"total_tokens":0}}]}',
        b'{"messages":[{}]}\n{"messages":null}\n{}\n{"messages":[]}',
        br'{"messages":[{"usage":{},"content":"\q"}]}',
        b'{"messages":[{"usage":true},[0,]]}',
    ]:
        for mode in [False, "--json-errors"]:
            yield query, data, mode
    row = b'{"messages":[{"usage":{"total_tokens":false},"content":"keep"}]}'
    yield "{all:.messages,n:(.messages[1] // 7)}", row, False
    # When two readers share the array, retain it and respect column
    # order if the indexed field and an independent lookup both fail.
    indexed = "n:(.messages[0].usage.total_tokens // 7)"
    for columns in [("all:.messages", indexed), (indexed, "all:.messages")]:
        for parts in [(*columns, "bad:.other.x"), ("bad:.other.x", *columns)]:
            query = "{" + ",".join(parts) + "}"
            for data in [
                row, b'{"messages":[]}', b'{"messages":true,"messages":[]}',
                b'{"messages":[0],"other":false}', b'{"messages":[0],"unused":[1,]}',
            ]:
                for mode in [False, "--json-errors"]:
                    yield query, data, mode
    yield "{n:(.messages[0].usage.total_tokens // 7),n:(.messages[1] // 8)}", row, False
    yield '{n:(.messages[0].usage.total_tokens // "none")}', row, False

    # Interleave plans for a and b with fallback fields. The first branch
    # discovered is not necessarily the one whose fold fails first.
    query = ("{n:(.a.rows|length),meta:.meta.name,dup:(.b|map(.y)|add),"
             "dup:(.a.rows|map(.x)|add),first:.b[0].y}")
    good = b'{"a":{"rows":[{"x":2}]},"b":[{"y":3}],"meta":{"name":"ok"}}\n'
    for row in [
        b'{"a":{"rows":[]},"b":[]}',
        b'{"a":{"rows":[1]},"a":{"rows":[]},"b":[false],"b":[]}',
        b'{"a":{"rows":[1]},"a":{},"b":[]}',
        b'{"a":{"rows":7},"b":[]}',
        b'{"a":true,"b":[]}',
        b'{"a":{"rows":[]},"b":null}',
        b'{"a":{"rows":[]},"b":[false]}',
        b'{"a":{"rows":[1]},"b":[false]}',
        b'{"a":{"rows":[1]},"b":[false],"meta":0}',
        b'{"a":{"rows":[]},"b":[],"b":1}',
        b'{}',
    ]:
        for mode in [False, "--json-errors"]:
            yield query, good + row + b"\n" + good, mode
    yield "{n:(.a|length),v:(.b|length),n:(.a|add)}", b'{"a":[],"b":{}}\n{}\n', False
    yield "{n:length,v:(map(.x)|add),n:length}", b'{"x":2}\n{"x":3}\n', True


def subtree_cases():
    # Match both a leaf and the close naming the last child. An unrelated
    # sibling can end at any point in a buffer, including inside an escape.
    keep = 'select(.[0] == ["t"] or .[0] == ["a",1,"t"])'
    for data in [
        b'{"x":[1,{},[2]],"t":[],"t":{"drop":[false]}}',
        b'{"a":[{"t":1},{"drop":{"t":0},"t":2}],"t":{}}',
        b'{"x":{"a":[1,2],"a":true},"t":1,"x":[1,2]}',
        b'{"x":[{"k":"\\u2603","n":1.25e-6},\n {"k":"\\\\\\""}],"t":3}',
        b'{"x":[' + b'{"k":[0,null]},' * 1024 + b'{}],"t":"end"}',
        b'{"x":["' + b'x' * 8184 + b'\\uD83D\\uDE00"],"t":2}',
    ]:
        yield keep, data, "--stream"
        yield 'select(.[0] == ["t"] or .[0][-1] == "k")', data, "--stream"
        yield 'select(length == 2 and .[0] == $path) | .[1]', data, "--stream"

    # Recovery must retain the path inside the rejected container. Neither
    # comments nor XJON keys and byte strings are valid in event mode.
    recover = 'select((.[0] | type) == "string" or .[0] == ["t"])'
    for bad in [b'{"k":[1,]}', b'{"k":"\\q"}', b'[1 2]', b'{"k":1e+}', b'{1:2}', b'[b"a"]',
                b'[#comment\n1]', b'[truefalse]', b'["' + b'x' * 8192 + b'\\q"]',
                b'[' * 511 + b']' * 511, b'[' * 512 + b']' * 512]:
        data = b'{"t":1,"x":[0,\n 1],"drop":' + bad + b'}\n{"t":2}\n'
        for mode in ["--stream", "--stream-errors"]:
            yield recover, data, mode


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


MESSAGES = (b'{"messages":[{"usage":{"total_tokens":314}},{"usage":{"total_tokens":2}}],'
            b'"meta":{"usage":{"total_tokens":99}}}\n')
MESSAGE_COUNTS = 'select(length == 2 and .[0][0] == "messages" and .[0][-1] == "total_tokens") | .[1]'


def event_cases():
    yield from subtree_cases()
    # One explicit null and its parent close share a path. Projecting
    # the full event must retain the difference even when .[1] is null.
    for query in ("select(length == 1 or length == 2)", ".[0]", ".[0] | length",
                  "length", ".[1]", ".[1] | length"):
        for mode in ("--stream", "--stream-errors"):
            yield query, b'null {"a":[{"b":null}]}', mode
    data = [b'{} [] null 0 -1.5 "str"', b'{"t":"a","t":"\\uD83D\\uDE00","a":[{},[],4]}',
            b'{"t":"' + b'x'*8183 + '雪'.encode() + b'\\n' + b'\\u263a'*3000 + b'"}',
            b'"' + b'x'*8190 + b'\xe2\x82\xac\xff\xf0\x9f"', b'{"t":true,"v":false}',
            b'{"bad":"' + b'v'*8193 + b'\\q"}\n{"t":"ok"}\n',
            b'[1,]\nnull\n"z" "a"\n{"a":}\n[{}]', b'{"t":[1,2,{"t":3}]}', b'["abc" 1]']
    for query in [
        '.[0]', '.[1]', 'length', '.[1] | length', '.[0] | length',
        'select(length == 2 and .[0] == ["t"]) | .[1]',
        'select(.[0][-1] == "t" and length == 2) | (.[1] | length)',
        'select(.[0][0] == "t") | .[1]',
        'select(.[0][1] == 2 and .[0][-2] == 2) | .[0]',
        'select(.[0][-2] == null or .[0][1] == $min)',
        'select(length == 1 and .[0][0] == "a")',
        'select(.[0][-9223372036854775808] == null) | length',
        'select(.[0][9223372036854775807] == null) | .[0]',
        'select(.[0][9223372036854775808] == null) | .[1]',
        'select(.[0] == ["t",2,"t"] or .[0] == [])',
        'select(.[0] == $path) | .[1]', 'select(.[0] | type == "string") | .[1]',
        'select((.[0]|type)=="string")', 'select(length == 1) | .[0]',
        'select(.[1] != null) | .[0]', 'select(.[0] == ["t"]) | (.[1], .)',
    ]:
        for raw in data:
            for mode in ["--stream", "--stream-errors"]:
                yield query, raw, mode

    # The recovery event starts with a diagnostic string. The first filter
    # must still try to index it. The second short-circuits and emits its path.
    guarded = 'select((.[0] | type) == "string" or .[0][-2] == "usage") | .[1]'
    for bad in [b'{"skip":"' + b"x" * 8193 + b'\\q"}\n', b'{"skip":[1,]}\n']:
        for seq in [False, True]:
            data = b"".join((b"\x1e" if seq else b"") + part for part in (MESSAGES, bad, MESSAGES))
            for mode in ["--stream", "--stream-errors"]:
                for expr in (MESSAGE_COUNTS, guarded):
                    yield expr, data, (mode, "--seq") if seq else mode


def events(value, path=()):
    if not isinstance(value, (list, dict)) or not value:
        yield [path, value]
        return
    for key, child in (value.items() if isinstance(value, dict) else enumerate(value)):
        yield from events(child, (*path, key))
    yield [(*path, key)]


def filter_cases():
    yield ["--stream"], MESSAGE_COUNTS, MESSAGES, b"314\n2\n"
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
    yield ["-n", "--stream"], ".[0]", b"[1,2]\n", b"null\n"
    yield ["-s", "--stream"], ".[0]", b"[1,2]\n", b"[[0],1]\n"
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
        for exe in (program, jq):
            prefix = b"jq: error (at <unknown>): "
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


def framed(*values):
    return b"".join(b"\x1e" + wire(v) + b"\n" for v in values)


def sequence_cases():
    # Whole records, path events, and recoverable events have different
    # completion rules. Freeze the actual bytes for runs without jq.
    records = [1, {"a": [[], "雪", "\x1e"]}, {}, "hello", False]
    data = b"prefix\n\x1e" + framed(*records).replace(b'{"a":', b'{\r\n  "a":')
    yield [], ".", data, (1, framed(*records), b"")
    yield [], ".[0]", framed([1, 2]), (0, framed(1), b"")
    yield ["--stream"], ".[0]", framed([1, 2]), (0, framed([0], [1], [1]), b"")
    yield ["--stream-errors"], ".[1]", b"\x1e[1,]\n\x1e2\n", (0, framed(1, [1], 2), b"")
    broken = b'\x1e{"x":[1,\n 2],"drop":[{"q":[1,]\n\x1e{"t":3}\n'
    problem = "Expected another array element at line 2, column 21 (need RS to resync)"
    yield ["--stream-errors"], 'select((.[0]|type)=="string" or .[0] == ["t"])', broken, (
        0, framed([problem, ["drop", 0, "q", 1]], [["t"], 3], [["t"]]), b"")
    yield ["-s"], ".", data, (0, framed(records), b"")
    yield ["-n"], "fromstream(inputs)", framed([[], 1], [[0], True], [[0]]), (0, framed(1, [True]), b"")
    yield ["-n", "--stream"], "fromstream(inputs)", data, (1, framed(*records), b"")
    yield ["-n", "--stream"], "fromstream(1|truncate_stream(inputs))", framed([{"x": 1}, {"y": 2}]), (
        0, framed({"x": 1}, {"y": 2}), b"")
    yield [], ".,.", framed(3), (0, framed(3, 3), b"")
    yield ["-n"], "1,2", b"", (0, framed(1, 2), b"")
    yield ["-r"], ".", framed("x", 1), (0, b"x\n\x1e1\n", b"")
    yield ["-j"], ".", framed("x", 1), (0, b"x\x1e1", b"")
    yield ["--raw-output0"], ".", framed("x", 1), (0, b"x\0\x1e1\0", b"")
    yield ["-R"], ".", framed(1), (0, framed("\x1e1"), b"")
    yield [], ".", b'\x1e{"a":[1,2],"a":[3]}', (0, framed({"a": [3]}), b"")
    yield [], ".", b'\x1e"one"\x1e{"a":1}\x1e[]\x1etrue', (0, framed("one", {"a": 1}, [], True), b"")
    yield [], ".", b'\x1e1 \x1e2\t\x1e3\r\n', (0, framed(1, 2, 3), b"")
    yield [], ".", b'\x1e[1,\n\x1e2\n', (0, framed(2), b"")
    yield [], ".", b'\x1e1 2 3\n\x1e{}[]', (0, framed(1, 2, 3, {}, []), b"")
    yield [], ".", b'\x1e\x1e\n', (4, b"", b"")
    yield [], "empty", data, (4, b"", b"")
    yield ["--stream"], ".", b"\x1e1\x1e2", (0, framed([[], 1], [[], 2]), b"")
    for mode in ["--stream", "--stream-errors"]:
        yield [mode], ".", data, (0, framed(*(e for v in records for e in events(v))), b"")
        for width in (8189, 8190, 8191, 8192, 16383):
            text = "a" * width + "雪\n"
            yield [mode], ".[1]|length", framed(text), (0, framed(len(text)), b"")

    def warning(msg):
        return b"jq: ignoring parse error: " + msg.encode() + b"\n"

    suffix = " (need RS to resync)"
    invalid = "Invalid numeric literal at line 3, column 0" + suffix
    bad = b"\x1e1\n\x1ebad\n\x1e2\n"
    yield [], ".", bad, (0, framed(1, 2), warning(invalid))
    yield ["-s"], ".", bad, (0, framed([1, 2]), warning(invalid))
    yield ["--stream"], ".", bad, (0, framed([[], 1], [[], 2]), warning(invalid))
    yield ["--stream-errors"], ".", bad, (0, framed([[], 1], [invalid, []], [[], 2]), b"")
    yield ["--stream-errors"], 'select(.[0]|type=="string")', bad, (0, framed([invalid, []]), b"")
    yield [], ".", b"\x1efalse\n\x1ebad\n", (1, framed(False), warning(invalid))
    yield [], ".", b"\x1e1\x1e2", (4, b"", warning("Potentially truncated top-level numeric value at line 1, column 3")
                                    + warning("Potentially truncated top-level numeric value at EOF at line 1, column 4"))
    yield [], ".", b"\x1efalse\x1e3\n", (0, framed(3), warning("Truncated value at line 1, column 7"))
    # jq 1.8.2 tests/shtest combines adjacent values and interrupted strings.
    head = b'1\x1e2 3\n[0,1\x1e[4,5]true"ab"{"c":4\x1e{}{"d":5,"e":6"'
    for tail, value, last in [(b"\x1efalse\n", False, (2, 41)), (b"false\n\x1enull", None, (3, 1))]:
        errors = b"".join(warning(f"Truncated value at line {line}, column {col}")
                          for line, col in [(2, 5), (2, 25), last])
        yield ["-s"], ".", head + tail, (0, framed([2, 3, [4, 5], True, "ab", {}, value]), errors)
    for payload, msg, path in [
        (b"", "Unfinished abandoned text at EOF at line 1, column 0", []),
        (b"unframed\n", "Unfinished abandoned text at EOF at line 2, column 0", []),
        (b'\x1e"abc', "Unfinished string at EOF at line 1, column 5", []),
        (b'\x1ebad', "Invalid numeric literal at EOF at line 1, column 4", []),
        (b'\x1e[1', "Unfinished JSON term at EOF at line 1, column 3", [0]),
        (b'\x1e{"x":', "Unfinished JSON term at EOF at line 1, column 6", ["x"]),
        (b'\x1etru\n', "Invalid literal at line 2, column 0" + suffix, []),
        (b'\x1e{bad}\n', "Invalid numeric literal at line 1, column 6" + suffix, [None]),
        (b'\x1e"\\q"\n', "Invalid escape at line 1, column 5" + suffix, []),
        (b'\x1e[1\x1e', "Truncated value at line 1, column 4", [0]),
        (b'\x1e{"x":\x1e', "Truncated value at line 1, column 7", ["x"]),
    ]:
        for flags in ([], ["--stream"]):
            yield flags, ".", payload, (4, b"", warning(msg))
        yield ["--stream-errors"], ".", payload, (0, framed([msg, path]), b"")
    msg = "Expected another array element at line 1, column 5" + suffix
    data = b"\x1e[1,]\n\x1e2\n"
    yield [], ".", data, (0, framed(2), warning(msg))
    yield ["--stream"], ".", data, (0, framed([[0], 1], [[], 2]), warning(msg))
    yield ["--stream-errors"], ".", data, (0, framed([[0], 1], [msg, [1]], [[], 2]), b"")


def check_sequences(program, jq):
    def check(exe, flags, query, data, expected):
        p = subprocess.run([exe, "-ce", "--seq", *flags, query], input=data, capture_output=True, timeout=10)
        actual = p.returncode, p.stdout, p.stderr
        if actual != expected:
            raise AssertionError((exe, flags, query, data[:100], str(expected)[:400], str(actual)[:400]))

    count = 0
    for case in sequence_cases():
        check(program, *case)
        if jq:
            check(jq, *case)
        count += 1

    def truncation(message, column):
        return wire(dict(kind="diagnostic", recoverable=True, line=1, column=column, path=[],
                         file="<stdin>", category="input", message=f"{message} at line 1, column {column}",
                         status=0, code="invalid_input")) + b"\n"

    adjacent = b"\x1e1\x1e2\n"
    numeric = "Potentially truncated top-level numeric value"
    # Put the second RS on both sides of the 8192-byte reader boundary.
    for padding in (0, 8189, 8190):
        check(program, ["--json-errors"], ".", b" " * padding + adjacent,
              (0, framed(2), truncation(numeric, padding + 3)))
    # The warning has status 0 even when -e sees no output and exits 4.
    check(program, ["--json-errors"], ".", b"\x1e1", (4, b"", truncation(numeric + " at EOF", 2)))
    check(program, ["--json-errors"], ".", b"\x1enull\x1e2\n",
          (0, framed(2), truncation("Truncated value", 6)))
    check(program, ["--json-errors"], ".", b"\x1efalse", (1, framed(False), b""))
    check(program, ["--json-errors"], ".", b'\x1e"x"\x1e1 \x1e2\n', (0, framed("x", 1, 2), b""))
    for mode in ("--stream", "--stream-errors"):
        check(program, [mode, "--json-errors"], ".", adjacent, (0, framed([[], 1], [[], 2]), b""))
        check(program, [mode, "--json-errors"], ".", b"\x1e1", (0, framed([[], 1]), b""))

    # A damaged text can contain apparent JSONL records. Ignore its entire
    # suffix, even if jq would accept a token before the next RS.
    bad = b'\x1e{"a":[1,]}\n99\n' + b'x' * 32768 + b'\n\x1e2\n'
    message = "Expected another array element at line 1, column 10 (need RS to resync)"
    diagnostic = dict(kind="diagnostic", recoverable=True, line=1, column=10, path=["a", 1],
                      file="<stdin>", category="input", message=message, status=0, code="invalid_input")
    check(program, ["--json-errors"], ".", bad, (0, framed(2), wire(diagnostic) + b"\n"))
    check(program, ["--json-errors", "--stream"], ".", bad,
          (0, framed([["a", 0], 1], [[], 2]), wire(diagnostic) + b"\n"))
    check(program, ["--json-errors", "--stream-errors"], ".", bad,
          (0, framed([["a", 0], 1], [message, ["a", 1]], [[], 2]), b""))
    check(program, ["--json-errors", "--stream"], 'select(.[0] == [])', bad,
          (0, framed([[], 2]), wire(diagnostic) + b"\n"))
    check(program, ["--stream-errors"], ".[1]|length", framed(True), (5, b"", b"Error: boolean (true) has no length\n"))
    return count


def check_limits(program):
    groups = ["--max-groups", "8"]
    budget = ["--max-group-bytes", "1000"]
    requires = b" requires -s and a streamable JSON group or distinct count\n"
    cases = [
        (["--stream", *budget], ".[0]", b"[1,2]\n", (2, b"", b"Error: --max-group-bytes" + requires)),
        (["--stream-errors", *groups], ".[0]", b"{", (2, b"", b"Error: --max-groups" + requires)),
        (["--seq", "--stream", *groups, *budget], ".[0]", framed([1, 2]),
         (2, b"", b"Error: --max-group-bytes" + requires)),
        (["-s", *groups, *budget], "group_by(.k) | length", b'{"k":1}\n{"k":1}\n', (0, b"1\n", b"")),
    ]
    for flags, query, data, expected in cases:
        p = subprocess.run([program, "-c", *flags, query], input=data, capture_output=True, timeout=10)
        actual = p.returncode, p.stdout, p.stderr
        if actual != expected:
            raise AssertionError((flags, query, expected, actual))
    return len(cases)


def run(program, query, data, slurp):
    if isinstance(slurp, tuple):
        flags = ["-c", *slurp]
    else:
        flags = ["-c", slurp] if isinstance(slurp, str) else ["-sc" if slurp else "-c"]
    proc = subprocess.run([program, *flags, "--argjson", "path", '["t"]', "--argjson", "min", "0",
                           "--arg", "k", "a", query], input=data, capture_output=True, timeout=10)
    return proc.returncode, proc.stdout, proc.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    # Path("./rjaq") drops the slash and makes subprocess search PATH.
    parser.add_argument("program")
    parser.add_argument("--baseline", help="Also compare with a previous rjaq release")
    parser.add_argument("--jq", help="also check stream filters and sequences with jq 1.8.2")
    args = parser.parse_args()
    if args.jq and subprocess.check_output([args.jq, "--version"]).strip() != b"jq-1.8.2":
        parser.error("--jq expects jq 1.8.2")
    sequences = check_sequences(args.program, args.jq)
    print(f"{sequences} JSON sequence cases passed" + (f" with {args.jq}" if args.jq else ""))
    checked = check_filters(args.program, args.jq)
    print(f"{checked} stream filter cases passed" + (f" with {args.jq}" if args.jq else ""))
    print(f"{check_limits(args.program)} input limit cases passed")
    count = 0
    for query, data, slurp in chain(cases(), slurped_lengths(), snapshot_cases(), trace_cases(), summary_cases(), group_cases(),
                                    group_tail_cases(), event_cases()):
        # A local definition keeps the control off all selective input paths.
        plain = run(args.program, "def original: .; original | (" + query + ")", data, slurp)
        fast = run(args.program, query, data, slurp)
        if fast != plain or fast[0] not in (0, 5):
            raise AssertionError((query, data[:100], slurp, str(fast)[:200], str(plain)[:200]))
        if args.baseline is not None and fast != run(args.baseline, query, data, slurp):
            raise AssertionError(("baseline", query, data[:100], slurp))
        count += 1
    print(f"{count} streaming comparisons matched stdout, diagnostics and exit status")


if __name__ == "__main__":
    main()
