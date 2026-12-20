# Measuring rjaq on AI logs

## Reproduce the comparison

Use the Linux x86-64 downloads from [rjaq 0.10.0](https://github.com/Constantine3/rjaq/releases/tag/v0.10.0),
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

For a before-and-after run, also download [rjaq 0.9.0](https://github.com/Constantine3/rjaq/releases/tag/v0.9.0)
and supply it with `--before`. The measurements here used CPU 26 on an
AMD EPYC 9K65. Choose a logical CPU available on your machine.

```sh
taskset -c 26 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.10.0 \
  --before /path/to/rjaq-0.9.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 9 --check-trace-memory > results.jsonl
```

The optional `--check-trace-memory` check requires lower median peak RSS
for both trace projections than `--before`, with at most a 10% increase
in elapsed time for either. Use a controlled Linux host and at least
three repetitions. See the [previous report](https://github.com/Constantine3/rjaq/blob/v0.9.0/docs/ai-benchmarks.md)
for the earlier timing checks.

Each invocation reads the same regular file through stdin and uses compact
output. The harness verifies exit status, empty stderr and exact stdout
for every measured sample. It warms up each pair of program and workload once, then
shuffles the order with a fixed seed for each repetition. The timer covers
process launch, parsing, evaluation, writing and waiting for the child.
The peak resident set size comes from GNU time's `%M` in KiB. Each successful
JSONL result contains both medians and all measured samples. The
[measurement log](benchmarks/v0.10.0.jsonl) includes the command arguments,
program versions, logical CPUs and individual time/RSS pairs.

## Public data

The [fixture loader](../scripts/public_data.py) pins both dataset revisions
and verifies SHA-256 before use. Only `--download` fetches missing files.
Once cached, omit that flag to run offline. Allow at least 1 GiB on disk
for the inputs and conversion. Use a virtual environment for DuckDB.

```sh
python3 -m pip install duckdb==1.4.3
taskset -c 24 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.10.0 \
  --before /path/to/rjaq-0.9.0 --jq /path/to/jq-1.8.2 \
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

Each cell gives **wall time in ms / peak RSS in MiB**. Lower values are
better. Each metric is a separate median following one warmup.

- The first three rows use five runs on public datasets.
- The next 35 rows use nine runs on synthetic inputs with default settings.
- The last seven rows use three runs on [nested groups and output](#nested-groups-and-output).
  Both rjaq releases received `--max-group-bytes 1048576`. Version 0.10.0
  also charges retained group values, merge buffers and supported later
  stages to that 1 MiB. jq and jaq use their default settings.
- A dash indicates an unsupported filter or option. See separate results for
  [disk spill](#disk-spill) and a [1 GiB string](#single-1-gib-string).

The [chart generator](../scripts/benchmark_charts.py) reads 25 rows from
this table. Run `python3 scripts/benchmark_charts.py` and
`python3 scripts/check-readmes.py` after changing the measurements.

| Workload | rjaq 0.10.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Count messages in 3,013 SWE-smith trajectories | 524.05 / 10.24 | 3009.56 / 593.00 | 1605.90 / 816.61 |
| Group SWE-smith outcomes by model | 356.34 / 2.33 | 2865.86 / 593.25 | 1062.94 / 816.71 |
| Count turns in 200 BFCL tasks | 2.56 / 2.33 | 6.64 / 4.50 | 5.50 / 12.52 |
| Count errors in 100,000 calls | 38.40 / 2.33 | 409.13 / 114.77 | 256.76 / 140.55 |
| Sum assistant tokens in 8,192 messages | 73.41 / 2.33 | 852.90 / 71.00 | 276.31 / 80.33 |
| Read message count and final token count | 24.61 / 2.08 | 401.48 / 71.00 | 102.13 / 80.34 |
| Read 4 context statistics | 24.30 / 2.33 | 336.28 / 71.00 | 104.74 / 82.57 |
| Count calls by status | 59.37 / 2.33 | 529.60 / 127.02 | 235.19 / 160.78 |
| Summarize 5,000 runs | 49.46 / 5.08 | 523.83 / 127.03 | 401.02 / 152.80 |
| Deduplicate retries in 32,768 events | 34.75 / 6.82 | 292.64 / 50.05 | 293.85 / 72.79 |
| Read final token count | 23.75 / 2.08 | 329.16 / 71.00 | 94.49 / 80.33 |
| Read last role | 23.09 / 2.08 | 327.05 / 71.00 | 94.62 / 80.31 |
| Read token count via `--stream` | 23.83 / 2.08 | 307.86 / 2.25 | — |
| Skip 64 MiB prompt | 20.74 / 2.08 | 322.20 / 130.25 | 91.42 / 154.37 |
| Read token count via `--stream` past one 64 MiB string | 20.98 / 2.08 | 323.63 / 130.25 | — |
| 64 MiB prompt length | 22.25 / 2.08 | 404.56 / 130.25 | 93.03 / 154.53 |
| Count 8,192 messages | 23.23 / 2.08 | 328.99 / 71.00 | 94.45 / 80.54 |
| Total tokens with `map` and `add` | 24.65 / 2.33 | 332.66 / 71.25 | 99.96 / 80.32 |
| Total tokens with `sum` | 24.41 / 2.33 | — | — |
| Total tokens with `reduce` | 24.48 / 2.33 | 330.64 / 71.00 | 99.17 / 82.31 |
| Count 100,000 JSONL records | 47.18 / 2.08 | 312.83 / 114.77 | 161.65 / 140.55 |
| Total tool duration with `reduce` | 53.08 / 2.33 | 353.44 / 114.52 | 214.86 / 142.33 |
| Select failed tool calls | 38.99 / 2.08 | 252.31 / 2.25 | 234.21 / 12.32 |
| Filter tool calls by status and duration | 41.73 / 2.08 | 255.14 / 2.25 | 240.38 / 12.33 |
| Find JSONL errors via `--stream-errors` | 3.50 / 2.33 | 20.21 / 2.25 | — |
| Character count via `--stream` for a 64 MiB string | 22.34 / 2.08 | 404.14 / 130.25 | — |
| Match the last path component past a 64 MiB string | 20.88 / 2.08 | 324.46 / 130.25 | — |
| Group 100,000 distinct call IDs | 52.09 / 15.08 | 565.00 / 147.27 | 467.36 / 158.80 |
| Resolve 18,432 out-of-order snapshots | 28.73 / 7.91 | 254.11 / 42.04 | 178.81 / 62.79 |
| Sum token usage across 1,536 turns | 17.28 / 7.04 | 117.13 / 28.50 | 82.58 / 42.81 |
| Find span links and missing parents in 128 traces | 15.73 / 5.08 | 131.90 / 30.50 | 83.88 / 46.83 |
| Measure 4,096 MCP tool attempts | 25.70 / 9.65 | 207.96 / 48.47 | 142.96 / 64.79 |
| Sum latest tokens for 200,000 ordered call IDs | 82.78 / 7.33 | 1161.71 / 337.43 | 831.31 / 268.85 |
| Sum latest tokens for 200,000 shuffled call IDs | 130.81 / 15.33 | 2657.21 / 341.18 | 1343.15 / 270.81 |
| Count 200,000 distinct shuffled call IDs | 94.00 / 12.08 | 2102.01 / 341.17 | 699.47 / 266.79 |
| Sum latest tokens for 100,000 sparse call IDs | 61.14 / 9.08 | 1207.11 / 173.58 | 629.58 / 138.79 |
| Sum latest tokens for 100,000 string call IDs | 78.58 / 12.33 | 1129.17 / 170.53 | 755.72 / 166.84 |
| Sum latest tokens for 100,000 run and call ID pairs | 149.84 / 23.67 | 1619.93 / 201.50 | 889.84 / 216.81 |
| Count distinct IDs in two nested groups | 528.97 / 4.83 | 3008.95 / 321.46 | 1053.92 / 274.85 |
| Emit 200,000 latest call objects | 320.45 / 3.83 | 2836.08 / 408.37 | 1815.19 / 268.82 |
| Emit two nested arrays of 200,000 counts | 606.24 / 5.58 | 3200.55 / 350.53 | 1137.22 / 274.81 |
| Sum tokens after projecting 200,000 call objects | 298.92 / 3.83 | 2857.77 / 412.38 | 1822.51 / 268.82 |
| Group 200,000 calls again by latest token count | 340.62 / 3.83 | 3060.53 / 341.18 | 1288.70 / 270.86 |
| Join 2,048 response chunks into one 16 MiB string | 56.41 / 9.71 | 229.66 / 43.00 | 44.34 / 64.81 |
| Compute three nested statistics and emit token arrays | 845.72 / 6.83 | 5100.46 / 350.54 | 1889.17 / 280.65 |

## What changed since rjaq 0.9.0

[Trace selection](../src/main.rt) now evaluates the predicate and a
fixed projection directly. A type error replays that record in the regular
interpreter. For 100,000 tool calls the median peak RSS went from
2.32 to 2.08 MiB and elapsed time from 39.04 to 38.99 ms.
The compound filter went from 2.32 to 2.08 MiB.
A separate [30-run comparison](#checking-the-trace-regressions) includes
0.8.0 as a memory reference.

[Grouped pipelines](../src/aggregate/pipeline.rt) can feed one result at
a time into a second grouping or fold. An integer ID, rank and winning
value can share a compact spill record. For 200,000 projected call
objects followed by a token sum, RSS went from 75.75 to 3.83 MiB
and time from 514.74 to 298.92 ms. Grouping again by token
count changed RSS from 19.82 to 3.83 MiB and time from
272.50 to 340.62 ms. The second grouping can require another external
sort. The [spill counters](#nested-groups-and-output) show the cost of
extra passes. The two nested arrays took 606.24 ms versus 561.07 ms.
Computing three nested statistics together took 845.72 ms at 6.83 MiB,
up from 772.41 ms at 6.07 MiB. A shared buffer limit still leaves other
allocations in RSS.

On public inputs, SWE-smith message counting took 524.05 ms versus
544.74 ms. Grouping outcomes took 356.34 ms versus 351.16 ms. BFCL
turn counting stayed within 0.02 ms of the previous release.
The 1 GiB fixed path was slower at 351.78 ms versus 310.75 ms.
The 1 GiB streaming path and character count changed by less than 1%.

The tables use **ms / peak RSS in MiB**. Suites ran on distinct logical
CPUs with some overlap on a shared host. The seven budget cases were
rerun together after adding the response test. Their table uses that
complete run. Short queries are sensitive to
process startup and host load. Compare versions within each row.

| Workload | rjaq 0.9.0 | rjaq 0.10.0 |
|---|---:|---:|
| Count messages in 3,013 SWE-smith trajectories | 544.74 / 10.23 | 524.05 / 10.24 |
| Group SWE-smith outcomes by model | 351.16 / 2.32 | 356.34 / 2.33 |
| Count turns in 200 BFCL tasks | 2.57 / 2.32 | 2.56 / 2.33 |
| Count errors in 100,000 calls | 37.07 / 2.32 | 38.40 / 2.33 |
| Sum assistant tokens in 8,192 messages | 72.93 / 2.32 | 73.41 / 2.33 |
| Read message count and final token count | 23.81 / 2.07 | 24.61 / 2.08 |
| Read 4 context statistics | 24.07 / 2.32 | 24.30 / 2.33 |
| Count calls by status | 60.72 / 2.32 | 59.37 / 2.33 |
| Summarize 5,000 runs | 52.05 / 5.07 | 49.46 / 5.08 |
| Deduplicate retries in 32,768 events | 33.96 / 6.81 | 34.75 / 6.82 |
| Read final token count | 23.31 / 2.07 | 23.75 / 2.08 |
| Read last role | 23.21 / 2.07 | 23.09 / 2.08 |
| Read token count via `--stream` | 23.61 / 2.07 | 23.83 / 2.08 |
| Skip 64 MiB prompt | 21.04 / 2.07 | 20.74 / 2.08 |
| Read token count via `--stream` past one 64 MiB string | 21.03 / 2.07 | 20.98 / 2.08 |
| 64 MiB prompt length | 22.38 / 2.07 | 22.25 / 2.08 |
| Count 8,192 messages | 23.35 / 2.07 | 23.23 / 2.08 |
| Total tokens with `map` and `add` | 24.16 / 2.32 | 24.65 / 2.33 |
| Total tokens with `sum` | 24.11 / 2.32 | 24.41 / 2.33 |
| Total tokens with `reduce` | 24.11 / 2.32 | 24.48 / 2.33 |
| Count 100,000 JSONL records | 46.24 / 2.07 | 47.18 / 2.08 |
| Total tool duration with `reduce` | 50.29 / 2.07 | 53.08 / 2.33 |
| Select failed tool calls | 39.04 / 2.32 | 38.99 / 2.08 |
| Filter tool calls by status and duration | 42.15 / 2.32 | 41.73 / 2.08 |
| Find JSONL errors via `--stream-errors` | 3.44 / 2.07 | 3.50 / 2.33 |
| Character count via `--stream` for a 64 MiB string | 22.46 / 2.07 | 22.34 / 2.08 |
| Match the last path component past a 64 MiB string | 20.88 / 2.07 | 20.88 / 2.08 |
| Group 100,000 distinct call IDs | 52.25 / 15.07 | 52.09 / 15.08 |
| Resolve 18,432 out-of-order snapshots | 28.29 / 7.89 | 28.73 / 7.91 |
| Sum token usage across 1,536 turns | 17.29 / 7.02 | 17.28 / 7.04 |
| Find span links and missing parents in 128 traces | 15.39 / 5.07 | 15.73 / 5.08 |
| Measure 4,096 MCP tool attempts | 25.83 / 9.64 | 25.70 / 9.65 |
| Sum latest tokens for 200,000 ordered call IDs | 86.50 / 7.32 | 82.78 / 7.33 |
| Sum latest tokens for 200,000 shuffled call IDs | 145.00 / 15.32 | 130.81 / 15.33 |
| Count 200,000 distinct shuffled call IDs | 96.92 / 12.07 | 94.00 / 12.08 |
| Sum latest tokens for 100,000 sparse call IDs | 63.37 / 9.07 | 61.14 / 9.08 |
| Sum latest tokens for 100,000 string call IDs | 78.61 / 12.32 | 78.58 / 12.33 |
| Sum latest tokens for 100,000 run and call ID pairs | 149.02 / 23.40 | 149.84 / 23.67 |
| Count distinct IDs in two nested groups | 531.58 / 4.82 | 528.97 / 4.83 |
| Emit 200,000 latest call objects | 537.35 / 4.82 | 320.45 / 3.83 |
| Emit two nested arrays of 200,000 counts | 561.07 / 5.57 | 606.24 / 5.58 |
| Sum tokens after projecting 200,000 call objects | 514.74 / 75.75 | 298.92 / 3.83 |
| Group 200,000 calls again by latest token count | 272.50 / 19.82 | 340.62 / 3.83 |
| Join 2,048 response chunks into one 16 MiB string | 62.69 / 40.25 | 56.41 / 9.71 |
| Compute three nested statistics and emit token arrays | 772.41 / 6.07 | 845.72 / 6.83 |

### Checking the trace regressions

A separate control on CPU 18 rotates the execution order of the three
rjaq releases on each repetition. After one warmup, each release ran
the four filters 30 times against the same synthetic inputs, checking
each output. See the `control` rows in the [sample log](benchmarks/v0.10.0.jsonl).
The main tables keep their nine-run medians.

| Workload | rjaq 0.8.0 | rjaq 0.9.0 | rjaq 0.10.0 |
|---|---:|---:|---:|
| Select failed tool calls | 66.63 / 2.10 | 39.88 / 2.32 | 39.97 / 2.08 |
| Filter tool calls by status and duration | 76.33 / 2.10 | 43.63 / 2.32 | 43.51 / 2.08 |
| Find span links and missing parents in 128 traces | 31.62 / 5.10 | 25.90 / 5.07 | 25.86 / 5.08 |
| Count errors in 100,000 calls | 52.64 / 2.10 | 37.84 / 2.32 | 40.22 / 2.33 |

Across the 30 repetitions, peak RSS for the simple projection went from
2.32 to 2.08 MiB and time from 39.88 to 39.97 ms
compared with 0.9.0. The status and duration projection went from
2.32 to 2.08 MiB and 43.63 to 43.51 ms.
Error counting and span lookup exercise different paths.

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

## Nested groups and output

Six budget queries use 400,000 shuffled snapshots from the grouping test.
For each rjaq invocation the harness adds `--max-group-bytes 1048576`.
All four tools receive the same filters, input and compact output request.
The first query counts distinct calls per sequence. The second emits the
latest value for each of 200,000 IDs. The third emits one array of token
counts per sequence. The fourth sums the projected objects' token
counts. The fifth groups the latest counts again to produce a histogram.
The sixth joins 2,048 text deltas of 8 KiB each for one model response,
using a separate JSONL file. The seventh adds two distinct counts
alongside each nested array.
Every output byte is compared with an independent Python result. The
harness also checks a 16 MiB median peak RSS ceiling for the current
rjaq binary on these fixtures.

```sh
taskset -c 22 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.10.0 \
  --before /path/to/rjaq-0.9.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 3 --budget-suite --budget-stats > budgets.jsonl
```

```jq
group_by(.seq) | map(unique_by(.call_id) | length)
group_by(.call_id) | map({id:.[0].call_id,tokens:(max_by(.seq)|.tokens)})
group_by(.seq) | map(group_by(.call_id) | map(.[0].tokens))
group_by(.call_id) | map({id:.[0].call_id,tokens:(max_by(.seq)|.tokens)}) | map(.tokens) | add
group_by(.call_id) | map(max_by(.seq)|.tokens) | group_by(.) | map(length)
group_by(.run) | map(map(.delta) | add)
group_by(.seq) | map({calls:(unique_by(.call_id)|length),sizes:(unique_by(.tokens)|length),tokens:(group_by(.call_id)|map(.[0].tokens))})
```

The harness runs `--group-stats` once more outside the timer for each
0.10.0 query. It verifies identical stdout and checks the budget. All
sizes below are bytes. Spill traffic includes intermediate writes and
temporary output. Passes count the deepest chain of merges. The last
column counts bytes written to stdout. Independent peaks occur at
different times, so adding the columns can overstate memory use.

| Query | Shared peak | Spilled | Passes | Merge peak | Accumulator peak | Pipeline peak | Output peak | Stdout |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| nested distinct | 1,048,556 | 45,694,690 | 3 | 122,896 | 0 | 0 | 32,768 | 16 |
| output objects | 1,048,576 | 23,680,167 | 2 | 73,760 | 0 | 0 | 991,232 | 5,072,892 |
| nested arrays | 1,048,564 | 67,353,267 | 3 | 98,336 | 0 | 0 | 786,432 | 984,006 |
| pipeline fold | 1,048,546 | 18,607,275 | 2 | 73,760 | 0 | 0 | 0 | 9 |
| regroup | 1,048,570 | 22,285,066 | 2 | 131,088 | 0 | 991,224 | 640 | 502 |
| response chunks | 1,045,327 | 46,351,755 | 2 | 73,744 | 524,288 | 0 | 32,768 | 16,777,221 |
| shared budget | 1,048,568 | 79,590,686 | 3 | 98,336 | 0 | 0 | 524,288 | 984,080 |

The response query joins 16 MiB of text under a 1 MiB shared allowance.
The completed string prefixes move to staged output as the accumulator
grows. Peak RSS and execution time include formatting all output bytes.
jaq completed this case in 44.34 ms at 64.81 MiB, compared with
56.41 ms at 9.71 MiB for rjaq. The [response scale check](../tests/group_response.py)
also verifies a 384 MiB response byte for byte under a 320 MiB virtual
address space limit. Allow several GiB of disk space in `TMPDIR`.

```sh
python3 tests/group_response.py rjaq
```

The integer accumulators use fixed storage, so their variable-size
peak is zero. Scalar output can bypass staging. A spilled array uses an
output copy buffer even when the final result is short. The
[CLI tests](../tests/spill.py) cover growing string and array sums,
indivisible objects, tight budgets, failed writes, wide keys and late
errors. They also verify exact spill traffic and merge depth on small runs.

## Disk spill

The [scale check](../tests/group_scale.py) interleaves two snapshots per
call using two deterministic permutations. The newest snapshot arrives
first. Both queries set `--max-groups` to the exact distinct count.
The input order differs from the randomly shuffled fixtures above.
Each cell gives **ms / peak RSS in MiB** for three measured runs after one
warmup on CPU 16. The budgeted runs use `--max-group-bytes 4194304`.

```sh
for bin in /path/to/rjaq-0.9.0 /path/to/rjaq-0.10.0; do
  taskset -c 16 python3 tests/group_scale.py "$bin" --groups 200000 1000000 --repeat 3
  taskset -c 16 python3 tests/group_scale.py "$bin" --groups 200000 1000000 \
    --repeat 3 --max-group-bytes 4194304
done
```

| Query | Keys | 0.9.0 default | 0.10.0 default | 0.9.0 with 4 MiB | 0.10.0 with 4 MiB |
|---|---:|---:|---:|---:|---:|
| Distinct count | 200,000 | 107.93 / 12.07 | 119.37 / 12.08 | 176.12 / 6.57 | 189.54 / 6.58 |
| Latest token sum | 200,000 | 148.12 / 15.32 | 155.71 / 15.33 | 224.13 / 6.57 | 284.12 / 6.58 |
| Distinct count | 1,000,000 | 776.94 / 50.32 | 802.85 / 50.33 | 1119.72 / 6.82 | 1368.68 / 6.83 |
| Latest token sum | 1,000,000 | 1007.56 / 65.82 | 976.30 / 65.83 | 1263.92 / 6.82 | 1284.39 / 6.83 |

For one million IDs, the budgeted latest-token sum took **1.28 s**
with **6.83 MiB** peak RSS. The default index finished in
0.98 s using 65.83 MiB. Choose a disk-backed
`TMPDIR` with space for the runs when spilling. A memory-backed filesystem
can still consume system memory.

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
taskset -c 20 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.10.0 \
  --before /path/to/rjaq-0.9.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --large-prompt > large.jsonl
```

| Workload | rjaq 0.10.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Read token count by fixed path | 351.78 / 2.08 | Token too long | 1548.16 / 2586.29 |
| Read token count via `--stream` | 303.82 / 2.08 | Token too long | — |
| Count characters via `--stream` | 325.17 / 2.08 | Token too long | — |

| Workload | rjaq 0.9.0 | rjaq 0.10.0 |
|---|---:|---:|
| Read token count by fixed path | 310.75 / 2.07 | 351.78 / 2.08 |
| Read token count via `--stream` | 302.93 / 2.07 | 303.82 / 2.08 |
| Count characters via `--stream` | 326.29 / 2.07 | 325.17 / 2.08 |

The [release check](../tests/stream_scale.py) also runs five queries under
a 320 MiB virtual address space limit. It requires each to stay below
8 MiB peak RSS. The fixed streaming path, suffix query, character count,
path-only query and error scan peaked between 2.08 and 2.12 MiB across two checks.

```sh
python3 tests/stream_scale.py rjaq
```

## Memory and compatibility limits

`--max-groups N` counts distinct keys at the first streaming level under
`-s`. `--max-group-bytes N` shares a limit across active sort buffers,
variable-size accumulator state, merge buffers, supported later stages
and staged JSON output. The current record, scratch space, diagnostics,
fixed control structures and whole-array evaluation can raise RSS above
the allowance. `--group-stats` reports when an array is materialized.
See the [guide](guide.md#budget-the-grouping-buffer) for scope and errors.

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
