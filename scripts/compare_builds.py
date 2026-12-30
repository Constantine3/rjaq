"""Run or inspect a paired Linux measurement without rebuilding either program."""

import argparse
from contextlib import contextmanager, suppress
from dataclasses import asdict
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import platform
import re
import signal
from statistics import median
import subprocess
import tempfile
import time

from paired_cases import COUNTERS, LIMIT, cases, fingerprint
from release_bench import RSS_GIB, WALL, wait_bounded
from stable_evidence import digest, fingerprint as checksum, read_json, require
from stable_trials import environment, file_sha

SIDES = ("before", "after")
METRICS = ("wall_ns", "peak_kib", *COUNTERS)
REPEATS = (1, 3, 5, 7, 9)
DISABLED = dict(kind="diagnostic", file="<stdin>", category="evaluation", status=5, code="spill_disabled",
                message=f"group buffer exceeds --max-group-bytes {LIMIT} (--no-spill)")


def same(actual, expected, label):
    # In particular, a boolean or 1.0 must never stand in for an integer.
    require(checksum(actual) == checksum(expected), label)


def number(n, lower, upper):
    return type(n) is int and lower <= n <= upper


def checked_stats(case, obj):
    fixed = dict(kind="group-stats", file="<stdin>", plan="aggregate", materialized=False,
                 input_rows=case.source["rows"], group_count=case.groups, limit_bytes=LIMIT,
                 output_rows=case.expected["rows"], output_bytes=case.expected["bytes"], peak_group_rows=0)
    peaks = ("peak_pipeline_bytes", "peak_accumulator_bytes", "peak_merge_bytes", "peak_output_bytes")
    fields = (*COUNTERS, *peaks, "merge_write_bytes", "encoded_rows", "payload_buffers")
    require(isinstance(obj, dict) and set(obj) == set(fixed).union(fields), "group statistic fields")
    same({key: obj[key] for key in fixed}, fixed, "wrong group result counters")
    require(all(number(obj[key], 0, 2**63 - 1) for key in fields), "invalid group counter")
    require(0 < obj["peak_accumulator_bytes"] <= obj["peak_bytes"] <= LIMIT
            and all(obj[key] <= obj["peak_bytes"] for key in peaks),
            "invalid accounted peaks")
    # Stage can write a whole result through a smaller buffer when it spills.
    require(obj["peak_output_bytes"] > 0 and (obj["peak_output_bytes"] >= obj["output_bytes"]
            or obj["spill_bytes"] - obj["merge_write_bytes"] >= obj["output_bytes"]), "inconsistent output peak")
    # Each encoded row returns on at least one merge pass and at most once per pass.
    encoded = obj["encoded_rows"]
    require(encoded <= obj["input_rows"] and encoded <= obj["payload_buffers"] <= encoded * obj["merge_passes"]
            and encoded <= obj["spill_bytes"] - obj["merge_write_bytes"], "inconsistent group accounting")
    spilled = obj["spill_bytes"] > 0
    require(spilled == (obj["merge_passes"] > 0) == (obj["peak_merge_bytes"] > 0)
            and (obj["merge_passes"] > 1) == (obj["merge_write_bytes"] > 0)
            and spilled == (obj["spill_bytes"] > obj["merge_write_bytes"])
            and obj["merge_passes"] <= obj["input_rows"],
            "inconsistent merge")
    require("--no-spill" not in case.args or not spilled, "unexpected disk writes")
    require(case.groups == 2 or spilled, "missing high-cardinality control spill")
    return {key: obj[key] for key in COUNTERS}


def result(case, status, output, diagnostic, disabled):
    same(status, 5 if disabled else 0, "unexpected exit status")
    same(output, fingerprint([]) if disabled else case.expected, "wrong output bytes or rows")
    if disabled:
        same(diagnostic, DISABLED, "wrong spill diagnostic")
    elif case.groups:
        return checked_stats(case, diagnostic)
    else:
        same(diagnostic, None, "unexpected diagnostic")
    return dict.fromkeys(COUNTERS)


def revision_id(value):
    return re.fullmatch("[0-9a-f]{40}", value) and value != "0" * 40


def version(program, work):
    probe = subprocess.run([program, "--version"], stdin=subprocess.DEVNULL, capture_output=True,
                           timeout=10, cwd=work, env=environment(work))
    require(not probe.returncode and not probe.stderr
            and re.fullmatch(rb"rjaq [0-9]+\.[0-9]+\.[0-9]+\n", probe.stdout), "version probe")
    return probe.stdout[:-1].decode("ascii")


