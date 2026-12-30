"""Check the shared offset of regular-file stdin on Linux."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from jsonl_order import Result, compare, malformed


HEADER = b'{"v":9}\n'
ROWS = HEADER + b'{"v":1}\n{"v":2}\n'
BAD = HEADER + b'{"v":1}\n{"v":]}\n{"v":2}\n'
PLAN = (b'{"file":"<stdin>","format":"json","plan":"path","streaming":true,'
        b'"group_limits":false,"max_groups":null,"max_group_bytes":null,"spill_allowed":false}\n')


def replay(program, path, data, checks):
    path.write_bytes(data)
    # A buffered read could advance the shared kernel offset past the header.
    with path.open("rb", buffering=0) as source:
        compare("header", HEADER, source.read(len(HEADER)))
        compare("starting offset", 8, source.tell())
        for label, flags, expected, offset in checks:
            result = subprocess.run([program, *flags, "--json-errors", "-c", ".v"],
                                    cwd=path.parent, stdin=source, capture_output=True, timeout=10)
            compare(label, expected, Result(result.returncode, result.stdout, result.stderr))
            compare(f"{label} file contents", data, path.read_bytes())
            if offset is not None:
                compare(f"{label} shared offset", offset, source.tell())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("serial", type=Path)
    program = parser.parse_args().serial.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        replay(program, root / "rows.jsonl", ROWS, [
            ("check", ["--check"], Result(0), 8),
            ("explain", ["--explain"], Result(0, PLAN), 8),
            ("first read", [], Result(0, b"1\n2\n"), 24),
            ("repeat at EOF", [], Result(0), 24),
        ])
        # Line numbers start at the suffix. Read-ahead on failure is unspecified.
        error = malformed(2, 5).render("<stdin>", "structured", 5)
        replay(program, root / "bad.jsonl", BAD, [
            ("malformed suffix", [], Result(5, b"1\n", error), None),
        ])
    print("Passed 5 regular-file stdin checks")


if __name__ == "__main__":
    main()
