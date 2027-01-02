"""Exercise builtins in batches with independent expected values from Python."""

import argparse
import base64
import datetime
import itertools
import json
import math
import os
import random
import re
import subprocess
import urllib.parse
import zoneinfo


def fixtures(jaq_release=False, jaq=False):
    mixed = [None, False, True, 0, 10, "", [], {}]
    yield "[[.[]|values], [.[]|scalars], [.[]|iterables], [.[]|type]]", mixed, [
        mixed[1:], mixed[:6], mixed[6:],
        ["null", "boolean", "boolean", "number", "number", "string", "array", "object"],
    ]
    yield "[[.[]|nulls],[.[]|booleans],[.[]|numbers],[.[]|strings],[.[]|arrays],[.[]|objects]]", mixed, [
        [None], [False, True], [0, 10], [""], [[]], [{}],
    ]
    yield "[nan|isnan, isfinite, isnormal]", None, [True, True, False]
    yield "[infinite|isinfinite, isfinite, isnormal]", None, [True, False, False]
    yield "[keys,keys_unsorted,key_values,(to_entries|from_entries)]", {"b": 1, "a": None}, [
        ["a", "b"], ["b", "a"], [["b", 1], ["a", None]], {"b": 1, "a": None},
    ]
    yield "from_entries", [{"key": "x", "value": 1}, {"key": "x", "value": 2}], {"x": 2}
    if jaq:
        yield "[first,last,nth(-2),nth(99),has(-4),has(-5),has({start:80})]", [1, 2, 3, 4], [
            1, 4, 3, None, True, False, True,
        ]
    else:
        yield "[first,last,nth(-2),nth(99),has(-4),has(-5),try has({start:80}) catch .]", [1, 2, 3, 4], [
            1, 4, 3, None, False, False, "Cannot check whether array has a object key",
        ]
    yield 'contains({a:["oo", {x: 1}]})', {"a": [{"x": 1, "b": 2}, "foobar"]}, True
    yield 'inside({x: ["foobar"]})', {"x": ["bar"]}, True
    yield "[indices([1,1]),index(2),rindex(1),indices([])]", [1, 1, 1, 2], [[0, 1], 3, 2, []]
    yield '[indices("éé"),index("x"),rindex("é"),indices("")]', "𐐀ééé", [[1, 2], None, 3, []]
    # Compare the linear scan with indexed numeric membership. Preserve
    # partial matches in other types and distinguish false from zero.
    for n, m in itertools.product((63, 64, 65, 128), (15, 16, 17, 42)):
        xs = [*range(n), "alpha", {"k": [1, 2], "extra": True}]
        for last, ok in (("pha", True), ({"k": [2]}, True), (False, False), (n, False)):
            ys = [float(n - 1 - i) for i in range(m - 1)] + [last]
            yield ". as [$a,$b] | [($a|contains($b)), ($b|inside($a))]", [xs, ys], [ok, ok]
    yield "transpose", [[5, 6], [], [7]], [[5, None, 7], [6, None, None]]
    yield "[flatten(0),flatten(1),flatten]", [[1, [2]], 3], [
        [[1, [2]], 3], [1, [2], 3], [1, 2, 3],
    ]
    # jaq's explicit depth uses empty addition. jq starts from [].
    yield "[flatten(0.5),flatten(1.25)]", [[1], [[2]]], [[1, [2]] if jaq else [1, 2], [1, 2]]
    yield "[flatten,flatten(0),flatten(1)]", [], [[], [], None if jaq else []]
    yield "[flatten,flatten(1),flatten(2),flatten(3)]", [[]], [[], [], None, None] if jaq else [[], [], [], []]
    yield "[flatten,flatten(1),flatten(2),flatten(3)]", [[[]], []], [[], [[]], [], None if jaq else []]
    yield "[flatten(1),flatten(2)]", {"a": [], "b": [1]}, [[1], [1]]
    if jaq:
        yield "[flatten(-1),flatten(null),flatten(true)]", [[], 1], [[[], 1]] * 3
        yield "[flatten,flatten(0)]", 12, [[12], 12]
        yield "try flatten(1) catch .", 12, "cannot use 12 as iterable (array or object)"
    else:
        yield "[try flatten(-1) catch .,try flatten(null) catch .,try flatten(true) catch .]", [[], 1], [
            "flatten depth must not be negative"] * 3
        yield "[try flatten catch .,try flatten(0) catch .,try flatten(1) catch .]", 12, [
            "Cannot iterate over number (12)"] * 3
    yield 'flatten("irrelevant")', [1, 2], [1, 2]
    yield 'try flatten("x") catch .', [[1]], ('cannot calculate "x" - 1' if jaq else
                                             'string ("x") and number (1) cannot be subtracted')
    yield "[flatten(2),flatten(99999999999999999999)]", [[None], []], [[None], [None]]
    yield "[all,any]", [], [True, False]
    yield "[all,any]", {"a": False, "b": 0}, [False, True]
    yield "[combinations]", [[1, 2], {"a": 3, "b": 4}], [[1, 3], [1, 4], [2, 3], [2, 4]]
    yield "[combinations]", [[1, 2], []], []
    yield "[combinations(0)]", [], [[]]
    yield "try combinations({}) catch .", [1], "cannot calculate {} - 1"
    for n in [-1, 0, 0.1, 1, 1.5, 2, 2.1, 3.8, None, False, True]:
        count = 0 if n is None or isinstance(n, bool) else max(0, math.ceil(n))
        for xs in [[], ["a"], [0, 1], [1, 2, 3]]:
            yield f"[combinations({json.dumps(n)})]", xs, [
                list(ys) for ys in itertools.product(xs, repeat=count)
            ]
    yield '[try fromjson catch null]', '1 true {"a":null} []', [1, True, {"a": None}, []] if jaq else [None]
    if jaq:
        yield 'join("::")', [1, None, True, {"a": 3}], '1::null::true::{"a":3}'
    else:
        yield 'try join("::") catch .', [1, None, True, {"a": 3}], (
            'string ("1::::true::") and object ({"a":3}) cannot be added')
        yield 'join("::")', {"b": None, "a": False, "c": 3}, '::false::3'
    yield '[@csv,@tsv]', ['a"b', "x\ty", "", None, 7, True], [
        '"a""b","x\ty","",,7,true', 'a"b\tx\\ty\t\t\t7\ttrue',
    ]
    yield "@sh", ["a'b", None, 123, False], "'a'\\''b' null 123 false"
    yield "[@html,(@html|@htmld)]", "a<&>'", ["a&lt;&amp;&gt;&apos;", "a<&>'"]
    yield "[@html,(@html|@htmld)]", '雪&copy;<>"\'&amp;', [
        '雪&amp;copy;&lt;&gt;&quot;&apos;&amp;amp;', '雪&copy;<>"\'&amp;',
    ]
    yield "@htmld", "&amp;lt;&amp;quot;&amp;amp;", "&lt;&quot;&amp;"
    yield "[.[]|try toboolean catch null]", ["true", False, "True", None, 0], [True, False, None, None, None]
    # jaq 3.2.0 parses a stream of values. rjaq and jq require one complete
    # number. Keep the results for each string separate, including errors.
    trailing = [[1], [2, None], [1, 2]] if jaq_release else [[None], [None], [None]]
    yield "map([try tonumber catch null])", ["+1", "0.25", "2e2", "1 ", "2a", "1 2", True], [
        [1], [0.25], [200], *trailing, [None]]
    raw_ff = -255 if jaq else 65533
    yield "implode|explode", [-255, -254, -192, 65, 0], (
        [-255, -254, -192, 65, 0] if jaq else [65533, 65533, 65533, 65, 0])
    yield "tobytes|[length,(tostring|explode)]", [0, [127, 128], 255], [
        4, [0, 127, -128 if jaq else 65533, raw_ff]]
    yield 'has("Aa"|tobytes)', {"Aa": None}, True
    yield '. as $o | [has("a"),has("b"),has("z"),("a"|in($o)),has("b"|tobytes)]', {
        "a": None, "b": False,
    }, [True, True, False, True, True]
    if jaq:
        yield ('. as $a | [has(0),has(-1),has(-2),has(-3),has(2),has(-9223372036854775808),'
               'has(9223372036854775808),has({start:7}),has([8]),(-1|in($a))]'), [None, False], [
            True, True, True, False, False, False, False, True, True, True,
        ]
        yield '[try has("x") catch .,try has({start:false}) catch .]', [1], [
            'cannot index [1] with "x"', 'cannot use false as integer',
        ]
    else:
        yield ('. as $a | [has(0),has(-1),has(-2),has(-3),has(2),has(-9223372036854775808),'
               'has(9223372036854775808),(try has({start:7}) catch .),(try has([8]) catch .),'
               '(-1|in($a))]'), [None, False], [
            True, False, False, False, False, False, False,
            "Cannot check whether array has a object key", "Cannot check whether array has a array key", False,
        ]
        yield '[try has("x") catch .,try has({start:false}) catch .]', [1], [
            "Cannot check whether array has a string key", "Cannot check whether array has a object key",
        ]
    yield 'contains({("Aa"|tobytes): 1})', {"Aa": 1}, True
    yield 'tobytes | split(","|tobytes) | map(tostring|explode)', [255, 44, 44, 65], [[raw_ff], [], [65]]
    yield 'tobytes | split(""|tobytes) | map(tostring|explode)', [195, 169, 255], [[233], [raw_ff]]
    yield 'tobytes | tostring | [indices("a"), contains("a")]', [255, 65, 97], [[2], True]
    yield 'tobytes | tostring | split("a") | map(explode)', [255, 65, 97], [[raw_ff, 65], []]
    yield "tobytes | tostring | trim | ascii_downcase | explode", [32, 255, 65, 32], [raw_ff, 97]
    yield "tobytes | tostring | @html | @htmld | explode", [255, 60, 38, 62], [raw_ff, 60, 38, 62]
    yield "tobytes | tostring | @sh | explode", [255, 39], [39, raw_ff, 39, 92, 39, 39, 39]
    yield "tobytes | tostring | tojson | explode", [255, 34], [34, raw_ff, 92, 34, 34]
    yield "tobytes | tostring | [.] | @csv | explode", [255, 34], [34, raw_ff, 34, 34, 34]
    yield "tobytes | tostring | [.] | @tsv | explode", [255, 9], [raw_ff, 92, 116]
    yield "try implode catch null", [0xD800], None if jaq else "�"
    yield "try tobytes catch null", [256], None
    yield "try @base64d catch null", "a!bc", None
    # Only the jq formatter accepts optional padding and unused nonzero tail bits.
    aliases = {"QR==": "A", "QUJ=": "AB", "QUJDQR==": "ABCA"}
    for decode in ("@base64d", "decode_base64", '"!!binary " + tojson | fromyaml | tostring'):
        for encoded, expected in [
            ("AA==", "\0"), ("AAA=", "\0\0"), ("QQ==", "A"), ("QUI=", "AB"),
            ("QUJD", "ABC"), ("QUJDQUI=", "ABCAB"), ("QR==", None), ("QUJ=", None),
            ("QUJDQR==", None), ("QQ=A", None), ("QQ==QQ==", None),
        ]:
            if decode == "@base64d" and not jaq:
                expected = aliases.get(encoded, expected)
            yield f"try ({decode}) catch null", encoded, expected
    yield 'try test("a"; "q") catch .', "x", (
        "invalid regex flag: q" if jaq else "q is not a valid modifier string"
    )
    yield 'try test("[abc") catch null', "x", None
    yield '[scan("(?<major>[0-9]+)\\\\.([0-9]+)")]', "v1.2, v12.3", [["1", "2"], ["12", "3"]]
    yield '[capture("(?<key>[a-z]+)=(?<num>[0-9]+)"; "g")]', "x=9 y=2", [
        {"key": "x", "num": "9"}, {"key": "y", "num": "2"},
    ]
    yield '[match("x?"; "gn") | .offset]', "πx𐐀x", [1, 3]
    yield '[match(""; "g") | .offset]', "π𐐀", [0, 1, 2]
    yield '[scan("^(?:a|b).+$";"mi")]', "a1\nB2\nc3", ["a1", "B2"] if jaq else ["a1\nB2\nc3"]
    yield r'[scan("a . # a pair\n";"x")]', "aaab", ["aa", "ab"]
    yield 'split("[[:space:]]+"; "")', "a  b\tc", ["a", "b", "c"]
    yield 'test("^(a|aa)*b$")', "a" * 4096, False
    yield 'strptime("%F %T %Q")', "1970-01-01 00:00:00 Europe/Vienna", [1970, 0, 1, 0, 0, 0, 4, 0]
    yield 'try fromdate catch null', "2000-02-29T03:30:00+03:30", 951782400 if jaq else None
    yield "todate", -0.25, "1969-12-31T23:59:59.75Z" if jaq else "1969-12-31T23:59:59Z"
    yield "try fromdate catch null", "1900-02-29T00:00:00Z", None
    yield "[floor,round,ceil,rint,nearbyint]", -2.5, [-3, -3, -2, -2, -3]
    yield "[ilogb,logb,significand,modf,frexp]", -6.25, [2, 2, -1.5625, [-0.25, -6], [-0.78125, 3]]
    yield "[gamma,tgamma,lgamma]", 6, [120, 120, math.lgamma(6)]
    # MPFR lgamma at 256 bits, rounded to binary64. The two largest inputs
    # are adjacent floats on opposite sides of the overflow boundary.
    yield "lgamma", 5e-324, 744.4400719213812
    yield "lgamma", -5e-324, 744.4400719213812
    yield "lgamma > 744.45", -5e-324, False
    yield "lgamma", -1e-323, 743.7469247408213
    last, overflow = 2.5599833278516383e305, 2.5599833278516387e305
    yield "lgamma", last, 1.7976931348623157e308
    yield "lgamma | isinfinite", overflow, True
    yield "[.[] | select(lgamma | isfinite)]", [last, overflow, -1, 6], [last, 6]
    yield "[(lgamma | isinfinite), (gamma | isnan), (tgamma | isnan)]", -1, [True, True, True]
    for x in [5e-324, -5e-324, -1e-323, last]:
        yield "[(gamma | isinfinite), (tgamma | isinfinite)]", x, [True, True]
    yield "[j0,j1,y0,y1,jn(2;.),yn(2;.)]", 1, [
        0.7651976865579666, 0.4400505857449335, 0.08825696421567697,
        -0.7812128213002887, 0.11490348493190049, -1.6506826068162543,
    ]
    yield "[pow(2;3),fma(2;3;5),hypot(3;4),scalbln(1;10),drem(7;2)]", None, [8, 11, 5, 1024, -1]


    yield '[try scan("(?mR)^.$") catch .]', "a\r\nx", (
        ["a", "x"] if jaq else ["Regex failure: undefined group option"]
    )
    yield '[scan("(a?)*")]', "ab", [["a"], [""]] if jaq else [[""], [""], [""]]
    yield '[scan(".*";"l")]', "abc", ["", "", "", ""] if jaq else ["abc", ""]
    yield '[scan("(?i)[[:alpha:]]+")]', "aÉb BC", ["a", "b", "BC"]
    yield 'tobytes|tostring|[scan(".")|explode]', [65, 255, 66], [[65], [raw_ff], [66]]
    yield '[split_matches("x";"")[]|type]', "xyx", ["string", "array", "string"]
    yield '[split_matches("x";"g")[]|type]', "xyx", ["string", "array", "string", "array", "string"]
    yield '[match("(a)?b";"g")|[.offset,.length,(.captures|length)]]', "çab b", [[1, 2, 1], [4, 1, 0 if jaq else 1]]
    for pattern in ("[a-z&&[b]]", "[a-z--[b]]", "(?<!a)b", "(?<x>a)(?<x>b)", r"\1", r"\p{L}", "a{100000000}"):
        yield 'try test(.) catch null', pattern, False if not jaq and pattern == "(?<x>a)(?<x>b)" else None
    for code, spelling in [("-0.000", "-0.000"), ("2.500", "2.500"),
                           ("-1e-500", "1E-500"), ("1e500", "1E+500")]:
        yield 'tonumber|abs|tostring', code, code if jaq else spelling
    yield "[1e500|isinfinite,isnormal,isfinite]", None, [True, False, False]
    yield "[1e-500|isinfinite,isnormal,isfinite]", None, [False, False, True]
    for stamp, seconds in [
        ("19700101T010203Z", 3723), ("1970-01-01T00:00Z", 0),
        ("1970-01-01T00:00:00+02", -7200), ("1970-01-01T00:00:60Z", 59),
        ("1970-01-01T00:00:00.123456789Z", 0.123456),
        ("1969-12-31T23:59:59.9999999Z", 0),
        ("2024-01-01T12:00:00+01:00[Europe/Paris]", 1704106800),
    ]:
        yield "try fromdate catch null", stamp, seconds if jaq or stamp.endswith(":60Z") else None
    early = "-000001-01-01T00:00:00Z"
    yield "try (fromdate|todate) catch null", early, early if jaq else None
    yield 'strftime("%::z %:::z %N %_d %-m %^A %6Y")', 0, "+00:00:00 +00 000000000  1 1 THURSDAY 001970"
    yield 'strftime("%c %r %x %X")', 0, "1970 M01 1, Thu 00:00:00 12:00:00 AM 1970 M01 1 00:00:00"
    yield 'strptime("%s")', "-1", [1969, 11, 31, 23, 59, 59, 3, 364]
    yield 'strptime("%F %T.%f")', "1970-01-01 01:02:03.123456789", [1970, 0, 1, 1, 2, 3.123456789, 4, 0]
    yield 'try strptime("%Y") catch null', "2024", None
    for iso, civil, expected in [
        ("2020-W01-2", "2019-12-31", [2019, 11, 31, 0, 0, 0, 2, 364]),
        ("2020-W53-5", "2021-01-01", [2021, 0, 1, 0, 0, 0, 5, 0]),
        ("2069-W01-1", "2068-12-31", [2068, 11, 31, 0, 0, 0, 1, 365]),
        ("2069-W01-2", "2069-01-01", [2069, 0, 1, 0, 0, 0, 2, 0]),
        ("2099-W53-4", "2099-12-31", [2099, 11, 31, 0, 0, 0, 4, 364]),
        ("2099-W53-5", "2100-01-01", [2100, 0, 1, 0, 0, 0, 5, 0]),
    ]:
        for week, calendar, value in [
            ("%G-W%V-%u", "%F", iso),
            ("%g-W%V-%u", "%F", iso[2:]),
            ("%g-W%V-%u", "%Y-%m-%d", iso[2:]),
        ]:
            yield f'strptime("{week} {calendar}")', f"{value} {civil}", expected
            yield f'strptime("{calendar} {week}")', f"{civil} {value}", expected
    yield 'try strptime("%G-W%V-%u") catch null', "2021-W53-1", None
    for year in ("10000", "-10000"):
        yield 'try strptime("%G-W%V-%u %5Y-%m-%d") catch null', f"2020-W01-3 {year}-01-01", None
        yield 'try strptime("%F %5G") catch null', f"2020-01-01 {year}", None
    expected_date = [2024, 1, 29, 1, 2, 3, 4, 59]
    for alias in ("F", "T", "R", "D", "r", "X", "x", "c"):
        pattern = f"%F %T %%{alias}"
        text = f"2024-02-29 01:02:03 %{alias}"
        yield f'strptime("{pattern}")', text, expected_date
    for count, suffix in [
        (1, "2024-02-29"), (2, "%F"), (3, "%2024-02-29"),
        (4, "%%F"), (5, "%%2024-02-29"),
    ]:
        pattern = "%F %T " + "%" * count + "F"
        text = "2024-02-29 01:02:03 " + suffix
        code = f'strftime("{pattern}") as $s | [$s, ($s | strptime("{pattern}"))]'
        yield code, expected_date, [text, expected_date]
    yield 'strptime("%F%%F%T")', "2024-02-29%F01:02:03", expected_date
    yield 'strptime("%F %T %%Y")', "2024-02-29 01:02:03 %Y", expected_date
    for modifier in ("0", "_", "1"):
        marker = f"%{modifier}%"
        yield f'strptime("{marker}%F %T")', "%2024-02-29 01:02:03", expected_date
        yield f'strptime("%F %T {marker}F")', "2024-02-29 01:02:03 %F", expected_date
    for text, pattern in [
        ("2024-2-29", "%F"), ("2024-060", "%Y-%j"), ("2024-W09-4", "%G-W%V-%u"),
        ("29 Feb 2024", "%d %b %Y"), ("29 February 2024", "%d %B %Y"),
        ("02/29/24", "%D"), ("12:00:00 AM 2/29/2024", "%I:%M:%S %p %m/%d/%Y"),
    ]:
        yield f'strptime("{pattern}")', text, [2024, 1, 29, 0, 0, 0, 4, 59]


