"""Replay silent multi-file edits against explicit expectations on one or two local builds."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import subprocess
import tempfile


INPUTS = ("a.json", "b.json", "c.json")
FILES = (*INPUTS, "keep.json")
ORIGINAL = (b"1\n", b"2\n", b"3\n")
KEEP = b"keep\n"


@dataclass(frozen=True)
class Case:
    args: tuple
    status: int
    files: dict


def cases():
    # A halt discards the second edit, even after 22 was emitted. Earlier edits
    # survive, but a shared destination only changes on normal completion.
    for label, status, query, edited, output, both in [
        ("normal-0", 0, "if . == 1 then 11 else 22 end",
         (b"11\n", b"22\n", b"22\n"), b"11\n22\n22\n", b""),
        ("halt-0", 0, "if . == 1 then 11 else (22, halt(0)) end",
         (b"11\n", b"2\n", b"3\n"), KEEP, KEEP),
        ("normal-1", 1, "if . == 1 then 11 else false end",
         (b"11\n", b"false\n", b"false\n"), b"11\nfalse\nfalse\n", b""),
        ("halt-1", 1, "if . == 1 then 11 else (22, halt(1)) end",
         (b"11\n", b"2\n", b"3\n"), KEEP, KEEP),
        ("normal-4", 4, "empty", (b"", b"", b""), b"", b""),
        ("halt-4", 4, "if . == 2 then (22, halt(4)) else empty end",
         (b"", b"2\n", b"3\n"), KEEP, KEEP),
    ]:
        for mode, flags, contents in [
            ("in-place", ("-i",), (*edited, KEEP)),
            ("output", ("-o", "keep.json"), (*ORIGINAL, output)),
            ("both", ("-i", "-o", "keep.json"), (*edited, both)),
        ]:
            for diagnostic, prefix in [("plain", ()), ("json", ("--json-errors",))]:
                args = (*prefix, "-ce", *flags, query, *INPUTS)
                yield f"{label}/{mode}/{diagnostic}", Case(args, status, dict(zip(FILES, contents)))


CASES = dict(cases())


def check_case(case, side, status, stdout, stderr, files):
    """Compare one observed exit, both byte streams and the full relative file snapshot."""
    expected = CASES[case]
    differences = []
    for field, actual, wanted in [
        ("status", status, expected.status), ("stdout", stdout, b""), ("stderr", stderr, b""),
    ]:
        if actual != wanted:
            differences.append(f"{field} expected {wanted!r}, got {actual!r}")
    for name in sorted(expected.files.keys() | files.keys()):
        if name not in files:
            differences.append(f"missing {name}")
        elif name not in expected.files:
            differences.append(f"unexpected {name}")
        elif files[name] != expected.files[name]:
            differences.append(f"{name} expected {expected.files[name]!r}, got {files[name]!r}")
    if differences:
        raise AssertionError(f"{case} ({side}): " + ", ".join(differences))


def replay(program, side, case):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, data in zip(FILES, (*ORIGINAL, KEEP)):
            (root / name).write_bytes(data)
        result = subprocess.run([program, *CASES[case].args], cwd=root, input=b"",
                                capture_output=True, timeout=10)
        files = {}
        for path in root.rglob("*"):
            name = path.relative_to(root).as_posix()
            if not path.is_symlink() and path.is_dir() and any(path.iterdir()):
                continue
            if path.is_symlink() or not path.is_file():
                raise AssertionError(f"{case} ({side}): expected a regular file at {name}")
            files[name] = path.read_bytes()
        check_case(case, side, result.returncode, result.stdout, result.stderr, files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path, nargs="?")
    args = parser.parse_args()
    failures = []
    for side, program in (("before", args.before), ("after", args.after)):
        if program is None:
            continue
        program = program.resolve()
        for case in CASES:
            try:
                replay(program, side, case)
            except AssertionError as error:
                failures.append(str(error))
            except (OSError, subprocess.TimeoutExpired) as error:
                failures.append(f"{case} ({side}): {error}")
                break
    if failures:
        raise SystemExit("\n".join(failures))
    builds = "both builds" if args.after else "one build"
    print(f"Passed {len(CASES)} silent edit cases on {builds}.")


if __name__ == "__main__":
    main()
