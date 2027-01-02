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
