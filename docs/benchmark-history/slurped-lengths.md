# Array length totals

[Benchmark history](../ai-benchmarks.md)

## Summing array lengths in wide records

On 2026-12-28 a single message with 8 MiB of text took 2,408 KiB peak RSS to count with
`rjaq -cs 'map(.messages | length) | add' data.jsonl`, down from 10,852 KiB.
The development build counts immediate array items as it validates them.
It still reads every item and checks unselected fields. A later occurrence of the same key
replaces the earlier value. Other types keep the existing `length` behavior.

The benefit depends on the plan. A wrapper that keeps the ordinary evaluator
still used 10,856 KiB. The named-file `question` sum on the 1 KiB case
took 2.63 ms instead of 2.51 ms, and peak RSS grew from 2,404 to 2,408 KiB.

[Source revisions and SHA-256](../benchmarks/slurped-lengths/measure/builds.json) · [Inputs and commands](../benchmarks/slurped-lengths/final/manifest.json) · [Raw observations](../benchmarks/slurped-lengths/final/samples.jsonl) · [Medians and exclusions](../benchmarks/slurped-lengths/final/summary.json)

**Source builds on public records**

The columns follow `6cca5774` then `aec05551`. The first workload reads `messages` in SWE-smith traces.
The second workload counts `question` turns in BFCL. Both use a regular file on standard input.
The BFCL input ends without a newline. Both programs returned exactly the expected totals.

We ran one command at a time, offline, on 8 physical cores of an AMD EPYC 9K65 with Linux x86-64 and AVX2.
Each command had an untimed preflight, 1 warm-up and 5 measured rounds in shuffled order (seed 617 plus round).
Each cell shows separate medians for elapsed time in ms from `time.perf_counter_ns()` and peak RSS in KiB from GNU time.
Times include process startup. Every command wrote to regular files and had 120 seconds, 4 GiB RSS
and 16 GiB of virtual address space. A dash means no timing passed all of the required checks.

```sh
rjaq -c -s 'map(.messages | length) | add' < traces.jsonl
rjaq -c -s 'map(.question | length) | add' < bfcl.jsonl
```

| Input | Records | Bytes | Sum | Before | After |
| --- | --- | --- | --- | --- | --- |
| swe-messages | 3013 | 369037209 | 182865 | 541.37 / 10504 | 352.48 / 2408 |
| bfcl-turns | 200 | 392651 | 745 | 3.76 / 2404 | 3.60 / 2408 |

**Published tools on the same public inputs**

