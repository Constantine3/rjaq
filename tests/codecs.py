"""YAML/TOML readers, conversion filters and CBOR encoding boundaries."""

import argparse
import json
import math
import struct
from pathlib import Path
import subprocess
import tempfile


def cases():
    yield "yaml", r'x: "\x09hello"', {"x": "\thello"}
    yield "yaml", r'x: "\0\a\b\t\n\v\f\r\e"', {"x": "\0\a\b\t\n\v\f\r\x1b"}
    yield "yaml", r'x: "\ \"\/\\\N\_\L\P"', {"x": ' "/\\\x85\xa0\u2028\u2029'}
    yield "yaml", 'x: "\t\\\t"', {"x": "\t\t"}
    yield "yaml", r'"\x6bey": "\u4e2d\u6587\U0001F680\U0010FFFF"', {"key": "中文🚀\U0010FFFF"}
    yield "yaml", r'x: ["a\" # b", "\xC3\xA9", "\\n", "\x001"]', {"x": ['a" # b', "Ã©", "\\n", "\x001"]}
    yield "yaml", 'x: "' + "".join(f"\\x{n:02X}" for n in range(256)) + '"', {
        "x": "".join(chr(n) for n in range(256)),
    }
    yield "yaml", "x: '\\x09 and it''s # literal' # comment", {"x": "\\x09 and it's # literal"}
    yield "yaml", 'x: "abc\\\r\n  def"', {"x": "abcdef"}
    yield "yaml", 'x: "one\\\n\n   two"', {"x": "one\ntwo"}
    yield "yaml", 'x: "one  \n  two\\ \n  three"', {"x": "one two  three"}
    yield "yaml", 'x: "one\n  # text\n  two" # comment', {"x": "one # text two"}
    yield "yaml", 'x: ["abc\n   #text", 1]', {"x": ["abc #text", 1]}
    yield "yaml", "x: 'abc\n\n   def'", {"x": "abc\ndef"}
    yield "yaml", "? foo\n: bar", {"foo": "bar"}
    yield "yaml", '? "key: word"\n: "bar"\n? none\nother: true', {"key: word": "bar", "none": None, "other": True}
    yield "yaml", "? foo\n:\n  ? x\n  : y", {"foo": {"x": "y"}}
    yield "yaml", "- ? key\n  : value", [{"key": "value"}]
    yield "yaml", "{? foo: bar}", {"foo": "bar"}
    # Each pair in a flow sequence is its own one-entry mapping.
    yield "yaml", "['a:b': 1]", [{"a:b": 1}]
    yield "yaml", "[x: 1, x: 2, y]", [{"x": 1}, {"x": 2}, "y"]
    yield "yaml", '[!!str 1: 2, "a,b":3, "k":[1, 2]]', [{"1": 2}, {"a,b": 3}, {"k": [1, 2]}]
    yield "yaml", "[? foo, key:, ? next: true, a:b: 2]", [
        {"foo": None}, {"key": None}, {"next": True}, {"a:b": 2},
    ]
    yield "yaml", 'items: [k: # comment\n  "x: y", nested: [a: 2], m: {k: 1}, z]', {
        "items": [{"k": "x: y"}, {"nested": [{"a": 2}]}, {"m": {"k": 1}}, "z"],
    }
    yield "yaml", "[k: &v [1,2], copy: *v, &id host: *id, *id]", [
        {"k": [1, 2]}, {"copy": [1, 2]}, {"host": "host"}, "host",
    ]
    yield "yaml", '["a: b", a:1, http://host:80, 12:34, ?x, ?]', [
        "a: b", "a:1", "http://host:80", "12:34", "?x", "?",
    ]
    yield "yaml", '[?: x, a: ?, b: "-", c: -3]', [{"?": "x"}, {"a": "?"}, {"b": "-"}, {"c": -3}]
    for bad in ["[a: b: c]", "[a: *missing]", "[a:[1,2]]", "[? ]", "[? : b]", "[x: -]", "[x: ? y]"]:
        yield "yaml", bad, None
    yield "toml", 'a = ["x": 1]', None
    yield "yaml", "--- ? foo\n: bar", None
    for bad in [r"\x", r"\x9", r"\x0Z", r"\u123", r"\uD800", r"\uD800\uDC00",
                r"\uDFFF", r"\U00110000", r"\UFFFFFFFF", r"\q", r"\'", r"\#"]:
        yield "yaml", f'x: "{bad}"', None
    for bad in ['x: "abc', 'x: "one" "two"', "x: 'ab'cd'", 'x: "one\ntwo"', 'x: "a\x00b"']:
        yield "yaml", bad, None
    for bad in [r"\0", r"\a", r"\v", r"\N", r"\_", r"\L", r"\P"]:
        yield "toml", f'x = "{bad}"', None

    yield "yaml", "|\n  one\n  two\n", "one\ntwo\n"
    yield "yaml", "a: >-\n  one\n  two\n\n  three\n", {"a": "one two\nthree"}
    yield "yaml", "a: >\n  one\n    two\n    three\n  four\n", {"a": "one\n  two\n  three\nfour\n"}
    yield "yaml", "a: |2-\n    hello\n    world\n", {"a": "  hello\n  world"}
    yield "yaml", "a: |+\n  one\n\n\nb: two", {"a": "one\n\n\n", "b": "two"}
    yield "yaml", "key: |-\n  literal\n  # data\n  - item: x\n\n  done  \nmore: ok\n", {
        "key": "literal\n# data\n- item: x\n\ndone  ", "more": "ok",
    }
    yield "yaml", "x: >-\n\n  one\n\n  two\n", {"x": "\none\ntwo"}
    yield "yaml", "a: &text |\n  abc\nb: *text", {"a": "abc\n", "b": "abc\n"}
    yield "yaml", "- |\n  a\n  b\n- >-\n  c\n  d", ["a\nb\n", "c d"]
    yield "yaml", "labels: [\n  [x,y],\n  [z, w], # comment\n]\n", {"labels": [["x", "y"], ["z", "w"]]}
    yield "yaml", "notes: hello\n  world\n  again\n", {"notes": "hello world again"}
    yield "yaml", "a: 001\nb: 00\nc: 0x10\n", {"a": "001", "b": "00", "c": 16}
    yield "yaml", """items:
- id: a
  tags: [x,y]
  children:
  - name: alpha
    active: true
  - name: beta
- id: b
  tags: []
""", {"items": [
        {"id": "a", "tags": ["x", "y"], "children": [{"name": "alpha", "active": True}, {"name": "beta"}]},
        {"id": "b", "tags": []},
    ]}
    yield "yaml", """items:
  - title: |
      A
      B
    id: 1
  - title: >-
      C
      D
    id: 2
""", {"items": [{"title": "A\nB\n", "id": 1}, {"title": "C D", "id": 2}]}

    yield "toml", 'x = """\r\none\r\ntwo\r\n"""\r\n', {"x": "one\ntwo\n"}
    yield "toml", 'x = """one\\  \n    two\\\n\n    three"""', {"x": "onetwothree"}
    yield "toml", 'x = """one"two""three"""', {"x": 'one"two""three'}
    yield "toml", "x = '''\nline # text\nsecond\\t\n'''", {"x": "line # text\nsecond\\t\n"}
    yield "toml", 'x = ["""ab\ncd""", "ok"]', {"x": ["ab\ncd", "ok"]}
    yield "toml", 'x = [\n [1,2], # note\n [3,4]\n]\n', {"x": [[1, 2], [3, 4]]}
    yield "toml", 'a = {\n x = 1,\n b.c = 2,\n}', {"a": {"x": 1, "b": {"c": 2}}}
    yield "toml", 'x = "\\U0001F680\\e\\x41"', {"x": "🚀\x1bA"}
    yield "toml", 'a."b.c".x = 1\na."b.c".y = 2', {"a": {"b.c": {"x": 1, "y": 2}}}
    yield "toml", 'x=1_000.25\ny=0xff\n', {"x": 1000.25, "y": 255}
    yield "toml", """[[items]]
id = 1
[items.info]
size = "small"
[[items.tags]]
value = "red"
[[items.tags]]
value = "green"
[[items]]
id = 2
[items.info]
size = "large"
""", {"items": [
        {"id": 1, "info": {"size": "small"}, "tags": [{"value": "red"}, {"value": "green"}]},
        {"id": 2, "info": {"size": "large"}},
    ]}
    # jaq's TOML reader accepts a quoted date but rejects date/time tokens.
    for token in ["1979-05-27", "07:32:00", "1979-05-27T07:32:00Z", "1979-05-27T07:32:00-07:00"]:
        yield "toml", f'date = "{token}"', {"date": token}
        yield "toml", f'date = {token}', None
    for bad in ['x = """abc', "x = '''abc", "a = [1\n2]", "x = [1", "x = 01",
                "x = 1__0", "a.b = 1\na.b = 2", "[a]\nx=1\n[a]\ny=2",
                "x=1\n[x]", "a=[]\n[[a]]", "a={x=1}\na.b=2", "[[a]]\n[a]"]:
        yield "toml", bad, None
    for bad in ["a: |0\n  text\n", "a: [\n  1\n", "a: *missing"]:
        yield "yaml", bad, None


