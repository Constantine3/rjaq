"""Linux-only dispatch evidence for the built CLI. Run separately from timing and CI."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import jsonl_order as order


def check(ok, context):
    if not ok:
        raise ValueError(context)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def traced(root, command, expected, invoke, fault=None):
    log = root / "threads.trace"
    trace = ["strace", "-f", "-q", "-o", log, "-e", "trace=clone,clone3,sched_getaffinity,prlimit64"]
    if fault:
        trace.extend(["-e", f"inject={fault}"])
    result = invoke([*trace, *command])
    lines = log.read_text().splitlines()
    launches = [line for line in lines if "CLONE_THREAD" in line and re.search(r" = [1-9]\d*$", line)]
    exits = [line for line in lines if "+++ exited with " in line]
    check(len(launches) == expected and len(exits) == expected + 1, (command, expected, lines))
    if fault:
        failures = sum("INJECTED" in line for line in lines)
        check(failures >= 1 if fault.endswith("+") else failures == 1, (command, fault, lines))
    return result


def ordered(root, stable, candidate):
    references = order.replay([stable], root)
    # Only these cases have a regular file at or above the dispatch threshold.
    wide = {"empty-tail", "wide-first", "two-input-errors", "input-first", "evaluation-first"}
    counts = []
    for request in range(9):
        extra = ["--threads", str(request)] if request else []
        launched = []
        group = Counter()
        for case in order.cases():
            if case.path == "rows.jsonl":
                (root / case.path).write_bytes(case.data)
                check((len(case.data) >= 65536) == (case.name in wide), case.name)
            for source in case.sources():
                for mode, flags in order.MODES.items():
                    key = (case.name, source, mode)
                    args = [candidate, *extra, *flags, "-c", case.query]
                    if source != "<stdin>":
                        args.append(source)
                    eligible = source == "rows.jsonl" and case.name in wide and mode != "exit"
                    workers = request if request > 1 and eligible else 0
                    result = traced(root, args, workers, lambda cmd: order.invoke(cmd, case, source, root))
                    order.compare(key, case.expected(source, mode), result)
                    order.compare(key, references[key], result)
                    group[workers] += 1
                    if workers:
                        launched.append(list(key))
        check(sum(group.values()) == len(references), request)
        counts.append(dict(request=request or "default", starts=dict(group), launched=launched))
    return counts


def limits(root, candidate, cpus):
    rows = root / "long.jsonl"
    payload = b'{"n":3}\n' * 8192
    rows.write_bytes(payload)
    want = b"3\n" * 8192

    def invoke(cmd):
        return subprocess.run(cmd, cwd=root, capture_output=True, timeout=15)

    def ok(result, expected):
        check((result.returncode, result.stdout, result.stderr) == (0, expected, b""), result.args)

    groups = []
    for count in range(1, 9):
        os.sched_setaffinity(0, cpus[:count])
        group = []
        for n in range(1, 9):
            args = [candidate, "--threads", str(n), ".n", rows]
            ceiling = min(n, count)
            workers = ceiling if ceiling > 1 else 0
            probe = traced(root, [*args, "--explain"], 0, invoke)
            check(probe.returncode == 0 and not probe.stderr, args)
            plan = json.loads(probe.stdout)["threads"]
            check((plan["requested"], plan["cpu_limit"], plan["max_workers"]) == (n, count, workers), plan)
            check(plan["plan"] == ("conditional" if workers else "serial"), plan)
            ok(traced(root, args, workers, invoke), want)
            group.append(workers)
        groups.append(group)
    args = [candidate, "--threads", "8", ".n", rows]
    lookup = "sched_getaffinity:error=EIO:when=1"
    failed = traced(root, [*args, "--explain"], 0, invoke, lookup)
    check(failed.returncode == 0 and not failed.stderr, lookup)
    plan = json.loads(failed.stdout)["threads"]
    check(plan["cpu_limit"] is None and plan["max_workers"] == 0 and plan["plan"] == "serial", plan)
    ok(traced(root, args, 0, invoke, lookup), want)
    for nth in (1, 2):
        blocked = f"prlimit64:error=EPERM:when={nth}"
        denied = traced(root, [*args, "--explain"], 0, invoke, blocked)
        check(denied.returncode == 0 and not denied.stderr, blocked)
        serial = json.loads(denied.stdout)["threads"]
        check(serial["plan"] == "serial" and serial["max_workers"] == 0 and "unavailable" in serial["reason"], serial)
        ok(traced(root, args, 0, invoke, blocked), want)
    # The pinned thread builder retries after a transient clone failure.
    ok(traced(root, args, 8, invoke, "clone:error=EAGAIN:when=2"), want)
    for nth in (1, 2, 8):
        ok(traced(root, args, nth - 1, invoke, f"clone:error=EAGAIN:when={nth}+"), want)
    rows.write_bytes(payload[:-1])
    ok(traced(root, args, 0, invoke), want)
    return dict(starts_by_cpus_and_request=groups, lookup_failure=plan, transient_retry=2, launch_failure=[1, 2, 8])


def modes(root, candidate):
    rows = b'{"n":3}\n' * 8192
    tiny = '{"n":"a"}\n{"n":0}\n{"n":"雪"}\n'.encode()
    grow = b'{"n":1}\n' * 8192 + b'{"n":1048576}\n{"n":2}\n'
    huge = b'{"n":3}\n' * 256 + b'{"n":42,"ignored":"' + b"x" * 600000 + b'"}\n{"n":9}\n'
    cases = [
        ("multiple", [".n", "a", "b"], rows, 0),
        ("slurp", ["-s", "length", "a"], rows, 0),
        ("unbuffered", ["--unbuffered", ".n", "a"], rows, 0),
        ("in-place", ["-i", ".n", "a"], rows, 0),
        ("output", ["-o", "dest", ".n", "a"], rows, 0),
        ("existing", ["-o", "dest", ".n", "a"], rows + b'{"n":', 0),
        ("stateful", ["input", "a"], rows, 0),
        ("raw", ["-R", ".", "a"], rows, 0),
        ("color", ["-C", ".n", "a"], rows, 0),
        ("exit", ["-e", ".n", "a"], rows, 0),
        ("empty", [".n", "a"], b"", 0),
        ("tiny-join-first", ["-j", "--to", "json", ".n", "a"], tiny, 0),
        ("tiny-join-last", ["--to", "json", "-j", ".n", "a"], tiny, 0),
        ("tiny-json", ["--to", "json", ".n", "a"], tiny, 0),
        ("tiny-join", ["-j", ".n", "a"], tiny, 0),
        ("oversized-record", [".n", "a"], huge, 8),
        ("oversized-reply", ['"x" * .n', "a"], grow, 8),
    ]
    observed = {}
    for name, args, data, expected in cases:
        def invoke(cmd):
            for path, payload in (("a", data), ("b", rows), ("dest", b"original")):
                (root / path).write_bytes(payload)
            p = subprocess.run(cmd, cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
            files = {path.name: path.read_bytes() for path in root.iterdir()
                     if path.is_file() and path.name != "threads.trace"}
            return p.returncode, p.stdout, p.stderr, files

        control = traced(root, [candidate, *args], 0, invoke)
        result = traced(root, [candidate, "--threads", "8", *args], expected, invoke)
        check(result == control, name)
        observed[name] = dict(starts=expected, status=result[0], bytes=len(result[1]))
    return observed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stable", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    stable, candidate = args.stable.resolve(strict=True), args.candidate.resolve(strict=True)
    original = sorted(os.sched_getaffinity(0))
    if len(original) < 8:
        parser.error("dispatch replay requires eight available logical CPUs")
    before = [digest(p) for p in (stable, candidate)]
    order.check_oracle()
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "unreadable.jsonl").mkdir()
        try:
            os.sched_setaffinity(0, original[:8])
            review = ordered(root, stable, candidate)
            cpu = limits(root, candidate, original[:8])
            tests = modes(root, candidate)
        finally:
            os.sched_setaffinity(0, original)
    check(before == [digest(p) for p in (stable, candidate)], "executables changed")
    print(json.dumps(dict(stable=before[0], candidate=before[1], cpus=original[:8],
                          ordered=review, limits=cpu, modes=tests), separators=(",", ":")))


if __name__ == "__main__":
    main()
