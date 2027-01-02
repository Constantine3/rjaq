"""Compare jq regex and date results with independent checks and a jaq control."""

import argparse
import itertools
import json
import math
import os
import re
import subprocess


def run(program, code, data, zone):
    # Preserve empty and multiple outputs per input, including caught errors.
    wrapper = "[try (" + code + ') catch {"error": .}]'
    result = subprocess.run(
        [program, "-c", "--", wrapper],
        input=data,
        encoding="utf-8",
        capture_output=True,
        env={**os.environ, "TZ": zone},
        timeout=20,
    )
    if result.returncode or result.stderr:
        raise AssertionError(f"{program} {code!r} exited {result.returncode} {result.stderr}")
    lines = result.stdout.split("\n")
    if lines.pop():
        raise AssertionError(f"{program} {code!r} omitted the final newline")
    return [json.loads(line) for line in lines]


def check(candidate, reference, cases):
    count = 0

    def batch(code, rows, zone="UTC", *, expectation=None):
        nonlocal count
        data = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
        expected = run(reference, code, data, zone)
        actual = run(candidate, code, data, zone)
        if len(expected) != len(rows) or len(actual) != len(rows):
            raise AssertionError(
                f"{code!r} returned {len(expected)} and {len(actual)} records for {len(rows)} inputs"
            )
        for row, want, got in zip(rows, expected, actual):
            if expectation is not None:
                want = expectation(row, want)
            if json.dumps(want, sort_keys=True) != json.dumps(got, sort_keys=True):
                raise AssertionError(f"{code!r}, {zone}, {row!r} expected {want!r}, got {got!r}")
            count += 1

    cases(batch)
    return count


