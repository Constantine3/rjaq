# Measuring rjaq on AI logs

## Reproduce the comparison

Use the Linux x86-64 downloads from [rjaq 0.5.0](https://github.com/Constantine3/rjaq/releases/tag/v0.5.0),
[jq 1.8.2](https://github.com/jqlang/jq/releases/tag/jq-1.8.2) and
[jaq 3.2.0](https://github.com/01mf02/jaq/releases/tag/v3.2.0).
The measured jq asset was `jq-linux-amd64` and the jaq asset was
`jaq-x86_64-unknown-linux-gnu`. Put the executables on `PATH` as
`rjaq`, `jq` and `jaq`. Run the [benchmark](../scripts/bench-ai.py)
with Python 3 and GNU time at `/usr/bin/time`. It creates about 248 MiB
of temporary synthetic data under `TMPDIR` and removes it after the run.

```sh
python3 scripts/bench-ai.py --repeat 5 > results.jsonl
```

For a before-and-after run, also download [rjaq 0.4.0](https://github.com/Constantine3/rjaq/releases/tag/v0.4.0)
and supply it with `--before`. The measurements here used CPU 28 on an
AMD EPYC 9K65. Choose a logical CPU available on your machine.

```sh
taskset -c 28 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.5.0 \
  --before /path/to/rjaq-0.4.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --check-streaming > results.jsonl
```

The optional `--check-streaming` flag checks the 0.5.0 changes against
0.4.0. All three 64 MiB string event queries must use less than 8 MiB RSS
and improve on the baseline. Context event extraction and JSONL recovery
must run faster. The five new grouping workloads must improve on both
time and peak RSS. The earlier `--check-summaries` and `--check-regressions`
flags keep their [original baselines](https://github.com/Constantine3/rjaq/blob/v0.4.0/docs/ai-benchmarks.md).
Run these optional checks on a controlled host with at least three repetitions.
Allocators, CPUs and system load affect the measurements.

Each invocation reads the same regular file through stdin and uses compact
output. The harness verifies exit status, empty stderr and exact stdout
for every measured sample. It warms up each pair of program and workload once, then
shuffles the order with a fixed seed for each repetition. The timer covers
process launch, parsing, evaluation, writing and waiting for the child.
The peak resident set size comes from GNU time's `%M` in KiB. Each successful
JSONL result contains both medians and all measured samples.

## Stable releases

Each cell gives **wall time in ms / peak RSS in MiB**. The table uses
separate medians of five runs. A dash indicates an unsupported filter
or option. The shared token summation test uses the same `map` and `add`
query on all three releases.

The [README chart generator](../scripts/benchmark_charts.py) reads six rows from this table.
After editing the measurements, run `python3 scripts/benchmark_charts.py`
and `python3 scripts/check-readmes.py` from the repository root.

| Workload | rjaq 0.5.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Count errors in 100,000 calls | 49.13 / 2.10 | 361.06 / 114.77 | 255.85 / 140.56 |
| Sum assistant tokens in 8,192 messages | 24.96 / 2.10 | 335.07 / 71.00 | 103.65 / 80.36 |
| Read message count and final token count | 23.59 / 1.85 | 329.12 / 71.00 | 94.98 / 80.53 |
| Read 4 context statistics | 24.75 / 2.10 | 334.79 / 71.00 | 103.65 / 82.54 |
| Count calls by status | 53.00 / 2.10 | 488.16 / 127.02 | 222.59 / 160.78 |
| Summarize 5,000 runs | 68.83 / 5.10 | 525.85 / 127.04 | 402.60 / 152.80 |
| Deduplicate retries in 32,768 events | 53.89 / 10.87 | 288.31 / 50.04 | 265.27 / 72.84 |
| Read final token count | 23.75 / 2.10 | 328.41 / 71.00 | 94.97 / 80.34 |
| Read last role | 23.64 / 2.10 | 329.55 / 71.00 | 94.87 / 80.28 |
| Read token count via `--stream` | 24.31 / 2.10 | 309.66 / 2.25 | — |
| Skip 64 MiB prompt | 21.37 / 2.10 | 322.79 / 130.25 | 92.52 / 154.29 |
| Read token count via `--stream` past one 64 MiB string | 21.34 / 2.10 | 323.67 / 130.25 | — |
| 64 MiB prompt length | 22.55 / 2.10 | 404.96 / 130.25 | 94.14 / 154.34 |
| Count 8,192 messages | 23.68 / 2.10 | 329.23 / 71.00 | 94.44 / 80.61 |
| Total tokens with `map` and `add` | 24.60 / 2.10 | 332.79 / 71.25 | 100.05 / 80.32 |
| Total tokens with `sum` | 24.56 / 2.10 | — | — |
| Total tokens with `reduce` | 24.84 / 2.10 | 331.88 / 71.00 | 99.55 / 82.32 |
| Count 100,000 JSONL records | 46.34 / 1.85 | 316.96 / 114.76 | 167.85 / 140.52 |
| Total tool duration with `reduce` | 52.05 / 2.10 | 343.98 / 114.52 | 221.91 / 142.33 |
| Select failed tool calls | 64.74 / 2.10 | 253.66 / 2.25 | 239.81 / 12.31 |
| Filter tool calls by status and duration | 70.14 / 2.10 | 258.29 / 2.25 | 246.25 / 12.28 |
| Find JSONL errors via `--stream-errors` | 3.15 / 2.10 | 19.78 / 2.25 | — |
| Character count via `--stream` for a 64 MiB string | 22.75 / 2.10 | 403.67 / 130.25 | — |
| Match the last path component past a 64 MiB string | 21.13 / 2.10 | 322.80 / 130.25 | — |
| Group 100,000 distinct call IDs | 77.98 / 47.80 | 550.85 / 147.27 | 463.54 / 158.77 |
| Resolve 18,432 out-of-order snapshots | 42.80 / 10.18 | 245.08 / 42.03 | 178.65 / 62.78 |
| Sum token usage across 1,536 turns | 21.80 / 7.00 | 115.30 / 28.50 | 82.95 / 44.63 |
| Find span links and missing parents in 128 traces | 20.74 / 9.11 | 129.91 / 30.50 | 80.49 / 46.87 |
| Measure 4,096 MCP tool attempts | 37.26 / 11.88 | 205.95 / 48.48 | 142.43 / 64.77 |

## What changed since rjaq 0.4.0

Both tables use the same host, inputs and measurements. Each cell gives
**milliseconds / peak RSS in MiB**. Releases ran in the same shuffled sequence.

| Workload | rjaq 0.4.0 | rjaq 0.5.0 |
|---|---:|---:|
| Count errors in 100,000 calls | 50.65 / 2.08 | 49.13 / 2.10 |
| Sum assistant tokens in 8,192 messages | 25.01 / 2.08 | 24.96 / 2.10 |
| Read message count and final token count | 23.85 / 1.83 | 23.59 / 1.85 |
| Read 4 context statistics | 25.03 / 2.08 | 24.75 / 2.10 |
| Count calls by status | 52.13 / 2.08 | 53.00 / 2.10 |
| Summarize 5,000 runs | 81.18 / 5.33 | 68.83 / 5.10 |
| Deduplicate retries in 32,768 events | 53.12 / 12.87 | 53.89 / 10.87 |
| Read final token count | 23.65 / 2.08 | 23.75 / 2.10 |
| Read last role | 23.77 / 2.08 | 23.64 / 2.10 |
| Read token count via `--stream` | 55.62 / 2.08 | 24.31 / 2.10 |
| Skip 64 MiB prompt | 21.33 / 2.08 | 21.37 / 2.10 |
| Read token count via `--stream` past one 64 MiB string | 40.96 / 66.33 | 21.34 / 2.10 |
| 64 MiB prompt length | 22.58 / 2.08 | 22.55 / 2.10 |
| Count 8,192 messages | 23.78 / 2.08 | 23.68 / 2.10 |
| Total tokens with `map` and `add` | 24.83 / 2.08 | 24.60 / 2.10 |
| Total tokens with `sum` | 24.66 / 2.08 | 24.56 / 2.10 |
| Total tokens with `reduce` | 24.55 / 2.08 | 24.84 / 2.10 |
| Count 100,000 JSONL records | 46.09 / 1.83 | 46.34 / 1.85 |
| Total tool duration with `reduce` | 51.19 / 2.08 | 52.05 / 2.10 |
| Select failed tool calls | 67.53 / 2.08 | 64.74 / 2.10 |
| Filter tool calls by status and duration | 73.07 / 2.08 | 70.14 / 2.10 |
| Find JSONL errors via `--stream-errors` | 19.96 / 2.08 | 3.15 / 2.10 |
| Character count via `--stream` for a 64 MiB string | 42.16 / 66.33 | 22.75 / 2.10 |
| Match the last path component past a 64 MiB string | 40.41 / 66.33 | 21.13 / 2.10 |
| Group 100,000 distinct call IDs | 113.25 / 115.90 | 77.98 / 47.80 |
| Resolve 18,432 out-of-order snapshots | 53.92 / 45.40 | 42.80 / 10.18 |
| Sum token usage across 1,536 turns | 24.97 / 32.42 | 21.80 / 7.00 |
| Find span links and missing parents in 128 traces | 22.67 / 34.09 | 20.74 / 9.11 |
| Measure 4,096 MCP tool attempts | 42.37 / 45.46 | 37.26 / 11.88 |

For a supported path query the event reader knows which strings to skip
before decoding their contents. It still checks syntax and escapes. With
`--stream-errors` the error-only query can discard all valid events and
pass the original error pairs to the filter. Recovery took 3.15 ms, down
from 19.96 ms.

Snapshot queries retain candidates by key, including only the selected
parts of nested records. When keys arrive in order the first grouping
stage needs no separate lookup index. All five new grouping workloads
used less time and memory. Some older queries moved in the other
direction. Counting calls by status took 0.87 ms longer, summing trace
durations took 0.86 ms longer, and several queries used 0.02 MiB more RSS.

## Fixtures and filters

The 64.35 MiB context holds 8,192 messages with 8 KiB of text each.
The token count for message `i` is `40 + i % 193`. The harness computes
the expected total of 1,109,511 independently and stores it at the end
of the context. Assistant messages at odd indexes account for 554,777 tokens.
Both context summaries return counts from the array and the
usage field. The larger one also returns the last role and the assistant
subtotal. The following filters include the separate conditional sum.

```jq
.usage.total_tokens
.messages | map(select(.role == "assistant") | .tokens) | add
{count:(.messages|length),total:.usage.total_tokens}
{count:(.messages|length),last:.messages[8191].role,total:.usage.total_tokens,assistant:(.messages|map(select(.role == "assistant")|.tokens)|add)}
.messages[8191].role
.messages | length
.messages | map(.tokens) | add
sum(.messages[].tokens)
reduce .messages[] as $m (0; . + $m.tokens)
```

The `--stream` test reads the same total with
`select(length == 2 and .[0] == ["usage","total_tokens"]) | .[1]`.
The length check excludes the close event at the same path. A separate
prompt contains one 64 MiB ASCII string. Its tests use `.usage.total_tokens`,
the same event filter, and `.prompt | length`. jaq 3.2.0 does not support
`--stream` or `--stream-errors`.

The 33.14 MiB trace has 100,000 JSONL tool calls. With `-s`, `length`
returns the record count and `reduce .[] as $e (0; . + $e.duration_ms)`
returns 29,957,061. Without `-s`, `select(.status == "error") | .call_id`
returns 1,000 failed call IDs. With `--arg s error`, the filter
`select(.status == $s and .duration_ms > 300) | {run_id,call_id}`
returns 498 records. The recovery test finds 100 malformed
token fields in a separate 10,000-record JSONL stream with
`--stream-errors` and `select(.[0] | type == "string") | .[1]`.
The additional `--stream` queries either count characters in `prompt` or match
`.[0][-1] == "total_tokens"` after it.

The trace summaries use `-s`. They count 1,000 errors, group calls by
status or compute calls, errors and cumulative duration for each of
5,000 runs. The benchmark computes expected results independently.

```jq
map(select(.status == "error")) | length
group_by(.status) | map({status:.[0].status,n:length})
group_by(.run_id) | map({run:.[0].run_id,calls:length,errors:(map(select(.status == "error"))|length),ms:(map(.duration_ms)|add)})
```

A separate 18.55 MiB JSONL trace interleaves 128 runs and contains
32,768 events. Every attempt has two identical snapshots, with the
second attempt arriving first. The [retry summary](../examples/ai/trace-summary.jq)
returns 256 events, 64 distinct calls, 128 distinct attempts, 64 retries
and 128 error events per run. Errors include duplicate snapshots.

### Out-of-order and high-cardinality traces

The distinct-key test uses `group_by(.call_id) | map(max_by(.duration_ms) | .status) | map(select(. == "error")) | length`
on the 100,000-call trace. The four new synthetic logs below use sequence
numbers 3, 1, 3 and 2 for each logical record. They repeat the newest
snapshot and finish with an older one. Use `-cs -f` with the linked filters.

- [Latest trace](../examples/ai/trace-latest.jq) reads 19.62 MiB across 128 runs.
  Each run has 16 calls, 32 attempts and 4 model spans. Of 20 failed
  attempts, 4 calls remain failed after retry.
- [Token usage](../examples/ai/usage.jq) reads 12.93 MiB of simplified Claude,
  Codex and OpenAI envelopes. There are 48 source, model, session and
  agent combinations, each with 32 turns and 3,696 input and 96 output tokens.
- [OpenTelemetry](../examples/ai/otel.jq) reads 16.84 MiB. Each of 128 traces
  has 16 spans, 2 error statuses and 1 missing parent.
- [MCP](../examples/ai/mcp.jq) reads 18.06 MiB. Each of 8 tools has 512
  completed attempts and 64 errors, split between RPC and tool failures.
  The total duration is 52,992 ms per tool.

## Single 1 GiB string

Run the separate comparison on a machine with several GiB of free memory
and disk space. It uses the same versions, CPU and protocol as above.
The input contains a single 1 GiB ASCII string followed by a usage object.
The fixed path and the streaming path return `314`. The streaming character
count returns `1073741824`. All three jq 1.8.2 queries consistently exited
with status 5 and `Token too long` on this input. The script records this
diagnostic separately and excludes failed runs from performance figures.
A dash indicates an unsupported option. Cells show ms / peak RSS in MiB.

```sh
taskset -c 28 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.5.0 \
  --before /path/to/rjaq-0.4.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --large-prompt > large.jsonl
```

| Workload | rjaq 0.5.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Read token count by fixed path | 308.31 / 2.10 | Token too long | 1451.62 / 2586.28 |
| Read token count via `--stream` | 307.50 / 2.10 | Token too long | — |
| Count characters via `--stream` | 329.68 / 2.10 | Token too long | — |

| Workload | rjaq 0.4.0 | rjaq 0.5.0 |
|---|---:|---:|
| Read token count by fixed path | 308.71 / 2.08 | 308.31 / 2.10 |
| Read token count via `--stream` | 623.27 / 1026.33 | 307.50 / 2.10 |
| Count characters via `--stream` | 650.85 / 1026.33 | 329.68 / 2.10 |

The [release check](../tests/stream_scale.py) also runs five queries under
a 320 MiB virtual address space limit. It requires each to stay below
8 MiB peak RSS. The fixed streaming path and suffix queries peaked at
2.10 MiB. Character counting, returning just the paths and scanning
for errors peaked at 1.85 MiB. RSS measures resident pages.

```sh
python3 tests/stream_scale.py rjaq
```

## Memory and compatibility limits

`--max-groups N` caps the first streaming group or distinct-count table with
`-s`. The default is unlimited. A cap on keys does not cap bytes, nested
tables, subsequent pipeline stages or output. See the [guide](guide.md)
for selection rules and error handling.

Simple reductions retain the current selected fields and accumulator.
Distinct object keys, a large selected element or a growing result may
use substantial memory. Expressions with dynamic indexes, branching
updates or additional input reads use the general evaluator. A type
error can retain the offending value for diagnostics. When a filter requests the
original string, `--stream` returns it as one event. Collecting complete
events can also use substantial memory.

The event format follows [jq streaming](https://jqlang.org/manual/v1.8/#streaming).
rjaq preserves decimal spellings such as `1.2e3`. jq may print `1.2E+3`.
rjaq reports an error for nonstandard numbers such as `.5` or `2.`.
With `--stream-errors`, recovery skips the rest of the damaged line.
Unescaped newlines inside strings can produce different positions or
additional diagnostics. Use one complete JSON record per line for recovery.