def cases(jaq_release=False, jaq=False):
    yield from fixtures(jaq_release, jaq)
    rng = random.Random(497)
    for _ in range(128):
        xs = [rng.randrange(-50, 51) for _ in range(rng.randrange(48))]
        yield "[sort,unique,reverse,min,max,add]", xs, [
            sorted(xs), sorted(set(xs)), xs[::-1], min(xs, default=None),
            max(xs, default=None), sum(xs) if xs else None,
        ]
        factors = [list(range(rng.randrange(1, 5))) for _ in range(rng.randrange(5))]
        yield "[combinations]", factors, [list(t) for t in itertools.product(*factors)]
        text = "".join(rng.choices(" abÅéΠ雪𐐀🙂\n\t/+=&'<>\x00", k=rng.randrange(40)))
        data = text.encode("utf-8")
        yield "[length,utf8bytelength,explode,(explode|implode)]", text, [
            len(text), len(data), list(map(ord, text)), text,
        ]
        yield "[@base64,(@base64|@base64d),@uri,(@uri|@urid)]", text, [
            base64.b64encode(data).decode("ascii"), text, urllib.parse.quote(text, safe=""), text,
        ]
        yield "[(tojson|fromjson), (tobytes|tostring)]", text, [text, text]
        subject = "".join(rng.choices("abc123 Αβ𐐀", k=40))
        for pattern in (r"[a-c]+", r"\d{1,3}", r"(?:a|b|12)+?", r"\b\w+\b", r"[^ 1]+"):
            yield f"[scan({json.dumps(pattern)})]", subject, re.findall(pattern, subject, re.ASCII if jaq else 0)
        epoch = rng.randrange(-2208988800, 4133980800)
        dt = datetime.datetime.fromtimestamp(epoch, tz=datetime.timezone.utc)
        iso = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        yield "[todate,(todate|fromdate),(gmtime|mktime),gmtime]", epoch, [
            iso, epoch, epoch, [dt.year, dt.month - 1, dt.day, dt.hour, dt.minute,
                               dt.second, (dt.weekday() + 1) % 7, dt.timetuple().tm_yday - 1],
        ]
        fmt = "%Y %m %d %H %M %S %j %w %u %U %W %V %G"
        yield f'strftime("{fmt}")', epoch, dt.strftime(fmt)
        x = rng.uniform(-5, 5)
        yield "[erf,erfc,sin,cos,atan,exp]", x, [
            math.erf(x), math.erfc(x), math.sin(x), math.cos(x), math.atan(x), math.exp(x),
        ]
        x = rng.uniform(0.125, 14)
        yield "[gamma,lgamma,log,sqrt]", x, [math.gamma(x), math.lgamma(x), math.log(x), math.sqrt(x)]
        for name in ("j", "y"):
            # Bessel functions satisfy f(n-1)+f(n+1) = 2n*f(n)/x.
            yield f"[{name}0+{name}n(2;.), 2*{name}1/.]", x, None


