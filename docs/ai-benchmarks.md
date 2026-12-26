# Measuring rjaq on AI logs

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq home">](../README.md)

[Guide](guide.md) · [Stable releases](#stable-releases) · [Reproduce the comparison](#reproduce-the-comparison)

## Upgrade measurements for group and projection queries

These 44 paired queries compare the Linux x86-64 binaries for two adjacent
releases. The [45-query comparison with jq and jaq](#stable-releases)
uses rjaq 0.14.0. The individual optimization sections below identify
their own development builds.

| Git tag | Executable SHA-256 |
|---|---|
| [v0.15.1](https://github.com/Constantine3/rjaq/tree/v0.15.1) | `1a2cb860905781213df132747a0a9bbadbf21d0180ec5bddb405dab9f3b37001` |
| [v0.16.0](https://github.com/Constantine3/rjaq/tree/v0.16.0) | `cdb674684c4193ae88f621d41967f317153eed5ed7c5515a1ea0e532fc56df46` |

- [Grouped winners](benchmarks/v0.16.0-winners.jsonl). At 400,000 groups,
  a temporary string or a single decimal winner used 54.1% to 60.2% less
  peak RSS. The all-integer case took 2.1% longer and used 0.3% more memory.
  When every group had a decimal winner, time fell 1.5% and peak RSS fell 8.3%.
- [Summaries](benchmarks/v0.16.0-summary.jsonl). For 256 rows with 2,048
  output fields each, repeated lengths took 78.7% less time and distinct
  sums over empty arrays took 78.5% less time. Reading a plain field took
  4.5% less time.
- [Projections](benchmarks/v0.16.0-projections.jsonl). Across 20,000 rows,
  bracket paths took 0.99 to 1.01 times as long as dot paths in 0.16.0.
  At 64 fields, bracket paths took 79.8% less time than in 0.15.1. At
  16 and 32 fields, peak RSS increased by up to 0.3%.
- [General controls](benchmarks/v0.16.0-general.jsonl). Dynamic lookup
  took 2.7% longer and integer reduction took 0.2% longer. The other
  four controls ran faster in this sample.

Each suite ran on CPU 26 of an AMD EPYC 9K65. Each binary ran each case
once to warm up and seven more times in shuffled order. Every run matched
the expected output byte for byte with exit status 0 and empty stderr.
The files record the full arguments, input and output digests and samples.
Small differences can reflect scheduling and process startup costs.

To repeat the measurement, place the executables at the paths below,
choose an available CPU and run from the repository root. Append
`--check-report "docs/benchmarks/v0.16.0-$suite.jsonl"` to check the
recorded samples instead of timing the binaries again.

```sh
for suite in winners summary projections general; do
  taskset -c 26 python3 scripts/bench-queries.py --suite "$suite" \
    --before ./out/v0.15.1/rjaq-linux-x86_64 --rjaq ./bazel-bin/rjaq \
    --repeat 7 --seed 617
done
```

Cells show median **ms / peak RSS in MiB**. Changes use the displayed
medians, relative to 0.15.1.

| Case | 0.15.1 | 0.16.0 | Time change | RSS change |
|---|---:|---:|---:|---:|
| `groups10000.integer` | 3.916 / 3.102 | 3.832 / 2.832 | -2.1% | -8.7% |
| `groups10000.lost` | 4.461 / 3.852 | 3.873 / 2.832 | -13.2% | -26.5% |
| `groups10000.final` | 4.432 / 3.852 | 4.240 / 2.832 | -4.3% | -26.5% |
| `groups10000.early` | 4.425 / 3.602 | 3.774 / 2.832 | -14.7% | -21.4% |
| `groups10000.dense` | 5.503 / 3.602 | 5.145 / 3.332 | -6.5% | -7.5% |
| `groups100000.integer` | 23.589 / 6.602 | 24.059 / 6.332 | +2.0% | -4.1% |
| `groups100000.lost` | 28.128 / 13.602 | 23.981 / 6.332 | -14.7% | -53.4% |
| `groups100000.final` | 28.320 / 13.602 | 26.565 / 6.332 | -6.2% | -53.4% |
| `groups100000.early` | 27.644 / 12.102 | 24.236 / 6.332 | -12.3% | -47.7% |
| `groups100000.dense` | 37.502 / 12.102 | 36.654 / 11.082 | -2.3% | -8.4% |
| `groups400000.integer` | 90.562 / 18.102 | 92.498 / 18.164 | +2.1% | +0.3% |
| `groups400000.lost` | 110.383 / 45.602 | 94.982 / 18.164 | -14.0% | -60.2% |
| `groups400000.final` | 111.684 / 45.602 | 102.532 / 18.164 | -8.2% | -60.2% |
| `groups400000.early` | 107.878 / 39.602 | 93.232 / 18.184 | -13.6% | -54.1% |
| `groups400000.dense` | 143.497 / 39.418 | 141.350 / 36.160 | -1.5% | -8.3% |
| `columns128.repeated` | 7.291 / 2.602 | 5.972 / 2.582 | -18.1% | -0.8% |
| `columns128.plain` | 8.053 / 2.352 | 7.544 / 2.332 | -6.3% | -0.9% |
| `columns128.distinct` | 7.300 / 2.852 | 5.973 / 2.832 | -18.2% | -0.7% |
| `columns256.repeated` | 16.681 / 3.102 | 10.655 / 3.082 | -36.1% | -0.6% |
| `columns256.plain` | 14.860 / 2.602 | 13.784 / 2.582 | -7.2% | -0.8% |
| `columns256.distinct` | 16.503 / 3.352 | 10.793 / 3.332 | -34.6% | -0.6% |
| `columns512.repeated` | 41.200 / 3.602 | 20.410 / 3.582 | -50.5% | -0.6% |
| `columns512.plain` | 27.373 / 2.852 | 25.577 / 2.832 | -6.6% | -0.7% |
| `columns512.distinct` | 40.748 / 4.102 | 20.339 / 4.082 | -50.1% | -0.5% |
| `columns1024.repeated` | 123.501 / 4.602 | 40.521 / 4.582 | -67.2% | -0.4% |
| `columns1024.plain` | 53.282 / 3.352 | 49.824 / 3.332 | -6.5% | -0.6% |
| `columns1024.distinct` | 121.834 / 5.602 | 40.557 / 5.582 | -66.7% | -0.4% |
| `columns2048.repeated` | 401.772 / 6.602 | 85.721 / 6.582 | -78.7% | -0.3% |
| `columns2048.plain` | 107.801 / 4.352 | 102.898 / 4.332 | -4.5% | -0.5% |
| `columns2048.distinct` | 401.911 / 10.039 | 86.222 / 10.027 | -78.5% | -0.1% |
| `columns16.dot` | 32.382 / 40.902 | 28.177 / 40.973 | -13.0% | +0.2% |
| `columns16.bracket` | 84.262 / 40.859 | 28.495 / 40.973 | -66.2% | +0.3% |
| `columns32.dot` | 62.145 / 67.699 | 45.268 / 67.773 | -27.2% | +0.1% |
| `columns32.bracket` | 163.240 / 67.578 | 44.967 / 67.715 | -72.5% | +0.2% |
| `columns33.dot` | 169.832 / 143.762 | 46.103 / 71.598 | -72.9% | -50.2% |
| `columns33.bracket` | 212.753 / 143.711 | 46.283 / 71.602 | -78.2% | -50.2% |
| `columns64.dot` | 293.200 / 213.211 | 75.075 / 116.934 | -74.4% | -45.2% |
| `columns64.bracket` | 372.135 / 213.086 | 75.229 / 116.871 | -79.8% | -45.2% |
| `copy` | 179.865 / 2.352 | 178.887 / 2.059 | -0.5% | -12.5% |
| `dynamic` | 213.777 / 2.352 | 219.496 / 2.059 | +2.7% | -12.5% |
| `update` | 248.496 / 2.352 | 243.715 / 2.332 | -1.9% | -0.9% |
| `sort` | 90.216 / 84.707 | 89.799 / 84.703 | -0.5% | ≈0.0% |
| `input` | 92.695 / 2.316 | 90.857 / 2.309 | -2.0% | -0.3% |
| `int` | 13.703 / 2.316 | 13.726 / 2.309 | +0.2% | -0.3% |

## Choosing comparison tools

Start each benchmark or design review with the user operation, input format
and observable contract. Search for that operation in current project
manuals, release notes and repositories. Follow links to alternatives and
try the relevant ones, including new projects. Recheck commands and the
latest applicable releases on each task. Historical measurements cover
only the builds, tools and cases named there.

Default to the latest published stable artifacts, excluding prereleases.
Verify rjaq against the release and the formula. Keep exact tags, revisions,
build IDs and digests in machine-readable evidence. Label development
builds and historical measurements separately. Use names and observation
dates without version numbers in new benchmark text, tables, charts and
README highlights. The READMEs can select verified strengths with a direct
link to the complete results, including slower cases, failures and exclusions.

| Workload | Starting points for discovery |
|---|---|
| JSON queries | [jq](https://github.com/jqlang/jq), [jaq](https://github.com/01mf02/jaq), [gojq](https://github.com/itchyny/gojq), [6/qj](https://github.com/6/qj), [simdjson/sjq](https://github.com/simdjson/sjq), [Enriquefft/zq](https://github.com/Enriquefft/zq) |
| Record analytics | [Miller](https://github.com/johnkerl/miller), [qsv](https://github.com/dathere/qsv), [DuckDB](https://github.com/duckdb/duckdb), [Polars](https://github.com/pola-rs/polars) |
| YAML | [Mike Farah yq](https://github.com/mikefarah/yq), [PyYAML](https://github.com/yaml/pyyaml) |
| Inspection | [fx](https://github.com/antonmedv/fx), [jqp](https://github.com/noahgorstein/jqp), [jless](https://github.com/PaulJuliusMartinez/jless), [gron](https://github.com/tomnomnom/gron) |

For each project record the date, URL, exact version or revision, build
source, command, observation, limitations and a decision for rjaq. Keep one
result per tool and case. A tool can match one filter and fail another.
Run all applicable peers. Separate identical commands from native equivalents.
Use independent expected bytes and order, status, diagnostics and any file
effects. Check edge cases and malformed input before timing. Record mismatches,
unsupported features, different semantics, unavailable builds and execution
failures with the actual probe or build evidence. Never rank those results.

For timings, keep both rjaq revisions and executable SHA-256 digests. Record
the generator, seed, input size and digest, output checks, host, CPU limits,
concurrency, file or pipe, warmups and interleaved repetitions. Save raw
wall time, peak RSS and relevant temporary I/O under [benchmarks](benchmarks/).
Report slowdowns and memory increases alongside gains in both languages.
Keep the full [correctness and upgrade checks](../CONTRIBUTING.md#test-interpreter-changes)
and pinned references. Use local fixtures in required CI. Survey tools
require no downloads there.

### Completed comparison of raw line status

On 2026-12-26 we checked a Linux script that accepts `ready` with LF or
CRLF but treats a final CR without LF as data. This is an exit-status
comparison, with each tool reading the same three pipes. The
[build and result record](benchmarks/tool-survey-2026-12-26.json) covers
both examples and identifies the qj source build. Put the recorded tools
on `PATH` with their usual executable names.

```sh
for tool in rjaq jq jaq gojq qj sjq zq yq jj
do
  for ending in '\n' '\r\n' '\r'
  do
    status=0
    printf "ready$ending" | "$tool" -Rce '. == "ready"' || status=$?
    printf '%s %s exit %s\n' "$tool" "$ending" "$status"
  done
done
```

Each T is `true\n` with exit 0 and each F is `false\n` with exit 1.
Both have empty stderr. U means exit 1, empty stdout and an unknown
`-R` option on stderr. The links above identify the projects. We also
checked [tidwall/jj](https://github.com/tidwall/jj), a JSON stream editor.

| Tool on Linux x86-64 | LF | CRLF | Final CR | Decision |
|---|---|---|---|---|
| rjaq, jaq | T | T | F | Keep the single CRLF conversion. |
| jq, gojq, qj, sjq | T | F | F | Warn users about a changed branch on CRLF. |
| zq | T | T | T | Preserve a final data CR in rjaq. |
| yq, jj | U | U | U | Exclude these commands from raw-line comparisons. |

### Design example without timing

Should a YAML reader fold an indented `...` into a plain scalar after
a root anchor? On 2026-12-26 we sent the same input to two readers with
identical flags, then checked native YAML interfaces separately.

```sh
printf '&r\nabc\n  ...\n' | rjaq -c --from yaml .
printf '&r\nabc\n  ...\n' | jaq -c --from yaml .
printf '&r\nabc\n  ...\n' | gojq -c --yaml-input .
printf '&r\nabc\n  ...\n' | yq -p yaml -o json -I=0 .
printf '&r\nabc\n  ...\n' | python3 -c 'import sys, yaml; print(repr(yaml.safe_load(sys.stdin)))'
```

rjaq, gojq and yq printed `"abc ..."` and exited 0. PyYAML returned
the same string. jaq exited 5 with an
unexpected end of plain scalar and no stdout. Keep the indented text and
test column-zero boundaries separately, following
[the YAML document marker rule](https://yaml.org/spec/1.2.2/#912-document-markers).
This one document says nothing about parser throughput or general YAML support.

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

### Measurement log

<!-- release-benchmark: historical -->
The [rjaq 0.14.0](benchmarks/v0.14.0.jsonl) historical comparison log has SHA-256
`5df7fc84d928942bd585f26525aba36b9154f7b624ca1e650a435b09a1732416`.
It preserves the [original bytes](https://github.com/Constantine3/rjaq/blob/5eeb86c5cc68dd8dec1fc61529e10beef377a62a/docs/benchmarks/v0.14.0.jsonl).
The 252 successful rows contain 1,676 timed samples. Three more rows
record jq errors without timings. The [release verification archive](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0)
has its own samples. The source comparisons later in this report identify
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

The charts highlight rjaq in terracotta and show jq and jaq in warm gray.
On public datasets, each workload has its own scale for each metric so
the smaller BFCL results remain visible. In the other charts, all workloads
share the range printed above each column. The numbers give the medians.

The [chart generator](../scripts/benchmark_charts.py) reads 25 rows from
this table. Run `python3 scripts/benchmark_charts.py` and
`python3 scripts/check-readmes.py` after changing the measurements.

- Public datasets · [English](public-benchmarks.svg) · [简体中文](public-benchmarks.zh-CN.svg)
- Trace filters and span links · [English](trace-benchmarks.svg) · [简体中文](trace-benchmarks.zh-CN.svg)
- Grouping call snapshots · [English](group-benchmarks.svg) · [简体中文](group-benchmarks.zh-CN.svg)
- Model context and tool use · [English](ai-benchmarks.svg) · [简体中文](ai-benchmarks.zh-CN.svg)
- Group budgets and output · [English](budget-benchmarks.svg) · [简体中文](budget-benchmarks.zh-CN.svg)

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
to repeat this comparison. The [stable table](#stable-releases) uses 0.14.0.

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

## Input planner integration

The [combined check for #44](https://github.com/Constantine3/rjaq/issues/44)
tested the three optimizations on one build. All 13 target filters met
their time and memory limits together in batches 2, 4 and 5. Two different
group counts exceeded their time limits once each. Both passed their two
rechecks. The full-input control still used 93.520 MiB.

Both source builds identify themselves as `rjaq 0.14.0`. The baseline
precedes the introduction of the planner. The candidate includes all
[nine changes](#what-the-checks-cover).

| Source | Executable SHA-256 |
|---|---|
| Before, [`9c8e41a`](https://github.com/Constantine3/rjaq/commit/9c8e41a7e518b764bda4921153aac8eb29c0137e) | `1508de1a60092027088dd39ee565ded7d269c0c88de0fa30239db7e78bfc423c` |
| Candidate, [`9c9ff4b`](https://github.com/Constantine3/rjaq/commit/9c9ff4b46cd394f0e1d44a1a1ecef300493cb99b) | `c5a76c7a068cb8b36672fdb04fa42483e91f158e55f18339a15718069d6c5e59` |

### Results on the same build

These tables use the last complete batch, with one warmup and five
interleaved rounds per filter and build. Cells give independent medians
of **wall time in ms / peak RSS in MiB**. Time change compares the two
builds. The ratio compares each candidate time to the first candidate
time in its family. All runs matched the expected stdout including the
final newline, with empty stderr and exit status 0.

| Filter ID | `9c8e41a` | `9c9ff4b` | Time change | Ratio |
|---|---:|---:|---:|---:|
| `path.direct` | 11.693 / 2.328 | 11.194 / 2.059 | -4.27% | 1.000× |
| `path.pipe` | 21.352 / 34.578 | 11.531 / 2.059 | -46.00% | 1.030× |
| `path.parenthesized` | 20.990 / 34.578 | 11.578 / 2.059 | -44.84% | 1.034× |
| `path.quoted` | 11.492 / 2.328 | 11.394 / 2.059 | -0.85% | 1.018× |
| `fold.map` | 10.873 / 2.328 | 10.994 / 2.344 | +1.11% | 1.000× |
| `fold.parenthesized` | 13.935 / 26.633 | 11.178 / 2.344 | -19.78% | 1.017× |
| `fold.identity` | 14.389 / 26.602 | 11.286 / 2.344 | -21.57% | 1.027× |
| `fold.collect` | 11.032 / 2.328 | 11.238 / 2.344 | +1.86% | 1.022× |
| `group.count` | 41.863 / 6.078 | 40.866 / 6.094 | -2.38% | 1.000× |
| `group.identity` | 112.074 / 93.652 | 40.736 / 6.094 | -63.65% | 0.997× |
| `group.tail` | 111.078 / 93.652 | 41.567 / 6.094 | -62.58% | 1.017× |
| `group.quoted` | 41.209 / 6.078 | 40.649 / 6.094 | -1.36% | 0.995× |
| `group.key-identity` | 254.132 / 117.406 | 40.870 / 6.094 | -83.92% | 1.000× |
| `group.ordinary` | 109.870 / 93.512 | 112.412 / 93.520 | +2.31% | 2.751× |

- [Object paths](#fixed-object-paths) returned `314` past a 32 MiB prompt.
  The two new forms took at most 11.578 ms against a 15.993 ms limit.
- [Array folds](#streaming-map-and-add) returned `16384` for 16,384 rows.
  The two new forms took at most 11.286 ms against a 15.742 ms limit.
- [Distinct counts](#counting-distinct-groups) returned `100000` on
  200,000 rows. The three new forms took at most 41.567 ms against a
  55.126 ms limit. The function wrapper in `group.ordinary` forces the
  ordinary evaluator and is excluded from the targets.

The time limit is 1.25 times the candidate reference median plus 2 ms
for paths and folds, and 1.30 times that median plus 2 ms for counts.
All five batches had the same candidate median peaks of 2.059 MiB for
paths, 2.344 MiB for folds and 6.094 MiB for indexed counts, below the
respective limits of 8, 8 and 12 MiB.

| General control | `9c8e41a` | `9c9ff4b` | Time change |
|---|---:|---:|---:|
| `copy` | 178.462 / 2.328 | 181.984 / 2.059 | +1.97% |
| `dynamic` | 222.118 / 2.328 | 221.060 / 2.059 | -0.48% |
| `update` | 244.860 / 2.328 | 248.854 / 2.059 | +1.63% |
| `sort` | 91.776 / 84.688 | 91.852 / 84.695 | +0.08% |
| `input` | 93.202 / 2.293 | 92.820 / 2.309 | -0.41% |
| `int` | 13.879 / 2.293 | 13.746 / 2.309 | -0.95% |

### Rechecks and raw samples

We repeated both suites twice after `group.identity` exceeded its limit
in batch 1, then twice more after `group.tail` exceeded its limit in
batch 3. The table shows each batch separately. Bold times exceeded the
limit computed from that batch's unrounded `group.count` median. Each
pair of reports has 40 rows and 200 timed samples.

| Batch | Samples | Reference ms | Limit ms | `group.identity` ms | `group.tail` ms | Largest general slowdown |
|---|---|---:|---:|---:|---:|---:|
| 1 | [general](benchmarks/general-planner-9c9ff4b-1.jsonl) · [equivalent](benchmarks/equivalent-planner-9c9ff4b-1.jsonl) | 43.672 | 58.774 | **62.099** | 42.920 | `dynamic` +1.06% |
| 2 | [general](benchmarks/general-planner-9c9ff4b-2.jsonl) · [equivalent](benchmarks/equivalent-planner-9c9ff4b-2.jsonl) | 45.290 | 60.877 | 45.195 | 43.879 | `copy` +2.75% |
| 3 | [general](benchmarks/general-planner-9c9ff4b-3.jsonl) · [equivalent](benchmarks/equivalent-planner-9c9ff4b-3.jsonl) | 42.202 | 56.862 | 41.201 | **57.625** | `copy` +3.18% |
| 4 | [general](benchmarks/general-planner-9c9ff4b-4.jsonl) · [equivalent](benchmarks/equivalent-planner-9c9ff4b-4.jsonl) | 41.327 | 55.725 | 40.919 | 41.235 | `update` +1.62% |
| 5 | [general](benchmarks/general-planner-9c9ff4b-5.jsonl) · [equivalent](benchmarks/equivalent-planner-9c9ff4b-5.jsonl) | 40.866 | 55.126 | 40.736 | 41.567 | `copy` +1.97% |

No general control slowed by both more than 10% and more than 2 ms,
or added over 2 MiB of peak RSS in any batch. The largest increases
were 3.18% in time and 0.016 MiB in peak RSS. Measurements are local
to this machine. CPU affinity still allows contention and variation
in clock speed.

### What the checks cover

Both binaries passed [2,206 planner comparisons](../tests/planner.py)
against the ordinary evaluator, including 94 independently specified
answers. Replaying the same 2,206 commands across the two builds also
matched stdout and stderr byte for byte and preserved every exit status.

- A bad escape after a requested field still invalidated that record.
  An earlier valid record kept its output.
- With `-e`, the [four array folds](#error-order-and-fallback) returned
  `null` and exited 1 on an empty array. When addition failed before a
  later lookup, the lookup error took precedence.
- On two distinct IDs, the [group limit checks](#explicit-group-limits)
  preserved the direct count's statuses 0 and 5 and the three identity
  forms' usage status 2 in both text and JSON diagnostics.

The candidate passed 238 native tests, including all 128 combinations of
input modes and limits, 42 differential cases, 1,027 streaming comparisons,
15 agent CLI tests and 380 spill checks plus formatting comparisons.
The [stream scale suite](../tests/stream_scale.py) passed at 1 GiB.
Both the executable and native test harness matched their Rattle verdicts
byte for byte.

Rattle checks necessary and sufficient **mode conditions** for trying a
reader and the precedence of unmatched limits. In an isolated copy of the source,
we tested two changes separately. Removing `!self.null_input` failed
`events_require`, and adding `!self.seq` failed `events_accept`. Both
failures occurred at the theorem step with the original contracts.
Filter recognition and output equivalence are tested separately.
See the [English guide](guide.md#examples-of-checked-contracts) and
[Chinese guide](guide.zh-CN.md#已验证的合约示例).

<details>
<summary>All nine changes in the measured build</summary>

| Issue | Merged PR | Implementation in `9c9ff4b` |
|---|---|---|
| [#35](https://github.com/Constantine3/rjaq/issues/35) | [#48](https://github.com/Constantine3/rjaq/pull/48) | [Six general queries with independent expected outputs](https://github.com/Constantine3/rjaq/blob/9c9ff4b46cd394f0e1d44a1a1ecef300493cb99b/scripts/bench-queries.py#L37-L65) |
| [#36](https://github.com/Constantine3/rjaq/issues/36) | [#49](https://github.com/Constantine3/rjaq/pull/49) | [Fourteen spellings, including the whole-input control](https://github.com/Constantine3/rjaq/blob/9c9ff4b46cd394f0e1d44a1a1ecef300493cb99b/scripts/bench-queries.py#L67-L108) |
| [#37](https://github.com/Constantine3/rjaq/issues/37) | [#52](https://github.com/Constantine3/rjaq/pull/52) | [One reader choice per file before reading input](https://github.com/Constantine3/rjaq/blob/9c9ff4b46cd394f0e1d44a1a1ecef300493cb99b/src/planner.rt#L30-L84) |
| [#38](https://github.com/Constantine3/rjaq/issues/38) | [#58](https://github.com/Constantine3/rjaq/pull/58) | [Mode eligibility and precedence of unmatched limits](https://github.com/Constantine3/rjaq/blob/9c9ff4b46cd394f0e1d44a1a1ecef300493cb99b/src/planner/mode.rt) |
| [#39](https://github.com/Constantine3/rjaq/issues/39) | [#59](https://github.com/Constantine3/rjaq/pull/59) | [Planned execution compared with a whole-record reader](https://github.com/Constantine3/rjaq/blob/9c9ff4b46cd394f0e1d44a1a1ecef300493cb99b/src/planner/tests/reference.rt) |
| [#40](https://github.com/Constantine3/rjaq/issues/40) | [#60](https://github.com/Constantine3/rjaq/pull/60) | [Read-only view of stages, grouping and path steps](https://github.com/Constantine3/rjaq/blob/9c9ff4b46cd394f0e1d44a1a1ecef300493cb99b/src/planner/view.rt) |
| [#41](https://github.com/Constantine3/rjaq/issues/41) | [#61](https://github.com/Constantine3/rjaq/pull/61) | [Full object paths through pipes and parentheses](https://github.com/Constantine3/rjaq/blob/9c9ff4b46cd394f0e1d44a1a1ecef300493cb99b/src/planner.rt#L90-L112) |
| [#42](https://github.com/Constantine3/rjaq/issues/42) | [#68](https://github.com/Constantine3/rjaq/pull/68) | [Eager map and add across a grouped prefix or identity](https://github.com/Constantine3/rjaq/blob/9c9ff4b46cd394f0e1d44a1a1ecef300493cb99b/src/aggregate.rt#L464-L488) |
| [#43](https://github.com/Constantine3/rjaq/issues/43) | [#67](https://github.com/Constantine3/rjaq/pull/67) | [Distinct count using just the key index](https://github.com/Constantine3/rjaq/blob/9c9ff4b46cd394f0e1d44a1a1ecef300493cb99b/src/aggregate.rt#L507-L531) |

</details>

### Repeating the planner comparison

The runs used CPU 26 on Linux x86-64 (AMD EPYC 9K65), GNU time 1.9,
Python 3.15.3 and Rattle [`3237c14`](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56).
[Build](guide.md#build) the unmodified baseline and save its executable
at `$BEFORE` before building the candidate. From the candidate checkout,
choose the same available CPU for both programs. The following commands
produce and check one new batch.

```sh
BEFORE=./out/issue-44/rjaq-9c8e41a
for suite in general equivalent; do
  taskset -c 26 python3 scripts/bench-queries.py --suite "$suite" --rjaq ./bazel-bin/rjaq \
    --before "$BEFORE" --repeat 5 --seed 617 > "$suite.jsonl" || exit 1
  python3 scripts/bench-queries.py --suite "$suite" --rjaq ./bazel-bin/rjaq \
    --before "$BEFORE" --repeat 5 --seed 617 --check-report "$suite.jsonl" || exit 1
done
```

To check a saved batch without timing it again, use only the second
command with the corresponding JSONL path. The [checker](../scripts/bench-queries.py)
requires matching executable hashes and argument paths and recomputes
medians and ratios. Compare those values with the limits above.

## Wide summary objects

For [#57](https://github.com/Constantine3/rjaq/issues/57), the [summary
reader](../src/aggregate/summary.rt) visits the input tree once to put
borrowed plans in their output positions. It finishes each plan only
when its column is reached. An error in an earlier column still wins,
including when a duplicate output name would replace that value. Missing
arrays still use the ordinary expression. An empty array can yield a
completed `null`. Up to four slots fit inline, and a plain projection
allocates no fold index.

The native test counts one registration and one lookup per fold for one
batch, including reversed registration order. At 128 and 2,048 columns
that is 256 and 4,096 visits respectively. Searching from the beginning
each time previously required 2,098,176 comparisons at the larger width.

Linux x86-64, AMD EPYC 9K65, logical CPU 26, GNU time 1.9 and Python 3.15.3.
After one warmup per case and executable, we ran 7 shuffled rounds
with seed 617. Cells show median **ms / peak RSS in MiB**. Time includes
process startup. Each run checked complete stdout against a Python
reference, empty stderr and exit status 0. Percentages use the displayed
medians. Both source builds reported `rjaq 0.14.0`.

| Source | Executable SHA-256 |
|---|---|
| [`24f93b4`](https://github.com/Constantine3/rjaq/commit/24f93b4b58fa9d948035144014f1506ae7ee7536) | `b192741b313355e903a17e306549b3a70f115d2cefe19d9c08da5ccf336ef9f0` |
| [`357d112`](https://github.com/Constantine3/rjaq/commit/357d11259512148725e5f4fcb364d6168b95afc2) | `89be3039bf8c2e4ee86fadccc333247298343b8487499531a97db6e860781e12` |

Each query builds a fixed object with keys `f0` through the final
column. For 256 copies of `{"x":[1,2],"n":2}`, both `(.x|length)`
and `.n` write 2 in each column. On 256 copies of `{"x":[],"n":null}`,
column I of the distinct case uses `(.x|map(.kI)|add)` and writes `null`.
All 15 complete outputs matched their independent JSON byte strings.

| Width and case | `24f93b4` | `357d112` | Time change | RSS change |
|---|---:|---:|---:|---:|
| 128 · repeated | 7.709 / 2.602 | 5.955 / 2.602 | -22.75% | 0.00% |
| 128 · plain | 7.531 / 2.066 | 7.423 / 2.066 | -1.43% | 0.00% |
| 128 · distinct | 7.630 / 2.852 | 5.857 / 2.852 | -23.24% | 0.00% |
| 256 · repeated | 18.349 / 3.102 | 10.679 / 3.102 | -41.80% | 0.00% |
| 256 · plain | 13.548 / 2.316 | 13.433 / 2.316 | -0.85% | 0.00% |
| 256 · distinct | 17.657 / 3.352 | 10.616 / 3.352 | -39.88% | 0.00% |
| 512 · repeated | 37.796 / 3.602 | 20.067 / 3.602 | -46.91% | 0.00% |
| 512 · plain | 25.082 / 2.566 | 25.253 / 2.566 | +0.68% | 0.00% |
| 512 · distinct | 38.027 / 4.102 | 20.202 / 4.102 | -46.87% | 0.00% |
| 1024 · repeated | 119.578 / 4.602 | 40.170 / 4.602 | -66.41% | 0.00% |
| 1024 · plain | 49.012 / 3.066 | 49.416 / 3.066 | +0.82% | 0.00% |
| 1024 · distinct | 116.182 / 5.602 | 40.144 / 5.602 | -65.45% | 0.00% |
| 2048 · repeated | 381.896 / 6.602 | 85.598 / 6.602 | -77.59% | 0.00% |
| 2048 · plain | 100.101 / 4.066 | 101.716 / 4.066 | +1.61% | 0.00% |
| 2048 · distinct | 379.628 / 10.039 | 85.017 / 10.039 | -77.61% | 0.00% |

At 2,048 columns, repeated and distinct folds took 22.41% and 22.39%
of their earlier times. Doubling the width from 1,024 increased time
by factors of 2.13 and 2.12. Median RSS was unchanged throughout the
sweep. Plain-field time increased up to 1.61% at the widest setting.
The largest general slowdown was 0.52% for sorting.

| General control | `24f93b4` | `357d112` | Time change | RSS change |
|---|---:|---:|---:|---:|
| `copy` | 180.169 / 2.066 | 180.563 / 2.066 | +0.22% | 0.00% |
| `dynamic` | 221.137 / 2.066 | 217.501 / 2.066 | -1.64% | 0.00% |
| `update` | 247.695 / 2.066 | 246.409 / 2.066 | -0.52% | 0.00% |
| `sort` | 90.791 / 84.703 | 91.264 / 84.703 | +0.52% | 0.00% |
| `input` | 95.520 / 2.316 | 93.696 / 2.316 | -1.91% | 0.00% |
| `int` | 14.394 / 2.316 | 13.970 / 2.316 | -2.95% | 0.00% |

Raw samples and output hashes — [summary](benchmarks/summary-slots-24f93b4.jsonl) · [general](benchmarks/general-slots-24f93b4.jsonl).

Save the earlier executable as `./out/24f93b4`, build the second revision
with `bazel build //:rjaq` and run from the repository root. To validate
the committed reports directly, skip the timing command and pass
`docs/benchmarks/$suite-slots-24f93b4.jsonl` to `--check-report`.

```sh
for suite in summary general
do
  set -- --suite "$suite" --rjaq ./bazel-bin/rjaq --before ./out/24f93b4 --repeat 7 --seed 617
  taskset -c 26 python3 scripts/bench-queries.py "$@" > "out/$suite.jsonl" || exit 1
  python3 scripts/bench-queries.py "$@" --check-report "out/$suite.jsonl" || exit 1
done
```

## Streaming map and add

The [#42 change](https://github.com/Constantine3/rjaq/issues/42) lets
`(.rows | map(.n)) | add` and `.rows | map(.n) | . | add` read one array
item at a time. The first row below already used this path. The last row
uses the existing array collection rule. Each of the 16,384 items contains
`"n":1` and a 1 KiB `name` string. Every run printed `16384` followed by a
newline, with exit status 0 and empty stderr.

Both source builds report `rjaq 0.14.0`. The parent is
[`547b82e`](https://github.com/Constantine3/rjaq/commit/547b82ef1420d5d6bb76c227e32c6746b2c93e75).
The [equivalent queries](benchmarks/equivalent-map-add-547b82e.jsonl)
and [general controls](benchmarks/general-map-add-547b82e.jsonl) identify
the binaries by SHA-256. Both builds ran on CPU 26 on Linux x86-64
(AMD EPYC 9K65) with Python 3.15.3 and GNU time 1.9. Each build and
filter had one warmup and five interleaved runs with seed 617.

Cells give independent medians of **wall time in ms / peak RSS in MiB**.
The last column divides the new time by the new time for the first filter.

| Filter | `547b82e` | With #42 | Time change | Relative to first row |
|---|---:|---:|---:|---:|
| `.rows \| map(.n) \| add` | 11.133 / 2.344 | 10.999 / 2.344 | -1.20% | 1.000× |
| `(.rows \| map(.n)) \| add` | 13.969 / 26.609 | 11.149 / 2.344 | -20.19% | 1.014× |
| `.rows \| map(.n) \| . \| add` | 14.099 / 26.613 | 11.109 / 2.344 | -21.21% | 1.010× |
| `[.rows[].n] \| add` | 11.212 / 2.344 | 11.151 / 2.344 | -0.54% | 1.014× |

Both new cases ran below the 15.75 ms limit (1.25 times the first row
plus 2 ms). All four filters stayed below 8 MiB. As a separate check,
increasing each `name` to 64 KiB (1 GiB in total) under a 320 MiB address
space limit gave the same answer and 2.34 MiB peak RSS for each filter
on the updated build.

### Error order and fallback

The two new forms require ordinary JSON records, a fixed array path,
a single mandatory field path as the built-in `map` argument and the
zero-argument built-in `add`. The planner keeps the original filter for
missing or non-array targets. User definitions, multi-result mappers and
mappers reading `input` keep their existing execution paths.

On a valid record, a later field lookup can still take precedence over
an earlier addition error. To replay this case and the empty array, run
each command separately with `-e`.

```sh
printf '%s\n' '{"rows":[]}' | ./bazel-bin/rjaq -ce '(.rows | map(.n)) | add'
printf '%s\n' '{"rows":[{"n":1},{"n":"s"},false]}' | ./bazel-bin/rjaq -ce '.rows | map(.n) | . | add'
```

For all four filters, the empty array prints `null` and exits 1. The second
input gives `Error: cannot index false with "n"`, empty stdout and exit 5.
The [CLI tests](../tests/planner.py) also check a zero-seeded
`reduce .rows[].n as $n (0; . + $n)`. It prints `0` for the first input
and reports `Error: cannot calculate 1 + "s"` for the second. Invalid JSON
anywhere in the record takes precedence over either evaluation error.

<details>
<summary>General controls, object paths and distinct counts</summary>

The first six rows are general controls. None slowed by both more than
10% and more than 2 ms or added more than 2 MiB of peak RSS. The largest
relative slowdown among these controls was 1.03% for `int`. Across both
suites the largest was 4.03% for `group.count`. The ordinary group control
still reads whole records. These are local measurements.

| Case | `547b82e` | With #42 | Time change |
|---|---:|---:|---:|
| `copy` | 182.453 / 2.309 | 181.996 / 2.059 | -0.25% |
| `dynamic` | 221.378 / 2.309 | 223.552 / 2.059 | +0.98% |
| `update` | 246.825 / 2.309 | 249.184 / 2.059 | +0.96% |
| `sort` | 93.522 / 84.699 | 92.185 / 84.695 | -1.43% |
| `input` | 94.295 / 2.309 | 92.531 / 2.309 | -1.87% |
| `int` | 13.540 / 2.309 | 13.679 / 2.309 | +1.03% |
| `path.direct` | 11.688 / 2.309 | 11.507 / 2.059 | -1.55% |
| `path.pipe` | 11.616 / 2.309 | 11.341 / 2.059 | -2.37% |
| `path.parenthesized` | 11.639 / 2.309 | 11.403 / 2.059 | -2.03% |
| `path.quoted` | 11.677 / 2.309 | 11.381 / 2.059 | -2.53% |
| `group.count` | 39.971 / 6.094 | 41.582 / 6.094 | +4.03% |
| `group.identity` | 39.895 / 6.094 | 40.483 / 6.094 | +1.47% |
| `group.tail` | 39.413 / 6.094 | 39.914 / 6.094 | +1.27% |
| `group.quoted` | 39.735 / 6.094 | 40.448 / 6.094 | +1.79% |
| `group.key-identity` | 39.980 / 6.094 | 39.813 / 6.094 | -0.42% |
| `group.ordinary` | 109.258 / 93.523 | 107.137 / 93.520 | -1.94% |

</details>

To repeat the comparison, save the parent executable at `$BEFORE` before
building the updated source. Use the same available CPU for both programs.
The [runner](../scripts/bench-queries.py) checks full stdout, stderr and
status on every run, including warmups.

```sh
BEFORE=./out/issue-42/rjaq-547b82e
for suite in general equivalent; do
  taskset -c 26 python3 scripts/bench-queries.py --suite "$suite" --rjaq ./bazel-bin/rjaq \
    --before "$BEFORE" --repeat 5 --seed 617 > "$suite.jsonl" || exit 1
  python3 scripts/bench-queries.py --suite "$suite" --rjaq ./bazel-bin/rjaq \
    --before "$BEFORE" --repeat 5 --seed 617 --check-report "$suite.jsonl" || exit 1
done
```

## Counting distinct groups

For ordinary JSON input with `-s`, the [#43 change](https://github.com/Constantine3/rjaq/issues/43)
keeps just the key index when a distinct count includes one identity
filter (`.`) in any of the three positions below. It requires the built-in
`group_by` and `length` and a single mandatory field with a literal string
name. The reader validates the rest of each record. Missing and null keys
share a group, while `1` and `"1"` select different groups.

The [fixture](../tests/group_scale.py) contains two shuffled passes over
100,000 IDs. All six filters printed `100000` followed by a newline, with
exit status 0 and empty stderr. The last row uses a function to force
the ordinary evaluator, which still builds the groups.

Both source builds report `rjaq 0.14.0`. The parent is
[`eb97104`](https://github.com/Constantine3/rjaq/commit/eb9710415b1653022dbc6a23beadc3ac872ea4e8).
The [equivalent queries](benchmarks/equivalent-group-count-eb97104.jsonl) and
[general controls](benchmarks/general-group-count-eb97104.jsonl) record
each executable's SHA-256. Both ran on CPU 26 on Linux x86-64 (AMD EPYC
9K65) with Python 3.15.3 and GNU time 1.9. Each build and filter had one
warmup and five interleaved runs with seed 617. Cells give independent
medians of **wall time in ms / peak RSS in MiB**. The last column compares
each new time with the new first row.

| Filter | `eb97104` | With #43 | Time change | Relative to first row |
|---|---:|---:|---:|---:|
| `group_by(.call_id) \| length` | 41.021 / 6.090 | 40.906 / 6.094 | -0.28% | 1.000× |
| `group_by(.call_id) \| . \| length` | 107.322 / 93.664 | 39.745 / 6.094 | -62.97% | 0.972× |
| `(group_by(.call_id) \| length) \| .` | 105.921 / 93.664 | 40.252 / 6.094 | -62.00% | 0.984× |
| `group_by(.["call_id"]) \| length` | 41.693 / 6.090 | 40.348 / 6.094 | -3.23% | 0.986× |
| `group_by(. \| .call_id) \| length` | 236.649 / 117.418 | 40.251 / 6.094 | -82.99% | 0.984× |
| `def ordinary: .; ordinary \| (group_by(.call_id) \| length)` | 104.161 / 93.520 | 108.816 / 93.523 | +4.47% | 2.660× |

The three new cases took 39.745–40.252 ms, below the 55.18 ms limit
(1.30 times the first row plus 2 ms). Peak RSS fell by 87.570–111.324 MiB.
All five filters that use the index stayed below 12 MiB.

### Explicit group limits

The planner checks the existing limit rules before trying the new forms.
On two input lines, `{"call_id":0}` and `{"call_id":1}`, both builds gave
the following results with `-cs`. Errors produced no stdout. The
[CLI tests](../tests/planner.py) check exact text and JSON diagnostics.

| Filter | `--max-group-bytes 1048576` | `--max-groups 1` |
|---|---|---|
| Direct or quoted field, no identity | Exit 0, prints `2` | Exit 5, group limit exceeded |
| Any of the three identity forms above | Exit 2, usage error | Exit 2, usage error |

The parentheses in `(group_by(.call_id) | length) | .` matter for limits.
The existing planner can apply a trailing filter in
`group_by(.call_id) | length | .` after the count, so that spelling still
accepts both options.

<details>
<summary>General controls, paths and folds</summary>

The six general controls ran 0.52%–7.16% slower. None exceeded both
10% and 2 ms of extra time or added more than 2 MiB of peak RSS.
The largest increase was 7.16% for `input`. The ordinary group control
above ran 4.47% slower. These are local measurements.

| Case | `eb97104` | With #43 | Time change |
|---|---:|---:|---:|
| `copy` | 176.138 / 2.305 | 183.012 / 2.309 | +3.90% |
| `dynamic` | 219.694 / 2.305 | 220.834 / 2.309 | +0.52% |
| `update` | 248.060 / 2.305 | 250.623 / 2.309 | +1.03% |
| `sort` | 90.127 / 84.695 | 94.789 / 84.695 | +5.17% |
| `input` | 88.872 / 2.305 | 95.236 / 2.309 | +7.16% |
| `int` | 13.612 / 2.305 | 13.748 / 2.309 | +1.00% |
| `path.direct` | 11.640 / 2.305 | 11.422 / 2.309 | -1.87% |
| `path.pipe` | 11.550 / 2.305 | 11.543 / 2.309 | -0.06% |
| `path.parenthesized` | 11.524 / 2.305 | 11.450 / 2.309 | -0.64% |
| `path.quoted` | 11.663 / 2.305 | 11.628 / 2.309 | -0.31% |
| `fold.map` | 11.078 / 2.340 | 11.384 / 2.344 | +2.76% |
| `fold.parenthesized` | 13.969 / 26.605 | 13.888 / 26.605 | -0.58% |
| `fold.identity` | 13.891 / 26.609 | 13.764 / 26.609 | -0.91% |
| `fold.collect` | 11.280 / 2.340 | 11.252 / 2.344 | -0.25% |

</details>

To repeat the comparison, save the parent executable at `$BEFORE` before
building the updated source. Choose the same available CPU for both.
The [runner](../scripts/bench-queries.py) checks stdout, stderr and status
on every run, including warmups.

```sh
BEFORE=./out/issue-43/rjaq-eb97104
for suite in general equivalent; do
  taskset -c 26 python3 scripts/bench-queries.py --suite "$suite" --rjaq ./bazel-bin/rjaq \
    --before "$BEFORE" --repeat 5 --seed 617 > "$suite.jsonl" || exit 1
  python3 scripts/bench-queries.py --suite "$suite" --rjaq ./bazel-bin/rjaq \
    --before "$BEFORE" --repeat 5 --seed 617 --check-report "$suite.jsonl" || exit 1
done
```

## Mixed winners in grouped logs

For [#56](https://github.com/Constantine3/rjaq/issues/56), each block of
256 group positions owns either integer pairs or general winners. A mixed
rank, value or deferred error promotes only its block. If a later winner
restores all integer pairs, the exact sum can skip sorting again. Mixed
final values still finish in key order. The [implementation](../src/aggregate/winner.rt)
uses the same first-minimum and last-maximum rule in both representations.
[Spill comparisons](../tests/spill.py) exercise both extrema and deferred
errors. Explicit group budgets use their existing separate implementation.

### Planned integration after #93 and #98

The [review of #94](https://github.com/Constantine3/rjaq/pull/94#pullrequestreview-6504642556)
found that the integration parent was faster than the original standalone
baseline. At 400,000 groups the review measured 10.2–12.2% more time
for integers and 23.5–26.7% more for dense decimals on CPUs 18, 24
and 26. Our CPU 26 replay of those two executable hashes also exceeded
both [limits](https://github.com/Constantine3/rjaq/issues/56#issuecomment-8057300352)
at 100,000 and 400,000 groups. The original standalone results are
retained below.

[Revision `dcbc24b`](https://github.com/Constantine3/rjaq/commit/dcbc24b98a0f1824af84243c570387cc375e921d)
keeps the plan once on the table. A general slot holds either a rank
error or the winning rank and projected result. The first row in a block
now selects storage before allocating a buffer. With 400,000 decimal
winners this avoids 1,562 initial integer buffers (the first block
already grew on demand). It also removes the second rank and projection
read on each of the 1,563 transitions. Losing rows still skip projection.
A failed projection can be replaced. A failed rank persists to the
ordered finish.

The integration builds print `rjaq 0.15.0` because they include the
version from #93. These local test trees predate the first release
with this optimization, 0.16.0.

| Build | Git tree | Executable SHA-256 |
|---|---|---|
| Parent, #93 + #98 | `8160a54a28e3507f757686ac847ebd064a5cfaf5` | `f2011e484dc035762f755ba49996e88225369c2a8e93c53c4efa1fa9381c721b` |
| Parent + `aca8370` | `44b74ec6c8b30d7791fe4e982320fd00f64ce4a0` | `97a4b9e5e675c5d17a3659c149367aafed2e40b34c9186e86657f853c9c2a6f3` |
| Parent + `dcbc24b` | `c1e89306df2385622f7e892e5fa35c40613ad38a` | `91da76c207493781f5f24b387d52bbb0b074d4237a5ca791e8c88cf4f520f62c` |
| Standalone `24f93b4` | `37eac204817fb6d61e33627a5a0a1acf32f537c8` | `b192741b313355e903a17e306549b3a70f115d2cefe19d9c08da5ccf336ef9f0` |
| Standalone `dcbc24b` | `6ce9884fdaf5cc1ebbd28573599930c3f1b1410b` | `a44482b80a6c0d8be3ff9a77ced531c8c7bbb3d6097d44034fc0a4a36524bd53` |

The standalone builds both print `rjaq 0.14.0`. All comparisons used
the same inputs and query as the original run below. Linux x86-64,
AMD EPYC 9K65, GNU time 1.9, Python 3.15.3, one warmup per case and
executable, seven shuffled rounds with seed 617. Each pair uses one
logical CPU. The runner checked every byte including LF, empty stderr
and exit 0. Percentages use the displayed medians.

#### Results on the planned parent

CPU 26, median **ms / peak RSS in MiB**. A late string that loses
(`lost`) and one decimal that wins (`final`) each used 17.895 MiB at
400,000 groups, matching the integer control and saving 60.76% relative
to the parent. Dense decimals cost 9.13% more time and 8.89% less RSS.

| Fixture | Output | Parent | Revised | Time change | RSS change |
|---|---:|---:|---:|---:|---:|
| 10000 · integer | `10000` | 4.199 / 3.102 | 3.998 / 2.855 | -4.79% | -7.96% |
| 10000 · lost | `10000` | 4.700 / 3.852 | 4.043 / 2.855 | -13.98% | -25.88% |
| 10000 · final | `10000.5` | 4.708 / 3.852 | 4.324 / 2.855 | -8.16% | -25.88% |
| 10000 · early | `10000` | 4.603 / 3.602 | 4.202 / 2.855 | -8.71% | -20.74% |
| 10000 · dense | `15000.0` | 5.723 / 3.602 | 5.869 / 3.355 | +2.55% | -6.86% |
| 100000 · integer | `100000` | 24.178 / 6.602 | 24.477 / 6.355 | +1.24% | -3.74% |
| 100000 · lost | `100000` | 28.398 / 13.602 | 24.434 / 6.355 | -13.96% | -53.28% |
| 100000 · final | `100000.5` | 28.949 / 13.602 | 26.992 / 6.355 | -6.76% | -53.28% |
| 100000 · early | `100000` | 28.269 / 12.102 | 24.727 / 6.355 | -12.53% | -47.49% |
| 100000 · dense | `150000.0` | 38.562 / 12.102 | 42.124 / 10.820 | +9.24% | -10.59% |
| 400000 · integer | `400000` | 96.718 / 18.102 | 98.065 / 17.895 | +1.39% | -1.14% |
| 400000 · lost | `400000` | 117.145 / 45.602 | 98.293 / 17.895 | -16.09% | -60.76% |
| 400000 · final | `400000.5` | 117.545 / 45.602 | 108.382 / 17.895 | -7.80% | -60.76% |
| 400000 · early | `400000` | 113.602 / 39.602 | 98.197 / 17.914 | -13.56% | -54.76% |
| 400000 · dense | `600000.0` | 149.846 / 39.395 | 163.527 / 35.891 | +9.13% | -8.89% |

| General control | Parent | Revised | Time change | RSS change |
|---|---:|---:|---:|---:|
| `copy` | 182.950 / 2.352 | 181.067 / 2.355 | -1.03% | +0.13% |
| `dynamic` | 217.629 / 2.352 | 220.983 / 2.355 | +1.54% | +0.13% |
| `update` | 247.167 / 2.352 | 248.690 / 2.355 | +0.62% | +0.13% |
| `sort` | 90.466 / 84.703 | 91.514 / 84.707 | +1.16% | +0.00% |
| `input` | 91.302 / 2.316 | 91.312 / 2.320 | +0.01% | +0.17% |
| `int` | 14.074 / 2.316 | 13.902 / 2.320 | -1.22% | +0.17% |

#### Repeats and controls

Time changes versus each batch's own parent follow. The limits for both
elapsed time and RSS were +10% for integers and +15% for dense decimals.
Across the three low-load revised integration batches the largest time
increases were 2.38% and 12.02%. Every integer and dense RSS median in
those batches fell. The standalone control on the last line uses
`24f93b4`.

| Change | CPU | 10k int | 10k dense | 100k int | 100k dense | 400k int | 400k dense |
|---|---:|---:|---:|---:|---:|---:|---:|
| Initial | 26 | +6.30% | +12.89% | +11.86% | +25.64% | +15.68% | +25.66% |
| Revised, busy | 18 | -0.36% | +0.38% | +11.03% | +7.03% | +1.06% | +8.58% |
| Revised | 18 | -5.43% | +2.23% | +2.32% | +6.52% | +2.38% | +8.67% |
| Revised | 24 | -5.81% | -0.78% | +0.30% | +7.94% | -2.57% | +12.02% |
| Revised | 26 | -4.79% | +2.55% | +1.24% | +9.24% | +1.39% | +9.13% |
| Standalone revision | 26 | -5.48% | -5.14% | -2.74% | -0.73% | -2.10% | -1.55% |

The first revised CPU 18 run exceeded the integer limit at 100,000
groups. Mean activity on the sibling CPU was 21.3% and reached 81%.
On the repeat it averaged 0.8%. The earlier busy CPU 26 replay of
`aca8370` had a 39.08% dense slowdown at 400,000 groups. The first
standalone CPU 26 run had 82.9% sibling activity. We kept these
batches separate and repeated them. For the standalone repeat,
`copy`, `dynamic` and `update` each added 0.286 MiB. General elapsed
changes ranged from −4.81% to +1.49%. On the revised integration tree
they ranged from −1.22% to +1.54%.

[CPU samples](benchmarks/winner-cpu-8160a54.json) cover all batches in this table
except the first busy replay. Each sample records elapsed seconds and
the busy percentage of each listed logical CPU from changes in
`/proc/stat` once per second, including the last partial interval.
Busy time excludes idle and I/O wait.

| Before | After | CPU | Winner samples | General samples |
|---|---|---:|---|---|
| `./out/parent` | `./out/failing` | 26 (busy) | [winners](benchmarks/winners-8160a54-aca8370-26-busy.jsonl) | [general](benchmarks/general-8160a54-aca8370-26-busy.jsonl) |
| `./out/parent` | `./out/failing` | 26 | [winners](benchmarks/winners-8160a54-aca8370-26.jsonl) | [general](benchmarks/general-8160a54-aca8370-26.jsonl) |
| `./out/parent` | `./out/variant-a` | 18 (busy) | [winners](benchmarks/winners-8160a54-dcbc24b-18-busy.jsonl) | — |
| `./out/parent` | `./out/variant-a` | 18 | [winners](benchmarks/winners-8160a54-dcbc24b-18.jsonl) | — |
| `./out/parent` | `./out/variant-a` | 24 | [winners](benchmarks/winners-8160a54-dcbc24b-24.jsonl) | — |
| `./out/parent` | `./out/variant-a` | 26 | [winners](benchmarks/winners-8160a54-dcbc24b-26.jsonl) | [general](benchmarks/general-8160a54-dcbc24b-26.jsonl) |
| `./out/base-main` | `./out/standalone-a` | 26 (busy) | [winners](benchmarks/winners-24f93b4-dcbc24b-26-busy.jsonl) | — |
| `./out/base-main` | `./out/standalone-a` | 26 | [winners](benchmarks/winners-24f93b4-dcbc24b-26.jsonl) | [general](benchmarks/general-24f93b4-dcbc24b-26.jsonl) |

#### Reproduce the integration comparison

With the three PR heads available locally, compute the same Git trees
without updating any branch (Git 2.56.1). For each tree, extract
`git archive "$tree"` into a separate empty directory, supply the
same pinned Rattle checkout at `.rattle`, and run `bazel build //:rjaq`.
Check `cmp bazel-bin/rjaq.verdict bazel-bin/rjaq` before saving the
three binaries in the revised directory as `out/parent`, `out/failing`
and `out/variant-a`, in that order.

```sh
parent=$(git merge-tree --write-tree --merge-base=24f93b4 8bd4648 76f166e)
initial=$(git merge-tree --write-tree --merge-base=24f93b4 "$parent" aca8370)
revised=$(git merge-tree --write-tree --merge-base=24f93b4 "$parent" dcbc24b)
printf '%s\n' "$parent" "$initial" "$revised"
```

Run from the revised directory. Use the CPU and exact binary paths in
the table to replay other rows. Use the linked JSONL in place of the
new output for `--check-report` when checking the recorded samples.

```sh
for suite in winners general
do
  set -- --suite "$suite" --before ./out/parent --rjaq ./out/variant-a --repeat 7 --seed 617
  taskset -c 26 python3 scripts/bench-queries.py "$@" > "out/$suite.jsonl" || exit 1
  python3 scripts/bench-queries.py "$@" --check-report "out/$suite.jsonl" || exit 1
done
```

### Original standalone comparison on `24f93b4`

Linux x86-64, AMD EPYC 9K65, logical CPU 26, GNU time 1.9 and Python 3.15.3.
After one warmup per case and executable, we ran 7 shuffled rounds
with seed 617. Cells show median **ms / peak RSS in MiB**. Time includes
process startup. Each run checked complete stdout against a Python
reference, empty stderr and exit status 0. Percentages use the displayed
medians. Both source builds reported `rjaq 0.14.0`.

| Source | Executable SHA-256 |
|---|---|
| [`24f93b4`](https://github.com/Constantine3/rjaq/commit/24f93b4b58fa9d948035144014f1506ae7ee7536) | `b192741b313355e903a17e306549b3a70f115d2cefe19d9c08da5ccf336ef9f0` |
| [`e9d825b`](https://github.com/Constantine3/rjaq/commit/e9d825bc0cc3ee2b4f96559f9854b91b40326028) | `8c2545bd54b7090558927f8a6ca5d2ae9d0c6e992bae1e9a42da00039d3b3fb2` |

The command was `rjaq -cs 'group_by(.k) | map(max_by(.seq) | .n) | add'`.
Each integer key starts at rank 1 with value 1. The integer control
replaces key 0 at ranks 2 and 3 with 0 and 1. In `lost` it sees
`"pending"` then 1 after all keys arrive. In `early` the string comes
immediately after the first row. All three return the group count.
In `final` the replacements are 1 and 1.5, so the result is the count
plus 0.5. In `dense` every key has a single 1.5 and the sum is 1.5 times
the group count. Each answer ends with LF.

| Groups and case | `24f93b4` | `e9d825b` | Time change | RSS change |
|---|---:|---:|---:|---:|
| 10000 · integer | 4.017 / 3.102 | 3.736 / 2.852 | -7.00% | -8.06% |
| 10000 · lost | 4.495 / 3.852 | 3.894 / 2.852 | -13.37% | -25.96% |
| 10000 · final | 4.520 / 3.852 | 4.151 / 2.852 | -8.16% | -25.96% |
| 10000 · early | 4.253 / 3.602 | 3.775 / 2.852 | -11.24% | -20.82% |
| 10000 · dense | 5.878 / 3.602 | 5.818 / 3.602 | -1.02% | 0.00% |
| 100000 · integer | 25.466 / 6.602 | 24.544 / 6.352 | -3.62% | -3.79% |
| 100000 · lost | 29.782 / 13.602 | 24.629 / 6.352 | -17.30% | -53.30% |
| 100000 · final | 30.025 / 13.602 | 26.892 / 6.352 | -10.43% | -53.30% |
| 100000 · early | 28.595 / 12.102 | 24.534 / 6.352 | -14.20% | -47.51% |
| 100000 · dense | 42.419 / 12.102 | 44.393 / 12.316 | +4.65% | +1.77% |
| 400000 · integer | 99.120 / 18.102 | 99.060 / 17.891 | -0.06% | -1.17% |
| 400000 · lost | 115.608 / 45.602 | 95.644 / 17.891 | -17.27% | -60.77% |
| 400000 · final | 117.016 / 45.602 | 105.780 / 17.891 | -9.60% | -60.77% |
| 400000 · early | 111.685 / 39.602 | 95.659 / 17.758 | -14.35% | -55.16% |
| 400000 · dense | 163.494 / 39.395 | 173.042 / 42.102 | +5.84% | +6.87% |

At 400,000 groups both late exceptions used 1.00 times the integer
control's peak RSS and 60.77% less than before. The trade-off is clearest
for dense data at this size, with 5.84% more time and 6.87% more peak
RSS. Across the six general controls, `copy`, `dynamic` and `update`
each gained 0.286 MiB of peak RSS. Times varied by less than 3%.

| General control | `24f93b4` | `e9d825b` | Time change | RSS change |
|---|---:|---:|---:|---:|
| `copy` | 182.152 / 2.066 | 181.214 / 2.352 | -0.51% | +13.84% |
| `dynamic` | 221.322 / 2.066 | 220.603 / 2.352 | -0.32% | +13.84% |
| `update` | 251.457 / 2.066 | 244.250 / 2.352 | -2.87% | +13.84% |
| `sort` | 90.964 / 84.703 | 89.315 / 84.703 | -1.81% | 0.00% |
| `input` | 94.662 / 2.316 | 93.741 / 2.316 | -0.97% | 0.00% |
| `int` | 13.765 / 2.316 | 13.757 / 2.316 | -0.06% | 0.00% |

Raw samples and output hashes — [winners](benchmarks/winners-blocks-24f93b4.jsonl) · [general](benchmarks/general-blocks-24f93b4.jsonl).

Save the earlier executable as `./out/24f93b4`, build the second revision
with `bazel build //:rjaq` and run from the repository root. To validate
the committed reports directly, skip the timing command and pass
`docs/benchmarks/$suite-blocks-24f93b4.jsonl` to `--check-report`.

```sh
for suite in winners general
do
  set -- --suite "$suite" --rjaq ./bazel-bin/rjaq --before ./out/24f93b4 --repeat 7 --seed 617
  taskset -c 26 python3 scripts/bench-queries.py "$@" > "out/$suite.jsonl" || exit 1
  python3 scripts/bench-queries.py "$@" --check-report "out/$suite.jsonl" || exit 1
done
```

## Summing optional counters

[Issue #63](https://github.com/Constantine3/rjaq/issues/63) concerns the
memory needed to sum a counter across many records. With `-nc`, each query
uses `reduce inputs as $r (0; . + TERM)` with the term shown below.
Each JSONL row has `n` set to 1 and a `body` string of 1,024 ASCII bytes.
All three filters printed the row count followed by LF, with status 0
and empty stderr. The explicit conditional also agrees with the default
on missing, false and null counters.

Cells give independent medians of **wall time in ms / peak RSS in MiB**
over five measured runs. Percentages use unrounded medians.

| Rows | Term | `b1e407b` | With #63 | Time change |
|---:|---|---:|---:|---:|
| 8,192 | `$r.n` | 8.524 / 4.598 | 8.245 / 4.602 | -3.28% |
| 8,192 | `($r.n // 0)` | 10.175 / 16.078 | 8.805 / 4.602 | -13.47% |
| 8,192 | `(if $r.n then $r.n else 0 end)` | 9.279 / 4.598 | 8.805 / 4.598 | -5.11% |
| 65,536 | `$r.n` | 53.906 / 4.598 | 50.862 / 4.598 | -5.65% |
| 65,536 | `($r.n // 0)` | 67.729 / 93.844 | 57.011 / 4.602 | -15.83% |
| 65,536 | `(if $r.n then $r.n else 0 end)` | 60.279 / 4.598 | 56.658 / 4.598 | -6.01% |

The median peak RSS for `// 0` stayed at 4.602 MiB as the input grew
eightfold. The limits allow less than 8 MiB at each size and at most
2 MiB of growth. At 65,536 rows the median time of 57.011 ms was below the
75.656 ms limit (1.30 times the conditional median plus 2 ms).
The [Linux scale test](../tests/stream_scale.py) checks memory at both
sizes under a 320 MiB address-space limit.

### When a fold can release each row

A [fold](../src/eval/fold.rt) can have several active accumulators. A
later branch can revisit the same input, so the shared cursor keeps
earlier rows. The new rule selects the existing one-pass loop for
`-n`, the built-in `inputs`, one row variable, a numeric literal seed
and addition of a single mandatory field with a numeric literal default.
The lookup and addition yield one result or an error. The evaluator
still runs the original expression and keeps the current row in memory.

The Rattle contracts check the eligibility decision given those facts.
[Native tests](../src/eval/fold/tests.rt) check the actual cursor choice,
including a redefined `inputs`, optional keys, multiple seeds and a fallback
that reads input. The [CLI tests](../tests/flags.py) exercise branch replay,
early cancellation and error order. After a counter of 2, a string counter
causes an addition error even if the next record is truncated. Truncation
immediately after the valid counter produces an input error. Both cases
exit with status 5 and empty stdout in plain and JSON diagnostic modes.

### Input fold measurements and controls

Both programs report `rjaq 0.14.0` and matched their verdicts from
[Rattle `3237c14`](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56).
The [fold samples](benchmarks/input-fold-b1e407b.jsonl) and
[general controls](benchmarks/general-input-fold-b1e407b.jsonl) include
the command, executable SHA-256 and all measured samples for each build.

| Report label | Build | Git tree under `src/` |
|---|---|---|
| `before` | [`b1e407b`](https://github.com/Constantine3/rjaq/commit/b1e407b82e9fecd287f69b3f44722d66d7a00fa0) | `6b64ea76268acb1cd5f33adedcc492d934371f8a` |
| `rjaq` | With #63 | `4cee3d5cf2ed970c72ac804b98b9881d69781bdf` |

The runner used CPU 26 on a Linux x86-64 host (AMD EPYC 9K65), Python
3.15.3 and GNU time 1.9. Each build and filter ran once to warm up and
five times in shuffled rounds with seed 617. Wall time includes process
launch. The controls use the same units as the first table.

| General control | `b1e407b` | With #63 | Time change |
|---|---:|---:|---:|
| `copy` | 189.969 / 2.062 | 185.156 / 2.062 | -2.53% |
| `dynamic` | 225.410 / 2.062 | 219.494 / 2.062 | -2.62% |
| `update` | 253.386 / 2.062 | 246.163 / 2.062 | -2.85% |
| `sort` | 89.738 / 84.703 | 91.325 / 84.699 | +1.77% |
| `input` | 94.411 / 2.312 | 88.598 / 2.312 | -6.16% |
| `int` | 13.611 / 2.312 | 13.908 / 2.312 | +2.18% |

Sorting took 1.77% longer and integer addition took 2.18% longer.
No control slowed by both more than 10% and more than 2 ms or added
more than 2 MiB of peak RSS on this host.

To reproduce, build `//:rjaq` at `b1e407b` and save the executable at
`./out/issue-63/rjaq-before`. Then run the following from the updated
checkout, choosing an available logical CPU.

```sh
set -eu
bazel build //:rjaq
cmp bazel-bin/rjaq bazel-bin/rjaq.verdict
BEFORE=./out/issue-63/rjaq-before
for suite in input-fold general
do
  set -- --suite "$suite" --rjaq ./bazel-bin/rjaq --before "$BEFORE" --repeat 5 --seed 617
  taskset -c 26 python3 scripts/bench-queries.py "$@" > "$suite.jsonl"
  python3 scripts/bench-queries.py "$@" --check-report "$suite.jsonl"
done
python3 tests/flags.py "$BEFORE"
python3 tests/flags.py ./bazel-bin/rjaq
python3 tests/stream_scale.py ./bazel-bin/rjaq
```

## Indexed paths with defaults

For [#268](https://github.com/Constantine3/rjaq/issues/268), each record has
one message with `usage.total_tokens` set to 314 and an unrelated `content`
string of 8 or 64 MiB. With the larger string, the median peak RSS for both
indexed defaults fell from 66.641 to 2.469 MiB. Every run printed exactly
`314\n`, exited 0 and left stderr empty.

On 2026-12-26 we measured two development builds,
[rjaq before](https://github.com/Constantine3/rjaq/commit/cc42e3dea27ae35602274f82e65f16b143e51144)
and [rjaq candidate](https://github.com/Constantine3/rjaq/commit/484adb04a73c5ca58102283c3b7163843a8ccac1).
Both matched their [Rattle verdicts](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56).
The [build record](benchmarks/indexed-builds-cc42e3d-484adb0.json) identifies
the executables and measurement environment. The [stable comparison](#stable-releases)
uses published binaries separately.

The [indexed samples](benchmarks/indexed-defaults-cc42e3d-484adb0.jsonl)
use `.messages[0].usage.total_tokens` as the direct path. The zero and empty
queries append ` // 0` and ` // empty`. Only those two changed from `records`
to `path` in `--explain`. The piped control appends ` | . // 0` and uses
`path` on both builds. The full-record control wraps the zero query in
`def original: .; original | (...)` to keep `records` on both builds.
The controls agree on this input. A fallback that reads the original record
can change meaning if moved through a pipe.

Cells show independent medians of wall time in ms and peak RSS in MiB.
Time includes process launch. Percentages use unrounded medians.

| Content | Query | rjaq before (ms / MiB) | rjaq candidate (ms / MiB) | Time change |
|---|---|---:|---:|---:|
| 8 MiB | Direct | 6.822 / 2.391 | 7.084 / 2.469 | +3.85% |
| 8 MiB | Zero | 13.120 / 10.641 | 7.115 / 2.469 | -45.77% |
| 8 MiB | Empty | 13.218 / 10.641 | 7.113 / 2.469 | -46.19% |
| 8 MiB | Piped | 6.904 / 2.391 | 7.102 / 2.469 | +2.88% |
| 8 MiB | Full record | 13.057 / 10.641 | 13.274 / 10.719 | +1.67% |
| 64 MiB | Direct | 32.814 / 2.391 | 34.806 / 2.469 | +6.07% |
| 64 MiB | Zero | 81.705 / 66.641 | 34.571 / 2.469 | -57.69% |
| 64 MiB | Empty | 81.773 / 66.641 | 34.734 / 2.469 | -57.52% |
| 64 MiB | Piped | 33.094 / 2.391 | 34.497 / 2.469 | +4.24% |
| 64 MiB | Full record | 81.172 / 66.641 | 82.717 / 66.719 | +1.90% |

All three controls slowed down at both sizes, by 1.67% to 6.07%, and their
median peak RSS increased by 0.078 MiB. The ten existing
[object-field controls](benchmarks/defaults-cc42e3d-484adb0.jsonl) also
took 2.80% to 5.76% longer, with RSS changes from -0.047 to +0.078 MiB.
These are observations on one host. The selected value and values needed
for type errors still have to fit in memory. The reader validates the
entire input record, including skipped siblings.

<details>
<summary>Object-field controls with the same before and after binaries</summary>

| Case | rjaq before (ms / MiB) | rjaq candidate (ms / MiB) | Time change |
|---|---:|---:|---:|
| `prompt8.direct` | 6.830 / 2.391 | 7.036 / 2.344 | +3.02% |
| `prompt8.zero` | 6.963 / 2.391 | 7.197 / 2.469 | +3.36% |
| `prompt8.empty` | 6.940 / 2.391 | 7.134 / 2.344 | +2.80% |
| `prompt64.direct` | 33.127 / 2.391 | 34.679 / 2.344 | +4.68% |
| `prompt64.zero` | 32.937 / 2.391 | 34.836 / 2.469 | +5.76% |
| `prompt64.empty` | 33.055 / 2.391 | 34.918 / 2.344 | +5.63% |
| `nested32.direct` | 18.144 / 2.391 | 19.081 / 2.344 | +5.16% |
| `nested32.zero` | 18.459 / 2.391 | 19.275 / 2.469 | +4.42% |
| `nested32.empty` | 18.278 / 2.391 | 18.983 / 2.344 | +3.85% |
| `nested32.piped` | 18.275 / 2.391 | 19.062 / 2.469 | +4.31% |

</details>

### Reproduce the indexed path measurements

The measurements used Linux x86-64 on logical CPU 6 of an AMD EPYC 7K62,
Python and GNU time. Each suite ran one warm-up round and seven
measured rounds in shuffled order with seed 617. Build each revision above
with `./scripts/setup.sh` and compare `bazel-bin/rjaq` with
`bazel-bin/rjaq.verdict`. Copy the two verified binaries into
`out/issue-268/` as `rjaq-before` and `rjaq-after` in the checkout containing
the new benchmark. Choose an available logical CPU on your machine.

```sh
set -eu
for suite in indexed-defaults defaults
do
  set -- --suite "$suite" --rjaq ./out/issue-268/rjaq-after \
    --before ./out/issue-268/rjaq-before --repeat 7 --seed 617
  taskset -c 6 python3 scripts/bench-queries.py "$@" > "$suite.jsonl"
  python3 scripts/bench-queries.py "$@" --check-report "$suite.jsonl"
done
```

### Other readers on indexed paths

On 2026-12-26 we checked the six JSON query tools in
[#267](https://github.com/Constantine3/rjaq/issues/267) and two more readers
with native path syntax. This task calls for a single noninteractive JSON
query on stdin, with no aggregation, schema inference or table conversion.
The [observations and samples](benchmarks/indexed-peers-cc42e3d-484adb0.jsonl)
give each executable digest, project URL, revision, command, input, expected
output and actual result. This is a separate run from the two-build baseline.

We checked each query on 314, a missing leaf, false, null, zero and an empty
`messages` array (index 0 out of range). Each valid input had to produce
the exact expected bytes, exit 0 and leave stderr empty. The seventh input
put `"tail":[1,]` after the selected value. It had to fail with a diagnostic
and no stdout. The error text and positive exit code may vary. A null
`expected` field denotes this rejection. Only queries passing all seven
checks were timed. Across 210 probes, 26 of 30 tool/query pairs qualified.

Cells show median ms / peak MiB for the 64 MiB string. The same
`-c` and filters ran on all of these tools.

| Linux x86-64 build | Direct | Zero | Empty |
|---|---:|---:|---:|
| rjaq before | 33.368 / 2.391 | 82.315 / 66.641 | 83.662 / 66.641 |
| rjaq candidate | 35.460 / 2.469 | 35.590 / 2.469 | 35.582 / 2.469 |
| [jq](https://github.com/jqlang/jq/releases/tag/jq-1.8.2) | 673.497 / 130.285 | 682.953 / 130.285 | 694.862 / 130.285 |
| [jaq](https://github.com/01mf02/jaq/releases/tag/v3.2.0) | 314.491 / 152.359 | 316.612 / 152.398 | 317.038 / 152.398 |
| [gojq](https://github.com/itchyny/gojq/releases/tag/v0.12.21) | 346.542 / 263.406 | 344.848 / 263.406 | 348.340 / 263.406 |
| [6/qj](https://github.com/6/qj/commit/67569d66af8cb337b6c33e65060cd0a55385eac2) | 82.073 / 203.531 | 80.921 / 203.527 | 82.442 / 203.594 |
| [simdjson/sjq](https://github.com/simdjson/sjq/releases/tag/v0.4.1) | excluded | 74.205 / 129.785 | 72.585 / 129.785 |
| [Enriquefft/zq](https://github.com/Enriquefft/zq/releases/tag/v0.2.3) | 181.509 / 193.207 | 179.558 / 193.203 | 177.630 / 193.207 |

The direct sjq query returned `314` and status 0 for the malformed tail.
Both alternatives rejected it. Keep validating skipped data in rjaq even
when the result is already known. The plain rjaq path again took longer
and used more memory than the previous build at both sizes.

**Native commands.** [Mike Farah yq](https://github.com/mikefarah/yq/releases/tag/v4.55.1)
used `-p json -o json -I=0`. For the empty case we replaced `// empty`
with `| select(. != false and . != null)` because the literal command gave
a lexer error. The three 64 MiB results were 846.803 / 785.957,
843.434 / 786.082 and 852.652 / 786.082 respectively.
[tidwall/jj](https://github.com/tidwall/jj/releases/tag/v1.9.2)
with `-n messages.0.usage.total_tokens` printed nothing for missing,
null and out-of-range values and accepted the invalid tail. Its key path
does not implement the fallback operators. Appending either suffix
produced no output even for 314. All three are excluded.

**复核结果。** 本轮单独比较同一条索引路径和两种默认值写法。每种写法都先检查
正常值、字段缺失、假值、空值、零、数组越界和跳过字段中的语法错误。
直接查询时，sjq 接受了错误输入，故只计入通过检查的两种默认值写法。
yq 的原生写法单列，jj 三项均未纳入计时。上表为 64 MiB 正文下的耗时和峰值常驻内存中位数，
单位为毫秒和 MiB。两个输入规模下，rjaq 的两种默认值写法都减少了耗时和内存用量，
但直接查询都变慢了，峰值内存也略有增加。两种规模的逐次结果和排除依据都在原始记录中。

<details>
<summary>Repeat the peer checks and timings</summary>

Use the release builds above and the two verified rjaq executables. The
qj release required a newer C library, so we built its tagged source with
the locked dependencies and command in the build record.
Check the local binaries against the hashes in the sample file. Use the
recorded arguments on each fixture from `checks` with regular-file stdin.
For example, this invalid tail must be rejected even when a fallback is used.

```sh
printf '%s\n' '{"messages":[{"usage":{"total_tokens":314},"tail":[1,]}]}' > invalid.json
rjaq -c '.messages[0].usage.total_tokens // 0' < invalid.json
```

Use the same CPU, host, seed and round counts as the two-build run above.
The `indexed_defaults` generator in [bench-queries.py](../scripts/bench-queries.py)
writes the same 8 and 64 MiB fixtures. For every matching row, pair its
`argv` with those two cases in that order. Run one process at a time on
CPU 6. The zero-based `positions` arrays record the order within each
round, starting with the warmup. The script's `measure` function times GNU
time and process startup with stdin and stdout redirected to regular files.
It checks status 0, empty stderr and exactly `314\n` on every run.
The 364 measured pairs use ms and MiB. No spill or temporary query data
was involved. These observations apply only to this single-record workload.

</details>

## Fixed fields with defaults

With [#25](https://github.com/Constantine3/rjaq/issues/25), adding `// 0`
or `// empty` to a fixed field lookup no longer keeps an unrelated prompt
in memory. With a 64 MiB prompt, both filters saved 64.250 MiB of peak RSS.
With a 32 MiB prompt inside `usage`, they saved 32.250 MiB. Every filter in
the first table printed exactly `314\n`, exited with status 0 and left stderr empty.

The reader validates each ordinary JSON record before the evaluator runs
the original filter. This rule requires a top-level `//` with mandatory
object keys on the left and a scalar literal or the built-in `empty` on
the right. The [differential tests](../tests/differential.py) check the
scope of the fallback. On `{"usage":{},"tail":{"num":42}}`, the filter
`.usage.total // .tail.num` returns `42`. Moving the fallback into a pipe,
`.usage.total | (. // .tail.num)`, returns `null`. A user-defined
`empty` still takes precedence over the built-in.

Both builds report `rjaq 0.14.0`. The parent
[`8ceeb6c`](https://github.com/Constantine3/rjaq/commit/8ceeb6c344df4b67bcb2703fea4f2bda4a48f302)
has Git tree `2fc71b920818aa0708785f2723580b2d46cd4f9a` under `src/`.
The build with #25 has `6b64ea76268acb1cd5f33adedcc492d934371f8a`.
Both executables matched their verdicts from
[Rattle `3237c14`](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56).
The [field samples](benchmarks/defaults-8ceeb6c.jsonl),
[general controls](benchmarks/general-defaults-8ceeb6c.jsonl) and
[equivalent filters](benchmarks/equivalent-defaults-8ceeb6c.jsonl) record
the executable SHA-256 for `before` (parent) and `rjaq` (with #25).

Measurements used CPU 26 on Linux x86-64 (AMD EPYC 9K65), Python 3.15.3
and GNU time 1.9. Each build and filter ran once to warm up and five times
in shuffled rounds with seed 617. Cells show independent medians of
**wall time in ms / peak RSS in MiB**. Time includes process launch.
Percentages use unrounded medians.

| Prompt | Filter | `8ceeb6c` | With #25 | Time change |
|---|---|---:|---:|---:|
| 8 MiB | `.usage.total_tokens` | 3.928 / 2.062 | 3.905 / 2.062 | -0.60% |
| 8 MiB | `.usage.total_tokens // 0` | 6.365 / 10.312 | 4.077 / 2.062 | -35.94% |
| 8 MiB | `.usage.total_tokens // empty` | 6.242 / 10.312 | 3.887 / 2.062 | -37.72% |
| 64 MiB | `.usage.total_tokens` | 20.894 / 2.062 | 20.382 / 2.062 | -2.45% |
| 64 MiB | `.usage.total_tokens // 0` | 39.925 / 66.312 | 20.443 / 2.062 | -48.80% |
| 64 MiB | `.usage.total_tokens // empty` | 40.649 / 66.312 | 20.224 / 2.062 | -50.25% |
| 32 MiB inside `usage` | `.usage.total` | 11.072 / 2.062 | 11.255 / 2.062 | +1.65% |
| 32 MiB inside `usage` | `.usage.total // 0` | 20.433 / 34.312 | 11.181 / 2.062 | -45.28% |
| 32 MiB inside `usage` | `.usage.total // empty` | 20.358 / 34.312 | 11.152 / 2.062 | -45.22% |
| 32 MiB inside `usage` | `.usage.total \| (. // 0)` | 11.306 / 2.062 | 11.057 / 2.062 | -2.20% |

All 50 measured runs with #25 in this table used 2,112 KiB of peak RSS.
The [scale test](../tests/stream_scale.py) raises the prompt size to 1 GiB
with a 320 MiB address-space limit. The direct lookup and both defaults
each used 2.06 MiB of peak RSS, below the 8 MiB limit.

<details>
<summary>General controls and equivalent filters</summary>

The largest slowdown in the six general controls was 4.05% for `dynamic`.
Among the equivalent filters, `fold.identity` took 2.59% longer. No control
added both more than 10% and more than 2 ms, or more than 2 MiB of peak
RSS. These timings are specific to this host and run.

| Case | `8ceeb6c` | With #25 | Time change |
|---|---:|---:|---:|
| `copy` | 182.389 / 2.062 | 187.100 / 2.062 | +2.58% |
| `dynamic` | 217.356 / 2.062 | 226.158 / 2.062 | +4.05% |
| `update` | 243.914 / 2.062 | 250.257 / 2.062 | +2.60% |
| `sort` | 90.391 / 84.703 | 90.206 / 84.699 | -0.21% |
| `input` | 89.210 / 2.312 | 90.545 / 2.312 | +1.50% |
| `int` | 13.579 / 2.312 | 13.656 / 2.312 | +0.57% |
| `path.direct` | 11.393 / 2.062 | 10.975 / 2.062 | -3.67% |
| `path.pipe` | 11.317 / 2.062 | 10.821 / 2.062 | -4.38% |
| `path.parenthesized` | 11.264 / 2.062 | 11.018 / 2.062 | -2.19% |
| `path.quoted` | 11.449 / 2.062 | 11.037 / 2.062 | -3.60% |
| `fold.map` | 10.364 / 2.348 | 10.533 / 2.348 | +1.63% |
| `fold.parenthesized` | 10.390 / 2.348 | 10.556 / 2.348 | +1.59% |
| `fold.identity` | 10.509 / 2.348 | 10.782 / 2.348 | +2.59% |
| `fold.collect` | 10.419 / 2.348 | 10.456 / 2.348 | +0.35% |
| `group.count` | 40.432 / 6.098 | 40.345 / 6.098 | -0.22% |
| `group.identity` | 40.482 / 6.098 | 40.117 / 6.098 | -0.90% |
| `group.tail` | 40.342 / 6.098 | 40.078 / 6.098 | -0.65% |
| `group.quoted` | 40.257 / 6.098 | 39.898 / 6.098 | -0.89% |
| `group.key-identity` | 39.798 / 6.098 | 39.872 / 6.098 | +0.19% |
| `group.ordinary` | 104.959 / 93.531 | 102.390 / 93.523 | -2.45% |

</details>

To repeat the measurements, build `//:rjaq` at `8ceeb6c` and copy
`bazel-bin/rjaq` to `./out/issue-25/rjaq-before`. From the updated source,
run the following commands with an available logical CPU on your machine.

```sh
set -eu
bazel build //:rjaq
cmp bazel-bin/rjaq bazel-bin/rjaq.verdict
for suite in defaults general equivalent
do
  set -- --suite "$suite" --rjaq ./bazel-bin/rjaq \
    --before ./out/issue-25/rjaq-before --repeat 5 --seed 617
  taskset -c 26 python3 scripts/bench-queries.py "$@" > "$suite.jsonl"
  python3 scripts/bench-queries.py "$@" --check-report "$suite.jsonl"
done
python3 tests/stream_scale.py ./bazel-bin/rjaq
```

## Nested fields in select

The [#50 source build](https://github.com/Constantine3/rjaq/issues/50)
shares the grouping reader's nested projection tree between the fixed
predicate and the output. Each ordinary JSON record has `ok: true`,
`usage.total: 314` and an unused string in `usage.blob`. Both matching and
rejected records still go through JSON validation. Requesting `.usage`
itself retains all its children. An indexed lookup keeps its top-level
member. Optional steps continue through the ordinary evaluator.

Here are the median **ms / peak RSS in MiB** with a 32 MiB string.
The three selectors below output `314` followed by LF, no bytes and
`true` followed by LF respectively. All six commands exit 0 with empty stderr.

| Filter passed with `-c` | `d4bc18e` | #50 | Time change |
|---|---:|---:|---:|
| `select(.ok) \| .usage.total` | 19.920 / 34.312 | 11.100 / 2.066 | -44.28% |
| `select(.ok == false) \| .usage.total` | 20.148 / 34.312 | 10.926 / 2.066 | -45.77% |
| `select(.usage.total == 314) \| .ok` | 19.888 / 34.312 | 10.962 / 2.066 | -44.88% |
| `.usage.total` | 11.239 / 2.062 | 10.846 / 2.066 | -3.49% |
| `{total:.usage.total,ok:.ok}` | 11.161 / 2.062 | 11.163 / 2.066 | +0.01% |
| `def orig: .; orig \| (select(.ok) \| .usage.total)` | 20.230 / 34.562 | 20.248 / 34.566 | +0.09% |

The [selection samples](benchmarks/selection-d4bc18e.jsonl) also include
1 and 8 MiB strings. All three selectors used 2.066 MiB at every size,
down from 3.312, 10.312 and 34.312 MiB. The largest elapsed increases
were 7.49% for `input` in the [general suite](benchmarks/general-select-d4bc18e.jsonl)
and 3.24% for `fold.parenthesized` in the
[equivalent suite](benchmarks/equivalent-select-d4bc18e.jsonl).
Ratios use unrounded medians. The controls' peak RSS rose by 4 KiB.

The run used Linux x86-64, AMD EPYC 9K65, CPU 26, Python 3.15.3 and
GNU time 1.9. CPU affinity does not isolate the host. Each pair ran once
to warm up and five times in shuffled rounds with seed 617. The driver
checks output bytes against independent answers on every run.
Both binaries report `rjaq 0.14.0`. Their SHA-256 digests are

- [d4bc18e](https://github.com/Constantine3/rjaq/commit/d4bc18ec8fecad626154b8558c12b422f9c85246) · `1fe0c5acc280fa9c8d7bb90a48ee928f581be09b20d29e4f73be2567fb45c5d2`
- [6409c00](https://github.com/Constantine3/rjaq/commit/6409c00ba684d081869a8450648b1663f3942038) (#50) · `b192741b313355e903a17e306549b3a70f115d2cefe19d9c08da5ccf336ef9f0`

Build the earlier commit in a separate checkout and copy its executable
to `./out/d4bc18e`. These commands check the archived data. To repeat the
measurements, omit `--check-report "$log"` and save stdout separately.

```sh
bazel build //:rjaq
for suite in selection general equivalent; do
  log=docs/benchmarks/$suite-select-d4bc18e.jsonl
  if [ "$suite" = selection ]; then log=docs/benchmarks/selection-d4bc18e.jsonl; fi
  taskset -c 26 python3 scripts/bench-queries.py --suite "$suite" \
    --rjaq ./bazel-bin/rjaq --before ./out/d4bc18e --repeat 5 --seed 617 --check-report "$log"
done
python3 tests/stream_scale.py ./bazel-bin/rjaq --mib 32
python3 tests/planner.py ./bazel-bin/rjaq
```

## Fixed object paths

The [#41 change](https://github.com/Constantine3/rjaq/issues/41) lets the
reader skip a 32 MiB `usage.prompt` string while looking up `usage.total`
through a pipe or parentheses. The previous build kept all of `usage` for
the pipe and the whole record for the parenthesized filter. Both now read
the same two keys as `.usage.total`. The reader still validates the entire
record before the original filter runs. All four filters printed `314`
followed by a newline with exit status 0 and empty stderr.

This applies to ordinary JSON input with mandatory literal string keys.
Quoted names can contain dots. At that revision, optional lookups, array
indexes, computed keys and alternatives kept their previous plans.

Both source builds report `rjaq 0.14.0`. The parent is
[`de9f908`](https://github.com/Constantine3/rjaq/commit/de9f90830a6b47be2c4b3f239c83c7dfbfadd7a5).
The [query samples](benchmarks/equivalent-path-de9f908.jsonl) and
[general controls](benchmarks/general-path-de9f908.jsonl) identify each
build by its executable SHA-256. Both programs ran on CPU 26 on a
Linux x86-64 host (AMD EPYC 9K65) with Python 3.15.3 and GNU time 1.9.
Each pair of build and filter had one warmup and five interleaved runs.
Cells give independent medians of **wall time in ms / peak RSS in MiB**.
The last column compares each new time with the new `.usage.total` time.

| Filter | `de9f908` | With #41 | Time change | Relative to direct |
|---|---:|---:|---:|---:|
| `.usage.total` | 11.910 / 2.305 | 11.863 / 2.305 | -0.39% | 1.000× |
| `.usage \| .total` | 21.780 / 34.555 | 11.780 / 2.305 | -45.91% | 0.993× |
| `(.usage).total` | 21.631 / 34.555 | 12.011 / 2.305 | -44.47% | 1.013× |
| `.usage["total"]` | 11.962 / 2.305 | 11.548 / 2.305 | -3.46% | 0.973× |

The two improved filters each saved 32.250 MiB of peak RSS. Both ran
within the time limit of 16.83 ms (1.25 times the direct median plus 2 ms).
The [1 GiB streaming suite](../tests/stream_scale.py) also passed on both builds.

<details>
<summary>General controls, folds and grouped counts</summary>

The first six rows are the general controls. None slowed by both more
than 10% and more than 2 ms, or added more than 2 MiB of peak RSS.
The largest slowdown across these two suites was 5.14% for
`group_by(.call_id) | . | length`. These are local measurements.

| Case | `de9f908` | With #41 | Time change |
|---|---:|---:|---:|
| `copy` | 180.473 / 2.305 | 177.177 / 2.305 | -1.83% |
| `dynamic` | 220.447 / 2.305 | 221.334 / 2.305 | +0.40% |
| `update` | 249.538 / 2.305 | 245.090 / 2.305 | -1.78% |
| `sort` | 89.859 / 84.695 | 90.245 / 84.691 | +0.43% |
| `input` | 97.468 / 2.305 | 89.371 / 2.305 | -8.31% |
| `int` | 13.610 / 2.305 | 13.928 / 2.305 | +2.34% |
| `fold.map` | 11.252 / 2.340 | 11.241 / 2.340 | -0.10% |
| `fold.parenthesized` | 14.224 / 26.605 | 14.385 / 26.602 | +1.13% |
| `fold.identity` | 14.285 / 26.609 | 14.449 / 26.605 | +1.15% |
| `fold.collect` | 11.339 / 2.340 | 11.197 / 2.340 | -1.25% |
| `group.count` | 40.807 / 6.090 | 41.166 / 6.090 | +0.88% |
| `group.identity` | 103.406 / 93.664 | 108.726 / 93.660 | +5.14% |
| `group.tail` | 109.002 / 93.664 | 111.060 / 93.660 | +1.89% |
| `group.quoted` | 41.622 / 6.090 | 41.499 / 6.090 | -0.30% |
| `group.key-identity` | 251.342 / 117.418 | 247.121 / 117.414 | -1.68% |
| `group.ordinary` | 109.386 / 93.520 | 107.370 / 93.516 | -1.84% |

</details>

To repeat the comparison, save a copy of the parent executable at
`$BEFORE` before building the updated source. Use the same available
logical CPU for both builds. The [runner](../scripts/bench-queries.py)
checks stdout, stderr and status on every run, including warmups.

```sh
BEFORE=./out/issue-41/rjaq-de9f908
for suite in general equivalent; do
  taskset -c 26 python3 scripts/bench-queries.py --suite "$suite" --rjaq ./bazel-bin/rjaq \
    --before "$BEFORE" --repeat 5 --seed 617 > "$suite.jsonl" || exit 1
  python3 scripts/bench-queries.py --suite "$suite" --rjaq ./bazel-bin/rjaq \
    --before "$BEFORE" --repeat 5 --seed 617 --check-report "$suite.jsonl" || exit 1
done
```

## Literal fields in materialized map

[Issue #54](https://github.com/Constantine3/rjaq/issues/54) compares
`map({f0:.x.y,...})` with `map({f0:.x["y"],...})` on a materialized
array of 20,000 objects. Each row has a nested integer equal to the row
number modulo 97. The projection suite captures the entire compact result
through a pipe and compares it byte for byte with Python's JSON output.
A single ordered field layout now covers both spellings at all widths.
Only mandatory literal string steps on the input qualify. Optional steps,
computed keys and non-object lookups that could fail use ordinary evaluation.

Linux x86-64, AMD EPYC 9K65, logical CPU 26 then 16, GNU time 1.9 and Python 3.15.3.
After one warmup per case and executable, we ran 7 shuffled rounds
with seed 617. Cells show median **ms / peak RSS in MiB**. Time includes
process startup. Each run checked complete stdout against a Python
reference, empty stderr and exit status 0. Percentages use the displayed
medians. Both source builds reported `rjaq 0.14.0`.

| Source | Executable SHA-256 |
|---|---|
| [`24f93b4`](https://github.com/Constantine3/rjaq/commit/24f93b4b58fa9d948035144014f1506ae7ee7536) | `b192741b313355e903a17e306549b3a70f115d2cefe19d9c08da5ccf336ef9f0` |
| [`7725dbc`](https://github.com/Constantine3/rjaq/commit/7725dbc09fb24832a67ddd478cb83ccdd4fd4f23) | `a44e91d8bac84a81e389f4590fb5184c50d97d632d25c6338f5718664cfe2450` |

The first batch crossed the 1.5× time limit at 16 columns. Dot samples
jumped from 27–30 ms to 47–49 ms after round 4. Bracket samples jumped
a round earlier. Both logical CPUs on that core were busy when checked.
We repeated both suites twice on CPU 16 with the same binaries and seed.
All batches are recorded below, including the initial miss.

| Batch | CPU | 16 columns | 32 columns | 33 columns | 64 columns |
|---|---:|---:|---:|---:|---:|
| 1 | 26 | 1.582 / 1.000 | 1.029 / 0.999 | 0.989 / 0.998 | 0.996 / 0.999 |
| 2 | 16 | 1.003 / 1.000 | 0.986 / 0.999 | 1.014 / 1.000 | 0.997 / 0.999 |
| 3 | 16 | 0.984 / 1.000 | 1.003 / 0.999 | 0.998 / 1.000 | 0.997 / 1.001 |

These are updated bracket / dot ratios for **time / peak RSS**. In the
two repeats the highest ratios were 1.014 and 1.001 respectively (rounded).
All dot times fell and dot peak RSS grew by at most 0.16%. Across the three
general controls for copy, dynamic lookup and update the peak increased by
0.289 MiB (13.99%) in every batch. The largest slowdown in the general
suite was 4.73% for integer addition in batch 2.

### Projection batch 1

| Case | `24f93b4` | `7725dbc` | Time change | RSS change |
|---|---:|---:|---:|---:|
| `columns16.dot` | 53.800 / 40.898 | 29.429 / 40.961 | -45.30% | +0.15% |
| `columns16.bracket` | 215.293 / 58.273 | 46.545 / 40.961 | -78.38% | -29.71% |
| `columns32.dot` | 104.292 / 67.699 | 45.178 / 67.762 | -56.68% | +0.09% |
| `columns32.bracket` | 483.055 / 100.930 | 46.499 / 67.699 | -90.37% | -32.92% |
| `columns33.dot` | 172.080 / 143.766 | 76.652 / 71.734 | -55.46% | -50.10% |
| `columns33.bracket` | 537.245 / 143.184 | 75.836 / 71.586 | -85.88% | -50.00% |
| `columns64.dot` | 291.326 / 213.207 | 126.521 / 116.918 | -56.57% | -45.16% |
| `columns64.bracket` | 1849.038 / 283.309 | 125.996 / 116.855 | -93.19% | -58.75% |
| `copy` | 298.896 / 2.066 | 294.555 / 2.355 | -1.45% | +13.99% |
| `dynamic` | 332.202 / 2.066 | 327.989 / 2.355 | -1.27% | +13.99% |
| `update` | 389.679 / 2.066 | 387.906 / 2.355 | -0.45% | +13.99% |
| `sort` | 172.554 / 84.703 | 172.142 / 84.707 | -0.24% | +0.00% |
| `input` | 194.137 / 2.316 | 185.687 / 2.320 | -4.35% | +0.17% |
| `int` | 24.622 / 2.316 | 24.298 / 2.320 | -1.32% | +0.17% |

Raw samples and output hashes — [projections](benchmarks/projections-columns-24f93b4.jsonl) · [general](benchmarks/general-columns-24f93b4.jsonl).

### Projection batch 2

| Case | `24f93b4` | `7725dbc` | Time change | RSS change |
|---|---:|---:|---:|---:|
| `columns16.dot` | 34.586 / 40.895 | 29.835 / 40.957 | -13.74% | +0.15% |
| `columns16.bracket` | 223.538 / 58.273 | 29.938 / 40.957 | -86.61% | -29.72% |
| `columns32.dot` | 61.448 / 67.695 | 45.512 / 67.758 | -25.93% | +0.09% |
| `columns32.bracket` | 535.050 / 100.930 | 44.875 / 67.699 | -91.61% | -32.92% |
| `columns33.dot` | 182.176 / 143.766 | 46.142 / 71.582 | -74.67% | -50.21% |
| `columns33.bracket` | 569.131 / 143.184 | 46.808 / 71.582 | -91.78% | -50.01% |
| `columns64.dot` | 291.346 / 213.207 | 75.372 / 116.918 | -74.13% | -45.16% |
| `columns64.bracket` | 1597.454 / 282.598 | 75.141 / 116.855 | -95.30% | -58.65% |
| `copy` | 185.753 / 2.066 | 182.661 / 2.355 | -1.66% | +13.99% |
| `dynamic` | 224.537 / 2.066 | 219.884 / 2.355 | -2.07% | +13.99% |
| `update` | 254.417 / 2.066 | 251.510 / 2.355 | -1.14% | +13.99% |
| `sort` | 90.897 / 84.703 | 90.956 / 84.707 | +0.06% | +0.00% |
| `input` | 97.347 / 2.316 | 88.165 / 2.320 | -9.43% | +0.17% |
| `int` | 13.877 / 2.316 | 14.534 / 2.320 | +4.73% | +0.17% |

Raw samples and output hashes — [projections](benchmarks/projections-columns-2-24f93b4.jsonl) · [general](benchmarks/general-columns-2-24f93b4.jsonl).

### Projection batch 3

| Case | `24f93b4` | `7725dbc` | Time change | RSS change |
|---|---:|---:|---:|---:|
| `columns16.dot` | 33.092 / 40.895 | 29.626 / 40.961 | -10.47% | +0.16% |
| `columns16.bracket` | 218.584 / 58.273 | 29.145 / 40.961 | -86.67% | -29.71% |
| `columns32.dot` | 62.395 / 67.695 | 45.147 / 67.758 | -27.64% | +0.09% |
| `columns32.bracket` | 493.660 / 101.879 | 45.268 / 67.703 | -90.83% | -33.55% |
| `columns33.dot` | 172.299 / 143.762 | 46.838 / 71.582 | -72.82% | -50.21% |
| `columns33.bracket` | 546.472 / 143.184 | 46.760 / 71.582 | -91.44% | -50.01% |
| `columns64.dot` | 293.364 / 213.242 | 74.299 / 116.922 | -74.67% | -45.17% |
| `columns64.bracket` | 1522.095 / 282.602 | 74.110 / 117.008 | -95.13% | -58.60% |
| `copy` | 184.599 / 2.066 | 182.693 / 2.355 | -1.03% | +13.99% |
| `dynamic` | 224.350 / 2.066 | 218.995 / 2.355 | -2.39% | +13.99% |
| `update` | 255.475 / 2.066 | 250.570 / 2.355 | -1.92% | +13.99% |
| `sort` | 91.545 / 84.703 | 91.551 / 84.707 | +0.01% | +0.00% |
| `input` | 95.958 / 2.316 | 88.302 / 2.320 | -7.98% | +0.17% |
| `int` | 14.174 / 2.316 | 14.113 / 2.320 | -0.43% | +0.17% |

Raw samples and output hashes — [projections](benchmarks/projections-columns-3-24f93b4.jsonl) · [general](benchmarks/general-columns-3-24f93b4.jsonl).

### Reproduce the column measurements

Save the earlier executable as `./out/24f93b4`, build the second revision
with `bazel build //:rjaq` and run from the repository root. To validate
the committed reports directly, skip the timing command and pass
`docs/benchmarks/$suite-columns-3-24f93b4.jsonl` to `--check-report`.

```sh
for suite in projections general
do
  set -- --suite "$suite" --rjaq ./bazel-bin/rjaq --before ./out/24f93b4 --repeat 7 --seed 617
  taskset -c 16 python3 scripts/bench-queries.py "$@" > "out/$suite.jsonl" || exit 1
  python3 scripts/bench-queries.py "$@" --check-report "out/$suite.jsonl" || exit 1
done
```

Use the corresponding filename for each earlier batch and CPU 26 for
batch 1. The existing general and spelling suites keep their inventories.

## Single 1 GiB string

Run this rjaq 0.14.0 comparison on a machine with several GiB of free memory
and disk space. It uses CPU 20 and medians of five runs.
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

The separate [0.14.0 release check](https://github.com/Constantine3/rjaq/blob/v0.14.0/tests/stream_scale.py) ran eight queries under
a 320 MiB virtual address space limit. It required each to stay below
8 MiB peak RSS. On 0.14.0 the error scan peaked at 2.03 MiB. The other
seven queries, including sequence recovery and reconstruction of 16,384
array elements one at a time, each peaked at 2.28 MiB.

```sh
git show v0.14.0:tests/stream_scale.py | taskset -c 20 python3 - /path/to/rjaq-0.14.0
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

## Agent CLI integration on bd1c4a1

Both programs print `rjaq 0.16.0`. This is a development comparison.
The input planning and error changes were measured together.

| Revision | Linux x86-64 executable SHA-256 |
|---|---|
| [0.16.0 release](https://github.com/Constantine3/rjaq/tree/v0.16.0) | `cdb674684c4193ae88f621d41967f317153eed5ed7c5515a1ea0e532fc56df46` |
| [Source bd1c4a1](https://github.com/Constantine3/rjaq/tree/bd1c4a17cd60e60ca48d85142457a224850c740a) | `ef946e4d5653324ddb841bb9a0bc32248a122062c3078928520a351f6b4c8a1f` |

On an AMD EPYC 7K62, each suite used CPU 7, one warm-up and five
shuffled rounds with seed 617. Every run checked exact output bytes.
The logs contain the input, answer and executable digests, sample order,
elapsed milliseconds and peak RSS in MiB. Cells show median ms / median peak RSS in MiB.
Percentages and on/off differences use the unrounded samples.
The source uses the same interpreter as the linked revision. Apply the
benchmark runner from this change to reproduce the added statistics suite.

### Functional checks

The [integration test](../tests/agent_cli.py) runs the synthetic trace through
preflight, plan inspection and execution at 1,048,576 and 4,096 bytes.
Both limits yielded 10 inputs, 6 first-stage keys and one array of two runs.
Only the smaller budget spilled. The 281 output bytes including LF had SHA-256
`8c319d00b6e7b8a8cac13aa1e7f4b2ed53adc4db23887ea29fa1ea3e05cf5d4d`
on both builds. With either budget, `length` failed in all three source modes
with status 2, category `io` and code `unsupported_group_plan`.

The source passed both Rattle verdict comparisons and the
[planner contracts](https://github.com/Constantine3/rjaq/pull/127),
268 native tests, 67 differential cases, 2,830 planner comparisons,
637 spill CLI runs plus formatting comparisons, 1,051 streaming comparisons
with the release baseline and 1,528 cases from the pinned upstream profile.
Run `python3 tests/ci_checks.py` to inject and replay planner and differential
failures, including wrong answers returned by both sides of a comparison.

### Timing and memory

[General controls](benchmarks/agent-bd1c4a1-general.jsonl).
No median increased by both more than 10% and more than 2 ms.
Peak RSS growth stayed below 2 MiB. No second batch was required.

| Query | 0.16.0 | Source | Time change |
|---|---:|---:|---:|
| copy | 648.123 / 2.137 | 648.245 / 2.250 | +0.02% |
| dynamic | 692.167 / 2.262 | 702.335 / 2.250 | +1.47% |
| update | 788.683 / 2.262 | 812.124 / 2.375 | +2.97% |
| sort | 218.113 / 84.840 | 218.355 / 84.832 | +0.11% |
| input | 218.114 / 2.387 | 219.544 / 2.375 | +0.66% |
| int | 32.216 / 2.387 | 35.082 / 2.375 | +8.90% |

[Equivalent spellings](benchmarks/agent-bd1c4a1-equivalent.jsonl).
Across 14 queries the median time changes ranged from -2.11% to +3.78%.
Each spelling is compared with itself on the other executable.

[Reporting cost](benchmarks/agent-bd1c4a1-group-stats.jsonl).
Each run grouped 65,536 input integers into 128 keys and produced one
array of counts. The byte limits were 16,777,216 for memory and 65,536
for spill. With statistics enabled the runner checked the spill route and
output size, plus per-file logical counters on the source build.

| Query | 0.16.0 | Source | Time change |
|---|---:|---:|---:|
| memory.off | 37.597 / 7.262 | 37.458 / 7.250 | -0.37% |
| memory.on | 38.564 / 7.262 | 37.688 / 7.250 | -2.27% |
| spill.off | 102.941 / 2.637 | 101.380 / 2.625 | -1.52% |
| spill.on | 103.202 / 2.637 | 100.874 / 2.625 | -2.26% |

Within the source build, the difference between the on and off medians was
+0.231 ms in memory and -0.506 ms with spills.
For the release it was +0.967 ms and +0.261 ms,
respectively. Small differences can reflect run-to-run variation.

Use the verified release binary at `./out/rjaq-0.16.0` and the checked
source executable at `./bazel-bin/rjaq`. Run from the repository root.
Choose an available CPU on the measurement host.

```sh
for suite in general equivalent group-stats
do
  set -- --suite "$suite" --before ./out/rjaq-0.16.0 --rjaq ./bazel-bin/rjaq --repeat 5 --seed 617
  taskset -c 7 python3 scripts/bench-queries.py "$@" > "out/$suite.jsonl"
  python3 scripts/bench-queries.py "$@" --check-report "out/$suite.jsonl"
done
```
