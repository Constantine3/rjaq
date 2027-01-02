"""Exercise routine jaq filters against a reference CLI on deterministic inputs.

Each row runs one named filter, including generators with zero or several
results. Compact output is compared byte for byte so order, number spelling,
binary strings, missing values and explicit nulls stay observable. Special
functions use a numerical tolerance. Process filters run in isolation.
"""

import argparse
import json
import math
from pathlib import Path
import subprocess
import time


def groups(jaq_release=False):
    words = ["", "a", "aba", "ababa", "ab a\nab", "a b c", "Bé雪🚀a", "\tA\u00a0\n"]
    numbers = [0, -1, 9, -2.5, 1.25, 123456789012345678901234567890]
    arrays = [[], [0], [3, 1, 2, 1], [False, None, "", [], {}], ["b", "a", "b"]]
    objects = [{}, {"b": 1, "a": 2}, {"": None, "雪": [2, 3], "x": {"k": True}}]
    mixed = [None, True, False, *words, *numbers, *arrays, *objects]
    yield mixed, """type true false null empty not values booleans nulls arrays
        numbers strings objects scalars iterables normals finites isnumber
        isstring isobject isarray isboolean isnan isfinite isinfinite isnormal
        tostring tojson @text @json""".split()
    yield mixed, ["select(.!=null)", "isempty(values)", "recurse", "paths", "paths(scalars)",
                  "walk(if isnumber then .+1 else . end)", "recurse(.[]?)",
                  "recurse(.[]?; .!=null)"]
    yield words, """length utf8bytelength explode tobytes ascii_downcase ascii_upcase
        trim ltrim rtrim @uri encode_uri @base64 encode_base64""".split()
    yield [*words, "%31%20%2F", "a+b%23c", "%E9%9B%AA"], ["@urid", "decode_uri"]
    yield ["", "YQ==", "YWJj", "AAEC", "8J+agA=="], ["@base64d", "decode_base64"]
    yield [*words, "A&B > 'x' < \"", "&amp;lt; &#39; &quot;", "$foo *"], [
        "@html", "@htmld", "@sh", "escape_sh", "escape_html", "unescape_html"]
    yield words, [f'{name}("a")' for name in
                  "startswith endswith contains indices index rindex ltrimstr rtrimstr split".split()]
    yield words, [f'{name}("(?<word>[a-z]+)"{flags})'
                  for name in "test capture match scan splits".split()
                  for flags in ("", '; "i"')]
    yield words, [f'{name}("a+"; "g")' for name in
                  "matches split split_ split_matches scan_".split()]
    yield words, [f'{name}("(?<letter>a)"; .letter + "!"{flags})'
                  for name in ("sub", "gsub") for flags in ("", '; "i"')]
    yield [[{"name": "left", "string": "ab"}, {"name": None, "string": "x"}], []], [
        "capture_of_match"]
    yield [[], [0, 32, 65, 0x10FFFF], [233, 38634, 128640]], ["implode"]
    yield [True, False, "true", "false"], ["toboolean"]
    yield [*numbers, "-1.25", "1e-15", "2.00", "12345678901234567890"], ["tonumber"]
    if jaq_release:
        # jaq 3.2.0 exposes this helper. The later development tree removed it.
        yield [1, -2, "0", "true", "null", '"雪"', "[2]", '{"n":3}', "", "1 false 3"], [
            "totype(isnumber; {other:.})"]
    yield numbers, ["abs", "length"]
    yield [0, -3, 3, 4], ["hypot(.; 4)", "nextafter(.; 1)", "nexttoward(.; -1)",
                          "nan", "infinite"]
    yield [0, -3, 0.125, 1.5, -2.5, 1024], [
        *"floor ceil trunc round nearbyint rint modf frexp fabs".split(),
        "copysign(.; -1)", "fdim(.; 1)", "fmax(.; 1)", "fmin(.; 1)", "fmod(.; 2)",
        "remainder(.; 2)", "drem(.; 2)", "ldexp(.; 1)", "scalbln(.; -1)",
        "scalb(.; 3)", "pow(.; 2)", "fma(.; 2; 3)"]
    yield [0.5, 1, 2, 16, 256], ["log2", "ilogb", "logb", "significand", "sqrt"]
    yield [*arrays, *objects], [
        *"all any keys keys_unsorted key_values to_entries length".split(),
        "all(values)", "any(isnumber)", "map(type)", "map_values([.,type])",
        "with_entries(.value |= type)", "path(.[])", "path_value(.[])",
        "first(.[])", "last(.[])", "nth(1; .[])", "skip(1; .[])", "limit(2; .[])",
        "all(.[]; .!=null)", "any(.[]; isstring)", "add(.[] | select(isnumber))"]
    yield arrays, [
        *"first last sort reverse unique min max flatten".split(),
        "has(-1)", "nth(-2)", "join(\" | \")", "flatten(1)", "combinations(2)",
        "contains([1])", "indices([1])", "index(1)", "rindex(1)", "del(.[0]?)"]
    yield [[], [0], [1, 1, 2, 3, 5]], ["bsearch(2)", "add"]
    yield [[], [[1, 2], [3]], [[0], [], [4]], [["α"], ["β", "γ"]]], [
        "transpose", "combinations"]
    yield [[], [{"k": 2, "v": "a"}, {"k": 1, "v": "b"}, {"k": 2, "v": "c"}]], [
        f"{name}(.k)" for name in
        "group_by sort_by unique_by min_by max_by min_by_or_empty max_by_or_empty".split()]
    yield objects, ['has("a")', 'getpath(["x","k"])', 'setpath(["a"]; 5)',
                    'pick(.a,.b)', 'del(.b)']
    yield [{"b": 2, "x": {"k": 3, "a": 4}}, objects[-1]], ['delpaths([["b"],["x","k"]])']
    yield ["a", "b", "c"], ['in({a:1,b:null})', 'inside("abc")']
    yield [[], [{"key": "x", "value": 1}, {"key": "x", "value": 2}]], ["from_entries"]
    yield [0, 1, 3, 6], ["range(.)", "range(1; .)", "range(.; 0; -2)",
                         "while(.>0; .-1)", "until(.==0; .-1)"]
    yield [[], ["a", "b,c", "x\ty", "line\nbreak", 4, None, True]], [
        "@csv", "@tsv", "tocsv", "totsv", "@sh"]
    yield ["a,1\nb,2\n", '"a,b",,true'], ["fromcsv"]
    yield ["a\t1\nb\t2\n", "\t2\ttrue"], ["fromtsv"]
    if not jaq_release:
        yield ["level=info n=2\nlevel=warn n=3", 'msg="hello world"'], ["fromlogfmt"]
        yield [{"level": "warn", "msg": "a b", "n": 1}], ["tologfmt"]
    yield ["true 1 null", '[[],{"k":1}]', '"hi"'], ["fromjson"]
    yield ["a: 1\nb: 2\n", "---\ntrue\n---\nfalse"], ["fromyaml"]
    yield ['[config]\nname = "demo"\nenabled = true', "ids = [1, 2]"], ["fromtoml"]
    yield [{"level": "warn", "msg": "a b", "n": 1}], ["totoml"]
    yield mixed, ["toyaml"]
    yield [0, 86400, 951782400, 1609459200], [
        "gmtime", "localtime", "todate", "todateiso8601",
        'strftime("%F %T")', 'strflocaltime("%F %T")',
    ]
    yield ["1970-01-01T00:00:00Z", "2000-02-29T00:00:00Z"], ["fromdate", "fromdateiso8601"]
    yield [[1970, 0, 1, 0, 0, 0, 4, 0], [2000, 1, 29, 0, 0, 0, 2, 59]], ["mktime"]
    yield ["1970-01-01", "2000-02-29"], ['strptime("%F")']


