"""Linux memory checks for JSON strings, input folds and arrays. Use TMPDIR on a large disk."""

import argparse
from pathlib import Path
import resource
import subprocess
import tempfile


DEFAULT_MIB = 1024
INPUT_ROWS = (8192, 65536)
ARRAY_ROWS = 16384
MAX_RSS = 8
MAX_GROWTH = 2


def scenarios(mib=DEFAULT_MIB):
    """Expected commands and answers, grouped by the input file they share."""
    groups = {
        f"{rows} rows": [(["-n"], "reduce inputs as $r (0; . + ($r.n // 0))", f"{rows}\n".encode())]
        for rows in INPUT_ROWS
    }
    length = 'select(length == 2 and .[0] == ["prompt"]) | (.[1] | length)'
    groups[f"{mib} MiB string"] = [
        *[([], ".usage.total_tokens" + suffix, b"314\n") for suffix in ("", " // 0", " // empty")],
        (["--stream"], 'select(length == 2 and .[0] == ["usage","total_tokens"]) | .[1]', b"314\n"),
        (["--stream"], length, f"{mib << 20}\n".encode()),
        (["--stream"], '.[0]', b'["prompt"]\n["usage","total_tokens"]\n["usage","total_tokens"]\n["usage"]\n'),
        (["--stream"], 'select(.[0][-1] == "total_tokens" and length == 2) | .[1]', b"314\n"),
        (["--stream-errors"], 'select(.[0] | type == "string") | .[1]', b""),
    ]
    groups[f"{mib} MiB sibling"] = [
        ([], "select(.ok) | .usage.total", b"314\n"),
        ([], "select(.ok == false) | .usage.total", b""),
        ([], "select(.usage.total == 314) | .ok", b"true\n"),
    ]
    groups[f"{mib} MiB sequence"] = [(["--seq", "--stream"], length, f"\x1e{mib << 20}\n".encode())]
    groups[f"{mib} MiB recovery"] = [(["--seq", "--stream-errors"], 'select(.[0] == []) | .[1]', b"\x1e314\n")]
    groups[f"{ARRAY_ROWS} rows"] = [
        (["-n", "--stream"], "fromstream(1 | truncate_stream(inputs)) | fromstream(tostream) | .payload | length",
         b"4096\n" * ARRAY_ROWS),
    ]
    return groups


def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (320 << 20, 320 << 20))


def check(program, source, label, flags, query, expected):
    rss = source.with_suffix(".peak")
    with source.open("rb") as data:
        cmd = ["/usr/bin/time", "-f", "%M", "-o", rss, program, "-c", *flags, query]
        p = subprocess.run(cmd, stdin=data, capture_output=True, timeout=120, preexec_fn=limits)
    if p.returncode or p.stderr or p.stdout != expected:
        raise AssertionError((query, p.returncode, p.stdout[:100], p.stderr[:100]))
    peak = int(rss.read_text()) / 1024
    print(f"{label}, {peak:.2f} MiB peak RSS, {' '.join([*flags, query])}")
    if peak >= MAX_RSS:
        raise AssertionError("streaming filter reached 8 MiB RSS")
    return peak


def write_counters(source, rows):
    line = b'{"n":1,"body":"' + b'x' * 1024 + b'"}\n'
    with source.open("wb") as out:
        for _ in range(rows):
            out.write(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--mib", type=int, default=DEFAULT_MIB)
    args = parser.parse_args()
    if args.mib < 1:
        parser.error("--mib must be positive")
    cases = scenarios(args.mib)
    with tempfile.TemporaryDirectory(prefix="rjaq-scale-") as tmp:
        source = Path(tmp) / "one.json"

        def run(label):
            return [check(args.program, source, label, *case) for case in cases[label]]

        peaks = []
        for rows in INPUT_ROWS:
            write_counters(source, rows)
            peaks.extend(run(f"{rows} rows"))
        if peaks[1] - peaks[0] > MAX_GROWTH:
            raise AssertionError("input sum grew by more than 2 MiB RSS")

        with source.open("wb") as out:
            out.write(b'{"prompt":"')
            block = b"0123456789abcdef" * 65536
            for _ in range(args.mib):
                out.write(block)
            out.write(b'","usage":{"total_tokens":314}}\n')
        run(f"{args.mib} MiB string")

        with source.open("wb") as out:
            out.write(b'{"ok":true,"usage":{"blob":"')
            for _ in range(args.mib):
                out.write(block)
            out.write(b'","total":314}}\n')
        run(f"{args.mib} MiB sibling")

        # Frame one large text and a small successor. Scanning to the
        # next RS before parsing or while recovering must not buffer it.
        with source.open("wb") as out:
            out.write(b'\x1e{"prompt":"')
            for _ in range(args.mib):
                out.write(block)
            out.write(b'"}\n\x1e314\n')
        run(f"{args.mib} MiB sequence")
        with source.open("r+b") as out:
            out.write(b"\x1ebad\n")
        run(f"{args.mib} MiB recovery")

        # Reconstruct and round-trip one row at a time. Collecting all rows
        # or all events would exceed the RSS budget even for this one array.
        rows = ARRAY_ROWS
        row = b'{"id":1,"payload":"' + b"x" * 4096 + b'"}'
        with source.open("wb") as out:
            out.write(b"[" + row)
            for _ in range(rows - 1):
                out.write(b"," + row)
            out.write(b"]\n")
        run(f"{rows} rows")


if __name__ == "__main__":
    main()
