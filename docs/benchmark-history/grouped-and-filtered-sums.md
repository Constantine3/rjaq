# Grouped and filtered sums

[Benchmark history](../ai-benchmarks.md)

## Grouped sums with a fixed object path

For [#474](https://github.com/Constantine3/rjaq/issues/474), the reader now retains
the top-level group key and the complete value at one fixed object path
before the sorter accounts for the row. The first case is a direct scalar
`map(…)|add` per group. Computed outputs and multiple keys keep their
existing plans. The budget still covers the retained values.

```sh
q='group_by(.run) | map(map(.response.usage.total_tokens) | add)'
rjaq --json-errors -cs --max-group-bytes 4096 --group-stats "$q" < usage.jsonl
```

The two input records occupy 16,504 bytes in each layout. With spill
allowed and again with `--no-spill`, the candidate returned `[5]`, counted
two input rows and one group, and wrote zero spill bytes. Its peak was
942 accounted bytes in all six runs. The previous build used 1,838
accounted bytes with the body at the root. Moving it under `response` or
`response.usage` produced `group_budget_exceeded` and exit status 5
in both modes. These counters measure the grouping budget separately
from process RSS.

The regression also checks a large key, a large selected value, duplicate
keys, malformed skipped content and a parse error after a failed lookup.
With a smaller budget a row can now fit on its own while the buffer still
needs to spill. At 1,024 bytes with `--no-spill`, 4, 8, 24 and 131 rows
cycling through three keys with 512 unused bytes each changed from
`group_budget_exceeded` to `spill_disabled`. All four matched ordinary
evaluation with spill enabled.

These are development builds measured on 2026-12-27. Compare
[`8c69fd2`](https://github.com/Constantine3/rjaq/commit/8c69fd25de05228d36ff04bd8f48136f755e7e88)
with this patch alone (Git `src` tree `69ad581`). The
[build record](../benchmarks/group-sum-8c69fd2-69ad581-builds.json)
gives revisions, binary hashes, toolchain, host and limits.
Each cell shows medians in previous → candidate order. The two runs
use seeds 617 and 701.

| Input and query | Peak KiB, first run | Peak KiB, repeat | Wall ms, first run | Wall ms, repeat |
|---|---:|---:|---:|---:|
| `root.group` | 2,796 → 2,672 | 2,732 → 2,732 | 2.036 → 2.059 (+1.12%) | 1.694 → 1.902 (+12.28%) |
| `root.group.spill` | 2,728 → 2,728 | 2,728 → 2,728 | 2.268 → 2.136 (-5.82%) | 1.845 → 1.767 (-4.23%) |
| `root.group.no-spill` | 2,728 → 2,668 | 2,664 → 2,732 | 2.181 → 2.234 (+2.44%) | 1.663 → 1.672 (+0.53%) |
| `response.group` | 2,760 → 2,732 | 2,756 → 2,736 | 2.307 → 2.378 (+3.10%) | 1.784 → 1.823 (+2.18%) |
| `usage.group` | 2,756 → 2,732 | 2,760 → 2,732 | 1.539 → 1.529 (-0.67%) | 1.852 → 1.724 (-6.93%) |
| `short.group` | 2,752 → 2,752 | 2,752 → 2,752 | 16.669 → 16.852 (+1.10%) | 16.535 → 15.444 (-6.60%) |
| `wide.group` | 5,096 → 2,748 | 5,036 → 2,684 | 8.003 → 7.157 (-10.57%) | 8.128 → 7.268 (-10.58%) |

The wider multi-group case used about half as much peak RSS in both
runs. Elapsed time on the short file moved in opposite directions
(+1.10% and −6.60%). Rows that failed the budget check on the
previous build have no timing ratio. The samples include both outcomes.

Across 10 additional controls, the largest elapsed increase was for
`general.int` (+4.09% and +0.84% in run order).
The largest peak increase was for `general.copy`
(+68 and +68 KiB). The [control samples](../benchmarks/group-sum-8c69fd2-69ad581-controls.jsonl)
include both runs for every case. Host load and process startup affect
these measurements, especially the small inputs.

The [tool survey](../benchmarks/group-sum-8c69fd2-69ad581-survey.json) records the latest stable
artifacts checked on 2026-12-27, commands, documentation, stdout,
diagnostics and exclusions. All 19 tools ran on the small fixtures
(114 probes) and each matching input shape. The published rjaq
control, jq, jaq, gojq and qj passed every small query check. The seven other jq-style CLIs rejected `--max-group-bytes`. Their unbounded results cannot establish an accounting or spill limit.
For errors, the survey requires a failure, empty stdout and a diagnostic.
The rjaq regression tests also compare the diagnostics themselves.

Only verified commands were timed (25 tool and input combinations,
one warmup and five shuffled repetitions). Native equivalents and
partial lookups have separate labels. The survey includes the order and
raw measurements. The table above compares the two source builds only.

### Reproduce grouped sums with a fixed object path

Build both trees with `./scripts/setup.sh`. Put absolute symlinks to
their verified `bazel-bin/rjaq` executables on `PATH` as `before` and
`candidate`. Run the following from the candidate checkout.

Use compact JSONL with a final LF. For `root`, `response` and `usage`,
write one row each for `n` equal to 2 and 3. Start with
`{"run":1,"response":{"usage":{"total_tokens":n}}}` and append `body`
with 8,192 `x` characters to the named object. `spill` allows spill,
`no-spill` adds `--no-spill` and the unqualified query uses only `-cs`.
`short` has 16,384 rows without `body`. `wide` has 1,024 rows with
`body` inside `usage`. Both use `run = i % 16` from zero and a counter of 1.

Use the [paired samples](../benchmarks/group-sum-8c69fd2-69ad581-cases.jsonl)
for exact arguments, byte counts, input and output hashes and execution
order. For each seed, initialize Python `random.Random(seed)` once.
For each case in file order, shuffle a fresh `["before", "after"]` once
for a warmup and once per measured pair (11 pairs). Pin both processes
to one logical CPU (39 here), running one at a time. Pass a regular
file as stdin. Capture both output streams and verify status and bytes
each time. Measure elapsed time around the process with
`time.perf_counter_ns()` including startup. Record peak RSS and file
I/O with GNU `time -q -o FILE -f '%M %I %O'`.

Use fresh report filenames for the additional controls. The suite
records RSS in MiB. Check each report against the same binaries.

```sh
python3 tests/spill.py ./bazel-bin/rjaq
for seed in 617 701
do
  for suite in group-stats general
  do
    file=$(mktemp)
    set -- --suite "$suite" --before before --rjaq candidate --repeat 7 --seed "$seed"
    taskset -c 39 python3 scripts/bench-queries.py "$@" > "$file"
    taskset -c 39 python3 scripts/bench-queries.py "$@" --check-report "$file"
  done
done
```

## Filtered sums over nested fields

For [#477](https://github.com/Constantine3/rjaq/issues/477), a filtered `map`
followed by `add` can retain a top-level flag and a fixed object path.
The reader validates skipped bytes. The mapper still checks the flag
before it evaluates the nested lookup. No matches produce `null`.

For a selected `1` followed by `"abc"` and then a record with `usage: true`,
accepting the last record reports the lookup failure. Rejecting it
reports the addition failure. Tests also cover duplicate ancestors,
repeated flags and malformed input in skipped content.

- `plain` runs `-cs 'map(.response.usage.total_tokens) | add'`.
- `pass` runs `-cs 'map(select(.ok) | .response.usage.total_tokens) | add'`.
- `drop` runs `-cs 'map(select(.ok == false) | .response.usage.total_tokens) | add'`.

These are development builds measured on 2026-12-27. Compare
[`8c69fd2`](https://github.com/Constantine3/rjaq/commit/8c69fd25de05228d36ff04bd8f48136f755e7e88)
with this patch alone (Git `src` tree `56bd3ab`). The
[build record](../benchmarks/filtered-sum-8c69fd2-56bd3ab-builds.json)
gives revisions, binary hashes, toolchain, host and limits.
Each cell shows medians in previous → candidate order. The two runs
use seeds 617 and 701.

| Input and query | Peak KiB, first run | Peak KiB, repeat | Wall ms, first run | Wall ms, repeat |
|---|---:|---:|---:|---:|
| `8MiB.plain` | 2,712 → 2,716 | 2,716 → 2,716 | 4.180 → 4.214 (+0.82%) | 6.754 → 6.596 (-2.34%) |
| `64MiB.plain` | 2,652 → 2,716 | 2,716 → 2,716 | 26.262 → 26.270 (+0.03%) | 30.340 → 33.514 (+10.46%) |
| `short.plain` | 2,716 → 2,716 | 2,716 → 2,716 | 15.134 → 14.988 (-0.96%) | 20.685 → 20.255 (-2.08%) |
| `8MiB.pass` | 11,144 → 2,720 | 11,144 → 2,844 | 7.072 → 4.466 (-36.85%) | 11.931 → 7.921 (-33.61%) |
| `64MiB.pass` | 68,164 → 2,720 | 68,224 → 2,780 | 50.214 → 26.363 (-47.50%) | 61.263 → 30.808 (-49.71%) |
| `short.pass` | 2,776 → 2,716 | 2,716 → 2,720 | 16.812 → 16.075 (-4.38%) | 20.338 → 18.722 (-7.94%) |
| `8MiB.drop` | 11,080 → 2,652 | 11,144 → 2,716 | 7.586 → 4.737 (-37.55%) | 9.470 → 5.508 (-41.84%) |
| `64MiB.drop` | 68,032 → 2,656 | 68,032 → 2,780 | 51.490 → 28.027 (-45.57%) | 61.311 → 31.927 (-47.93%) |
| `short.drop` | 2,716 → 2,716 | 2,716 → 2,780 | 16.613 → 15.856 (-4.56%) | 20.808 → 19.138 (-8.03%) |

With a 64 MiB sibling, both filtered cases took less time in both
runs. For the unfiltered query, wall time at that size increased by
0.03% and 10.46%. Short filtered queries saw smaller gains.

Across 32 additional controls, the largest elapsed increase was for
`selection.usage1.predicate` (-1.41% and +21.31% in run order).
The largest peak increase was for `slurp-add.rows8192.plain`
(-60 and +124 KiB). The [control samples](../benchmarks/filtered-sum-8c69fd2-56bd3ab-controls.jsonl)
include both runs for every case. Host load and process startup affect
these measurements, especially the small inputs.

A separate run used `tests/stream_scale.py` with its 320 MiB address
space limit and strict peak RSS ceiling of 8,192 KiB. The previous
build exceeded the RSS ceiling on the affected queries at 8 MiB.
At 64 MiB those queries exited with status 133 under that address
space limit. The paired table uses completed runs without that cap.
The candidate passed at all three sizes.

| Query | Previous at 8 MiB | After at 8 MiB | After at 64 MiB | After at 1 GiB |
|---|---:|---:|---:|---:|
| `plain` | 2648 | 2780 | 2844 | 2648 |
| `pass` | 11080 | 2652 | 2652 | 2720 |
| `drop` | 11080 | 2652 | 2588 | 2716 |

All peaks in this table are KiB. The 1 GiB file uses the same layout.

The [tool survey](../benchmarks/filtered-sum-8c69fd2-56bd3ab-survey.json) records the latest stable
artifacts checked on 2026-12-27, commands, documentation, stdout,
diagnostics and exclusions. All 19 tools ran on the small fixtures
(665 probes) and each matching input shape. The published rjaq
control, jq, jaq, gojq and qj passed every small query check. The short filtered yq runs reached the 45-second file deadline. The sjq probe differed on malformed input.
For errors, the survey requires a failure, empty stdout and a diagnostic.
The rjaq regression tests also compare the diagnostics themselves.

Only verified commands were timed (45 tool and input combinations,
one warmup and five shuffled repetitions). Native equivalents and
partial lookups have separate labels. The survey includes the order and
raw measurements. The table above compares the two source builds only.

### Reproduce filtered sums over nested fields

Build both trees with `./scripts/setup.sh`. Put absolute symlinks to
their verified `bazel-bin/rjaq` executables on `PATH` as `before` and
`candidate`. Run the following from the candidate checkout.

For each wide input write `{"ok":true,"response":{"usage":{"total_tokens":314},"content":"…"}}`
as a single compact JSON line, ending with LF. Replace the ellipsis
with 8 or 64 MiB of ASCII `x`. The `short` file has 16,384 lines with
empty content, alternating `true` with 2 and `false` with 1. Use the
same field order throughout.
The `pass` and `drop` labels refer to the wide row. Each predicate
accepts half of the short rows.

Use the [paired samples](../benchmarks/filtered-sum-8c69fd2-56bd3ab-cases.jsonl)
for exact arguments, byte counts, input and output hashes and execution
order. For each seed, initialize Python `random.Random(seed)` once.
For each case in file order, shuffle a fresh `["before", "after"]` once
for a warmup and once per measured pair (11 pairs). Pin both processes
to one logical CPU (39 here), running one at a time. Pass a regular
file as stdin. Capture both output streams and verify status and bytes
each time. Measure elapsed time around the process with
`time.perf_counter_ns()` including startup. Record peak RSS and file
I/O with GNU `time -q -o FILE -f '%M %I %O'`.

Use fresh report filenames for the additional controls. The suite
records RSS in MiB. Check each report against the same binaries.

```sh
python3 tests/flags.py ./bazel-bin/rjaq
python3 tests/streaming.py ./bazel-bin/rjaq --baseline before
for seed in 617 701
do
  for suite in slurp-add selection general
  do
    file=$(mktemp)
    set -- --suite "$suite" --before before --rjaq candidate --repeat 7 --seed "$seed"
    taskset -c 39 python3 scripts/bench-queries.py "$@" > "$file"
    taskset -c 39 python3 scripts/bench-queries.py "$@" --check-report "$file"
  done
done
```

Repeat the memory check on a writable copy of each wide input,
`wide.jsonl`. To reproduce a previous failure, substitute `before` at
8 and 64 MiB. The Linux helper adds `-c` and expects GNU time at
`/usr/bin/time`. On the measurement host the runner substituted the
path to a local copy of GNU time, leaving the helper and limits intact.

```sh
PYTHONPATH=tests python3 - <<'PY'
from pathlib import Path
from stream_scale import measure

for query, expected in [
    ('map(.response.usage.total_tokens) | add', b'314\n'),
    ('map(select(.ok) | .response.usage.total_tokens) | add', b'314\n'),
    ('map(select(.ok == false) | .response.usage.total_tokens) | add', b'null\n'),
]:
    peak, error = measure("candidate", Path("wide.jsonl"), ['-s'], query, expected)
    print(query, peak, error)
    assert error is None
PY
```