# Only use finite arguments inside each function's real domain. Special
# functions are approximations, so compare numbers with an explicit tolerance.
def floating_groups():
    yield [0.125, 0.25, 0.5, 0.75], [
        *"""acos asin asinh atan atanh cbrt cos cosh erf erfc exp exp10 exp2
        expm1 gamma j0 j1 lgamma log log10 log1p pow10 sin sinh tan tanh tgamma
        y0 y1""".split(), "atan2(.; 1)", "jn(2; .)", "yn(2; .)"]
    yield [1, 2, 3.5, 16], ["acosh"]


def process_cases():
    for name in ("debug", "debug_empty", "stderr", "stderr_empty", "error", "error_empty",
                 "halt", "halt_error"):
        yield (name, 0), name, b'42\n'
    for name, arg in [("debug", '"tag"'), ("error", '"hello"'), ("halt", 13), ("halt_error", 12)]:
        yield (name, 1), f"{name}({arg})", b'42\n'
    for name in ("input", "input_filename", "inputs"):
        yield (name, 0), name, b"42\n7\n9\n"
    yield ("env", 0), "env.RJAQ_TEST", b"null\n"
    yield ("repeat", 1), "limit(3; repeat(.))", b'42\n'
    yield ("now", 0), "now", b'null\n'