def transcode(binary, args, source, expected):
    result = subprocess.run([binary, *args], input=source, capture_output=True, timeout=30)
    if result.returncode or result.stdout != expected:
        i = next((i for i, (a, b) in enumerate(zip(result.stdout, expected)) if a != b),
                 min(len(result.stdout), len(expected)))
        raise AssertionError(f"{binary} {args} at byte {i} expected {expected[i:i+12].hex()}, "
                             f"got {result.stdout[i:i+12].hex()} {result.stderr[:160]!r}")


def shortest(value):
    for code, fmt in [(b"\xf9", ">e"), (b"\xfa", ">f")]:
        try:
            packed = struct.pack(fmt, value)
        except OverflowError:
            continue
        if struct.unpack(fmt, packed)[0] == value:
            return code + packed
    return b"\xfb" + struct.pack(">d", value)


def check_indefinite_strings(binary):
    wrong = "invalid CBOR string chunk"
    invalid = "invalid CBOR length"
    cases = {}
    for outer, base, prefix in [(0x5f, 0x40, b"b"), (0x7f, 0x60, b"")]:
        for header in range(256):
            raw = bytes([outer, header])
            if header == 0xff:
                cases[raw] = prefix + b'""\n'
            elif not base <= header < base + 32:
                cases[raw] = f'"{wrong}"\n'.encode()
            elif header >= base + 28:
                cases[raw] = f'"{invalid}"\n'.encode()
            else:
                size = header - base
                if size >= 24:
                    raw += (1).to_bytes((1, 2, 4, 8)[size - 24], "big")
                    size = 1
                payload = b"A" * size
                cases[raw + payload + b"\xff"] = prefix + b'"' + payload + b'"\n'

    # A failed read ends the current file. Use a file per header and a
    # JSON array per fromcbor call to run the whole table in two processes.
    expected = b"".join(cases.values())
    arrays = b"".join(json.dumps(list(raw)).encode() + b"\n" for raw in cases)
    transcode(binary, ["-c", "try (tobytes | fromcbor) catch ."], arrays, expected)
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for raw in cases:
            path = Path(tmp, raw.hex())
            path.write_bytes(raw)
            paths.append(path)
        transcode(binary, ["-nc", "--from", "cbor", "try inputs catch .", *paths], b"", expected)

    # Check uncaught errors, including their priority and exact diagnostics.
    eof = "failed to fill whole buffer"
    for encoded, want in [
        ("", b""), ("7fff", b'""\n'), ("5fff", b'b""\n'),
        ("7f6141ff", b'"A"\n'), ("5f4141ff", b'b"A"\n'),
        ("7f4141ff", wrong), ("5f6141ff", wrong), ("7f7fffff", invalid), ("5f5fffff", invalid),
        ("7f6141606142ff", b'"AB"\n'), ("5f4141404142ff", b'b"AB"\n'),
        ("7f61414142ff", wrong), ("5f41416142ff", wrong),
        ("7f", eof), ("5f4141", eof), ("7f78", eof), ("7f62c3", "truncated CBOR string"),
        # C3 A9 is valid together, but each text chunk must stand on its own.
        ("7f61c361a9ff", "incomplete utf-8 byte sequence from index 0"),
        ("5f41c341a9ff", b'b"\\xc3\\xa9"\n'),
    ]:
        raw = bytes.fromhex(encoded)
        expected = (0, want, b"") if isinstance(want, bytes) else (5, b"", f"Error: {want}\n".encode())
        for args, data in [
            (["-c", "--from", "cbor", "."], raw),
            (["-c", "tobytes | fromcbor"], json.dumps(list(raw)).encode()),
        ]:
            result = subprocess.run([binary, *args], input=data, capture_output=True, timeout=10)
            actual = result.returncode, result.stdout, result.stderr
            if actual != expected:
                raise AssertionError(f"{args} on {encoded} expected {expected!r}, got {actual!r}")

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "data.cbor")
        # The first item can already have reached the staging file.
        original = bytes.fromhex("01 7f 61 41 41 42 ff")
        path.write_bytes(original)
        result = subprocess.run([binary, "-i", "--from", "cbor", ".", path.name],
                                cwd=tmp, input=b"", capture_output=True, timeout=10)
        if (result.returncode, result.stdout, result.stderr) != (5, b"", f"Error: {path.name}: {wrong}\n".encode()):
            raise AssertionError(f"expected a failed CBOR edit, got {result!r}")
        if set(Path(tmp).iterdir()) != {path} or path.read_bytes() != original:
            raise AssertionError("failed CBOR edit changed the input or left a staging file")


