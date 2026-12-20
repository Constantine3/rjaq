# Measuring rjaq on AI logs

## Reproduce the comparison

Use the Linux x86-64 downloads from [rjaq 0.2.0](https://github.com/Constantine3/rjaq/releases/tag/v0.2.0),
[jq 1.8.2](https://github.com/jqlang/jq/releases/tag/jq-1.8.2) and
[jaq 3.2.0](https://github.com/01mf02/jaq/releases/tag/v3.2.0).
The measured jq asset was `jq-linux-amd64` and the jaq asset was
`jaq-x86_64-unknown-linux-gnu`. Put the executables on `PATH` as
`rjaq`, `jq` and `jaq`. Run the [benchmark](../scripts/bench-ai.py)
with Python 3 and GNU time at `/usr/bin/time`. It creates about 162 MiB
of temporary synthetic data under `TMPDIR` and removes it after the run.

```sh
python3 scripts/bench-ai.py --repeat 5 > results.jsonl
```

For a before-and-after run, also download [rjaq 0.1.0](https://github.com/Constantine3/rjaq/releases/tag/v0.1.0)
and supply it with `--before`. The measurements here used CPU 28 on an
AMD EPYC 9K65. Choose a logical CPU available on your machine.

```sh
taskset -c 28 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.2.0 \
  --before /path/to/rjaq-0.1.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 > results.jsonl
```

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

| Workload | rjaq 0.2.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Read final token count | 22.63 / 1.82 | 330.08 / 71.00 | 94.28 / 80.34 |
| Read last role | 23.11 / 1.82 | 329.15 / 71.00 | 94.81 / 80.32 |
| Read token count via `--stream` | 55.58 / 4.16 | 309.53 / 2.25 | — |
| Skip 64 MiB prompt | 20.85 / 1.82 | 329.53 / 130.25 | 91.84 / 154.32 |
| 64 MiB prompt length | 22.83 / 1.82 | 511.81 / 130.25 | 97.21 / 154.55 |
| Count 8,192 messages | 23.30 / 1.82 | 339.49 / 71.00 | 96.89 / 80.57 |
| Total tokens with `map` and `add` | 24.57 / 1.82 | 335.47 / 71.25 | 101.15 / 80.28 |
| Total tokens with `sum` | 24.21 / 1.82 | — | — |
| Total tokens with `reduce` | 25.47 / 1.82 | 344.45 / 71.00 | 102.79 / 82.29 |
| Count 100,000 JSONL records | 44.62 / 1.82 | 498.25 / 114.76 | 242.71 / 140.56 |
| Total tool duration with `reduce` | 75.90 / 1.82 | 360.37 / 114.52 | 273.33 / 142.34 |
| Select failed tool calls | 93.92 / 1.82 | 254.73 / 2.25 | 232.75 / 12.31 |
| Find JSONL errors via `--stream-errors` | 20.38 / 1.82 | 20.22 / 2.25 | — |

## What changed since rjaq 0.1.0

Each entry below compares elapsed time and peak RSS for the same query
with the same input. Both versions validate every record before emitting
the aggregate.

- Message counting went from **43.81 ms / 85.94 MiB** to **23.30 ms / 1.82 MiB**.
- Token summation via `map` and `add` went from **43.72 ms / 86.20 MiB** to **24.57 ms / 1.82 MiB**.
- Token summation via `reduce` went from **44.60 ms / 85.70 MiB** to **25.47 ms / 1.82 MiB**.
- Counting characters in a single prompt went from **46.43 ms / 66.34 MiB** to **22.83 ms / 1.82 MiB**.
- Counting JSONL records went from **77.62 ms / 91.51 MiB** to **44.62 ms / 1.82 MiB**.
- Summing tool durations went from **138.40 ms / 91.48 MiB** to **75.90 ms / 1.82 MiB**.
- Filtering failed calls went from **91.92 ms / 1.84 MiB** to **93.92 ms / 1.82 MiB**, a 2.2% increase in elapsed time.

## Fixtures and filters

The 64.35 MiB context holds 8,192 messages with 8 KiB of text each.
The token count for message `i` is `40 + i % 193`. The harness computes
the expected total of 1,109,511 independently and stores it at the end
of the context. It checks the following queries.

```jq
.usage.total_tokens
.messages[8191].role
.messages | length
.messages | map(.tokens) | add
sum(.messages[].tokens)
reduce .messages[] as $m (0; . + $m.tokens)
```

The `--stream` test reads the same total with
`select(length == 2 and .[0] == ["usage","total_tokens"]) | .[1]`.
The length check excludes the close event at the same path. jq used
less memory on this test. A separate prompt contains one 64 MiB ASCII
string. The two prompt queries use `.usage.total_tokens` and `.prompt | length`.

The 33.14 MiB trace has 100,000 JSONL tool calls. With `-s`, `length`
returns the record count and `reduce .[] as $e (0; . + $e.duration_ms)`
returns 29,957,061. Without `-s`, `select(.status == "error") | .call_id`
returns 1,000 failed call IDs. The recovery test finds 100 malformed
token fields in a separate 10,000-record JSONL stream with
`--stream-errors` and `select(.[0] | type == "string") | .[1]`.
jq was slightly faster on recovery in this run.

## Memory and compatibility limits

A separate scale check used a 1,079,902,260-byte object with 131,072
assistant messages of 8 KiB and 512 tokens each, then one 6-token tool
message. Under a 320 MiB virtual address space limit, counting messages
and summing tokens with all three rjaq filters peaked at 1.82 MiB RSS.
Summing individual content lengths peaked at 4.39 MiB. RSS measures
resident pages. On this host the runtime reserves about 268 MiB of
virtual address space at startup. A 32 MiB address space limit is too
low even for `-n '1'`.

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
