"""Run rjaq's interactive REPL on a private terminal and cache directory."""

import argparse
import os
from pathlib import Path
import pty
import select
import subprocess
import tempfile
import termios
import time


EOF = b"\x04"


def expect(fd, expected):
    """Read one exact response, using the prompt as a synchronization point."""
    deadline = time.monotonic() + 5
    received = b""
    while received != expected:
        wait = max(0, deadline - time.monotonic())
        if not select.select([fd], [], [], wait)[0]:
            raise AssertionError(f"timeout waiting for {expected!r}, received {received!r}")
        chunk = os.read(fd, 4096)
        received += chunk
        if not chunk or not expected.startswith(received):
            raise AssertionError(f"expected {expected!r}, received {received!r}")


def session(program, root, options, steps, code="repl"):
    cache, home = root / "cache", root / "home"
    cache.mkdir(exist_ok=True)
    (home / ".cache").mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, HOME=str(home), XDG_CACHE_HOME=str(cache), TERM="dumb")
    master, slave = pty.openpty()
    try:
        # Keep canonical input so Ctrl-D reaches read_line as EOF. Disable
        # terminal echo so a typed filter can never masquerade as its result.
        mode = termios.tcgetattr(slave)
        mode[3] = (mode[3] | termios.ICANON) & ~termios.ECHO
        # Preserve newlines verbatim. stdout remains a TTY to exercise -M.
        mode[1] &= ~termios.OPOST
        termios.tcsetattr(slave, termios.TCSANOW, mode)
        with subprocess.Popen(
            [program.resolve(), *options, code], cwd=root, env=env, start_new_session=True,
            stdin=slave, stdout=slave, stderr=slave,
        ) as child:
            try:
                expect(master, b"> ")
                for command, output, depth in steps:
                    data = EOF if command == EOF else (command + "\n").encode()
                    os.write(master, data)
                    expect(master, output.encode() + b"  " * depth + b"> ")
                os.write(master, EOF)
                status = child.wait(timeout=5)
                tail = os.read(master, 4096) if select.select([master], [], [], 0)[0] else b""
                if status or tail:
                    raise AssertionError(f"Ctrl-D returned {status} with extra output {tail!r}")
            finally:
                if child.poll() is None:
                    child.kill()
    finally:
        os.close(slave)
        os.close(master)


def history(root, expected):
    path = root / "cache" / "jaq-history"
    actual = path.read_bytes() if path.exists() else None
    if actual != expected:
        raise AssertionError(f"expected history {expected!r}, got {actual!r}")
    if (root / "home" / ".cache" / "jaq-history").exists():
        raise AssertionError("history ignored XDG_CACHE_HOME")


def check(program):
    with tempfile.TemporaryDirectory(prefix="rjaq-repl-") as directory:
        root = Path(directory).resolve()
        session(program, root, ["-ncM"], [])
        session(program, root, ["-ncM"], [
            ("", "", 0),
            (".", "null\n", 0),
            (r'"C:\\dir\n\"hi\""', r'"C:\\dir\n\"hi\""' + "\n", 0),
            ("", "", 0),
        ])
        # V2 stores filter source, escaping backslashes one additional time.
        first = b"#V2\n.\n" + rb'"C:\\\\dir\\n\\"hi\\""' + b"\n"
        history(root, first)
        session(program, root, ["-nM", "--raw-output"], [
            # Recall the escaped source from the prior process. Repeating
            # the most recent command should not duplicate its history entry.
            ("\x1b[A", 'C:\\dir\n"hi"\n', 0),
            (r'"line 1\nline 2"', "line 1\nline 2\n", 0),
            ('"雪🚀"', "雪🚀\n", 0),
        ])
        history(root, first + rb'"line 1\\nline 2"' + '\n"雪🚀"\n'.encode())
        session(program, root, ["-ncM"], [
            ("   ", "", 0),
            ('{name: "Ada", items: [2, 3]} | repl', "", 1),
            (".", '{"name":"Ada","items":[2,3]}\n', 1),
            (".items | repl", "", 2),
            (".[]", "2\n3\n", 2),
            (EOF, "", 1),
            (".name", '"Ada"\n', 1),
            (EOF, "", 0),
            # Ctrl-D at a fresh prompt skips the remaining sibling prompts.
            ("(1, 2) | repl", "", 1),
            (EOF, "", 0),
            (".", "null\n", 0),
        ])
        (root / "home" / ".jq").mkdir()
        (root / "home" / ".jq" / "twice.jq").write_text("def double: . * 2;", encoding="utf-8")
        (root / "home" / ".jq" / "sample.json").write_text("3 4", encoding="utf-8")
        session(program, root, ["-ncM"], [
            ("$a", "Error: undefined variable: $a\n", 0),
            ("if false then missing else . end", "Error: undefined filter: missing/0\n", 0),
            ("length", "3\n", 0),
            ('include "twice"; double', "6\n", 0),
            ('import "sample" as $s; $s', "[3,4]\n", 0),
            ("$s", "Error: undefined variable: $s\n", 0),
            ("double", "Error: undefined filter: double/0\n", 0),
            ("input_filename", '"<stdin>"\n', 0),
        ], "def length: 12; 7 as $a | 3 | repl")
    print(f"{program} passed 5 isolated REPL sessions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path, help="path to rjaq")
    check(parser.parse_args().program)
