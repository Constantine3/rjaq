"""Seeded evaluator properties and examples for lazy filters and lexical scoping."""

import argparse
import itertools
import json
import math
import random
import subprocess
from collections import defaultdict


def slice_records():
    for n in range(20):
        text = ("a🚀雪e\u0301" * 4)[:n]
        bounds = sorted({-2**63, -n - 1, -n, -1, 0, 1, n - 1, n, n + 1, 2**63 - 1})
        for i, j in itertools.product(bounds, repeat=2):
            yield {"xs": list(range(n)), "s": text, "i": i, "j": j}


def cases(jaq=False):
    rng = random.Random(0x5EED)
    # These are string data, even when emitted as literal UTF-8.
    for separator in ("\u0085", "\u2028", "\u2029"):
        text = f"a{separator}b"
        yield "[.xs[.i],.xs[.i:.j],.s[.i:.j]]", {"xs": [], "s": text, "i": 0, "j": 3}, [None, [], text]

    # Check signed index normalization with independent Python slice semantics.
    for record in slice_records():
        items, text, i, j = (record[k] for k in ("xs", "s", "i", "j"))
        yield "[.xs[.i],.xs[.i:.j],.s[.i:.j]]", record, [
            items[i] if -len(items) <= i < len(items) else None, items[i:j], text[i:j]]
        copied = items.copy()
        copied[i:j] = [99, 98]
        yield ".xs[.i:.j] = [99,98] | .xs", record, copied

    for _ in range(1500):
        xs = [rng.randint(-1000, 1000) for _ in range(rng.randrange(20))]
        factor = rng.randrange(-5, 6)
        common = {"a": xs, "factor": factor}
        yield ".factor as $k | .a | map(. * $k)", common, [x * factor for x in xs]
        yield "def scale($k; f): [f * $k]; scale(.factor; .a[])", common, [x * factor for x in xs]
        yield "reduce .[] as $x (0; . + $x)", xs, sum(xs)
        yield "[foreach .[] as $x (0; . + $x)]", xs, list(itertools.accumulate(xs))
        yield "(.[] | select(. < 0)) *= -1", xs, [abs(x) for x in xs]
        yield "map_values(., .+1)", xs, [y for x in xs for y in (x, x + 1)]
        yield "del(.[] | select(. <= 0))", xs, [x for x in xs if x > 0]
        yield "[paths(numbers) as $p | [$p,getpath($p)]]", xs, [[[i], x] for i, x in enumerate(xs)]
        yield "[.[] | {v: ., k: abs}] | sort_by(.k) | map(.v)", xs, sorted(xs, key=abs)
        yield "group_by(. < 0)", xs, [list(g) for _, g in itertools.groupby(
            sorted(xs, key=lambda x: x < 0), key=lambda x: x < 0)]
        i, j, step = rng.randrange(-20, 20), rng.randrange(-20, 20), rng.choice([-5, -1, 1, 2, 4])
        yield "[range(.[0];.[1];.[2])]", [i, j, step], list(range(i, j, step))
        if not jaq and i < 0:
            yield "[try limit(.[0]; repeat(.[1])) catch .]", [i, j], ["limit doesn't support negative count"]
        else:
            yield "[limit(.[0]; repeat(.[1]))]", [i, j], [j] * max(0, i)

    for length in range(24):
        items = list(range(length))
        for count in [-2**63, -1, 0, 0.01, 1, 1.25, 3, length - 1, length, length + 1, 2**63]:
            n = max(0, math.ceil(count) if jaq else math.floor(count))
            record = {"xs": items, "n": count}
            for op, wanted in [("skip", items[n:]), ("limit", items[:max(0, math.ceil(count))]),
                               ("nth", items[n:n+1])]:
                if count < 0 and not jaq:
                    msg = f"{op} doesn't support negative " + ("indices" if op == "nth" else "count")
                    yield f"[try {op}(.n; .xs[]) catch .]", record, [msg]
                    yield f"[try path({op}(.n; .xs[])) catch .]", record, [msg]
                    continue
                yield f"[{op}(.n; .xs[])]", record, wanted
                yield f"[path({op}(.n; .xs[]))]", record, [["xs", j] for j in wanted]
        yield "[path(recurse(.[]?))]", items, [[]] + [[j] for j in items]
        yield "[path(until(isnumber;.[]))]", items, [[j] for j in items]
        yield "[path(while(isarray;.[]))]", items, [[]]

    # jq restarts the generator for each index. jaq stops at the first success.
    # An indexed assignment applies every parameter binding to the last state.
    for size in range(1, 25):
        xs = list(range(size))
        for ids in ([], [0, 0], [size - 1, 0], [size, 0, 1], [size, size + 1]):
            record = {"xs": xs, "ids": ids}
            valid = [i for i in ids if i < size]
            selected = valid[:1] if jaq else valid
            yield "[nth(.ids[]; .xs[])]", record, selected
            yield "[path(nth(.ids[]; .xs[]))]", record, [["xs", i] for i in selected]
            changed = xs.copy()
            for i in valid:
                changed[i] += 1
            yield ("def slot($i): .xs[$i]; slot(.ids[]) += 1 | .xs",
                   {"xs": xs, "ids": valid}, changed)
        for start, end in ((0, 1), (-size, -1), (size, 2), (1, -1)):
            record = {"xs": xs, "a": start, "b": end}
            yield ('.xs[{("start"|tobytes):.a,end:.b,(null):0}]', record, xs[start:end])

    # Key expressions resolve before the new bindings, in every fold iteration.
    for key in ("id", "雪", "old", "a.b", ""):
        rows = [{"next": "new", "fields": {key: n, "new": -n}} for n in range(1, 6)]
        yield (".key as $k | [foreach .rows[] as {next:$k, fields:{($k):$v}} "
               "(0; . + $v; [$k,.])]"), {"key": key, "rows": rows}, [
            ["new", n] for n in (1, 3, 6, 10, 15)]
    yield r'[{"\(keys[])"}]', {"x": 1, "y": 2}, [
        {"x": 1}, {"x": 2}, {"y": 1}, {"y": 2}]

    # Keep shared path cases in the peer comparison.
    obj = {"x": 1, "y": 2}
    for code, expected in [
        ('[setpath((["x"],["y"]); 5)]', [{"x": 5, "y": 2}, {"x": 1, "y": 5}]),
        ('getpath((["x"],["y"])) |= .+1', {"x": 2, "y": 3}),
        ('getpath((["x"],["y"])) |= empty', {}),
        ("getpath(empty) |= error", obj),
        ("[getpath([]) |= (1,2)]", [1, 2]),
        ("[getpath([]) |= empty]", []),
        ("[getpath(([],error)) |= empty]", []),
    ]:
        yield code, obj, expected

    # Each example should return a single JSON value. Unused branches must
    # stay unevaluated, including a later generator that would never finish.
    for code, expected in [
        ("[1,2] | (if true,false then .[0] else .[1] end) += 1", [2,3]),
        ("[1,2] | (if empty then .[0] else .[1] end) += 1", [1,2]),
        ("[1,2] | (select(true,true) | .[0]) += 1", [3,2]),
        ("[1,2] | (if true,true then .[0] else . end) |= empty", []),
        ("[1,2] | [path(label $x | .[],break $x,.)]", [[0], [1]]),
        ("[limit(null;error)]", []) if jaq else
        ("[try limit(null;error) catch .]", ["limit doesn't support negative count"]),
        ('try (1 + "a") catch .', 'cannot calculate 1 + "a"'),
        ("[limit(4; 1 | recurse(., error))]", [1] * 4),
        ("[limit(2; [1,2] | recurse(.[]?,error))]", [[1, 2], 1]),
        ("[limit(3; . | recurse(repeat(1)))]", [None, 1, 1]),
        ("[limit(0;error)]", []),
        ("[nth(-1;4,5,6)]", [4]) if jaq else
        ("[try nth(-1;4,5,6) catch .]", ["nth doesn't support negative indices"]),
        ("[1,2] | [path(first),path(last),path(nth(0))]", [[0], [-1], [0]]),
        ("[null,2] | [path(.[] // .)]", [[0], [1]] if jaq else [[1]]),
        ("{a:1} | path(.b // .a)", ["a"]),
        ("[1,2,3] | nth({start:1,end:null})", [2, 3]),
        ("[0] | .[9223372036854775808]", None),
        ("[0,1] | [try (.[] | if .==0 then error else . end) catch 9]", [9]),
        ("try (error(41) = 1) catch . + 1", 42),
        ("def f: 1; def g: f; def f: 2; [g,f]", [1, 2]),
        ("def true: 3; def empty: 7; [true,empty]", [3, 7]),
        ("def f(a): 2 as $x | a; 7 as $x | f($x)", 7),
        ("{(true):1,(false):2} == {(false):2,(true):1}", True),
        ("({(1):{a:1}} * {(1):{b:2}}) | .[1]", {"a": 1, "b": 2}),
        ('{a:1}.[("a"|tobytes)]', 1),
        ('("a"|tobytes)*3 | tostring', "aaa"),
        ("def loop($n): if $n==0 then . else loop($n-1) end; 7|loop(50000)", 7),
    ]:
        yield code, None, expected


