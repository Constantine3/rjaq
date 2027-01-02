# Event paths and subtree pruning

[Benchmark history](../ai-benchmarks.md)

## Signed components of event paths

For [#269](https://github.com/Constantine3/rjaq/issues/269), a trace contains
two messages with token counts 314 and 2 and a metadata count of 99. The
first message also contains an unrelated string of 8 or 64 MiB. This filter
prints just the two message counts in order.

```sh
rjaq --stream -c 'select(length == 2 and .[0][0] == "messages" and .[0][-1] == "total_tokens") | .[1]'
```

On 2026-12-27 the 64 MiB case used 66.836 MiB median peak RSS on
[the original build](https://github.com/Constantine3/rjaq/commit/47886ee8a7c8b882ec4688a1f6ffe014868c3651)
and 2.461 MiB on
[the candidate](https://github.com/Constantine3/rjaq/commit/018681e1033db3ac119fd889546715d2e5552bf2).
Both development binaries matched their Rattle verdicts. The
[build record](../benchmarks/event-builds-47886ee-018681e.json) gives revisions,
executable hashes and CPU settings. The [stable comparison](../ai-benchmarks.md#stable-releases)
is separate.

The [paired samples](../benchmarks/event-components-47886ee-018681e.jsonl)
include every filter. Only the first three queries at each size changed
from `events` to `projected-events` in `--explain`.

- `leading` is the filter above. `interior` tests component 1 for array
  index 0 and keeps the suffix test, returning 314.
- `negative` tests component −2 for `usage`. Like the existing `suffix`
  control on `total_tokens`, it returns 314, 2 and 99.
- `whole` matches the full path to 314. `ordinary` wraps the leading
  query in a local identity call to force full event evaluation.

Cells show median wall time in ms / median peak RSS in MiB. Time includes
process launch. Changes use unrounded time medians.

| Case | Before | Candidate | Time change |
|---|---:|---:|---:|
| events8.leading | 18.503 / 10.961 | 10.287 / 2.461 | -44.40% |
| events8.interior | 17.421 / 10.961 | 10.791 / 2.461 | -38.06% |
| events8.negative | 16.943 / 10.836 | 10.730 / 2.461 | -36.67% |
| events8.suffix | 10.663 / 2.461 | 10.730 / 2.461 | +0.63% |
| events8.whole | 10.121 / 2.461 | 10.949 / 2.461 | +8.18% |
| events8.ordinary | 16.666 / 10.961 | 17.605 / 10.961 | +5.63% |
| events64.leading | 95.476 / 66.836 | 43.330 / 2.461 | -54.62% |
| events64.interior | 105.423 / 66.836 | 42.039 / 2.461 | -60.12% |
| events64.negative | 111.230 / 66.711 | 48.188 / 2.461 | -56.68% |
| events64.suffix | 41.187 / 2.461 | 44.779 / 2.461 | +8.72% |
| events64.whole | 41.602 / 2.461 | 41.834 / 2.461 | +0.56% |
| events64.ordinary | 105.392 / 66.836 | 107.765 / 66.836 | +2.25% |

All six controls took longer in this run, by 0.56% to 8.72%, with unchanged
median peak RSS. The three new projections stayed below 8 MiB in every
sample. They still scan and validate the skipped bytes. This saving depends
on a small active path and small selected values. A large key or a selected
string can still require memory proportional to its size.

### Reproduce the event measurements

Build each linked revision with `RJAQ_PREBUILT=1 ./scripts/setup.sh`, check
`cmp bazel-bin/rjaq bazel-bin/rjaq.verdict` and save the executables as
`out/issue-269/before` and `out/issue-269/after` in the candidate checkout.
Run on Linux with GNU time and an available logical CPU. The measured runs
used CPU 6, one process at a time, regular files on stdin and stdout, one
warm-up per case and seven shuffled rounds. The runner checks stdout bytes,
empty stderr and exit status on every invocation.

```sh
set -- --suite event-components --rjaq ./out/issue-269/after \
  --before ./out/issue-269/before --repeat 7 --seed 617
taskset -c 6 python3 scripts/bench-queries.py "$@" > events.jsonl
taskset -c 6 python3 scripts/bench-queries.py "$@" --check-report events.jsonl
```

### Other readers on event paths

The [tool survey](../ai-benchmarks.md#choosing-comparison-tools) was refreshed on 2026-12-27.
The [probes and raw samples](../benchmarks/event-peers-47886ee-018681e.jsonl)
give the input, argv, expected and observed results for each tool and case.
We checked the latest stable release assets, including rjaq against its
formula. The qj release executable required a newer glibc, so we built
its release tag locally. The build record includes the command.

- jq and qj matched the ordered duplicate keys, empty container, close
  events and recovery probe. Use both as event references. The malformed
  input check requires the complete prefix, status 5 and a diagnostic,
  allowing tool-specific wording.
- gojq matched the ordinary stream cases but rejected `--stream-errors`.
  [tq](https://github.com/commandzero/tq) emitted the error event but
  omitted the next root in that probe. Use both only for the verified
  ordinary queries here.
- jaq, sjq, zq, yq and jj rejected `--stream`. A value lookup cannot
  reproduce the ordered closing events. These tools have no timing here.
- [qq](https://github.com/JFryy/qq) matched the event shape and all six
  filters on the small input. On malformed input it exited 1 and wrote
  the error to stdout, so it failed the preflight for timing. It also
  rejected `--stream-errors`.

We checked [native value projections](../benchmarks/event-projections-47886ee-018681e.json)
separately, without timing them. DuckDB and jsongrep preserved both counts
for a repeated key. DuckDB accepted a trailing comma in an unrelated array.
jsongrep also returned nonempty containers and exited 1 on no match.
yq, fx and Miller kept only the last count for the repeated key.

<details>
<summary>Full ordinary stream results and the separate tq limit experiment</summary>

The first five columns of measurements use identical flags and filters.
They use the same fixtures and timing method as above, with one warm-up
and three measured rounds in shuffled order (seed 617). Each tool first
had to pass the shape, malformed input and individual query probes.
A `limit` cell records a token-size failure before timing. The last column
uses a [separate run](../benchmarks/event-native-47886ee-018681e.jsonl)
with `tq --max-token-bytes 134217728` in place of `tq`. All displayed times
and memory figures are medians in ms / MiB.

| Case | rjaq release | jq | gojq | qj | tq | tq raised limit |
|---|---:|---:|---:|---:|---:|---:|
| events8.leading | 16.436 / 10.789 | 105.638 / 18.293 | 47.059 / 38.828 | 25.127 / 53.582 | 40.289 / 47.082 | 29.831 / 46.961 |
| events8.interior | 18.622 / 10.789 | 109.442 / 18.293 | 57.946 / 38.828 | 17.310 / 53.590 | 41.304 / 46.949 | 50.395 / 46.824 |
| events8.negative | 16.969 / 10.789 | 88.509 / 18.293 | 50.515 / 38.828 | 30.419 / 53.480 | 31.920 / 46.832 | 30.221 / 46.828 |
| events8.suffix | 7.800 / 2.414 | 114.437 / 18.293 | 52.895 / 38.828 | 21.267 / 53.562 | 36.340 / 46.840 | 30.127 / 46.844 |
| events8.whole | 9.562 / 2.414 | 111.980 / 18.293 | 49.569 / 38.953 | 25.761 / 53.590 | 115.330 / 35.539 | 24.903 / 47.352 |
| events8.ordinary | 14.921 / 10.789 | 97.651 / 18.293 | 66.455 / 38.953 | 21.252 / 53.578 | 33.272 / 46.969 | 31.436 / 47.094 |
| events64.leading | 103.306 / 66.789 | 814.045 / 130.293 | 375.185 / 263.453 | 1060.155 / 209.512 | limit | 178.377 / 158.957 |
| events64.interior | 100.587 / 66.789 | 812.906 / 130.293 | 359.116 / 263.328 | 742.854 / 209.402 | limit | 178.927 / 158.965 |
| events64.negative | 95.290 / 66.664 | 897.750 / 130.297 | 341.186 / 263.203 | 885.218 / 209.684 | limit | 178.728 / 158.844 |
| events64.suffix | 46.181 / 2.414 | 805.435 / 130.293 | 298.432 / 199.328 | 1252.188 / 189.840 | limit | 184.151 / 158.859 |
| events64.whole | 38.542 / 2.414 | 806.916 / 130.293 | 377.287 / 263.328 | 1556.706 / 209.578 | limit | 129.697 / 161.754 |
| events64.ordinary | 105.267 / 66.789 | 751.049 / 130.297 | 373.331 / 263.453 | 1108.338 / 191.887 | limit | 190.106 / 158.949 |

</details>

## Pruning disjoint event subtrees

On 2026-12-27 we measured [#472](https://github.com/Constantine3/rjaq/issues/472)
on a trace with 100,000 objects in `noise` followed by one usage counter.
This query prints `314` with both development builds.

```sh
rjaq --stream -c 'select(length == 2 and .[0] == ["usage","total_tokens"]) | .[1]'
```

Both plans already say `projected-events`. Once an object's path begins
with `noise`, none of its descendants can satisfy the fixed path. The
candidate validates the object in the current buffer without constructing
its keys or testing individual events. A probe spans at most eight nested
containers and respects the remaining JSON depth limit. On incomplete or
invalid input the event reader resumes at the original opener. An array
larger than the buffer can still benefit child by child.

### Development builds

We checked [the baseline](https://github.com/Constantine3/rjaq/commit/47886ee8a7c8b882ec4688a1f6ffe014868c3651)
and [the candidate](https://github.com/Constantine3/rjaq/commit/67ca8b7abe5c23a1a6fa3b7f07bcf02fbb30ed83)
against their Rattle verdicts. The [build record](../benchmarks/subtree-builds-47886ee-67ca8b7.json)
pins the executable digests and the [paired samples](../benchmarks/subtree-events-47886ee-67ca8b7.jsonl)
give every command, input and output digest, run order and measurement.

- `fixed` runs the example. `union` also requests `["noise",0,"id"]`, so it
  must visit the first object and return `1` before `314`.
- `suffix` asks for any final key named `total_tokens`. It can match at
  any depth. `ordinary` wraps the fixed query in a local identity call
  to force ordinary event evaluation.
- `dense` runs the fixed query on 100,000 records with a counter in each
  and no unrelated objects. `split` replaces the array of objects with
  one array containing a 4 MiB string that crosses buffer boundaries.

Cells show median elapsed milliseconds / median peak RSS in MiB. Changes
use unrounded elapsed medians. Time includes process startup.

| Case | Before | Candidate | Time change |
|---|---:|---:|---:|
| fixed | 82.913 / 2.523 | 40.209 / 2.465 | -51.51% |
| union | 99.962 / 2.523 | 45.536 / 2.465 | -54.45% |
| suffix | 91.391 / 2.523 | 91.843 / 2.465 | +0.49% |
| ordinary | 814.561 / 2.648 | 812.863 / 2.715 | -0.21% |
| dense | 281.420 / 2.523 | 287.884 / 2.465 | +2.30% |
| split | 5.030 / 2.523 | 4.910 / 2.465 | -2.39% |

The fixed query took 51.51% less time and the union took 54.45% less.
The suffix and dense controls took 0.49% and 2.30% longer respectively.
Median peak RSS for ordinary evaluation rose from 2.648 to 2.715 MiB. All inputs
still require a full scan. The expected saving is per-event work in
rejected containers. Small differences on the controls may include noise.

The [malformed branch checks](../benchmarks/subtree-errors-47886ee-67ca8b7.jsonl)
capture both plans on both builds with and without `--seq`. After emitting
`[["t"],1]`, the reader finds a trailing comma at line 2, column 20 inside
a rejected branch. Plain `--stream` preserves the first row and exits 5.
With `--stream-errors` the path is `["drop","k",1]` and the next record
still emits its counter and close. Each mode matched ordinary events
byte for byte on stdout and stderr, with the same exit status.

### Reproduce the subtree measurements

Build each linked revision with `RJAQ_PREBUILT=1 ./scripts/setup.sh`,
check `cmp bazel-bin/rjaq bazel-bin/rjaq.verdict` and save the two executables
in the candidate checkout as `out/prune/before` and `out/prune/after`.
With GNU time on Linux, pin the runner to an available logical CPU.
We used CPU 6, regular files for stdin and stdout, one timed process at
a time, one warm-up and seven shuffled rounds. Every run must match the
expected output bytes with status zero and empty stderr.

```sh
set -- --suite event-subtrees --rjaq ./out/prune/after \
  --before ./out/prune/before --repeat 7 --seed 617
taskset -c 6 python3 scripts/bench-queries.py "$@" > subtrees.jsonl
taskset -c 6 python3 scripts/bench-queries.py "$@" --check-report subtrees.jsonl
```

### Other readers on the subtree workload

The [survey](../ai-benchmarks.md#choosing-comparison-tools) was refreshed on 2026-12-27.
[Probes and samples](../benchmarks/subtree-peers-47886ee-67ca8b7.jsonl) include
the exact commands, short inputs, expected and observed results and
exclusions. We checked stable release assets and verified rjaq against
the formula. The qj release binary requires a newer glibc on this host.
The build record includes the local build from its release tag.

- rjaq, jq and qj matched duplicate keys, empty containers, close events
  and recovery. Use these as event references.
- gojq rejected `--stream-errors`. [tq](https://github.com/commandzero/tq)
  emitted the error but missed the following value. Include both for
  ordinary `--stream` only.
- [qq](https://github.com/JFryy/qq) printed a malformed-input diagnostic
  on stdout and returned only one of two counters in the dense probe.
  jaq, sjq, zq, yq and [jj](https://github.com/tidwall/jj) rejected
  `--stream`. Exclude these tools from timing.
- [DuckDB's Parquet reader](https://duckdb.org/docs/data/parquet) inspired
  the pruning question. A relational projection does not expose jq's
  ordered JSON path and close events, so it is outside this comparison.

For each eligible tool, run the same six generated cases with its executable
in place of rjaq. Check the ordered shape, malformed-input prefix, status
5 and nonempty diagnostic first. Use the same measurement method as above
with one warm-up and three measured rounds shuffled together with seed 617.
For these peers, insert `timeout -k 2 10` between GNU time and each tool.
Four tq warm-ups reached the ten-second limit (status 124). They have no
timed samples or speed comparison. The earlier uncapped exploration was
interrupted and contributes no samples to this table.
Cells show milliseconds / MiB. These runs are separate from the paired
development builds and the [stable comparison](../ai-benchmarks.md#stable-releases).

| Case | rjaq | jq | gojq | qj | tq |
|---|---:|---:|---:|---:|---:|
| fixed | 86.501 / 2.414 | 678.246 / 2.414 | 1308.812 / 11.215 | 349.296 / 11.957 | timeout |
| union | 116.180 / 2.414 | 822.980 / 2.414 | 1158.237 / 11.281 | 418.595 / 12.543 | timeout |
| suffix | 107.743 / 2.414 | 934.998 / 2.414 | 970.709 / 11.027 | 351.890 / 11.848 | 1589.710 / 15.305 |
| ordinary | 837.293 / 2.539 | 779.369 / 2.414 | 1082.255 / 11.387 | 346.897 / 11.848 | timeout |
| dense | 298.764 / 2.414 | 669.831 / 2.414 | 1327.375 / 11.367 | 332.320 / 11.605 | timeout |
| split | 7.884 / 2.414 | 52.298 / 10.414 | 40.361 / 22.703 | 14.568 / 25.531 | 112.894 / 22.281 |
