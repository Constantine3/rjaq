# Indexed summaries and selection

[Benchmark history](../ai-benchmarks.md)

## Scalar defaults in indexed summaries

For [#476](https://github.com/Constantine3/rjaq/issues/476), an indexed field in a
summary object can use the same array fold with or without a scalar
default. Apply the fallback when finishing the slot, after any lookup
error. With `// 7` an absent index, an empty array, null and false
produce 7. Zero stays zero.

Here `content` is a sibling of `usage`. The fold can still retain a
large value *inside* `usage`. Tests include wrong types, last-key-wins
replacement, malformed skipped content and multiple output slots.

### Keeping the array and an indexed default

[Review of the first patch](https://github.com/Constantine3/rjaq/pull/487#pullrequestreview-6521788615)
found a regression. Requesting both `.messages` and an indexed default
changed the plan to `records`. An unrelated top-level string then
contributed to peak RSS. If a plan that tried an indexed default fails,
the planner now retries with the earlier handling of defaults. Both
field orders retain `.messages` and skip `.unused` under `summary`.
A single indexed field still uses the array fold.

```sh
python3 -c 'import json; print(json.dumps({"messages":[{"usage":{"total_tokens":314}}],"unused":"x"*(64<<20)},separators=(",",":")))' > wide.jsonl
for q in '{all:.messages,tokens:(.messages[0].usage.total_tokens // 7)}' '{tokens:(.messages[0].usage.total_tokens // 7),all:.messages}'
do
  for program in before candidate
  do
    "$program" --explain -c "$q"
    /usr/bin/time -f '%M KiB' "$program" -c "$q" < wide.jsonl
  done
done
```

The [follow-up samples, build identities and survey](../benchmarks/indexed-summary-mixed-383f1b1-a5e75ed.json)
compare [`383f1b1`](https://github.com/ForeverEnjoy/rjaq/commit/383f1b11f74d0b8b543d5dd3c3b266498059491a)
with the corrected `src` tree `a5e75ed` on 2026-12-27. Use the same paired
procedure below with seeds 617 and 701. For `all-first` and `all-last`,
use the two queries above, replace 64 with 8 for the smaller case
and repeat the row with empty `unused` 2,048 times for `short`.
`plain` and `default` reuse the single-field fixtures below.

| Input and query | Peak KiB | Wall ms | Change | Peak KiB, repeat | Wall ms, repeat | Change |
|---|---:|---:|---:|---:|---:|---:|
| `short.all-first` | 2,672 → 2,600 | 29.513 → 27.592 | -6.51% | 2,736 → 2,600 | 23.702 → 22.387 | -5.55% |
| `8MiB.all-first` | 11,100 → 2,600 | 9.537 → 5.938 | -37.74% | 11,100 → 2,600 | 8.926 → 5.772 | -35.34% |
| `64MiB.all-first` | 68,076 → 2,600 | 61.402 → 34.602 | -43.65% | 67,952 → 2,600 | 60.303 → 33.518 | -44.42% |
| `short.all-last` | 2,680 → 2,604 | 31.876 → 30.410 | -4.60% | 2,740 → 2,604 | 22.776 → 21.598 | -5.17% |
| `8MiB.all-last` | 11,104 → 2,608 | 11.601 → 7.801 | -32.75% | 11,168 → 2,604 | 8.421 → 5.498 | -34.72% |
| `64MiB.all-last` | 68,072 → 2,604 | 72.782 → 35.806 | -50.80% | 68,016 → 2,604 | 61.370 → 33.184 | -45.93% |
| `8MiB.plain` | 2,656 → 2,596 | 8.883 → 9.228 | +3.89% | 2,596 → 2,600 | 5.351 → 5.512 | +3.01% |
| `64MiB.plain` | 2,660 → 2,596 | 46.773 → 52.154 | +11.50% | 2,656 → 2,660 | 32.153 → 33.644 | +4.64% |
| `short.plain` | 2,596 → 2,600 | 115.041 → 121.757 | +5.84% | 2,600 → 2,596 | 108.205 → 107.244 | -0.89% |
| `8MiB.default` | 2,596 → 2,596 | 6.751 → 6.881 | +1.92% | 2,600 → 2,600 | 4.684 → 4.949 | +5.66% |
| `64MiB.default` | 2,656 → 2,596 | 40.367 → 39.391 | -2.42% | 2,596 → 2,656 | 31.059 → 32.572 | +4.87% |
| `short.default` | 2,660 → 2,600 | 144.049 → 139.797 | -2.95% | 2,656 → 2,600 | 114.673 → 112.650 | -1.76% |

With the existing Linux limits and a 1 GiB string, the two mixed
queries peaked at 2,664 and 2,604 KiB. The single `// 0` query
peaked at 2,600 KiB with `content` next to `usage`.
Repeat the controls below for `summary` and `indexed-defaults` using
both seeds. Among 25 controls the largest wall increase was
`indexed-defaults.messages64.piped` (+45.59% and +4.01% in run order). The largest peak increase was
`summary.columns1024.distinct` (+4 and +124 KiB).

The same 19 tools ran on both field orders with ten small
inputs and both wide files. The published rjaq control, jq, jaq and
qj matched both orders. The raw results keep native alternatives,
partial lookups and exclusions separate. No peer timings are inferred.

### Original single-field comparison

- `path` runs `-c '.messages[0].usage.total_tokens // 0'`.
- `plain` runs `-c '{tokens:.messages[0].usage.total_tokens}'`.
- `default` runs `-c '{tokens:(.messages[0].usage.total_tokens // 0)}'`.

These are development builds measured on 2026-12-27. Compare
[`8c69fd2`](https://github.com/Constantine3/rjaq/commit/8c69fd25de05228d36ff04bd8f48136f755e7e88)
with this patch alone (Git `src` tree `fb5ee20`). The
[build record](../benchmarks/indexed-summary-8c69fd2-fb5ee20-builds.json)
gives revisions, binary hashes, toolchain, host and limits.
Each cell shows medians in previous → candidate order. The two runs
use seeds 617 and 701.

| Input and query | Peak KiB, first run | Peak KiB, repeat | Wall ms, first run | Wall ms, repeat |
|---|---:|---:|---:|---:|
| `8MiB.path` | 2,532 → 2,592 | 2,660 → 2,656 | 5.423 → 5.515 (+1.69%) | 7.156 → 6.905 (-3.51%) |
| `64MiB.path` | 2,656 → 2,592 | 2,652 → 2,592 | 35.575 → 37.203 (+4.58%) | 36.355 → 37.371 (+2.79%) |
| `short.path` | 2,592 → 2,592 | 2,652 → 2,592 | 137.447 → 136.512 (-0.68%) | 176.087 → 171.913 (-2.37%) |
| `8MiB.plain` | 2,588 → 2,652 | 2,652 → 2,648 | 4.259 → 4.436 (+4.15%) | 6.680 → 7.523 (+12.62%) |
| `64MiB.plain` | 2,592 → 2,588 | 2,588 → 2,592 | 28.035 → 29.215 (+4.21%) | 37.082 → 38.782 (+4.58%) |
| `short.plain` | 2,652 → 2,592 | 2,648 → 2,592 | 107.033 → 109.800 (+2.59%) | 131.698 → 128.988 (-2.06%) |
| `8MiB.default` | 11,080 → 2,588 | 11,080 → 2,592 | 7.110 → 4.633 (-34.85%) | 9.731 → 5.850 (-39.88%) |
| `64MiB.default` | 68,156 → 2,652 | 68,156 → 2,652 | 48.391 → 28.140 (-41.85%) | 58.616 → 30.973 (-47.16%) |
| `short.default` | 2,592 → 2,648 | 2,588 → 2,652 | 135.779 → 109.307 (-19.50%) | 147.417 → 114.102 (-22.60%) |

The defaulted summary took less time on both the short and wide
files. The plain summary at 64 MiB took 4.21% and 4.58% longer.
The memory bound here applies to the unused sibling in the fixture.

Across 31 additional controls, the largest elapsed increase was for
`indexed-defaults.messages8.piped` (+25.26% and +5.57% in run order).
The largest peak increase was for `summary.columns512.repeated`
(+120 and +0 KiB). The [control samples](../benchmarks/indexed-summary-8c69fd2-fb5ee20-controls.jsonl)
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
| `plain` | 2652 | 2524 | 2584 | 2588 |
| `default` | 11084 | 2652 | 2588 | 2588 |

All peaks in this table are KiB. The 1 GiB file uses the same layout.

The [tool survey](../benchmarks/indexed-summary-8c69fd2-fb5ee20-survey.json) records the latest stable
artifacts checked on 2026-12-27, commands, documentation, stdout,
diagnostics and exclusions. All 19 tools ran on the small fixtures
(570 probes) and each matching input shape. The published rjaq
control, jq, jaq, gojq and qj passed every small query check. For example, zq produced a different object on the defaulted lookup. The yq probe differed on a wrong type.
For errors, the survey requires a failure, empty stdout and a diagnostic.
The rjaq regression tests also compare the diagnostics themselves.

Only verified commands were timed (45 tool and input combinations,
one warmup and five shuffled repetitions). Native equivalents and
partial lookups have separate labels. The survey includes the order and
raw measurements. The table above compares the two source builds only.

### Reproduce scalar defaults in indexed summaries

Build both trees with `./scripts/setup.sh`. Put absolute symlinks to
their verified `bazel-bin/rjaq` executables on `PATH` as `before` and
`candidate`. Run the following from the candidate checkout.

For each wide input write `{"ok":true,"messages":[{"usage":{"total_tokens":314},"content":"…"}]}`
as a single compact JSON line, ending with LF. Replace the ellipsis
with 8 or 64 MiB of ASCII `x`. The `short` file has 16,384 lines with
empty content, alternating `true` with 2 and `false` with 1. Use the
same field order throughout.

Use the [paired samples](../benchmarks/indexed-summary-8c69fd2-fb5ee20-cases.jsonl)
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
  for suite in summary indexed-defaults general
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
    ('{tokens:.messages[0].usage.total_tokens}', b'{"tokens":314}\n'),
    ('{tokens:(.messages[0].usage.total_tokens // 0)}', b'{"tokens":314}\n'),
]:
    peak, error = measure("candidate", Path("wide.jsonl"), [], query, expected)
    print(query, peak, error)
    assert error is None
PY
```

## Fixed array indexes after select

For [#475](https://github.com/Constantine3/rjaq/issues/475), the direct reader can
keep one sparse array lookup alongside a separate top-level flag. The
selected value retains its original index. Missing and very large
indexes need no preceding slots. The predicate runs before the lookup
can report an error. A shared root, an output that reads the whole
array or a second index keeps the existing projection.

The native planner test reads a nonzero index through a one-byte
buffer and checks the one-entry map. CLI comparisons cover both flag
values, missing and huge indexes, duplicate ancestors and flags, wrong
types and malformed tails.

- `path` runs `-c '.messages[0].usage.total_tokens'`.
- `pass` runs `-c 'select(.ok) | .messages[0].usage.total_tokens'`.
- `drop` runs `-c 'select(.ok == false) | .messages[0].usage.total_tokens'`.

These are development builds measured on 2026-12-27. Compare
[`8c69fd2`](https://github.com/Constantine3/rjaq/commit/8c69fd25de05228d36ff04bd8f48136f755e7e88)
with this patch alone (Git `src` tree `4f5d9a2`). The
[build record](../benchmarks/selected-index-8c69fd2-4f5d9a2-builds.json)
gives revisions, binary hashes, toolchain, host and limits.
Each cell shows medians in previous → candidate order. The two runs
use seeds 617 and 701.

| Input and query | Peak KiB, first run | Peak KiB, repeat | Wall ms, first run | Wall ms, repeat |
|---|---:|---:|---:|---:|
| `8MiB.path` | 2,648 → 2,592 | 2,652 → 2,588 | 8.154 → 8.331 (+2.17%) | 5.816 → 6.319 (+8.65%) |
| `64MiB.path` | 2,648 → 2,656 | 2,584 → 2,652 | 33.748 → 31.658 (-6.19%) | 32.789 → 33.706 (+2.80%) |
| `short.path` | 2,588 → 2,656 | 2,588 → 2,592 | 147.191 → 169.802 (+15.36%) | 128.352 → 134.472 (+4.77%) |
| `8MiB.pass` | 10,932 → 2,512 | 10,996 → 2,508 | 9.908 → 6.332 (-36.10%) | 8.800 → 6.010 (-31.70%) |
| `64MiB.pass` | 68,152 → 2,572 | 68,212 → 2,572 | 65.956 → 44.714 (-32.21%) | 58.443 → 31.461 (-46.17%) |
| `short.pass` | 2,504 → 2,572 | 2,568 → 2,512 | 96.182 → 109.942 (+14.31%) | 85.957 → 88.320 (+2.75%) |
| `8MiB.drop` | 10,928 → 2,444 | 10,868 → 2,444 | 12.162 → 8.074 (-33.61%) | 9.325 → 5.720 (-38.66%) |
| `64MiB.drop` | 68,020 → 2,444 | 67,952 → 2,448 | 63.875 → 31.955 (-49.97%) | 63.835 → 31.589 (-50.51%) |
| `short.drop` | 2,568 → 2,636 | 2,568 → 2,508 | 80.281 → 80.802 (+0.65%) | 86.573 → 88.233 (+1.92%) |

At 64 MiB the two predicates took less time in both runs. On the
short file the `.ok` predicate took 14.31% and 2.75% longer.
The `.ok == false` predicate took 0.65% and 1.92% longer. Even the bare
path varied by +15.36% and +4.77% on that file. This change targets
retained memory and does not guarantee a speedup on small records.

Across 34 additional controls, the largest elapsed increase was for
`indexed-defaults.messages64.piped` (+50.31% and +3.36% in run order).
The largest peak increase was for `selection.usage1.object`
(+72 and -120 KiB). The [control samples](../benchmarks/selected-index-8c69fd2-4f5d9a2-controls.jsonl)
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
| `path` | 2648 | 2592 | 2656 | 2712 |
| `pass` | 11060 | 2508 | 2512 | 2572 |
| `drop` | 10932 | 2504 | 2508 | 2512 |

All peaks in this table are KiB. The 1 GiB file uses the same layout.

The [tool survey](../benchmarks/selected-index-8c69fd2-4f5d9a2-survey.json) records the latest stable
artifacts checked on 2026-12-27, commands, documentation, stdout,
diagnostics and exclusions. All 19 tools ran on the small fixtures
(551 probes) and each matching input shape. The published rjaq
control, jq, jaq, gojq and qj passed every small query check. The bare path also passed with zq. Its filtered queries differed on a duplicate flag.
For errors, the survey requires a failure, empty stdout and a diagnostic.
The rjaq regression tests also compare the diagnostics themselves.

Only verified commands were timed (48 tool and input combinations,
one warmup and five shuffled repetitions). Native equivalents and
partial lookups have separate labels. The survey includes the order and
raw measurements. The table above compares the two source builds only.

### Reproduce fixed array indexes after select

Build both trees with `./scripts/setup.sh`. Put absolute symlinks to
their verified `bazel-bin/rjaq` executables on `PATH` as `before` and
`candidate`. Run the following from the candidate checkout.

For each wide input write `{"ok":true,"messages":[{"usage":{"total_tokens":314},"content":"…"}]}`
as a single compact JSON line, ending with LF. Replace the ellipsis
with 8 or 64 MiB of ASCII `x`. The `short` file has 16,384 lines with
empty content, alternating `true` with 2 and `false` with 1. Use the
same field order throughout.
The `pass` and `drop` labels refer to the wide row. Each predicate
accepts half of the short rows.

Use the [paired samples](../benchmarks/selected-index-8c69fd2-4f5d9a2-cases.jsonl)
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
python3 tests/streaming.py ./bazel-bin/rjaq --baseline before
for seed in 617 701
do
  for suite in selection indexed-defaults general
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
    ('.messages[0].usage.total_tokens', b'314\n'),
    ('select(.ok) | .messages[0].usage.total_tokens', b'314\n'),
    ('select(.ok == false) | .messages[0].usage.total_tokens', b''),
]:
    peak, error = measure("candidate", Path("wide.jsonl"), [], query, expected)
    print(query, peak, error)
    assert error is None
PY
```
