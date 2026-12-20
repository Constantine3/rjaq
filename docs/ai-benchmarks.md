# Measuring rjaq on AI logs

A fixed path is a good fit for a tool that only needs one field. For a
consumer that needs to see individual messages before the request ends,
use `--stream`. It also exposes duplicate keys in their original order.

## Reproduce the comparison

Build [rjaq](../README.md#build) and put jq 1.8.2 and
[jaq `6ff4cef`](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc)
on `PATH`. Run the [benchmark](../scripts/bench-ai.py) on Linux with Python 3
and GNU time at `/usr/bin/time`. It creates about 160 MiB of temporary
synthetic data under `TMPDIR` and removes it after the run.

```sh
python3 scripts/bench-ai.py --rjaq bazel-bin/rjaq --repeat 5 > results.jsonl
```

The comparison below also includes [the previous rjaq binary](https://github.com/Constantine3/rjaq/tree/478284857a4c089e78ea6b12f41ca0da9056755e)
and [jq master at `dd3604a`](https://github.com/jqlang/jq/commit/dd3604a).
To include those two columns, supply the corresponding executables and
choose an available logical CPU. This run used CPU 28 on an AMD EPYC 9K65.

```sh
taskset -c 28 python3 scripts/bench-ai.py --rjaq bazel-bin/rjaq \
  --before /path/to/rjaq-4782848 --jq-master /path/to/jq-dd3604a \
  --jq /path/to/jq-1.8.2 --jaq /path/to/jaq-6ff4cef --repeat 5 > results.jsonl
```

Each invocation reads the same regular file through stdin and uses compact
output. The harness verifies exit status, empty stderr and exact stdout
on every run. It warms up each pair of program and workload once, then
shuffles the order with a fixed seed for each repetition. The timer covers
process launch, parsing, evaluation, writing and waiting for the child.
The peak resident set size comes from GNU time's `%M` in KiB. Each JSONL
result contains the two medians and all measured samples.

## Results

Each cell gives **wall time in ms / peak RSS in MiB**, with separate
medians over five runs. A dash means that the tested build lacks the
streaming option. These measurements describe the specific builds,
filters and data below.

| Workload | rjaq | rjaq `4782848` | jq 1.8.2 | jq `dd3604a` | jaq `6ff4cef` |
|---|---:|---:|---:|---:|---:|
| Context | 22.96 / 1.84 | 40.73 / 85.75 | 286.87 / 70.96 | 262.46 / 70.98 | 94.86 / 80.25 |
| Last role | 22.46 / 1.84 | 40.07 / 85.75 | 283.68 / 70.98 | 260.71 / 70.98 | 93.30 / 80.26 |
| Events | 46.51 / 4.18 | — | 276.13 / 3.28 | 250.39 / 3.22 | — |
| Prompt | 19.60 / 1.84 | 38.72 / 65.81 | 300.77 / 131.23 | 273.95 / 131.22 | 90.12 / 152.27 |
| Count | 39.99 / 86.28 | 40.15 / 86.00 | 284.36 / 71.03 | 260.38 / 70.96 | 95.68 / 80.36 |
| Trace | 84.59 / 1.84 | 83.43 / 1.81 | 223.47 / 3.28 | 198.64 / 3.23 | 223.22 / 12.29 |
| Recovery | 20.30 / 1.84 | — | 19.55 / 3.28 | 17.32 / 3.23 | — |

- **Context** contains 8,192 messages of 8 KiB each, followed by usage
  metadata in a single 64.25 MiB JSON object. `.usage.total_tokens`
  returns `4152`. **Last role** reads `.messages[8191].role`.
- **Events** extracts the same token count with `--stream` and
  `select(length == 2 and .[0] == ["usage","total_tokens"]) | .[1]`.
  The length check excludes the container close event at the same path.
  Both jq builds used less RSS than rjaq in this mode.
- **Prompt** uses a single 64 MiB string followed by usage metadata.
  The fixed path skips the string while checking its syntax.
- **Count** uses `.messages | length` on the same context. It retains
  the entire selected array and therefore still needs about 86 MiB.
- **Trace** filters 100,000 JSONL tool calls with
  `select(.status == "error") | .call_id`. This returned 1,000 IDs
  and took 1.4% longer than the previous rjaq build.
- **Recovery** locates 100 malformed token fields in 10,000 JSONL
  records with `--stream-errors` and `select(.[0] | type == "string") | .[1]`.
  Both jq builds were faster on this small, event-heavy input.

## Memory and compatibility limits

A separate scale check used a 1,078,198,333-byte JSON object with
131,072 assistant messages of 8 KiB each, a final tool message and usage
metadata. Under a 320 MiB virtual address space limit, the fixed token
and role paths peaked at 1.84 MiB RSS. Filtering for the token count with
either streaming option peaked at 4.18 MiB. Resident memory measures live
pages. Both rjaq builds reserved about 268 MiB of virtual address space
at startup on this machine and failed to start under a 32 MiB address
space limit, even with `-n '1'`.

A fixed path validates the entire input record, including skipped values.
A type error may require retaining the offending value for the diagnostic.
The event reader retains the current token and path, so a single long
string can dominate memory. `-s` and filters that collect all events can
also exceed the figures above.

The event format follows [jq streaming](https://jqlang.org/manual/v1.8/#streaming).
rjaq preserves decimal spellings such as `1.2e3`. jq may print `1.2E+3`.
rjaq reports an error for nonstandard numbers such as `.5` or `2.`.
With `--stream-errors`, recovery skips the rest of the damaged line.
Unescaped newlines inside strings can produce different positions or
additional diagnostics. Use one complete JSON record per line for recovery.
