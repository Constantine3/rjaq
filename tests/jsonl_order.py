"""Offline, byte-exact JSONL replay. See jsonl_order.md for examples."""

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Optional

import jsonl_inventory as inventory


BLOCK = 64 * 1024
PUBLIC = "779e0872f6c762d834eb7c6bdd1e5dddeeb14a15b0d780055ce0d12229fed335"
MODES = {"ordinary": [], "exit": ["-e"], "structured": ["--json-errors"]}


@dataclass(frozen=True)
class Error:
    category: str
    message: str
    line: Optional[int] = None
    byte: Optional[int] = None

    def render(self, source, mode, status):
        if mode != "structured":
            prefix = "" if source == "<stdin>" else source + ": "
            return f"Error: {prefix}{self.message}\n".encode()
        event = {"kind": "diagnostic"}
        if self.line is not None:
            event.update(line=self.line, byte=self.byte)
        event.update(file=source, category=self.category, message=self.message, status=status)
        if self.category == "input":
            event["code"] = "invalid_input"
        return (json.dumps(event, separators=(",", ":")) + "\n").encode()


def malformed(line, byte, reason="expected JSON value"):
    return Error("input", f"input starting at line {line}: {reason} at byte {byte}", line, byte)


@dataclass(frozen=True)
class Result:
    status: int
    stdout: bytes = b""
    stderr: bytes = b""


@dataclass(frozen=True)
class Case:
    name: str
    query: str
    data: bytes
    output: bytes
    exit_status: int = 0  # -e, determined by the last actual result
    error: Optional[Error] = None
    path: str = "rows.jsonl"
    closed: bool = False

    def sources(self):
        return [self.path] if self.error and self.error.category == "io" else [self.path, "<stdin>"]

    def expected(self, source, mode):
        if self.closed:
            return Result(141)
        if self.error:
            status = 2 if self.error.category == "io" else 5
            return Result(status, self.output, self.error.render(source, mode, status))
        return Result(self.exit_status if mode == "exit" else 0, self.output)


