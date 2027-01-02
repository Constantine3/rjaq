"""Paired Linux CLI benchmarks with a jq oracle and time to the first complete result."""
import argparse
import contextlib
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import selectors
import signal
import subprocess
import tempfile
import time

from stable_trials import environment, file_sha


def counters(work):
    for name, rows, keys, step in [
        ("unique", 8192, 8192, ".[$r.tool] += 1"),
        ("nested", 8192, 8192, ".[$r.tool].n += 1"),
        ("repeat", 100000, 64, ".[$r.tool] |= ((. // 0) + 1)"),
        ("assign", 100000, 64, ".[$r.tool] = $r.id"),
    ]:
        source = work / f"{name}.jsonl"
        with source.open("wb") as dest:
            for index in range(rows):
                dest.write(b'{"tool":"tool-%d","id":%d}\n' % (index % keys, index))
        yield name, source, ["-nc", "reduce inputs as $r ({}; " + step + ")"]


def append(work):
    source = work / "null.json"
    source.write_bytes(b"null")
    for name, prefix in [("plain", ""), ("empty", "empty, ")]:
        yield name, source, ["-c", f"reduce range(100000) as $x ([]; {prefix}. + [$x])"]


def logs(work):
    from log_queries import QUERIES, ROWS, write_export

    source = work / "logs.jsonl"
    write_export(source, ROWS)
    for name, flags, query in QUERIES:
        yield name, source, [flags, query]


