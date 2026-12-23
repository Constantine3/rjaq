"""Run checked, offline query benchmarks on Linux with GNU time."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from group_scale import write_trace


class Case(NamedTuple):
    source: Path
    args: list
    expected: bytes


def compact(value):
    return (json.dumps(value, separators=(",", ":")) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def general(root):
    trace, empty = root / "trace.jsonl", root / "empty"
    write_trace(trace, 100_000)
    empty.write_bytes(b"")
    dynamic, updated = bytearray(), bytearray()
    first = last = None
    total = 0
    with trace.open("rb") as data:
        for line in data:
            row = json.loads(line)
            key = row["call_id"], row["seq"]
            if first is None or key < first[0]:
                first = key, line
            if last is None or key > last[0]:
                last = key, line
            total += row["tokens"]
            dynamic.extend(f'{row["tokens"]}\n'.encode())
            row["tokens"] += 1
            updated.extend(compact(row))
    return {
        "copy": Case(trace, ["-c", "."], trace.read_bytes()),
        "dynamic": Case(trace, ["-c", "--arg", "k", "tokens", ".[$k]"], bytes(dynamic)),
        "update": Case(trace, ["-c", ".tokens += 1"], bytes(updated)),
        "sort": Case(trace, ["-cs", "sort_by(.call_id, .seq) | (.[0], .[-1])"], first[1] + last[1]),
        "input": Case(trace, ["-nc", "reduce inputs as $r (0; . + $r.tokens)"], compact(total)),
        "int": Case(empty, ["-nc", "reduce range(0;200000) as $i (0; . + $i)"],
                    compact(sum(range(200_000)))),
    }


def identify(program):
    path = shutil.which(program)
    if not path:
        raise ValueError(f"executable not found: {program}")
    proc = subprocess.run([program, "--version"], stdin=subprocess.DEVNULL, capture_output=True)
    if proc.returncode or proc.stderr or not proc.stdout.strip():
        raise ValueError(f"{program} --version exited {proc.returncode}, stderr={proc.stderr[:200]!r}")
    return dict(version=proc.stdout.decode().strip(), binary_sha256=digest(Path(path).read_bytes()))


def measure(argv, case, root):
    rss, output = root / "rss", root / "stdout"
    cmd = ["/usr/bin/time", "-o", rss, "-f", "%M", *argv]
    with case.source.open("rb") as data, output.open("wb") as out:
        start = time.perf_counter_ns()
        proc = subprocess.run(cmd, stdin=data, stdout=out, stderr=subprocess.PIPE)
        ms = (time.perf_counter_ns() - start) / 1e6
    if proc.returncode or proc.stderr:
        raise ValueError(f"exit {proc.returncode}, stderr={proc.stderr[:200]!r}")
    actual = output.read_bytes()
    if actual != case.expected:
        raise ValueError(f"stdout mismatch, SHA-256 {digest(actual)}, expected {digest(case.expected)}")
    return [ms, int(rss.read_text()) / 1024]


def summarize(job, samples, repeat):
    name = f"{job['case']}/{job['program']}"
    if not isinstance(samples, list) or len(samples) != repeat:
        raise ValueError(f"{name} expected {repeat} samples")
    for pair in samples:
        if (not isinstance(pair, list) or len(pair) != 2 or
                not all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in pair)):
            raise ValueError(f"{name} invalid sample {pair!r}")
    ms, mib = map(statistics.median, zip(*samples))
    return dict(job, samples=samples, ms=round(ms, 3), peak_MiB=round(mib, 3))


def check_report(path, jobs, repeat):
    pending = jobs.copy()
    with path.open("rb") as report:
        for number, line in enumerate(report, 1):
            try:
                row = json.loads(line)
                key = row["case"], row["program"]
                job = pending.pop(key, None)
            except (KeyError, TypeError, ValueError) as error:
                case, role = next(iter(pending), ("extra", "row"))
                raise ValueError(f"{case}/{role} invalid JSONL row {number}") from error
            if job is None:
                raise ValueError(f"{key[0]}/{key[1]} duplicate or unexpected row")
            expected = summarize(job, row.get("samples"), repeat)
            if row != expected:
                raise ValueError(f"{key[0]}/{key[1]} incorrect metadata or medians")
    if pending:
        case, role = next(iter(pending))
        raise ValueError(f"{case}/{role} missing row")


def make_jobs(args, cases):
    programs = {"rjaq": args.rjaq}
    if args.before:
        programs["before"] = args.before
    builds = {role: identify(path) for role, path in programs.items()}
    inputs = {path: digest(path.read_bytes()) for path in {c.source for c in cases.values()}}
    jobs = {}
    for name, case in cases.items():
        output = digest(case.expected)
        for role, program in programs.items():
            jobs[name, role] = dict(suite=args.suite, case=name, program=role, **builds[role],
                                    argv=[program, *case.args], bytes=case.source.stat().st_size,
                                    input_sha256=inputs[case.source], seed=args.seed, positions=[],
                                    output_sha256=output)
    return jobs


def run(args, root):
    cases = general(root)
    jobs = make_jobs(args, cases)
    rng = random.Random(args.seed)
    samples = {key: [] for key in jobs}
    for iteration in range(args.repeat + 1):
        order = list(jobs)
        rng.shuffle(order)
        for position, key in enumerate(order):
            job = jobs[key]
            job["positions"].append(position)
            if args.check_report:
                continue
            name, role = key
            try:
                pair = measure(job["argv"], cases[name], root)
            except (ValueError, OSError) as error:
                raise ValueError(f"{name}/{role} {shlex.join(job['argv'])}: {error}") from error
            if iteration:
                samples[key].append(pair)

    if args.check_report:
        check_report(args.check_report, jobs, args.repeat)
        return
    rows = [summarize(job, samples[key], args.repeat) for key, job in jobs.items()]
    for row in rows:
        print(json.dumps(row))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["general"], required=True)
    parser.add_argument("--rjaq", default="./bazel-bin/rjaq")
    parser.add_argument("--before", help="Second local executable for a paired run")
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--seed", type=int, default=617)
    parser.add_argument("--check-report", type=Path,
                        help="Validate saved JSONL with the same builds and settings")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    with tempfile.TemporaryDirectory(prefix="rjaq-queries-") as temp:
        try:
            run(args, Path(temp))
        except (OSError, ValueError) as error:
            raise SystemExit(f"{error}\nReplay with {shlex.join(['python3', *sys.argv])}") from error


if __name__ == "__main__":
    main()
