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
from typing import NamedTuple, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from discovery import unique
from group_scale import write_trace
from stream_scale import write_counters
from upgrade_events import invalid_constant


class Case(NamedTuple):
    source: Path
    args: list
    expected: bytes
    labels: Optional[dict] = None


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


def group_stats(root):
    """Measure the reporting cost on identical in-memory and spilling inputs."""
    source = root / "groups.jsonl"
    source.write_bytes(b"".join(f"{i}\n".encode() for i in range(128)) * 512)
    expected = compact([512] * 128)
    cases = {}
    for route, limit in [("memory", 16777216), ("spill", 65536)]:
        for state, options in [("off", []), ("on", ["--group-stats"])]:
            args = ["-cs", "--max-group-bytes", str(limit), *options, "group_by(.) | map(length)"]
            cases[f"{route}.{state}"] = Case(source, args, expected,
                                             {"stats": bool(options), "spill": route == "spill"})
    return cases


def check_stats(data, case, legacy):
    try:
        event = json.loads(data, object_pairs_hook=unique, parse_constant=invalid_constant)
    except RecursionError as error:
        raise ValueError("invalid grouping statistics") from error
    if (not isinstance(event, dict) or type(event.get("limit_bytes")) is not int
            or event["limit_bytes"] != int(case.args[2])):
        raise ValueError("wrong grouping limit")
    spilled = event.get("spill_bytes")
    if type(spilled) is not int or spilled < 0 or (spilled > 0) != case.labels["spill"]:
        raise ValueError("wrong spill behavior")
    if type(event.get("output_bytes")) is not int or event["output_bytes"] != len(case.expected):
        raise ValueError("wrong output byte count")
    for field in ("peak_bytes", "merge_write_bytes", "encoded_rows", "payload_buffers", "peak_group_rows",
                  "merge_passes", "peak_merge_bytes", "peak_accumulator_bytes", "peak_pipeline_bytes",
                  "peak_output_bytes"):
        if field in event and (type(event[field]) is not int or event[field] < 0):
            raise ValueError(f"invalid grouping counter {field}")
    if event.get("merge_write_bytes", 0) > spilled:
        raise ValueError("merge_write_bytes exceeds spill_bytes")
    if event.get("peak_bytes", 0) > event["limit_bytes"]:
        raise ValueError("peak_bytes exceeds limit_bytes")
    if "merge_passes" in event and (event["merge_passes"] > 0) != case.labels["spill"]:
        raise ValueError("wrong merge behavior")
    # The 0.16.0 control lacks the per-file fields.
    expected = dict(file="<stdin>", plan="aggregate", input_rows=65536, group_count=128, output_rows=1)
    if not legacy or event.keys() & expected.keys():
        if any(type(event.get(k)) is not type(v) or event[k] != v for k, v in expected.items()):
            raise ValueError("wrong per-file grouping counters")


def winners(root, sizes=(10_000, 100_000, 400_000)):
    """Integer winners, temporary or final exceptions, and a fully mixed table."""
    cases = {}
    query = "group_by(.k) | map(max_by(.seq) | .n) | add"
    for groups in sizes:
        def row(k, rank, value):
            return b'{"k":%d,"seq":%d,"n":%s}\n' % (k, rank, value)

        for name, value, last, answer in [
            ("integer", b"0", b"1", groups),
            ("lost", b'"pending"', b"1", groups),
            ("final", b"1", b"1.5", groups + 0.5),
            ("early", b'"pending"', b"1", groups),
            ("dense", b"1.5", None, groups * 1.5),
        ]:
            path = root / f"{groups}-{name}.jsonl"
            with path.open("wb") as data:
                for k in range(groups):
                    data.write(row(k, 1, value if name == "dense" else b"1"))
                    if k == 0 and name == "early":
                        data.write(row(0, 2, value))
                if last is not None:
                    if name != "early":
                        data.write(row(0, 2, value))
                    data.write(row(0, 3, last))
            cases[f"groups{groups}.{name}"] = Case(path, ["-cs", query], compact(answer))
    return cases


def input_fold(root):
    """Isolate row retention from the cost of a single lookup or an explicit conditional."""
    cases = {}
    for rows in (8192, 65536):
        path = root / f"{rows}.jsonl"
        write_counters(path, rows)
        for name, term in [
            ("field", "$r.n"),
            ("default", "($r.n // 0)"),
            ("conditional", "(if $r.n then $r.n else 0 end)"),
        ]:
            query = f"reduce inputs as $r (0; . + {term})"
            cases[f"rows{rows}.{name}"] = Case(path, ["-nc", query], compact(rows))
    return cases


def path_document():
    return {"usage": {"prompt": "x" * (1 << 25), "total": 314}, "tail": {"num": 42}}


