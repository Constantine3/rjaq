# Benchmark comparison

English | [简体中文](stable-comparison.zh-CN.md)

## First result and completion

**Stable release · 2026-12-31** · We ran 7 tools 100 times each with identical arguments. The rjaq command was `rjaq -c .usage.total_tokens < events.jsonl` on 40,000 JSONL records. After one warm-up per tool, each round ran serially in shuffled order with default buffering.

![Median and P95 times to first result and completion for seven CLI tools](benchmark-latency.svg)

Timing starts before launch. The reader records the first newline on the output pipe, then drains both streams and waits for exit. Every run must match all output bytes, write nothing to stderr and exit successfully. P50 is the median and P95 is the 95th ordered observation.

On the left, large markers show medians and the dashed line marks the Pareto frontier. In the shaded area, at least one tool is faster on both measures. On the right, vertical bars and triangles mark P50 and P95 for the first result.

Each faint dot represents one measured `regular` run. All these runs count toward the percentiles. The log also retains round 0 and separate `pause` trials. Compare within each figure. The two experiments differ in timing, output destination and jaq build.

[Latency setup and executables](benchmarks/latency-2026-12-31/manifest.json) · [Individual observations](benchmarks/latency-2026-12-31/samples.jsonl)

## Time and memory across five workloads

**Stable release · 2026-12-30** · Linux x86-64 · 8 available cores · AMD EPYC

After one warm-up, we report separate medians for wall time and peak RSS for verified outputs. Compare tools within each group. Identical commands and native equivalents run separately.

Each column uses the same command with a file redirected to stdin. Cells show medians of 5 runs. Underlining marks column minima. Color shows the ratio to each minimum on a log scale. Mismatches and failures remain visible and unranked.

![Median elapsed time and peak RSS across five workloads](benchmark-workloads.svg)

[Run details](benchmarks/stable.json) · [Programs and commands](benchmarks/stable-tools.json) · [All samples and failures](benchmarks/stable.jsonl)

Expand a group for its command, all results and exclusions. The plots show verified medians as dots and the full range as lines on logarithmic axes.

Grouping SWE-smith attempts by model with the same filter and redirected input took a median of 312.33 ms with qj and 359.15 ms with rjaq. The filename group has its own rjaq baseline.

For grouping, yq projects `model` and `resolved` first. qq slurps JSON to avoid the JSONL reader’s line limit. DuckDB and Polars read files directly. Timings include the query and serialization. We check qsv and dsq bytes and order against each tool’s native output format.

For the two totals, dasel and jp required conversion to a single array. We excluded the converted runs. jql returned indices and jj returned lengths per record. For the model breakdown, jg extracted the grouping fields. Each of the last three commands still needed a separate aggregation.

logq reads files directly. The sq JSONL reader drops arrays from redirected input, so we excluded message and turn counts. We ran jdx only on the wide record, using YAML scalar output for the integer and its final newline. Its wildcard returned the whole array in our JSONL probe.

## Count SWE-smith messages

3,013 records · 369,037,209 bytes

<details><summary>Same command · File redirected to stdin · 8 cores · 7/7 verified</summary>

```sh
rjaq -c -s 'map(.messages | length) | add' < traces.jsonl
```

