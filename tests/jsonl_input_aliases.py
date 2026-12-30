"""Check per-operand names and formats for one Linux file with multiple links.

From the repository root run python3 tests/jsonl_input_aliases.py PROGRAM.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from jsonl_order import Error, Result, compare


DATA = b"[1]\n[2]\n"
FORMATS = {"r.jsonl": "json", "./s.tsv": "tsv", "h.csv": "csv"}


def lines(values):
    return b"".join((json.dumps(value, separators=(",", ":")) + "\n").encode() for value in values)


def cases():
    # Keep these as strings. Path would strip the leading ./ from the TSV operand.
    for first, second in [("./s.tsv", "h.csv"), ("h.csv", "./s.tsv")]:
        names = ("r.jsonl", first, second, "r.jsonl")
        for force_json in (False, True):
            flags = ("--json-errors", "-c")
            if force_json:
                flags += ("--from", "json")
            plans = []
            rows = []
            for name in names:
                fmt = "json" if force_json else FORMATS[name]
                plan = "path" if fmt == "json" else "records"
                plans.append(dict(file=name, format=fmt, plan=plan, streaming=True, group_limits=False,
                                  max_groups=None, max_group_bytes=None, spill_allowed=False))
                values = (1, 2) if fmt == "json" else ("[1]", "[2]")
                rows.extend((name, value) for value in values)

            yield (*flags, "--explain", ".[0]", *names), Result(0, lines(plans))
            yield (*flags, ".[0]", *names), Result(0, lines(value for _, value in rows))
            yield (*flags, "[input_filename, .[0]]", *names), Result(0, lines(rows))
            if force_json:
                expected = Result(0, b"2\n3\n" * 4)
            else:
                error = Error("evaluation", 'cannot calculate "[1]" + 1')
                expected = Result(5, b"2\n3\n", error.render(first, "structured", 5))
            yield (*flags, ".[0] + 1", *names), expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    program = parser.parse_args().program.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "r.jsonl"
        source.write_bytes(DATA)
        link = root / "s.tsv"
        link.symlink_to("r.jsonl")
        os.link(source, root / "h.csv")
        original = source.stat()
        identities = {"r.jsonl": original, "h.csv": original, "s.tsv": link.lstat()}

        checks = list(cases())
        compare("alias case count", 16, len(checks))
        compare("distinct alias invocations", 16, len({args for args, _ in checks}))
        for args, expected in checks:
            result = subprocess.run([program, *args], cwd=root, input=b"", capture_output=True, timeout=10)
            compare(args, expected, Result(result.returncode, result.stdout, result.stderr))
            compare("directory entries", sorted(identities), sorted(p.name for p in root.iterdir()))
            for name, before in identities.items():
                compare(f"{name} identity", True, os.path.samestat(before, (root / name).lstat()))
            compare("s.tsv target", "r.jsonl", os.readlink(link))
            compare("file bytes", DATA, source.read_bytes())
    print(f"Passed {len(checks)} JSONL input alias checks")


if __name__ == "__main__":
    main()
