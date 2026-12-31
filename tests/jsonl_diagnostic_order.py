"""Check the order of JSONL results and errors when stderr shares stdout's pipe."""

import argparse
from pathlib import Path
import subprocess
import tempfile


MALFORMED = (
    b'{"emit":true,"v":1}\n{"emit":true,"v":false}\n{"v":]}\n{"emit":true,"v":3}\n',
    b"1\nfalse\n",
    b"input starting at line 3: expected JSON value at byte 5",
    b'{"kind":"diagnostic","line":3,"byte":5,"file":"%s","category":"input",'
    b'"message":"input starting at line 3: expected JSON value at byte 5",'
    b'"status":5,"code":"invalid_input"}\n',
)
ITERATION = (
    b'{"v":[6,1]}\n{"v":4}\n{"v":[0,2]}\n',
    b"[6,1]\n6\n1\n4\n",  # The failing row emits 4 before .v[] fails.
    b"cannot use 4 as iterable (array or object)",
    b'{"kind":"diagnostic","file":"%s","category":"evaluation",'
    b'"message":"cannot use 4 as iterable (array or object)","status":5}\n',
)


def cases():
    for query, fixture in ((".v", MALFORMED), ("select(.emit) | .v", MALFORMED), (".v, .v[]", ITERATION)):
        data, results, message, diagnostic = fixture
        for source in ("rows.jsonl", "<stdin>"):
            prefix = b"" if source == "<stdin>" else b"rows.jsonl: "
            for flags in (["-c"], ["-ec"], ["--json-errors", "-c"]):
                error = (diagnostic % source.encode() if "--json-errors" in flags
                         else b"Error: " + prefix + message + b"\n")
                yield flags, query, source, data, results, error


def check(program, flags, query, source, data, results, error):
    with tempfile.TemporaryDirectory() as directory:
        command = [program, *flags, query]
        path = Path(directory, source)
        if source != "<stdin>":
            path.write_bytes(data)
            command.append(source)

        # Only the second invocation observes the order of the two writers.
        for shared in (False, True):
            run = subprocess.run(command, cwd=directory, timeout=10,
                                 input=data if source == "<stdin>" else b"",
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT if shared else subprocess.PIPE)
            if source != "<stdin>" and path.read_bytes() != data:
                raise AssertionError(f"{command} changed the input")
            expected = (5, results + error, None) if shared else (5, results, error)
            actual = run.returncode, run.stdout, run.stderr
            if actual != expected:
                raise AssertionError(f"{flags} {query} {source} shared={shared}\n"
                                     f"expected {expected!r}\nreceived {actual!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    program = parser.parse_args().program.resolve(strict=True)
    count = 0
    for case in cases():
        check(program, *case)
        count += 1
    print(f"Verified separate streams and shared-pipe order for {count} JSONL cases")


if __name__ == "__main__":
    main()