def measure(program, root, case, disabled):
    with tempfile.TemporaryDirectory(dir=root) as directory:
        work = Path(directory)
        rss, out, err = (work / name for name in ("time", "out", "err"))
        command = ["/usr/bin/prlimit", "--core=0", "--fsize=134217728", "--", "/usr/bin/time",
                   "-q", "-f", "%M %I %O", "-o", str(rss), "--", program, *case.args]
        with (root / case.source["key"]).open("rb") as src, out.open("xb") as stdout, err.open("xb") as stderr:
            start = time.perf_counter_ns()
            with subprocess.Popen(command, cwd=work, env=environment(work), stdin=src,
                                  stdout=stdout, stderr=stderr, start_new_session=True) as child:
                try:
                    wait_bounded(child, WALL)
                    elapsed = time.perf_counter_ns() - start
                except BaseException:
                    with suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
                    raise
        with out.open("rb") as stream:
            output = fingerprint(iter(lambda: stream.read(65536), b""))
        require(err.stat().st_size < 4096, "unbounded diagnostic")
        raw = err.read_bytes()
        require(not raw or (case.groups and raw.endswith(b"\n") and raw.count(b"\n") == 1),
                "expected at most one group diagnostic")
        diagnostic = read_json(raw) if raw else None
        result(case, child.returncode, output, diagnostic, disabled)
        usage = rss.read_bytes()
        require(re.fullmatch(rb"[1-9][0-9]{0,12}( [0-9]{1,19}){2}\n", usage), "invalid GNU time peak")
        peak, blocks_in, blocks_out = map(int, usage.split())
        return dict(exit=child.returncode, output=output, diagnostic=diagnostic, wall_ns=elapsed,
                    peak_kib=peak, blocks_in=blocks_in, blocks_out=blocks_out)


def summary(case, samples, repeats, seen):
    require(len(samples) == 2 * (repeats + 1), "missing or duplicate sample")
    metrics = {side: [] for side in SIDES}
    for index, row in enumerate(samples):
        turn, pos = divmod(index, 2)
        side = SIDES[pos ^ (turn % 2)]
        require(set(row) == {"turn", "side", "exit", "output", "diagnostic", "wall_ns", "peak_kib",
                             "blocks_in", "blocks_out"}
                and type(row["turn"]) is int and row["turn"] == turn and row["side"] == side,
                "invalid alternation")
        disabled = "--no-spill" in case.args and seen[case.source["key"], side]
        counters = result(case, row["exit"], row["output"], row["diagnostic"], disabled)
        # Group accounting for the same ordered fixture is deterministic. Check warm-ups too.
        if case.groups and turn:
            same(row["diagnostic"], samples[SIDES.index(side)]["diagnostic"], "changed group accounting")
        if case.groups and not turn and "--no-spill" not in case.args:
            seen[case.source["key"], side] = counters["spill_bytes"] > 0
        require(all(number(row[k], 0, 2**63 - 1) for k in ("blocks_in", "blocks_out")),
                "invalid block counters")
        require(number(row["wall_ns"], 1, WALL * 10**9)
                and number(row["peak_kib"], 1, RSS_GIB << 20), "invalid time or RSS")
        if turn:
            metrics[side].append(dict(wall_ns=row["wall_ns"], peak_kib=row["peak_kib"], **counters))
    medians = {side: {key: median(r[key] for r in values) if values[0][key] is not None else None
                      for key in METRICS} for side, values in metrics.items()}
    statuses = ["spill_disabled" if row["exit"] else "ok" for row in samples[:2]]
    deltas = {}
    if statuses == ["ok", "ok"]:
        for key in METRICS:
            if medians["before"][key] is not None:
                deltas[key] = medians["after"][key] - medians["before"][key]
    regressions = [k for k, v in deltas.items() if v > 0]
    if statuses == ["ok", "spill_disabled"]:
        regressions.append("exit")
    return dict(outcomes=dict(zip(SIDES, statuses)), medians=medians, after_minus_before=deltas,
                regressions=regressions)


def validate(report):
    keys = {"schema", "date", "system", "architecture", "cpus", "repeats", "full", "builds", "cases"}
    require(isinstance(report, dict) and set(report) == keys | {"digest"}
            and report["schema"] == "paired-builds-1" and report["system"] == "Linux"
            and date.fromisoformat(report["date"]).isoformat() == report["date"]
            and re.fullmatch("[a-zA-Z0-9_-]+", report["architecture"]), "invalid comparison header")
    cpus, repeats = report["cpus"], report["repeats"]
    require(isinstance(cpus, list) and cpus and all(number(cpu, 0, 1 << 20) for cpu in cpus)
            and sorted(set(cpus)) == cpus and type(report["full"]) is bool
            and type(repeats) is int and repeats in REPEATS, "invalid measurement settings")
    require(set(report["builds"]) == set(SIDES), "expected both identities")
    for build in report["builds"].values():
        require(set(build) == {"version", "sha256", "revision"}
                and re.fullmatch(r"rjaq [0-9]+\.[0-9]+\.[0-9]+", build["version"])
                and digest(build["sha256"]) and revision_id(build["revision"]), "invalid build identity")
    seen = {}
    for case, row in zip(cases(report["full"]), report["cases"], strict=True):
        same(row["case"], asdict(case), "missing, duplicated or changed workload")
        expected = summary(case, row["samples"], repeats, seen)
        same(row, dict(case=asdict(case), samples=row["samples"], summary=expected), case.name)
    require(report["digest"] == checksum({key: report[key] for key in keys}), "changed comparison data")


