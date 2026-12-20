# Measuring rjaq on AI logs

## Reproduce the comparison

Use the Linux x86-64 downloads from [rjaq 0.9.0](https://github.com/Constantine3/rjaq/releases/tag/v0.9.0),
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

For a before-and-after run, also download [rjaq 0.8.0](https://github.com/Constantine3/rjaq/releases/tag/v0.8.0)
and supply it with `--before`. The measurements here used CPU 26 on an
AMD EPYC 9K65. Choose a logical CPU available on your machine.

```sh
taskset -c 26 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.9.0 \
  --before /path/to/rjaq-0.8.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 9 --check-trace > results.jsonl
```

The optional `--check-trace` check requires faster median times than
`--before` for simple and compound trace filters, counting errors and
finding span links. It also flags a slowdown over 10% for the assistant
token sum or the four-field context summary. Run it on a controlled
host with at least three repetitions. Other checks keep their
[earlier baselines](https://github.com/Constantine3/rjaq/blob/v0.8.0/docs/ai-benchmarks.md).

Each invocation reads the same regular file through stdin and uses compact
output. The harness verifies exit status, empty stderr and exact stdout
for every measured sample. It warms up each pair of program and workload once, then
shuffles the order with a fixed seed for each repetition. The timer covers
process launch, parsing, evaluation, writing and waiting for the child.
The peak resident set size comes from GNU time's `%M` in KiB. Each successful
JSONL result contains both medians and all measured samples. The
[measurement log](benchmarks/v0.9.0.jsonl) includes the command arguments,
program versions, logical CPUs and individual time/RSS pairs.

## Public data

The [fixture loader](../scripts/public_data.py) pins both dataset revisions
and verifies SHA-256 before use. Only `--download` fetches missing files.
Once cached, omit that flag to run offline. Allow at least 1 GiB on disk
for the inputs and conversion. Use a virtual environment for DuckDB.

```sh
python3 -m pip install duckdb==1.4.3
taskset -c 24 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.9.0 \
  --before /path/to/rjaq-0.8.0 --jq /path/to/jq-1.8.2 \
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
- The last four rows use three runs on [nested groups and output](#nested-groups-and-output).
  Both rjaq releases received `--max-group-bytes 1048576`. Version 0.9.0
  shares the 1 MiB across live sort and output buffers. Version 0.8.0
  allows 1 MiB per buffer. jq and jaq use their default settings.
- A dash indicates an unsupported filter or option. See separate results for
  [disk spill](#disk-spill) and a [1 GiB string](#single-1-gib-string).

The [chart generator](../scripts/benchmark_charts.py) reads 22 rows from
this table. Run `python3 scripts/benchmark_charts.py` and
`python3 scripts/check-readmes.py` after changing the measurements.

| Workload | rjaq 0.9.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Count messages in 3,013 SWE-smith trajectories | 530.60 / 10.23 | 2252.56 / 593.00 | 1073.16 / 816.62 |
| Group SWE-smith outcomes by model | 354.32 / 2.32 | 2255.34 / 593.25 | 1075.58 / 816.72 |
| Count turns in 200 BFCL tasks | 2.60 / 2.32 | 6.36 / 4.50 | 5.63 / 12.54 |
| Count errors in 100,000 calls | 36.79 / 2.32 | 371.82 / 114.77 | 255.57 / 140.58 |
| Sum assistant tokens in 8,192 messages | 24.28 / 2.32 | 342.72 / 71.25 | 106.18 / 80.33 |
| Read message count and final token count | 23.73 / 2.07 | 331.29 / 71.00 | 96.17 / 80.37 |
| Read 4 context statistics | 24.15 / 2.32 | 336.40 / 71.00 | 105.35 / 82.54 |
| Count calls by status | 41.10 / 2.32 | 473.07 / 127.03 | 214.36 / 160.64 |
| Summarize 5,000 runs | 59.86 / 5.07 | 534.24 / 127.04 | 411.66 / 152.80 |
| Deduplicate retries in 32,768 events | 33.83 / 6.81 | 295.01 / 50.05 | 260.86 / 72.81 |
| Read final token count | 23.60 / 2.07 | 328.48 / 71.00 | 95.56 / 80.33 |
| Read last role | 23.29 / 2.07 | 329.23 / 71.00 | 95.39 / 80.36 |
| Read token count via `--stream` | 23.92 / 2.07 | 309.32 / 2.25 | — |
| Skip 64 MiB prompt | 21.29 / 2.07 | 323.92 / 130.25 | 91.88 / 154.29 |
| Read token count via `--stream` past one 64 MiB string | 21.02 / 2.07 | 325.39 / 130.25 | — |
| 64 MiB prompt length | 22.55 / 2.07 | 405.43 / 130.25 | 93.54 / 154.53 |
| Count 8,192 messages | 23.34 / 2.07 | 329.90 / 71.00 | 94.94 / 80.53 |
| Total tokens with `map` and `add` | 24.13 / 2.32 | 333.44 / 71.25 | 100.35 / 80.32 |
| Total tokens with `sum` | 24.07 / 2.32 | — | — |
| Total tokens with `reduce` | 23.97 / 2.32 | 327.89 / 71.00 | 99.42 / 82.29 |
| Count 100,000 JSONL records | 46.40 / 2.07 | 315.12 / 114.76 | 159.89 / 140.53 |
| Total tool duration with `reduce` | 50.21 / 2.07 | 358.37 / 114.76 | 214.13 / 142.29 |
| Select failed tool calls | 39.33 / 2.32 | 256.14 / 2.25 | 233.25 / 12.31 |
| Filter tool calls by status and duration | 43.21 / 2.32 | 260.13 / 2.25 | 239.21 / 12.32 |
| Find JSONL errors via `--stream-errors` | 3.11 / 2.07 | 20.07 / 2.25 | — |
| Character count via `--stream` for a 64 MiB string | 22.05 / 2.07 | 403.91 / 130.25 | — |
| Match the last path component past a 64 MiB string | 20.76 / 2.07 | 323.40 / 130.25 | — |
| Group 100,000 distinct call IDs | 54.00 / 15.07 | 560.33 / 147.27 | 463.09 / 158.80 |
| Resolve 18,432 out-of-order snapshots | 28.23 / 7.89 | 242.05 / 42.04 | 174.59 / 62.83 |
| Sum token usage across 1,536 turns | 16.85 / 7.02 | 116.11 / 28.50 | 82.25 / 44.77 |
| Find span links and missing parents in 128 traces | 15.35 / 5.07 | 130.30 / 30.50 | 79.41 / 46.79 |
| Measure 4,096 MCP tool attempts | 25.73 / 9.64 | 210.08 / 48.47 | 139.91 / 64.79 |
| Sum latest tokens for 200,000 ordered call IDs | 86.43 / 7.32 | 1176.27 / 337.43 | 813.97 / 268.85 |
| Sum latest tokens for 200,000 shuffled call IDs | 120.72 / 15.32 | 2412.06 / 341.18 | 1264.81 / 270.80 |
| Count 200,000 distinct shuffled call IDs | 99.86 / 12.07 | 1962.10 / 341.16 | 674.31 / 266.80 |
| Sum latest tokens for 100,000 sparse call IDs | 60.30 / 9.07 | 1095.21 / 173.58 | 608.16 / 138.83 |
| Sum latest tokens for 100,000 string call IDs | 72.95 / 12.32 | 1053.29 / 170.53 | 718.53 / 166.78 |
| Sum latest tokens for 100,000 run and call ID pairs | 118.98 / 23.40 | 1518.89 / 201.50 | 840.72 / 216.88 |
| Count distinct IDs in two nested groups | 488.13 / 4.82 | 2745.12 / 321.46 | 1064.50 / 274.79 |
| Emit 200,000 latest call objects | 543.71 / 4.82 | 2979.99 / 408.37 | 1834.88 / 268.64 |
| Emit two nested arrays of 200,000 counts | 562.80 / 5.57 | 3204.31 / 350.53 | 1129.98 / 274.82 |
| Compute three nested statistics and emit token arrays | 770.30 / 6.07 | 5417.05 / 350.54 | 1868.57 / 280.65 |

## What changed since rjaq 0.8.0

[Trace filters](../src/main.rt) can compile a pure predicate once per
input stream and skip evaluation of the projection on rejected records. The
[JSON reader](../src/json.rt) matches common field names in place. It
leaves strings to the decoder, so a large skipped value spanning input
buffers is scanned once. Adjacent [compound keys](../src/aggregate/group_index.rt)
can match a prior trace and span without allocating a new key array.

[Shared accounting](../src/aggregate/spill.rt) charges all active sort
buffers and [staged output](../src/output/stage.rt) against one allowance.
A large sibling sort can release its space to another statistic. Integer
projections for positional queries can go directly to disk, and consecutive
equal integer keys in a distinct count need only one entry per run.

The next tables show **ms / peak RSS in MiB** on the same fixtures.
Trace filters now use about 0.22 MiB more peak RSS. SWE-smith timings
changed by less than 1%. The smaller BFCL fixture took 2.60 ms versus
2.50 ms. Different suites ran on distinct logical CPUs with some overlap
on a shared machine. Small differences can vary with host load.

| Workload | rjaq 0.8.0 | rjaq 0.9.0 |
|---|---:|---:|
| Count messages in 3,013 SWE-smith trajectories | 534.63 / 10.26 | 530.60 / 10.23 |
| Group SWE-smith outcomes by model | 355.92 / 2.10 | 354.32 / 2.32 |
| Count turns in 200 BFCL tasks | 2.50 / 2.35 | 2.60 / 2.32 |
| Count errors in 100,000 calls | 49.27 / 2.10 | 36.79 / 2.32 |
| Sum assistant tokens in 8,192 messages | 25.22 / 2.35 | 24.28 / 2.32 |
| Read message count and final token count | 23.52 / 2.10 | 23.73 / 2.07 |
| Read 4 context statistics | 25.34 / 2.35 | 24.15 / 2.32 |
| Count calls by status | 52.42 / 2.10 | 41.10 / 2.32 |
| Summarize 5,000 runs | 66.63 / 5.10 | 59.86 / 5.07 |
| Deduplicate retries in 32,768 events | 41.69 / 6.60 | 33.83 / 6.81 |
| Read final token count | 23.40 / 2.10 | 23.60 / 2.07 |
| Read last role | 23.14 / 2.10 | 23.29 / 2.07 |
| Read token count via `--stream` | 23.91 / 2.10 | 23.92 / 2.07 |
| Skip 64 MiB prompt | 21.10 / 2.10 | 21.29 / 2.07 |
| Read token count via `--stream` past one 64 MiB string | 21.07 / 2.10 | 21.02 / 2.07 |
| 64 MiB prompt length | 22.50 / 2.10 | 22.55 / 2.07 |
| Count 8,192 messages | 23.25 / 2.10 | 23.34 / 2.07 |
| Total tokens with `map` and `add` | 24.55 / 2.35 | 24.13 / 2.32 |
| Total tokens with `sum` | 24.29 / 2.35 | 24.07 / 2.32 |
| Total tokens with `reduce` | 24.30 / 2.10 | 23.97 / 2.32 |
| Count 100,000 JSONL records | 46.60 / 2.10 | 46.40 / 2.07 |
| Total tool duration with `reduce` | 51.12 / 2.10 | 50.21 / 2.07 |
| Select failed tool calls | 65.43 / 2.10 | 39.33 / 2.32 |
| Filter tool calls by status and duration | 74.21 / 2.10 | 43.21 / 2.32 |
| Find JSONL errors via `--stream-errors` | 3.20 / 2.10 | 3.11 / 2.07 |
| Character count via `--stream` for a 64 MiB string | 22.09 / 2.10 | 22.05 / 2.07 |
| Match the last path component past a 64 MiB string | 20.55 / 2.10 | 20.76 / 2.07 |
| Group 100,000 distinct call IDs | 67.63 / 14.85 | 54.00 / 15.07 |
| Resolve 18,432 out-of-order snapshots | 31.82 / 7.93 | 28.23 / 7.89 |
| Sum token usage across 1,536 turns | 18.87 / 7.09 | 16.85 / 7.02 |
| Find span links and missing parents in 128 traces | 17.96 / 5.10 | 15.35 / 5.07 |
| Measure 4,096 MCP tool attempts | 30.39 / 9.78 | 25.73 / 9.64 |
| Sum latest tokens for 200,000 ordered call IDs | 116.63 / 7.10 | 86.43 / 7.32 |
| Sum latest tokens for 200,000 shuffled call IDs | 154.85 / 15.10 | 120.72 / 15.32 |
| Count 200,000 distinct shuffled call IDs | 127.70 / 11.85 | 99.86 / 12.07 |
| Sum latest tokens for 100,000 sparse call IDs | 76.97 / 8.85 | 60.30 / 9.07 |
| Sum latest tokens for 100,000 string call IDs | 92.82 / 12.10 | 72.95 / 12.32 |
| Sum latest tokens for 100,000 run and call ID pairs | 147.03 / 23.44 | 118.98 / 23.40 |
| Count distinct IDs in two nested groups | 534.34 / 4.85 | 488.13 / 4.82 |
| Emit 200,000 latest call objects | 580.74 / 4.85 | 543.71 / 4.82 |
| Emit two nested arrays of 200,000 counts | 851.78 / 5.60 | 562.80 / 5.57 |
| Compute three nested statistics and emit token arrays | 1098.27 / 8.60 | 770.30 / 6.07 |

### Checking the trace regressions

A separate control on CPU 18 rotates the execution order of the three
rjaq releases on each repetition. After one warmup, each release ran
the four filters 30 times against the same synthetic inputs, checking
each output. See the `control` rows in the [sample log](benchmarks/v0.9.0.jsonl).
The two main tables keep their nine-run medians.

| Workload | rjaq 0.7.0 | rjaq 0.8.0 | rjaq 0.9.0 |
|---|---:|---:|---:|
| Select failed tool calls | 63.14 / 2.11 | 65.45 / 2.10 | 39.44 / 2.32 |
| Filter tool calls by status and duration | 68.42 / 2.11 | 75.22 / 2.10 | 43.49 / 2.32 |
| Find span links and missing parents in 128 traces | 18.17 / 5.11 | 18.66 / 5.10 | 15.57 / 5.07 |
| Count errors in 100,000 calls | 47.52 / 2.11 | 48.59 / 2.10 | 36.21 / 2.32 |

All four medians improved over both 0.7.0 and 0.8.0. Error filtering
fell from 65.45 to 39.44 ms and span lookup from 18.66 to 15.57 ms
compared with 0.8.0. The [previous report](https://github.com/Constantine3/rjaq/blob/v0.8.0/docs/ai-benchmarks.md)
covers the earlier sparse and string ID comparisons.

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

The budget suite uses 400,000 shuffled snapshots from the grouping test.
For each rjaq invocation the harness adds `--max-group-bytes 1048576`.
All four tools receive the same filters, input and compact output request.
The first query counts distinct calls per sequence. The second emits the
latest value for each of 200,000 IDs. The third emits one array of token
counts per sequence. The fourth adds two distinct counts to each array.
Every output byte is compared with an independent Python result. The
harness also checks a 16 MiB median peak RSS ceiling for the current
rjaq binary on these fixtures.

```sh
taskset -c 22 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.9.0 \
  --before /path/to/rjaq-0.8.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 3 --budget-suite > budgets.jsonl
```

```jq
group_by(.seq) | map(unique_by(.call_id) | length)
group_by(.call_id) | map({id:.[0].call_id,tokens:(max_by(.seq)|.tokens)})
group_by(.seq) | map(group_by(.call_id) | map(.[0].tokens))
group_by(.seq) | map({calls:(unique_by(.call_id)|length),sizes:(unique_by(.tokens)|length),tokens:(group_by(.call_id)|map(.[0].tokens))})
```

The fourth query keeps three nested statistics live for each sequence.
With a shared 1 MiB allowance it took 770.30 ms and peaked at 6.07 MiB,
down from 1098.27 ms and 8.60 MiB. A separate untimed run on these
inputs counted 411 temporary file unlinks in 0.9.0 and 414 in 0.8.0
using `strace -c -e unlink,unlinkat`. These counts depend on the run
format, query, input order and budget.

The [CLI tests](../tests/spill.py) also exercise `--no-spill` when
each buffer fits by itself but their combined size exceeds the budget.
They check that a failure leaves no partial output.

## Disk spill

The [scale check](../tests/group_scale.py) interleaves two snapshots per
call using two deterministic permutations. The newest snapshot arrives
first. Both queries set `--max-groups` to the exact distinct count.
The input order differs from the randomly shuffled fixtures above.
Each cell gives **ms / peak RSS in MiB** for three measured runs after one
warmup on CPU 16. The budgeted runs use `--max-group-bytes 4194304`.

```sh
for bin in /path/to/rjaq-0.8.0 /path/to/rjaq-0.9.0; do
  taskset -c 16 python3 tests/group_scale.py "$bin" --groups 200000 1000000 --repeat 3
  taskset -c 16 python3 tests/group_scale.py "$bin" --groups 200000 1000000 \
    --repeat 3 --max-group-bytes 4194304
done
```

| Query | Keys | 0.8.0 default | 0.9.0 default | 0.8.0 with 4 MiB | 0.9.0 with 4 MiB |
|---|---:|---:|---:|---:|---:|
| Distinct count | 200,000 | 136.02 / 11.85 | 106.83 / 12.07 | 204.58 / 6.35 | 183.15 / 6.57 |
| Latest token sum | 200,000 | 171.83 / 15.10 | 132.93 / 15.32 | 239.44 / 6.60 | 229.10 / 6.57 |
| Distinct count | 1,000,000 | 963.82 / 50.10 | 800.15 / 50.32 | 1126.87 / 6.60 | 1000.43 / 6.82 |
| Latest token sum | 1,000,000 | 1393.27 / 65.60 | 942.23 / 65.82 | 1415.60 / 6.85 | 1255.55 / 6.82 |

For one million IDs, the budgeted latest-token sum took **1.26 s**
with **6.82 MiB** peak RSS. The in-memory index finished in 0.94 s
using 65.82 MiB. Prefer the default if the index fits in memory.
Choose a disk-backed `TMPDIR` with space for intermediate runs when
spilling. A memory-backed filesystem can still consume system memory.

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
taskset -c 20 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.9.0 \
  --before /path/to/rjaq-0.8.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --large-prompt > large.jsonl
```

| Workload | rjaq 0.9.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Read token count by fixed path | 305.91 / 2.07 | Token too long | 1466.03 / 2586.28 |
| Read token count via `--stream` | 305.84 / 2.07 | Token too long | — |
| Count characters via `--stream` | 330.17 / 2.07 | Token too long | — |

| Workload | rjaq 0.8.0 | rjaq 0.9.0 |
|---|---:|---:|
| Read token count by fixed path | 308.49 / 2.10 | 305.91 / 2.07 |
| Read token count via `--stream` | 306.58 / 2.10 | 305.84 / 2.07 |
| Count characters via `--stream` | 327.69 / 2.10 | 330.17 / 2.07 |

The [release check](../tests/stream_scale.py) also runs five queries under
a 320 MiB virtual address space limit. It requires each to stay below
8 MiB peak RSS. The fixed streaming path, suffix query, character count,
path-only query and error scan each peaked at 2.07 MiB on this run.

```sh
python3 tests/stream_scale.py rjaq
```

## Memory and compatibility limits

`--max-groups N` counts distinct keys at the first streaming level under
`-s`. `--max-group-bytes N` shares a limit across active sort buffers
and staged output for direct JSON arrays or a final `.[]`. Input, merge
heads, I/O buffers, single-group accumulators, formatting a single
item and later filters may need extra memory. See the
[guide](guide.md#budget-the-grouping-buffer) for scope and errors.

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