def jq_cases():
    # Check jq-only expectations separately from the jaq comparisons.
    yield "try .[1:2] catch .", None, None
    yield "try .[{}] catch .", [1], "Array/string slice indices must be integers"
    for record in slice_records():
        yield 'try (.s[.i:.j] = "☀" | .s) catch .', record, "Cannot update string slices"
    obj = {"x": 1, "y": 2}
    for code, expected in [
        ("[1,2] | [foreach .[] as $x (0; .+$x, .-$x)]", [1, -1, 1, -3]),
        ("try [input,inputs,1] catch .", "break"),
        ("[delpaths([[]])]", [None]),
        ("try delpaths([[],3]) catch .", "Path must be specified as array, not number"),
        ('try delpaths({a:["x"]}) catch .', "Paths must be specified as an array"),
        ('try delpaths([{field:"x"}]) catch .', "Path must be specified as array, not object"),
        ('try getpath({field:"x"}) catch .', "Path must be specified as an array"),
        ('try path(getpath({field:"x"})) catch .', "Path must be specified as an array"),
        ('try setpath({field:"x"}; 5) catch .', "Path must be specified as an array"),
        ("try getpath({}) catch .", "Path must be specified as an array"),
        ("[del(getpath([]))]", [None]),
        ("try getpath(3) catch .", "Path must be specified as an array"),
        ("try delpaths(null) catch .", "Paths must be specified as an array"),
        ("[1,2] | [try (.a = 2) catch .]", ['Cannot index array with string ("a")']),
        ("[10,20,30,40] | (.[0],.[1]) |= empty", [30, 40]),
        ("{} | .a.b = 1", {"a": {"b": 1}}),
        ("[0] | try (.[2] = 2) catch .", [0, None, 2]),
    ]:
        yield code, obj, expected