def program_stamp(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def run(args, work):
    programs, stamps, builds = {}, {}, {}
    for side in SIDES:
        try:
            program = getattr(args, side).resolve(strict=True)
            require(program.is_file(), f"{side} expected a regular file for the initial digest")
            stamps[side] = program_stamp(program)
        except (OSError, RuntimeError):  # Path.resolve reports symlink loops differently before Python 3.13.
            raise ValueError(f"{side} program unavailable for the initial digest") from None
        programs[side] = program
        revision, sha = getattr(args, side + "_revision"), getattr(args, side + "_sha256")
        require(revision_id(revision), "full revision required")
        builds[side] = dict(revision=revision, sha256=sha)

    def check(phase):
        for side, path in programs.items():
            try:
                require(program_stamp(path) == stamps[side], f"{side} program changed during {phase}")
            except OSError:
                raise ValueError(f"{side} program unavailable during {phase}") from None

    @contextmanager
    def unchanged(side, phase):
        # Check both sides against the original stamps, outside the timer in measure().
        check(phase)
        try:
            yield
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(f"{side} {phase} failed ({type(exc).__name__})") from None
        finally:
            check(phase)

    def verify_digests(phase):
        for side, path in programs.items():
            sha = builds[side]["sha256"]
            with unchanged(side, phase):
                require(digest(sha) and file_sha(path) == sha, f"{side} digest mismatch during {phase}")

    # Check both independent pins before even invoking --version.
    verify_digests("initial digest")
    for side, program in programs.items():
        with unchanged(side, "version probe"):
            builds[side]["version"] = version(program, work)
    report = dict(schema="paired-builds-1", date=datetime.now(timezone.utc).date().isoformat(), full=args.full,
                  system=platform.system(), architecture=platform.machine(), cpus=sorted(os.sched_getaffinity(0)),
                  builds=builds, repeats=args.repeats, cases=[])
    seen = {}
    for case in cases(args.full, work):
        samples = []
        for turn in range(args.repeats + 1):
            for side in (SIDES[::-1] if turn % 2 else SIDES):
                disabled = "--no-spill" in case.args and seen[case.source["key"], side]
                with unchanged(side, "warm-up" if turn == 0 else "measurement"):
                    sample = measure(programs[side], work, case, disabled)
                samples.append(dict(turn=turn, side=side, **sample))
        report["cases"].append(dict(case=asdict(case), samples=samples,
                                    summary=summary(case, samples, args.repeats, seen)))
        require(file_sha(work / case.source["key"]) == case.source["sha256"], "fixture changed")
    verify_digests("final digest")
    return dict(report, digest=checksum(report))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    run_cmd = commands.add_parser("run")
    read_cmd = commands.add_parser("read")
    read_cmd.add_argument("report", type=Path)
    for side in SIDES:
        run_cmd.add_argument("--" + side, type=Path, required=True)
        for cmd in (run_cmd, read_cmd):
            cmd.add_argument(f"--{side}-revision", required=cmd is run_cmd, help="full source commit")
            cmd.add_argument(f"--{side}-sha256", required=cmd is run_cmd, help="expected executable SHA-256")
    run_cmd.add_argument("--full", action="store_true")
    run_cmd.add_argument("--repeats", type=int, choices=REPEATS, default=5)
    run_cmd.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "run":
            require(not os.path.lexists(args.output), "choose a fresh report path")
            with tempfile.TemporaryDirectory() as directory:
                report = run(args, Path(directory))
            validate(report)
            # Do not truncate an existing file or publish a partial result.
            with tempfile.NamedTemporaryFile(dir=args.output.parent) as f:
                f.write((json.dumps(report, allow_nan=False, indent=2) + "\n").encode())
                f.flush()
                os.link(f.name, args.output)
        else:
            report = read_json(args.report.read_bytes())
            validate(report)
            for side in SIDES:
                for key in ("revision", "sha256"):
                    pin = getattr(args, side + "_" + key)
                    if pin is not None:
                        require(report["builds"][side][key] == pin, f"{side} {key} mismatch")
        for row in report["cases"]:
            print(row["case"]["name"], json.dumps(row["summary"], separators=(",", ":")))
    except (ValueError, OSError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    def interrupted(signum, frame):
        raise InterruptedError("paired comparison interrupted")

    signal.signal(signal.SIGTERM, interrupted)
    main()
