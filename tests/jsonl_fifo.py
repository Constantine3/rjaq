"""Check Linux FIFO progress and first-error offsets for the serial JSONL reader."""

import argparse
import os
from pathlib import Path
import select
import subprocess
import tempfile
import time


TIMEOUT = 10
NAME = "rows.jsonl"
FIRST = b'{"v":1}'
SECOND = (b'\r\n{\n"pad":"' + b'x' * 131073 + b'",\r\n'
          + '"v":"雪"} {"v":3}'.encode("utf-8"))
BAD = b' {"v":]}'
FIRST_OUT = b"1\n"
SECOND_OUT = '"雪"\n3\n'.encode("utf-8")
ERROR = (b'{"kind":"diagnostic","line":4,"byte":24,"file":"rows.jsonl","category":"input",'
         b'"message":"input starting at line 4: expected JSON value at byte 24",'
         b'"status":5,"code":"invalid_input"}\n')


def remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError("FIFO replay exceeded its deadline")
    return seconds


def send(writer, fragment, deadline):
    pending = memoryview(fragment)
    while pending:
        if not select.select([], [writer], [], remaining(deadline))[1]:
            raise TimeoutError(f"FIFO stalled with {len(pending)} bytes left to write")
        written = writer.write(pending)
        if written:
            pending = pending[written:]


def receive(stdout, expected, deadline):
    actual = b""
    while len(actual) < len(expected):
        if not select.select([stdout], [], [], remaining(deadline))[0]:
            raise TimeoutError(f"expected {expected!r} before EOF, received {actual!r}")
        chunk = stdout.read(len(expected) + 1 - len(actual))
        if not chunk:
            break
        actual += chunk
    if actual != expected:
        raise AssertionError(f"expected {expected!r} before EOF, received {actual!r}")
    return actual


def fifo(command, root, malformed):
    path = root / NAME
    os.mkfifo(path)
    # Linux permits opening both ends at once. Only the child reads. Even if
    # it never opens the FIFO, the parent cannot block waiting for a reader.
    deadline = time.monotonic() + TIMEOUT
    fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
    with os.fdopen(fd, "wb", buffering=0) as writer:
        child = subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        with child.stdout, child.stderr:
            try:
                send(writer, FIRST, deadline)
                output = receive(child.stdout, FIRST_OUT, deadline)
                send(writer, SECOND, deadline)
                output += receive(child.stdout, SECOND_OUT, deadline)
                if malformed:
                    send(writer, BAD, deadline)
                else:
                    writer.close()
                # The malformed run must exit while the writer is still open.
                tail, error = child.communicate(timeout=remaining(deadline))
                return child.returncode, output + tail, error
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=TIMEOUT)


def regular(command, root, malformed):
    (root / NAME).write_bytes(FIRST + SECOND + (BAD if malformed else b""))
    result = subprocess.run(command, cwd=root, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=TIMEOUT)
    return result.returncode, result.stdout, result.stderr


def check(label, malformed, actual):
    expected = (5 if malformed else 0, FIRST_OUT + SECOND_OUT, ERROR if malformed else b"")
    if actual != expected:
        raise AssertionError(f"{label} malformed={malformed}\nexpected {expected!r}\nreceived {actual!r}")


def check_oracle():
    for label, actual in [
        ("swapped results", (5, '1\n3\n"雪"\n'.encode("utf-8"), ERROR)),
        ("character offset", (5, FIRST_OUT + SECOND_OUT, ERROR.replace(b'"byte":24', b'"byte":22'))),
    ]:
        try:
            check(label, True, actual)
        except AssertionError:
            continue
        raise AssertionError(f"oracle accepted {label}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("serial", type=Path)
    args = parser.parse_args()
    command = [args.serial.resolve(), "--json-errors", "-c", ".v", NAME]
    check_oracle()
    for malformed in (False, True):
        for replay in (fifo, regular):
            with tempfile.TemporaryDirectory() as tmp:
                check(replay.__name__, malformed, replay(command, Path(tmp), malformed))
    print("Passed 2 FIFO runs, 2 regular-file controls and 2 negative controls")


if __name__ == "__main__":
    main()
