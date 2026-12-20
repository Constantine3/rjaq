# Measuring rjaq on AI logs

## Reproduce the comparison

Use the Linux x86-64 downloads from [rjaq 0.7.0](https://github.com/Constantine3/rjaq/releases/tag/v0.7.0),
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

For a before-and-after run, also download [rjaq 0.6.0](https://github.com/Constantine3/rjaq/releases/tag/v0.6.0)
and supply it with `--before`. The measurements here used CPU 28 on an
AMD EPYC 9K65. Choose a logical CPU available on your machine.

```sh
taskset -c 28 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.7.0 \
  --before /path/to/rjaq-0.6.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 9 --check-otel > results.jsonl
```

The optional `--check-otel` check requires both lower median time and
lower peak RSS for the span-link query than `--before`. Run it on a
controlled host with at least three repetitions. The other checks keep
their [earlier baselines](https://github.com/Constantine3/rjaq/blob/v0.6.0/docs/ai-benchmarks.md).

Each invocation reads the same regular file through stdin and uses compact
output. The harness verifies exit status, empty stderr and exact stdout
for every measured sample. It warms up each pair of program and workload once, then
shuffles the order with a fixed seed for each repetition. The timer covers
process launch, parsing, evaluation, writing and waiting for the child.
The peak resident set size comes from GNU time's `%M` in KiB. Each successful
JSONL result contains both medians and all measured samples. The
[measurement log](benchmarks/v0.7.0.jsonl) includes the command arguments,
program versions, logical CPUs and individual time/RSS pairs.

## Public data

The [fixture loader](../scripts/public_data.py) pins both dataset revisions
and verifies SHA-256 before use. Only `--download` fetches missing files.
Once cached, omit that flag to run offline. Allow at least 1 GiB on disk
for the inputs and conversion. Use a virtual environment for DuckDB.

```sh
python3 -m pip install duckdb==1.4.3
taskset -c 24 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.7.0 \
  --before /path/to/rjaq-0.6.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --public-dir "${TMPDIR:-/tmp}/rjaq-public" \
  --download > public.jsonl
```

- [SWE-smith trajectories](https://huggingface.co/datasets/SWE-bench/SWE-smith-trajectories)
  capture software engineering agents working on generated tasks. The
  [first tool shard](https://huggingface.co/datasets/SWE-bench/SWE-smith-trajectories/tree/08e109b4a59eaeebf80e4675cd125d42e7ac99a4/data)
  has 3,013 trajectories. Convert each row to JSONL with `instance_id`,
  `model`, `traj_id`, `resolved` and all `messages` decoded as an array.
  Omit the separate final patch. The 351.94 MiB result contains 182,865
  messages. The second query counts attempts and resolved tasks per model.
- The [Berkeley Function Calling Leaderboard](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard)
  provides multi-turn tool-use tasks. The unmodified
  [BFCL v3 long-context file](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard/blob/61fc0608cfd831fcfbbaa676ebdfef0ed963eeda/BFCL_v3_multi_turn_long_context.json)
  contains 745 turns in 200 tasks. At 383.45 KiB this is a small-file
  control where process startup matters. It contains task definitions.

Use `-cs` with the following filters in order. The Python harness derives
expected answers independently. Download, conversion and reference
calculations run outside the timer. These are local measurements of JSON
processing. They do not measure the agents' performance on the tasks.

```jq
map(.messages | length) | add
group_by(.model) | map({model:.[0].model,attempts:length,solved:(map(select(.resolved))|length)})
map(.question | length) | add
```

## Stable releases

Each cell gives **wall time in ms / peak RSS in MiB** with separate medians
of five runs for the first three public workloads and nine runs for the
35 synthetic ones. The same applies to the comparison with 0.6.0 below.
A dash indicates an unsupported option or filter. All rows in these
two tables use default grouping without a byte budget. Sections on
[disk spill](#disk-spill) and a [1 GiB string](#single-1-gib-string)
give separate results.

The [chart generator](../scripts/benchmark_charts.py) uses 15 rows from this
table. Run `python3 scripts/benchmark_charts.py` and
`python3 scripts/check-readmes.py` from the repository root after updating it.

| Workload | rjaq 0.7.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Count messages in 3,013 SWE-smith trajectories | 529.03 / 10.27 | 2289.71 / 593.00 | 1076.59 / 816.47 |
| Group SWE-smith outcomes by model | 357.72 / 2.11 | 2263.31 / 593.25 | 1076.56 / 814.92 |
| Count turns in 200 BFCL tasks | 5.90 / 2.36 | 15.98 / 4.50 | 11.95 / 12.60 |
| Count errors in 100,000 calls | 47.89 / 2.11 | 366.17 / 114.77 | 252.55 / 140.54 |
| Sum assistant tokens in 8,192 messages | 25.30 / 2.36 | 355.69 / 71.25 | 108.74 / 80.37 |
| Read message count and final token count | 23.95 / 2.11 | 336.35 / 71.00 | 96.81 / 80.53 |
| Read 4 context statistics | 25.09 / 2.36 | 341.05 / 71.00 | 105.73 / 82.53 |
| Count calls by status | 55.29 / 2.11 | 471.48 / 127.03 | 218.76 / 160.80 |
| Summarize 5,000 runs | 67.39 / 5.11 | 528.70 / 127.03 | 399.15 / 152.81 |
| Deduplicate retries in 32,768 events | 37.76 / 6.61 | 287.41 / 50.04 | 262.96 / 72.86 |
| Read final token count | 23.30 / 2.11 | 329.24 / 71.00 | 95.50 / 80.33 |
| Read last role | 23.52 / 2.11 | 327.81 / 71.00 | 93.72 / 80.34 |
| Read token count via `--stream` | 23.44 / 2.11 | 310.98 / 2.25 | — |
| Skip 64 MiB prompt | 21.13 / 2.11 | 322.32 / 130.25 | 91.07 / 154.34 |
| Read token count via `--stream` past one 64 MiB string | 20.94 / 2.11 | 323.74 / 130.25 | — |
| 64 MiB prompt length | 22.50 / 2.11 | 404.75 / 130.25 | 93.48 / 154.56 |
| Count 8,192 messages | 23.28 / 2.11 | 330.40 / 71.00 | 94.63 / 80.34 |
| Total tokens with `map` and `add` | 24.21 / 2.36 | 332.96 / 71.25 | 99.08 / 80.32 |
| Total tokens with `sum` | 23.76 / 2.36 | — | — |
| Total tokens with `reduce` | 23.95 / 2.11 | 332.27 / 71.00 | 99.07 / 82.32 |
| Count 100,000 JSONL records | 46.04 / 2.11 | 314.18 / 114.76 | 163.17 / 140.55 |
| Total tool duration with `reduce` | 51.00 / 2.11 | 360.17 / 114.76 | 215.85 / 142.30 |
| Select failed tool calls | 62.95 / 2.11 | 252.91 / 2.25 | 229.80 / 12.28 |
| Filter tool calls by status and duration | 68.52 / 2.11 | 258.12 / 2.25 | 236.93 / 12.32 |
| Find JSONL errors via `--stream-errors` | 3.35 / 2.11 | 20.19 / 2.25 | — |
| Character count via `--stream` for a 64 MiB string | 22.54 / 2.11 | 406.52 / 130.25 | — |
| Match the last path component past a 64 MiB string | 21.16 / 2.11 | 326.20 / 130.25 | — |
| Group 100,000 distinct call IDs | 64.76 / 14.86 | 554.12 / 147.27 | 463.88 / 158.80 |
| Resolve 18,432 out-of-order snapshots | 31.03 / 7.94 | 250.94 / 42.03 | 177.18 / 62.86 |
| Sum token usage across 1,536 turns | 18.75 / 7.11 | 118.25 / 28.50 | 82.31 / 44.80 |
| Find span links and missing parents in 128 traces | 18.07 / 5.11 | 130.35 / 30.50 | 79.22 / 46.79 |
| Measure 4,096 MCP tool attempts | 29.14 / 9.79 | 208.42 / 48.47 | 144.43 / 64.84 |
| Sum latest tokens for 200,000 ordered call IDs | 117.52 / 7.36 | 1188.07 / 337.43 | 826.79 / 268.79 |
| Sum latest tokens for 200,000 shuffled call IDs | 158.62 / 15.36 | 2435.82 / 341.18 | 1275.87 / 270.64 |
| Count 200,000 distinct shuffled call IDs | 122.73 / 11.86 | 2019.79 / 341.17 | 684.48 / 266.81 |
| Sum latest tokens for 100,000 sparse call IDs | 101.17 / 9.11 | 1437.28 / 173.58 | 654.45 / 138.80 |
| Sum latest tokens for 100,000 string call IDs | 141.45 / 12.61 | 1166.73 / 170.53 | 754.61 / 166.82 |
| Sum latest tokens for 100,000 run and call ID pairs | 254.52 / 23.45 | 1699.24 / 201.51 | 883.23 / 216.80 |

## What changed since rjaq 0.6.0

The [span-link query](../examples/ai/otel.jq) uses the same filter as in
0.6.0. A sorted index of borrowed string IDs now serves repeated parent
lookups within a trace. Static projections and single-output predicates in
`map` also avoid repeated evaluator calls. Median time fell **15.3%** from
21.33 to 18.07 ms. Peak RSS fell **26.7%** from 6.97 to 5.11 MiB.

The public queries changed by less than 1% in time. They exercise existing
streaming and field selection paths. Some other queries cost more in
this run. Grouping by status took 55.29 ms versus 52.39 ms, and several
short queries used about 0.24 MiB more RSS. The host is shared, and the
standard, public, scale and large-input suites ran on separate logical
cores with overlapping execution. Small timing differences can vary.

A separate check on CPU 18 alternated the two rjaq binaries on the six
group fixtures for 21 measured runs each after one warmup. The sparse ID
slowdown narrowed from 16.2% (87.03 to 101.17 ms) to 4.1% (85.78 to
89.30 ms). String IDs still took 130.00 ms versus 121.62 ms. The
measurement log labels these extra samples `control`. The tables retain
the original nine-run measurements.

| Workload | rjaq 0.6.0 | rjaq 0.7.0 |
|---|---:|---:|
| Count messages in 3,013 SWE-smith trajectories | 531.71 / 10.03 | 529.03 / 10.27 |
| Group SWE-smith outcomes by model | 356.36 / 2.12 | 357.72 / 2.11 |
| Count turns in 200 BFCL tasks | 5.89 / 2.12 | 5.90 / 2.36 |
| Count errors in 100,000 calls | 48.92 / 2.12 | 47.89 / 2.11 |
| Sum assistant tokens in 8,192 messages | 26.73 / 2.12 | 25.30 / 2.36 |
| Read message count and final token count | 23.91 / 1.87 | 23.95 / 2.11 |
| Read 4 context statistics | 25.58 / 2.12 | 25.09 / 2.36 |
| Count calls by status | 52.39 / 2.12 | 55.29 / 2.11 |
| Summarize 5,000 runs | 64.95 / 4.87 | 67.39 / 5.11 |
| Deduplicate retries in 32,768 events | 39.21 / 6.61 | 37.76 / 6.61 |
| Read final token count | 23.80 / 1.87 | 23.30 / 2.11 |
| Read last role | 23.70 / 1.87 | 23.52 / 2.11 |
| Read token count via `--stream` | 24.04 / 1.87 | 23.44 / 2.11 |
| Skip 64 MiB prompt | 21.30 / 1.87 | 21.13 / 2.11 |
| Read token count via `--stream` past one 64 MiB string | 21.21 / 1.87 | 20.94 / 2.11 |
| 64 MiB prompt length | 22.76 / 1.87 | 22.50 / 2.11 |
| Count 8,192 messages | 23.65 / 1.87 | 23.28 / 2.11 |
| Total tokens with `map` and `add` | 24.30 / 2.12 | 24.21 / 2.36 |
| Total tokens with `sum` | 23.94 / 2.12 | 23.76 / 2.36 |
| Total tokens with `reduce` | 24.43 / 2.12 | 23.95 / 2.11 |
| Count 100,000 JSONL records | 46.42 / 1.87 | 46.04 / 2.11 |
| Total tool duration with `reduce` | 49.57 / 2.12 | 51.00 / 2.11 |
| Select failed tool calls | 64.79 / 2.12 | 62.95 / 2.11 |
| Filter tool calls by status and duration | 71.65 / 2.12 | 68.52 / 2.11 |
| Find JSONL errors via `--stream-errors` | 3.35 / 2.12 | 3.35 / 2.11 |
| Character count via `--stream` for a 64 MiB string | 22.73 / 1.87 | 22.54 / 2.11 |
| Match the last path component past a 64 MiB string | 21.57 / 1.87 | 21.16 / 2.11 |
| Group 100,000 distinct call IDs | 66.12 / 14.87 | 64.76 / 14.86 |
| Resolve 18,432 out-of-order snapshots | 33.39 / 7.45 | 31.03 / 7.94 |
| Sum token usage across 1,536 turns | 20.18 / 6.86 | 18.75 / 7.11 |
| Find span links and missing parents in 128 traces | 21.33 / 6.97 | 18.07 / 5.11 |
| Measure 4,096 MCP tool attempts | 33.33 / 9.55 | 29.14 / 9.79 |
| Sum latest tokens for 200,000 ordered call IDs | 115.53 / 7.12 | 117.52 / 7.36 |
| Sum latest tokens for 200,000 shuffled call IDs | 153.19 / 15.12 | 158.62 / 15.36 |
| Count 200,000 distinct shuffled call IDs | 129.31 / 11.87 | 122.73 / 11.86 |
| Sum latest tokens for 100,000 sparse call IDs | 87.03 / 8.87 | 101.17 / 9.11 |
| Sum latest tokens for 100,000 string call IDs | 133.83 / 12.37 | 141.45 / 12.61 |
| Sum latest tokens for 100,000 run and call ID pairs | 245.71 / 23.21 | 254.52 / 23.45 |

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

## Disk spill

The [scale check](../tests/group_scale.py) interleaves two snapshots of
each call using two deterministic permutations. The newest snapshot
arrives first. Both queries set `--max-groups` to the exact distinct
count. The same trace feeds both releases and a third pass with a 4 MiB
sort buffer. Each cell gives **ms / peak RSS in MiB** over three measured
runs after a warmup on CPU 16. These inputs use a different order from
the randomly shuffled snapshots above.

```sh
for bin in /path/to/rjaq-0.6.0 /path/to/rjaq-0.7.0; do
  taskset -c 16 python3 tests/group_scale.py "$bin" --groups 200000 1000000 --repeat 3
done
taskset -c 16 python3 tests/group_scale.py /path/to/rjaq-0.7.0 \
  --groups 200000 1000000 --repeat 3 --max-group-bytes 4194304
```

| Query | Keys | rjaq 0.6.0 | rjaq 0.7.0 | 0.7.0 with 4 MiB buffer |
|---|---:|---:|---:|---:|
| Distinct count | 200,000 | 136.83 / 11.87 | 162.29 / 11.86 | 431.06 / 7.86 |
| Latest token sum | 200,000 | 183.42 / 15.12 | 196.64 / 15.36 | 640.42 / 8.11 |
| Distinct count | 1,000,000 | 886.76 / 50.12 | 1026.84 / 50.11 | 2476.21 / 7.86 |
| Latest token sum | 1,000,000 | 1072.47 / 65.62 | 1091.49 / 65.86 | 3815.06 / 8.11 |

For 2,000,000 rows the budget reduced peak RSS for the latest token sum
by **87.7%** (65.86 to 8.11 MiB) at **3.50×** the default elapsed time
(1,091.49 to 3,815.06 ms). The default path keeps a compact index and
candidate per key. The [external sort](../src/aggregate/spill.rt) writes
projected rows and merges up to eight runs at a time in stable order.
Extra I/O and decoding cost time. Choose a disk-backed `TMPDIR` with spare
space. A memory-backed filesystem can still consume system memory.

The test checks every answer and peak RSS. These numeric fixtures allow
16 MiB plus either twice the configured buffer or, in default mode, 64 bytes
per key for counts and 96 for sums. The [0.6.0 report](https://github.com/Constantine3/rjaq/blob/v0.6.0/docs/ai-benchmarks.md#scale-with-the-number-of-groups)
also covers ten million keys.

## Single 1 GiB string

Run the separate comparison on a machine with several GiB of free memory
and disk space. It uses the same programs on CPU 20 and medians of five runs.
The input contains a single 1 GiB ASCII string followed by a usage object.
The fixed path and the streaming path return `314`. The streaming character
count returns `1073741824`. All three jq 1.8.2 queries consistently exited
with status 5 and `Token too long` on this input. The script records this
diagnostic separately and excludes failed runs from performance figures.
A dash indicates an unsupported option. Cells show ms / peak RSS in MiB.

```sh
taskset -c 20 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.7.0 \
  --before /path/to/rjaq-0.6.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --large-prompt > large.jsonl
```

| Workload | rjaq 0.7.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Read token count by fixed path | 310.87 / 2.11 | Token too long | 1470.39 / 2586.28 |
| Read token count via `--stream` | 306.62 / 2.11 | Token too long | — |
| Count characters via `--stream` | 328.47 / 2.11 | Token too long | — |

| Workload | rjaq 0.6.0 | rjaq 0.7.0 |
|---|---:|---:|
| Read token count by fixed path | 323.17 / 1.87 | 310.87 / 2.11 |
| Read token count via `--stream` | 310.59 / 1.87 | 306.62 / 2.11 |
| Count characters via `--stream` | 333.00 / 1.87 | 328.47 / 2.11 |

The [release check](../tests/stream_scale.py) also runs five queries under
a 320 MiB virtual address space limit. It requires each to stay below
8 MiB peak RSS. The fixed streaming path, suffix query, character count,
path-only query and error scan each peaked at 2.11 MiB on this run.

```sh
python3 tests/stream_scale.py rjaq
```

## Memory and compatibility limits

`--max-groups N` caps the first streaming group or distinct-count table with
`-s`. `--max-group-bytes N` budgets the sort buffer for projected rows.
Both limits are optional. Input, merge heads, a single group's accumulators, nested
groups, later stages and output can use additional memory. See the
[guide](guide.md#budget-the-grouping-buffer) for selection rules and errors.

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
