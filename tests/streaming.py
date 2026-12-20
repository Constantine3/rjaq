"""Compare streaming plans with ordinary evaluation, including errors and fallbacks."""

import argparse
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


def run(program, query, data, slurp):
    proc = subprocess.run([program, "-sc" if slurp else "-c", "--argjson", "min", "0",
                           "--arg", "k", "a", query], input=data, capture_output=True, timeout=10)
    return proc.returncode, proc.stdout, proc.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--baseline", type=Path, help="Also compare with a previous rjaq release")
    args = parser.parse_args()
    count = 0
    for query, data, slurp in cases():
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