def time_cases(batch):
    # jq's mktime consumes whole civil seconds. Use the original UTC
    # instant independently of jaq's fractional extension. Keep the
    # other fields in this mixed-format comparison.
    def epoch_result(stamp, reference):
        if stamp == 253402300799:
            return [["9999-12-31T23:59:59Z", [9999, 11, 31, 23, 59, 59, 5, 364],
                     stamp, "9999-12-31 23:59:59 UTC +0000 UTC"]]
        if not isinstance(stamp, float):
            return reference
        (iso, civil, _, formatted), = reference
        # jq adds the original fraction after converting the whole instant.
        whole = math.floor(stamp)
        civil[5] = whole % 60 + (stamp - whole)
        return [[iso.removesuffix("Z").partition(".")[0] + "Z", civil, whole, formatted]]

    def iso_result(row, reference):
        # jq 1.8.2 accepts a UTC timestamp ending with whole seconds.
        # Keep independent checks for the corrected leap second, padded
        # year and invalid calendar day. The CLI tests compare both CLIs.
        if row == "1970-01-01T00:00:60Z":
            return [[59, "1970-01-01T00:00:59Z"]]
        if row == "0000-01-01T00:00:00Z":
            return [[-62167219200, row]]
        if row == "9999-12-31T23:59:59Z":
            return [[253402300799, row]]
        if row == "2023-02-29T00:00:00Z":
            return [{"error": f'date "{row}" is not a valid ISO 8601 datetime'}]
        return [{"error": f'date "{row}" does not match format "%Y-%m-%dT%H:%M:%SZ"'}]

    # Pin calendar normalization and whole seconds independently. jaq
    # rejects short arrays and carry, and its %.f can lose nanoseconds.
    def civil_result(row, reference):
        exact = {
            (1970, 0, 1, 0, 0, 0.123456789): [0, "1970-01-01 00:00:00.123456789"],
            (1970, 0, 1, 0, 0, 1.222222): [1, "1970-01-01 00:00:01.222222"],
            (1969, 11, 31, 23, 59, 59.9): [-1, "1969-12-31 23:59:59.9"],
            (2020, 0, 1, 0, 0, 60): [1577836860, "2020-01-01 00:01:00"],
            (2020, 0, 1, 0, 0, 1.999999999): [1577836801, "2020-01-01 00:00:01.999999999"],
            (2023, 1, 29, 0, 0, 0): [1677628800, "2023-03-01 00:00:00"],
            (1970, 0): [-86400, "1969-12-31 00:00:00"],
        }
        return [exact[tuple(row)]] if tuple(row) in exact else reference

    dirs = "a A b B c C d D e f F g G h H I j k l m M n p P Q r R s S t T u U V w W x X y Y z Z % + N v :z ::z :::z :Q 3f .3f .f 9f _d 0e -m ^A #b 6Y".split()
    batch(". as $f | 951789010.123456 | strftime($f)", ["%" + v for v in dirs])
    batch(". as $f | 0 | strftime($f)", ["%" + v for v in dirs])
    batch(
        "fromdate | [.,todate]",
        [
            "1970-01-01",
            "1970-01-01T00:00",
            "1970-01-01T00:00Z",
            "1970-01-01 00:00Z",
            "1970-01-01 00:00:00+02",
            "1970-01-01T00:00:00",
            "1970-01-01T00:00:60Z",
            "1970-01-01t00:00:00z",
            "1970-01-01T00:00:00+0230",
            "1969-12-31T23:59:59.9999999Z",
            "1970-01-01T00:00:00.123456789Z",
            "2024-02-29T12:34:56,123Z",
            "2024-01-01T12:00:00+01:00[Europe/Paris]",
            "0000-01-01T00:00:00Z",
            "-000001-01-01T00:00:00Z",
            "9999-12-31T23:59:59Z",
            "2023-02-29T00:00:00Z",
            "2000-12-31T24:00:00Z",
            "2012-02-29T23:59:59.000000Z",
            "2000-01-01T01:02:03.1-01:02",
            "19700101T010203Z",
            "2024-12-31t23:59:59.123456789012Z",
            "2024-07-15T10:11:12.5+00:00[UTC]",
        ],
        expectation=iso_result,
    )
    batch(
        '[todate,gmtime,(gmtime|mktime),(strftime("%F %T %Q %z %Z"))]',
        [
            -62167219200,
            -62167219201,
            -62198755200,
            -2100000.25,
            -65.9999,
            -1.25,
            -0.5,
            -0.000005,
            0,
            0.00001,
            1.5,
            3600.123,
            951782400,
            253402300799,
        ],
        expectation=epoch_result,
    )
    batch(
        ". as [$s,$fmt] | $s | strptime($fmt)",
        [
            ["1970-01-01", "%F"],
            ["2023-05-06", "%Y-%m-%d"],
            ["2024-2-9", "%Y-%m-%d"],
            ["20240229", "%Y%m%d"],
            ["2008", "%Y"],
            ["2024-02", "%Y-%m"],
            ["2024-02-29 03", "%F %H"],
            ["2020-02-29 03:04", "%F %R"],
            ["09:15:00", "%T"],
            ["2024-02-29 1:02:03", "%F %T"],
            ["2024-02-29 01:02:03", "%F %T"],
            ["Sat Mar  1 12:00:00 2025", "%a %b %e %T %Y"],
            ["29 February 2024", "%d %B %Y"],
            ["29 Feb 2024", "%d %b %Y"],
            ["02/29/24", "%D"],
            ["02/28/69", "%D"],
            ["2024-060", "%Y-%j"],
            ["2024-W09-4", "%G-W%V-%u"],
            ["12:01:02 AM 2/17/2023", "%I:%M:%S %p %m/%d/%Y"],
            ["0", "%s"],
            ["-1", "%s"],
            ["1970-01-01 00:00:00 +0200", "%F %T %z"],
            ["1970-01-01 00:00:00 +02:00", "%F %T %:z"],
            ["1970-01-01 00:00:00 UTC", "%F %T %Z"],
            ["1970-01-01 UTC", "%F %Q"],
            ["1970-01-01 Asia/Shanghai", "%F %Q"],
            ["1970-01-01 00:00:00.123456789", "%F %T.%f"],
            ["1970-01-01 00:00:00", "%F %T%.f"],
            ["1970-01-01 00:00:00.1", "%F %T%.f"],
        ],
    )
    batch(
        '[mktime,strftime("%F %T%.f")]',
        [
            [1970, 0, 1, 0, 0, 0.123456789],
            [1970, 0, 1, 0, 0, 1.222222],
            [1969, 11, 31, 23, 59, 59.9],
            [2020, 0, 1, 0, 0, 60],
            [2020, 0, 1, 0, 0, 1.999999999],
            [2024, 1, 29, 0, 0, 0],
            [2023, 1, 29, 0, 0, 0],
            [1970, 0],
        ],
        expectation=civil_result,
    )
    for zone in ["Asia/Kolkata", "America/New_York", "Europe/Vienna", "UTC"]:
        vals = [
            -1,
            0,
            1625119200,
            1636263000,
            1636266600,
            1710053999,
            1710054000,
            1729850400,
            2540311200,
        ]
        batch('[localtime,strflocaltime("%F %T %z %Z %Q")]', vals, zone)


