"""Measure synthetic agent workloads with GNU time on Linux. Set TMPDIR for fixtures."""

import argparse
import json
from pathlib import Path
import random
import statistics
import subprocess
import tempfile
import time


def fixtures(root):
    context = root / "context.json"
    with context.open("w", encoding="utf-8") as out:
        out.write('{"messages":[')
        for i in range(8192):
            if i:
                out.write(",")
            json.dump({"role": "assistant" if i % 2 else "user",
                       "content": f"msg {i} ".ljust(8192, "t")}, out, separators=(",", ":"))
        out.write('],"usage":{"total_tokens":4152}}\n')

    prompt = root / "prompt.json"
    with prompt.open("wb") as out:
        out.write(b'{"prompt":"')
        block = b"sample message. " * 65536
        for _ in range(64):
            out.write(block)
        out.write(b'","usage":{"total_tokens":4152}}\n')

    trace = root / "trace.jsonl"
    failed = []
    with trace.open("w", encoding="utf-8") as out:
        for i in range(100000):
            status = "error" if i % 100 == 0 else "ok"
            if status == "error":
                failed.append(f"{i}\n")
            row = {"run_id": i // 20, "call_id": i, "tool": "search", "status": status,
                   "result": "synthetic trace " * 16}
            out.write(json.dumps(row, separators=(",", ":")) + "\n")

    broken = root / "recovery.jsonl"
    with broken.open("wb") as out:
        for _ in range(100):
            out.write(b'{"tool":"search","tokens":3}\n' * 99)
            out.write(b'{"tool":"search","tokens":bad}\n')

    usage = ".usage.total_tokens"
    stream = 'select(length == 2 and .[0] == ["usage","total_tokens"]) | .[1]'
    return [
        ("context", context, [usage], b"4152\n"),
        ("last role", context, [".messages[8191].role"], b'"assistant"\n'),
        ("events", context, ["--stream", stream], b"4152\n"),
        ("prompt", prompt, [usage], b"4152\n"),
        ("count", context, [".messages | length"], b"8192\n"),
        ("trace", trace, ['select(.status == "error") | .call_id'], "".join(failed).encode()),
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
    p.add_argument("--rjaq", default="bazel-bin/rjaq")
    p.add_argument("--before", help="Previous rjaq binary without streaming flags")
    p.add_argument("--jq", default="jq")
    p.add_argument("--jq-master")
    p.add_argument("--jaq", default="jaq")
    p.add_argument("--repeat", type=int, default=5)
    args = p.parse_args()
    if args.repeat < 1:
        p.error("--repeat must be positive")
    programs = {"rjaq": args.rjaq, "before": args.before, "jq": args.jq,
                "jq-master": args.jq_master, "jaq": args.jaq}
    rng = random.Random(20261220)
    with tempfile.TemporaryDirectory(prefix="rjaq-ai-") as temp:
        root = Path(temp)
        for case, source, flags, expected in fixtures(root):
            order = [k for k, v in programs.items() if v and
                     (not flags[0].startswith("--stream") or k not in ("before", "jaq"))]
            results = {k: [] for k in order}
            for iteration in range(args.repeat + 1):
                rng.shuffle(order)
                for name in order:
                    sample = measure(programs[name], source, flags, expected, root / "rss")
                    if iteration:
                        results[name].append(sample)
            for name, samples in results.items():
                ms, mib = map(statistics.median, zip(*samples))
                print(json.dumps(dict(case=case, bytes=source.stat().st_size, program=name,
                                      ms=round(ms, 3), peak_MiB=round(mib, 3), samples=samples)),
                      flush=True)


if __name__ == "__main__":
    main()
