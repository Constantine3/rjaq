"""Measure synthetic or public agent workloads with GNU time on Linux. Set TMPDIR for fixtures."""

import argparse
from itertools import product
import json
from pathlib import Path
import random
import statistics
import subprocess
import tempfile
import time


def compact(value):
    return (json.dumps(value, separators=(",", ":")) + "\n").encode()


def group_fixtures(root):
    """Two snapshots per call. Change only their order for the numeric control."""
    jobs = []
    rng = random.Random(617)
    for case, count, key in [
        ("ordered IDs", 200_000, ".call_id"),
        ("shuffled IDs", 200_000, ".call_id"),
        ("sparse IDs", 100_000, ".call_id"),
        ("string IDs", 100_000, ".call_id"),
        ("compound IDs", 100_000, "[.run_id,.call_id]"),
    ]:
        source = root / (case + ".jsonl")
        order = list(range(2 * count))
        if case != "ordered IDs":
            rng.shuffle(order)
        with source.open("wb") as out:
            for pos in order:
                call, seq = divmod(pos, 2)
                if case == "compound IDs":
                    fields = f'"run_id":{call // 100},"call_id":{call % 100}'
                elif case == "sparse IDs":
                    fields = f'"call_id":{(call - 50_000) * 1000003}'
                elif case == "string IDs":
                    fields = f'"call_id":"call-{call:06}"'
                else:
                    fields = f'"call_id":{call}'
                tokens = call % 100 + 1 if seq else 0
                out.write(f'{{{fields},"seq":{seq},"tokens":{tokens}}}\n'.encode())
        query = f"group_by({key}) | map(max_by(.seq) | .tokens) | add"
        jobs.append((case, source, ["-s", query], compact(sum(i % 100 + 1 for i in range(count)))))
        if case == "shuffled IDs":
            jobs.append(("distinct IDs", source, ["-s", "group_by(.call_id) | length"], compact(count)))
    return jobs


