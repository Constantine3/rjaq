"""Collect first complete JSONL output and completion time on the stable comparison host."""

from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
import resource
import selectors
import signal
import subprocess
import tempfile
import time

from benchmark_latency import FIRST_INPUT, FIELDS, ROUNDS, expected_output, schedule
from stable_evidence import CLI, SEED, WORKLOADS, check_programs, require, sha
from stable_trials import check_host, check_version, environment, file_sha, prefix, prepared

TIMEOUT_NS = 5_000_000_000
PAUSE_NS = 300_000_000
METHOD = ("Start clock before launching each executable. Observe the first LF on the stdout pipe. "
          "Verify all bytes, empty stderr and successful exit. CPU ms is the process user plus system time. "
          "Round 0 is warmup. Pause uses a pipe with one event and keeps stdin open for 300 ms before EOF. "
          "No explicit flushing flags.")


def cpu_seconds():
    total = resource.getrusage(resource.RUSAGE_CHILDREN)
    return total.ru_stime + total.ru_utime


def trial(command, source, expected, work, pause_line=None):
    """Observe stdout while the child runs. A good prefix alone never qualifies."""
    paused = pause_line is not None
    options = dict(stdin=subprocess.PIPE if paused else source, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                   cwd=work, env=environment(work), bufsize=0, start_new_session=True)
    output = bytearray()
    first = close_by = closed = None
    with selectors.DefaultSelector() as streams:
        cpu = cpu_seconds()
        start = time.perf_counter_ns()
        child = subprocess.Popen(command, **options)
        try:
            for stream in (child.stdout, child.stderr):
                streams.register(stream, selectors.EVENT_READ)
            if paused:
                require(child.stdin.write(pause_line) == len(pause_line), "Incomplete pause input")
                close_by = time.perf_counter_ns() + PAUSE_NS
            deadline = start + TIMEOUT_NS
            while streams.get_map() or (paused and closed is None):
                now = time.perf_counter_ns()
                require(now < deadline, "Latency trial timed out")
                if paused and closed is None and now >= close_by:
                    child.stdin.close()
                    closed = time.perf_counter_ns()
                    continue
                until = min(deadline, close_by) if paused and closed is None else deadline
                for key, _ in streams.select((until - now) / 1e9):
                    chunk = os.read(key.fd, 65536)
                    stamp = time.perf_counter_ns()
                    if not chunk:
                        streams.unregister(key.fileobj)
                        continue
                    require(key.fileobj is child.stdout, "Latency trial wrote to stderr")
                    if first is None and b"\n" in chunk:
                        first = stamp
                    require(len(output) + len(chunk) <= len(expected), "Excess latency output")
                    output.extend(chunk)
            exit_code = child.wait(timeout=max(0, (deadline - time.perf_counter_ns()) / 1e9))
            end = time.perf_counter_ns()
            cpu_ms = (cpu_seconds() - cpu) * 1000
        except BaseException:
            # A descendant holding a pipe must not outlive a failed trial.
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
            raise
        finally:
            for stream in (child.stdin, child.stdout, child.stderr):
                if stream is not None:
                    stream.close()
    require(end <= deadline and first is not None and output == expected and exit_code == 0,
            "Unverified latency trial")
    row = dict(first_ms=(first - start) / 1e6, elapsed_ms=(end - start) / 1e6, cpu_ms=round(cpu_ms, 6),
               stdout_bytes=len(output), stdout_sha256=sha(output), stderr_bytes=0, stderr_sha256=sha(b""),
               exit=exit_code, verified=True)
    if paused:
        row.update(before_close=first < closed, within_pause=first <= close_by)
    return row


def measure(header, tools, paths, work, revision):
    case = WORKLOADS["projection"]
    prepared(work)
    source = work / case["source"]
    require(file_sha(source) == case["sha256"], "Unexpected latency input")
    with source.open("rb") as stream:
        line = stream.readline()
    require(sha(line) == FIRST_INPUT, "Unexpected pause input")
    expected = expected_output()
    check_version(paths["rjaq"]["program"], header["rjaq"]["version"], work)
    commands = {name: [*prefix(name, tools[name], paths[name], work), *case["args"]] for name in CLI}
    manifest = dict(date=datetime.now(UTC).date().isoformat(), base=revision, cpu=header["cpu"],
                    affinity=sorted(os.sched_getaffinity(0)), warmup=1, seed=SEED, rounds=ROUNDS,
                    tools={name: {k: tools[name][k] for k in FIELDS} for name in CLI},
                    args=case["args"], full_input_sha256=case["sha256"], full_output_sha256=case["output"],
                    first_input_sha256=FIRST_INPUT, method=METHOD)
    require(manifest["affinity"] == header["cpus"], "Unexpected latency CPU affinity")
    rows = []
    for mode, index, name in schedule():
        with source.open("rb") as stream:
            try:
                if mode == "regular":
                    result = trial(commands[name], stream, expected, work)
                else:
                    result = trial(commands[name], stream, b"0\n", work, line)
            except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                raise ValueError(f"{name} latency trial {mode} round {index} failed") from error
        rows.append(dict(mode=mode, tool=name, round=index, **result))
    require(file_sha(source) == case["sha256"], "Latency input changed during measurement")
    return manifest, rows


def collect(header, tools, paths, output, revision):
    """Use the already reviewed stable trial identity and restore the calling process's affinity."""
    output = Path(output)
    require(not output.exists() and not output.is_symlink(), "Latency output already exists")
    require(re.fullmatch("[0-9a-f]{40}", revision) and revision != "0" * 40, "Invalid latency revision")
    require(header["rjaq"] == tools["rjaq"] and header["seed"] == SEED and header["cores"] == 8
            and len(set(header["cpus"])) == 8, "Different latency cohort")
    check_host(header["cpus"])
    programs = {name: tools[name] for name in CLI}
    files = {name: paths[name] for name in CLI}
    check_programs(programs, files)
    affinity = os.sched_getaffinity(0)
    try:
        os.sched_setaffinity(0, header["cpus"])
        with tempfile.TemporaryDirectory() as scratch:
            manifest, rows = measure(header, programs, files, Path(scratch), revision)
    finally:
        os.sched_setaffinity(0, affinity)
    check_programs(programs, files)
    output.mkdir(parents=True)
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    with (output / "samples.jsonl").open("w", encoding="utf-8") as log:
        for row in rows:
            log.write(json.dumps(row) + "\n")
    return manifest