# No inherited secrets and no dependence on the developer's time zone.
ENV = {"TZ": "UTC", "LC_ALL": "C", "RJAQ_TEST": "fixture"}


def process(program, signature, code, data):
    flags = "-nc" if signature[0] in ("input", "input_filename", "inputs") else "-c"
    start = time.time()
    result = subprocess.run([program, flags, "--", code], capture_output=True, env=ENV,
                            input=data, timeout=10)
    if signature == ("now", 0):
        if (result.returncode or result.stderr
                or not start - 1 <= float(result.stdout) <= time.time() + 1):
            raise AssertionError(f"{program} clock reading outside test interval")
        return None
    return result.returncode, result.stdout, result.stderr


def run(program, code, rows):
    data = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode()
    result = subprocess.run([program, "-c", "--", f"[{code}]"], input=data,
                            capture_output=True, env=ENV, timeout=10)
    lines = result.stdout.split(b"\n")
    if result.returncode or result.stderr or len(lines) != len(rows) + 1 or lines[-1]:
        raise AssertionError(f"{program} {code!r} returned {result.returncode}, "
                             f"stderr {result.stderr[:300]!r}, stdout {result.stdout[:300]!r}")
    return lines[:-1]


def outer_signature(code):
    # Only the outer call uses argument separators in this corpus.
    name, args, _ = code.partition("(")
    return name, code.count(";") + 1 if args else 0


def reference_signatures(jaq_release):
    """Report the retained reference signatures for the offline inventory."""
    signatures = {outer_signature(code) for _, calls in groups(jaq_release) for code in calls}
    signatures.update(outer_signature(code) for _, calls in floating_groups() for code in calls)
    signatures.update(signature for signature, _, _ in process_cases())
    return signatures


def check_floating(code, row, want, got):
    def number(answer):
        values = json.loads(answer)
        # bool is an int subclass and math.isclose(False, 0) succeeds.
        if not isinstance(values, list) or len(values) != 1 or type(values[0]) not in (int, float):
            raise ValueError("expected a single number in an array")
        if not math.isfinite(values[0]):
            raise ValueError("expected a finite number")
        return values[0]

    mismatch = f"{code!r} on {row!r} expected {want!r}, got {got!r}"
    try:
        x, y = number(want), number(got)
        if not math.isclose(x, y, rel_tol=1e-12, abs_tol=1e-14):
            raise AssertionError(mismatch)
    except (ValueError, OverflowError) as error:
        raise AssertionError(mismatch) from error


