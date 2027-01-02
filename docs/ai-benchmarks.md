# Measuring rjaq on AI logs

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq home">](../README.md)

[Guide](guide.md) · [Full comparison](stable-comparison.md) · [Historical results](#stable-releases) · [Reproduce the comparison](#reproduce-the-comparison)

Earlier Linux x86-64 builds processed agent traces, token counts and tool calls. The release log covers runs through 2026-12-23.
Each topic names the builds, slowdowns, failures and exclusions. Short timings include startup and vary with host load.

[Upgrades and tool selection](benchmark-history/upgrades-and-tools.md) · [Trace scaling and joins](benchmark-history/traces-and-joins.md) · [Grouping, spill and limits](benchmark-history/grouping-and-spill.md)

[Planning, summaries and memory](benchmark-history/planning-and-memory.md) · [Nested counters and folds](benchmark-history/sums-and-folds.md) · [Paths, defaults and projections](benchmark-history/paths-and-projections.md)

[Event paths and subtree pruning](benchmark-history/event-paths.md) · [Grouped and filtered sums](benchmark-history/grouped-and-filtered-sums.md) · [Indexed summaries and selection](benchmark-history/indexed-summaries-and-selection.md)

[Repeated keys and spill](benchmark-history/repeated-counts.md) · [Array length totals](benchmark-history/slurped-lengths.md) · [Delimited columns](benchmark-history/delimited-projection.md)

[Paired measurements](benchmark-history/paired-builds.md) · [YAML document boundaries](benchmark-history/yaml-stream.md) · [Reproduce the archived comparison](benchmark-history/reproduction.md)

## Upgrade measurements for group and projection queries

[Upgrades and tool selection](benchmark-history/upgrades-and-tools.md#upgrade-measurements-for-group-and-projection-queries)

## Choosing comparison tools

[Upgrades and tool selection](benchmark-history/upgrades-and-tools.md#choosing-comparison-tools)

### Completed comparison of raw line status

[Upgrades and tool selection](benchmark-history/upgrades-and-tools.md#completed-comparison-of-raw-line-status)

### Design example without timing

[Upgrades and tool selection](benchmark-history/upgrades-and-tools.md#design-example-without-timing)

### Wide integer division

[Upgrades and tool selection](benchmark-history/upgrades-and-tools.md#wide-integer-division)

## Reproduce the comparison

[Tools, commands and measurement conditions](benchmark-history/reproduction.md#reproduce-the-comparison)

### Measurement log

<!-- release-benchmark: historical -->
The [rjaq 0.14.0](benchmarks/v0.14.0.jsonl) historical comparison log has SHA-256
`5df7fc84d928942bd585f26525aba36b9154f7b624ca1e650a435b09a1732416`.
It preserves the [original bytes](https://github.com/Constantine3/rjaq/blob/5eeb86c5cc68dd8dec1fc61529e10beef377a62a/docs/benchmarks/v0.14.0.jsonl).
The 252 successful rows contain 1,676 timed samples. Three more rows
record jq errors without timings. The [release verification archive](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0)
has its own samples. The source comparisons on the topic pages identify
their binaries separately, even when the version strings match.

| Suite | CPU | Rows | Runs per successful row |
|---|---:|---:|---:|
| `public` | 24 | 12 | 5 |
| `results` | 26 | 133 | 9 |
| `budgets` | 22 | 28 | 5 |
| `trace-scale` | 18 | 24 | 3 |
| `summary-scale` | 12 | 18 | 3 |
| `large` | 20 | 10 | 5 |
| `control-budgets` | 18 | 14 | 5 |
| `scale` | 16 | 16 | 3 |

To assemble a comparable log, save each command's JSONL separately.
Tag each row with the corresponding `suite` and the logical `cpu` passed
to `taskset`. Keep the `program` role and `version` from `bench-ai.py`.
For `group_scale.py`, record those fields from the chosen executable
and its `--version` output for each run. Add `sha256` from `sha256sum`
on that exact executable, then concatenate the suites in the order above.
Preserve the individual samples, group statistics and failures.

| Role | Version | Executable SHA-256 |
|---|---|---|
| `rjaq` | 0.14.0 | `adf93445e3bbd8c0fdf93149fb9f9697c3de8fb75c280be3682f359cda634cef` |
| `before` | 0.13.0 | `8d97ddf6cbfd3707ad3c9e4512f7750de8065d6d1f7e58e097972eda521aab9e` |
| `jq` | 1.8.2 | `b1c22172dd303f3be49e935aa56aa48a8b7a46e0bc838b4997d3bb451495870f` |
| `jaq` | 3.2.0 | `6582748a780154f2db96856bf97a075bb38357769d3462c8ab8dfc514cb415e0` |

## Public data

[SWE-smith and BFCL inputs and filters](benchmark-history/reproduction.md#public-data)

## Stable releases

This table and its charts are historical. See the [full comparison](stable-comparison.md) for new runs.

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

The charts highlight rjaq in terracotta and show jq and jaq in warm gray.
On public datasets, each workload has its own scale for each metric so
the smaller BFCL results remain visible. In the other charts, all workloads
share the range printed above each column. The numbers give the medians.

The [chart generator](../scripts/benchmark_charts.py) plots 25 rows from this
English table and copies the archived values to the Chinese tables. Run
`python3 scripts/benchmark_charts.py` then `python3 scripts/check-readmes.py` to verify both reports.

![Public datasets](public-benchmarks.svg)

![Trace filters and span links](trace-benchmarks.svg)

![Grouping call snapshots](group-benchmarks.svg)

![Model context and tool use](ai-benchmarks.svg)

![Group budgets and output](budget-benchmarks.svg)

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

[Trace scaling and joins](benchmark-history/traces-and-joins.md#trace-scaling)

## What changed since rjaq 0.11.0

[Trace scaling and joins](benchmark-history/traces-and-joins.md#what-changed-since-rjaq-0110)

### Two-binary comparison

[Trace scaling and joins](benchmark-history/traces-and-joins.md#two-binary-comparison)

### Trace count and trace size

[Trace scaling and joins](benchmark-history/traces-and-joins.md#trace-count-and-trace-size)

## Grouped sums with a fixed object path

[Grouped and filtered sums](benchmark-history/grouped-and-filtered-sums.md#grouped-sums-with-a-fixed-object-path)

### Reproduce grouped sums with a fixed object path

[Grouped and filtered sums](benchmark-history/grouped-and-filtered-sums.md#reproduce-grouped-sums-with-a-fixed-object-path)

## Nested groups and trace joins

[Trace scaling and joins](benchmark-history/traces-and-joins.md#nested-groups-and-trace-joins)

### Scaling retries and span links

[Trace scaling and joins](benchmark-history/traces-and-joins.md#scaling-retries-and-span-links)

## Streaming summaries and repeated grouping

[Trace scaling and joins](benchmark-history/traces-and-joins.md#streaming-summaries-and-repeated-grouping)

### Separate runs of the two rjaq versions

[Trace scaling and joins](benchmark-history/traces-and-joins.md#separate-runs-of-the-two-rjaq-versions)

## Fixtures and filters

[Trace scaling and joins](benchmark-history/traces-and-joins.md#fixtures-and-filters)

### Out-of-order and high-cardinality traces

[Trace scaling and joins](benchmark-history/traces-and-joins.md#out-of-order-and-high-cardinality-traces)

### Grouping call snapshots

[Trace scaling and joins](benchmark-history/traces-and-joins.md#grouping-call-snapshots)

## Nested groups and output

[Grouping, spill and limits](benchmark-history/grouping-and-spill.md#nested-groups-and-output)

## Disk spill

[Grouping, spill and limits](benchmark-history/grouping-and-spill.md#disk-spill)

## Input planner integration

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#input-planner-integration)

### Results on the same build

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#results-on-the-same-build)

### Rechecks and raw samples

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#rechecks-and-raw-samples)

### What the checks cover

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#what-the-checks-cover)

### Repeating the planner comparison

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#repeating-the-planner-comparison)

## Scalar defaults in indexed summaries

[Indexed summaries and selection](benchmark-history/indexed-summaries-and-selection.md#scalar-defaults-in-indexed-summaries)

### Keeping the array and an indexed default

[Indexed summaries and selection](benchmark-history/indexed-summaries-and-selection.md#keeping-the-array-and-an-indexed-default)

### Original single-field comparison

[Indexed summaries and selection](benchmark-history/indexed-summaries-and-selection.md#original-single-field-comparison)

### Reproduce scalar defaults in indexed summaries

[Indexed summaries and selection](benchmark-history/indexed-summaries-and-selection.md#reproduce-scalar-defaults-in-indexed-summaries)

## Wide summary objects

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#wide-summary-objects)

## Streaming map and add

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#streaming-map-and-add)

### Error order and fallback

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#error-order-and-fallback)

## Counting distinct groups

[Grouping, spill and limits](benchmark-history/grouping-and-spill.md#counting-distinct-groups)

### Explicit group limits

[Grouping, spill and limits](benchmark-history/grouping-and-spill.md#explicit-group-limits)

## Mixed winners in grouped logs

[Grouping, spill and limits](benchmark-history/grouping-and-spill.md#mixed-winners-in-grouped-logs)

### Planned integration after #93 and #98

[Grouping, spill and limits](benchmark-history/grouping-and-spill.md#planned-integration-after-93-and-98)

#### Results on the planned parent

[Grouping, spill and limits](benchmark-history/grouping-and-spill.md#results-on-the-planned-parent)

#### Repeats and controls

[Grouping, spill and limits](benchmark-history/grouping-and-spill.md#repeats-and-controls)

#### Reproduce the integration comparison

[Grouping, spill and limits](benchmark-history/grouping-and-spill.md#reproduce-the-integration-comparison)

### Original standalone comparison on `24f93b4`

[Grouping, spill and limits](benchmark-history/grouping-and-spill.md#original-standalone-comparison-on-24f93b4)

## Filtered sums over nested fields

[Grouped and filtered sums](benchmark-history/grouped-and-filtered-sums.md#filtered-sums-over-nested-fields)

### Reproduce filtered sums over nested fields

[Grouped and filtered sums](benchmark-history/grouped-and-filtered-sums.md#reproduce-filtered-sums-over-nested-fields)

## Summing nested counters

[Nested counters and folds](benchmark-history/sums-and-folds.md#summing-nested-counters)

### Nested counter measurements

[Nested counters and folds](benchmark-history/sums-and-folds.md#nested-counter-measurements)

### Existing controls and nonzero defaults

[Nested counters and folds](benchmark-history/sums-and-folds.md#existing-controls-and-nonzero-defaults)

### Reproduce the nested sums

[Nested counters and folds](benchmark-history/sums-and-folds.md#reproduce-the-nested-sums)

### Published tools on nested counters

[Nested counters and folds](benchmark-history/sums-and-folds.md#published-tools-on-nested-counters)

## Summing optional counters

[Nested counters and folds](benchmark-history/sums-and-folds.md#summing-optional-counters)

### When a fold can release each row

[Nested counters and folds](benchmark-history/sums-and-folds.md#when-a-fold-can-release-each-row)

### Input fold measurements and controls

[Nested counters and folds](benchmark-history/sums-and-folds.md#input-fold-measurements-and-controls)

## Streaming slurped add with a default

[Nested counters and folds](benchmark-history/sums-and-folds.md#streaming-slurped-add-with-a-default)

### Development builds and controls

[Nested counters and folds](benchmark-history/sums-and-folds.md#development-builds-and-controls)

### Published tools on the same JSONL task

[Nested counters and folds](benchmark-history/sums-and-folds.md#published-tools-on-the-same-jsonl-task)

### Reproduce the slurped add measurements

[Nested counters and folds](benchmark-history/sums-and-folds.md#reproduce-the-slurped-add-measurements)

## Signed components of event paths

[Event paths and subtree pruning](benchmark-history/event-paths.md#signed-components-of-event-paths)

### Reproduce the event measurements

[Event paths and subtree pruning](benchmark-history/event-paths.md#reproduce-the-event-measurements)

### Other readers on event paths

[Event paths and subtree pruning](benchmark-history/event-paths.md#other-readers-on-event-paths)

## [Indexed paths with defaults](benchmark-history/paths-and-projections.md#indexed-paths-with-defaults)

### Reproduce the indexed path measurements

[Paths, defaults and projections](benchmark-history/paths-and-projections.md#reproduce-the-indexed-path-measurements)

### Other readers on indexed paths

[Paths, defaults and projections](benchmark-history/paths-and-projections.md#other-readers-on-indexed-paths)

## Fixed fields with defaults

[Paths, defaults and projections](benchmark-history/paths-and-projections.md#fixed-fields-with-defaults)

## Pruning disjoint event subtrees

[Event paths and subtree pruning](benchmark-history/event-paths.md#pruning-disjoint-event-subtrees)

### Development builds

[Event paths and subtree pruning](benchmark-history/event-paths.md#development-builds)

### Reproduce the subtree measurements

[Event paths and subtree pruning](benchmark-history/event-paths.md#reproduce-the-subtree-measurements)

### Other readers on the subtree workload

[Event paths and subtree pruning](benchmark-history/event-paths.md#other-readers-on-the-subtree-workload)

## Fixed array indexes after select

[Indexed summaries and selection](benchmark-history/indexed-summaries-and-selection.md#fixed-array-indexes-after-select)

### Reproduce fixed array indexes after select

[Indexed summaries and selection](benchmark-history/indexed-summaries-and-selection.md#reproduce-fixed-array-indexes-after-select)

## Nested fields in select

[Paths, defaults and projections](benchmark-history/paths-and-projections.md#nested-fields-in-select)

## Fixed object paths

[Paths, defaults and projections](benchmark-history/paths-and-projections.md#fixed-object-paths)

## Literal fields in materialized map

[Paths, defaults and projections](benchmark-history/paths-and-projections.md#literal-fields-in-materialized-map)

### Projection batch 1

[Paths, defaults and projections](benchmark-history/paths-and-projections.md#projection-batch-1)

### Projection batch 2

[Paths, defaults and projections](benchmark-history/paths-and-projections.md#projection-batch-2)

### Projection batch 3

[Paths, defaults and projections](benchmark-history/paths-and-projections.md#projection-batch-3)

### Reproduce the column measurements

[Paths, defaults and projections](benchmark-history/paths-and-projections.md#reproduce-the-column-measurements)

## Single 1 GiB string

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#single-1-gib-string)

## Looking up time zone transitions

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#looking-up-time-zone-transitions)

## Checking for keys and indices

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#checking-for-keys-and-indices)

## Memory and compatibility limits

[Planning, summaries and memory](benchmark-history/planning-and-memory.md#memory-and-compatibility-limits)

## Agent CLI integration on bd1c4a1

[Upgrades and tool selection](benchmark-history/upgrades-and-tools.md#agent-cli-integration-on-bd1c4a1)

### Functional checks

[Upgrades and tool selection](benchmark-history/upgrades-and-tools.md#functional-checks)

### Timing and memory

[Upgrades and tool selection](benchmark-history/upgrades-and-tools.md#timing-and-memory)

## [Counting repeated keys under a grouping budget](benchmark-history/repeated-counts.md#counting-repeated-keys-under-a-grouping-budget)

## [Summing array lengths in wide records](benchmark-history/slurped-lengths.md#summing-array-lengths-in-wide-records)

## [Skipping wide CSV and TSV fields](benchmark-history/delimited-projection.md#skipping-wide-csv-and-tsv-fields)

## Requesting JSON workers

This experiment is historical. On 2026-12-31 we ran a development build with one and four execution threads
on four logical CPUs. For 32,768 rows of one JSONL file, `.n` took 35.34 ms
with workers and 52.01 ms by default. The first complete result took 3.22 ms
with workers and 2.73 ms by default. Peak RSS rose from 2,684 to 3,204 KiB.
Selecting one row in 32 took longer with workers, 32.40 ms versus 22.57 ms.
These are medians of five runs after a warm-up. The worker feature has since been removed.

For the original replay instructions run `git show 43548f8156a33e3f6aeb2f5c0246f36a741450a5:tests/jsonl_order.md` with the recorded builds.
The [builds and fixtures](benchmarks/jsonl-threads/manifest.json) and [raw runs](benchmarks/jsonl-threads/samples.jsonl)
cover 1, 2, 4 and 8 CPUs with files and pipes. Separate
[dispatch checks](benchmarks/jsonl-threads/dispatch.json) count actual thread starts.
The [upgrade report](benchmarks/jsonl-threads/upgrade.json) records the new option.
Check [peer results](benchmarks/jsonl-threads/peers/summary.json) alongside
[malformed input](benchmarks/jsonl-threads/peers/invalid.json) before comparing commands.

## Timing ordered JSONL workers

On 2026-12-31, the internal test adapter processed 32,768 records with
`.n` in 32.49 ms with four workers, down from 43.56 ms in serial mode.
The first complete result took 2.25 ms instead of 1.80 ms. Peak RSS rose
from 2.75 to 3.13 MiB. Sparse selection also took longer, from 20.58 to
23.53 ms. These medians include startup. The public CLI in that build was serial.

The historical test adapter and its replay scripts were retired with the implementation.
The recorded inputs and outcomes remain available in the
[builds and tool survey](benchmarks/jsonl-workers/evidence.json),
[worker activity](benchmarks/jsonl-workers/controls.json),
[compatibility probes](benchmarks/jsonl-workers/probes.jsonl) and
[all six rounds](benchmarks/jsonl-workers/samples.jsonl).

## [Comparing long log memory and spill](benchmark-history/paired-builds.md#comparing-long-log-memory-and-spill)

## [Counting bytes in CSV and TSV records](benchmark-history/delimited-projection.md#counting-bytes-in-csv-and-tsv-records)

## [Reading YAML before EOF](benchmark-history/yaml-stream.md#reading-yaml-before-eof)

## [Counting outcomes under a grouping budget](benchmark-history/repeated-counts.md#counting-outcomes-under-a-grouping-budget)

## [Keeping space for conditional counts](benchmark-history/repeated-counts.md#keeping-space-for-conditional-counts)

## Updating counters in a fold

On 2027-01-02 we compared the verified development builds `1c018ae` and
`400469a` on one Linux CPU. These are local measurements of object
updates, separate from the stable release comparison. Each query
reduced JSONL from stdin into a single object. A counter reference
held by a previous result still requires a copy. Without a reference
the new update can reuse the object.

The table gives medians of five measured runs per build after one
warm-up each. Each pair lists the earlier and later value in order.
Wall time includes process startup and draining stdout. First result
means the first complete line read from a pipe. With one final object,
that measures almost the whole query. Peak RSS comes from GNU time.

| Rows and update | Wall (ms) | First result (ms) | Peak RSS (KiB) |
| --- | ---: | ---: | ---: |
| 8,192 distinct keys, `+= 1` | 677.79 → 10.76 | 677.48 → 10.55 | 9,248 → 4,668 |
| 8,192 distinct keys, nested `.n += 1` | 733.21 → 13.51 | 732.89 → 13.31 | 10,440 → 8,536 |
| 100,000 rows, 64 keys, increment with `\|=` | 206.78 → 95.04 | 206.37 → 94.72 | 2,868 → 2,620 |
| 100,000 rows, 64 keys, assign the last ID | 61.69 → 91.46 | 61.40 → 91.23 | 2,612 → 2,620 |

The last-ID control regressed by 48% in elapsed time and used 8 KiB
more peak RSS. Direct assignment already reused the object. It now
builds a path and reads the previous value even when overwriting it.
Object size still grows with key cardinality.

The [raw samples](benchmarks/counter-updates.jsonl) include trial zero,
the full revisions, binary and input digests, commands and output
digests. The harness alternates run order and checks every successful
output by length, line count and digest against pinned jq. It
rejects any diagnostics or a nonzero status. Only the two rjaq
builds are timed for comparison. To reproduce, run `bazel build //:rjaq`
at each revision, copy each binary outside the checkout, then run

```sh
python3 scripts/measure_logs.py counters --jq "$JQ" \
  --before "$BEFORE" 1c018ae5b5a9ad63043019ae440aac22903ba889 \
  --after "$AFTER" 400469a6e068141ee72136f06529a2f6c3dc386a
```

## Keeping direct overwrites in a fold

We restored the single-key assignment route, skipping the old value
lookup on an overwrite. On 2027-01-02 we used the same counter fixture,
single CPU, five measured trials, warm-ups and jq checks described
above. Each pair shows the median before and after the change.

| Comparison and case | Wall (ms) | First result (ms) | Peak RSS (KiB) |
| --- | ---: | ---: | ---: |
| Intermediate to final, unique | 10.27 → 8.98 | 10.10 → 8.81 | 4,668 → 4,668 |
| Intermediate to final, nested | 12.56 → 12.68 | 12.39 → 12.52 | 8,536 → 8,544 |
| Intermediate to final, repeat | 94.90 → 81.83 | 94.51 → 81.57 | 2,620 → 2,620 |
| Intermediate to final, assign | 91.49 → 59.07 | 90.82 → 58.74 | 2,620 → 2,620 |
| Original to final, unique | 677.46 → 9.47 | 677.09 → 9.27 | 9,248 → 4,668 |
| Original to final, nested | 728.71 → 13.15 | 728.38 → 12.97 | 10,440 → 8,536 |
| Original to final, repeat | 209.94 → 82.59 | 208.67 → 82.21 | 2,868 → 2,620 |
| Original to final, assign | 61.83 → 59.68 | 61.55 → 59.33 | 2,612 → 2,620 |

In the [intermediate comparison](benchmarks/direct-overwrite.jsonl)
the nested case was 0.12 ms slower and used 8 KiB more peak RSS.
In the [full comparison](benchmarks/fold-counters.jsonl) direct assignment
still used 8 KiB more peak RSS. Treat small differences as observations
on this host. Neither run measures memory for a fixed grouping budget.

Repeat the previous command with `--after` set to the verified binary
at `ef4b7110e17c3099e1d38ccf6519f62215060a43` and that full revision.
Use `400469a` and `1c018ae` respectively for the two earlier builds,
with the full revisions above.

## Appending after an empty branch

On 2027-01-02 we ran `reduce range(100000) as $x ([]; empty, . + [$x])`
and the same query without `empty,` on one JSON null. This isolates
the cost of repeatedly copying the growing array. The final array is
still held in memory. Both development builds produced the same compact
output as jq. Medians exclude the warm-up for each build and use five
alternating trials on one CPU. First result includes the entire array and
its final newline. See the [raw samples](benchmarks/append-after-empty.jsonl).

| Case | Wall (ms) | First result (ms) | Peak RSS (KiB) |
| --- | ---: | ---: | ---: |
| Plain append | 10.61 → 10.47 | 10.42 → 10.35 | 6,488 → 6,488 |
| After empty | 17,568.04 → 10.84 | 17,567.68 → 10.62 | 48,216 → 6,488 |

The plain timings were close. Small differences may reflect run-to-run
variation. Reproduce with the verified binaries for the two revisions.

```sh
python3 scripts/measure_logs.py append --jq "$JQ" \
  --before "$BEFORE" ec33319baffd5700408c662dd46b7f1ce2dccd00 \
  --after "$AFTER" e6439de8f9da1445bf6f62df0410761fe1577993
```