def check_cbor(binary):
    # Cover every half, including signed zeros, infinities and NaNs.
    # Conversion to double sets the quiet bit of signaling NaNs.
    data = bytearray(b"\x9a\x00\x01\x00\x00")
    expected = data.copy()
    for bits in range(65536):
        data.extend(struct.pack(">BH", 0xf9, bits))
        if bits & 0x7fff > 0x7c00:
            bits |= 0x200
        expected.extend(struct.pack(">BH", 0xf9, bits))
    args = ["--from", "cbor", "--to", "cbor"]
    transcode(binary, args, data, expected)

    # Probe transitions between subnormal and normal values in each width.
    samples = [2.0 ** exponent for exponent in
               (-1074, -1022, -150, -149, -127, -126, -25, -24, -15, -14, 15, 16, 127, 128, 1023)]
    samples += [math.nextafter(n, 0.0) for n in samples]
    samples += [math.nextafter(n, math.inf) for n in samples]
    samples += [-n for n in samples]
    samples += [0.0, -0.0, math.inf, -math.inf]
    source = b"".join(b"\xfb" + struct.pack(">d", n) for n in samples)
    expected = b"".join(shortest(n) for n in samples)
    transcode(binary, args, source, expected)

    # Mutually independent expected encodings from Python integers.
    numbers, payload = [], bytearray()
    for size in [9, 10, 22, 23, 24, 25, 32, 127, 128, 255]:
        for n in [1 << (8 * size - 8), (1 << (8 * size)) - 1]:
            header = bytes([0x40 + size]) if size < 24 else bytes([0x58, size])
            for tag, value in [(0xc2, n), (0xc3, -1-n)]:
                numbers.append(value)
                payload.append(tag)
                payload.extend(header + n.to_bytes(size, "big"))
    text = "".join(f"{n}\n" for n in numbers).encode()
    transcode(binary, ["--to", "cbor"], text, payload)
    transcode(binary, ["-c", "--from", "cbor"], payload, text)
    return 65536 + len(samples) + 2 * len(numbers)


