# Measuring rjaq on AI logs

## Reproduce the comparison

Use the Linux x86-64 downloads from [rjaq 0.8.0](https://github.com/Constantine3/rjaq/releases/tag/v0.8.0),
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

For a before-and-after run, also download [rjaq 0.7.0](https://github.com/Constantine3/rjaq/releases/tag/v0.7.0)
and supply it with `--before`. The measurements here used CPU 28 on an
AMD EPYC 9K65. Choose a logical CPU available on your machine.

```sh
taskset -c 28 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.8.0 \
  --before /path/to/rjaq-0.7.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 9 --check-ids > results.jsonl
```

The optional `--check-ids` check requires lower median time for sparse numeric
and string IDs than `--before`. Run it on a
controlled host with at least three repetitions. The other checks keep
their [earlier baselines](https://github.com/Constantine3/rjaq/blob/v0.7.0/docs/ai-benchmarks.md).

Each invocation reads the same regular file through stdin and uses compact
output. The harness verifies exit status, empty stderr and exact stdout
for every measured sample. It warms up each pair of program and workload once, then
shuffles the order with a fixed seed for each repetition. The timer covers
process launch, parsing, evaluation, writing and waiting for the child.
The peak resident set size comes from GNU time's `%M` in KiB. Each successful
JSONL result contains both medians and all measured samples. The
[measurement log](benchmarks/v0.8.0.jsonl) includes the command arguments,
program versions, logical CPUs and individual time/RSS pairs.

## Public data

The [fixture loader](../scripts/public_data.py) pins both dataset revisions
and verifies SHA-256 before use. Only `--download` fetches missing files.
Once cached, omit that flag to run offline. Allow at least 1 GiB on disk
for the inputs and conversion. Use a virtual environment for DuckDB.

```sh
python3 -m pip install duckdb==1.4.3
taskset -c 24 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.8.0 \
  --before /path/to/rjaq-0.7.0 --jq /path/to/jq-1.8.2 \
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

Each cell gives **wall time in ms / peak RSS in MiB**. Read smaller
numbers as lower costs. Each metric is a separate median after one warmup.

- The first three rows use five measured runs on the public datasets.
- The next 35 rows use nine runs on synthetic inputs with default settings.
- The last three rows use three runs on [nested groups and output](#nested-groups-and-output).
  Both rjaq versions have 1 MiB per buffer. jq and jaq use their default settings.
- A dash indicates an unsupported filter or option. See separate results for
  [disk spill](#disk-spill) and a [1 GiB string](#single-1-gib-string).

The [chart generator](../scripts/benchmark_charts.py) reads 18 rows from this
table. Run `python3 scripts/benchmark_charts.py` and
`python3 scripts/check-readmes.py` after changing the measurements.

| Workload | rjaq 0.8.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Count messages in 3,013 SWE-smith trajectories | 536.88 / 10.26 | 2286.49 / 593.00 | 1077.97 / 816.46 |
| Group SWE-smith outcomes by model | 358.89 / 2.10 | 2268.59 / 593.25 | 1069.65 / 816.87 |
| Count turns in 200 BFCL tasks | 2.51 / 2.35 | 6.25 / 4.50 | 5.34 / 12.56 |
| Count errors in 100,000 calls | 48.36 / 2.10 | 366.40 / 114.77 | 249.05 / 140.57 |
| Sum assistant tokens in 8,192 messages | 25.49 / 2.35 | 334.32 / 71.25 | 105.70 / 80.34 |
| Read message count and final token count | 24.48 / 2.10 | 347.11 / 71.00 | 98.94 / 80.54 |
| Read 4 context statistics | 25.62 / 2.35 | 341.26 / 71.00 | 106.23 / 82.61 |
| Count calls by status | 53.17 / 2.10 | 475.59 / 127.02 | 218.84 / 160.83 |
| Summarize 5,000 runs | 67.12 / 5.10 | 570.69 / 127.03 | 405.25 / 152.78 |
| Deduplicate retries in 32,768 events | 41.00 / 6.59 | 294.95 / 50.04 | 262.83 / 72.77 |
| Read final token count | 23.36 / 2.10 | 329.16 / 71.00 | 94.99 / 80.31 |
| Read last role | 23.43 / 2.10 | 329.09 / 71.00 | 94.66 / 80.32 |
| Read token count via `--stream` | 23.83 / 2.10 | 308.37 / 2.25 | — |
| Skip 64 MiB prompt | 21.01 / 2.10 | 322.25 / 130.25 | 91.22 / 154.33 |
| Read token count via `--stream` past one 64 MiB string | 20.76 / 2.10 | 325.31 / 130.25 | — |
| 64 MiB prompt length | 22.43 / 2.10 | 406.61 / 130.25 | 95.43 / 154.54 |
| Count 8,192 messages | 23.20 / 2.10 | 327.62 / 71.00 | 94.79 / 80.53 |
| Total tokens with `map` and `add` | 24.28 / 2.35 | 331.96 / 71.25 | 99.09 / 80.36 |
| Total tokens with `sum` | 23.84 / 2.35 | — | — |
| Total tokens with `reduce` | 24.29 / 2.10 | 334.06 / 71.00 | 99.61 / 82.30 |
| Count 100,000 JSONL records | 46.71 / 2.10 | 315.61 / 114.76 | 162.24 / 140.57 |
| Total tool duration with `reduce` | 51.10 / 2.10 | 359.46 / 114.76 | 215.13 / 142.36 |
| Select failed tool calls | 67.21 / 2.10 | 252.65 / 2.25 | 230.74 / 12.33 |
| Filter tool calls by status and duration | 73.95 / 2.10 | 258.47 / 2.25 | 237.51 / 12.32 |
| Find JSONL errors via `--stream-errors` | 3.44 / 2.10 | 20.04 / 2.25 | — |
| Character count via `--stream` for a 64 MiB string | 22.20 / 2.10 | 404.63 / 130.25 | — |
| Match the last path component past a 64 MiB string | 20.88 / 2.10 | 322.75 / 130.25 | — |
| Group 100,000 distinct call IDs | 67.49 / 14.85 | 558.09 / 147.27 | 462.82 / 158.84 |
| Resolve 18,432 out-of-order snapshots | 32.35 / 7.93 | 239.75 / 42.03 | 173.91 / 62.79 |
| Sum token usage across 1,536 turns | 19.07 / 7.09 | 116.31 / 28.50 | 81.43 / 44.84 |
| Find span links and missing parents in 128 traces | 18.48 / 5.10 | 129.79 / 30.50 | 79.55 / 46.84 |
| Measure 4,096 MCP tool attempts | 30.47 / 9.78 | 206.82 / 48.47 | 141.35 / 64.82 |
| Sum latest tokens for 200,000 ordered call IDs | 116.97 / 7.10 | 1155.27 / 337.43 | 822.20 / 268.82 |
| Sum latest tokens for 200,000 shuffled call IDs | 159.95 / 15.10 | 2411.76 / 341.18 | 1259.45 / 270.65 |
| Count 200,000 distinct shuffled call IDs | 127.69 / 11.85 | 1977.42 / 341.16 | 676.41 / 266.86 |
| Sum latest tokens for 100,000 sparse call IDs | 80.37 / 8.85 | 1107.78 / 173.59 | 611.06 / 138.80 |
| Sum latest tokens for 100,000 string call IDs | 98.79 / 12.10 | 1075.09 / 170.53 | 727.83 / 166.85 |
| Sum latest tokens for 100,000 run and call ID pairs | 154.62 / 23.44 | 1517.38 / 201.50 | 845.22 / 216.85 |
| Count distinct IDs in two nested groups | 522.13 / 4.85 | 2797.90 / 321.46 | 1076.39 / 274.81 |
| Emit 200,000 latest call objects | 574.45 / 4.85 | 2901.22 / 408.37 | 1804.65 / 268.62 |
| Emit two nested arrays of 200,000 counts | 838.36 / 5.60 | 3018.76 / 350.53 | 1136.31 / 274.63 |

## What changed since rjaq 0.7.0

The [spill format](../src/aggregate/spill.rt) stores integer keys and
rank/value pairs directly. Distinct counts need only keys. Intermediate
merges forward encoded records without decoding the full row. Each nested
group sorts its own input. [Staged JSON output](../src/output/stage.rt)
keeps a large result array off the heap and delays writing to the caller
until all groups succeed.

The default path keeps homogeneous strings in a dedicated table.
Large sparse integer and short fixed-width string keys can use bytewise
radix passes. A final exact integer sum over selected snapshots can skip
key sorting. Floats, mixed results and projection errors retain key order.

The following tables show **ms / peak RSS in MiB**. Both rjaq versions
used the same fixtures as above. SWE-smith timings changed by less than
2%. Filtering failed calls took 67.21 ms versus 63.76 ms and the span-link
query took 18.48 ms versus 17.59 ms. This shared host ran suites on
different logical cores with some overlap. Small changes can vary with
load. The individual measurements include both faster and slower samples.

| Workload | rjaq 0.7.0 | rjaq 0.8.0 |
|---|---:|---:|
| Count messages in 3,013 SWE-smith trajectories | 528.12 / 10.27 | 536.88 / 10.26 |
| Group SWE-smith outcomes by model | 354.10 / 2.11 | 358.89 / 2.10 |
| Count turns in 200 BFCL tasks | 2.58 / 2.36 | 2.51 / 2.35 |
| Count errors in 100,000 calls | 47.58 / 2.11 | 48.36 / 2.10 |
| Sum assistant tokens in 8,192 messages | 25.13 / 2.36 | 25.49 / 2.35 |
| Read message count and final token count | 24.36 / 2.11 | 24.48 / 2.10 |
| Read 4 context statistics | 25.12 / 2.36 | 25.62 / 2.35 |
| Count calls by status | 55.79 / 2.11 | 53.17 / 2.10 |
| Summarize 5,000 runs | 116.47 / 5.11 | 67.12 / 5.10 |
| Deduplicate retries in 32,768 events | 39.38 / 6.61 | 41.00 / 6.59 |
| Read final token count | 23.35 / 2.11 | 23.36 / 2.10 |
| Read last role | 23.27 / 2.11 | 23.43 / 2.10 |
| Read token count via `--stream` | 23.69 / 2.11 | 23.83 / 2.10 |
| Skip 64 MiB prompt | 21.27 / 2.11 | 21.01 / 2.10 |
| Read token count via `--stream` past one 64 MiB string | 21.07 / 2.11 | 20.76 / 2.10 |
| 64 MiB prompt length | 22.64 / 2.11 | 22.43 / 2.10 |
| Count 8,192 messages | 23.32 / 2.11 | 23.20 / 2.10 |
| Total tokens with `map` and `add` | 24.18 / 2.36 | 24.28 / 2.35 |
| Total tokens with `sum` | 24.02 / 2.36 | 23.84 / 2.35 |
| Total tokens with `reduce` | 24.41 / 2.11 | 24.29 / 2.10 |
| Count 100,000 JSONL records | 45.87 / 2.11 | 46.71 / 2.10 |
| Total tool duration with `reduce` | 50.69 / 2.11 | 51.10 / 2.10 |
| Select failed tool calls | 63.76 / 2.11 | 67.21 / 2.10 |
| Filter tool calls by status and duration | 68.76 / 2.11 | 73.95 / 2.10 |
| Find JSONL errors via `--stream-errors` | 3.45 / 2.11 | 3.44 / 2.10 |
| Character count via `--stream` for a 64 MiB string | 22.33 / 2.11 | 22.20 / 2.10 |
| Match the last path component past a 64 MiB string | 20.76 / 2.11 | 20.88 / 2.10 |
| Group 100,000 distinct call IDs | 64.71 / 14.86 | 67.49 / 14.85 |
| Resolve 18,432 out-of-order snapshots | 31.22 / 7.94 | 32.35 / 7.93 |
| Sum token usage across 1,536 turns | 18.58 / 7.11 | 19.07 / 7.09 |
| Find span links and missing parents in 128 traces | 17.59 / 5.11 | 18.48 / 5.10 |
| Measure 4,096 MCP tool attempts | 29.42 / 9.79 | 30.47 / 9.78 |
| Sum latest tokens for 200,000 ordered call IDs | 116.86 / 7.36 | 116.97 / 7.10 |
| Sum latest tokens for 200,000 shuffled call IDs | 156.03 / 15.36 | 159.95 / 15.10 |
| Count 200,000 distinct shuffled call IDs | 123.27 / 11.86 | 127.69 / 11.85 |
| Sum latest tokens for 100,000 sparse call IDs | 83.90 / 9.11 | 80.37 / 8.85 |
| Sum latest tokens for 100,000 string call IDs | 126.51 / 12.61 | 98.79 / 12.10 |
| Sum latest tokens for 100,000 run and call ID pairs | 192.37 / 23.45 | 154.62 / 23.44 |
| Count distinct IDs in two nested groups | 612.67 / 13.61 | 522.13 / 4.85 |
| Emit 200,000 latest call objects | 797.22 / 74.32 | 574.45 / 4.85 |
| Emit two nested arrays of 200,000 counts | 813.45 / 90.67 | 838.36 / 5.60 |

### Check against the earlier ID regression

A separate run rotated the order of rjaq 0.6.0, 0.7.0 and 0.8.0 on CPU 24.
Each ran the same three filters 30 times after a warmup. The log records
these results under `ids`. The `control` samples alternate 0.7.0 and 0.8.0
for 21 runs of all six ID workloads on CPU 18. The main tables keep their
original nine-run figures.

| Workload | rjaq 0.6.0 | rjaq 0.7.0 | rjaq 0.8.0 |
|---|---:|---:|---:|
| Sum latest tokens for 200,000 shuffled call IDs | 155.24 / 15.12 | 155.61 / 15.36 | 156.46 / 15.10 |
| Sum latest tokens for 100,000 sparse call IDs | 81.42 / 8.87 | 82.04 / 9.11 | 77.48 / 8.85 |
| Sum latest tokens for 100,000 string call IDs | 121.69 / 12.37 | 127.03 / 12.61 | 96.80 / 12.10 |

Sparse and string IDs took 5.6% and 23.8% less time than 0.7.0
respectively in the three-way run. Both also finished faster than 0.6.0.
The shuffled numeric control took 156.46 ms versus 155.61 ms in 0.7.0.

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
The queries count distinct calls per sequence, emit the latest value
for each of 200,000 IDs, then emit two arrays of token counts by sequence.
Every output byte is compared with an independent Python result. The
harness also checks a 16 MiB median peak RSS ceiling for the current
rjaq binary on these fixtures.

```sh
taskset -c 22 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.8.0 \
  --before /path/to/rjaq-0.7.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 3 --budget-suite > budgets.jsonl
```

```jq
group_by(.seq) | map(unique_by(.call_id) | length)
group_by(.call_id) | map({id:.[0].call_id,tokens:(max_by(.seq)|.tokens)})
group_by(.seq) | map(group_by(.call_id) | map(.[0].tokens))
```

The second query reduced peak RSS from 74.32 to 4.85 MiB and elapsed
time from 797.22 to 574.45 ms. For the nested arrays, RSS fell from
90.67 to 5.60 MiB. The extra sorting and disk I/O increased elapsed time
by 3.1% from 813.45 to 838.36 ms.

## Disk spill

The [scale check](../tests/group_scale.py) interleaves two snapshots per
call using two deterministic permutations. The newest snapshot arrives
first. Both queries set `--max-groups` to the exact distinct count.
The input order differs from the randomly shuffled fixtures above.
Each cell gives **ms / peak RSS in MiB** for three measured runs after one
warmup on CPU 16. The budgeted runs use 4 MiB per buffer.

```sh
for bin in /path/to/rjaq-0.7.0 /path/to/rjaq-0.8.0; do
  taskset -c 16 python3 tests/group_scale.py "$bin" --groups 200000 1000000 --repeat 3
  taskset -c 16 python3 tests/group_scale.py "$bin" --groups 200000 1000000 \
    --repeat 3 --max-group-bytes 4194304
done
```

| Query | Keys | 0.7.0 default | 0.8.0 default | 0.7.0 with 4 MiB | 0.8.0 with 4 MiB |
|---|---:|---:|---:|---:|---:|
| Distinct count | 200,000 | 123.13 / 11.86 | 134.98 / 11.85 | 425.67 / 7.86 | 197.53 / 6.35 |
| Latest token sum | 200,000 | 162.19 / 15.36 | 180.98 / 15.10 | 729.23 / 8.11 | 239.88 / 6.60 |
| Distinct count | 1,000,000 | 891.98 / 50.11 | 938.02 / 50.10 | 2462.97 / 7.86 | 1183.62 / 6.60 |
| Latest token sum | 1,000,000 | 1076.78 / 65.86 | 1129.54 / 65.60 | 3828.66 / 8.11 | 1410.05 / 6.85 |

For one million IDs the budgeted sum took **1.41 s**, down from **3.83 s**
in 0.7.0. Budgeted peak RSS dropped from 8.11 to 6.85 MiB. The 0.8.0 default
used 65.60 MiB and finished in 1.13 s. Its 0.7.0 counterpart took 1.08 s.
Prefer the default when the compact index fits in available memory.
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
taskset -c 20 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.8.0 \
  --before /path/to/rjaq-0.7.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --large-prompt > large.jsonl
```

| Workload | rjaq 0.8.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Read token count by fixed path | 307.65 / 2.10 | Token too long | 1476.26 / 2586.28 |
| Read token count via `--stream` | 322.66 / 2.10 | Token too long | — |
| Count characters via `--stream` | 325.88 / 2.10 | Token too long | — |

| Workload | rjaq 0.7.0 | rjaq 0.8.0 |
|---|---:|---:|
| Read token count by fixed path | 310.14 / 2.11 | 307.65 / 2.10 |
| Read token count via `--stream` | 306.18 / 2.11 | 322.66 / 2.10 |
| Count characters via `--stream` | 327.65 / 2.11 | 325.88 / 2.10 |

The [release check](../tests/stream_scale.py) also runs five queries under
a 320 MiB virtual address space limit. It requires each to stay below
8 MiB peak RSS. The fixed streaming path, suffix query, character count,
path-only query and error scan each peaked at 2.10 MiB on this run.

```sh
python3 tests/stream_scale.py rjaq
```

## Memory and compatibility limits

`--max-groups N` counts distinct keys at the first streaming level under
`-s`. `--max-group-bytes N` applies separately to each group sort buffer
and the terminal JSON staging buffer. Multiple buffers can coexist.
Merge heads, individual values, single-group accumulators and arbitrary
later filters may require additional memory. See the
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