def check(program, groups):
    count = 0
    for code, pairs in groups.items():
        source = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x, _ in pairs)
        proc = subprocess.run([program, "-c", "--", code], input=source.encode("utf-8"),
                              capture_output=True, timeout=15)
        if proc.returncode or proc.stderr:
            raise AssertionError(f"{program} {code} exited {proc.returncode}, stderr: {proc.stderr[:300]!r}")
        # Text mode normalizes CRLF, and splitlines also splits JSON strings.
        lines = proc.stdout.split(b"\n")
        if lines.pop():
            raise AssertionError(f"{code} missing final LF after record {len(lines) + 1}")
        if len(lines) != len(pairs):
            raise AssertionError(f"{code} emitted {len(lines)} records for {len(pairs)} inputs")
        for row, ((value, expected), line) in enumerate(zip(pairs, lines), 1):
            if b"\r" in line:
                raise AssertionError(f"{code} unexpected CR in record {row}")
            try:
                got = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise AssertionError(f"{code} invalid UTF-8 JSON in record {row}: {error}") from error
            if json.dumps(got) != json.dumps(expected):
                raise AssertionError(f"{code} on {value!r}: {got!r} != {expected!r}")
            count += 1
    print(f"{program} passed {count} evaluator cases across {len(groups)} filters")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--reference")
    parser.add_argument("--jq")
    args = parser.parse_args()
    groups = defaultdict(list)
    for code, value, expected in cases():
        groups[code].append((value, expected))
    check(args.program, groups)
    # jq rejects non-string object keys. With an XJON source the first
    # numeric path component still builds an array as in setpath.
    numeric = "{(1):2,(3):4} | pick(.[1]) | to_entries"
    check(args.program, {numeric: [(None, [{"key": 0, "value": None}, {"key": 1, "value": 2}])]})
    if args.jq:
        check(args.jq, {code: pairs for code, pairs in groups.items()
                        if any(token in code for token in ("limit(.", "skip(.", "nth(.", "nth(-", "limit(null"))})
    if args.reference:
        groups = defaultdict(list)
        for code, value, expected in cases(jaq=True):
            groups[code].append((value, expected))
        for record in slice_records():
            chars = list(record["s"])
            chars[record["i"]:record["j"]] = "☀"
            groups['.s[.i:.j] = "☀" | .s'].append((record, "".join(chars)))
        groups["try .[1:2] catch ."].append((None, "cannot use null as rangeable (array or string)"))
        groups["[1,2,3] | nth({start:1})"].append((None, [2, 3]))
        groups[numeric].append((None, [{"key": 1, "value": 2}]))
        check(args.reference, groups)
        check(args.reference, {"[input,inputs,1]": [(None, [1])]})
    specific = defaultdict(list)
    for code, value, expected in jq_cases():
        specific[code].append((value, expected))
    check(args.program, specific)
    if args.jq:
        check(args.jq, specific)
