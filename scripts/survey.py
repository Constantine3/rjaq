"""Prepare, run or inspect a local, unranked cross-tool comparison. No downloads."""

import argparse
from collections import Counter
from contextlib import suppress
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import random
import resource
import selectors
import signal
import subprocess
import tempfile
import time

from stable_evidence import fingerprint, read_json, require, sha
from stable_trials import environment
from survey_cases import SEED, cases
from survey_tools import INPUT, inventory, resolve, validate


FILENAME = "events with spaces.jsonl"
TIMEOUT = 10
LIMIT = 8 * 1024 * 1024


def classify(case, status, out, err, modified):
    if modified:
        return "failed", "unexpected file change"
    if status < 0 or status >= 126:
        return "failed", "signal or launch error"
    if case.name == "bsearch" and status and not out and b"bsearch" in err.lower() and any(
            word in err.lower() for word in (b"invalid input text", b"not defined", b"unknown function")):
        return "unsupported", "bsearch rejected"
    if status != case.exit:
        if case.diagnostic == "parse" and status and out == case.expected and b"invalid character" in err:
            return "different", "rejected malformed input with a different exit code"
        return ("failed", "unexpected exit") if status else ("mismatch", "accepted malformed input")
    if out != case.expected:
        return "mismatch", "ordered stdout differs"
    if case.diagnostic == "parse":
        if not any(word in err.lower() for word in
                   (b"parse error", b"failed to parse", b"invalid json", b"expected json", b"invalid character")):
            return "mismatch", "missing parse diagnostic"
    elif err:
        return "mismatch", "unexpected diagnostic"
    return "match", "verified"


def feed(child, source, deadline):
    """Use the pidfd instead of timing Python's polling backoff on tiny inputs."""
    with selectors.DefaultSelector() as ready:
        pidfd = os.pidfd_open(child.pid)
        try:
            ready.register(pidfd, selectors.EVENT_READ)
            if child.stdin:
                os.set_blocking(child.stdin.fileno(), False)
                ready.register(child.stdin, selectors.EVENT_WRITE)
            while (remaining := deadline - time.perf_counter_ns()) > 0:
                for key, _ in ready.select(remaining / 10**9):
                    if key.fd == pidfd:
                        return True
                    try:
                        source = source[os.write(key.fd, source):]
                    except BrokenPipeError:
                        source = b""
                    if not source:
                        ready.unregister(child.stdin)
                        child.stdin.close()
            return False
        finally:
            os.close(pidfd)


def cpu_time():
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((used.ru_utime + used.ru_stime) * 10**6)


def invoke(prefix, args, case, mode, work, timeout=TIMEOUT):
    input_file = work / FILENAME
    if mode == "file":
        input_file.write_bytes(case.source)
        original = input_file.stat()
    out, err, usage = (work.parent / name for name in ("stdout", "stderr", "usage"))
    cmd = ["/usr/bin/prlimit", "--core=0", f"--fsize={LIMIT}", "--", "/usr/bin/time",
           "-q", "-f", "%M %I %O", "-o", str(usage), "--", *prefix,
           *(word.replace(INPUT, FILENAME) for word in args)]
    piped = mode == "pipe"
    with out.open("xb") as stdout, err.open("xb") as stderr:
        cpu = cpu_time()
        start = time.perf_counter_ns()
        child = subprocess.Popen(cmd, stdin=subprocess.PIPE if piped else subprocess.DEVNULL,
                                 stdout=stdout, stderr=stderr, cwd=work, env=environment(work),
                                 start_new_session=True)
        try:
            finished = feed(child, case.source, start + timeout * 10**9)
            elapsed = time.perf_counter_ns() - start
        finally:
            # Kill any helpers while the group leader still owns its PID, then reap the wrapper.
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=2)
            if child.stdin:
                child.stdin.close()
    cpu = cpu_time() - cpu
    stdout, stderr = out.read_bytes(), err.read_bytes()
    changed = set(work.iterdir()) != (set() if piped else {input_file})
    if not piped:
        changed |= (input_file.is_symlink() or not input_file.is_file()
                    or input_file.stat().st_ctime_ns != original.st_ctime_ns
                    or input_file.stat().st_size != len(case.source) or input_file.read_bytes() != case.source)
    result = dict(exit=child.returncode, stdout=sha(stdout), stderr=sha(stderr), bytes=len(stdout),
                  stderr_bytes=len(stderr), changed=changed, wall_ns=elapsed)
    if not finished or elapsed > timeout * 10**9:
        return dict(result, status="failed", reason="timeout")
    status, reason = classify(case, child.returncode, stdout, stderr, changed)
    if not usage.is_file() or len(fields := usage.read_text().split()) != 3:
        return dict(result, status="failed", reason="no resource reading")
    peak, reads, writes = fields
    if not all(x.isdecimal() for x in fields) or not int(peak):
        return dict(result, status="failed", reason="invalid resource reading")
    return dict(result, status=status, reason=reason, peak_kib=int(peak), cpu_us=cpu,
                blocks_in=int(reads), blocks_out=int(writes))


