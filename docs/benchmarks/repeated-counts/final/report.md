# Counting repeated keys under a grouping budget

2026-12-28 · Linux x86-64 · 8 physical cores · AMD EPYC 9K65 192-Core Processor

For a direct `map(length)` the first grouping can retain one count per key. This follows the local aggregation idea in [DuckDB](https://duckdb.org/2024/03/29/external-aggregation). rjaq keeps its own key comparison, ordering and spill format. If the index fills or a key cannot be indexed, the existing sort and merge finish the count.

## Two source builds

```sh
rjaq -cs --max-group-bytes 65536 --group-stats 'group_by(.status) | map(length)' < status.jsonl
```

Repeat ok/err/ok 10,000 times. Both builds return `[10000,20000]` in key order. The candidate also succeeds with `--no-spill` and with a missing spill directory. The original returns `spill_disabled` and `spill_io_error` respectively. A late syntax error still takes precedence over a deferred budget error.

Before → after. Accounted peak and temporary writes are bytes. Off rows omit `--group-stats`. A dash marks an unmeasured value. Positive changes in time or RSS indicate regressions in these samples.

| Case (stats) | Budget (B) | Wall (ms) | Peak RSS (MiB) | Accounted peak | Writes | Passes |
| --- | --- | --- | --- | --- | --- | --- |
| ok-err-ok (on) | 65,536 | 34.317 → 6.470 (-81.15%) | 2.348 → 2.348 (+0.00%) | 65,488 → 2,197 | 2,038,140 → 0 | 3 → 0 |
| err-ok-ok (on) | 65,536 | 34.524 → 6.345 (-81.62%) | 2.348 → 2.348 (+0.00%) | 65,489 → 2,197 | 2,038,144 → 0 | 3 → 0 |
| high (on) | 65,536 | 38.317 → 24.354 (-36.44%) | 2.598 → 2.598 (+0.00%) | 65,536 → 65,536 | 2,734,502 → 865,202 | 3 → 3 |
| nested (on) | 65,536 | 70.457 → 71.699 (+1.76%) | 2.348 → 2.348 (+0.00%) | 65,507 → 65,507 | 5,792,959 → 5,792,959 | 3 → 3 |
| one-kib (on) | 1,024 | 2.291 → 2.271 (-0.88%) | 2.348 → 2.348 (+0.00%) | 1,012 → 1,012 | 3,344 → 2,736 | 2 → 2 |
| keys-128 (on) | 65,536 | 38.406 → 6.400 (-83.34%) | 2.598 → 2.348 (-9.62%) | 65,524 → 11,264 | 2,250,947 → 0 | 3 → 0 |
| keys-1024 (on) | 65,536 | 36.015 → 29.090 (-19.23%) | 2.598 → 2.598 (+0.00%) | 65,524 → 65,524 | 2,394,637 → 1,668,690 | 3 → 3 |
| keys-128 (on) | 16,777,216 | 18.834 → 5.917 (-68.58%) | 7.098 → 2.348 (-66.92%) | 4,719,104 → 41,984 | 0 → 0 | 0 → 0 |
| keys-128 (off) | 65,536 | 37.995 → 6.286 (-83.46%) | 2.598 → 2.348 (-9.62%) | — | — | — |
| keys-128 (off) | 16,777,216 | 18.243 → 5.688 (-68.82%) | 7.098 → 2.348 (-66.92%) | — | — | — |
| keys-1024 (off) | 65,536 | 35.883 → 29.154 (-18.75%) | 2.598 → 2.598 (+0.00%) | — | — | — |

Keep the original 128 × 512 integers as a resident check at 64 KiB and a 16 MiB control. The 1,024 × 64 integers force real spills on both builds at 64 KiB. Each has 65,536 values. Avoid comparing the new spill timings to historical timings with 128 keys. The 1 KiB case contains 192 values. The nested control groups 30,000 rows by status and then by 17 part IDs.

## Stable tools on ASCII string keys

```sh
rjaq -cs 'group_by(.status) | map(length)' < status.jsonl
rjaq -cs 'group_by(.status) | map(length)' status.jsonl
```

The stable rjaq command runs without a grouping budget. The first command uses regular-file stdin. File variants include parsing, grouping, sorting and serialization. Mixed and duplicate columns give separate survey outcomes for mixed key types and repeated object member names. The comparison covers string keys only. Dashes mean that the file variant had no separate survey record.

Cells show wall ms / peak RSS MiB. Each workload has 30,000 rows. The high case has 30,000 distinct descending keys. The other cases vary input order for two keys.

### Identical command on standard input

| Command | ok-err-ok | high | err-ok-ok | Mixed | Duplicate |
| --- | --- | --- | --- | --- | --- |
| rjaq | 6.516 / 2.348 | 10.034 / 5.848 | 6.530 / 2.348 | ✓ | ✓ |
| jq | 54.120 / 19.102 | 52.539 / 25.828 | 51.845 / 19.102 | ✓ | ✓ |
| jaq | 25.432 / 34.781 | 29.039 / 36.770 | 23.281 / 34.766 | ✓ | ✓ |
| gojq | 44.777 / 27.531 | 54.199 / 31.281 | 45.418 / 27.281 | ✓ | ✓ |
| qj | 24.175 / 22.199 | 21.031 / 22.133 | 23.360 / 22.133 | ✓ | ✓ |
| tq | 37.784 / 43.047 | 45.012 / 43.336 | 37.447 / 43.055 | ✓ | ✓ |

### Native SQL on standard input

| Command | ok-err-ok | high | err-ok-ok | Mixed | Duplicate |
| --- | --- | --- | --- | --- | --- |
| sq | 629.917 / 111.984 | 629.924 / 99.566 | 623.318 / 101.137 | × | ✓ |

### Native queries on a file

| Command | ok-err-ok | high | err-ok-ok | Mixed | Duplicate |
| --- | --- | --- | --- | --- | --- |
| rjaq-file | 6.590 / 2.348 | 10.304 / 5.848 | 6.640 / 2.348 | — | — |
| duckdb-single | 51.209 / 54.355 | 54.138 / 53.613 | 50.516 / 54.199 | × | × |
| duckdb | 51.267 / 54.414 | 55.159 / 58.434 | 51.180 / 54.695 | × | × |
| duckdb-eight | 51.344 / 53.242 | 55.881 / 61.695 | 50.305 / 53.672 | × | × |
| polars | 326.234 / 73.109 | 322.428 / 80.645 | 321.582 / 72.684 | × | × |
| yq | 231.237 / 201.395 | 415.845 / 238.645 | 221.963 / 184.395 | × | ✓ |
| fx | 66.865 / 60.707 | 99.173 / 59.758 | 67.362 / 60.008 | × | ✓ |
| fq-file | 13217.760 / 90.285 | 13086.608 / 96.023 | 13102.171 / 90.379 | ✓ | ✓ |
| jello | 91.291 / 22.289 | 94.372 / 24.902 | 87.718 / 22.289 | × | ✓ |
| trdsql | 26.908 / 17.715 | 31.718 / 17.965 | 26.671 / 17.637 | × | ✓ |
| sjq-lines | 60.404 / 24.070 | 56.541 / 30.258 | 64.113 / 24.074 | ✓ | ✓ |
| mlr-lines | 98.239 / 101.395 | 126.656 / 108.879 | 94.338 / 101.332 | × | ✓ |

### Ordered records with an n column

| Command | ok-err-ok | high | err-ok-ok | Mixed | Duplicate |
| --- | --- | --- | --- | --- | --- |
| qsv | 21.892 / 59.695 | 25.188 / 66.770 | 21.902 / 60.086 | × | × |
| dsq | 80.801 / 64.602 | 118.225 / 65.469 | 78.683 / 68.098 | × | ✓ |
| logq | 5.363 / 6.086 | 12.102 / 8.816 | 5.252 / 6.086 | × | ✓ |

### Other settings for the same executable

| Command | ok-err-ok | high | err-ok-ok | Mixed | Duplicate |
| --- | --- | --- | --- | --- | --- |
| tq-file | 36.036 / 42.906 | 43.083 / 42.527 | 35.384 / 42.574 | ✓ | ✓ |
| tq-raised | 35.879 / 42.559 | 42.473 / 42.555 | 35.121 / 42.578 | ✓ | ✓ |

DuckDB reads only status as VARCHAR, with 1, 2 or 8 threads. The 2 GB setting reads back as 1.8 GiB. Polars reads status as a string and uses streaming aggregation. Miller parses each record explicitly. sq reads regular-file stdin, like rjaq in the identical-command group. qsv, dsq and logq serialize ordered n-column records. Each format has its own byte oracle. The extra tq settings reuse the same executable. Peer spill counters are unavailable. Database limits, process RSS and rjaq grouping charges measure different resources.

## Exclusions

| Command or project | Reason |
| --- | --- |
| sjq | Both invalid tails leak counts despite exit 2. See sjq-lines. |
| zq | Signal 11 with 30,000 keys. Both invalid tails leak counts. Duplicate fields differ. |
| qq | Invalid tails send diagnostics to stdout with exit 1. |
| fq | Reads one value. The tiny case gives [1]. See fq-file. |
| mlr | The JSONL reader emits [1,2] and exits 1 on malformed input. See mlr-lines. |
| dasel | Rejected JSONL mode. An array wrapper changes the input. |
| jql | Projects status per line. No grouped count found. |
| jg | Projects status or counts all matches. |
| jj | Projects values or counts all matches. |
| jp | JSONL projection returns null. Array mode also rejects group_by. |
| qq-file | File mode also sends errors to stdout. |
| jsift | First-seen order. ORDER BY becomes a filename. Both invalid tails exit 0 with partial groups. |
| zq-lines | Extra checks hit signal 11 in 2 of 6 high runs and 4 of 6 err/ok/ok runs. |
| jdx | The non-interactive wildcard returned rows on all 3 large inputs. It rejected the grouped count. |
| jqp | Interactive query UI. No one-shot command in the documented flags. |
| jless | Interactive viewer. No grouped count command found. |
| gron | Flattening requires another tool to group. |
| pyyaml | YAML parser. No comparable JSONL grouping command. |

## Evidence and reproduction

One process at a time with a private work directory, regular output files and no network. Formal timings include startup. Each case uses 1 warm-up and 5 interleaved rounds with seed 617. Time and peak RSS use separate medians. Any failed round removes that result from comparison. Limits per invocation are 120 seconds, 4 GiB RSS and 16 GiB virtual address space.

[Builds](builds.json) · [Environment](manifest.json) · [Commands and digests](plan.json) · [Raw records](samples.jsonl) · [Summary](summary.json)

[Tool identities](../survey/identities.json) · [Survey probes](../survey/probes.jsonl) · [Reader controls](../survey/controls.json) · [Repeated probes](../survey/repeat.json) · [Methods](../survey/method.json) · [Decisions](../survey/decisions.json) · [Source checks](../survey/source-only.json) · [Input generator](../survey/inputs.py) · [Workloads](../plan.py)

From this report directory, verify saved evidence or replay in a fresh directory. Use a trusted checkout for REPO, a private path map for PATHS and distinct physical cores for CPUS. SOURCE contains the Git objects. Before formal timing, refresh the survey and confirm both revisions and their proof receipts.

```sh
python3 -B ../check.py . --formal
taskset -c "$CPUS" python3 -B ../measure.py --root "$REPO" --git "$SOURCE" --paths "$PATHS" --builds builds.json --output ../replay --formal
python3 -B ../check.py ../replay --builds builds.json --formal --render
```
