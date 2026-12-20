"""Linux release check for shuffled numeric call IDs. Put TMPDIR on a large disk."""

import argparse
import json
from math import gcd
from pathlib import Path
import statistics
import subprocess
import tempfile
import time


def write_trace(path, groups):
    # Two full permutations without keeping millions of rows in Python.
    # The latest snapshot arrives first and a stale update follows it.
    with path.open("wb") as out:
        for seq, step in [(2, 104729), (1, 65537)]:
            while gcd(step, groups) != 1:
                step += 1
            for i in range(groups):
                call = (i * step + seq) % groups
                tokens = 1 + call % 100 if seq == 2 else 0
                out.write(f'{{"call_id":{call},"seq":{seq},"tokens":{tokens}}}\n'.encode())


def check(program, root, groups, repeat, max_bytes):
    source = root / "trace.jsonl"
    rss = root / "rss"
    write_trace(source, groups)
    full, rest = divmod(groups, 100)
    total = full * 5050 + rest * (rest + 1) // 2
    for query, expected, budget in [
        ("group_by(.call_id) | length", groups, 64),
        ("group_by(.call_id) | map(max_by(.seq) | .tokens) | add", total, 96),
    ]:
        runs = []
        for iteration in range(repeat + 1):
            with source.open("rb") as data:
                cmd = ["/usr/bin/time", "-o", rss, "-f", "%M", program, "-cs",
                       "--max-groups", str(groups), query]
                if max_bytes:
                    cmd.extend(["--max-group-bytes", str(max_bytes), "--spill-dir", str(root)])
                start = time.perf_counter_ns()
                p = subprocess.run(cmd, stdin=data, capture_output=True, timeout=300)
                elapsed = (time.perf_counter_ns() - start) / 1e6
            if p.returncode or p.stderr or p.stdout != f"{expected}\n".encode():
                raise AssertionError((query, p.returncode, p.stdout[:100], p.stderr[:100]))
            peak = int(rss.read_text()) / 1024
            # Budgeted mode has a fixed allowance independent of the number of keys.
            allowance = 2 * max_bytes if max_bytes else groups * budget
            if peak > 16 + allowance / (1 << 20):
                raise AssertionError((query, groups, peak, "exceeded RSS budget"))
            if iteration:
                runs.append((elapsed, peak))
        ms, mib = map(statistics.median, zip(*runs))
        print(json.dumps(dict(groups=groups, max_group_bytes=max_bytes, query=query,
                              ms=round(ms, 2), peak_MiB=round(mib, 2), samples=runs)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--groups", type=int, nargs="+", default=[100_000, 1_000_000])
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--max-group-bytes", type=int, help="Exercise disk spill under a fixed RSS allowance")
    args = parser.parse_args()
    if args.repeat < 1 or min(args.groups) < 1 or (args.max_group_bytes is not None and args.max_group_bytes < 1):
        parser.error("group counts, budgets and repetitions must be positive")
    with tempfile.TemporaryDirectory(prefix="rjaq-groups-") as tmp:
        for groups in args.groups:
            check(args.program, Path(tmp), groups, args.repeat, args.max_group_bytes)


if __name__ == "__main__":
    main()