def capture(command, args, case, mode):
    try:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            return invoke(command, args, case, mode, work)
    except (OSError, subprocess.SubprocessError, ValueError):
        return dict(status="failed", reason="execution or resource collection failed")


def run_group(tools, programs, case, mode, cpus, repeats, shuffle):
    rows = {}
    pending = []
    for name, tool in tools.items():
        command, status, reason = programs[name]
        entry = tool["queries"][case.name][mode]
        row = dict(case=case.name, tool=name, group=tool["group"], mode=mode, cpus=cpus, samples=[])
        rows[name] = row
        if not command:
            row.update(status=status, reason=reason)
        else:
            probe = capture(command, entry["argv"], case, mode)
            row["probe"] = {k: v for k, v in probe.items()
                            if k not in ("wall_ns", "peak_kib", "cpu_us", "blocks_in", "blocks_out")}
            row.update(status=probe["status"], reason=probe["reason"])
            if case.timed and probe["status"] == "match":
                pending.append(name)
    for index in range(repeats + 1):
        shuffle(pending)
        for order, name in enumerate(pending):
            args = tools[name]["queries"][case.name][mode]["argv"]
            sample = capture(programs[name][0], args, case, mode)
            row = rows[name]
            row["samples"].append(dict(sample, round=index, order=order))
            if sample["status"] != "match":
                row.update(status=sample["status"], reason=sample["reason"])
        pending = [n for n in pending if rows[n]["status"] == "match"]
    return list(rows.values())


def cpu_topology(cpus):
    topology = []
    for cpu in cpus:
        folder = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology")
        topology.append([int((folder / key).read_text()) for key in ("physical_package_id", "core_id")])
    return topology


def run(plan, paths, cpus, repeats, work):
    validate(plan)
    require(1 <= repeats <= 25, "use 1 to 25 measured repetitions")
    original = os.sched_getaffinity(0)
    require(len(cpus) >= 2 and len(set(cpus)) == len(cpus) and set(cpus) <= original,
            "choose at least two distinct, available CPUs")
    topology = cpu_topology(cpus)
    require(len(set(map(tuple, topology))) == len(cpus), "choose different physical cores")
    tools = plan["tools"]
    require(paths.keys() <= tools.keys(), "unknown private mapping")
    programs = {n: resolve(n, t["identity"], paths.get(n), work) for n, t in tools.items()}
    rows = []
    shuffle = random.Random(SEED).shuffle
    try:
        for mask in [cpus[:1], cpus]:
            os.sched_setaffinity(0, mask)
            require(os.sched_getaffinity(0) == set(mask), "CPU limit changed")
            for case in cases():
                for mode in case.modes:
                    rows.extend(run_group(tools, programs, case, mode, mask, repeats, shuffle))
    finally:
        os.sched_setaffinity(0, original)
    for name, item in programs.items():
        if item[0] and resolve(name, tools[name]["identity"], paths[name], work) != item:
            for row in rows:
                if row["tool"] == name:
                    row.update(status="failed", reason="tool changed during run")
    return dict(schema=1, date=datetime.now(timezone.utc).date().isoformat(), system=platform.system(),
                architecture=platform.machine(), topology=topology, cpus=cpus,
                plan=plan, plan_sha256=fingerprint(plan), timer_sha256=sha(Path("/usr/bin/time").read_bytes()),
                repeats=repeats, warmups=1, timeout_s=TIMEOUT, file_limit=LIMIT, rows=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    prepare = modes.add_parser("plan")
    prepare.add_argument("--before", type=Path, required=True)
    prepare.add_argument("--formula", type=Path, required=True)
    collect = modes.add_parser("run")
    collect.add_argument("--plan", type=Path, required=True)
    collect.add_argument("--paths", type=Path, required=True)
    collect.add_argument("--cpus", required=True, help="comma-separated CPU IDs on distinct cores")
    collect.add_argument("--repeats", type=int, default=5)
    for command in prepare, collect:
        command.add_argument("--output", type=Path, required=True)
    modes.add_parser("read").add_argument("report", type=Path)
    args = parser.parse_args(argv)
    if args.action == "read":
        rows = read_json(args.report.read_bytes())["rows"]
        for group in ("same-cli", "native"):
            print(group, dict(Counter(r["status"] for r in rows if r["group"] == group)))
        return
    if args.output.exists() or args.output.is_symlink():
        parser.error("choose an unused output path")
    if args.action == "plan":
        result = inventory(read_json(args.before.read_bytes()), args.formula.read_bytes())
    else:
        with tempfile.TemporaryDirectory() as tmp:
            result = run(read_json(args.plan.read_bytes()), read_json(args.paths.read_bytes()),
                         [int(c) for c in args.cpus.split(",")], args.repeats, Path(tmp))
    with tempfile.NamedTemporaryFile(dir=args.output.parent) as output:
        output.write((json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n").encode())
        output.flush()
        os.link(output.name, args.output)


if __name__ == "__main__":
    main()
