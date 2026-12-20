# Measuring rjaq on AI logs

## Reproduce the comparison

Use the Linux x86-64 downloads from [rjaq 0.3.0](https://github.com/Constantine3/rjaq/releases/tag/v0.3.0),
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

For a before-and-after run, also download [rjaq 0.2.0](https://github.com/Constantine3/rjaq/releases/tag/v0.2.0)
and supply it with `--before`. The measurements here used CPU 28 on an
AMD EPYC 9K65. Choose a logical CPU available on your machine.

```sh
taskset -c 28 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.3.0 \
  --before /path/to/rjaq-0.2.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --check-regressions > results.jsonl
```

The optional `--check-regressions` flag compares the two trace queries
against the baseline and the context event peak RSS against both the
baseline and jq. It fails if any of those medians did not improve. Use it
on a controlled host with at least three runs. Different allocators, CPUs
and system load can change the results.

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

| Workload | rjaq 0.3.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Read final token count | 23.77 / 1.84 | 334.29 / 71.00 | 96.63 / 80.36 |
| Read last role | 23.37 / 1.84 | 330.60 / 71.00 | 93.94 / 80.31 |
| Read token count via `--stream` | 55.74 / 1.84 | 313.41 / 2.25 | — |
| Skip 64 MiB prompt | 21.25 / 1.84 | 324.04 / 130.25 | 91.75 / 154.36 |
| Read token count via `--stream` past one 64 MiB string | 40.33 / 66.09 | 323.27 / 130.25 | — |
| 64 MiB prompt length | 22.83 / 1.84 | 407.86 / 130.25 | 93.62 / 154.54 |
| Count 8,192 messages | 23.47 / 1.84 | 330.21 / 71.00 | 94.76 / 80.53 |
| Total tokens with `map` and `add` | 24.63 / 2.09 | 334.76 / 71.25 | 99.46 / 80.32 |
| Total tokens with `sum` | 24.16 / 2.09 | — | — |
| Total tokens with `reduce` | 24.46 / 2.09 | 333.53 / 71.00 | 99.54 / 82.34 |
| Count 100,000 JSONL records | 44.41 / 1.84 | 319.20 / 114.76 | 162.57 / 140.54 |
| Total tool duration with `reduce` | 53.43 / 2.09 | 350.45 / 114.52 | 216.82 / 142.32 |
| Select failed tool calls | 65.47 / 1.84 | 254.43 / 2.25 | 234.25 / 12.36 |
| Filter tool calls by status and duration | 74.69 / 1.84 | 256.98 / 2.25 | 240.38 / 12.28 |
| Find JSONL errors via `--stream-errors` | 20.36 / 1.84 | 20.02 / 2.25 | — |

## What changed since rjaq 0.2.0

- The ordinary trace filter went from **93.30 ms / 1.82 MiB** to
  **65.47 ms / 1.84 MiB**. Adding a duration check and returning two
  fields went from **96.43 ms / 1.82 MiB** to **74.69 ms / 1.84 MiB**.
  For static projections after `select` the reader keeps the fields
  needed on both sides, validates every other value and honors duplicate
  keys. Simple comparisons can borrow fields directly from the object.
- Reading the context through `--stream` went from **55.83 ms / 4.16 MiB**
  to **55.74 ms / 1.84 MiB**. Similar strings split at different offsets
  now grow in powers of two, making it easier to reuse allocations.
- Reading past a single 64 MiB string in event mode still requires space
  for that string. It went from **39.55 ms / 66.07 MiB** to
  **40.33 ms / 66.09 MiB**. A fixed path can skip the string entirely.
- The `map` and `add` query went from **24.39 ms / 1.82 MiB** to
  **24.63 ms / 2.09 MiB**. The trace duration reduction went from
  **61.91 ms / 1.82 MiB** to **53.43 ms / 2.09 MiB**. Small differences
  in timing and resident pages can vary between runs.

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

## Memory and compatibility limits

A separate scale check used a 1,079,902,260-byte object with 131,072
assistant messages of 8 KiB and 512 tokens each, then one 6-token tool
message. Under a 320 MiB virtual address space limit, counting messages
peaked at 1.84 MiB RSS and all three ways of summing tokens peaked at
2.09 MiB. Summing individual content lengths peaked at 4.41 MiB. RSS measures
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