def _reject_duplicate_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate decoded JSON key: {key!r}")
        obj[key] = value
    return obj


def json_equal(actual, expected):
    if type(actual) is bool or type(expected) is bool:
        return type(actual) is type(expected) and actual is expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return actual == expected
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, list):
        return len(actual) == len(expected) and all(
            json_equal(a, b) for a, b in zip(actual, expected)
        )
    if isinstance(actual, dict):
        return actual.keys() == expected.keys() and all(
            json_equal(actual[k], expected[k]) for k in actual
        )
    return actual == expected


def decode_and_match(stdout, expected):
    try:
        decoded = json.loads(stdout, object_pairs_hook=_reject_duplicate_pairs)
    except ValueError:
        return False
    return json_equal(decoded, expected)


def check(binary):
    count = 0
    for fmt, text, expected in cases():
        for args in (["-c", "--from", fmt], ["-Rsc", "from" + fmt]):
            result = subprocess.run([binary, *args], input=text, capture_output=True,
                                    encoding="utf-8", timeout=10)
            if expected is None:
                ok = result.returncode == 5 and result.stderr and not result.stdout
            else:
                ok = result.returncode == 0 and decode_and_match(result.stdout, expected)
            if not ok:
                raise AssertionError(f"{binary} {args} on {text!r} expected {expected!r}, "
                                     f"got {result.returncode}, {result.stdout!r}, {result.stderr!r}")
            count += 1
    print(f"{binary} passed {count} text and {check_cbor(binary)} CBOR checks")