def defaults(root):
    """Keep the same answer with an unrelated string at the root or beside the selected field."""
    cases = {}

    def add(name, document, field):
        path = root / f"{name}.json"
        path.write_bytes(compact(document))
        for variant, suffix in [("direct", ""), ("zero", " // 0"), ("empty", " // empty")]:
            cases[f"{name}.{variant}"] = Case(path, ["-c", field + suffix], compact(314))
        return path

    for mib in (8, 64):
        add(f"prompt{mib}", {"prompt": "x" * (mib << 20), "usage": {"total_tokens": 314}},
            ".usage.total_tokens")
    nested = add("nested32", path_document(), ".usage.total")
    cases["nested32.piped"] = Case(nested, ["-c", ".usage.total | (. // 0)"], compact(314))
    return cases


def selection(root):
    cases = {}
    for mib in (1, 8, 32):
        path = root / f"usage{mib}.json"
        path.write_bytes(compact({"ok": True, "usage": {"blob": "x" * (mib << 20), "total": 314}}))
        for name, query, expected in [
            ("match", "select(.ok) | .usage.total", b"314\n"),
            ("reject", "select(.ok == false) | .usage.total", b""),
            ("predicate", "select(.usage.total == 314) | .ok", b"true\n"),
            ("path", ".usage.total", b"314\n"),
            ("object", "{total:.usage.total,ok:.ok}", b'{"total":314,"ok":true}\n'),
            ("ordinary", "def orig: .; orig | (select(.ok) | .usage.total)", b"314\n"),
        ]:
            cases[f"usage{mib}.{name}"] = Case(path, ["-c", query], expected)
    return cases


def equivalent(root):
    path, fold, trace = root / "path.json", root / "fold.json", root / "trace.jsonl"
    document = path_document()
    rows = [{"name": "Y" * 1024, "n": 1}] * 16_384
    groups = 100_000
    path.write_bytes(compact(document))
    fold.write_bytes(compact({"rows": rows}))
    write_trace(trace, groups)

    cases = {}

    def family(name, source, flag, answer, variants):
        # The first expression in each family is the reference for both ratios.
        canonical = f"{name}.{variants[0][0]}"
        for variant, query in variants:
            case_id = f"{name}.{variant}"
            if case_id in cases:
                raise ValueError(f"{case_id} duplicate variant")
            labels = dict(family=name, variant=variant, canonical_id=canonical,
                          control=variant == "ordinary")
            cases[case_id] = Case(source, [flag, query], compact(answer), labels)

    family("path", path, "-c", document["usage"]["total"], [
        ("direct", ".usage.total"),
        ("pipe", ".usage | .total"),
        ("parenthesized", "(.usage).total"),
        ("quoted", '.usage["total"]'),
    ])
    family("fold", fold, "-c", sum(row["n"] for row in rows), [
        ("map", ".rows | map(.n) | add"),
        ("parenthesized", "(.rows | map(.n)) | add"),
        ("identity", ".rows | map(.n) | . | add"),
        ("collect", "[.rows[].n] | add"),
    ])
    family("group", trace, "-cs", groups, [
        ("count", "group_by(.call_id) | length"),
        ("identity", "group_by(.call_id) | . | length"),
        ("tail", "(group_by(.call_id) | length) | ."),
        ("quoted", 'group_by(.["call_id"]) | length'),
        ("key-identity", "group_by(. | .call_id) | length"),
        ("ordinary", "def ordinary: .; ordinary | (group_by(.call_id) | length)"),
    ])
    return cases


def identify(program):
    path = shutil.which(program)
    if not path:
        raise ValueError(f"executable not found: {program}")
    proc = subprocess.run([program, "--version"], stdin=subprocess.DEVNULL, capture_output=True)
    if proc.returncode or proc.stderr or not proc.stdout.strip():
        raise ValueError(f"{program} --version exited {proc.returncode}, stderr={proc.stderr[:200]!r}")
    return dict(version=proc.stdout.decode().strip(), binary_sha256=digest(Path(path).read_bytes()))


def measure(argv, case, root, legacy=False):
    rss, output = root / "rss", root / "stdout"
    cmd = ["/usr/bin/time", "-o", rss, "-f", "%M", *argv]
    with case.source.open("rb") as data, output.open("wb") as out:
        target = subprocess.PIPE if (case.labels or {}).get("capture") == "pipe" else out
        start = time.perf_counter_ns()
        proc = subprocess.run(cmd, stdin=data, stdout=target, stderr=subprocess.PIPE)
        ms = (time.perf_counter_ns() - start) / 1e6
    if proc.returncode or (proc.stderr and not (case.labels or {}).get("stats")):
        raise ValueError(f"exit {proc.returncode}, stderr={proc.stderr[:200]!r}")
    if (case.labels or {}).get("stats"):
        check_stats(proc.stderr.decode("utf-8"), case, legacy)
    actual = proc.stdout if proc.stdout is not None else output.read_bytes()
    if actual != case.expected:
        raise ValueError(f"stdout mismatch, SHA-256 {digest(actual)}, expected {digest(case.expected)}")
    return [ms, int(rss.read_text()) / 1024]


