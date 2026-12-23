# Measuring rjaq on AI logs

## Reproduce the comparison

Use the Linux x86-64 downloads from [rjaq 0.14.0](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0),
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

For a before-and-after run, also download [rjaq 0.13.0](https://github.com/Constantine3/rjaq/releases/tag/v0.13.0)
and supply it with `--before`. We ran the standard suite on CPU 26 of an
AMD EPYC 9K65. Other suites ran concurrently on separate logical CPUs
on the same host. Load and process startup can affect short timings.
Choose logical CPUs available on your machine.

```sh
taskset -c 26 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.14.0 \
  --before /path/to/rjaq-0.13.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 9 > results.jsonl
```

The [0.11.0 report](https://github.com/Constantine3/rjaq/blob/v0.11.0/docs/ai-benchmarks.md)
covers the earlier changes to usage and MCP. The [0.12.0 comparisons](#what-changed-since-rjaq-0110)
cover nested groups, retries and OpenTelemetry span links.

Each invocation reads the same regular file through stdin and uses compact
output. The harness verifies exit status, empty stderr and exact stdout
for every measured sample. It warms up each pair of program and workload once, then
shuffles the order with a fixed seed for each repetition. The timer covers
process launch, parsing, evaluation, writing and waiting for the child.
The peak resident set size comes from GNU time's `%M` in KiB. Each successful
JSONL result contains both medians and all measured samples. The
[measurement log](benchmarks/v0.14.0.jsonl) includes the command arguments,
program versions, executable SHA-256 digests, logical CPUs and individual time/RSS pairs.
The tables round the medians of the original samples to two decimal places.

## Public data

The [fixture loader](../scripts/public_data.py) pins both dataset revisions
and verifies SHA-256 before use. Only `--download` fetches missing files.
Once cached, omit that flag to run offline. Allow at least 1 GiB on disk
for the inputs and conversion. Use a virtual environment for DuckDB.

```sh
python3 -m pip install duckdb==1.4.3
taskset -c 24 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.14.0 \
  --before /path/to/rjaq-0.13.0 --jq /path/to/jq-1.8.2 \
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
- The last seven rows use five runs on [nested groups and output](#nested-groups-and-output).
  Both rjaq releases received `--max-group-bytes 1048576`. jq and jaq use
  their default settings.
- The [trace scaling tests](#trace-scaling) use the same budget
  for retries, OpenTelemetry spans, token usage and MCP summaries.
- A dash indicates an unsupported filter or option. See separate results for
  [disk spill](#disk-spill) and a [1 GiB string](#single-1-gib-string).

The [chart generator](../scripts/benchmark_charts.py) reads 25 rows from
this table. Run `python3 scripts/benchmark_charts.py` and
`python3 scripts/check-readmes.py` after changing the measurements.

| Workload | rjaq 0.14.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Count messages in 3,013 SWE-smith trajectories | 579.06 / 10.23 | 2315.29 / 593.00 | 1065.04 / 816.41 |
| Group SWE-smith outcomes by model | 356.54 / 2.32 | 2324.62 / 593.25 | 1098.67 / 816.89 |
| Count turns in 200 BFCL tasks | 2.73 / 2.32 | 6.64 / 4.50 | 5.85 / 12.52 |
| Count errors in 100,000 calls | 37.80 / 2.32 | 372.48 / 114.77 | 255.07 / 140.55 |
| Sum assistant tokens in 8,192 messages | 57.76 / 2.32 | 373.18 / 71.25 | 114.29 / 80.33 |
| Read message count and final token count | 30.12 / 2.32 | 350.63 / 71.00 | 111.94 / 80.57 |
| Read 4 context statistics | 23.44 / 2.32 | 340.61 / 71.00 | 103.48 / 82.53 |
| Count calls by status | 40.90 / 2.32 | 472.13 / 127.02 | 215.13 / 160.79 |
| Summarize 5,000 runs | 50.49 / 5.07 | 550.51 / 127.03 | 406.58 / 152.64 |
| Deduplicate retries in 32,768 events | 35.98 / 6.81 | 301.25 / 50.04 | 270.18 / 72.81 |
| Read final token count | 22.62 / 2.32 | 332.45 / 71.00 | 96.38 / 80.30 |
| Read last role | 22.64 / 2.28 | 333.83 / 71.00 | 96.02 / 80.29 |
| Read token count via `--stream` | 43.02 / 2.32 | 330.85 / 2.25 | — |
| Skip 64 MiB prompt | 56.77 / 2.32 | 351.43 / 130.25 | 170.83 / 152.33 |
| Read token count via `--stream` past one 64 MiB string | 26.81 / 2.28 | 337.08 / 130.25 | — |
| 64 MiB prompt length | 21.05 / 2.32 | 406.93 / 130.25 | 92.42 / 152.54 |
| Count 8,192 messages | 22.30 / 2.32 | 330.53 / 71.00 | 95.42 / 80.54 |
| Total tokens with `map` and `add` | 23.54 / 2.32 | 357.29 / 71.25 | 104.46 / 80.32 |
| Total tokens with `sum` | 23.96 / 2.32 | — | — |
| Total tokens with `reduce` | 23.80 / 2.32 | 334.45 / 71.00 | 100.46 / 82.37 |
| Count 100,000 JSONL records | 46.15 / 2.32 | 328.77 / 114.76 | 160.59 / 140.54 |
| Total tool duration with `reduce` | 50.94 / 2.32 | 356.50 / 114.76 | 215.67 / 142.32 |
| Select failed tool calls | 38.35 / 2.03 | 254.42 / 2.25 | 238.41 / 12.30 |
| Filter tool calls by status and duration | 42.09 / 2.03 | 258.83 / 2.25 | 251.74 / 12.30 |
| Find JSONL errors via `--stream-errors` | 3.82 / 2.28 | 20.71 / 2.25 | — |
| Character count via `--stream` for a 64 MiB string | 21.07 / 2.28 | 408.11 / 130.25 | — |
| Match the last path component past a 64 MiB string | 19.54 / 2.28 | 327.20 / 130.25 | — |
| Group 100,000 distinct call IDs | 51.32 / 15.07 | 578.59 / 147.27 | 466.91 / 156.79 |
| Resolve 18,432 out-of-order snapshots | 29.02 / 7.77 | 258.61 / 42.04 | 182.40 / 60.83 |
| Sum token usage across 1,536 turns | 17.53 / 7.09 | 123.00 / 28.50 | 86.45 / 44.63 |
| Find span links and missing parents in 128 traces | 15.46 / 5.07 | 134.11 / 30.50 | 85.36 / 46.78 |
| Measure 4,096 MCP tool attempts | 26.15 / 9.70 | 225.46 / 48.47 | 148.72 / 64.81 |
| Sum latest tokens for 200,000 ordered call IDs | 82.86 / 7.32 | 1204.49 / 337.42 | 826.40 / 268.80 |
| Sum latest tokens for 200,000 shuffled call IDs | 131.51 / 15.32 | 2601.19 / 341.17 | 1307.74 / 270.65 |
| Count 200,000 distinct shuffled call IDs | 95.69 / 12.07 | 2055.50 / 341.16 | 691.76 / 264.81 |
| Sum latest tokens for 100,000 sparse call IDs | 63.90 / 9.07 | 1202.96 / 173.58 | 624.36 / 138.79 |
| Sum latest tokens for 100,000 string call IDs | 84.86 / 12.32 | 1167.88 / 170.53 | 768.89 / 166.83 |
| Sum latest tokens for 100,000 run and call ID pairs | 129.03 / 23.39 | 1661.37 / 201.50 | 875.28 / 216.80 |
| Count distinct IDs in two nested groups | 392.83 / 3.82 | 2841.00 / 321.46 | 1072.51 / 274.80 |
| Emit 200,000 latest call objects | 329.51 / 3.82 | 3142.87 / 408.37 | 1904.15 / 268.81 |
| Emit two nested arrays of 200,000 counts | 400.72 / 4.32 | 3265.19 / 350.52 | 1149.00 / 274.64 |
| Sum tokens after projecting 200,000 call objects | 313.03 / 3.82 | 2905.84 / 412.37 | 1860.01 / 268.64 |
| Group 200,000 calls again by latest token count | 278.49 / 3.82 | 3137.52 / 341.17 | 1299.56 / 270.62 |
| Join 2,048 response chunks into one 16 MiB string | 50.83 / 9.69 | 236.99 / 43.00 | 45.02 / 64.78 |
| Compute three nested statistics and emit token arrays | 632.46 / 6.07 | 5399.19 / 350.53 | 1924.68 / 280.65 |

## Trace scaling

The first three rows increase the number of traces. The last three grow
a single trace. Each run of the [retry](../examples/ai/trace-latest.jq) or
[OpenTelemetry](../examples/ai/otel.jq) filter has a 1 MiB grouping
budget. Each cell gives median **ms / peak RSS in MiB**
over three runs after one warmup. The harness checks the answers against
ordinary evaluation and independent Python results.

Each command records spill traffic separately with `--group-stats`.
The [sample log](benchmarks/v0.14.0.jsonl) also includes the nine
`--summary-scale` measurements for token usage and MCP at 1×, 4× and 16×.

```sh
taskset -c 18 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.14.0 \
  --before /path/to/rjaq-0.13.0 --jq '' --jaq '' --trace-scale --repeat 3 > traces.jsonl
taskset -c 12 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.14.0 \
  --before /path/to/rjaq-0.13.0 --jq '' --jaq '' --summary-scale --repeat 3 > summaries.jsonl
```

| Traces | Winners / spans per trace | Retries 0.13.0 | Retries 0.14.0 | Spans 0.13.0 | Spans 0.14.0 |
|---:|---:|---:|---:|---:|---:|
| 128 | 36 / 16 | 75.64 / 4.32 | 73.88 / 4.32 | 28.48 / 4.57 | 27.80 / 4.57 |
| 512 | 36 / 16 | 360.05 / 4.57 | 303.81 / 4.57 | 120.86 / 5.32 | 118.17 / 5.32 |
| 2,048 | 36 / 16 | 1321.88 / 4.82 | 1328.27 / 4.82 | 521.58 / 5.82 | 505.71 / 5.82 |
| 1 | 36 / 16 | 2.27 / 2.57 | 2.17 / 2.57 | 1.78 / 2.57 | 1.73 / 2.57 |
| 1 | 576 / 256 | 10.63 / 4.07 | 10.21 / 4.07 | 3.94 / 3.57 | 3.92 / 3.57 |
| 1 | 4,608 / 2,048 | 85.08 / 7.87 | 82.06 / 7.86 | 28.62 / 5.57 | 27.96 / 5.57 |

At 2,048 traces, both releases wrote 113,651,401 temporary bytes for
retries and 43,475,106 for span links. The evaluator holds one group at
a time. With 4,608 winners in one run, rjaq 0.14.0 read the spilled
group back into an array and peak RSS reached 7.86 MiB.

## What changed since rjaq 0.11.0

This section compares 0.11.0 and 0.12.0 using the [0.12.0 samples](benchmarks/v0.12.0.jsonl).

The [retry](../examples/ai/trace-latest.jq) and [span](../examples/ai/otel.jq)
filters now finish one run or trace at a time under `--max-group-bytes`.
At 2,048 traces the intermediate array previously held the winners of
every group. [Peak RSS](#trace-count-and-trace-size) fell from 58.75 to
4.82 MiB for retries and from 40.19 to 5.82 MiB for span links.

The [nested workloads](#nested-groups-and-output) now share integer fields
across sibling groups. This saved one merge pass in three queries. The
table gives median **ms / peak RSS in MiB** for the same 45 workloads
as the stable table. The suites overlapped on separate logical CPUs on
one host. Load and process startup can affect short timings.

| Workload | rjaq 0.11.0 | rjaq 0.12.0 |
|---|---:|---:|
| Count messages in 3,013 SWE-smith trajectories | 524.28 / 10.26 | 535.85 / 10.22 |
| Group SWE-smith outcomes by model | 350.16 / 2.36 | 352.42 / 2.32 |
| Count turns in 200 BFCL tasks | 6.46 / 2.36 | 7.58 / 2.32 |
| Count errors in 100,000 calls | 35.62 / 2.36 | 36.82 / 2.32 |
| Sum assistant tokens in 8,192 messages | 100.78 / 2.36 | 35.30 / 2.32 |
| Read message count and final token count | 22.39 / 2.11 | 22.68 / 2.07 |
| Read 4 context statistics | 23.27 / 2.36 | 23.35 / 2.32 |
| Count calls by status | 39.76 / 2.36 | 39.12 / 2.32 |
| Summarize 5,000 runs | 52.16 / 5.11 | 49.53 / 5.07 |
| Deduplicate retries in 32,768 events | 35.97 / 6.85 | 33.24 / 6.80 |
| Read final token count | 22.11 / 2.11 | 22.73 / 2.32 |
| Read last role | 21.98 / 2.11 | 22.28 / 2.32 |
| Read token count via `--stream` | 30.71 / 2.11 | 31.39 / 2.32 |
| Skip 64 MiB prompt | 19.01 / 2.11 | 19.43 / 2.32 |
| Read token count via `--stream` past one 64 MiB string | 19.11 / 2.11 | 19.43 / 2.32 |
| 64 MiB prompt length | 20.52 / 2.11 | 20.71 / 2.32 |
| Count 8,192 messages | 21.96 / 2.11 | 22.37 / 2.32 |
| Total tokens with `map` and `add` | 23.27 / 2.36 | 23.56 / 2.32 |
| Total tokens with `sum` | 23.82 / 2.36 | 24.07 / 2.32 |
| Total tokens with `reduce` | 23.56 / 2.36 | 23.74 / 2.32 |
| Count 100,000 JSONL records | 46.66 / 2.11 | 46.13 / 2.07 |
| Total tool duration with `reduce` | 52.24 / 2.36 | 49.73 / 2.32 |
| Select failed tool calls | 37.69 / 2.11 | 37.83 / 2.07 |
| Filter tool calls by status and duration | 120.12 / 2.11 | 123.25 / 2.07 |
| Find JSONL errors via `--stream-errors` | 3.47 / 2.36 | 3.24 / 2.32 |
| Character count via `--stream` for a 64 MiB string | 20.35 / 2.11 | 20.64 / 2.32 |
| Match the last path component past a 64 MiB string | 18.73 / 2.11 | 19.25 / 2.32 |
| Group 100,000 distinct call IDs | 52.40 / 15.11 | 51.07 / 15.07 |
| Resolve 18,432 out-of-order snapshots | 29.07 / 7.80 | 27.78 / 7.77 |
| Sum token usage across 1,536 turns | 17.29 / 7.12 | 17.08 / 7.08 |
| Find span links and missing parents in 128 traces | 15.51 / 5.11 | 15.19 / 5.07 |
| Measure 4,096 MCP tool attempts | 25.68 / 9.73 | 25.23 / 9.94 |
| Sum latest tokens for 200,000 ordered call IDs | 84.63 / 7.36 | 85.37 / 7.32 |
| Sum latest tokens for 200,000 shuffled call IDs | 135.18 / 15.36 | 138.52 / 15.32 |
| Count 200,000 distinct shuffled call IDs | 96.13 / 12.11 | 97.76 / 12.07 |
| Sum latest tokens for 100,000 sparse call IDs | 61.10 / 9.11 | 62.68 / 9.07 |
| Sum latest tokens for 100,000 string call IDs | 80.04 / 12.36 | 78.92 / 12.32 |
| Sum latest tokens for 100,000 run and call ID pairs | 128.36 / 23.70 | 129.78 / 23.67 |
| Count distinct IDs in two nested groups | 554.05 / 4.86 | 393.64 / 3.82 |
| Emit 200,000 latest call objects | 312.29 / 3.86 | 334.48 / 3.82 |
| Emit two nested arrays of 200,000 counts | 617.05 / 5.11 | 427.32 / 4.32 |
| Sum tokens after projecting 200,000 call objects | 289.07 / 3.86 | 324.02 / 3.82 |
| Group 200,000 calls again by latest token count | 269.64 / 3.86 | 296.56 / 3.82 |
| Join 2,048 response chunks into one 16 MiB string | 52.71 / 9.73 | 51.69 / 9.69 |
| Compute three nested statistics and emit token arrays | 846.08 / 8.33 | 671.48 / 6.07 |

### Two-binary comparison

We reran all seven workloads with just the two rjaq binaries, five samples
each on CPU 18. The `control-budgets` records include the raw timings.
The percentages below compare elapsed times. Negative values indicate
less time. The first pair of columns comes from this separate run and
the last column comes from the four-program comparison above.

```sh
taskset -c 18 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.12.0 \
  --before /path/to/rjaq-0.11.0 --jq '' --jaq '' \
  --budget-suite --budget-stats --repeat 5 > control-budgets.jsonl
```

| Query | 0.11.0 ms | 0.12.0 ms | Two programs | Four programs |
|---|---:|---:|---:|---:|
| nested distinct | 528.166 | 381.750 | -27.7% | -29.0% |
| output objects | 311.652 | 336.690 | +8.0% | +7.1% |
| nested arrays | 618.276 | 426.920 | -30.9% | -30.7% |
| pipeline fold | 286.400 | 321.299 | +12.2% | +12.1% |
| regroup | 267.449 | 296.132 | +10.7% | +10.0% |
| response chunks | 51.083 | 50.656 | -0.8% | -1.9% |
| shared budget | 847.994 | 668.421 | -21.2% | -20.6% |

The three nested cases wrote fewer bytes and needed two merge passes
instead of three. Output objects, the pipeline fold and regroup took
longer in both comparisons. Their spill traffic stayed unchanged.
All seven median peak RSS values were below 10 MiB for 0.12.0.

### Trace count and trace size

These comparisons use three timed samples after one warmup and a 1 MiB
shared allowance. Each cell is **ms / peak RSS in MiB**. The harness
checks the two unchanged filters against ordinary evaluation and Python
answers. The [raw records](benchmarks/v0.12.0.jsonl) also include the
`--summary-scale` results for the usage and MCP filters.

```sh
taskset -c 18 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.12.0 \
  --before /path/to/rjaq-0.11.0 --jq '' --jaq '' --trace-scale --repeat 3 > traces.jsonl
taskset -c 12 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.12.0 \
  --before /path/to/rjaq-0.11.0 --jq '' --jaq '' --summary-scale --repeat 3 > summaries.jsonl
```

| Traces | Winners / spans per trace | Retries 0.11.0 | Retries 0.12.0 | Spans 0.11.0 | Spans 0.12.0 |
|---:|---:|---:|---:|---:|---:|
| 128 | 36 / 16 | 75.04 / 7.66 | 74.11 / 4.32 | 28.03 / 5.36 | 28.44 / 4.57 |
| 512 | 36 / 16 | 303.56 / 17.09 | 300.37 / 4.57 | 198.38 / 14.25 | 190.27 / 5.32 |
| 2,048 | 36 / 16 | 1380.98 / 58.75 | 1370.99 / 4.82 | 504.18 / 40.19 | 518.62 / 5.82 |
| 1 | 36 / 16 | 1.79 / 2.61 | 1.77 / 2.57 | 1.60 / 2.61 | 1.52 / 2.57 |
| 1 | 576 / 256 | 9.62 / 4.11 | 9.67 / 4.07 | 3.60 / 3.36 | 3.58 / 3.57 |
| 1 | 4,608 / 2,048 | 76.87 / 8.12 | 82.40 / 7.86 | 28.57 / 5.61 | 28.74 / 5.57 |

With 2,048 traces, retries wrote 14.5% more temporary bytes and span
links wrote 11.7% more. Only one group at a time reaches the evaluator.
A single large group and its local arrays can still increase RSS.
The 4,608-row retry group spilled and was read back as an array.
The remaining cases all reported `materialized=false` in 0.12.0.
See [how the two joins work](#scaling-retries-and-span-links).

## Nested groups and trace joins

This section records the pre-release comparison with **0.10.0**.
For [#8](https://github.com/Constantine3/rjaq/issues/8), both binaries ran
on CPU 18 of the same AMD EPYC 9K65 host. The [raw samples](benchmarks/issue-8.jsonl)
identify each binary by SHA-256. The source build (`542b6f6a4e5d`) still
prints `rjaq 0.11.0`. Build [the tested revision](https://github.com/Constantine3/rjaq/commit/bd27702)
to repeat this comparison. The release comparison above uses 0.12.0.

```sh
taskset -c 18 python3 scripts/bench-ai.py --rjaq ./bazel-bin/rjaq \
  --before /path/to/rjaq-0.10.0 --jq '' --jaq '' \
  --budget-suite --budget-stats --repeat 5 > budgets.jsonl
taskset -c 18 python3 scripts/bench-ai.py --rjaq ./bazel-bin/rjaq \
  --before /path/to/rjaq-0.10.0 --jq '' --jaq '' \
  --trace-scale --repeat 3 > traces.jsonl
```

Each cell below gives **0.10.0 → source build**. Times and peak RSS are
medians of five samples after one warmup. Separate `--group-stats` runs
measure spill traffic and merge depth for both programs. All outputs matched
the Python results byte for byte and all shared peaks stayed within 1 MiB.

| [Budget workload](#nested-groups-and-output) | Time (ms) | Peak RSS (MiB) | Spill (bytes) | Passes |
|---|---:|---:|---:|---:|
| Nested distinct | 529.008 → 352.510 | 4.828 → 3.816 | 45,694,690 → 18,206,683 | 3 → 2 |
| Output objects | 321.281 → 322.158 | 3.828 → 3.816 | 23,680,167 → 23,680,167 | 2 → 2 |
| Nested arrays | 609.946 → 397.484 | 5.578 → 4.316 | 67,353,267 → 30,066,137 | 3 → 2 |
| Pipeline fold | 299.960 → 308.189 | 3.828 → 3.816 | 18,607,275 → 18,607,275 | 2 → 2 |
| Regroup | 342.466 → 282.674 | 3.828 → 3.816 | 22,285,066 → 18,607,275 | 2 → 2 |
| Response chunks | 55.516 → 54.258 | 9.703 → 9.691 | 46,351,755 → 46,351,755 | 2 → 2 |
| Shared budget | 847.004 → 629.613 | 7.078 → 6.066 | 79,590,686 → 40,358,484 | 3 → 2 |

Nested distinct, nested arrays and shared budget took 33.4%, 34.8% and
25.7% less time, respectively. Their slowest candidate runs (356.05,
398.22 and 631.15 ms) finished faster than the fastest baseline runs
(527.05, 607.48 and 842.59 ms).
Output objects took 0.3% longer, with overlapping ranges. The pipeline
fold took 2.7% longer (306.05–310.54 vs 299.54–302.24 ms).

A second five-sample run (`budget-repeat`) reproduced the three reductions
within 0.3 percentage points. Output objects and the pipeline fold took
1.0% and 2.9% longer. All seven median RSS values, spill counts and merge
depths matched the first run for both binaries.

An earlier instrumented build measured the cost of carrying full row
payloads through the sort. Each of the three nested workloads encoded
400,000 rows once.
Intermediate merges forwarded those bytes but still allocated a temporary
buffer on each payload read. These counts cover the XJON payload path
only. They exclude keys, other allocations and replay files.

| Workload | Temporary payload buffers in control | Intermediate merge writes in bytes, control → source |
|---|---:|---:|
| Nested distinct | 1,132,036 | 27,916,894 → 7,806,667 |
| Nested arrays | 1,189,025 | 40,807,481 → 12,282,131 |
| Shared budget | 1,189,025 | 49,406,684 → 18,936,244 |

When nested counts and positional projections use at most two integer
fields, sibling groups can share the same compact record. These three
inputs then need zero XJON payload encodings and zero temporary XJON
payload buffers. Rows with missing fields, decimals or other types can
use the full representation in the same run.

### Scaling retries and span links

The harness checks the unchanged [retry](../examples/ai/trace-latest.jq)
and [span](../examples/ai/otel.jq) filters against both ordinary evaluation
and independent Python answers. Each table entry is median **ms / peak RSS
in MiB** over three samples. First grow the number of traces, keeping 36
winning snapshots per run or 16 spans per trace.

| Traces | Retries 0.10.0 | Retries source | Spans 0.10.0 | Spans source |
|---:|---:|---:|---:|---:|
| 128 | 73.58 / 7.52 | 72.48 / 4.32 | 26.81 / 5.33 | 27.68 / 4.57 |
| 512 | 300.11 / 17.00 | 295.70 / 4.32 | 117.57 / 14.16 | 117.51 / 5.07 |
| 2,048 | 1302.84 / 58.66 | 1295.48 / 4.82 | 511.69 / 40.21 | 508.18 / 5.82 |

The first grouping selects the latest snapshots. A second stable sort
puts each run or trace together. The final map evaluates one group at a
time and stages its output until the query succeeds. At 2,048 traces,
spill traffic grew from 99,256,737 to 113,651,401 bytes for retries and
from 38,933,078 to 43,475,106 for spans. All six source runs reported
`materialized=false`. Version 0.10.0 rebuilt the entire intermediate array.

Now grow a single run or trace. The left column gives the two values of
`peak_group_rows` for retries and spans.

| Winners / spans | Retries 0.10.0 | Retries source | Spans 0.10.0 | Spans source |
|---:|---:|---:|---:|---:|
| 36 / 16 | 1.77 / 2.58 | 1.81 / 2.57 | 1.53 / 2.58 | 1.55 / 2.57 |
| 576 / 256 | 8.68 / 4.08 | 8.95 / 3.82 | 3.26 / 3.33 | 3.31 / 3.57 |
| 4,608 / 2,048 | 73.83 / 8.02 | 79.58 / 7.79 | 27.17 / 5.58 | 28.00 / 5.57 |

The evaluator still needs a complete group. The sort, in-memory group
buffer and staged output share the budget. A spilled group is read back
as an array for evaluation (`materialized=true` for the 4,608-row run).
That array and local values such as the attempts, latest calls, usage,
span IDs, children and edge list can grow with the largest trace. The
16 MiB RSS check applies to the seven budget workloads and the many-trace
fixtures. Single-trace cases record growth without imposing this ceiling.

## Streaming summaries and repeated grouping

The following tables compare **0.10.0 and 0.11.0**. See the
[0.12.0 measurements](#trace-count-and-trace-size) for retries and OpenTelemetry spans.

The [scale suite](https://github.com/Constantine3/rjaq/issues/7) repeats
the [synthetic snapshots](#out-of-order-and-high-cardinality-traces) at
1×, 4× and 16×. Each copy adds 32 turns per usage group or 4 MCP sessions.
The results stay at 48 usage groups and 8 tools. The MCP counts control
keeps the same snapshot selection and ends in `group_by(.tool) | map(length)`.
Python calculates all expected results independently.

```sh
taskset -c 12 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.11.0 \
  --before /path/to/rjaq-0.10.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 3 --summary-scale > summaries.jsonl
```

The nine cases use three measured runs after one warmup. Cells give median
**ms / peak RSS in MiB**. Both rjaq versions share 1 MiB across grouping
buffers. GNU time measures the whole process. An untimed `--group-stats`
run checks for `materialized=false` in 0.11.0, and the suite requires
median peak RSS below 16 MiB. Version 0.10.0 materialized both full
summaries at all three sizes. The count-only query streamed in both
versions. A general `sort` still materializes its input in the
[regression tests](../tests/spill.py).

| Query | rjaq 0.10.0 | rjaq 0.11.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|---:|
| Usage 1× | 47.71 / 6.90 | 42.27 / 4.36 | 154.03 / 28.50 | 106.68 / 44.62 |
| Usage 4× | 225.71 / 15.72 | 214.95 / 4.61 | 754.76 / 108.83 | 463.27 / 120.64 |
| Usage 16× | 787.07 / 54.51 | 730.56 / 4.61 | 2626.14 / 431.39 | 1626.45 / 436.87 |
| MCP tools 1× | 82.29 / 5.58 | 93.29 / 4.86 | 344.95 / 48.48 | 183.76 / 64.84 |
| MCP tools 4× | 399.09 / 10.83 | 379.06 / 4.86 | 1341.45 / 188.77 | 856.71 / 216.89 |
| MCP tools 16× | 1124.84 / 33.82 | 1104.97 / 4.86 | 3905.80 / 748.34 | 2671.97 / 812.88 |
| MCP counts 1× | 94.32 / 4.83 | 91.02 / 4.61 | 332.71 / 48.45 | 170.36 / 64.79 |
| MCP counts 4× | 357.78 / 4.83 | 291.53 / 4.61 | 1102.82 / 188.76 | 610.65 / 212.83 |
| MCP counts 16× | 1686.58 / 4.83 | 1507.90 / 4.61 | 3541.91 / 748.33 | 2212.76 / 812.88 |

| Query | 0.11.0 shared peak (bytes) | 0.11.0 merge passes | 0.10.0 spill (bytes) | 0.11.0 spill (bytes) |
|---|---:|---:|---:|---:|
| Usage 16× | 1,048,303 | 3 | 48,756,657 | 49,863,406 |
| MCP tools 16× | 1,048,562 | 3 | 85,674,406 | 92,987,542 |
| MCP counts 16× | 1,048,562 | 3 | 92,987,542 | 81,052,070 |
| Regroup | 1,048,546 | 2 | 22,285,066 | 18,607,275 |

At 16× the full usage and MCP summaries wrote 2.3% and 8.5% more
temporary bytes respectively. For the [regroup case](#nested-groups-and-output),
the 100 token values fit in the index. Peak pipeline storage fell from
991,224 to 40,192 bytes. The five-run median went from 395.82 to
304.18 ms with 3.86 MiB peak RSS. The `--check-regroup` check requires
median RSS below 5 MiB and at least 10% less time and spill traffic
than the previous release on the same machine.

### Separate runs of the two rjaq versions

Timing varied with concurrent workloads, especially for the MCP counts
control. After the four-program comparisons finished, we reran the suites
one at a time on CPU 18. We kept both runs in the
[sample log](benchmarks/v0.11.0.jsonl). The `control-summaries` and
`control-budgets` entries use five measured runs per query.

| Query | 0.10.0 median ms | 0.11.0 median ms | Change |
|---|---:|---:|---:|
| Usage 16× | 621.65 | 625.51 | +0.6% |
| MCP tools 16× | 1018.91 | 1053.47 | +3.4% |
| MCP counts 16× | 1030.94 | 927.96 | −10.0% |
| Regroup | 359.17 | 276.44 | −23.0% |

Both full summaries used less RSS in both comparisons. They ran slightly
slower in the separate comparison and faster in the four-program run.
Regrouping was faster in both, with identical spill counts across runs
of the same version.

```sh
taskset -c 18 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.11.0 \
  --before /path/to/rjaq-0.10.0 --jq '' --jaq '' --repeat 5 --summary-scale > control-summaries.jsonl
taskset -c 18 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.11.0 \
  --before /path/to/rjaq-0.10.0 --jq '' --jaq '' --repeat 5 --budget-suite --check-regroup > control-budgets.jsonl
```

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
taskset -c 22 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.14.0 \
  --before /path/to/rjaq-0.13.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --budget-suite --budget-stats > budgets.jsonl
taskset -c 18 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.14.0 \
  --before /path/to/rjaq-0.13.0 --jq '' --jaq '' \
  --repeat 5 --budget-suite --budget-stats > control-budgets.jsonl
```

The second command repeats the same workloads with just the two rjaq
binaries. For nested distinct counts the four-program run took 364.68 ms
on 0.13.0 and 392.83 ms on 0.14.0. The two-program run took 360.03 ms
and 354.46 ms respectively. The direction changed between runs, so these
measurements do not establish a consistent speed difference.

```jq
group_by(.seq) | map(unique_by(.call_id) | length)
group_by(.call_id) | map({id:.[0].call_id,tokens:(max_by(.seq)|.tokens)})
group_by(.seq) | map(group_by(.call_id) | map(.[0].tokens))
group_by(.call_id) | map({id:.[0].call_id,tokens:(max_by(.seq)|.tokens)}) | map(.tokens) | add
group_by(.call_id) | map(max_by(.seq)|.tokens) | group_by(.) | map(length)
group_by(.run) | map(map(.delta) | add)
group_by(.seq) | map({calls:(unique_by(.call_id)|length),sizes:(unique_by(.tokens)|length),tokens:(group_by(.call_id)|map(.[0].tokens))})
```

The harness collects `--group-stats` separately for both versions with
`--budget-stats`. It verifies identical stdout and checks the budget. The
table below covers 0.14.0. All sizes are in bytes. Spill traffic includes
intermediate writes and temporary output. Passes count the deepest chain
of merges. Independent peaks can occur at different times.

| Query | Shared peak | Spilled | Passes | Merge peak | Accumulator peak | Pipeline peak | Output peak | Stdout |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| nested distinct | 1,048,575 | 18,206,683 | 2 | 131,088 | 0 | 0 | 32,768 | 16 |
| output objects | 1,048,576 | 23,680,167 | 2 | 73,760 | 0 | 0 | 991,232 | 5,072,892 |
| nested arrays | 1,048,570 | 30,066,137 | 2 | 131,104 | 0 | 0 | 786,432 | 984,006 |
| pipeline fold | 1,048,546 | 18,607,275 | 2 | 73,760 | 0 | 0 | 0 | 9 |
| regroup | 1,048,546 | 18,607,275 | 2 | 73,760 | 0 | 40,192 | 640 | 502 |
| response chunks | 1,045,327 | 46,351,755 | 2 | 73,744 | 524,288 | 0 | 32,768 | 16,777,221 |
| shared budget | 1,048,574 | 40,358,484 | 2 | 131,104 | 0 | 0 | 524,288 | 984,080 |

The response query joins 16 MiB of text under a 1 MiB shared allowance.
The completed string prefixes move to staged output as the accumulator
grows. Peak RSS and execution time include formatting all output bytes.
The [response scale check](../tests/group_response.py)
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
for bin in /path/to/rjaq-0.13.0 /path/to/rjaq-0.14.0; do
  taskset -c 16 python3 tests/group_scale.py "$bin" --groups 200000 1000000 --repeat 3
  taskset -c 16 python3 tests/group_scale.py "$bin" --groups 200000 1000000 \
    --repeat 3 --max-group-bytes 4194304 --group-stats
done
```

| Query | Keys | 0.13.0 default | 0.14.0 default | 0.13.0 with 4 MiB | 0.14.0 with 4 MiB |
|---|---:|---:|---:|---:|---:|
| Distinct count | 200,000 | 115.17 / 11.79 | 97.99 / 12.07 | 205.41 / 6.29 | 272.25 / 6.57 |
| Latest token sum | 200,000 | 166.52 / 15.04 | 161.44 / 15.32 | 273.82 / 6.57 | 346.22 / 6.57 |
| Distinct count | 1,000,000 | 833.72 / 50.04 | 853.69 / 50.32 | 1076.68 / 6.57 | 1069.38 / 6.57 |
| Latest token sum | 1,000,000 | 1060.92 / 65.54 | 1022.36 / 65.82 | 1356.42 / 6.57 | 1358.98 / 6.57 |

Choose a disk-backed `TMPDIR` with space for the runs when spilling. A memory-backed filesystem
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
taskset -c 20 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.14.0 \
  --before /path/to/rjaq-0.13.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --large-prompt > large.jsonl
```

| Workload | rjaq 0.14.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Read token count by fixed path | 294.67 / 2.32 | Token too long | 1488.65 / 2584.52 |
| Read token count via `--stream` | 278.84 / 2.28 | Token too long | — |
| Count characters via `--stream` | 305.80 / 2.28 | Token too long | — |

| Workload | rjaq 0.13.0 | rjaq 0.14.0 |
|---|---:|---:|
| Read token count by fixed path | 302.05 / 2.04 | 294.67 / 2.32 |
| Read token count via `--stream` | 279.00 / 2.04 | 278.84 / 2.28 |
| Count characters via `--stream` | 304.55 / 2.04 | 305.80 / 2.28 |

The [release check](../tests/stream_scale.py) also runs eight queries under
a 320 MiB virtual address space limit. It requires each to stay below
8 MiB peak RSS. On 0.14.0 the error scan peaked at 2.03 MiB. The other
seven queries, including sequence recovery and reconstruction of 16,384
array elements one at a time, each peaked at 2.28 MiB.

```sh
taskset -c 20 python3 tests/stream_scale.py /path/to/rjaq-0.14.0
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