def self_test():
    """Verify positive and negative controls across both invocation paths without a binary."""
    yaml_text = "[? foo, key:, ? next: true, a:b: 2]"
    yaml_ok = '[{"foo":null},{"key":null},{"next":true},{"a:b":2}]\n'
    toml_text = "a = {\n x = 1,\n b.c = 2,\n}"
    toml_ok = '{"a":{"x":1,"b":{"c":2}}}\n'

    # Positive controls: exact, numeric equivalence (1 vs 1.0), key order independence.
    assert decode_and_match(yaml_ok, [{"foo": None}, {"key": None}, {"next": True}, {"a:b": 2}])
    assert decode_and_match('{"a":{"b":{"c":2},"x":1.0}}\n', {"a": {"x": 1, "b": {"c": 2}}})
    assert not decode_and_match("[2,1]\n", [1, 2])
    assert not decode_and_match('[{"x":0}]\n', [{"x": False}])
    assert not decode_and_match('[{"x":false}]\n', [{"x": 0}])

    bad_yaml = [
        yaml_ok.replace('{"next":true}', '{"next":1}'),
        yaml_ok.replace('{"next":true}', '{"next":1.0}'),
        yaml_ok.replace('{"next":true}', '{"next":false,"next":true}'),
        yaml_ok.replace('{"next":true}', '{"next":false,"\\u006eext":true}'),
    ]
    bad_toml = [
        toml_ok.replace('"x":1', '"x":true'),
        toml_ok.replace('"x":1', '"x":2,"x":1'),
        toml_ok.replace('"x":1', '"x":2,"\\u0078":1'),
    ]

    orig_run = subprocess.run
    orig_cbor = globals()["check_cbor"]
    try:
        globals()["check_cbor"] = lambda _binary: 0
        # Test all 14 substitutions (7 payloads x 2 invocation paths) must fail and report args + input.
        rejected = 0
        for fmt, target_text, good_out, bad_outs in [
            ("yaml", yaml_text, yaml_ok, bad_yaml),
            ("toml", toml_text, toml_ok, bad_toml),
        ]:
            for target_args in (["-c", "--from", fmt], ["-Rsc", "from" + fmt]):
                for bad_out in bad_outs:
                    def fake_run(cmd, input=None, **_kwargs):
                        args = cmd[1:]
                        # Lookup expected output for valid cases
                        if args == target_args and input == target_text:
                            return subprocess.CompletedProcess(cmd, 0, bad_out, "")
                        for f, t, exp in cases():
                            if args in (["-c", "--from", f], ["-Rsc", "from" + f]) and input == t:
                                if exp is None:
                                    return subprocess.CompletedProcess(cmd, 5, "", "parse error")
                                return subprocess.CompletedProcess(cmd, 0, json.dumps(exp) + "\n", "")
                        raise AssertionError(f"unexpected call: {cmd} {input!r}")

                    subprocess.run = fake_run
                    try:
                        check("fake-rjaq")
                    except AssertionError as exc:
                        msg = str(exc)
                        assert str(target_args) in msg and repr(target_text) in msg, msg
                        rejected += 1
                    else:
                        raise AssertionError(f"Expected failure for {target_args} with {bad_out!r}")
        assert rejected == 14, f"Expected 14 rejected substitutions, got {rejected}"
    finally:
        subprocess.run = orig_run
        globals()["check_cbor"] = orig_cbor


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--reference", type=Path)
    options = parser.parse_args()
    self_test()
    if options.reference:
        check(options.reference.resolve())
    check(options.program.resolve())
    # Exact diagnostics and failed edits are specific to rjaq.
    check_indefinite_strings(options.program.resolve())