[Published tool builds](https://github.com/Constantine3/rjaq/blob/0104ee9fde1be845faf15ed573096ef7bbee6e6e/docs/benchmarks/stable-tools.json) · [Stable run manifest](https://github.com/Constantine3/rjaq/blob/0104ee9fde1be845faf15ed573096ef7bbee6e6e/docs/benchmarks/stable.json) · [Stable samples](https://github.com/Constantine3/rjaq/blob/0104ee9fde1be845faf15ed573096ef7bbee6e6e/docs/benchmarks/stable.jsonl)

These published measurements come from the separate stable run on the same day.
That run shuffled commands separately starting from seed 617, with 1 warm-up and 5 measured rounds and no separate preflight.
The stable runner imposed no separate address space limit.
We checked both input digests, totals, CPU count and the `rjaq` arguments against that run.
Each public input had 25 verified and 6 excluded configurations. `jsift` also returned
a different answer. The 7 matching CLI commands read standard input. Other commands
use native queries, with file and standard input results kept separate.

| Mode | Input | Tool | SWE-smith | BFCL |
| --- | --- | --- | --- | --- |
| same-cli | stdin-file | rjaq | 543.31 / 9572 | 3.75 / 2404 |
| same-cli | stdin-file | jq | 2298.20 / 607228 | 8.08 / 4604 |
| same-cli | stdin-file | jaq | 3717.18 / 780932 | 7.03 / 12824 |
| same-cli | stdin-file | gojq | 2004.86 / 621788 | 8.64 / 7968 |
| same-cli | stdin-file | qj | 1215.08 / 506328 | 5.19 / 12612 |
| same-cli | stdin-file | sjq | 1282.27 / 1456116 | 7.46 / 5664 |
| same-cli | stdin-file | zq | 601.93 / 751360 | 3.66 / 2092 |
| native | file | rjaq | 545.44 / 10384 | 3.73 / 2404 |
| native | file | dsq | 32872.34 / 2245772 | 48.17 / 61108 |
| native | file | duckdb | 989.08 / 353704 | 54.01 / 49024 |
| native | file | duckdb-eight | 760.89 / 797932 | 53.76 / 49132 |
| native | file | duckdb-single | 1310.69 / 304804 | 53.57 / 48440 |
| native | file | fq | 5127.69 / 3195164 | 127.18 / 41676 |
| native | file | fx | 4002.02 / 2598632 | 20.32 / 21972 |
| native | file | jdx | excluded | excluded |
| native | file | jello | 1071.06 / 26340 | 49.27 / 22824 |
| native | file | jg | 1217.35 / 3220 | 4.04 / 1600 |
| native | file | jj | excluded | excluded |
| native | file | jp | excluded | excluded |
| native | file | jql | excluded | excluded |
| native | file | jsift | mismatch | mismatch |
| native | file | logq | 6731.16 / 533292 | 4.96 / 6744 |
| native | file | mlr | 3412.69 / 702100 | 32.40 / 42836 |
| native | file | polars | 510.90 / 503744 | 355.02 / 71808 |
| native | file | qq | 19108.56 / 1317156 | 14.21 / 31908 |
| native | file | qsv | 140.25 / 486152 | 22.29 / 60572 |
| native | file | tq | 1923.08 / 637864 | 8.05 / 17124 |
| native | file | trdsql | 3553.87 / 263240 | 14.03 / 16780 |
| native | file | yq | 4527.61 / 2068260 | 23.50 / 23956 |
| native | stdin-file | rjaq | 535.20 / 10500 | 3.42 / 2404 |
| native | stdin-file | dasel | excluded | excluded |
| native | stdin-file | sq | excluded | excluded |

**Synthetic records and ordinary controls**

Each input has a single flat array. The first two contain 1 object with 1 KiB or 8 MiB of ASCII text.
The third contains 131,072 small objects. Run the same commands with `messages` replaced by
`question` or `turns`. The first 2 commands sum lengths, the third counts per record
and the last forces ordinary evaluation. In that order, the columns below show before → after.

```sh
rjaq -c -s 'map(.messages | length) | add' < data.jsonl
rjaq -cs 'map(.messages | length) | add' data.jsonl
rjaq -c '.messages | length' data.jsonl
rjaq -cs 'def ordinary: .; ordinary | (map(.messages | length) | add)' data.jsonl
```

| Field | Input | Sum via stdin | Sum via file | Per record | Ordinary |
| --- | --- | --- | --- | --- | --- |
| messages | smaller | 2.54 / 2404 → 2.40 / 2408 | 2.63 / 2404 → 2.64 / 2408 | 2.64 / 2404 → 2.73 / 2408 | 2.74 / 2404 → 2.84 / 2408 |
| messages | larger | 7.80 / 10852 → 5.11 / 2408 | 7.49 / 10852 → 5.30 / 2408 | 5.16 / 2404 → 4.96 / 2408 | 7.92 / 10852 → 7.54 / 10856 |
| messages | many | 38.24 / 45668 → 13.43 / 2408 | 26.24 / 46632 → 13.53 / 2408 | 13.92 / 2404 → 14.02 / 2408 | 25.58 / 46436 → 25.89 / 46444 |
| question | smaller | 2.56 / 2404 → 2.72 / 2408 | 2.51 / 2404 → 2.63 / 2408 | 2.63 / 2404 → 2.68 / 2408 | 2.59 / 2404 → 2.83 / 2408 |
| question | larger | 7.57 / 10852 → 5.24 / 2408 | 7.76 / 10852 → 4.99 / 2408 | 5.09 / 2404 → 5.14 / 2408 | 7.66 / 10852 → 7.58 / 10856 |
| question | many | 56.38 / 45796 → 13.39 / 2408 | 27.12 / 46628 → 13.60 / 2408 | 13.94 / 2404 → 14.12 / 2408 | 34.15 / 46436 → 36.55 / 45928 |
| turns | smaller | 2.67 / 2404 → 2.55 / 2408 | 2.53 / 2404 → 2.78 / 2408 | 2.65 / 2404 → 2.70 / 2408 | 2.79 / 2404 → 3.03 / 2408 |
| turns | larger | 7.63 / 10852 → 4.95 / 2408 | 7.72 / 10852 → 5.21 / 2408 | 5.26 / 2404 → 4.96 / 2408 | 7.80 / 10852 → 7.66 / 10856 |
| turns | many | 31.04 / 46452 → 13.63 / 2408 | 26.26 / 46632 → 13.69 / 2408 | 13.89 / 2404 → 14.09 / 2408 | 25.99 / 46440 → 26.02 / 46440 |

All 27 optimized sum and per-record cases stayed below 8 MiB including warm-ups.
The largest observed peak was 2,408 KiB. The comparison script checked 542 cases
against ordinary evaluation and the earlier build, including 172 errors. It also
compared 9 in-place edits. A malformed tail must still prevent replacement.

**Published tools on the synthetic variants**

[Probe commands and fixtures](../benchmarks/slurped-lengths/probes/manifest.json) · [Applicability by case](../benchmarks/slurped-lengths/probes/probes.jsonl)

We tested 35 invocations on 9 probes for each field. The probes cover flat arrays,
nested turns, empty arrays, mixed children, duplicate keys, malformed selected and
unselected values, booleans and empty input. The first numeric column counts matches out of 27 across all fields.
The time columns apply only to valid flat inputs. For the standard profiles we required a correct flat probe.
We checked stdout bytes, empty stderr and exit status on every timed call.
These results do not establish equivalent behavior on damaged data.

The first 10 commands use the same CLI spelling. The next passes a filename to
`rjaq`. Other commands use native equivalents. The `duckdb-single`, `duckdb` and
`duckdb-eight` queries use 1, 2 and 8 threads. The `tq-raised` control sets the token limit to
128 MiB. The `qsv` and `dsq` adapters compare the tool-specific row wrappers.

**`messages`**

| Command | Matches | 1 KiB | 8 MiB | 131,072 items |
| --- | --- | --- | --- | --- |
| rjaq | 27 | 2.72 / 2404 | 7.70 / 10852 | 30.09 / 46640 |
| jq | 27 | 3.55 / 2300 | 42.92 / 18684 | 52.28 / 65328 |
| jaq | 27 | 6.23 / 8732 | 16.49 / 43536 | 51.25 / 67916 |
| gojq | 27 | 3.94 / 5664 | 27.12 / 39200 | 85.23 / 63264 |
| qj | 27 | 4.28 / 10496 | 8.97 / 36760 | 128.94 / 44464 |
| sjq | 21 | 3.22 / 2080 | 19.64 / 34560 | 53.30 / 63768 |
| zq | 18 | 2.29 / 1384 | 8.25 / 25600 | 19.82 / 21504 |
| tq-cli | 24 | 4.87 / 15056 | 28.30 / 46056 | 228.21 / 56748 |
| qq-cli | 18 | 9.76 / 28836 | 35.02 / 75936 | 70.51 / 89508 |
| fq-cli | 12 | — | — | — |
| rjaq-file | 27 | 2.79 / 2404 | 7.35 / 10852 | 31.52 / 45700 |
| dasel | 9 | — | — | — |
| dsq | 21 | 25.10 / 48136 | 201.38 / 180856 | 273.01 / 197512 |
| duckdb | 12 | 42.51 / 45788 | 100.89 / 109128 | 169.12 / 105292 |
| duckdb-eight | 12 | 45.04 / 45952 | 105.19 / 109320 | 166.31 / 105436 |
| duckdb-single | 12 | 43.94 / 46020 | 97.46 / 109116 | 165.58 / 105196 |
| fq | 24 | 28.88 / 26316 | 103.00 / 135372 | 127.41 / 95948 |
| fx | 21 | 5.53 / 12748 | 50.82 / 57036 | 151.64 / 160460 |
| jdx | 6 | — | — | — |
| jello | 24 | 43.98 / 22824 | 60.31 / 47580 | 135.25 / 78596 |
| jg | 15 | 2.54 / 1600 | 10.93 / 9792 | 36.32 / 40768 |
| jj | 0 | — | — | — |
| jp | 9 | — | — | — |
| jql | 6 | — | — | — |
| jsift | 3 | — | — | — |
| logq | 24 | 3.34 / 6232 | 12.52 / 30552 | 106.07 / 110628 |
| mlr | 15 | 15.62 / 28308 | 56.79 / 53956 | 223.63 / 191828 |
| polars | 15 | 355.11 / 71772 | 368.51 / 119364 | 398.76 / 133172 |
| qq | 18 | 10.06 / 29092 | 29.62 / 70564 | 67.81 / 87972 |
| qsv | 18 | 19.22 / 58832 | 47.19 / 114072 | 83.11 / 153960 |
| sq | 6 | — | — | — |
| tq | 27 | 4.75 / 14532 | 88.40 / 42716 | 31.86 / 69868 |
| tq-raised | 27 | 4.74 / 14780 | 12.31 / 57612 | 38.83 / 70136 |
| trdsql | 21 | 5.61 / 11404 | 78.57 / 96840 | 99.51 / 92928 |
| yq | 21 | 5.62 / 11924 | 57.08 / 112276 | 179.80 / 182876 |

**`question`**

| Command | Matches | 1 KiB | 8 MiB | 131,072 items |
| --- | --- | --- | --- | --- |
| rjaq | 27 | 2.61 / 2404 | 7.94 / 10852 | 30.22 / 45748 |
| jq | 27 | 3.31 / 2300 | 43.42 / 18684 | 53.40 / 65328 |
| jaq | 27 | 4.15 / 10756 | 15.89 / 43564 | 100.23 / 66856 |
| gojq | 27 | 3.60 / 5664 | 28.88 / 39456 | 85.87 / 63520 |
| qj | 27 | 18.56 / 6828 | 8.92 / 36888 | 25.29 / 48344 |
| sjq | 21 | 2.95 / 2080 | 19.27 / 34560 | 52.62 / 63768 |
| zq | 18 | 2.28 / 1384 | 8.35 / 25600 | 19.61 / 21504 |
| tq-cli | 24 | 4.82 / 15232 | 19.62 / 47824 | 38.94 / 62424 |
| qq-cli | 18 | 9.87 / 28896 | 35.75 / 76196 | 73.85 / 89252 |
| fq-cli | 12 | — | — | — |
| rjaq-file | 27 | 2.77 / 2404 | 7.54 / 10852 | 26.70 / 46628 |
| dasel | 9 | — | — | — |
| dsq | 21 | 24.90 / 48488 | 153.48 / 175820 | 279.14 / 216872 |
| duckdb | 12 | 42.77 / 45724 | 102.18 / 109120 | 170.48 / 105396 |
| duckdb-eight | 12 | 44.13 / 45940 | 103.94 / 109376 | 169.32 / 105692 |
| duckdb-single | 12 | 43.36 / 45436 | 96.86 / 109200 | 166.75 / 105348 |
| fq | 24 | 28.68 / 26572 | 100.64 / 134092 | 126.99 / 95436 |
| fx | 21 | 5.58 / 12748 | 48.89 / 57292 | 156.65 / 160528 |
| jdx | 6 | — | — | — |
| jello | 24 | 43.45 / 22840 | 59.03 / 47596 | 133.18 / 78596 |
| jg | 15 | 2.43 / 1600 | 11.18 / 9792 | 35.28 / 40768 |
| jj | 0 | — | — | — |
| jp | 9 | — | — | — |
| jql | 6 | — | — | — |
| jsift | 3 | — | — | — |
| logq | 24 | 3.52 / 6232 | 13.10 / 30552 | 110.65 / 110628 |
| mlr | 15 | 15.56 / 28564 | 58.36 / 61524 | 218.16 / 193620 |
| polars | 15 | — | — | — |
| qq | 18 | 9.97 / 28836 | 30.28 / 70564 | 68.44 / 87972 |
| qsv | 18 | 18.66 / 58880 | 46.56 / 114316 | 81.47 / 154012 |
| sq | 6 | — | — | — |
| tq | 27 | 4.58 / 14612 | 24.39 / 55828 | 146.35 / 60952 |
| tq-raised | 27 | 8.26 / 9144 | 12.46 / 57612 | 44.37 / 67280 |
| trdsql | 21 | 5.81 / 11404 | 79.69 / 96848 | 98.07 / 93740 |
| yq | 21 | 5.84 / 11924 | 61.45 / 112532 | 175.62 / 183444 |
| polars-flat | — | 353.90 / 71512 | 372.55 / 119640 | 392.79 / 134688 |

**`turns`**

| Command | Matches | 1 KiB | 8 MiB | 131,072 items |
| --- | --- | --- | --- | --- |
| rjaq | 27 | 2.52 / 2404 | 7.65 / 10852 | 25.14 / 46640 |
| jq | 27 | 3.42 / 2300 | 43.60 / 18684 | 54.07 / 65328 |
| jaq | 27 | 5.11 / 5180 | 16.04 / 43528 | 86.46 / 66932 |
| gojq | 27 | 3.50 / 5664 | 29.07 / 39200 | 85.46 / 63008 |
| qj | 27 | 4.16 / 10492 | 8.94 / 36820 | 18.84 / 48400 |
| sjq | 21 | 3.31 / 2080 | 19.04 / 34560 | 54.69 / 63768 |
| zq | 18 | 2.38 / 1388 | 8.15 / 25600 | 19.33 / 21504 |
| tq-cli | 24 | 4.77 / 15288 | 17.84 / 48020 | 40.59 / 62168 |
| qq-cli | 18 | 9.81 / 28580 | 34.33 / 75940 | 70.95 / 89508 |
| fq-cli | 12 | — | — | — |
| rjaq-file | 27 | 2.78 / 2404 | 7.42 / 10852 | 36.19 / 45768 |
| dasel | 9 | — | — | — |
| dsq | 21 | 24.22 / 48380 | 93.05 / 177700 | 269.31 / 194204 |
| duckdb | 12 | 43.20 / 46004 | 96.84 / 109328 | 166.78 / 105500 |
| duckdb-eight | 12 | 44.25 / 46036 | 104.31 / 109140 | 168.03 / 105436 |
| duckdb-single | 12 | 44.22 / 45984 | 100.57 / 109048 | 167.77 / 105412 |
| fq | 24 | 28.44 / 26444 | 106.66 / 135372 | 124.68 / 96204 |
| fx | 21 | 5.31 / 12492 | 52.26 / 57104 | 160.40 / 160844 |
| jdx | 6 | — | — | — |
| jello | 24 | 44.30 / 22824 | 59.46 / 47584 | 133.41 / 78600 |
| jg | 15 | 2.63 / 1600 | 10.76 / 9792 | 36.31 / 40768 |
| jj | 0 | — | — | — |
| jp | 9 | — | — | — |
| jql | 6 | — | — | — |
| jsift | 3 | — | — | — |
| logq | 24 | 3.47 / 6232 | 12.67 / 30552 | 108.98 / 110624 |
| mlr | 15 | 15.47 / 28564 | 58.91 / 61380 | 218.56 / 195156 |
| polars | 15 | 355.37 / 71844 | 368.35 / 119392 | 387.74 / 133396 |
| qq | 18 | 10.23 / 29088 | 28.71 / 70816 | 67.63 / 87716 |
| qsv | 18 | 19.13 / 58636 | 48.06 / 114152 | 84.14 / 154080 |
| sq | 6 | — | — | — |
| tq | 27 | 4.58 / 14860 | 12.79 / 57608 | 35.91 / 70140 |
| tq-raised | 27 | 4.50 / 14856 | 143.12 / 42784 | 39.94 / 70140 |
| trdsql | 21 | 5.71 / 11404 | 79.26 / 96564 | 94.82 / 93228 |
| yq | 21 | 5.78 / 11924 | 58.62 / 112788 | 183.17 / 183444 |

We excluded `fq-cli` and `jsift` for incorrect flat totals, `dasel` and `jp` for conversion,
`jdx`, `jj` and `jql` for lack of a matching query, and `sq` for input handling.
The public Polars schema expects nested BFCL turns. We kept its failed flat `question`
probe and tested a separate `polars-flat` command using the flat schema from `messages`
with all 3 full inputs. It has no separate small probe score.

The raw log retains 2,233 observations. Of 394 planned commands, 75 were excluded before timing.
The remaining 319 comprise 76 source and 243 published commands. On the malformed probes
`sjq` and `zq` emitted partial output. DuckDB accepted both malformed tails.
Use the per-case records when the input may be invalid.

**Verify saved samples offline**

From the repository root, verify digests and recompute medians. The compressed `layout.py.gz` preserves the original script byte for byte.
This does not execute benchmarks. The commands below require trusted scripts and leave the saved data unchanged.

```sh
set -eu
dir="$PWD/docs/benchmarks/slurped-lengths"
runner="$PWD/docs/benchmarks/repeated-counts"
(cd "$dir" && sha256sum --strict --check SHA256SUMS)
out=$(mktemp -d "$TMPDIR/length-check.XXXXXXXX")
cp -R "$dir/measure" "$out/code"
gzip -dc "$out/code/layout.py.gz" > "$out/code/layout.py"
python3 -EB "$out/code/paired.py" --runner "$runner" --probes "$dir/probes" --out "$dir/final"
```

For a new run set `PUBLIC` to the directory containing the exact `traces.jsonl`
and `bfcl.jsonl` in the manifest. To use cached `tool.parquet` and `bfcl.jsonl`,
pass the cache and an empty directory to `stable_trials.public_inputs` in
`REPO/scripts` and point `PUBLIC` at that new directory. It uses DuckDB for the conversion.
Set `BEFORE` and `AFTER` to the source binaries. The commands below create fresh results.

**Reproduce the measurements**

Work from the repository root with trusted scripts. Set `REPO` to an absolute checkout of
`0104ee9fde1be845faf15ed573096ef7bbee6e6e` for the measured tools and Python helpers.
Set `SOURCE` to a Git repository with the measured source commits. Build each separately with
`RJAQ_PREBUILT=1 ./scripts/setup.sh` and compare `bazel-bin/rjaq` with `bazel-bin/rjaq.verdict`.
Check both digests against the recorded executable. For different binaries, keep the original observations
and use a private copy of the evidence with the new identities.

Set `PATHS` to a private tool map following `docs/benchmarks/repeated-counts/paths.example.json`.
Use absolute paths to the exact programs, libraries, loaders and wheels in the inventory.
Move `before` and `after` into a separate `SOURCES` file, each with `program` and `verdict` paths.
Use a fresh private directory `TMPDIR`. The example uses the original CPU IDs, GNU time,
`taskset`, `prlimit` and `libseccomp`. Keep assertions enabled and do not publish local paths.

```sh
set -eu
dir="$PWD/docs/benchmarks/slurped-lengths"
runner="$PWD/docs/benchmarks/repeated-counts"
(cd "$REPO" && sha256sum --strict --check "$runner/REPO.sha256")
out=$(mktemp -d "$TMPDIR/lengths.XXXXXXXX")
code="$out/code"
cp -R "$dir/measure" "$code"
gzip -dc "$code/layout.py.gz" > "$code/layout.py"
python3 -EB "$code/compare.py" "$BEFORE" "$out/before.json"
python3 -EB "$code/compare.py" "$AFTER" "$out/after.json" --prior "$out/before.json"
taskset -c 24-31 python3 -EB "$code/probe.py" --root "$REPO" --runner "$runner" --paths "$PATHS" --out "$out/probes"
taskset -c 0,2,4,6,16,18,20,22 python3 -EB "$code/paired.py" --acquire --runner "$runner" --probes "$out/probes" --out "$out/final" --root "$REPO" --git "$SOURCE" --paths "$PATHS" --sources "$SOURCES" --public "$PUBLIC"
```
