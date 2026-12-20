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


def run(program, query, data, slurp):
    flags = ["-c", slurp] if isinstance(slurp, str) else ["-sc" if slurp else "-c"]
    proc = subprocess.run([program, *flags, "--argjson", "path", '["t"]', "--argjson", "min", "0",
                           "--arg", "k", "a", query], input=data, capture_output=True, timeout=10)
    return proc.returncode, proc.stdout, proc.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--baseline", type=Path, help="Also compare with a previous rjaq release")
    args = parser.parse_args()
    count = 0
    for query, data, slurp in chain(cases(), snapshot_cases(), event_cases()):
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