def split_export(source, rows):
    """Split four-row blocks on LF boundaries, preserving bytes and operand order."""
    if rows < 16 or rows % 16:
        raise ValueError("need four equal files of four-row blocks")
    parts = {}
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for index in range(4):
            part = source.with_name(f"part-{index}.jsonl")
            with part.open("wb") as output:
                for _ in range(rows // 4):
                    row = stream.readline()
                    if not row.endswith(b"\n"):
                        raise ValueError("incomplete input")
                    digest.update(row)
                    output.write(row)
            parts[part.name] = dict(sha256=file_sha(part), bytes=part.stat().st_size)
        if stream.read(1) or digest.hexdigest() != file_sha(source):
            raise ValueError("split export differs from source")
    return parts


def output(work):
    from measure_fields import FIELD, inputs

    _, source, _ = next(inputs(work))
    for name, args in [
        ("nested", ["-c", FIELD]),
        ("unbuffered", ["--unbuffered", "-c", FIELD]),
        ("ordinary", ["-c", ". as $r | $r" + FIELD]),
        ("direct", ["-c", "select(.id==1) | .z"]),
        ("generator", ["-c", ".usage | .[]"]),
        ("inputs", ["-nc", "inputs | .id"]),
        ("raw", ["-Rr", "."]),
        ("single", ["-nc", "reduce inputs as $r (0; . + $r.id)"]),
    ]:
        yield name, source, args


WORKLOADS = {"counters": counters, "append": append, "logs": logs, "output": output}


def measure(program, args, source, work, timeout=240, *, group_stats=False, observe=False):
    """Measure the whole command and hash all visible output without buffering it."""
    rss = work / "time"
    command = ["/usr/bin/time", "-q", "-f", "%M", "-o", rss, "--", program, *args]
    sha = hashlib.sha256()
    size = lines = first = 0
    with source.open("rb") as src, tempfile.TemporaryFile(dir=work) as err, \
            selectors.DefaultSelector() as selector:
        start = time.perf_counter_ns()
        deadline = time.monotonic() + timeout
        with subprocess.Popen(command, cwd=work, stdin=src, env=environment(work),
                              stdout=subprocess.PIPE, stderr=err, start_new_session=True) as child:
            try:
                selector.register(child.stdout, selectors.EVENT_READ)
                while True:
                    if time.monotonic() >= deadline or not selector.select(deadline - time.monotonic()):
                        raise TimeoutError("query exceeded wall clock limit")
                    chunk = os.read(child.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    if not first and b"\n" in chunk:
                        first = time.perf_counter_ns() - start
                    sha.update(chunk)
                    size += len(chunk)
                    lines += chunk.count(b"\n")
                status = child.wait(timeout=deadline - time.monotonic())
                elapsed = time.perf_counter_ns() - start
            except BaseException:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()
                raise
        err.seek(0)
        diagnostic = err.read(16385)
        if not observe and (status or not first or (diagnostic and not group_stats)):
            raise ValueError(f"expected complete results with no diagnostics, got {status} {diagnostic[:512]!r}")
    sample = dict(output=dict(sha256=sha.hexdigest(), bytes=size, lines=lines), first_ns=first,
                  wall_ns=elapsed, peak_kib=int(rss.read_text().strip()), exit=status)
    if observe and diagnostic:
        # Do not publish local paths or copies of input lines from stderr.
        sample["diagnostic"] = dict(prefix_sha256=hashlib.sha256(diagnostic).hexdigest(),
                                    truncated=len(diagnostic) > 16384)
    if group_stats:
        if len(diagnostic) >= 16385 or len(diagnostic.splitlines()) != 1:
            raise ValueError("expected exactly one statistics line")
        sample["group"] = json.loads(diagnostic)
    return sample


def oracle(path):
    if file_sha(path) != next(line.split()[0] for line in
                              (Path(__file__).parent / "stable.sha256").read_text().splitlines()
                              if line.endswith("  jq")):
        raise ValueError("use the pinned jq binary")
    return path.resolve()


def record(**fields):
    print(json.dumps(fields, separators=(",", ":")), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", choices=WORKLOADS)
    parser.add_argument("--jq", type=Path, required=True)
    for name in ["before", "after"]:
        parser.add_argument(f"--{name}", metavar=("BINARY", "REVISION"), nargs=2, required=True)
    parser.add_argument("--case", action="append", help="select one or more workload cases by name")
    parser.add_argument("--file-jobs", action="store_true",
                        help="split logs four ways and compare both defaults, then --jobs 2 and 4")
    parser.add_argument("--trials", type=int, choices=[1, 3, 5, 7, 9], default=5)
    args = parser.parse_args()
    jq = oracle(args.jq)
    sides = {}
    for name, (binary, rev) in zip(("before", "after"), (args.before, args.after)):
        if not re.fullmatch("[0-9a-f]{40}", rev):
            parser.error("expected a full commit ID")
        path = Path(binary).resolve(strict=True)
        sides[name] = path, dict(revision=rev, sha256=file_sha(path))
    cpus = sorted(os.sched_getaffinity(0))[:4 if args.file_jobs else 1]
    if args.file_jobs and (args.workload != "logs" or len(cpus) != 4):
        parser.error("--file-jobs requires the logs workload and four available CPUs")
    os.sched_setaffinity(0, cpus)
    extra = {}
    if args.file_jobs:
        extra = dict(cpus=cpus, options={"two": ["--jobs", "2"], "four": ["--jobs", "4"]})
        previous = subprocess.run([sides["before"][0], "--capabilities"], check=True,
                                  capture_output=True, timeout=10)
        if "--jobs" in json.loads(previous.stdout)["options"]:
            sides["old_two"] = sides["before"]
            extra["options"]["old_two"] = ["--jobs", "2"]
        sides["two"] = sides["after"]
        if "old_two" in sides:
            sides["old_four"] = sides["before"]
            extra["options"]["old_four"] = ["--jobs", "4"]
        sides["four"] = sides["after"]
    else:
        extra["cpu"] = cpus[0]
    record(kind="paired", workload=args.workload, utc=datetime.now(UTC).isoformat(), **extra,
           platform=platform.platform(), trials=args.trials, jq=file_sha(jq),
           builds={k: v for k, (_, v) in sides.items()})
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        cases = list(WORKLOADS[args.workload](work))
        parts = {}
        if args.file_jobs:
            from log_queries import ROWS

            parts = split_export(cases[0][1], ROWS)
            record(kind="files", files=parts)
        selected = set(args.case or [])
        missing = selected.difference(name for name, _, _ in cases)
        if missing:
            parser.error(f"unknown workload cases {sorted(missing)}")
        for name, source, argv in cases:
            if selected and name not in selected:
                continue
            argv = [*argv, *parts]
            stdin = source
            if parts:
                stdin = work / "empty"
                stdin.touch()
            control = measure(jq, argv, stdin, work)
            record(kind="query", name=name, argv=argv, source=file_sha(source),
                   bytes=source.stat().st_size, expected=control["output"])
            for trial in range(args.trials + 1):
                for side in (reversed(sides) if trial % 2 == 0 else sides):
                    path, stamp = sides[side]
                    flags = extra.get("options", {}).get(side, [])
                    result = measure(path, [*flags, *argv], stdin, work)
                    if result["output"] != control["output"] or stamp["sha256"] != file_sha(path):
                        raise ValueError(f"{name} {side}: unexpected output or executable changed")
                    record(kind="sample", name=name, side=side, trial=trial, **result)


if __name__ == "__main__":
    main()