def regex_match(row, control):
    # The patterns below have no backreferences. Check each capture slot
    # and advance one code point for a zero-width match, as fixed upstream.
    subject, pattern = row
    if pattern == r"\b{1}":
        return [{"error": "Regex failure: target of repeat operator is invalid"}]
    if pattern == r"(?mR)^\<\w+\>$":
        return [{"error": "Regex failure: undefined group option"}]
    if (("{" in pattern and pattern not in (r"\w{1,}", "(a*){2,3}"))
            or r"\<" in pattern or r"\>" in pattern):
        # In this grid the braces and angle brackets are literals. None
        # of the eight subjects includes those characters.
        assert not set(subject).intersection("{}<>")
        return []
    if not subject and pattern == r"\B":
        return [dict(offset=0, string="", length=0, captures=[])]
    regex = re.compile(pattern.replace("(?<", "(?P<"))
    names = {index: name for name, index in regex.groupindex.items()}
    results, start = [], 0
    while start <= len(subject) and (item := regex.search(subject, start)):
        captures = [
            dict(offset=item.start(i), length=item.end(i) - item.start(i),
                 string=item.group(i), name=names.get(i))
            for i in range(1, regex.groups + 1)
        ]
        results.append(dict(offset=item.start(), length=item.end() - item.start(),
                            string=item.group(), captures=captures))
        start = item.end() + (item.start() == item.end())
    return results


def regex_scan(row, control):
    return [m["string"] if "string" in m else m for m in regex_match(row, control)]


def regex_error(pattern, control):
    if pattern.startswith(("(?P", "(?u")):
        return [{"error": "Regex failure: undefined group option"}]
    if pattern == "(?R)":
        return [{"error": "Regex failure: unmatched close parenthesis"}]
    if pattern in (r"\w{4294967296}", "a{500000000}"):
        return [{"error": "Regex failure: too big number for repeat range"}]
    if pattern == "a{3,2}":
        return [{"error": "Regex failure: upper is smaller than lower in repeat range"}]
    if pattern == "{}" or pattern.startswith((r"\b{", r"\B{", r"\w{", r"\<{", r"[\<", r"[\b")):
        return [False]
    return control


