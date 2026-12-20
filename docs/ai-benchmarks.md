# Measuring rjaq on AI logs

## Reproduce the comparison

Use the Linux x86-64 downloads from [rjaq 0.4.0](https://github.com/Constantine3/rjaq/releases/tag/v0.4.0),
[jq 1.8.2](https://github.com/jqlang/jq/releases/tag/jq-1.8.2) and
[jaq 3.2.0](https://github.com/01mf02/jaq/releases/tag/v3.2.0).
The measured jq asset was `jq-linux-amd64` and the jaq asset was
`jaq-x86_64-unknown-linux-gnu`. Put the executables on `PATH` as
`rjaq`, `jq` and `jaq`. Run the [benchmark](../scripts/bench-ai.py)
with Python 3 and GNU time at `/usr/bin/time`. It creates about 180 MiB
of temporary synthetic data under `TMPDIR` and removes it after the run.

```sh
python3 scripts/bench-ai.py --repeat 5 > results.jsonl
```

For a before-and-after run, also download [rjaq 0.3.0](https://github.com/Constantine3/rjaq/releases/tag/v0.3.0)
and supply it with `--before`. The measurements here used CPU 28 on an
AMD EPYC 9K65. Choose a logical CPU available on your machine.

```sh
taskset -c 28 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.4.0 \
  --before /path/to/rjaq-0.3.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --check-summaries > results.jsonl
```

The optional `--check-summaries` flag requires both median time and
peak RSS to improve over 0.3.0 for each of the seven new summaries.
The separate `--check-regressions` flag retains the trace and event
checks from the [0.3.0 benchmark](https://github.com/Constantine3/rjaq/blob/v0.3.0/docs/ai-benchmarks.md).
To repeat those checks, use `--before /path/to/rjaq-0.2.0` and
`--check-regressions`. Both trace filters must run faster than 0.2.0
and context event RSS must be lower than both 0.2.0 and jq. Against
0.3.0, the single-condition filter time and context event RSS increased
slightly, as shown below. Use at least three runs on a controlled host.
Different allocators, CPUs and system load can change the results.

Each invocation reads the same regular file through stdin and uses compact
output. The harness verifies exit status, empty stderr and exact stdout
on every run. It warms up each pair of program and workload once, then
shuffles the order with a fixed seed for each repetition. The timer covers
process launch, parsing, evaluation, writing and waiting for the child.
The peak resident set size comes from GNU time's `%M` in KiB. Each JSONL
result contains the two medians and all measured samples.

## Stable releases

Each cell gives **wall time in ms / peak RSS in MiB**. The table uses
separate medians of five runs. A dash indicates an unsupported filter
or option. The shared token summation test uses the same `map` and `add`
query on all three releases.

| Workload | rjaq 0.4.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Count errors in 100,000 calls | 57.47 / 2.08 | 412.43 / 114.77 | 269.95 / 140.53 |
| Sum assistant tokens in 8,192 messages | 25.01 / 2.08 | 344.04 / 71.00 | 107.52 / 80.36 |
| Read message count and final token count | 24.62 / 1.83 | 350.70 / 71.00 | 106.44 / 80.55 |
| Read 4 context statistics | 25.45 / 2.08 | 351.14 / 71.00 | 114.38 / 82.57 |
| Count calls by status | 52.17 / 2.08 | 525.00 / 127.02 | 222.21 / 160.84 |
| Summarize 5,000 runs | 80.41 / 5.33 | 548.17 / 127.04 | 405.78 / 152.84 |
| Deduplicate retries in 32,768 events | 54.17 / 12.87 | 297.54 / 50.04 | 268.40 / 72.82 |
| Read final token count | 23.45 / 2.08 | 342.44 / 71.00 | 96.36 / 80.34 |
| Read last role | 23.62 / 2.08 | 366.12 / 71.00 | 98.73 / 80.31 |
| Read token count via `--stream` | 58.75 / 2.08 | 322.31 / 2.25 | — |
| Skip 64 MiB prompt | 20.24 / 2.08 | 329.80 / 130.25 | 90.67 / 154.29 |
| Read token count via `--stream` past one 64 MiB string | 41.28 / 66.33 | 324.86 / 130.25 | — |
| 64 MiB prompt length | 21.84 / 2.08 | 410.50 / 130.25 | 93.39 / 154.56 |
| Count 8,192 messages | 23.45 / 2.08 | 335.30 / 71.00 | 95.20 / 80.53 |
| Total tokens with `map` and `add` | 24.27 / 2.08 | 339.07 / 71.25 | 102.45 / 80.34 |
| Total tokens with `sum` | 24.20 / 2.08 | — | — |
| Total tokens with `reduce` | 24.46 / 2.08 | 335.29 / 71.00 | 99.89 / 82.34 |
| Count 100,000 JSONL records | 46.84 / 1.83 | 327.42 / 114.76 | 173.75 / 140.54 |
| Total tool duration with `reduce` | 52.47 / 2.08 | 356.63 / 114.52 | 219.83 / 142.34 |
| Select failed tool calls | 66.80 / 2.08 | 253.86 / 2.25 | 232.22 / 12.28 |
| Filter tool calls by status and duration | 73.32 / 2.08 | 259.70 / 2.25 | 240.08 / 12.35 |
| Find JSONL errors via `--stream-errors` | 20.71 / 2.08 | 20.00 / 2.25 | — |

## What changed since rjaq 0.3.0

Both tables use the same host, inputs and measurement method.
The older release ran in the same shuffled sequence. Each cell again gives
**milliseconds / peak RSS in MiB**.

| Workload | rjaq 0.3.0 | rjaq 0.4.0 |
|---|---:|---:|
| Count errors in 100,000 calls | 90.34 / 91.48 | 57.47 / 2.08 |
| Sum assistant tokens in 8,192 messages | 44.10 / 86.21 | 25.01 / 2.08 |
| Read message count and final token count | 47.95 / 85.65 | 24.62 / 1.83 |
| Read 4 context statistics | 43.34 / 86.09 | 25.45 / 2.08 |
| Count calls by status | 93.69 / 95.93 | 52.17 / 2.08 |
| Summarize 5,000 runs | 109.03 / 99.51 | 80.41 / 5.33 |
| Deduplicate retries in 32,768 events | 65.66 / 42.03 | 54.17 / 12.87 |
| Read final token count | 29.39 / 1.84 | 23.45 / 2.08 |
| Read last role | 23.54 / 1.84 | 23.62 / 2.08 |
| Read token count via `--stream` | 58.07 / 1.84 | 58.75 / 2.08 |
| Skip 64 MiB prompt | 20.67 / 1.84 | 20.24 / 2.08 |
| Read token count via `--stream` past one 64 MiB string | 40.85 / 66.09 | 41.28 / 66.33 |
| 64 MiB prompt length | 21.76 / 1.84 | 21.84 / 2.08 |
| Count 8,192 messages | 28.13 / 1.84 | 23.45 / 2.08 |
| Total tokens with `map` and `add` | 24.16 / 2.09 | 24.27 / 2.08 |
| Total tokens with `sum` | 24.18 / 2.09 | 24.20 / 2.08 |
| Total tokens with `reduce` | 23.87 / 2.09 | 24.46 / 2.08 |
| Count 100,000 JSONL records | 44.54 / 1.84 | 46.84 / 1.83 |
| Total tool duration with `reduce` | 53.36 / 2.09 | 52.47 / 2.08 |
| Select failed tool calls | 65.23 / 1.84 | 66.80 / 2.08 |
| Filter tool calls by status and duration | 74.56 / 1.84 | 73.32 / 2.08 |
| Find JSONL errors via `--stream-errors` | 20.51 / 1.84 | 20.71 / 2.08 |

The first seven filters now use selective parsing and incremental
aggregates. For example, the four-field summary reads the message
array once, retains the role at one index and accumulates the assistant
token count. Group summaries store keys and per-group state. The retry
query also needs sets of distinct calls and attempts.

Ordinary single-condition filtering took 1.57 ms longer in this run,
while the two-condition filter took 1.24 ms less. Counting a whole trace
took 2.30 ms longer. The context event query used about 0.24 MiB more
resident memory and remained below jq. A single 64 MiB string still
requires a full string event. Small differences can vary between runs.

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
jq was slightly faster on recovery in this run.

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

## Memory and compatibility limits

A separate scale check used a 1,079,902,260-byte object with 131,072
assistant messages of 8 KiB and 512 tokens each, then one 6-token tool
message. Under a 320 MiB virtual address space limit, a summary with the
count, token sum and last role peaked at 2.08 MiB RSS. The assistant
subtotal, counts by role, message count and three ways of summing tokens
each peaked at 2.08 MiB as well. Summing individual content lengths
peaked at 4.41 MiB. RSS measures resident pages. On this host the runtime
reserves about 268 MiB of virtual address space at startup. A 32 MiB
address space limit is too low even for `-n '1'`.

Simple reductions retain the current selected fields and accumulator.
Distinct object keys, a large selected element or a growing result may
use substantial memory. Expressions with dynamic indexes, branching
updates or additional input reads use the general evaluator. A type
error can retain the offending value for diagnostics. `--stream` emits
each string as a single event, so collecting events can also be costly.

The event format follows [jq streaming](https://jqlang.org/manual/v1.8/#streaming).
rjaq preserves decimal spellings such as `1.2e3`. jq may print `1.2E+3`.
rjaq reports an error for nonstandard numbers such as `.5` or `2.`.
With `--stream-errors`, recovery skips the rest of the damaged line.
Unescaped newlines inside strings can produce different positions or
additional diagnostics. Use one complete JSON record per line for recovery.
