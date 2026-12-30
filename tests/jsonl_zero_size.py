"""Check Linux JSONL inputs whose reported size is zero.

Replay with python3 tests/jsonl_zero_size.py ./bazel-bin/rjaq.
A candidate wrapper can add worker options and forward all arguments and stdin.
"""

import argparse
import os
from pathlib import Path
import stat
import subprocess
import tempfile

from jsonl_order import Result, compare


PID_MAX = Path("/proc/sys/kernel/pid_max")
# Start with a digit so even a one-byte preflight read changes the result.
ROWS = b"17\n42"
OUTPUT = b"17\n42\n"
PLAN = (b'{"file":"<stdin>","format":"json","plan":"records","streaming":true,'
        b'"group_limits":false,"max_groups":null,"max_group_bytes":null,"spill_allowed":false}\n')


def invoke(program, *flags, path=None, stdin=subprocess.DEVNULL):
    command = [program, *flags, "-c", "."]
    if path is not None:
        command.append(path)
    run = subprocess.run(command, stdin=stdin, capture_output=True, timeout=10)
    return Result(run.returncode, run.stdout, run.stderr)


def replay_stdin(program, source, expected):
    # All three invocations inherit the same open description. Any preflight
    # read would also remove bytes from the final invocation.
    compare("check", Result(0), invoke(program, "--check", stdin=source))
    compare("explain", Result(0, PLAN), invoke(program, "--explain", stdin=source))
    compare("shared stdin", expected, invoke(program, stdin=source))


def replay_file(program, path, size, output):
    expected = Result(0, output)
    with path.open("rb", buffering=0) as source:
        info = os.fstat(source.fileno())
        compare(f"{path} regular", True, stat.S_ISREG(info.st_mode))
        compare(f"{path} size", size, info.st_size)
        replay_stdin(program, source, expected)
    compare(str(path), expected, invoke(program, path=path))


def replay_pipe(program):
    # A pipe always supplies a deterministic size-zero control, even without
    # procfs. The procfs case also exercises the regular-file dispatch path.
    reader, writer = os.pipe()
    with os.fdopen(reader, "rb", buffering=0) as source:
        with os.fdopen(writer, "wb") as sink:
            sink.write(ROWS)
        size = os.fstat(reader).st_size
        compare("pipe size", 0, size)
        expected = Result(0, OUTPUT)
        # Model a reader that limits its only read to the reported file size.
        early = Result(0, source.read(size))
        try:
            compare("early EOF", expected, early)
        except AssertionError:
            pass
        else:
            raise AssertionError("accepted EOF based on the reported size")
        replay_stdin(program, source, expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    program = parser.parse_args().program.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "rows.jsonl"
        for data, output in ((b"", b""), (ROWS, OUTPUT)):
            path.write_bytes(data)
            replay_file(program, path, len(data), output)
    replay_pipe(program)
    try:
        raw = PID_MAX.read_bytes()
    except (FileNotFoundError, PermissionError) as exc:
        print(f"Skipped {PID_MAX} ({exc.strerror}). Regular files and synthetic pipe passed.")
        return
    expected = b"%d\n" % int(raw)
    replay_file(program, PID_MAX, 0, expected)
    print("Passed regular files, size-zero procfs and pipe, preflight and early EOF control")


if __name__ == "__main__":
    main()
