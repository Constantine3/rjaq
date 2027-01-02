# Paths, defaults and projections

[Benchmark history](../ai-benchmarks.md)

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
The [build record](../benchmarks/indexed-builds-cc42e3d-484adb0.json) identifies
the executables and measurement environment. The [stable comparison](../ai-benchmarks.md#stable-releases)
uses published binaries separately.

The [indexed samples](../benchmarks/indexed-defaults-cc42e3d-484adb0.jsonl)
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
[object-field controls](../benchmarks/defaults-cc42e3d-484adb0.jsonl) also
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
The [observations and samples](../benchmarks/indexed-peers-cc42e3d-484adb0.jsonl)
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

**Review results.** This separate comparison tested an indexed path and
two ways to supply a default. For each form we checked a normal value,
a missing field, false, null, zero, an out-of-bounds array index and a
syntax error in a skipped field. The direct sjq query accepted invalid
input, so only its two verified default forms were timed. Native yq
commands are reported separately. All three jj queries were excluded.
The table shows median elapsed time in milliseconds and median peak RSS
in MiB with a 64 MiB content string. At both sizes the two rjaq default
forms used less time and memory, while the direct query took longer and
used slightly more peak memory. The raw records include every run and
the reasons for exclusions at both sizes.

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
The `indexed_defaults` generator in [bench-queries.py](../../scripts/bench-queries.py)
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
the right. The [differential tests](../../tests/differential.py) check the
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
The [field samples](../benchmarks/defaults-8ceeb6c.jsonl),
[general controls](../benchmarks/general-defaults-8ceeb6c.jsonl) and
[equivalent filters](../benchmarks/equivalent-defaults-8ceeb6c.jsonl) record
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
The [scale test](../../tests/stream_scale.py) raises the prompt size to 1 GiB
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

The [selection samples](../benchmarks/selection-d4bc18e.jsonl) also include
1 and 8 MiB strings. All three selectors used 2.066 MiB at every size,
down from 3.312, 10.312 and 34.312 MiB. The largest elapsed increases
were 7.49% for `input` in the [general suite](../benchmarks/general-select-d4bc18e.jsonl)
and 3.24% for `fold.parenthesized` in the
[equivalent suite](../benchmarks/equivalent-select-d4bc18e.jsonl).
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
The [query samples](../benchmarks/equivalent-path-de9f908.jsonl) and
[general controls](../benchmarks/general-path-de9f908.jsonl) identify each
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
The [1 GiB streaming suite](../../tests/stream_scale.py) also passed on both builds.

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
logical CPU for both builds. The [runner](../../scripts/bench-queries.py)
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

Raw samples and output hashes — [projections](../benchmarks/projections-columns-24f93b4.jsonl) · [general](../benchmarks/general-columns-24f93b4.jsonl).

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

Raw samples and output hashes — [projections](../benchmarks/projections-columns-2-24f93b4.jsonl) · [general](../benchmarks/general-columns-2-24f93b4.jsonl).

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

Raw samples and output hashes — [projections](../benchmarks/projections-columns-3-24f93b4.jsonl) · [general](../benchmarks/general-columns-3-24f93b4.jsonl).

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

## Keeping the final value of mandatory object paths

On 2027-01-02 the [field study](https://github.com/Constantine3/rjaq/issues/305)
isolated the work of retaining ancestors. On the same 300,000 records,
`.usage.total_tokens` with the old path plan took 355.37 ms on one CPU.
Reading full records with `. as $r | $r.usage.total_tokens` took 451.42 ms.
Keeping the last matching leaf reduced the path median to 251.38 ms.
The whole-record control moved by only 10.27 ms. Both development builds
still flushed each result during this experiment.

The default Rattle build of [0829fb5](https://github.com/Constantine3/rjaq/commit/0829fb5bf51d1ccc738e8e44dd1177329c7282b3)
was compared with [a9999f9](https://github.com/Constantine3/rjaq/commit/a9999f9a91368496c9bff9e2080636fbaac7e504).
The [program inventory and release review](../benchmarks/offline-logs/field-tools.json)
pin the six comparison tools and runtime libraries. The [raw samples](../benchmarks/offline-logs/fields.jsonl)
pin both rjaq revisions and SHA-256 digests, record the affinity mask,
input and output hashes, every command and individual runs.

**Method and limitations**

The [sampler](../../scripts/measure_fields.py) feeds a regular file to stdin,
drains stdout through a pipe, hashes every byte and checks the result count
against official jq. A complete match also requires exit 0 and empty stderr.
The five measured runs follow one warmup. The order reverses each round.
Medians include startup. First result ends at the first LF seen by the
consumer. RSS is the median of per-process peaks from GNU time. Throughput
divides input MiB by median elapsed seconds. `one` binds the harness, tool and
reader to CPU 0. `default` leaves all 32 CPUs available. Both rjaq builds
run a single interpreter. Host scheduling and pipe backpressure matter,
especially for short commands. Compare rows within one affinity setting.

The whole-record control and the `.usage.total_tokens // 0` default use their
original paths. The escaped case changes a key spelling. The sparse case
has one hit in every nine records. The duplicate case uses an escaped second
spelling of the same key. The last three cases skip an unrelated 8 or 64 MiB
string or emit a selected 8 MiB string. Other cases use a small integer.
The [replay](../../tests/field_paths.py) also covers non-ASCII names, invalid
UTF-8, big integers, errors before or after a hit and duplicate ancestors.
All 456 comparisons with full records and the previous build matched, as
did 138 eligible live jq comparisons. Deliberately corrupt tails `[1,]` and
`"\q"` after the duplicate key produce no value and fail at bytes 60 and 59.

**Development builds**

| CPU | Case | Input B | Output B | Wall ms | First ms | Peak KiB | MiB/s |
|---|---|---:|---:|---:|---:|---:|---:|
| one | short | 19,800,000 | 600,000 | 355.37 → 251.38 | 3.89 → 4.17 | 2,912 → 2,628 | 53.1 → 75.1 |
| one | whole | 19,800,000 | 600,000 | 451.42 → 441.15 | 4.51 → 4.31 | 2,904 → 2,884 | 41.8 → 42.8 |
| one | default | 19,800,000 | 600,000 | 421.77 → 414.06 | 4.06 → 4.33 | 2,912 → 2,884 | 44.8 → 45.6 |
| one | escaped | 21,300,000 | 600,000 | 388.88 → 283.06 | 4.34 → 3.93 | 2,912 → 2,628 | 52.2 → 71.8 |
| one | sparse | 4,333,290 | 1,399,986 | 215.96 → 136.91 | 4.24 → 4.41 | 2,912 → 2,628 | 19.1 → 30.2 |
| one | duplicate | 18,600,000 | 600,000 | 343.33 → 242.45 | 4.30 → 4.44 | 2,912 → 2,628 | 51.7 → 73.2 |
| one | skip8 | 8,388,687 | 2 | 4.04 → 3.86 | 3.81 → 3.66 | 2,912 → 2,628 | 1981.2 → 2070.2 |
| one | skip64 | 67,108,943 | 2 | 20.89 → 20.82 | 20.61 → 20.59 | 2,912 → 2,628 | 3063.1 → 3073.4 |
| one | selected | 8,388,675 | 8,388,611 | 18.40 → 18.43 | 18.36 → 18.38 | 19,552 → 19,268 | 434.8 → 434.1 |
| default | short | 19,800,000 | 600,000 | 456.89 → 376.80 | 1.85 → 1.80 | 2,912 → 2,628 | 41.3 → 50.1 |
| default | whole | 19,800,000 | 600,000 | 544.09 → 528.34 | 1.86 → 1.94 | 2,904 → 2,884 | 34.7 → 35.7 |
| default | default | 19,800,000 | 600,000 | 539.61 → 608.37 | 1.78 → 1.74 | 2,912 → 2,884 | 35.0 → 31.0 |
| default | escaped | 21,300,000 | 600,000 | 470.65 → 304.28 | 1.74 → 1.71 | 2,912 → 2,628 | 43.2 → 66.8 |
| default | sparse | 4,333,290 | 1,399,986 | 343.45 → 239.51 | 1.85 → 1.78 | 2,912 → 2,628 | 12.0 → 17.3 |
| default | duplicate | 18,600,000 | 600,000 | 532.76 → 276.38 | 1.70 → 1.61 | 2,912 → 2,628 | 33.3 → 64.2 |
| default | skip8 | 8,388,687 | 2 | 4.44 → 4.30 | 4.17 → 4.12 | 2,912 → 2,628 | 1801.0 → 1859.4 |
| default | skip64 | 67,108,943 | 2 | 21.25 → 21.45 | 20.96 → 21.11 | 2,912 → 2,628 | 3012.1 → 2983.8 |
| default | selected | 8,388,675 | 8,388,611 | 18.68 → 19.26 | 18.06 → 18.49 | 19,552 → 19,268 | 428.3 → 415.3 |

The short path improved in both settings, with a 0.28 ms first-result
regression on one CPU. The default expression under normal scheduling
slowed from 539.61 to 608.37 ms. The 64 MiB skip was also slightly slower
there, and the selected large string was slower in both settings.
One-core first results also regressed for the default, sparse, duplicate
and selected cases. Under default scheduling the whole-record, 64 MiB skip
and selected cases took longer to produce the first result. Median peak
RSS fell in all 18 pairs. Selected values still require proportional space.

**Command and SQL controls**

The first seven columns of times use the same jq commands. DuckDB uses
native SQL with declared column types, `to_json`, explicit null spelling and
a larger object size for the three long rows. The whole-record control has
the same SQL as the short path. The SQL reader can project columns itself.
No conversion step runs outside the timer. All entries below are median
wall milliseconds for exact matches. qj and sjq were faster than the
updated build on short plain rows. sjq emitted null for the escaped key
and 1 instead of 2 for the duplicate. DuckDB rejected the duplicate key
with status 1. Those outcomes remain in the warmups without a speed comparison.

| CPU | Case | Before | After | jq | jaq | gojq | qj | sjq | DuckDB SQL |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| one | short | 355.37 | 251.38 | 411.90 | 639.24 | 1259.30 | 71.96 | 39.28 | 124.90 |
| one | whole | 451.42 | 441.15 | 429.98 | 655.30 | 1270.43 | 216.58 | 67.77 | 123.98 |
| one | default | 421.77 | 414.06 | 455.84 | 645.49 | 1312.24 | 241.66 | 53.71 | 124.79 |
| one | escaped | 388.88 | 283.06 | 418.34 | 651.87 | 1334.67 | 75.18 | mismatch | 127.41 |
| one | sparse | 215.96 | 136.91 | 187.43 | 312.82 | 619.13 | 53.50 | 21.99 | 78.56 |
| one | duplicate | 343.33 | 242.45 | 332.09 | 481.61 | 1011.40 | 70.51 | mismatch | failed |
| one | skip8 | 4.04 | 3.86 | 42.15 | 14.79 | 26.72 | 6.47 | 3.17 | 92.25 |
| one | skip64 | 20.89 | 20.82 | 324.15 | 91.01 | 184.43 | 35.55 | 15.86 | 756.69 |
| one | selected | 18.40 | 18.43 | 117.33 | 27.68 | 43.53 | 18.10 | 17.98 | 108.69 |
| default | short | 456.89 | 376.80 | 407.79 | 768.70 | 1607.14 | 19.78 | 39.61 | 130.14 |
| default | whole | 544.09 | 528.34 | 425.72 | 806.24 | 1624.08 | 19.76 | 68.92 | 128.98 |
| default | default | 539.61 | 608.37 | 450.36 | 770.65 | 1645.86 | 20.53 | 55.00 | 131.62 |
| default | escaped | 470.65 | 304.28 | 413.13 | 777.48 | 1708.86 | 20.58 | mismatch | 133.67 |
| default | sparse | 343.45 | 239.51 | 188.43 | 346.67 | 816.17 | 10.33 | 23.43 | 80.03 |
| default | duplicate | 532.76 | 276.38 | 325.91 | 644.14 | 1277.87 | 19.36 | mismatch | failed |
| default | skip8 | 4.44 | 4.30 | 42.46 | 14.69 | 29.46 | 6.91 | 3.69 | 94.97 |
| default | skip64 | 21.25 | 21.45 | 324.66 | 91.16 | 200.69 | 36.23 | 16.19 | 744.87 |
| default | selected | 18.68 | 19.26 | 114.06 | 28.38 | 44.95 | 18.30 | 17.85 | 107.87 |

**Reproduce**

Build both revisions with `bazel build //:rjaq`, check each executable
against `bazel-bin/rjaq.verdict` and save the binaries as `before` and
`after`. Provide a private JSON path map with a `program` path per tool
and a path for each key in its `files` object. Put the qj libraries next
to its loader. The sampler checks all digests and qj loader bindings.
Use the repository's pinned jq for the replay.

```sh
python3 tests/field_paths.py ./after --before ./before --jq "$JQ"
python3 scripts/measure_fields.py --paths "$PATHS" \
  --inventory docs/benchmarks/offline-logs/field-tools.json \
  --before ./before 0829fb5bf51d1ccc738e8e44dd1177329c7282b3 \
  --after ./after a9999f9a91368496c9bff9e2080636fbaac7e504 > fields.jsonl
```
