"""Measure one-core and default fixed-field reads against pinned local binaries."""
import argparse
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import platform
import re
import tempfile

from measure_logs import file_sha, measure, oracle, record
from stable_evidence import check_programs, peer_digest
from stable_trials import prefix

FIELD = ".usage.total_tokens"
TOOLS = ("jq", "jaq", "gojq", "qj", "sjq", "duckdb")


def inputs(work, rows=300_000):
    def create(name, content):
        source = work / (name + ".jsonl")
        source.write_bytes(content)
        return source

    row = b'{"id":1,"usage":{"total_tokens":9,"n":1},"c":{"d":{"e":9}},"z":3}\n'
    short = create("short", row * rows)
    yield "short", short, FIELD
    yield "whole", short, ". as $r | $r" + FIELD
    yield "default", short, FIELD + " // 0"
    yield "escaped", create("escaped", row.replace(b"total_t", br"total_\u0074") * rows), FIELD
    yield "sparse", create("sparse", (row + b'{"usage":{}}\n{}\n' * 4) * (rows // 9)), FIELD
    duplicate = br'{"usage":{"total_tokens":1,"total_\u0074okens":2},"tail":[1]}' + b"\n"
    yield "duplicate", create("duplicate", duplicate * rows), FIELD
    for mib in [8, 64]:
        name = f"skip{mib}"
        source = create(name, b'{"message":"' + b"x" * (mib << 20) + b'",' + row[1:])
        yield name, source, FIELD
    yield "selected", create("selected", row.replace(b":9,", b':"' + b"x" * (8 << 20) + b'",')), FIELD


def duckdb(name, single):
    # Same file-backed stdin and output framing. Let the SQL reader use
    # a wider column only when the fixture contains a string.
    typ = "VARCHAR" if name == "selected" else "BIGINT"
    limit = ", maximum_object_size=70000000" if name in ("skip64", "skip8", "selected") else ""
    column = "usage.total_tokens"
    expr = f"coalesce({column},0)" if name == "default" else column
    sql = ("SET threads=1; " if single else "") + (
        f"SELECT to_json({expr}) FROM read_ndjson('/dev/stdin', "
        f"columns={{usage:'STRUCT(total_tokens {typ})'}}{limit})")
    return ["-batch", "-noheader", "-list", "-nullvalue", "null", ":memory:", "-c", sql]


def run(args, work):
    inventory = json.loads(args.inventory.read_bytes())
    tools, review = inventory["tools"], inventory["review"]
    paths = {k: {n: Path(p).resolve(strict=True) for n, p in files.items()}
             for k, files in json.loads(args.paths.read_bytes()).items()}
    if set(tools) != set(TOOLS) or peer_digest(tools) != review["peer_digest"]:
        raise ValueError("unexpected peer set or review digest")
    check_programs(tools, paths)
    jq = oracle(paths["jq"]["program"])
    commands = {k: prefix(k, tools[k], paths[k], work) for k in TOOLS}
    builds = {}
    for side, (program, revision) in (("before", args.before), ("after", args.after)):
        path = Path(program).resolve(strict=True)
        if not re.fullmatch("[0-9a-f]{40}", revision):
            raise ValueError("use full revision IDs")
        commands[side] = [path]
        builds[side] = dict(revision=revision, sha256=file_sha(path))
    cpus = os.sched_getaffinity(0)
    selected = list(inputs(work, 90 if args.smoke else 300_000))
    record(kind="fields", utc=datetime.now(UTC).isoformat(), platform=platform.platform(),
           inventory=file_sha(args.inventory), cpus=sorted(cpus), trials=args.trials,
           smoke=args.smoke, builds=builds)
    try:
        for single in (True, False):
            os.sched_setaffinity(0, {min(cpus)} if single else cpus)
            for name, source, query in selected:
                argv = ["-c", query]
                sql = duckdb(name, single)
                expected = measure(jq, argv, source, work)["output"]
                case = dict(name=name, cores="one" if single else "default")
                record(kind="query", **case, argv=argv, sql=sql, bytes=source.stat().st_size,
                       source=file_sha(source), expected=expected)
                # Warm up once. Retain incompatible samples but do not time
                # those commands again or include them in speed comparisons.
                order = ["before", "after", *TOOLS]
                for trial in range(args.trials + 1):
                    for tool in (order.copy() if trial % 2 else order[::-1]):
                        exe, *rest = commands[tool]
                        command = [*rest, *(sql if tool == "duckdb" else argv)]
                        try:
                            row = measure(exe, command, source, work, observe=True)
                            if row["exit"] or "diagnostic" in row:
                                status = "failed"
                            else:
                                status = "matched" if row["output"] == expected else "mismatch"
                        except TimeoutError:
                            row, status = {}, "timeout"
                        record(kind="sample", **case, trial=trial, tool=tool, status=status, **row)
                        if status != "matched":
                            if tool in builds or tool == "jq":
                                raise ValueError(f"{name}: {tool} {status}")
                            order.remove(tool)
    finally:
        os.sched_setaffinity(0, cpus)
    check_programs(tools, paths)
    for side, build in builds.items():
        if file_sha(commands[side][0]) != build["sha256"]:
            raise ValueError("rjaq changed during sampling")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--paths", type=Path, required=True)
    for side in ["before", "after"]:
        parser.add_argument("--" + side, nargs=2, metavar=("PROGRAM", "REVISION"), required=True)
    parser.add_argument("--trials", type=int, default=5, choices=[1, 3, 5, 7, 9])
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(args, Path(tmp))


if __name__ == "__main__":
    main()