def budget_fixtures(root):
    """Exercise sibling and chained groups, wide output and a downstream fold."""
    count = 200_000
    source = next(path for case, path, _, _ in group_fixtures(root) if case == "shuffled IDs")
    tokens = [1 + i % 100 for i in range(count)]
    chunks = root / "response.jsonl"
    with chunks.open("wb") as out:
        for i in range(2048):
            out.write(compact(dict(run=1, delta=str(i).ljust(8192, "x"))))
    return [
        ("nested distinct", source, ["-s", "group_by(.seq) | map(unique_by(.call_id) | length)"],
         compact([count, count])),
        ("output objects", source, ["-s", "group_by(.call_id) | map({id:.[0].call_id,tokens:(max_by(.seq)|.tokens)})"],
         compact([dict(id=i, tokens=value) for i, value in enumerate(tokens)])),
        ("nested arrays", source, ["-s", "group_by(.seq) | map(group_by(.call_id) | map(.[0].tokens))"],
         compact([[0] * count, tokens])),
        ("pipeline fold", source, ["-s", "group_by(.call_id) | map({id:.[0].call_id,tokens:(max_by(.seq)|.tokens)})"
                                    " | map(.tokens) | add"], compact(sum(tokens))),
        ("regroup", source, ["-s", "group_by(.call_id) | map(max_by(.seq)|.tokens) | group_by(.) | map(length)"],
         compact([count // 100] * 100)),
        ("response chunks", chunks, ["-s", "group_by(.run) | map(map(.delta) | add)"],
         compact(["".join(str(i).ljust(8192, "x") for i in range(2048))])),
        ("shared budget", source, ["-s", "group_by(.seq) | map({calls:(unique_by(.call_id)|length),"
                                   "sizes:(unique_by(.tokens)|length),tokens:(group_by(.call_id)|map(.[0].tokens))})"],
         compact([dict(calls=count, sizes=1, tokens=[0] * count), dict(calls=count, sizes=100, tokens=tokens)])),
    ]


def trace_fixtures(root, scale=None, *, traces=128, width=1, joins_only=False):
    """Out-of-order snapshots repeat the newest version. Compute answers independently."""
    examples = Path(__file__).resolve().parents[1] / "examples" / "ai"
    payload = "synthetic log ".ljust(1024, "x")
    phases = (3, 1, 3, 2)

    def job(name, path, example, expected):
        query = (examples / (example + ".jq")).read_text(encoding="utf-8").strip()
        return name, path, ["-s", query], compact(expected)

    if scale is not None:
        return summaries(root, scale, job, phases, payload, control=True)

    calls, turns = 16 * width, 4 * width
    timeline = root / f"timeline-{traces}-{width}.jsonl"
    with timeline.open("wb") as out:
        for seq in phases:
            for call in range(calls):
                for run in range(traces):
                    for attempt in (2, 1):
                        failed = attempt == 1 or call % 4 == 0
                        status = ("error" if failed else "ok") if seq == 3 else "started"
                        out.write(compact(dict(run_id=run, event="tool", call_id=call, seq=seq,
                                               attempt=attempt, status=status, result=payload)))
                    if call < turns:
                        out.write(compact(dict(run_id=run, event="usage", span_id=call, seq=seq,
                                               input_tokens=100 + call, output_tokens=7 + call + seq,
                                               content=payload)))
    expected = [dict(run_id=i, input_tokens=sum(100+j for j in range(turns)),
                     output_tokens=sum(10+j for j in range(turns)), calls=calls, attempts=2*calls,
                     retries=calls, failed_attempts=calls+calls//4, failed_calls=calls//4, pending=0)
                for i in range(traces)]
    jobs = [job("latest trace", timeline, "trace-latest", expected)]

    if not joins_only:
        usage, mcp = summaries(root, 1, job, phases, payload)
        jobs.append(usage)
    spans = root / f"spans-{traces}-{width}.jsonl"
    digits = len(str(calls - 1))
    expected = []
    with spans.open("wb") as out:
        for trace in range(traces):
            edges = []
            for span in range(calls):
                child = str(span).zfill(digits)
                parent = "" if span == 0 else ("lost" if span == calls-1 else str(span-1).zfill(digits))
                if span:
                    edges.append(dict(parent=parent, child=child, name="model"))
                for seq in phases:
                    code = 2 if span < 2 and seq == 3 else 1
                    out.write(compact(dict(traceId=trace, spanId=child, parentSpanId=parent,
                                           name="model", status=dict(code=code), seq=seq, attributes=payload * 2)))
            expected.append(dict(trace=trace, spans=calls, roots=1, errors=2, missing_parents=1, edges=edges))
    jobs.append(job("span edges", spans, "otel", expected))

    if not joins_only:
        jobs.append(mcp)
    return jobs


def trace_scale(root):
    """Grow trace cardinality separately from the working set of one join."""
    jobs, sizes = [], {}
    for traces, width in [(128, 1), (512, 1), (2048, 1), (1, 1), (1, 16), (1, 128)]:
        for name, path, flags, expected in trace_fixtures(root, traces=traces, width=width, joins_only=True):
            case = f"{name} {traces}x{width}"
            jobs.append((case, path, flags, expected))
            sizes[case] = (traces, (36 if name == "latest trace" else 16) * width)
    return jobs, sizes


def summaries(root, scale, job, phases, payload, control=False):
    """Grow the number of distinct snapshots without increasing the final group count."""
    jobs = []
    usage = root / f"usage-{scale}.jsonl"
    expected = []
    with usage.open("wb") as out:
        groups = product(range(scale), ("claude", "codex", "openai"), ("a", "b"), range(4), range(2))
        for block, source, model, session, agent in groups:
            base = dict(source=source, model=model, session_id=session, agent_id=agent)
            if block == 0:
                expected.append(dict(**base, turns=32 * scale, incomplete=0,
                                     input_tokens=3696 * scale, output_tokens=96 * scale))
            for seq, turn in product(phases, range(32)):
                tokens = dict(input_tokens=100 + turn, output_tokens=seq)
                if source == "claude":
                    body = dict(message=dict(usage=tokens, content=payload * 2))
                elif source == "codex":
                    body = dict(payload=dict(info=dict(last_token_usage=tokens), text=payload * 2))
                else:
                    body = dict(response=dict(usage=tokens, output=payload * 2))
                out.write(compact(dict(**base, seq=seq, turn_id=block * 32 + turn, **body)))
    jobs.append(job("provider usage", usage, "usage", expected))

    mcp = root / f"mcp-{scale}.jsonl"
    with mcp.open("wb") as out:
        snapshots = product(range(scale), phases, range(128), range(4), range(8))
        for block, seq, i, session, tool in snapshots:
            row = dict(session_id=4 * block + session, id=i * 8 + tool, attempt=1, seq=seq,
                       method="tools/call", params=dict(name=f"tool-{tool}", arguments=payload))
            if seq == 3:
                row["elapsed_ms"] = 40 + i
                if i % 16 == 0:
                    row["error"] = {"code": -32603}
                else:
                    row["result"] = {"isError": i % 16 == 8}
            out.write(compact(row))
    expected = [dict(tool=f"tool-{i}", completed=512 * scale, pending=0, errors=64 * scale, error_percent=12.5,
                     total_ms=52992 * scale, max_ms=167) for i in range(8)]
    jobs.append(job("MCP tools", mcp, "mcp", expected))
    if control:
        # Keep the same first stage, replacing just the per-tool statistics.
        first, sep, _ = jobs[-1][2][1].partition("group_by(.tool)")
        if not sep:
            raise ValueError("MCP filter changed, check the count-only control")
        jobs.append(("MCP counts", mcp, ["-s", first + sep + " | map(length)"], compact([512 * scale] * 8)))
        return [(f"{case} {scale}x", path, args, output) for case, path, args, output in jobs]
    return jobs


def large_prompt(root):
    """Use a separate run so comparison programs may allocate the whole string."""
    source = root / "large.json"
    with source.open("wb") as out:
        out.write(b'{"prompt":"')
        block = b"0123456789abcdef" * 65536
        for _ in range(1024):
            out.write(block)
        out.write(b'","usage":{"total_tokens":314}}\n')
    return [
        ("large field", source, [".usage.total_tokens"], compact(314)),
        ("large path", source, ["--stream", 'select(length == 2 and .[0] == ["usage","total_tokens"]) | .[1]'],
         compact(314)),
        ("large length", source, ["--stream", 'select(length == 2 and .[0] == ["prompt"]) | (.[1] | length)'],
         compact(1 << 30)),
    ]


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
        ("event length", prompt, ["--stream", 'select(length == 2 and .[0] == ["prompt"]) | (.[1] | length)'],
         compact(64 << 20)),
        ("event suffix", prompt, ["--stream", 'select(length == 2 and .[0][-1] == "total_tokens") | .[1]'],
         compact(4152)),
        ("call groups", trace, ["-s", 'group_by(.call_id) | map(max_by(.duration_ms) | .status) | '
                                'map(select(. == "error")) | length'], compact(len(failed))),
    ] + trace_fixtures(root) + group_fixtures(root)


def measure(program, source, args, expected, rss, *, check_token_limit=False):
    with source.open("rb") as data:
        start = time.perf_counter_ns()
        proc = subprocess.run(["/usr/bin/time", "-o", rss, "-f", "%M", program, "-c", *args],
                              stdin=data, capture_output=True, timeout=120)
        ms = (time.perf_counter_ns() - start) / 1e6
    # A rejected 1 GiB token is a compatibility result, never a timing.
    if (check_token_limit and proc.returncode == 5 and not proc.stdout
            and proc.stderr.startswith(b"jq: parse error: Token too long at line ")):
        return proc.stderr.decode().strip()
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
    p.add_argument("--check-streaming", action="store_true",
                   help="Check large string, error recovery and snapshot queries against 0.4.0")
    p.add_argument("--check-groups", action="store_true",
                   help="Check unordered group time and peak RSS against 0.5.0")
    p.add_argument("--check-otel", action="store_true",
                   help="Require lower time and peak RSS for the span query than --before")
    p.add_argument("--budget-suite", action="store_true",
                   help="Nested groups and large outputs with --max-group-bytes 1048576")
    p.add_argument("--budget-stats", action="store_true",
                   help="Collect both rjaq binaries' group statistics in separate untimed runs")
    p.add_argument("--trace-scale", action="store_true",
                   help="Scale retries and span links by trace count and by size of a single trace")
    p.add_argument("--summary-scale", action="store_true",
                   help="Measure usage and MCP at 1x, 4x and 16x with a 1 MiB budget and group statistics")
    p.add_argument("--check-regroup", action="store_true",
                   help="Check regroup time, spill traffic and RSS against --before in --budget-suite")
    p.add_argument("--check-trace", action="store_true",
                   help="Require faster trace filtering, error counting and span links than --before")
    p.add_argument("--check-trace-memory", action="store_true",
                   help="Require lower median RSS for both trace projections with at most 10%% more time")
    p.add_argument("--check-ids", action="store_true",
                   help="Require faster sparse numeric and string ID aggregation than --before")
    p.add_argument("--public-dir", type=Path, help="Run only the pinned SWE-smith and BFCL workloads")
    p.add_argument("--download", action="store_true", help="Fetch missing files into --public-dir")
    p.add_argument("--large-prompt", action="store_true",
                   help="Only measure a 1 GiB string. Allow several GiB of free RAM and disk space.")
    p.add_argument("--jq", default="jq")
    p.add_argument("--jaq", default="jaq")
    p.add_argument("--repeat", type=int, default=5)
    args = p.parse_args()
    checking = args.check_regressions or args.check_summaries or args.check_streaming or args.check_groups
    checking = checking or args.check_otel or args.check_ids or args.check_trace or args.check_trace_memory
    if args.check_regroup:
        if not args.budget_suite or not args.before or args.repeat < 3:
            p.error("--check-regroup needs --budget-suite, --before and at least 3 measured runs")
        args.budget_stats = True
    budgeted = args.budget_suite or args.summary_scale or args.trace_scale
    if args.budget_stats and not budgeted:
        p.error("--budget-stats requires a budget suite")
    if budgeted and (not args.rjaq or checking or args.public_dir or args.large_prompt
                     or sum([args.budget_suite, args.summary_scale, args.trace_scale]) > 1):
        p.error("choose one budget suite with --rjaq and no other workloads")
    if args.download and not args.public_dir:
        p.error("--download requires --public-dir")
    if args.public_dir and (checking or args.large_prompt):
        p.error("--public-dir runs separately from synthetic or large prompt checks")
    if args.large_prompt and checking:
        p.error("the regression checks run on the standard fixtures, omit --large-prompt")
    if args.repeat < 1:
        p.error("--repeat must be positive")
    if checking and (not args.before or args.repeat < 3):
        p.error("performance checks need --before and at least 3 measured runs")
    programs = {"rjaq": args.rjaq, "before": args.before, "jq": args.jq,
                "jaq": args.jaq}
    versions = {k: subprocess.check_output([v, "--version"], text=True).strip()
                for k, v in programs.items() if v}
    rng = random.Random(20261220)
    medians = {}
    with tempfile.TemporaryDirectory(prefix="rjaq-ai-") as temp:
        root = Path(temp)
        sizes = {}
        if args.trace_scale:
            workloads, sizes = trace_scale(root)
        elif args.budget_suite:
            workloads = budget_fixtures(root)
        elif args.summary_scale:
            workloads = [job for scale in (1, 4, 16) for job in trace_fixtures(root, scale)]
        elif args.public_dir:
            import public_data
            workloads = public_data.fixtures(args.public_dir, root, args.download, compact)
        else:
            workloads = large_prompt(root) if args.large_prompt else fixtures(root)
        for case, source, flags, expected in workloads:
            traces, rows = sizes.get(case, (0, 0))
            if args.trace_scale:
                # Bypass streaming recognition and compare with the evaluator
                # as well as the independently generated answer.
                ordinary = "def ordinary: .; ordinary | (\n" + flags[1] + "\n)"
                measure(args.rjaq, source, ["-s", ordinary], expected, root / "rss")
            order = [k for k in versions if not (k == "jaq" and flags[0].startswith("--stream"))
                     and (case != "sum builtin" or k == "rjaq" or
                          (k == "before" and versions[k] != "rjaq 0.1.0"))]
            commands = {name: (["--max-group-bytes", "1048576", *flags]
                               if budgeted and name in ("rjaq", "before") else flags)
                        for name in order}
            results = {k: [] for k in order}
            limits = {}
            for iteration in range(args.repeat + 1):
                rng.shuffle(order)
                for name in order:
                    sample = measure(programs[name], source, commands[name], expected, root / "rss",
                                     check_token_limit=args.large_prompt and name == "jq")
                    if isinstance(sample, str):
                        if iteration and limits.get(name) != sample:
                            raise RuntimeError(f"inconsistent token limit for {name} on {case}")
                        limits[name] = sample
                    elif name in limits:
                        raise RuntimeError(f"inconsistent success for {name} on {case}")
                    elif iteration:
                        results[name].append(sample)
            for name, samples in results.items():
                if name in limits:
                    print(json.dumps(dict(case=case, bytes=source.stat().st_size, program=name,
                                          version=versions[name], args=commands[name], error=limits[name],
                                          exit_status=5, samples=[])), flush=True)
                    continue
                extra = {}
                if (args.summary_scale or args.trace_scale or args.budget_stats) and name in ("rjaq", "before"):
                    with source.open("rb") as data:
                        proc = subprocess.run([programs[name], "-c", "--group-stats", *commands[name]],
                                              stdin=data, capture_output=True, check=True, timeout=120)
                    stats = json.loads(proc.stderr)
                    if (proc.stdout != expected or stats["output_bytes"] != len(expected)
                            or stats["limit_bytes"] != 1048576 or stats["peak_bytes"] > stats["limit_bytes"]
                            or (name == "rjaq" and stats["materialized"] and traces != 1)
                            or (name == "rjaq" and args.trace_scale and stats["peak_group_rows"] != rows)
                            or (args.budget_suite and (not stats["spill_bytes"] or not stats["merge_passes"]))):
                        raise RuntimeError((case, stats))
                    extra["group_stats"] = stats
                ms, mib = map(statistics.median, zip(*samples))
                medians[case, name] = {"ms": ms, "peak_MiB": mib}
                if "group_stats" in extra:
                    medians[case, name]["spill_bytes"] = extra["group_stats"]["spill_bytes"]
                size = source.stat().st_size
                print(json.dumps(dict(case=case, bytes=size, program=name,
                                      throughput_MiB_s=[round(size * 1000 / (1 << 20) / t, 3) for t, _ in samples],
                                      version=versions[name], args=commands[name], ms=round(ms, 3), peak_MiB=round(mib, 3), samples=samples, **extra)),
                      flush=True)
    if budgeted:
        for case, _, _, _ in workloads:
            if sizes.get(case, (0, 0))[0] != 1 and medians[case, "rjaq"]["peak_MiB"] >= 16:
                raise SystemExit(f"{case} reached 16 MiB RSS with --max-group-bytes 1048576")
    if args.check_regroup:
        new, old = medians["regroup", "rjaq"], medians["regroup", "before"]
        if new["peak_MiB"] >= 5 or any(new[k] > old[k] * .90 for k in ("ms", "spill_bytes")):
            raise SystemExit(f"regroup missed 5 MiB or 10% improvement targets: {new} vs {old}")
    check_results(medians, args.check_regressions, args.check_summaries, args.check_streaming,
                  args.check_groups, args.check_otel, args.check_ids, args.check_trace, args.check_trace_memory)


def check_results(medians, traces, summaries, streaming, groups, otel=False, ids=False, trace=False,
                  trace_memory=False):
    checks = []
    failures = []
    if trace_memory:
        for case in ("trace", "trace detail"):
            checks.append((case, "peak_MiB", "before"))
            if medians[case, "rjaq"]["ms"] > 1.10 * medians[case, "before"]["ms"]:
                failures.append(f"{case} took over 10% longer than --before")
    if trace:
        checks.extend((case, "ms", "before") for case in ("trace", "trace detail", "trace errors", "span edges"))
        # A failed compact-field probe must not rescan long, split strings.
        for case in ("assistant tokens", "context summary"):
            if medians[case, "rjaq"]["ms"] > 1.10 * medians[case, "before"]["ms"]:
                failures.append(f"{case} took over 10% longer than --before")
    if ids:
        checks.extend([(case, "ms", "before") for case in ("sparse IDs", "string IDs")])
    if otel:
        checks.extend([("span edges", "ms", "before"), ("span edges", "peak_MiB", "before")])
    if traces:
        checks.extend([("trace", "ms", "before"),
                       ("trace detail", "ms", "before"),
                       ("events", "peak_MiB", "before"),
                       ("events", "peak_MiB", "jq")])
    if summaries:
        for case in ("trace errors", "assistant tokens", "context fields", "context summary",
                     "status groups", "run groups", "retry groups"):
            checks.extend([(case, "ms", "before"), (case, "peak_MiB", "before")])
    if streaming:
        for case in ("prompt events", "event length", "event suffix"):
            if medians[case, "rjaq"]["peak_MiB"] >= 8:
                failures.append(f"{case} reached 8 MiB RSS")
            checks.append((case, "peak_MiB", "before"))
        for case in ("events", "recovery"):
            checks.append((case, "ms", "before"))
        for case in ("call groups", "latest trace", "provider usage", "span edges", "MCP tools"):
            checks.extend([(case, "ms", "before"), (case, "peak_MiB", "before")])
    if groups:
        for case in ("shuffled IDs", "distinct IDs", "sparse IDs", "string IDs", "compound IDs"):
            checks.extend([(case, "ms", "before"), (case, "peak_MiB", "before")])
    for case, metric, baseline in checks:
        new = medians[case, "rjaq"][metric]
        old = medians[case, baseline][metric]
        if new >= old:
            failures.append(f"{case} {metric}: rjaq {new:.3f} >= {baseline} {old:.3f}")
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
