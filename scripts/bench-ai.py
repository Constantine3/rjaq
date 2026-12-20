"""Measure synthetic agent workloads with GNU time on Linux. Set TMPDIR for fixtures."""

import argparse
import json
from pathlib import Path
import random
import statistics
import subprocess
import tempfile
import time


def compact(value):
    return (json.dumps(value, separators=(",", ":")) + "\n").encode()


def fixtures(root):
    context = root / "context.json"
    tokens = assistant = 0
    with context.open("w", encoding="utf-8") as out:
        out.write('{"messages":[')
        for i in range(8192):
            if i:
                out.write(",")
            measured = 40 + i % 193
            tokens += measured
            if i % 2:
                assistant += measured
            json.dump({"tokens": measured, "role": "assistant" if i % 2 else "user",
                       "content": f"msg {i} ".ljust(8192, "t")}, out, separators=(",", ":"))
        out.write('],"usage":{"total_tokens":' + str(tokens) + '}}\n')

    prompt = root / "prompt.json"
    with prompt.open("wb") as out:
        out.write(b'{"prompt":"')
        block = b"sample message. " * 65536
        for _ in range(64):
            out.write(block)
        out.write(b'","usage":{"total_tokens":4152}}\n')

    trace = root / "trace.jsonl"
    failed = []
    slow = []
    duration = 0
    groups = {"error": 0, "ok": 0}
    runs = []
    with trace.open("w", encoding="utf-8") as out:
        for i in range(100000):
            status = "error" if i % 100 == 0 else "ok"
            if status == "error":
                failed.append(f"{i}\n")
                if i % 601 > 300:
                    slow.append(f'{{"run_id":{i // 20},"call_id":{i}}}\n')
            duration += i % 601
            groups[status] += 1
            if i % 20 == 0:
                runs.append({"run": i // 20, "calls": 0, "errors": 0, "ms": 0})
            runs[-1]["calls"] += 1
            runs[-1]["errors"] += int(status == "error")
            runs[-1]["ms"] += i % 601
            row = {"duration_ms": i % 601, "run_id": i // 20, "call_id": i, "tool": "search", "status": status,
                   "result": "synthetic trace " * 16}
            out.write(json.dumps(row, separators=(",", ":")) + "\n")

    snapshots = root / "snapshots.jsonl"
    with snapshots.open("wb") as out:
        # Interleave 128 runs, with two identical snapshots per attempt.
        for call in range(64):
            for attempt in (2, 1):
                for run in range(128):
                    row = {"run_id": run, "call_id": call, "attempt": attempt, "event": "tool",
                           "status": "error" if attempt == 1 else "ok", "result": "x" * 512}
                    out.write(compact(row) * 2)
    summary = Path(__file__).resolve().parents[1] / "examples/ai/trace-summary.jq"
    snapshot_query = summary.read_text(encoding="utf-8").strip()
    expected = [{"run_id": i, "events": 256, "calls": 64, "attempts": 128,
                 "retries": 64, "errors": 128} for i in range(128)]

    broken = root / "recovery.jsonl"
    with broken.open("wb") as out:
        for _ in range(100):
            out.write(b'{"tool":"search","tokens":3}\n' * 99)
            out.write(b'{"tool":"search","tokens":bad}\n')

    usage = ".usage.total_tokens"
    stream = 'select(length == 2 and .[0] == ["usage","total_tokens"]) | .[1]'
    total = f"{tokens}\n".encode()
    return [
        ("trace errors", trace, ["-s", 'map(select(.status == "error")) | length'], compact(len(failed))),
        ("assistant tokens", context, ['.messages | map(select(.role == "assistant") | .tokens) | add'],
         compact(assistant)),
        ("context fields", context, ['{count:(.messages|length),total:.usage.total_tokens}'],
         compact({"count": 8192, "total": tokens})),
        ("context summary", context,
         ['{count:(.messages|length),last:.messages[8191].role,total:.usage.total_tokens,'
          'assistant:(.messages|map(select(.role == "assistant")|.tokens)|add)}'],
         compact({"count": 8192, "last": "assistant", "total": tokens, "assistant": assistant})),
        ("status groups", trace, ["-s", "group_by(.status) | map({status:.[0].status,n:length})"],
         compact([{"status": s, "n": n} for s, n in groups.items()])),
        ("run groups", trace,
         ["-s", 'group_by(.run_id) | map({run:.[0].run_id,calls:length,'
          'errors:(map(select(.status == "error"))|length),ms:(map(.duration_ms)|add)})'],
         compact(runs)),
        ("retry groups", snapshots, ["-s", snapshot_query], compact(expected)),
        ("context", context, [usage], total),
        ("last role", context, [".messages[8191].role"], b'"assistant"\n'),
        ("events", context, ["--stream", stream], total),
        ("prompt", prompt, [usage], b"4152\n"),
        ("prompt events", prompt, ["--stream", stream], b"4152\n"),
        ("prompt length", prompt, [".prompt | length"], b"67108864\n"),
        ("count", context, [".messages | length"], b"8192\n"),
        ("token sum", context, [".messages | map(.tokens) | add"], total),
        ("sum builtin", context, ["sum(.messages[].tokens)"], total),
        ("reduce", context, ["reduce .messages[] as $m (0; . + $m.tokens)"], total),
        ("trace count", trace, ["-s", "length"], b"100000\n"),
        ("trace reduce", trace, ["-s", "reduce .[] as $e (0; . + $e.duration_ms)"],
         f"{duration}\n".encode()),
        ("trace", trace, ['select(.status == "error") | .call_id'], "".join(failed).encode()),
        ("trace detail", trace, ["--arg", "s", "error",
         "select(.status == $s and .duration_ms > 300) | {run_id,call_id}"], "".join(slow).encode()),
        ("recovery", broken, ["--stream-errors", 'select(.[0] | type == "string") | .[1]'],
         b'["tokens"]\n' * 100),
    ]


def measure(program, source, args, expected, rss):
    with source.open("rb") as data:
        start = time.perf_counter_ns()
        proc = subprocess.run(["/usr/bin/time", "-o", rss, "-f", "%M", program, "-c", *args],
                              stdin=data, capture_output=True, timeout=120)
        ms = (time.perf_counter_ns() - start) / 1e6
    if proc.returncode or proc.stderr or proc.stdout != expected:
        raise RuntimeError((program, args, proc.returncode, proc.stderr[:200], proc.stdout[:100]))
    return ms, int(rss.read_text()) / 1024


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rjaq", default="rjaq")
    p.add_argument("--before", help="Previous rjaq binary for a paired comparison")
    p.add_argument("--check-regressions", action="store_true",
                   help="Check median trace time and event RSS on a controlled Linux host")
    p.add_argument("--check-summaries", action="store_true",
                   help="Check the time and peak RSS of all seven streaming summaries")
    p.add_argument("--jq", default="jq")
    p.add_argument("--jaq", default="jaq")
    p.add_argument("--repeat", type=int, default=5)
    args = p.parse_args()
    if args.repeat < 1:
        p.error("--repeat must be positive")
    if (args.check_regressions or args.check_summaries) and (not args.before or args.repeat < 3):
        p.error("performance checks need --before and at least 3 measured runs")
    programs = {"rjaq": args.rjaq, "before": args.before, "jq": args.jq,
                "jaq": args.jaq}
    versions = {k: subprocess.check_output([v, "--version"], text=True).strip()
                for k, v in programs.items() if v}
    rng = random.Random(20261220)
    medians = {}
    with tempfile.TemporaryDirectory(prefix="rjaq-ai-") as temp:
        root = Path(temp)
        for case, source, flags, expected in fixtures(root):
            order = [k for k in versions if not (k == "jaq" and flags[0].startswith("--stream"))
                     and (case != "sum builtin" or k == "rjaq" or
                          (k == "before" and versions[k] != "rjaq 0.1.0"))]
            results = {k: [] for k in order}
            for iteration in range(args.repeat + 1):
                rng.shuffle(order)
                for name in order:
                    sample = measure(programs[name], source, flags, expected, root / "rss")
                    if iteration:
                        results[name].append(sample)
            for name, samples in results.items():
                ms, mib = map(statistics.median, zip(*samples))
                medians[case, name] = {"ms": ms, "peak_MiB": mib}
                print(json.dumps(dict(case=case, bytes=source.stat().st_size, program=name,
                                      version=versions[name], args=flags, ms=round(ms, 3), peak_MiB=round(mib, 3), samples=samples)),
                      flush=True)
    check_results(medians, args.check_regressions, args.check_summaries)


def check_results(medians, traces, summaries):
    checks = []
    if traces:
        checks.extend([("trace", "ms", "before"),
                       ("trace detail", "ms", "before"),
                       ("events", "peak_MiB", "before"),
                       ("events", "peak_MiB", "jq")])
    if summaries:
        for case in ("trace errors", "assistant tokens", "context fields", "context summary",
                     "status groups", "run groups", "retry groups"):
            checks.extend([(case, "ms", "before"), (case, "peak_MiB", "before")])
    failures = []
    for case, metric, baseline in checks:
        new = medians[case, "rjaq"][metric]
        old = medians[case, baseline][metric]
        if new >= old:
            failures.append(f"{case} {metric}: rjaq {new:.3f} >= {baseline} {old:.3f}")
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
