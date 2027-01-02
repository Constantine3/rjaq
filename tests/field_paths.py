"""Replay mandatory fields against whole records on stdin and files."""
import argparse
import json
from pathlib import Path
import random
import subprocess
import tempfile

from jq_compatibility import ENV, PINS, digest


def cases():
    rng = random.Random(305)
    values = [b"null", b"false", b"[]", b"42", b"-2147483649", b"1.25", b'""',
              b'"a\\nb"', b"{}", b'{"a":1}', b"[null,1]", b"123456789012345678901234567890"]
    for key, escaped in [("total_tokens", br"total_\u0074okens"), ("雪", br"\u96ea")]:
        path = '.usage["' + key + '"]'
        plain = key.encode()
        for index in range(36):
            prefix = b'{"padding":"' + b'p' * (rng.choice((0, 8192, 65536)) + index) + b'",'
            fields = []
            for _ in range(index % 5):
                name = rng.choice([b"usage", br"\u0075sage", b"usage!", b"usage"])
                members = [b'"' + rng.choice([plain, escaped, b"x", plain]) + b'":' + rng.choice(values)
                           for _ in range(rng.randrange(5))]
                value = b"{" + b",".join(members) + b"}"
                if rng.randrange(5) == 0:
                    value = rng.choice([b"null", b"47", b"[]"])
                fields.append(b'"' + name + b'":' + value + b",")
            row = prefix + b"".join(fields) + b'"tail":0}'
            parent = json.loads(row).get("usage")
            yield path, row + b'\n{"usage":{"' + plain + b'":7}}\n', parent is None or isinstance(parent, dict)

        hit = b'{"usage":{"' + escaped + b'":6},"tail":'
        for tail in [b"[1,]", br'"\q"', b'"unclosed', b'{"x":}', b"[", b"1e-"]:
            yield path, hit + tail + b"}\n", False
            yield path, b'{"ignored":' + tail + b',"usage":{}}\n', False
        for raw in (b'"\xff"', b'"\xe2\x82"', b'"\xc3\\u0000"'):
            yield path, b'{"usage":{' + raw + b':1,"' + plain + b'":' + raw + b'}}\n', False
        for middle in [b"0", b"true", b'"text"', b"[]", b"[1,2,3]"]:
            yield path, b'{}\n{"usage":' + middle + b'}\n' + hit + b"0}\n", False
        yield path, b"", True


def invoke(program, argv, data, cwd):
    p = subprocess.run([program, *argv], input=data, cwd=cwd, env=ENV, capture_output=True, timeout=10)
    if p.returncode < 0:
        raise ValueError(f"signal {-p.returncode}")
    return p.returncode, p.stdout, p.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--jq", type=Path)
    args = parser.parse_args()
    program = args.program.resolve(strict=True)
    jq = args.jq and args.jq.resolve(strict=True)
    before = args.before and args.before.resolve(strict=True)
    pinned, = [h for h, name in (s.split() for s in PINS.read_text().splitlines()) if name == "jq"]
    if jq and digest(jq) != pinned:
        parser.error("use the pinned jq")
    previous = None
    compared = shared = 0
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "trace.jsonl"
        for index, (query, data, valid) in enumerate(cases()):
            control = ". as $r | $r" + query
            if query != previous:
                for expression, name in [(query, "path"), (control, "records")]:
                    plan = invoke(program, ["--explain", "-ce", expression], b"", tmp)
                    if plan[0] or plan[2] or json.loads(plan[1])["plan"] != name:
                        raise ValueError(f"unexpected plan for {expression}")
            previous = query
            source.write_bytes(data)
            for files, stdin in [([], data), ([source.name], b"")]:
                for flags in [["-ce"], ["--json-errors", "-ce"]]:
                    actual = invoke(program, [*flags, query, *files], stdin, tmp)
                    checks = [(program, control, "records")]
                    if before:
                        checks.append((before, query, "previous"))
                    # jq's treatment of a recovered error differs. Keep those
                    # cases in the full-evaluator and before/after checks.
                    if jq and valid and flags == ["-ce"]:
                        checks.append((jq, query, "jq"))
                        shared += 1
                    for exe, expr, label in checks:
                        expected = invoke(exe, [*flags, expr, *files], stdin, tmp)
                        if expected != actual:
                            raise ValueError(f"fixture {index} {files} {flags} vs {label}: {actual!r} != {expected!r}")
                    compared += 1
    print(f"{compared} matched full records, {shared} exact jq comparisons")


if __name__ == "__main__":
    main()
