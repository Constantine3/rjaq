"""Compare a deterministic 300 MB JSONL export with official jq, one query per process."""
import argparse
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile


ROWS = 300_000
RSS_KIB = 32 * 1024
QUERIES = (
    ("request-id", "-c", ".request_id"),
    ("nested-tokens", "-c", ".usage.total_tokens"),
    ("optional-cache", "-c", ".usage.cached_input_tokens // 0"),
    ("failed-requests", "-c", "select(.status >= 500) | .request_id"),
    ("tool-failures", "-c", 'select(.event=="tool" and .ok==false) | {request_id,tool,duration_ms}'),
    ("failure-lines", "-c", 'select(.level=="error") | {line:input_line_number,request_id}'),
    ("slow-calls", "-r", "select(.duration_ms>=1900) | [.request_id,.tool,.duration_ms] | @tsv"),
    ("first-failure", "-nc", 'first(inputs | select(.level=="error")) | {request_id,service}'),
    ("last-retry", "-nc", "last(inputs | select(.attempt>1)) | .request_id"),
    ("service-counts", "-nc", "reduce inputs as $r ({}; .[$r.service] += 1)"),
    ("output-usage", "-nc", "reduce inputs as $r (0; . + ($r.usage.output_tokens // 0))"),
    ("total-usage", "-sc", "map(.usage.total_tokens) | add"),
    ("tool-count", "-sc", 'map(select(.event=="tool")) | length'),
    ("status-groups", "-sc", "group_by(.status) | map({status:.[0].status,n:length})"),
    ("slowest-per-tool", "-sc", "group_by(.tool) | map(max_by(.duration_ms) | {tool,request_id,duration_ms})"),
    ("errors-per-tool", "-sc", 'map(select(.level=="error")) | group_by(.tool) | map({tool:.[0].tool,n:length})'),
    ("slowest", "-sc", "max_by(.duration_ms) | {request_id,duration_ms}"),
    ("run-bounds", "-sc", "[.[0].request_id,.[-1].request_id]"),
    ("duration-p95", "-sc", "map(.duration_ms) | sort | .[(length * 0.95 | floor)]"),
    ("search-p95", "-sc", 'map(select(.service=="search") | .duration_ms) | sort | .[(length * 0.95 | floor)]'),
)
HIGH = ("runs", "-sc", "group_by(.run_id) | map({run_id:.[0].run_id,n:length}) | .[]")


def write_export(dest, rows):
    """Four different wire sizes per block, exactly 4,000 bytes including LFs."""
    if rows < 4 or rows % 4:
        raise ValueError("expected a positive multiple of four rows")
    with dest.open("wb") as out:
        for i in range(rows):
            width = (512, 640, 800, 2048)[i % 4]
            event = ("tool", "turn", "model", "tool", "request")[i % 5]
            status = (504 if i % 47 == 0 else 503 if i % 23 == 0 else 429 if i % 13 == 0 else 200)
            usage = dict(input_tokens=120 + i % 433, output_tokens=10 + i % 67)
            usage["total_tokens"] = usage["input_tokens"] + usage["output_tokens"]
            if i % 3:
                usage["cached_input_tokens"] = i % 101
            row = dict(request_id=f"req-{i:06d}", run_id=f"run-{i % (rows // 4):06d}",
                       event=event, service=("search", "gateway", "catalog")[i % 3],
                       tool=("read", "lookup", "list", "summary", "extract", "query", "check")[i % 7],
                       attempt=2 if i % 31 == 0 else 1, duration_ms=i * 7919 % 2003, status=status,
                       level="error" if status >= 500 else "info", ok=status < 400, usage=usage)
            head = json.dumps(row, separators=(",", ":")).encode()[:-1] + b',"message":"'
            text = ('Synthetic trace ' + str(i) + ' with \\"quoted\\" labels and Unicode 雪. ').encode()
            room = width - len(head) - 3
            if room < len(text):
                raise ValueError("record exceeds target width")
            out.write(head + text + b"x" * (room - len(text)) + b'"}\n')
    if dest.stat().st_size != rows * 1000:
        raise ValueError("unexpected fixture length")


def check_budget(stats, rows, budget, output):
    counters = ("limit_bytes", "peak_bytes", "input_rows", "group_count",
                "output_rows", "output_bytes", "spill_bytes")
    if any(type(stats.get(key)) is not int or stats[key] < 0 for key in counters):
        raise ValueError(f"invalid group counters: {stats}")
    valid = (stats["limit_bytes"] == budget and 0 < stats["peak_bytes"] <= budget
             and stats["input_rows"] == rows and stats["group_count"] == rows // 4
             and stats["output_rows"] == output["lines"] == rows // 4
             and stats["output_bytes"] == output["bytes"] and stats.get("materialized") is False)
    if not valid or (rows == ROWS and stats["spill_bytes"] <= 0):
        raise ValueError(f"unexpected group accounting: {stats}")


def run(binary, jq, folder, rows, budget):
    from measure_logs import environment, file_sha, measure, record

    source = folder / "logs.jsonl"
    write_export(source, rows)
    digest = file_sha(source)
    record(kind="export", rows=rows, size=source.stat().st_size, sha256=digest)
    failures = []
    for name, flags, query in (*QUERIES, HIGH):
        grouping = name == HIGH[0]
        argv = [flags, query]
        extra = ["--max-group-bytes", str(budget), "--group-stats"] if grouping else []
        plan = json.loads(subprocess.check_output([binary, "--explain", *extra, *argv], cwd=folder,
                                                   env=environment(folder), stdin=subprocess.DEVNULL))
        control = measure(jq, argv, source, folder)
        header = dict(kind="query", name=name, argv=argv, extra=extra, plan=plan["plan"], oracle=control)
        try:
            sample = measure(binary, [*extra, *argv], source, folder, group_stats=grouping)
            faults = []
            if sample["peak_kib"] <= 0:
                faults.append("missing_rss")
            if sample["output"] != control["output"]:
                faults.append("output")
            if grouping:
                check_budget(sample["group"], rows, budget, sample["output"])
            elif sample["peak_kib"] > RSS_KIB:
                faults.append("peak_rss")
            record(**header, observed=sample, failures=faults)
            if faults:
                failures.append(name)
        except (ValueError, TimeoutError) as exc:
            record(**header, failures=[str(exc)])
            failures.append(name)
    if file_sha(source) != digest:
        raise ValueError("input changed during measurement")
    return failures


def main():
    from measure_logs import file_sha, oracle, record

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--jq", type=Path, required=True)
    parser.add_argument("--rows", type=int, default=ROWS, help="multiples of four, default 300000")
    parser.add_argument("--budget", type=int, default=2**21)
    args = parser.parse_args()
    if not re.fullmatch("[0-9a-f]{40}", args.revision):
        parser.error("supply the full candidate commit ID")
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    binary = args.candidate.resolve(strict=True)
    sha = file_sha(binary)
    jq = oracle(args.jq)
    record(kind="run", utc=datetime.now(UTC).isoformat(), platform=platform.platform(), cpu=cpu,
           revision=args.revision, candidate=sha, jq=file_sha(jq), budget=args.budget,
           rss_kib=RSS_KIB, acceptance_size=args.rows == ROWS)
    with tempfile.TemporaryDirectory() as tmp:
        failed = run(binary, jq, Path(tmp), args.rows, args.budget)
    if sha != file_sha(binary) or oracle(jq) != jq:
        raise ValueError("executable changed during run")
    record(kind="summary", queries=len(QUERIES), high_cardinality=HIGH[0], failures=failed)
    raise SystemExit(int(bool(failed)))


if __name__ == "__main__":
    main()
