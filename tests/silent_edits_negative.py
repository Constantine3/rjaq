"""Independent negative controls for the silent multi-file replay driver.

This module deliberately mutates an observed snapshot after the real CLI
invocation. It must reject each mutation through silent_edits.check_case while
leaving the explicit expected map untouched.
"""

import argparse
from pathlib import Path
import subprocess
import tempfile

import silent_edits


ORIGINAL = {"a.json": b"1\n", "b.json": b"2\n", "c.json": b"3\n"}
MUTATION_CASES = (
    "normal-0/in-place/plain",
    "halt-1/both/json",
    "halt-4/output/json",
)


def snapshot(root):
    files = {}
    for path in root.rglob("*"):
        name = path.relative_to(root).as_posix()
        if path.is_symlink() or not path.is_file():
            raise AssertionError(f"unexpected non-file entry: {name}")
        files[name] = path.read_bytes()
    return files


def invoke(program, case):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, data in (*ORIGINAL.items(), ("keep.json", silent_edits.KEEP)):
            (root / name).write_bytes(data)
        result = subprocess.run([program, *case.args], cwd=root, input=b"",
                                capture_output=True, timeout=10)
        files = snapshot(root)
        return result, files


def reject(case, side, status, stdout, stderr, files, label, mutate):
    expected = dict(silent_edits.CASES[case].files)
    observed = dict(files)
    mutate(observed)
    changed = [name for name in files.keys() | observed.keys() if files.get(name) != observed.get(name)]
    if len(changed) != 1:
        raise AssertionError(f"{case} ({side}) {label}: expected one changed file, got {changed}")
    name = changed[0]
    try:
        silent_edits.check_case(case, side, status, stdout, stderr, observed)
    except AssertionError as error:
        prefix = f"{case} ({side}): "
        detail = str(error).removeprefix(prefix)
        if detail == str(error) or (not detail.startswith(f"{name} expected ")
                                    and detail not in (f"missing {name}", f"unexpected {name}")):
            raise AssertionError(f"{case} ({side}) {label}: missing diagnostic for {name}") from error
        if dict(silent_edits.CASES[case].files) != expected:
            raise AssertionError(f"{case} ({side}) {label}: expected map was mutated") from error
        silent_edits.check_case(case, side, status, stdout, stderr, files)
        return
    raise AssertionError(f"{case} ({side}) accepted mutation for {name}: {label}")


def mutations(case):
    first = ("rollback first edit", lambda files: files.__setitem__("a.json", b"1\n"))
    second = ("leaked halted output", lambda files: files.__setitem__("b.json", b"22\n"))
    # Output-only leaves a.json intact. A normal in-place edit already wrote 22.
    if case == "halt-4/output/json":
        first = ("edited input with -o", lambda files: files.__setitem__("a.json", b""))
    if case == "normal-0/in-place/plain":
        second = ("rollback second edit", lambda files: files.__setitem__("b.json", b"2\n"))
    return [
        first,
        second,
        ("changed third file", lambda files: files.__setitem__("c.json", b"changed\n")),
        ("wrong destination", lambda files: files.__setitem__("keep.json", b"wrong\n")),
        ("extra staging file", lambda files: files.__setitem__("rjaq.stage", b"unexpected\n")),
        ("missing third file", lambda files: files.pop("c.json", None)),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path, nargs="?")
    args = parser.parse_args()
    programs = [("before", args.before.resolve())]
    if args.after:
        programs.append(("after", args.after.resolve()))
    count = 0
    for side, program in programs:
        for case, spec in silent_edits.CASES.items():
            result, files = invoke(program, spec)
            silent_edits.check_case(case, side, result.returncode,
                                    result.stdout, result.stderr, files)
            if case in MUTATION_CASES:
                for label, mutate in mutations(case):
                    reject(case, side, result.returncode, result.stdout,
                           result.stderr, files, label, mutate)
                    count += 1
    if count != 18 * len(programs):
        raise AssertionError(f"expected 18 negative controls per build, got {count} total")
    print(f"Passed {len(silent_edits.CASES) * len(programs)} positive cases and {count} negative controls.")


if __name__ == "__main__":
    main()