def check(candidate, reference, source, jaq_release=False):
    signatures = set()
    count = 0
    for rows, calls in groups(jaq_release):
        for code in calls:
            signatures.add(outer_signature(code))
            expected = run(reference, code, rows)
            if code == "fromjson":
                if expected[0] != b"[true,1,null]":
                    raise AssertionError(f"unexpected jaq multi-value input: {expected[0]}")
                expected[0] = b"[null]"
                actual = run(candidate, "try fromjson catch null", rows)
            elif code == "tonumber":
                # probe.tonumber/peer retains the jq decimal exponent.
                index = rows.index("1e-15")
                if expected[index] != b"[1e-15]":
                    raise AssertionError(f"unexpected jaq decimal: {expected[index]}")
                expected[index] = b"[1E-15]"
                actual = run(candidate, code, rows)
            elif code == 'join(" | ")':
                if expected[3] != b'["false | null |  | [] | {}"]':
                    raise AssertionError(f"unexpected jaq join: {expected}")
                expected[3] = json.dumps(['string ("false |  |  | ") and array ([]) cannot be added']).encode()
                actual = run(candidate, f"try ({code}) catch .", rows)
            elif code == "flatten(1)":
                if rows[0] != [] or expected[0] != b"[null]":
                    raise AssertionError(f"unexpected jaq empty flatten: {expected[0]}")
                expected[0] = b"[[]]"  # probe.flatten/empty
                actual = run(candidate, code, rows)
            elif code == "has(-1)":
                if expected != [b"[false]"] + [b"[true]"] * 4:
                    raise AssertionError(f"unexpected jaq negative index: {expected}")
                expected = [b"[false]"] * len(rows)
                actual = run(candidate, code, rows)
            elif code == "with_entries(.value |= type)":
                # Keep the peer's map results separate. jq needs a string
                # key for each nonempty array (probe.entries/arrays).
                maps = [b'[{0:"number"}]', b'[{0:"number",1:"number",2:"number",3:"number"}]',
                        b'[{0:"boolean",1:"null",2:"string",3:"array",4:"object"}]',
                        b'[{0:"string",1:"string",2:"string"}]']
                if expected[1:5] != maps:
                    raise AssertionError(f"unexpected jaq numeric keys: {expected}")
                expected[1:5] = [b'["Cannot use number (0) as object key"]'] * 4
                actual = run(candidate, f"try ({code}) catch .", rows)
            else:
                actual = run(candidate, code, rows)
            # Preserve the peer's observations while using the pinned jq
            # output for JSON numbers (tests/jq/cases.jsonl, probe.finite).
            if code in ("nan", "infinite"):
                peer, jq = ((b"[NaN]", b"[null]") if code == "nan"
                            else (b"[Infinity]", b"[1.7976931348623157e+308]"))
                if expected != [peer] * len(rows):
                    raise AssertionError(f"unexpected jaq control for {code}: {expected}")
                expected = [jq] * len(rows)
            for row, want, got in zip(rows, expected, actual):
                if got != want:
                    raise AssertionError(f"{code!r} on {row!r} expected {want!r}, got {got!r}")
                count += 1
    for rows, calls in floating_groups():
        for code in calls:
            signatures.add(outer_signature(code))
            expected = run(reference, code, rows)
            actual = run(candidate, code, rows)
            for row, want, got in zip(rows, expected, actual):
                check_floating(code, row, want, got)
                count += 1
    for signature, code, data in process_cases():
        signatures.add(signature)
        expected = process(reference, signature, code, data)
        actual = process(candidate, signature, code, data)
        if signature[0] in ("error", "error_empty"):
            peer = b'Error: "hello"\n' if signature[1] else b"Error: 42\n"
            if expected != (5, b"", peer):
                raise AssertionError(f"unexpected jaq error control for {code}: {expected}")
            detail = b": hello\n" if signature[1] else b" (not a string): 42\n"
            expected = (5, b"", b"jq: error (at <stdin>:1)" + detail)
        if signature == ("input_filename", 0):
            if expected != (0, b'"<stdin>"\n', b""):
                raise AssertionError(f"unexpected jaq input_filename control: {expected}")
            expected = (0, b"null\n", b"")
        if actual != expected:
            raise AssertionError(f"{code!r} expected {expected!r}, got {actual!r}")
        count += 1
    if source:
        from upstream.registry import RETIRED, signatures as collect
        expected = set(collect(source)) - RETIRED
        if signatures != expected:
            raise AssertionError(f"missing {expected - signatures}, extra {signatures - expected}")
    names = {name for name, _ in signatures}
    inventory = count, len(signatures), len(names)
    expected_inventory = (2156, 256, 229) if jaq_release else (2149, 257, 230)
    if inventory != expected_inventory:
        raise AssertionError(f"unexpected count of cases, signatures and names {inventory}")
    print(f"{candidate} passed {count} cases (jaq control {reference}, jq JSON numbers) across "
          f"{len(signatures)} signatures and {len(names)} names")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", help="path to rjaq")
    reference = parser.add_mutually_exclusive_group(required=True)
    reference.add_argument("--reference", help="path to the pinned development build of jaq")
    reference.add_argument("--jaq-release", help="path to the official jaq 3.2.0 binary")
    parser.add_argument("--source", type=Path, help="check signatures against matching jaq source")
    args = parser.parse_args()
    check(args.candidate, args.jaq_release or args.reference, args.source, bool(args.jaq_release))