[Time and memory distribution over 5 runs](stable-swe-messages-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 358.67 | 2.60 | Exact output |
| jq | 2240.00 | 593.00 | Exact output |
| jaq | 1058.69 | 816.42 | Exact output |
| gojq | 1945.85 | 629.53 | Exact output |
| qj | 311.92 | 504.21 | Exact output |
| sjq | 1246.35 | 1422.06 | Exact output |
| zq | 593.60 | 733.75 | Exact output |

</details>

<details><summary>Native equivalents · File path · 8 cores · 18/23 verified</summary>

```sh
rjaq -c -s 'map(.messages | length) | add' traces.jsonl
```

[Time and memory distribution over 5 runs](stable-swe-messages-native-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 350.50 | 2.60 | Exact output |
| dsq | 30135.98 | 2194.71 | Verified native framing |
| DuckDB 1 thread | 1256.54 | 298.06 | Exact output with threads=1 |
| DuckDB 2 threads | 935.82 | 344.61 | Exact output with threads=2 |
| DuckDB 8 threads | 690.33 | 781.25 | Exact output with threads=8 |
| fq | 4816.20 | 3121.09 | Exact output |
| fx | 3907.60 | 2537.88 | Exact output |
| jdx | — | — | Excluded · No equivalent query |
| jello | 997.92 | 25.98 | Exact output |
| jg | 1152.14 | 3.08 | Exact output |
| jj | — | — | Excluded · No equivalent query |
| jp | — | — | Excluded · Requires a separate conversion |
| jql | — | — | Excluded · No equivalent query |
| jsift | — | — | Mismatch · Output bytes differ |
| logq | 2696.95 | 526.34 | Exact output |
| mlr | 3232.39 | 698.32 | Exact output |
| polars | 386.22 | 474.46 | Exact output |
| qq | 18851.75 | 1286.16 | Exact output |
| qsv | 128.90 | 474.44 | Verified native framing |
| SuperDB | 644.80 | 1917.62 | Exact output |
| tq | 903.05 | 638.59 | Exact output |
| trdsql | 3395.52 | 249.12 | Exact output |
| yq | 4168.23 | 1926.83 | Exact output |

</details>

<details><summary>Native equivalents · File redirected to stdin · 8 cores · 1/3 verified</summary>

```sh
rjaq -c -s 'map(.messages | length) | add' < traces.jsonl
```

[Time and memory distribution over 5 runs](stable-swe-messages-stdin-native-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 358.00 | 2.60 | Exact output |
| dasel | — | — | Excluded · Requires a separate conversion |
| sq | — | — | Excluded · Unsupported input |

</details>

## Group SWE-smith attempts by model

3,013 records · 369,037,209 bytes

<details><summary>Same command · File redirected to stdin · 8 cores · 5/7 verified</summary>

```sh
rjaq -c -s 'group_by(.model) | map({model:.[0].model,attempts:length,solved:(map(select(.resolved))|length)})' < traces.jsonl
```

[Time and memory distribution over 5 runs](stable-swe-outcomes-benchmarks.svg)

[Peak RSS comparison](readme-peak-rss.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 359.15 | 2.35 | Exact output |
| jq | 2248.96 | 593.25 | Exact output |
| jaq | 1068.96 | 816.87 | Exact output |
| gojq | — | — | Mismatch · Output bytes differ |
| qj | 312.33 | 504.27 | Exact output |
| sjq | 1251.00 | 1422.30 | Exact output |
| zq | — | — | Failed · Command failed |

</details>

<details><summary>Native equivalents · File path · 8 cores · 17/23 verified</summary>

```sh
rjaq -c -s 'group_by(.model) | map({model:.[0].model,attempts:length,solved:(map(select(.resolved))|length)})' traces.jsonl
```

[Time and memory distribution over 5 runs](stable-swe-outcomes-native-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 352.01 | 2.34 | Exact output |
| dsq | 29842.80 | 2191.20 | Verified native framing |
| DuckDB 1 thread | 293.37 | 94.30 | Exact output with threads=1 |
| DuckDB 2 threads | 174.45 | 128.73 | Exact output with threads=2 |
| DuckDB 8 threads | 93.66 | 249.42 | Exact output with threads=8 |
| fq | 4810.40 | 3120.53 | Exact output |
| fx | 3831.40 | 2082.91 | Exact output |
| jdx | — | — | Excluded · No equivalent query |
| jello | 999.08 | 25.94 | Exact output |
| jg | — | — | Excluded · No equivalent query |
| jj | — | — | Excluded · No equivalent query |
| jp | — | — | Excluded · No equivalent query |
| jql | — | — | Excluded · No equivalent query |
| jsift | — | — | Mismatch · Output bytes differ |
| logq | 155.62 | 13.21 | Exact output |
| mlr | 3229.78 | 663.38 | Exact output |
| polars | 397.56 | 491.84 | Exact output |
| qq | 18860.96 | 1287.16 | Exact output |
| qsv | 113.71 | 469.85 | Verified native framing |
| SuperDB | 381.63 | 762.13 | Exact output |
| tq | 906.72 | 640.55 | Exact output |
| trdsql | 3095.86 | 241.48 | Exact output |
| yq | 4229.26 | 1932.55 | Exact output |

</details>

<details><summary>Native equivalents · File redirected to stdin · 8 cores · 2/3 verified</summary>

```sh
rjaq -c -s 'group_by(.model) | map({model:.[0].model,attempts:length,solved:(map(select(.resolved))|length)})' < traces.jsonl
```

[Time and memory distribution over 5 runs](stable-swe-outcomes-stdin-native-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 358.95 | 2.35 | Exact output |
| dasel | — | — | Excluded · Requires a separate conversion |
| sq | 3244.40 | 1645.73 | Exact output |

</details>

## Count BFCL turns

200 records · 392,651 bytes

<details><summary>Same command · File redirected to stdin · 8 cores · 7/7 verified</summary>

```sh
rjaq -c -s 'map(.question | length) | add' < bfcl.jsonl
```

[Time and memory distribution over 5 runs](stable-bfcl-turns-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 2.79 | 2.60 | Exact output |
| jq | 6.91 | 4.50 | Exact output |
| jaq | 5.84 | 12.56 | Exact output |
| gojq | 7.62 | 7.78 | Exact output |
| qj | 4.09 | 12.34 | Exact output |
| sjq | 6.24 | 5.53 | Exact output |
| zq | 2.90 | 2.04 | Exact output |

</details>

<details><summary>Native equivalents · File path · 8 cores · 18/23 verified</summary>

```sh
rjaq -c -s 'map(.question | length) | add' bfcl.jsonl
```

[Time and memory distribution over 5 runs](stable-bfcl-turns-native-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 3.14 | 2.60 | Exact output |
| dsq | 41.44 | 59.44 | Verified native framing |
| DuckDB 1 thread | 44.77 | 47.20 | Exact output with threads=1 |
| DuckDB 2 threads | 45.44 | 47.00 | Exact output with threads=2 |
| DuckDB 8 threads | 45.56 | 47.45 | Exact output with threads=8 |
| fq | 102.54 | 41.00 | Exact output |
| fx | 16.90 | 21.20 | Exact output |
| jdx | — | — | Excluded · No equivalent query |
| jello | 40.81 | 22.39 | Exact output |
| jg | 3.47 | 1.56 | Exact output |
| jj | — | — | Excluded · No equivalent query |
| jp | — | — | Excluded · Requires a separate conversion |
| jql | — | — | Excluded · No equivalent query |
| jsift | — | — | Mismatch · Output bytes differ |
| logq | 4.11 | 6.59 | Exact output |
| mlr | 29.38 | 41.64 | Exact output |
| polars | 299.24 | 71.82 | Exact output |
| qq | 12.58 | 31.16 | Exact output |
| qsv | 19.89 | 59.03 | Verified native framing |
| SuperDB | 15.11 | 39.99 | Exact output |
| tq | 6.83 | 16.77 | Exact output |
| trdsql | 12.00 | 16.40 | Exact output |
| yq | 18.65 | 23.89 | Exact output |

</details>

<details><summary>Native equivalents · File redirected to stdin · 8 cores · 1/3 verified</summary>

```sh
rjaq -c -s 'map(.question | length) | add' < bfcl.jsonl
```

[Time and memory distribution over 5 runs](stable-bfcl-turns-stdin-native-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 2.60 | 2.60 | Exact output |
| dasel | — | — | Excluded · Requires a separate conversion |
| sq | — | — | Excluded · Unsupported input |

</details>

## Project JSONL token counts

40,000 records · 14,229,526 bytes

<details><summary>Same command · File redirected to stdin · 8 cores · 7/7 verified</summary>

```sh
rjaq -c .usage.total_tokens < events.jsonl
```

[Time and memory distribution over 5 runs](stable-projection-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 56.45 | 2.35 | Exact output |
| jq | 110.61 | 2.25 | Exact output |
| jaq | 104.56 | 10.30 | Exact output |
| gojq | 183.74 | 11.95 | Exact output |
| qj | 6.34 | 52.95 | Exact output |
| sjq | 9.99 | 19.79 | Exact output |
| zq | 12.37 | 17.20 | Exact output |

</details>

<details><summary>Native equivalents · File path · 8 cores · 21/23 verified</summary>

```sh
rjaq -c .usage.total_tokens events.jsonl
```

[Time and memory distribution over 5 runs](stable-projection-native-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 56.29 | 2.35 | Exact output |
| dsq | 366.39 | 122.93 | Verified native framing |
| DuckDB 1 thread | 82.15 | 74.91 | Exact output with threads=1 |
| DuckDB 2 threads | 87.02 | 88.16 | Exact output with threads=2 |
| DuckDB 8 threads | 85.53 | 89.00 | Exact output with threads=8 |
| fq | 16230.05 | 129.07 | Exact output |
| fx | 409.15 | 72.69 | Exact output |
| jdx | — | — | Excluded · No equivalent query |
| jello | 335.36 | 22.40 | Exact output |
| jg | 51.71 | 1.56 | Exact output |
| jj | 31.36 | 22.12 | Exact output |
| jp | — | — | Excluded · Requires a separate conversion |
| jql | 34.21 | 71.21 | Exact output |
| jsift | 7.55 | 8.54 | Exact output |
| logq | 18.08 | 5.59 | Exact output |
| mlr | 293.76 | 100.63 | Exact output |
| polars | 311.51 | 95.72 | Exact output |
| qq | 165.08 | 136.41 | Exact output |
| qsv | 23.49 | 76.38 | Verified native framing |
| SuperDB | 43.43 | 71.24 | Exact output |
| tq | 2694.80 | 14.30 | Exact output |
| trdsql | 203.08 | 20.50 | Exact output |
| yq | 445.79 | 19.02 | Exact output |

</details>

<details><summary>Native equivalents · File redirected to stdin · 8 cores · 3/3 verified</summary>

```sh
rjaq -c .usage.total_tokens < events.jsonl
```

[Time and memory distribution over 5 runs](stable-projection-stdin-native-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 57.02 | 2.35 | Exact output |
| dasel | 296.12 | 154.04 | Exact output |
| sq | 988.06 | 153.98 | Exact output |

</details>

<details><summary>Same command · Pipe · 8 cores · 7/7 verified</summary>

```sh
cat events.jsonl | rjaq -c .usage.total_tokens
```

[Time and memory distribution over 5 runs](stable-projection-pipe-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 59.38 | 2.35 | Exact output |
| jq | 118.40 | 2.25 | Exact output |
| jaq | 106.98 | 10.29 | Exact output |
| gojq | 191.39 | 11.61 | Exact output |
| qj | 17.43 | 32.27 | Exact output |
| sjq | 14.04 | 4.53 | Exact output |
| zq | 13.44 | 3.85 | Exact output |

</details>

<details><summary>Same command · File redirected to stdin · 1 core · 7/7 verified</summary>

```sh
rjaq -c .usage.total_tokens < events.jsonl
```

[Time and memory distribution over 5 runs](stable-projection-single-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 56.59 | 2.35 | Exact output |
| jq | 112.87 | 2.25 | Exact output |
| jaq | 104.66 | 10.33 | Exact output |
| gojq | 208.40 | 11.01 | Exact output |
| qj | 14.84 | 18.04 | Exact output |
| sjq | 9.93 | 19.79 | Exact output |
| zq | 35.45 | 15.39 | Exact output |

</details>

## Skip a 64 MiB trailing field

1 record · 67,108,905 bytes

<details><summary>Same command · File redirected to stdin · 8 cores · 7/7 verified</summary>

```sh
rjaq -c .usage.total_tokens < wide64.json
```

[Time and memory distribution over 5 runs](stable-wide-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 21.21 | 2.35 | Exact output |
| jq | 323.81 | 130.25 | Exact output |
| jaq | 92.18 | 152.34 | Exact output |
| gojq | 172.32 | 262.78 | Exact output |
| qj | 36.39 | 138.03 | Exact output |
| sjq | 16.27 | 65.79 | Exact output |
| zq | 93.42 | 193.00 | Exact output |

</details>

<details><summary>Native equivalents · File path · 8 cores · 22/23 verified</summary>

```sh
rjaq -c .usage.total_tokens wide64.json
```

[Time and memory distribution over 5 runs](stable-wide-native-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 21.07 | 2.35 | Exact output |
| DuckDB 1 thread | 753.66 | 490.89 | Exact output with threads=1 |
| DuckDB 2 threads | 762.98 | 490.64 | Exact output with threads=2 |
| DuckDB 8 threads | 765.66 | 490.91 | Exact output with threads=8 |
| fq | 327.48 | 389.45 | Exact output |
| fx | 356.64 | 374.45 | Exact output |
| jdx | 62.88 | 133.98 | Exact output |
| jello | 169.95 | 214.33 | Exact output |
| jg | 19.51 | 65.56 | Exact output |
| jj | 14.28 | 68.02 | Exact output |
| jp | 227.15 | 272.12 | Exact output |
| jql | 31.02 | 141.23 | Exact output |
| jsift | 69.04 | 64.79 | Exact output |
| logq | 41.07 | 71.09 | Exact output |
| mlr | 327.43 | 284.64 | Exact output |
| polars | 491.66 | 452.68 | Exact output |
| qq | 158.99 | 349.41 | Exact output |
| qsv | 258.77 | 388.42 | Verified native framing |
| SuperDB | 232.84 | 614.68 | Exact output |
| tq | — | — | Failed · Command failed |
| tq (128 MiB) | 83.19 | 158.71 | Exact output with --max-token-bytes 134217728 |
| trdsql | 405.73 | 398.89 | Exact output |
| yq | 257.50 | 526.89 | Exact output |

</details>

<details><summary>Native equivalents · File redirected to stdin · 8 cores · 3/4 verified</summary>

```sh
rjaq -c .usage.total_tokens < wide64.json
```

[Time and memory distribution over 5 runs](stable-wide-stdin-native-benchmarks.svg)

| Tool | Wall time (ms) | Peak RSS (MiB) | Outcome |
|---|---:|---:|---|
| rjaq | 21.48 | 2.35 | Exact output |
| dasel | 191.51 | 393.29 | Exact output |
| dsq | 392.95 | 838.11 | Verified native framing |
| sq | — | — | Failed · Command failed |

</details>

## Reproduce this comparison

A fixed seed shuffles each round. Time includes process startup. GNU time records peak RSS. Inputs are converted before timing. Each run has a 120 second and 4 GiB RSS limit. Failures, limit violations and mismatches stay visible and unranked. DuckDB runs the same SQL with 1, 2 and 8 threads and a 2 GB memory setting. Native framing is checked separately. The single-core CLI control uses 1 logical CPU.

Check the release page, the commit behind the tag and the downloaded digests, or the source commit and local build for a candidate. Offline checks can only validate the recorded evidence. In a private `paths.json`, map each tool to absolute paths for `program` and each key in its `files`, for example `{"jq":{"program":"/opt/bin/jq"}}`. Include `rjaq`. Omit the aliases `duckdb-single`, `duckdb-eight` and `tq-raised`.

Use the Linux setup above with Python supporting `hashlib.file_digest`, the DuckDB Python package, jq, curl, GNU time and util-linux. These commands download pinned inputs and reuse the recorded CPU IDs. If your topology differs, adjust `cpus` to select 8 distinct physical cores. Use a new output directory. Inspect `wall_ns`, `peak_kib`, exit codes and output hashes for each trial.

```sh
mkdir -p inputs
PYTHONPATH=scripts python3 - <<'PY'
from pathlib import Path
import public_data as data
for source in (data.SWE, data.BFCL):
    data.checked(Path('inputs'), source, True)
PY
jq '{channel, rjaq, release}' docs/benchmarks/stable.json > identity.json
cpus=$(jq -r '.cpus | join(",")' docs/benchmarks/stable.json)
taskset -c "$cpus" python3 scripts/stable_trials.py --identity identity.json --paths paths.json --public inputs --output new-run
```

Grouping expects keys in the order `model`, `attempts`, `solved`. Even a change in key order counts as a byte mismatch. To check gojq key order, pipe the rjaq grouping result through `jq -cS .` and compare its digest with gojq’s. The command below shows each expected digest, exit code and output digest, including all zq exits. The first run is the warm-up.

```sh
jq -c 'select(.group == "swe-outcomes") | [.tool, .expected_sha256, [.samples[] | [.exit, .stdout]]]' docs/benchmarks/stable.jsonl
```

## Archive

[Historical comparison](ai-benchmarks.md#stable-releases) · [Raw samples](ai-benchmarks.md#measurement-log) · [Reproduction steps](ai-benchmarks.md#reproduce-the-comparison)
