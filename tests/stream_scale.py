"""Linux memory checks for JSON strings, input folds and arrays. Use TMPDIR on a large disk."""

import argparse
from functools import partial
import os
from pathlib import Path
import re
import resource
import signal
import subprocess
import tempfile
import time


DEFAULT_MIB = 1024
INPUT_ROWS = (8192, 65536)
ARRAY_ROWS = 16384
MAX_RSS = 8
MAX_GROWTH = 2
TIMEOUT = 120


class MeasurementError(AssertionError):
    """A failed scale check with a diagnostic suitable for the command line."""


def input_sum(rows):
    return ["-n"], "reduce inputs as $r (0; . + ($r.n // 0))", f"{rows}\n".encode()


def scenarios(mib=DEFAULT_MIB):
    """Expected commands and answers, grouped by the input file they share."""
    groups = {f"{rows} rows": [input_sum(rows)] for rows in INPUT_ROWS}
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


def timed_run(command, *, observe=None, timeout, **kwargs):
    """The timer and its child must both stop before the next measurement."""
    with subprocess.Popen(command, start_new_session=True, **kwargs) as timer:
        deadline = time.monotonic() + timeout
        while True:
            if observe:
                observe(timer.pid)
            remaining = deadline - time.monotonic()
            try:
                stdout, stderr = timer.communicate(timeout=min(0.002, remaining) if observe else remaining)
                return subprocess.CompletedProcess(command, timer.returncode, stdout, stderr)
            except subprocess.TimeoutExpired:
                if time.monotonic() >= deadline:
                    try:
                        os.killpg(timer.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    timer.communicate()
                    raise


def measure(program, source, flags, query, expected, *, observe=None):
    """Return the unrounded GNU time peak in KiB and any failed check."""
    rss = source.with_suffix(".peak")
    # -q keeps the exit diagnostic out of the numeric file. The status
    # and the program's stdout and stderr are still checked independently.
    cmd = ["/usr/bin/time", "-q", "-f", "%M", "-o", rss, program, "-c", *flags, query]
    try:
        rss.unlink(missing_ok=True)
        with source.open("rb") as data:
            p = timed_run(cmd, stdin=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=TIMEOUT, preexec_fn=limits, observe=observe)
    except subprocess.TimeoutExpired:
        return None, "timed out"
    except OSError:
        return None, "could not run measurement"
    try:
        raw = rss.read_bytes()
    except OSError:
        raw = b""
    peak = int(raw) if re.fullmatch(rb"[0-9]{1,20}\n?", raw) else None
    if p.returncode or p.stderr or p.stdout != expected:
        return peak, (f"incorrect program result (status {p.returncode}, "
                      f"stdout matches: {p.stdout == expected}, stderr bytes: {len(p.stderr)})")
    if not peak:
        return None, "invalid peak RSS from GNU time"
    if peak >= MAX_RSS * 1024:
        return peak, f"streaming filter reached {MAX_RSS} MiB RSS"
    return peak, None


def report(label, peak, flags, query):
    print(f"{label}, {peak / 1024:.2f} MiB peak RSS, {' '.join([*flags, query])}")


def write_counters(source, rows):
    line = b'{"n":1,"body":"' + b'x' * 1024 + b'"}\n'
    with source.open("wb") as out:
        for _ in range(rows):
            out.write(line)


def input_pair(program, source, order=INPUT_ROWS, *, observe=None, verbose=False):
    """Keep launch order for replay, but always subtract small from large."""
    peaks = {}
    errors = []
    for rows in order:
        flags, query, expected = input_sum(rows)
        try:
            write_counters(source, rows)
        except OSError:
            peak, error = None, "could not write counter input"
        else:
            sample = partial(observe, rows) if observe else None
            peak, error = measure(program, source, flags, query, expected, observe=sample)
        peaks[rows] = peak
        if verbose and peak is not None:
            report(f"{rows} rows", peak, flags, query)
        if error:
            errors.append(f"{rows} rows: {error}")
    small, large = (peaks[rows] for rows in INPUT_ROWS)
    growth = None if None in (small, large) else large - small
    if growth is not None and growth > MAX_GROWTH * 1024:
        errors.append(f"input sum grew by more than {MAX_GROWTH} MiB RSS")
    if errors:
        values = ", ".join(f"{rows} rows: {peak if peak is not None else 'unavailable'} KiB"
                           for rows, peak in peaks.items())
        delta = "unavailable" if growth is None else f"{growth:+d}"
        errors.append(f"{' '.join([*flags, query])}, {values}, growth {delta} KiB "
                      f"(limit {MAX_GROWTH * 1024} KiB, each peak < {MAX_RSS * 1024} KiB)")
    return peaks, growth, "; ".join(errors)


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
            for flags, query, expected in cases[label]:
                peak, error = measure(args.program, source, flags, query, expected)
                if error:
                    raise MeasurementError(f"{label}, {query}: {error}")
                report(label, peak, flags, query)

        _, _, error = input_pair(args.program, source, verbose=True)
        if error:
            raise MeasurementError(error)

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
    try:
        main()
    except MeasurementError as error:
        raise SystemExit(str(error)) from None