def cases():
    yield Case("keys", ".v", b' \t{"v":1,"v":2}\r\n\n{"\\u0076":"\xe9\x9b\xaa"}\r\n'
               b'{}\n{"v":false}\n{"v":null}\n{"v":2}', '2\n"雪"\nnull\nfalse\nnull\n2\n'.encode())
    yield Case("last-null", ".v", b'{"v":1}\n{}\n', b"1\nnull\n", 1)
    yield Case("empty", "empty", b"1\n2\n", b"", 4)
    yield Case("whitespace", ".v", b"\t\r\n \n", b"", 4)
    yield Case("many", ".v[]", b'{"v":[2,3,3]}\n{"v":[]}\n{"v":[false]}\n{"v":[]}',
               b"2\n3\n3\nfalse\n", 1)
    # The last block has records but contributes no result. The last actual
    # output is false even when the final worker observes only empty streams.
    yield Case("empty-tail", "select(.emit) | .v",
               b'{"emit":true,"v":1}\n{"emit":true,"v":false}\n' + b'{}\n' * (BLOCK // 3 + 1),
               b"1\nfalse\n", 1)
    # Give the first piece much more parsing work, without a timing assertion.
    wide = b'{"pad":"' + b'x' * (2 * BLOCK) + b'","v":11}\n'
    yield Case("wide-first", ".v", wide + b'{"v":8}\n{"v":8}\n{"v":4}', b"11\n8\n8\n4\n")
    yield Case("bad-tail", ".v", b'{"v":1}\n{"v":2}\n {"v":"\xe9\x9b\xaa","x":]}\n{"v":3}\n',
               b"1\n2\n", error=malformed(3, 16))
    yield Case("truncated", ".v", b'{"v":1}\n{"v":2', b"1\n",
               error=malformed(2, 6, "expected ',' or '}'"))
    bad = b'{"v":23,"tail":[1,]}\n'
    # Separate the failures by more than a block so different pieces can fail.
    yield Case("two-input-errors", ".v", wide + bad + wide + b'{bad}\n{"v":42}\n',
               b"11\n", error=malformed(2, 18))
    evaluation = Error("evaluation", 'cannot index 4 with "v"')
    yield Case("input-first", ".v", b'{"v":7}\n' + bad + wide + b'4\n{"v":42}\n',
               b"7\n", error=malformed(2, 18))
    yield Case("evaluation-first", ".v", b'{"v":7}\n4\n' + wide + bad + b'{"v":42}\n',
               b"7\n", error=evaluation)
    # The failing filter already emitted one complete value for its record.
    yield Case("partial-filter", ".v, .v[]", b'{"v":[6,1]}\n{"v":4}\n{"v":[0,2]}',
               b"[6,1]\n6\n1\n4\n", error=Error("evaluation", "cannot use 4 as iterable (array or object)"))
    yield Case("unreadable", ".v", b"", b"", path="unreadable.jsonl",
               error=Error("io", "Is a directory (os error 21)"))
    yield Case("missing", ".v", b"", b"", path="missing.jsonl",
               error=Error("io", "No such file or directory (os error 2)"))
    yield Case("closed", ".v", b'{"v":1}\n' * 4096, b"", closed=True)


def _run(args, case, source, root):
    data = case.data if source == "<stdin>" else b""
    inventory.check_input(case, source, root, data)
    sink = subprocess.PIPE
    if case.closed:
        # Close the consumer before exec so there is no reader/writer race.
        reader, sink = os.pipe()
        os.close(reader)
    try:
        result = subprocess.run(args, input=data, stdout=sink, stderr=subprocess.PIPE,
                                cwd=root, timeout=10, env=dict(os.environ, LC_ALL="C", TZ="UTC"))
    finally:
        if case.closed:
            os.close(sink)
    return result


def invoke(args, case, source, root):
    """Run one command wrapped by the worker dispatch tracer."""
    result = _run(args, case, source, root)
    return Result(result.returncode, result.stdout or b"", result.stderr)


def checked_invoke(args, case, source, root, *, key, tool, prefix, calls):
    inventory.check_invocation(key, tool, prefix, args, case, source)
    result = _run(args, case, source, root)
    inventory.check_invocation(key, tool, prefix, result.args, case, source)
    calls.append(key)
    return Result(result.returncode, result.stdout or b"", result.stderr)


def compare(label, expected, actual):
    if actual != expected:
        raise AssertionError(f"{label}\nexpected {expected!r}\nreceived {actual!r}")


def check_oracle():
    # None of these permutations changes the number of lines or exit status.
    fixtures = {case.name: case for case in cases()}
    for name, mutation, output in [
        ("wide-first", "swap", b"8\n11\n8\n4\n"),
        ("wide-first", "drop and duplicate", b"11\n8\n4\n4\n"),
        ("bad-tail", "flush a later record before failure", b"1\n3\n"),
        ("bad-tail", "leak a partial value", b'1\n"unfinished\n'),
    ]:
        expected = fixtures[name].expected("rows.jsonl", "ordinary")
        actual = Result(expected.status, output, expected.stderr)
        try:
            compare(mutation, expected, actual)
        except AssertionError:
            continue
        raise AssertionError(f"oracle accepted {mutation}")


def replay(command, root, reference=None):
    fixtures = list(cases())
    inventory.check_cases(fixtures, MODES, inventory.evidence())
    if reference is not None:
        inventory.exact("reference", inventory.EXPECTED, reference)
    results = {}
    calls = []
    for case in fixtures:
        if case.path == "rows.jsonl":
            (root / case.path).write_bytes(case.data)
        for source in case.sources():
            for mode in MODES:
                key = (case.name, source, mode)
                args = [*command, *MODES[mode], "-c", case.query]
                if source != "<stdin>":
                    args.append(source)
                actual = checked_invoke(args, case, source, root, key=key, tool="serial",
                                        prefix=command, calls=calls)
                compare(key, case.expected(source, mode), actual)
                if reference is not None:
                    compare(key, reference[key], actual)
                results[key] = actual
    inventory.exact("serial invocations", inventory.EXPECTED, calls)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("serial", type=Path)
    parser.add_argument("--baseline", type=Path, help="pinned public Linux x86-64 binary")
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--candidate-arg", action="append", default=[], help="repeatable, may contain {workers}")
    parser.add_argument("--workers", type=int, nargs="+")
    args = parser.parse_args()
    template = any("{workers}" in arg for arg in args.candidate_arg)
    if (args.candidate_arg or args.workers) and not args.candidate:
        parser.error("candidate options require --candidate")
    if template != bool(args.workers) or any(count < 1 for count in args.workers or []):
        parser.error("use {workers} and positive --workers counts together")

    check_oracle()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "unreadable.jsonl").mkdir()  # EISDIR also works as root.

        def check(label, path, flags, reference=None):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if label == "public" and digest != PUBLIC:
                parser.error("unexpected public release digest")
            results = replay([path.resolve(), *flags], root, reference)
            print(f"{label} {digest} passed {len(results)} checks")
            return results

        serial = check("serial", args.serial, [])
        if args.baseline:
            check("public", args.baseline, [], serial)
        if args.candidate:
            for count in args.workers or [None]:
                flags = [arg.replace("{workers}", str(count)) for arg in args.candidate_arg]
                label = f"candidate workers={count}" if count else "candidate"
                check(label, args.candidate, flags, serial)


if __name__ == "__main__":
    main()
