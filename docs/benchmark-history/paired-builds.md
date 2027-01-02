# Paired measurements

[Benchmark history](../ai-benchmarks.md)

## Comparing long log memory and spill

Does a large unselected field still raise memory use? On 2026-12-28 we measured source build C separately against the two releases A and B.
A is the older release and B is the stable release at measurement time. Several commits separate each pair.
The first archive compares A with C, and the second compares B with C.

| Build | Revision | Executable SHA-256 |
| --- | ---: | ---: |
| A | [a2d1f2b1fee9](https://github.com/Constantine3/rjaq/commit/a2d1f2b1fee96d25e6790f7a02ff79614296f9a0) | `779e0872f6c762d834eb7c6bdd1e5dddeeb14a15b0d780055ce0d12229fed335` |
| B | [bf0685d72a3a](https://github.com/Constantine3/rjaq/commit/bf0685d72a3abd7cb81410386f0c590b37ab82e7) | `dad6c64738190bf279803b1673313848530f46c7ecc42b9586bcff53badadac2` |
| C | [a5621342748f](https://github.com/Constantine3/rjaq/commit/a5621342748f95da7573faa553a7a38e3b2d3c09) | `73223629a3c306204c9fe234790acda1ca65380bcdd5a53669684f03166d092f` |

[prior.json](../benchmarks/paired-builds/prior.json) · [stable.json](../benchmarks/paired-builds/stable.json)

Each file contains 61 cases and 732 observations on Linux x86_64, pinned to CPU 24.
One warmup per build precedes 5 timed pairs. The first build alternates.
Both executables read the same files through standard input. Each run must match
the expected bytes, record count, diagnostics and exit status, including expected failures.

**Growth in median peak RSS (KiB)**

The first 4 rows increase a JSON field from 8 to 64 MiB. They read a fixed index with a
default, select a signed event path, return the large value, or return the whole object.
The other 4 increase one field from 64 KiB to 16 MiB. Each range spans CSV and TSV with
the large field on either side of the ID. The 2 MiB cases are in the raw files.
C (A) and C (B) are independent runs of the same executable.

For the two JSON queries with small outputs, B and C already show zero growth.
Only C keeps median peak RSS flat when skipping a CSV or TSV field or counting fields.
Returning the large field or the full row still needs more memory.

| Query | A | C (A) | B | C (B) |
| --- | ---: | ---: | ---: | ---: |
| `default` | +57,344 | 0 | 0 | 0 |
| `event` | +57,344 | 0 | 0 | 0 |
| `value` | +114,688 | +114,688 | +114,688 | +114,688 |
| `full` | +114,688 | +114,688 | +114,688 | +114,688 |
| `skip` | +32,768 | 0 | +32,768 | 0 |
| `skip-length` | +32,768 | 0 | +32,768 | 0 |
| `skip-value` | +49,152 | +32,768 | +49,152 | +32,768 |
| `skip-full` | +49,152 | +49,152 | +49,152 | +49,152 |

**Grouping with 64 KiB**

The input contains 30,000 rows and either 2 or 30,000 keys. We checked sorted counts with
spill enabled and disabled. An en dash indicates an unavailable counter.
The arrows show before and after. Peak B and Spill B are the bytes charged to grouping and written to disk.
When spill is disabled and the budget cannot hold the counts, expect exit 5 with `spill_disabled` and empty stdout.

The group counters and exits matched for both pairs.

| Case | Peak B | Spill B | Merge passes | Status |
| --- | ---: | ---: | ---: | ---: |
| `two-allow` | 65,488 → 2,197 | 2,038,140 → 0 | 3 → 0 | `ok` → `ok` |
| `two-deny` | – → 2,197 | – → 0 | – → 0 | `spill_disabled` → `ok` |
| `many-allow` | 65,536 → 65,536 | 2,734,502 → 865,202 | 3 → 3 | `ok` → `ok` |
| `many-deny` | – → – | – → – | – → – | `spill_disabled` → `spill_disabled` |

**Median elapsed time for selected cases (ms)**

Times include process startup and are rounded here to three decimals. The JSON cases use 64 MiB fields.
The CSV query returns the ID after a 16 MiB field. The TSV query counts fields with the large field last.
Short runtimes vary with system load.

| Query | A | C (A) | B | C (B) |
| --- | ---: | ---: | ---: | ---: |
| `json-67108864-default` | 37.073 | 21.013 | 21.700 | 22.235 |
| `json-67108864-event` | 36.326 | 20.422 | 21.171 | 21.329 |
| `csv-16777216-skip-before` | 50.041 | 8.945 | 39.507 | 8.691 |
| `tsv-16777216-skip-after-length` | 16.771 | 8.404 | 16.181 | 8.367 |
| `two-allow` | 33.784 | 6.810 | 33.678 | 6.686 |
| `many-allow` | 39.451 | 25.240 | 39.235 | 25.564 |

**Regressions**

Each count gives the number of successful comparisons with a higher median for that
metric, including small changes. The report uses unrounded values. Each raw case has
its own elapsed time in ns, peak RSS in KiB, group counters, changes and outcomes.
Failures appear separately from the timing comparisons.

| Pair | Successes | Time | RSS | Peak | Spill | Passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A → C | 59 | 7 | 0 | 0 | 0 | 0 |
| B → C | 59 | 13 | 0 | 0 | 0 | 0 |

The largest slowdown from B to C occurred when reading the full CSV row with the
16 MiB field first. The median rose from 54.860 to 60.653 ms. On that same input,
selecting just the ID fell from 39.507 to 8.691 ms.

**JSON tools tested on 2026-12-28**

The [matrix](../benchmarks/paired-builds/peers-json/matrix.json) records every decision for 30 pinned profiles, jonq and flatjsonl. It includes the failed controls even when the full input passed. The table counts eligible cells per 32 profiles. Each pair of numbers gives 8 MiB then 64 MiB of `x` in a single JSON string. The object and final LF add 59 bytes, or 125 for the event input.

| Query | Same CLI | Native, same bytes | Separate record format | Excluded |
| --- | ---: | ---: | ---: | ---: |
| `.messages[0].usage.total_tokens // 0` | 6 / 6 | 6 / 4 | 0 / 0 | 20 / 22 |
| `--stream` with path indices `0` and `-1` | 4 / 3 | 1 / 1 | 0 / 0 | 27 / 28 |
| `.messages[0].content` | 5 / 5 | 13 / 11 | 2 / 2 | 12 / 14 |
| `.` | 5 / 5 | 9 / 7 | 0 / 0 | 18 / 20 |

**What qualified**

Only compare cells within a workload, size, transport and output format. `same-cli` means the argument vector matches `scripts/paired_cases.py`. `native` uses the tool's own syntax or options. `record` verifies a separate typed field or array wrapper byte for byte. The pinned argument lists in [commands.json](../benchmarks/paired-builds/peers-json/commands.json) use `{input}` for a filename. The other commands read a regular file on stdin. All write to a regular file.

The [screen](../benchmarks/paired-builds/peers-json/screen/rows.jsonl) includes 528 controls and 216 full inputs. The [sources](../benchmarks/paired-builds/peers-json/sources.json) explain the 40 cells without an identified signed event query. Defaulting requires `314`, with missing, false, null, empty-array, escaped-key, zero and string controls. Events must return `314` then `2`, excluding `99` outside `messages`. Other controls cover nested matches, duplicate keys, empty values, close events and the emitted prefix before exit 5 with a diagnostic on malformed input. This checks ordinary streaming. Recovery with `--stream-errors` is outside scope. The large selection includes quotes and LF. The complete object preserves key order and LF. Each non-stream query must reject both malformed tails with a diagnostic and empty stdout.

A matching large result alone can be misleading. All three DuckDB profiles read both malformed tails successfully. The default sjq large-value query did too. gojq, fq, jp and trdsql reordered object keys. jonq wrote errors to stdout. flatjsonl produced diagnostics on valid projections. The matrix lists every failed probe by name, with program status, byte counts, digests and bounded stderr excerpts in the records.

**Cost and limits**

The [95 qualifying cells](../benchmarks/paired-builds/peers-json/timing/rows.jsonl) ran on one reserved logical CPU (26, AMD EPYC 9K65) with one warm-up and five measured launches each. Each round used a seeded shuffle. Elapsed time includes launch through exit, including the limits and GNU time wrappers. Output checks run afterwards. `usage` records peak RSS in KiB and input and output block counts. The [timing manifest](../benchmarks/paired-builds/peers-json/timing/manifest.json) ties the records to their input and command hashes. The matrix shows the separate medians of elapsed nanoseconds and peak RSS. Limits were 120 s, 4 GiB RSS, 24 GiB address space and 1 GiB per file. Every successful launch required exact output, exit 0 and empty stderr. A failed warm-up or measured launch disqualifies that cell.

For the 64 MiB event query, jq took 327.55 ms at 133372 KiB, qj 58.12 ms at 219136 KiB and gojq 153.23 ms at 269600 KiB. The faster runs used more memory. With its token limit raised, tq took 121.57 ms at 163044 KiB on this event query. Printing whole objects had different costs. For example, at 64 MiB yq reached a median peak of 998548 KiB. No overall rank is implied.

The [additional controls](../benchmarks/paired-builds/peers-json/options-screen.json) and [additional samples](../benchmarks/paired-builds/peers-json/options-timing.json) keep seven alternative commands separate. Of 22 cells, 19 qualified (3 same CLI, 14 native, 2 wrapped). tq with automatic input still exceeded its token limit in all three 64 MiB cases. For explicit JSONL, raising only the token limit left the line limit in force. Raising both to 128 MiB passed all six non-stream cells. sjq `--no-od` rejected both bad tails. Explicit empty-array handling worked for jello and Miller. jql `{0:}` passed a separate multi-key check. At 64 MiB dsq returned a wrapped string at 1852.12 ms and 1196516 KiB.

Both batches retain all 114 warm-ups and 570 measured launches. The 17 historical matches used different hardware and round counts. Their original references stay separate. Neither batch times an rjaq binary.

**Offline verification and replay**

From `docs/benchmarks/paired-builds/` set `REPO` to a trusted checkout with the helper and inventory hashes in the [manifest](../benchmarks/paired-builds/peers-json/screen/manifest.json). Use an absolute writable `TMPDIR`. This regenerates the input and output digests, eligibility, run order and medians and compares all 278 rows. It requires no peer executables or network.

```sh
sh peers-json/check.sh "$REPO" > "$TMPDIR/verified.tsv"
```

For an optional fresh Linux run, reserve one CPU and a lock, set `CPU` and `LOCK`, and provide a private `PATHS_JSON` based on [the example](../benchmarks/paired-builds/peers-json/paths.example.json). Keep at least 6 GiB of free scratch space plus working space. Use GNU time, prlimit, libseccomp, procfs and the matching tools, loaders and libraries. Under `extra` put the verified flatjsonl and jq programs and the exact jonq launcher in `bin/`. Unpack the three pinned wheels unchanged into `site/`. The command manifest pins the extra identities, Python executable and launcher source. Use a new output directory. Fresh timings and the original batch remain separate.

```sh
flock -x "$LOCK" taskset -c "$CPU" sh peers-json/fresh.sh "$REPO" "$PATHS_JSON" "$TMPDIR/fresh"
sh peers-json/check.sh "$REPO" "$TMPDIR/fresh" > "$TMPDIR/fresh-verified.tsv"
```

Use the [row controls](delimited-projection.md) and [group controls](repeated-counts.md)
for tool-specific results and exclusions. Those workloads have their own inputs and protocols.

**Replay**

Follow the [Linux instructions](../development.md#compare-memory-and-time-by-workload)
and add `--full --repeats 5` to the run command. To check the archived data offline, run

```sh
p=docs/benchmarks/paired-builds
python3 scripts/compare_builds.py read "$p/prior.json"
python3 scripts/compare_builds.py read "$p/stable.json"
```

## Streaming twenty queries on a 300 MB export

On 2027-01-02 two development builds ran the same 20 jq queries on a
synthetic export of 300,000 rows (300,000,000 bytes). It mixes requests,
model usage, retries and tool events. Rows cycle through 512, 640, 800 and
2,048 bytes, including LF. The [generator and exact commands](../../scripts/log_queries.py)
use no private records. Each process read a local file on stdin, with
affinity to one Linux x86-64 CPU. First-result time includes startup and
ends at the first complete output line. Wall time ends at process exit.
Peak RSS comes from GNU time. No release or peer ranking is inferred.

All 20 outputs matched the pinned official jq in both builds, including
byte count, line count, SHA-256 and successful exit without diagnostics.
The [initial run](../benchmarks/offline-logs/before.jsonl) on `bd3b2b5`
failed the 32 MiB limit on five slurps. The [updated run](../benchmarks/offline-logs/after.jsonl)
on `0829fb5` passed all 20. Peak RSS reached 24,416 KiB on duration-p95.
This is a fixture-specific acceptance check. Exact percentiles still
store the projected column. More values or larger selected fields can
exceed this target. Full commit IDs and executable hashes are in each log.

**Acceptance observations**

Each arrow gives the earlier and later observation from single runs.
For example, optional-cache took longer and its first line arrived later.
Failed-requests and tool-failures both used 252 KiB more. Small changes
include host and process startup variation. First-failure stops early.

| Query | Wall ms | First ms | Peak KiB |
| --- | ---: | ---: | ---: |
| request-id | 593.88 → 581.17 | 4.50 → 3.97 | 2916 → 2912 |
| nested-tokens | 601.74 → 603.01 | 4.08 → 3.80 | 2916 → 2912 |
| optional-cache | 649.77 → 654.61 | 4.08 → 9.26 | 2916 → 2912 |
| failed-requests | 369.53 → 359.71 | 4.08 → 4.93 | 2660 → 2912 |
| tool-failures | 423.51 → 410.77 | 8.84 → 4.54 | 2660 → 2912 |
| failure-lines | 663.38 → 612.87 | 5.91 → 3.80 | 5284 → 5276 |
| slow-calls | 621.07 → 607.18 | 3.82 → 4.47 | 5284 → 5276 |
| first-failure | 1.64 → 1.65 | 1.49 → 1.49 | 2908 → 2904 |
| last-retry | 595.37 → 569.87 | 594.86 → 569.42 | 5280 → 5272 |
| service-counts | 664.70 → 654.85 | 664.28 → 654.39 | 5288 → 5284 |
| output-usage | 657.83 → 639.68 | 657.45 → 639.25 | 5280 → 5276 |
| total-usage | 414.66 → 401.47 | 414.26 → 401.01 | 2916 → 2912 |
| tool-count | 342.73 → 335.07 | 342.29 → 334.67 | 2916 → 2912 |
| status-groups | 340.44 → 326.10 | 340.20 → 325.70 | 2916 → 2912 |
| slowest-per-tool | 397.27 → 376.35 | 396.80 → 375.89 | 2916 → 2912 |
| errors-per-tool | 679.21 → 342.37 | 621.83 → 341.95 | 713232 → 2912 |
| slowest | 656.10 → 341.39 | 600.78 → 341.00 | 711404 → 2912 |
| run-bounds | 641.83 → 336.35 | 584.19 → 335.92 | 711464 → 2912 |
| duration-p95 | 677.81 → 396.67 | 618.98 → 394.65 | 732740 → 24416 |
| search-p95 | 723.86 → 348.02 | 667.26 → 347.12 | 718664 → 10592 |

**High cardinality**

A separate query counted 75,000 run IDs in the same export. All 75,000
result lines (2,250,000 bytes) matched jq. With a 2 MiB group budget the
updated build reported 2,097,152 peak accounted bytes and wrote 31,133,648
spill bytes. Process RSS peaked at 8,288 KiB. In a
[second run](../benchmarks/offline-logs/lower-budget.jsonl) all 20 checks
still passed. At 512 KiB the group state peaked at 524,288 bytes and
process RSS at 4,448 KiB. This saved memory while increasing writes to
36,445,706 bytes. Both used three merge passes. The configured budget
covers grouping, separate from the process and its current input record.

**Paired observations**

Each comparison uses the same export, the same jq oracle, a warm-up on
each side and five measured trials per build in alternating order.
The table shows medians. The logs keep every sample including trial zero.

- [Filtered groups](../benchmarks/offline-logs/filtered-groups.jsonl) from `5a7071d` to `5ce5d1c`.
- [Last maximum](../benchmarks/offline-logs/maximum.jsonl) from `5ce5d1c` to `75010ff`. The grouped control took 4.95 ms longer and used 24 KiB more.
- [First and last](../benchmarks/offline-logs/endpoints.jsonl) from `75010ff` to `1d490d7`. The maximum control took 4.04 ms longer.
- [Percentiles](../benchmarks/offline-logs/percentiles.jsonl) from `1d490d7` to `0829fb5`. The endpoint control used 4 KiB more.

| Change | Query | Wall ms | First ms | Peak KiB |
| --- | --- | ---: | ---: | ---: |
| filtered-groups | status-groups | 328.21 → 318.57 | 327.73 → 318.17 | 2916 → 2900 |
| filtered-groups | errors-per-tool | 656.08 → 340.00 | 598.97 → 339.56 | 713228 → 2900 |
| maximum | slowest-per-tool | 373.01 → 377.96 | 372.50 → 375.46 | 2900 → 2924 |
| maximum | slowest | 650.85 → 338.81 | 593.99 → 338.41 | 711672 → 2924 |
| endpoints | slowest | 339.10 → 343.14 | 338.64 → 342.70 | 2924 → 2908 |
| endpoints | run-bounds | 616.27 → 338.12 | 560.09 → 337.69 | 711756 → 2908 |
| percentiles | run-bounds | 331.79 → 328.82 | 331.36 → 328.21 | 2908 → 2912 |
| percentiles | duration-p95 | 638.57 → 396.95 | 580.53 → 394.83 | 732960 → 24416 |
| percentiles | search-p95 | 686.96 → 350.04 | 630.14 → 349.06 | 718916 → 10592 |

**Reproduction**

Build each revision in a clean worktree with `RJAQ_PREBUILT=1 ./scripts/setup.sh`
and compare the CLI with its Rattle verdict. Save the executables and run
the following in the reporting checkout, with full revisions in `A` and
`B`, binaries in `BEFORE` and `AFTER`, and the pinned jq in `JQ`.
Use the acceptance builds for the first three commands. For a paired run
set the variables for that pair and repeat `--case` for each table row.

```sh
python3 scripts/log_queries.py --candidate "$AFTER" --revision "$B" --jq "$JQ"
python3 scripts/log_queries.py --candidate "$AFTER" --revision "$B" --jq "$JQ" --budget 524288
python3 scripts/log_queries.py --candidate "$BEFORE" --revision "$A" --jq "$JQ"
python3 scripts/measure_logs.py logs --case errors-per-tool --case status-groups \
  --before "$BEFORE" "$A" --after "$AFTER" "$B" --jq "$JQ"
```

The earlier acceptance run exits 1 for its five memory failures.
Separately, `python3 tests/log_paths.py "$AFTER" --before "$BEFORE" --jq "$JQ"`
on `5a7071d` and `0829fb5` compared 1,152 seeded cases with the forced
whole-record evaluator. This includes malformed suffixes and structured
errors. All matched, including 810 shared cases checked live against jq.
The [proof scope](../semantics.md#filtering-before-a-slurped-reduction)
describes the assumptions on row reads, reduction and final publication.

## Batching output between input refills

On 2027-01-02, [raw samples](../benchmarks/offline-logs/batches.jsonl)
compared verified development builds [a9999f9](https://github.com/Constantine3/rjaq/commit/a9999f9a91368496c9bff9e2080636fbaac7e504)
and [5f40f2c](https://github.com/Constantine3/rjaq/commit/5f40f2c7c47689f7e3dab4de9738dad88931ca16).
The first row records executable SHA-256 digests. The input is the short
19,800,000-byte file from the field study. Both builds use one CPU with
file-backed stdin and a pipe for stdout. Run zero warms up each command,
then five measured runs alternate order. Each result below is a median.
First means the first complete line observed by the parent. The raw log
gives the flags and filters, input size and SHA-256, expected output
identity, exit status, wall, first and peak RSS per process. Both sides
matched the pinned jq oracle including output order, with no stderr.

| Case | Wall ms | First ms | Peak KiB |
|---|---:|---:|---:|
| nested | 255.08 → 179.73 | 4.11 → 4.35 | 2628 → 2888 |
| unbuffered | 255.12 → 281.34 | 4.22 → 4.15 | 2628 → 2888 |
| ordinary | 451.24 → 340.75 | 4.29 → 3.84 | 2884 → 2880 |
| direct | 306.24 → 208.01 | 4.31 → 3.83 | 2628 → 2888 |
| generator | 441.08 → 431.50 | 3.94 → 4.54 | 2884 → 2888 |
| inputs | 378.96 → 271.20 | 4.25 → 2.85 | 2876 → 2880 |
| raw | 126.62 → 56.35 | 1.84 → 1.79 | 2620 → 2880 |
| single | 269.68 → 265.32 | 269.20 → 264.91 | 2884 → 2888 |

The nested path improved by 75.35 ms, at a cost of 0.24 ms to first output
and 260 KiB in peak RSS. Direct selection, ordinary reads, raw lines and
`inputs` took less time. Only the ordinary control reduced peak RSS.
The two-value generator showed a 0.60 ms first-result regression.
`--unbuffered` increased elapsed time by 26.22 ms.

Separate [write counts](../benchmarks/offline-logs/writes.json) from
`strace -qq -c -e trace=write,writev` use the same short input with
`-c .usage.total_tokens` and stdout sent to `/dev/null`. The labels
`sfield` and `sout` identify the before and after binaries by digest.
Default writes fell from 300,000 to 2,418, including the immediate first
result and flushes before each input refill. Both unbuffered runs made
300,000 writes. Tracing was off for the times above.

Build each revision with `bazel build //:rjaq`, check the verdict and
save the executables as `before` and `after`. Use the pinned jq binary.

```sh
python3 scripts/measure_logs.py output --jq "$JQ" \
  --before ./before a9999f9a91368496c9bff9e2080636fbaac7e504 \
  --after ./after 5f40f2c7c47689f7e3dab4de9738dad88931ca16 > batches.jsonl
```

## Bypassing the queue for unbuffered stdout

On 2027-01-02 the [incremental run](../benchmarks/offline-logs/unbuffered.jsonl)
compared verified development builds `5f40f2c` and
`3c9af4d`. The change avoids allocating a shared pending
writer for `--unbuffered` on stdout. The rest are controls. Methods,
input and units are the same as in the preceding section, with five measured
alternating pairs after warm-up, pinned to CPU 0. Every invocation in
these three runs produced the pinned jq bytes, in order, without stderr.
The first line of each log identifies executable revisions and SHA-256s.

| Case | Wall ms | First ms | Peak KiB |
|---|---:|---:|---:|
| nested | 172.88 → 172.19 | 3.91 → 4.15 | 2888 → 2892 |
| unbuffered | 264.12 → 263.22 | 3.99 → 4.05 | 2888 → 2892 |
| ordinary | 342.27 → 334.60 | 3.98 → 3.75 | 2880 → 2884 |
| direct | 203.65 → 200.07 | 2.98 → 4.06 | 2888 → 2892 |
| generator | 331.75 → 327.65 | 3.66 → 4.31 | 2888 → 2892 |
| inputs | 271.51 → 273.80 | 3.86 → 3.98 | 2880 → 2884 |
| raw | 56.44 → 63.39 | 1.62 → 1.69 | 2880 → 2884 |
| single | 261.47 → 268.94 | 261.07 → 268.51 | 2888 → 2892 |

The unbuffered medians differ by less than one millisecond. The first
line took longer and peak RSS increased by 4 KiB. Some unchanged paths
moved more in either direction, so this run gives little evidence of a
speedup. The `inputs`, raw and single-result controls were slower.

A [direct comparison on CPU 0](../benchmarks/offline-logs/output-cpu0.jsonl)
measures both changes together against `a9999f9`, before batching.

| Case | Wall ms | First ms | Peak KiB |
|---|---:|---:|---:|
| nested | 259.51 → 179.58 | 4.39 → 4.36 | 2628 → 2892 |
| unbuffered | 248.97 → 262.33 | 4.16 → 3.94 | 2628 → 2892 |
| ordinary | 445.49 → 333.99 | 4.33 → 3.24 | 2884 → 2884 |
| direct | 301.48 → 198.63 | 3.98 → 3.86 | 2628 → 2892 |
| generator | 430.73 → 347.43 | 3.97 → 4.13 | 2884 → 2892 |
| inputs | 383.84 → 274.36 | 3.84 → 4.59 | 2876 → 2884 |
| raw | 129.90 → 65.25 | 1.99 → 1.76 | 2620 → 2884 |
| single | 264.81 → 279.69 | 264.37 → 279.27 | 2884 → 2892 |

The nested field took 79.93 ms less, with a 264 KiB increase in peak RSS.
The unbuffered and single-result controls took 13.36 and 14.88 ms longer.
The generator and `inputs` first lines arrived later. Only the ordinary
control avoided a peak RSS increase.

We also ran [the same pair on CPU 29](../benchmarks/offline-logs/output-final.jsonl)
while other tests were running. Startup varied widely. Keep the results
separate and avoid attributing those first-line differences to batching.

| Case | Wall ms | First ms | Peak KiB |
|---|---:|---:|---:|
| nested | 349.81 → 264.22 | 86.54 → 80.50 | 2628 → 2892 |
| unbuffered | 252.04 → 267.91 | 7.08 → 4.70 | 2628 → 2892 |
| ordinary | 501.41 → 390.36 | 54.04 → 52.99 | 2884 → 2884 |
| direct | 399.36 → 201.35 | 87.41 → 4.35 | 2628 → 2892 |
| generator | 440.98 → 352.64 | 6.12 → 5.79 | 2884 → 2892 |
| inputs | 382.86 → 272.47 | 3.88 → 3.83 | 2876 → 2884 |
| raw | 131.75 → 63.52 | 2.04 → 1.85 | 2620 → 2884 |
| single | 258.47 → 269.55 | 258.02 → 269.11 | 2884 → 2892 |

Build and save the three executables as above. For each of the two CPUs
use the corresponding available logical CPU on the reproduction host.

```sh
taskset -c 0 python3 scripts/measure_logs.py output --jq "$JQ" \
  --before ./batched 5f40f2c7c47689f7e3dab4de9738dad88931ca16 \
  --after ./final 3c9af4d8ee30bb79ee42203c6f1609fb80de3260 > unbuffered.jsonl
for cpu in 0 29; do
  taskset -c "$cpu" python3 scripts/measure_logs.py output --jq "$JQ" \
    --before ./before a9999f9a91368496c9bff9e2080636fbaac7e504 \
    --after ./final 3c9af4d8ee30bb79ee42203c6f1609fb80de3260 > "output-cpu$cpu.jsonl"
done
```

## Ordered queries on four local files

On 2027-01-02 we compared three verified development builds using the
same 300 MB export as the twenty-query study above.
The harness splits it at line boundaries into four consecutive 75 MB
files. The only input is the four operands, in order. The first row of
each log gives the revisions, executable digests, CPU set, host kernel
and jq identity. The next row gives the file names, lengths and digests.
Query rows give exact commands, the unsplit input digest and the byte,
line and SHA-256 counts of the pinned jq result. The logs retain all
statuses, timings, output identities and peak RSS values.

All runs shared a four-CPU affinity set (0–3). Each command ran once to
warm up and five times for measurement, reversing the sequence on alternate
rounds. The medians include startup, parsing and output to a pipe. First
is time to a complete line. Every command matched official jq on bytes
in order, with status zero and no stderr. The `service-counts` control
uses `-n` with `reduce inputs`, so the command retains one shared input
stream at every setting.

**First queue**

The [original pair](../benchmarks/offline-logs/file-queues.jsonl) lists
the default on `3c9af4d`, then the default, two jobs and four jobs on
`26d8e03`, in that order in each cell.

| Query | Wall ms | First ms | Peak KiB |
|---|---:|---:|---:|
| nested-tokens | 703.30 / 502.03 / 623.75 / 683.23 | 1.71 / 1.71 / 1.69 / 3.07 | 2892 / 2916 / 2912 / 2916 |
| failed-requests | 445.70 / 526.96 / 456.51 / 491.60 | 1.59 / 1.68 / 1.66 / 4.01 | 2892 / 2916 / 3172 / 2912 |
| tool-failures | 529.29 / 438.76 / 485.57 / 501.34 | 1.67 / 1.67 / 1.74 / 3.94 | 2892 / 2916 / 3172 / 2912 |
| failure-lines | 721.28 / 769.52 / 718.58 / 756.07 | 1.79 / 1.76 / 1.85 / 3.86 | 5248 / 5540 / 7904 / 8388 |
| slow-calls | 640.55 / 658.98 / 698.72 / 707.25 | 1.78 / 1.83 / 1.84 / 4.08 | 5248 / 5540 / 7904 / 8152 |
| service-counts | 741.67 / 754.12 / 751.12 / 751.53 | 741.31 / 753.77 / 750.73 / 751.14 | 5256 / 5544 / 5548 / 5548 |

Four jobs were slower than the same build's default on nested tokens,
tool failures and slow calls. An input refill can publish just a few
bytes. Treating each write as a piece could hit the 64-piece limit well
before 256 KiB. The caller could spend most of the run reading only its
own file while the other readers waited for queue space.

**Combining adjacent writes**

The [next pair](../benchmarks/offline-logs/file-packing.jsonl) compares
`26d8e03` with `e330ece`. Each cell has three before/after pairs, first
the defaults, then two jobs, then four. Adjacent fragments on the same
channel can now share a piece. A diagnostic still separates output fragments.

| Query | Wall ms | First ms | Peak KiB |
|---|---:|---:|---:|
| nested-tokens | 502.30 / 501.05 / 625.08 / 388.16 / 659.28 / 251.70 | 1.72 / 1.68 / 1.75 / 1.77 / 3.75 / 4.33 | 2916 / 2916 / 2912 / 3684 / 2920 / 4448 |
| failed-requests | 486.54 / 530.47 / 475.67 / 267.79 / 491.07 / 161.81 | 1.70 / 1.70 / 1.79 / 1.74 / 3.87 / 4.32 | 2916 / 2916 / 2916 / 3428 / 2912 / 3680 |
| tool-failures | 441.15 / 554.63 / 491.18 / 278.11 / 517.83 / 182.66 | 1.65 / 1.62 / 1.72 / 1.73 / 3.73 / 4.03 | 2916 / 2916 / 3172 / 4196 / 2916 / 4452 |
| failure-lines | 773.83 / 655.16 / 722.70 / 403.40 / 761.69 / 280.63 | 1.85 / 1.84 / 1.95 / 1.89 / 3.89 / 3.71 | 5540 / 5540 / 7904 / 8168 / 8200 / 9696 |
| slow-calls | 660.83 / 770.06 / 711.76 / 389.50 / 726.90 / 280.05 | 1.88 / 1.95 / 1.95 / 1.94 / 4.18 / 4.22 | 5540 / 5540 / 7904 / 7904 / 8200 / 8664 |
| service-counts | 745.57 / 745.30 / 744.73 / 742.00 / 761.77 / 760.61 | 745.10 / 744.92 / 744.32 / 740.32 / 761.38 / 760.18 | 5544 / 5548 / 5548 / 5548 / 5548 / 5548 |

All five independent queries improved at both parallel settings. The
nested field at four jobs dropped from 659.28 to 251.70 ms. Its first
line rose from 3.75 to 4.33 ms and peak RSS rose by 1,528 KiB. Peak
RSS increased in all five four-job cases. The largest was 9,696 KiB for
failure locations. The control stayed serial. Its two-job and four-job
options convey no parallel speedup. Default timings on the unchanged
serial path varied by over 100 ms on some cases.

**Final comparison**

The [end-to-end pair](../benchmarks/offline-logs/file-jobs.jsonl) gives
the default on `3c9af4d`, then the default, two jobs and four jobs on
`e330ece` in each cell.

| Query | Wall ms | First ms | Peak KiB |
|---|---:|---:|---:|
| nested-tokens | 701.52 / 500.71 / 396.29 / 255.01 | 1.67 / 1.71 / 1.65 / 3.74 | 2892 / 2916 / 3680 / 4452 |
| failed-requests | 388.67 / 487.21 / 267.59 / 162.21 | 1.65 / 1.70 / 1.66 / 4.11 | 2892 / 2916 / 3428 / 3940 |
| tool-failures | 563.30 / 556.10 / 277.76 / 182.33 | 1.70 / 1.66 / 1.69 / 3.90 | 2892 / 2916 / 4196 / 4452 |
| failure-lines | 766.88 / 656.55 / 404.62 / 281.97 | 1.76 / 1.86 / 1.78 / 4.16 | 5248 / 5540 / 8168 / 9504 |
| slow-calls | 657.82 / 754.31 / 387.05 / 280.00 | 1.86 / 1.86 / 1.91 / 4.04 | 5248 / 5540 / 7908 / 8672 |
| service-counts | 734.59 / 741.21 / 742.52 / 741.99 | 734.26 / 740.76 / 742.13 / 741.67 | 5256 / 5548 / 5544 / 5544 |

The five independent filters took less total time at two and four jobs.
For example the new default selected failed requests in 487.21 ms, compared
with 162.21 ms at four jobs. Four jobs delayed the first independent result
and increased peak RSS in each of these cases. The service-count control
took slightly longer than the earlier build at all settings. Default time
regressed by 98.54 ms on failed requests and 96.49 ms on slow calls.
The default's maximum median RSS increased by 292 KiB. The default still
reads one file at a time. These timing changes include scheduler and build
variation and cannot be attributed to concurrency alone. A growing file,
a pipe or a memory-constrained machine should keep the single-job default.

Build each revision with `bazel build //:rjaq`, check the verdict and save
the three executables. Set `JQ` to the pinned oracle. Use the last harness
for all pairs. The original harness only needed parallel flags
on the candidate. The updated harness adds them for a capable baseline too.

```sh
base=3c9af4d8ee30bb79ee42203c6f1609fb80de3260
first=26d8e03ab850af65e010afe5b38348c39b567911
final=e330ece13beb6fd8f8d47dc39cce4e4d3a954565
compare_files() {
  python3 scripts/measure_logs.py logs --file-jobs --jq "$JQ" \
    --case nested-tokens --case failed-requests --case tool-failures \
    --case failure-lines --case slow-calls --case service-counts \
    --before "$1" "$2" --after "$3" "$4"
}
compare_files ./base "$base" ./first "$first" > file-queues.jsonl
compare_files ./first "$first" ./final "$final" > file-packing.jsonl
compare_files ./base "$base" ./final "$final" > file-jobs.jsonl
```

## Vector scanning inside JSON strings

On 2027-01-02 we compared two verified x86-64 development builds on one
CPU. The change scans plain runs inside JSON strings in 16-byte blocks
and uses a scalar tail. Both builds use the same decoder for escapes,
control bytes and partial input. The
[log pairs](../benchmarks/offline-logs/scan-pairs.jsonl),
[short record pairs](../benchmarks/offline-logs/scan-short.jsonl) and
[overlapping short record run](../benchmarks/offline-logs/scan-contention.jsonl)
identify the revisions, executable hashes, jq digest, kernel, CPU, input
digests and exact queries. We checked all 432 executions, including
warmups, for status zero, empty diagnostics and matching jq bytes,
line counts and SHA-256.

Use each revision below to build `//:rjaq`, compare the executable with
its verdict and save it as `before` or `after`. From the second checkout
set `JQ` to the pinned official executable and run

```sh
before=e330ece13beb6fd8f8d47dc39cce4e4d3a954565
after=281075c9d7c2ca7b39d5acf20ead58039f4510ff
for work in logs output
do
  python3 scripts/measure_logs.py "$work" --before ./before "$before" \
    --after ./after "$after" --jq "$JQ"
done
for limit in 524288 2097152
do
  python3 scripts/log_queries.py --candidate ./after --revision "$after" \
    --budget "$limit" --jq "$JQ"
done
```

Each cell shows the median before → after over five pairs after a
warmup pair, alternating which program went first. The parent hashes
stdout as it arrives and times the first complete line and the whole
command. GNU time reports maximum resident memory. The host was shared.

**Twenty queries on the 300 MB export**

| Query | Wall ms | First line ms | Peak RSS KiB |
| --- | ---: | ---: | ---: |
| request-id | 453.46 → 390.63 | 4.10 → 3.83 | 3172 → 3172 |
| nested-tokens | 432.94 → 375.07 | 4.25 → 3.95 | 3172 → 3172 |
| optional-cache | 558.89 → 529.73 | 3.73 → 3.90 | 3172 → 3172 |
| failed-requests | 407.51 → 330.78 | 4.61 → 3.45 | 3172 → 3172 |
| tool-failures | 446.64 → 378.03 | 4.22 → 4.37 | 3172 → 3172 |
| failure-lines | 648.77 → 593.29 | 4.06 → 3.97 | 5552 → 5552 |
| slow-calls | 629.23 → 594.90 | 4.54 → 4.45 | 5552 → 5556 |
| first-failure | 1.72 → 1.83 | 1.56 → 1.67 | 3168 → 3168 |
| last-retry | 620.35 → 572.73 | 619.85 → 572.25 | 5552 → 5552 |
| service-counts | 683.87 → 674.85 | 683.36 → 674.31 | 5560 → 5560 |
| output-usage | 683.40 → 650.39 | 682.92 → 649.91 | 5548 → 5548 |
| total-usage | 453.35 → 393.48 | 452.90 → 392.93 | 3172 → 3172 |
| tool-count | 338.60 → 316.17 | 338.12 → 315.66 | 3172 → 3172 |
| status-groups | 361.38 → 311.29 | 360.90 → 310.76 | 3172 → 3172 |
| slowest-per-tool | 423.94 → 358.48 | 423.51 → 358.03 | 3172 → 3172 |
| errors-per-tool | 401.00 → 338.44 | 400.52 → 337.95 | 3172 → 3172 |
| slowest | 385.85 → 325.28 | 385.38 → 324.82 | 3172 → 3172 |
| run-bounds | 339.70 → 301.57 | 339.22 → 301.03 | 3172 → 3172 |
| duration-p95 | 427.48 → 364.03 | 424.69 → 362.05 | 24420 → 24420 |
| search-p95 | 376.60 → 328.48 | 375.63 → 327.61 | 10596 → 10596 |

Wall time decreased on 19 queries. The early stop in `first-failure`
took 0.11 ms longer. The first line also came later for `optional-cache`
and `tool-failures`. Median peak RSS rose 4 KiB for `slow-calls`. The
largest peak over all trials was 24,420 KiB for the full duration
percentile. This field-only sort still grows with the number of rows.

**Short records and output controls**

| Query | Wall ms | First line ms | Peak RSS KiB |
| --- | ---: | ---: | ---: |
| nested | 170.62 → 162.97 | 4.17 → 4.05 | 3172 → 3172 |
| unbuffered | 262.63 → 252.08 | 4.52 → 4.40 | 2916 → 2916 |
| ordinary | 330.29 → 324.35 | 4.16 → 3.93 | 3172 → 3172 |
| direct | 194.46 → 194.74 | 3.94 → 4.01 | 3172 → 3172 |
| generator | 343.58 → 319.74 | 5.72 → 5.45 | 3172 → 3172 |
| inputs | 288.35 → 297.37 | 6.25 → 4.27 | 3168 → 3168 |
| raw | 56.22 → 56.12 | 1.59 → 1.71 | 3168 → 3168 |
| single | 293.14 → 320.73 | 287.19 → 318.60 | 3172 → 3172 |

For these 300,000 short records, the direct route took 0.28 ms longer,
`inputs` took 9.02 ms longer and single-result reduction took 27.59 ms
longer. First-line latency increased for direct, raw and single-result
output. The raw case bypasses JSON parsing. Peak medians were unchanged.
An earlier run overlapped the 2 MiB acceptance run on CPU 0. It is
included separately below to show scheduling sensitivity. Avoid sharing
the CPU when reproducing the paired measurements.

| Query | Wall ms | First line ms | Peak RSS KiB |
| --- | ---: | ---: | ---: |
| nested | 336.65 → 322.34 | 3.71 → 3.90 | 3172 → 3172 |
| unbuffered | 525.97 → 494.11 | 4.03 → 3.48 | 2916 → 2916 |
| ordinary | 661.41 → 651.48 | 4.06 → 4.16 | 3172 → 3172 |
| direct | 393.17 → 392.11 | 4.40 → 4.23 | 3172 → 3172 |
| generator | 654.44 → 612.67 | 4.00 → 3.88 | 3172 → 3172 |
| inputs | 543.68 → 548.02 | 4.40 → 3.96 | 3168 → 3168 |
| raw | 97.28 → 99.27 | 5.01 → 5.56 | 3168 → 3168 |
| single | 547.14 → 544.12 | 543.77 → 544.05 | 3172 → 3172 |

**Acceptance and high cardinality**

The [512 KiB run](../benchmarks/offline-logs/scan-512k.jsonl) and
[2 MiB run](../benchmarks/offline-logs/scan-2m.jsonl) both matched jq for
all 20 queries and for 75,000 groups on the same 300,000 input rows.
Both stayed below 32 MiB per query. The group table peaked at exactly
524,288 and 2,097,152 charged bytes. Each used three merge passes.
Spill volume was 36,445,706 and 31,133,648 bytes, with process peaks
of 4,708 and 8,548 KiB respectively. The table budget does not bound
the memory of the whole process. These are synthetic workload results.
