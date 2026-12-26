"""Replay the two Linux input-fold measurements. Print every pair as JSONL."""

import argparse
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time

import stream_scale


def page_sample(timer, program):
    """Read the timed child's pages, never those of GNU time or the replay."""
    try:
        child, = Path(f"/proc/{timer}/task/{timer}/children").read_text().split()
        proc = Path("/proc") / child
        if not (proc / "exe").samefile(program):
            return None
        lines = (proc / "smaps_rollup").read_text().splitlines()
        sizes = {key[:-1]: int(value) for key, value, *unit in map(str.split, lines) if unit == ["kB"]}
        return {name: sizes[name] for name in ("Rss", "Anonymous", "AnonHugePages")}
    except (OSError, ValueError, KeyError):
        # The child may already have exited or procfs may restrict access.
        return None


def observe(program, pages, command, *, timeout, **kwargs):
    """Optional sampling only. GNU time remains the sole source of the gate."""
    pages.append(None)
    deadline = time.monotonic() + timeout
    with subprocess.Popen(command, start_new_session=True, **kwargs) as timer:
        while True:
            sample = page_sample(timer.pid, program)
            if sample and (not pages[-1] or sample["Rss"] > pages[-1]["Rss"]):
                pages[-1] = sample
            try:
                stdout, stderr = timer.communicate(timeout=0.002)
                return subprocess.CompletedProcess(command, timer.returncode, stdout, stderr)
            except subprocess.TimeoutExpired:
                if time.monotonic() >= deadline:
                    os.killpg(timer.pid, signal.SIGKILL)
                    raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--pairs", type=int, default=2, help="alternate small-first and large-first")
    parser.add_argument("--pages", action="store_true", help="sample child smaps_rollup when available")
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("--pairs must be positive")
    try:
        program = args.program.resolve()
        digest = hashlib.sha256(program.read_bytes()).hexdigest()
    except OSError:
        parser.error("cannot read executable")
    failed = False
    with tempfile.TemporaryDirectory(prefix="rjaq-fold-") as tmp:
        source = Path(tmp) / "counters.jsonl"
        order = stream_scale.INPUT_ROWS
        for pair in range(1, args.pairs + 1):
            pages = []
            run = partial(observe, program, pages) if args.pages else None
            peaks, growth, error = stream_scale.input_pair(program, source, order, run=run)
            samples = [dict(rows=rows, peak_kib=peak) for rows, peak in peaks.items()]
            if args.pages:
                for sample, snapshot in zip(samples, pages):
                    sample["smaps_kib"] = snapshot
            print(json.dumps(dict(pair=pair, sha256=digest, samples=samples, growth_kib=growth,
                                  error=error or None)), flush=True)
            if error:
                failed = True
            order = order[::-1]
    try:
        if hashlib.sha256(program.read_bytes()).hexdigest() != digest:
            raise SystemExit("executable changed during replay")
    except OSError:
        raise SystemExit("cannot recheck executable") from None
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