def medians(job, samples, repeat):
    name = f"{job['case']}/{job['program']}"
    if not isinstance(samples, list) or len(samples) != repeat:
        raise ValueError(f"{name} expected {repeat} samples")
    for pair in samples:
        if (not isinstance(pair, list) or len(pair) != 2 or
                not all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in pair)):
            raise ValueError(f"{name} invalid sample {pair!r}")
    return tuple(map(statistics.median, zip(*samples)))


def summarize(jobs, samples, repeat):
    values = {key: medians(job, samples.get(key), repeat) for key, job in jobs.items()}
    rows = {}
    for key, job in jobs.items():
        ms, mib = values[key]
        row = dict(job, samples=samples[key], ms=round(ms, 3), peak_MiB=round(mib, 3))
        if job["suite"] == "equivalent":
            ref = job["canonical_id"], job["program"]
            if ref not in values or min(values[ref]) <= 0:
                raise ValueError(f"{ref[0]}/{ref[1]} missing or nonpositive canonical median")
            base_ms, base_mib = values[ref]
            row.update(time_ratio=round(ms / base_ms, 6), rss_ratio=round(mib / base_mib, 6))
        rows[key] = row
    return rows


def check_report(path, jobs, repeat):
    pending = jobs.copy()
    saved = {}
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
            saved[key] = row
    if pending:
        case, role = next(iter(pending))
        raise ValueError(f"{case}/{role} missing row")
    samples = {key: row.get("samples") for key, row in saved.items()}
    for key, expected in summarize(jobs, samples, repeat).items():
        row = saved[key]
        if row.keys() != expected.keys():
            raise ValueError(f"{key[0]}/{key[1]} missing or unexpected report fields")
        for field, value in expected.items():
            if row[field] != value or (isinstance(value, bool) and row[field] is not value):
                raise ValueError(f"{key[0]}/{key[1]} incorrect {field}")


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
                                    output_sha256=output, **(case.labels or {}))
    return jobs


SUITES = {"general": general, "equivalent": equivalent, "defaults": defaults, "group-stats": group_stats,
          "input-fold": input_fold, "selection": selection, "winners": winners}


def summary(root, widths=(128, 256, 512, 1024, 2048)):
    """Measure result lookup separately from the same output via plain fields."""
    cases = {}
    full, empty = root / "rows.jsonl", root / "empty.jsonl"
    full.write_bytes(compact({"x": [1, 2], "n": 2}) * 256)
    empty.write_bytes(compact({"x": [], "n": None}) * 256)
    for width in widths:
        for name, pat, path, value in [
            ("repeated", "(.x|length)", full, 2),
            ("plain", ".n", full, 2),
            ("distinct", "(.x|map(.k{i})|add)", empty, None),
        ]:
            query = "{" + ",".join(f"f{i}:" + pat.format(i=i) for i in range(width)) + "}"
            want = compact({f"f{i}": value for i in range(width)}) * 256
            cases[f"columns{width}.{name}"] = Case(path, ["-c", query], want)
    return cases


SUITES["summary"] = summary


def run(args, root):
    cases = SUITES[args.suite](root)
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
                legacy = role == "before" and job["version"] == "rjaq 0.16.0"
                pair = measure(job["argv"], cases[name], root, legacy)
            except (ValueError, OSError) as error:
                raise ValueError(f"{name}/{role} {shlex.join(job['argv'])}: {error}") from error
            if iteration:
                samples[key].append(pair)

    if args.check_report:
        check_report(args.check_report, jobs, args.repeat)
        return
    for row in summarize(jobs, samples, args.repeat).values():
        print(json.dumps(row))


def projections(root, widths=(16, 32, 33, 64), count=20_000):
    """Check the complete materialized output, including the captured pipe."""
    source = root / "objects.json"
    rows = [{"x": {"y": i % 97}} for i in range(count)]
    source.write_text(json.dumps(rows) + "\n")
    cases = {}
    for width in widths:
        want = compact([{f"f{j}": row["x"]["y"] for j in range(width)} for row in rows])
        for name, path in [("dot", ".x.y"), ("bracket", '.x["y"]')]:
            query = "map({" + ",".join(f"f{j}:{path}" for j in range(width)) + "})"
            cases[f"columns{width}.{name}"] = Case(source, ["-c", query], want, {"capture": "pipe"})
    return cases


SUITES["projections"] = projections


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=SUITES, required=True)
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