def same(expected, got):
    if isinstance(expected, list):
        return isinstance(got, list) and len(expected) == len(got) and all(
            same(a, b) for a, b in zip(expected, got)
        )
    if type(expected) in (float, int) and type(got) in (float, int):
        return math.isclose(expected, got, rel_tol=2e-13, abs_tol=3e-15)
    return type(expected) is type(got) and expected == got


def check_zones(program):
    # Exercise both sides of UTC transitions and dates beyond explicit TZif tables.
    stamps = [-1, 0, 1625119200, 1636263000, 1636266600, 1710053999, 1710054000,
              1729850400, 2540311200, 2556180000]
    count = 0
    for name in ("Asia/Kolkata", "America/New_York", "Europe/Vienna", "Australia/Sydney"):
        zone = zoneinfo.ZoneInfo(name)
        batch = []
        for stamp in stamps:
            dt = datetime.datetime.fromtimestamp(stamp, zone)
            batch.append((stamp, dt.strftime("%F %T %z %Z ") + name))
        code = 'strflocaltime("%F %T %z %Z %Q")'
        count += check(program, {code: batch}, name)
    return count


def check(program, groups, zone="UTC"):
    count = 0
    for code, batch in groups.items():
        data = "".join(json.dumps(v, ensure_ascii=False) + "\n" for v, _ in batch)
        result = subprocess.run(
            [program, "-c", "--", code], input=data, capture_output=True, encoding="utf-8",
            env={**os.environ, "TZ": zone}, timeout=20,
        )
        if result.returncode or result.stderr:
            raise AssertionError(f"{program} {code!r} exited {result.returncode} {result.stderr}")
        lines = result.stdout.split("\n")
        if lines.pop() or len(lines) != len(batch):
            raise AssertionError(f"{code!r} returned {len(lines)} records for {len(batch)} inputs")
        for line, (value, expected) in zip(lines, batch):
            got = json.loads(line)
            if code.startswith(("[j0+", "[y0+")):
                valid = len(got) == 2 and same(got[0], got[1])
            else:
                valid = same(expected, got)
            if not valid:
                raise AssertionError(f"{code!r} on {value!r} expected {expected!r}, got {got!r}")
            count += 1
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", help="path to the rjaq binary")
    reference = parser.add_mutually_exclusive_group()
    reference.add_argument("--reference", help="also check the pinned development build of jaq")
    reference.add_argument("--jaq-release", help="also check the official jaq 3.2.0 binary")
    args = parser.parse_args()
    for program, release in [(args.program, False), (args.reference, False), (args.jaq_release, True)]:
        if program:
            groups = {}
            for code, value, expected in cases(release, program != args.program):
                groups.setdefault(code, []).append((value, expected))
            count = check(program, groups) + check_zones(program)
            print(f"{program} passed {count} builtin cases across {len(groups)+1} filters")