def regex_cases(batch):
    # Word boundaries, half-boundaries and counted repetition share the
    # opening brace. Exercise both extracted text and zero-width offsets.
    edges = [
        r"\<", r"\>", r"\b", r"\B",
        r"\b{start}", r"\b{end}", r"\b{start-half}", r"\b{end-half}",
        r"\<\w+\>", r"\b{start}\w+", r"\w+\b{end}",
        r"\b{start-half}.", r".\b{end-half}", r"\b{1}", r"\b{1, 3}",
        r"\w{1, 3}", r"\w{ 2 }", r"\w{ 1 , 3 }?", r"\w{1,}", r"\w{0, 2}",
        r"\w{01, 02}", "\\w{1 , 2\t}", "\\w{1,\n 3}", "\\w{1,\u00a03}",
        r"(?x)\w{1, }", r"(?x)\w{1 2}", r"(?x)\w{1 , 3 } ?",
        r"(?x)\b{ s t a r t }", r"\<(?<word>\w+)\>", r"(?mR)^\<\w+\>$",
    ]
    subjects = ["", "a", "_", "!", "hello world", " foo!1_ ", "a\r\nb", "éA𐐀_b"]
    pairs = list(itertools.product(subjects, edges))
    batch(". as [$s,$p] | $s | scan($p)", pairs, expectation=regex_scan)
    batch('. as [$s,$p] | $s | match($p;"g")', pairs, expectation=regex_match)
    batch(
        '. as $p | "hello world" | test($p)',
        [
            r"\b{foo}", r"\b{end_half}", r"\b{start-half", r"\b{start }",
            r"\b{ start }", r"\b{", r"\B{start}", r"\<{end}",
            r"[\<\>]", r"[\b]", r"\w{1, }", r"\w{, 3}",
            r"\w{1,3,}", r"\w{1, 0}", r"\w{1, 2", r"\w{4294967296}",
        ],
        expectation=regex_error,
    )
    pats = [
        "",
        "^",
        "$",
        "^$",
        "a",
        r"\w+",
        r"\s+",
        r"\S+",
        r"\d+",
        r"\b",
        r"\B",
        r"\B\w*",
        r"[[:word:]]+",
        "[a-z]+",
        "[^b-z]+",
        "a*",
        "a+",
        "a?",
        ".*",
        ".+",
        ".*?",
        ".+?",
        "a|ab",
        "ab|a",
        "(a)?(b)?",
        "(a*)*",
        "(?:a*)+",
        "(a|)*",
        "(a|b)+",
        "(foo)|(a)",
        "(?<first>.)?(?<second>.)",
        "a{0,2}?",
        "(a*){2,3}",
        "(ab)?",
        "(ab)*",
        "(a?)*",
        r"\A.\z",
        r"[\w-]+",
        "[a-z&&[^b]]",
        "[a-z--[b]]",
        "(?i)ab",
        "(?i:a)b",
        "(?m)^.",
        r"\p{L}",
        "(?s:.)",
        "(?U).+",
        "[]a]+",
        "[[:^digit:]]+",
        "a(?-i)b",
        "a(?i)b",
        "(a(b))",
        "(?<a>a)?b(?<c>c)?",
    ]
    texts = ["", "a", "aa", "aab", "Abab", "aa\naa", "bb123", "é 𐐀 Aλ", " a\r\na\tb\n"]
    for flags in ["g", "gi", "gl", "gn", "gm", "gp"]:
        batch('. as [$s,$p] | $s | scan_($p;"' + flags + '")', list(itertools.product(texts, pats)))
    batch(
        '. as [$s,$p] | $s | match($p;"g")',
        list(
            itertools.product(
                ["aabc", "abA", "aa\n", "é雪𐐀"],
                [
                    "(a(b)?)",
                    "(a(?<tail>b)?)",
                    "(a)?(b)?",
                    r"\w*",
                    "x*",
                    ".*?",
                    "(a*)*",
                    "(a*){2,3}",
                ],
            )
        ),
        expectation=regex_match,
    )
    batch(
        '. as $p | "abc" | test($p)',
        [
            "[",
            "(",
            ")",
            "(?:",
            "(?=a)",
            "(?<!a)",
            "[z-a]",
            "[a-",
            "(?P<1>.)",
            "(?P<x>.)(?P<x>.)",
            "(?<x>.)",
            r"\1",
            r"\xFF",
            r"\pL",
            r"\d++",
            "a{3,2}",
            "a{500000000}",
            "*",
            "?",
            "{}",
            "(?u)ab",
            "(?>x)",
            "(?R)",
            r"\Qabc\E",
        ],
        expectation=regex_error,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", help="path to the rjaq binary")
    parser.add_argument(
        "--reference", required=True, help="jaq executable at the upstream test revision"
    )
    args = parser.parse_args()
    regex_count = check(args.candidate, args.reference, regex_cases)
    time_count = check(args.candidate, args.reference, time_cases)
    if (regex_count, time_count) != (3360, 230):
        raise AssertionError(
            f"unexpected inventory of {regex_count} regex and {time_count} date cases"
        )
    print(
        f"{args.candidate} passed {regex_count} regex and {time_count} date/time cases "
        f"using {args.reference} with separate jq regex and time expectations"
    )
