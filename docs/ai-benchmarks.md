# Measuring rjaq on AI logs

## Reproduce the comparison

Use the Linux x86-64 downloads from [rjaq 0.6.0](https://github.com/Constantine3/rjaq/releases/tag/v0.6.0),
[jq 1.8.2](https://github.com/jqlang/jq/releases/tag/jq-1.8.2) and
[jaq 3.2.0](https://github.com/01mf02/jaq/releases/tag/v3.2.0).
The measured jq asset was `jq-linux-amd64` and the jaq asset was
`jaq-x86_64-unknown-linux-gnu`. Put the executables on `PATH` as
`rjaq`, `jq` and `jaq`. Run the [benchmark](../scripts/bench-ai.py)
with Python 3 and GNU time at `/usr/bin/time`. It creates about 303 MiB
of temporary synthetic data under `TMPDIR` and removes it after the run.

```sh
python3 scripts/bench-ai.py --repeat 9 > results.jsonl
```

For a before-and-after run, also download [rjaq 0.5.0](https://github.com/Constantine3/rjaq/releases/tag/v0.5.0)
and supply it with `--before`. The measurements here used CPU 30 on an
AMD EPYC 9K65. Choose a logical CPU available on your machine.

```sh
taskset -c 30 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.6.0 \
  --before /path/to/rjaq-0.5.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 9 --check-groups > results.jsonl
```

The optional `--check-groups` flag checks five unordered workloads against
0.5.0. Resolving numeric, sparse, string and composite IDs and counting
distinct numeric IDs must each improve both median time and peak RSS.
Ordered IDs serve as a control. Use at least three repetitions on a
controlled host. The earlier `--check-streaming`, `--check-summaries` and
`--check-regressions` flags keep their [original baselines](https://github.com/Constantine3/rjaq/blob/v0.5.0/docs/ai-benchmarks.md).

Each invocation reads the same regular file through stdin and uses compact
output. The harness verifies exit status, empty stderr and exact stdout
for every measured sample. It warms up each pair of program and workload once, then
shuffles the order with a fixed seed for each repetition. The timer covers
process launch, parsing, evaluation, writing and waiting for the child.
The peak resident set size comes from GNU time's `%M` in KiB. Each successful
JSONL result contains both medians and all measured samples.

## Stable releases

Each cell gives **wall time in ms / peak RSS in MiB**. Both standard
tables report separate medians of nine runs. A dash indicates an
unsupported filter or option. The shared token summation test uses
the same `map` and `add` query on all three releases.

The [chart generator](../scripts/benchmark_charts.py) reads twelve rows from this table.
After editing the measurements, run `python3 scripts/benchmark_charts.py`
and `python3 scripts/check-readmes.py` from the repository root.

| Workload | rjaq 0.6.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Count errors in 100,000 calls | 83.94 / 2.12 | 540.35 / 114.77 | 355.21 / 140.55 |
| Sum assistant tokens in 8,192 messages | 26.58 / 2.12 | 374.98 / 71.25 | 107.63 / 80.31 |
| Read message count and final token count | 31.27 / 1.87 | 373.68 / 71.00 | 100.71 / 80.53 |
| Read 4 context statistics | 24.10 / 2.12 | 389.09 / 71.00 | 111.07 / 82.54 |
| Count calls by status | 61.70 / 2.12 | 515.80 / 127.02 | 244.49 / 160.80 |
| Summarize 5,000 runs | 92.73 / 4.87 | 697.20 / 127.03 | 498.78 / 152.80 |
| Deduplicate retries in 32,768 events | 43.67 / 6.61 | 335.48 / 50.04 | 283.73 / 72.78 |
| Read final token count | 22.47 / 1.87 | 341.78 / 71.00 | 101.90 / 80.36 |
| Read last role | 22.42 / 1.87 | 344.56 / 71.00 | 104.73 / 80.29 |
| Read token count via `--stream` | 23.31 / 1.87 | 325.04 / 2.25 | — |
| Skip 64 MiB prompt | 19.86 / 1.87 | 326.16 / 130.25 | 89.81 / 154.32 |
| Read token count via `--stream` past one 64 MiB string | 19.50 / 1.87 | 325.51 / 130.25 | — |
| 64 MiB prompt length | 21.17 / 1.87 | 407.07 / 130.25 | 91.92 / 154.53 |
| Count 8,192 messages | 22.05 / 1.87 | 332.98 / 71.00 | 94.30 / 80.57 |
| Total tokens with `map` and `add` | 22.93 / 2.12 | 333.88 / 71.25 | 98.98 / 80.29 |
| Total tokens with `sum` | 22.79 / 2.12 | — | — |
| Total tokens with `reduce` | 22.71 / 2.12 | 332.85 / 71.00 | 97.88 / 82.34 |
| Count 100,000 JSONL records | 45.66 / 1.87 | 326.45 / 114.76 | 170.16 / 140.54 |
| Total tool duration with `reduce` | 54.31 / 2.12 | 438.39 / 114.76 | 267.03 / 142.30 |
| Select failed tool calls | 86.18 / 2.12 | 277.38 / 2.25 | 262.68 / 12.32 |
| Filter tool calls by status and duration | 69.98 / 2.12 | 260.01 / 2.25 | 246.22 / 12.32 |
| Find JSONL errors via `--stream-errors` | 3.42 / 2.12 | 20.83 / 2.25 | — |
| Character count via `--stream` for a 64 MiB string | 21.47 / 1.87 | 410.90 / 130.25 | — |
| Match the last path component past a 64 MiB string | 19.88 / 1.87 | 326.09 / 130.25 | — |
| Group 100,000 distinct call IDs | 68.78 / 14.87 | 609.77 / 147.27 | 485.34 / 156.77 |
| Resolve 18,432 out-of-order snapshots | 33.06 / 7.45 | 251.98 / 42.03 | 180.69 / 60.84 |
| Sum token usage across 1,536 turns | 21.82 / 6.86 | 126.09 / 28.50 | 93.25 / 44.81 |
| Find span links and missing parents in 128 traces | 24.14 / 6.98 | 142.87 / 30.50 | 87.69 / 46.84 |
| Measure 4,096 MCP tool attempts | 37.28 / 9.54 | 233.13 / 48.47 | 158.56 / 64.84 |
| Sum latest tokens for 200,000 ordered call IDs | 115.18 / 7.12 | 1165.33 / 337.42 | 820.14 / 268.81 |
| Sum latest tokens for 200,000 shuffled call IDs | 172.92 / 15.12 | 2605.58 / 341.17 | 1316.23 / 270.64 |
| Count 200,000 distinct shuffled call IDs | 126.62 / 11.87 | 2138.40 / 341.16 | 707.87 / 264.82 |
| Sum latest tokens for 100,000 sparse call IDs | 86.52 / 8.87 | 1187.34 / 173.59 | 627.73 / 138.81 |
| Sum latest tokens for 100,000 string call IDs | 126.16 / 12.37 | 1074.81 / 170.53 | 745.99 / 166.87 |
| Sum latest tokens for 100,000 run and call ID pairs | 214.75 / 23.21 | 1676.97 / 201.50 | 878.13 / 216.82 |

## What changed since rjaq 0.5.0

Both rjaq versions ran on the same inputs alongside jq and jaq in the
comparison above. Each cell gives **milliseconds / peak RSS in MiB**.

| Workload | rjaq 0.5.0 | rjaq 0.6.0 |
|---|---:|---:|
| Count errors in 100,000 calls | 83.70 / 2.10 | 83.94 / 2.12 |
| Sum assistant tokens in 8,192 messages | 25.13 / 2.10 | 26.58 / 2.12 |
| Read message count and final token count | 31.62 / 1.85 | 31.27 / 1.87 |
| Read 4 context statistics | 25.88 / 2.10 | 24.10 / 2.12 |
| Count calls by status | 54.84 / 2.10 | 61.70 / 2.12 |
| Summarize 5,000 runs | 86.60 / 5.10 | 92.73 / 4.87 |
| Deduplicate retries in 32,768 events | 59.23 / 10.87 | 43.67 / 6.61 |
| Read final token count | 22.50 / 2.10 | 22.47 / 1.87 |
| Read last role | 22.59 / 2.10 | 22.42 / 1.87 |
| Read token count via `--stream` | 22.93 / 2.10 | 23.31 / 1.87 |
| Skip 64 MiB prompt | 19.83 / 2.10 | 19.86 / 1.87 |
| Read token count via `--stream` past one 64 MiB string | 19.86 / 2.10 | 19.50 / 1.87 |
| 64 MiB prompt length | 21.00 / 2.10 | 21.17 / 1.87 |
| Count 8,192 messages | 22.20 / 2.10 | 22.05 / 1.87 |
| Total tokens with `map` and `add` | 23.04 / 2.10 | 22.93 / 2.12 |
| Total tokens with `sum` | 23.06 / 2.10 | 22.79 / 2.12 |
| Total tokens with `reduce` | 23.03 / 2.10 | 22.71 / 2.12 |
| Count 100,000 JSONL records | 45.56 / 1.85 | 45.66 / 1.87 |
| Total tool duration with `reduce` | 56.65 / 2.10 | 54.31 / 2.12 |
| Select failed tool calls | 86.67 / 2.10 | 86.18 / 2.12 |
| Filter tool calls by status and duration | 69.44 / 2.10 | 69.98 / 2.12 |
| Find JSONL errors via `--stream-errors` | 3.54 / 2.10 | 3.42 / 2.12 |
| Character count via `--stream` for a 64 MiB string | 21.77 / 2.10 | 21.47 / 1.87 |
| Match the last path component past a 64 MiB string | 19.90 / 2.10 | 19.88 / 1.87 |
| Group 100,000 distinct call IDs | 79.61 / 47.80 | 68.78 / 14.87 |
| Resolve 18,432 out-of-order snapshots | 43.39 / 10.18 | 33.06 / 7.45 |
| Sum token usage across 1,536 turns | 25.26 / 7.00 | 21.82 / 6.86 |
| Find span links and missing parents in 128 traces | 21.36 / 7.45 | 24.14 / 6.98 |
| Measure 4,096 MCP tool attempts | 40.05 / 11.88 | 37.28 / 9.54 |
| Sum latest tokens for 200,000 ordered call IDs | 136.71 / 84.11 | 115.18 / 7.12 |
| Sum latest tokens for 200,000 shuffled call IDs | 1500.98 / 110.81 | 172.92 / 15.12 |
| Count 200,000 distinct shuffled call IDs | 1216.93 / 16.10 | 126.62 / 11.87 |
| Sum latest tokens for 100,000 sparse call IDs | 469.60 / 56.59 | 86.52 / 8.87 |
| Sum latest tokens for 100,000 string call IDs | 251.24 / 60.97 | 126.16 / 12.37 |
| Sum latest tokens for 100,000 run and call ID pairs | 782.77 / 67.10 | 214.75 / 23.21 |

The 0.5.0 mixed-key index inserted each new key position into a sorted
vector. Shuffled keys could move much of that vector on each insertion.
The [new index](../src/aggregate/group_index.rt) stores positions in a hash
table and compares the original keys on a match. For an integer range
that fits the table, rjaq reuses its slots to put the results in order.
Sparse and mixed keys use a comparison sort. Ordered input skips the index.

[Integer snapshots](../src/aggregate/winner.rt) retain just the sequence
and selected value when both fit in signed 64-bit integers. A different
type promotes the candidates to the general representation. With `-s`, a
supported grouped `map` followed by `add`, `sum` or `length` can consume
results in key order without allocating an array of all mapped values.

For 200,000 shuffled call IDs, elapsed time fell from 1500.98 to
172.92 ms and peak RSS from 110.81 to 15.12 MiB.
The improvement depends on the workload. In the nine-run comparison,
grouping by status took 61.70 ms versus 54.84 ms in 0.5.0, and
grouping by run took 92.73 versus 86.60 ms. A separate check alternating
the two binaries on CPU 16 for 21 runs each gave 56.48 versus 58.18 ms
and 82.74 versus 84.49 ms respectively. The direction changed between
runs. The span-link query also took 24.14 versus 21.36 ms in the main
comparison and 21.55 versus 21.12 ms in the extra check. CPU load and
allocator behavior affect these measurements. The standard run and
separate large-input checks used different logical CPUs on a shared host.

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
on the 100,000-call trace. The four synthetic logs below use sequence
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

### Grouping call snapshots

The ordered and shuffled inputs contain the same 400,000 JSONL records.
Each of 200,000 calls has an early snapshot with zero tokens and a later
one with 1 to 100 tokens. Both inputs sum to 10,100,000. A separate
query counts distinct keys in the shuffled file. Three more shuffled
files each contain 100,000 calls with sparse signed integers, strings
or pairs of run and call IDs. Each returns 5,050,000. The generator
uses a fixed seed. All four programs use `-cs` with these filters.

```jq
group_by(.call_id) | map(max_by(.seq) | .tokens) | add
group_by(.call_id) | length
group_by([.run_id,.call_id]) | map(max_by(.seq) | .tokens) | add
```

### Scale with the number of groups

The [Linux scale check](../tests/group_scale.py) tests rjaq 0.6.0 separately
with two interleaved passes per file. A newer snapshot arrives first
and an older one follows in a different order. The test sets `--max-groups`
to exactly the distinct count, verifies both answers and checks peak RSS
on every run. The test budgets allow 16 MiB plus 64 bytes per key for the
count and 96 bytes per key for the total. They apply only to these numeric
fixtures. The table gives medians of three runs after one warmup.

```sh
taskset -c 28 python3 tests/group_scale.py /path/to/rjaq-0.6.0 \
  --groups 100000 1000000 10000000 --repeat 3
```

| Distinct keys | Rows | Distinct count (ms / MiB) | Latest token sum (ms / MiB) |
|---:|---:|---:|---:|
| 100,000 | 200,000 | 56.07 / 5.87 | 68.86 / 7.62 |
| 1,000,000 | 2,000,000 | 878.68 / 50.12 | 1131.02 / 65.62 |
| 10,000,000 | 20,000,000 | 12079.43 / 366.53 | 14242.28 / 519.28 |

## Single 1 GiB string

Run the separate comparison on a machine with several GiB of free memory
and disk space. It uses the same programs on CPU 28 and medians of five runs.
The input contains a single 1 GiB ASCII string followed by a usage object.
The fixed path and the streaming path return `314`. The streaming character
count returns `1073741824`. All three jq 1.8.2 queries consistently exited
with status 5 and `Token too long` on this input. The script records this
diagnostic separately and excludes failed runs from performance figures.
A dash indicates an unsupported option. Cells show ms / peak RSS in MiB.

```sh
taskset -c 28 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.6.0 \
  --before /path/to/rjaq-0.5.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --large-prompt > large.jsonl
```

| Workload | rjaq 0.6.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Read token count by fixed path | 346.14 / 1.87 | Token too long | 1488.03 / 2586.25 |
| Read token count via `--stream` | 313.24 / 1.87 | Token too long | — |
| Count characters via `--stream` | 334.64 / 1.87 | Token too long | — |

| Workload | rjaq 0.5.0 | rjaq 0.6.0 |
|---|---:|---:|
| Read token count by fixed path | 318.48 / 2.10 | 346.14 / 1.87 |
| Read token count via `--stream` | 311.21 / 2.10 | 313.24 / 1.87 |
| Count characters via `--stream` | 334.13 / 2.10 | 334.64 / 1.87 |

The [release check](../tests/stream_scale.py) also runs five queries under
a 320 MiB virtual address space limit. It requires each to stay below
8 MiB peak RSS. The fixed streaming path, suffix query, character count,
path-only query and error scan each peaked at 1.87 MiB on this run.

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
