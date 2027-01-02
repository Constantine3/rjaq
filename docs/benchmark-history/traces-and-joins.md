# Trace scaling and joins

[Benchmark history](../ai-benchmarks.md)

## Trace scaling

The first three rows increase the number of traces. The last three grow
a single trace. Each run of the [retry](../../examples/ai/trace-latest.jq) or
[OpenTelemetry](../../examples/ai/otel.jq) filter has a 1 MiB grouping
budget. Each cell gives median **ms / peak RSS in MiB**
over three runs after one warmup. The harness checks the answers against
ordinary evaluation and independent Python results.

Each command records spill traffic separately with `--group-stats`.
The [sample log](../benchmarks/v0.14.0.jsonl) also includes the nine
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

This section compares 0.11.0 and 0.12.0 using the [0.12.0 samples](../benchmarks/v0.12.0.jsonl).

The [retry](../../examples/ai/trace-latest.jq) and [span](../../examples/ai/otel.jq)
filters now finish one run or trace at a time under `--max-group-bytes`.
At 2,048 traces the intermediate array previously held the winners of
every group. [Peak RSS](../ai-benchmarks.md#trace-count-and-trace-size) fell from 58.75 to
4.82 MiB for retries and from 40.19 to 5.82 MiB for span links.

The [nested workloads](../ai-benchmarks.md#nested-groups-and-output) now share integer fields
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
answers. The [raw records](../benchmarks/v0.12.0.jsonl) also include the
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
See [how the two joins work](../ai-benchmarks.md#scaling-retries-and-span-links).

## Nested groups and trace joins

This section records the pre-release comparison with **0.10.0**.
For [#8](https://github.com/Constantine3/rjaq/issues/8), both binaries ran
on CPU 18 of the same AMD EPYC 9K65 host. The [raw samples](../benchmarks/issue-8.jsonl)
identify each binary by SHA-256. The source build (`542b6f6a4e5d`) still
prints `rjaq 0.11.0`. Build [the tested revision](https://github.com/Constantine3/rjaq/commit/bd27702)
to repeat this comparison. The [stable table](../ai-benchmarks.md#stable-releases) uses 0.14.0.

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

| [Budget workload](../ai-benchmarks.md#nested-groups-and-output) | Time (ms) | Peak RSS (MiB) | Spill (bytes) | Passes |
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

The harness checks the unchanged [retry](../../examples/ai/trace-latest.jq)
and [span](../../examples/ai/otel.jq) filters against both ordinary evaluation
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
[0.12.0 measurements](../ai-benchmarks.md#trace-count-and-trace-size) for retries and OpenTelemetry spans.

The [scale suite](https://github.com/Constantine3/rjaq/issues/7) repeats
the [synthetic snapshots](../ai-benchmarks.md#out-of-order-and-high-cardinality-traces) at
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
[regression tests](../../tests/spill.py).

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
temporary bytes respectively. For the [regroup case](../ai-benchmarks.md#nested-groups-and-output),
the 100 token values fit in the index. Peak pipeline storage fell from
991,224 to 40,192 bytes. The five-run median went from 395.82 to
304.18 ms with 3.86 MiB peak RSS. The `--check-regroup` check requires
median RSS below 5 MiB and at least 10% less time and spill traffic
than the previous release on the same machine.

### Separate runs of the two rjaq versions

Timing varied with concurrent workloads, especially for the MCP counts
control. After the four-program comparisons finished, we reran the suites
one at a time on CPU 18. We kept both runs in the
[sample log](../benchmarks/v0.11.0.jsonl). The `control-summaries` and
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
second attempt arriving first. The [retry summary](../../examples/ai/trace-summary.jq)
returns 256 events, 64 distinct calls, 128 distinct attempts, 64 retries
and 128 error events per run. Errors include duplicate snapshots.

### Out-of-order and high-cardinality traces

The distinct-key test uses `group_by(.call_id) | map(max_by(.duration_ms) | .status) | map(select(. == "error")) | length`
on the 100,000-call trace. The four synthetic logs below use sequence
numbers 3, 1, 3 and 2 for each logical record. They repeat the newest
snapshot and finish with an older one. Use `-cs -f` with the linked filters.

- [Latest trace](../../examples/ai/trace-latest.jq) reads 19.62 MiB across 128 runs.
  Each run has 16 calls, 32 attempts and 4 model spans. Of 20 failed
  attempts, 4 calls remain failed after retry.
- [Token usage](../../examples/ai/usage.jq) reads 12.93 MiB of simplified Claude,
  Codex and OpenAI envelopes. There are 48 source, model, session and
  agent combinations, each with 32 turns and 3,696 input and 96 output tokens.
- [OpenTelemetry](../../examples/ai/otel.jq) reads 16.84 MiB. Each of 128 traces
  has 16 spans, 2 error statuses and 1 missing parent.
- [MCP](../../examples/ai/mcp.jq) reads 18.06 MiB. Each of 8 tools has 512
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
