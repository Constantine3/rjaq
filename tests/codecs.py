"""Regression tests for YAML/TOML readers and their corresponding filters."""

import argparse
import json
from pathlib import Path
import subprocess


def cases():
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


def check(binary):
    count = 0
    for fmt, text, expected in cases():
        for args in (["-c", "--from", fmt], ["-Rsc", "from" + fmt]):
            result = subprocess.run([binary, *args], input=text, capture_output=True,
                                    encoding="utf-8", timeout=10)
            if expected is None:
                ok = result.returncode == 5 and result.stderr and not result.stdout
            else:
                ok = result.returncode == 0 and json.loads(result.stdout) == expected
            if not ok:
                raise AssertionError(f"{binary} {args} on {text!r} expected {expected!r}, "
                                     f"got {result.returncode}, {result.stdout!r}, {result.stderr!r}")
            count += 1
    print(f"{binary} passed {count} codec checks")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--reference", type=Path)
    options = parser.parse_args()
    if options.reference:
        check(options.reference.resolve())
    check(options.program.resolve())
