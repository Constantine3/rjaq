# Nested counters and folds

[Benchmark history](../ai-benchmarks.md)

## Summing nested counters

With `-n`, `reduce inputs as $r (0; . + ($r.usage.total_tokens // 0))`
now releases each row after the update. For [#438](https://github.com/Constantine3/rjaq/issues/438),
increasing the row count eightfold took median peak RSS from 18.383 to
111.973 MiB on the parent. The development build used 4.832 and
4.836 MiB. At 65,536 rows the time changes were −19.17% and −14.10%.

The [fold](../../src/eval/fold.rt) extends the [single-key rule](../ai-benchmarks.md#summing-optional-counters)
to a nonempty chain of mandatory string keys on the bound row. Each lookup
yields one value or an error. With a numeric literal seed and numeric literal
fallback, no other branch can revisit a consumed row. The evaluator still
runs the original lookup, default and addition. The [native tests](../../src/eval/fold/tests.rt)
check that optional steps, indexes, computed keys and generators keep
their cursor. The [CLI tests](../../tests/flags.py) cover zero and nonzero
defaults, replay and both diagnostic formats. A bad addition on the first
row wins over a later parse error. A handler can still read the next row.

### Nested counter measurements

Each JSONL row has `total_tokens` set to 1 at the root and inside `usage`,
and a `body` string with 1,024 ASCII bytes. Each `-nc` query printed the row
count and LF, exited 0 and left stderr empty. The single-key control reads
`$r.total_tokens // 0`. The conditional uses `if $r.usage.total_tokens then $r.usage.total_tokens else 0 end`.
The [Linux check](../../tests/nested_input.py) requires each peak to stay below
8 MiB and growth for each filter to stay within 2 MiB under a 320 MiB
address-space limit.

On 2026-12-27 the [first run](../benchmarks/nested-input-438-c7b2526-d55f4cf.jsonl)
and [repeat](../benchmarks/nested-input-617-c7b2526-d55f4cf.jsonl) used CPU 43 on a shared
AMD EPYC 7K83 Linux x86-64 host. Each case and build ran once to warm up,
then 11 times in shuffled rounds per seed. Both builds matched their Rattle
verdicts. The [build record](../benchmarks/nested-input-builds-c7b2526-d55f4cf.json)
identifies [the parent](https://github.com/Constantine3/rjaq/commit/c7b2526084bea87decdcc7ec4f4bc6bb8acf5d9d)
and [the candidate](https://github.com/Constantine3/rjaq/commit/130ed397c3b13df0e8a7d355d1ac09e25e1f7d68),
their source trees, executable digests and host details. Cells give **median
wall ms / median peak RSS in MiB**. Time changes use unrounded medians.

| Rows | Term | Parent (438) | Candidate (438) | Time | Parent (617) | Candidate (617) | Time |
|---:|---|---:|---:|---:|---:|---:|---:|
| 8,192 | Nested `// 0` | 22.347 / 18.383 | 18.695 / 4.832 | −16.34% | 19.041 / 18.324 | 16.244 / 4.836 | −14.69% |
| 8,192 | Single key `// 0` | 19.168 / 4.836 | 22.881 / 4.832 | +19.37% | 15.510 / 4.895 | 15.295 / 4.832 | −1.38% |
| 8,192 | Nested `if` | 17.762 / 4.895 | 22.020 / 4.898 | +23.97% | 16.703 / 4.836 | 16.579 / 4.895 | −0.74% |
| 65,536 | Nested `// 0` | 184.158 / 111.973 | 148.853 / 4.836 | −19.17% | 131.513 / 111.914 | 112.967 / 4.840 | −14.10% |
| 65,536 | Single key `// 0` | 131.691 / 4.836 | 140.706 / 4.887 | +6.85% | 107.189 / 4.836 | 105.583 / 4.891 | −1.50% |
| 65,536 | Nested `if` | 144.667 / 4.895 | 164.178 / 4.898 | +13.49% | 118.747 / 4.891 | 116.272 / 4.895 | −2.08% |

### Existing controls and nonzero defaults

After [#434](https://github.com/Constantine3/rjaq/pull/434) landed, all
11 existing suites remained available. The six `input-fold` and eight
`slurp-add` commands, input bytes and expected outputs matched the merged
parent. A separate `nested-input` suite adds six cases. The [alternating check](../benchmarks/nested-input-alternating-c7b2526-d55f4cf.jsonl)
ran one warm-up pair and 12 measured pairs per case on CPU 43. It reversed
launch order after every pair. A [second check](../benchmarks/nested-input-cpu-c7b2526-d55f4cf.jsonl)
used the same order on CPU 39 with 16 measured pairs. It also recorded
user and system CPU time for the command and GNU time using the change
in Python's `resource.getrusage(resource.RUSAGE_CHILDREN)` at each launch.

| Rows | Term | Wall (43) | Wall (39) | Parent CPU ms (39) | Candidate CPU ms (39) | CPU time (39) |
|---:|---|---:|---:|---:|---:|---:|
| 8,192 | Nested `// 0` | −19.42% | −15.23% | 18.861 | 15.951 | −15.43% |
| 8,192 | Single key `// 0` | −2.97% | −1.66% | 15.567 | 15.310 | −1.65% |
| 8,192 | Nested `if` | +12.01% | −1.49% | 16.752 | 16.494 | −1.54% |
| 65,536 | Nested `// 0` | −11.90% | −13.66% | 131.964 | 113.870 | −13.71% |
| 65,536 | Single key `// 0` | +8.28% | −5.40% | 113.781 | 109.999 | −3.32% |
| 65,536 | Nested `if` | −2.16% | −1.07% | 129.010 | 127.630 | −1.07% |
| 8,192 | Mixed `// 7` | −18.12% | −17.87% | 17.850 | 14.663 | −17.85% |
| 65,536 | Mixed `// 7` | −0.77% | −13.94% | 118.099 | 101.595 | −13.97% |

The next table gives changes in wall time for both shuffled runs and
both alternating checks. The last column gives the change in CPU time.

| Suite | Case | Parent (438) | Candidate (438) | Time (438) | Time (617) | Wall (43) | Wall (39) | CPU time (39) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| input-fold | 8,192 field | 13.637 / 4.898 | 14.381 / 4.891 | +5.46% | −0.47% | −1.13% | −0.48% | −0.21% |
| input-fold | 8,192 default | 14.562 / 4.898 | 14.917 / 4.898 | +2.44% | −1.31% | +22.36% | −1.91% | −1.12% |
| input-fold | 8,192 conditional | 15.778 / 4.895 | 15.204 / 4.891 | −3.63% | −0.41% | −1.32% | −1.48% | −1.53% |
| input-fold | 65,536 field | 90.900 / 4.895 | 90.592 / 4.832 | −0.34% | −0.84% | −3.02% | −6.24% | −6.28% |
| input-fold | 65,536 default | 93.878 / 4.836 | 99.496 / 4.836 | +5.98% | −1.07% | −10.76% | −0.58% | −0.85% |
| input-fold | 65,536 conditional | 100.280 / 4.898 | 108.970 / 4.895 | +8.67% | +1.35% | −3.74% | +0.88% | +0.72% |
| slurp-add | 8,192 plain | 16.942 / 2.645 | 18.281 / 2.703 | +7.90% | +2.85% | +1.21% | −1.99% | −1.02% |
| slurp-add | 8,192 default | 13.134 / 2.645 | 16.761 / 2.645 | +27.61% | −0.72% | +5.79% | −9.66% | −15.79% |
| slurp-add | 8,192 field | 11.850 / 2.703 | 13.971 / 2.645 | +17.90% | −1.16% | +0.92% | +8.16% | +8.45% |
| slurp-add | 8,192 reduce | 13.319 / 2.641 | 18.203 / 2.582 | +36.67% | +0.14% | −0.08% | −0.20% | −0.56% |
| slurp-add | 65,536 plain | 96.087 / 2.641 | 122.007 / 2.645 | +26.98% | +0.18% | −16.56% | −1.56% | −1.51% |
| slurp-add | 65,536 default | 111.655 / 2.582 | 112.165 / 2.582 | +0.46% | −1.54% | −6.86% | −18.98% | −18.63% |
| slurp-add | 65,536 field | 116.909 / 2.645 | 79.767 / 2.703 | −31.77% | −0.09% | +0.32% | +17.65% | +19.83% |
| slurp-add | 65,536 reduce | 91.545 / 2.645 | 103.662 / 2.582 | +13.24% | −0.33% | +5.97% | −13.57% | −13.54% |
| general | copy | 290.389 / 2.445 | 290.868 / 2.449 | +0.17% | −4.79% | −3.97% | −1.88% | −2.36% |
| general | dynamic | 340.222 / 2.535 | 338.613 / 2.535 | −0.47% | +7.13% | +0.80% | −1.13% | −1.07% |
| general | update | 406.562 / 2.531 | 406.757 / 2.590 | +0.05% | −5.01% | −1.37% | −0.50% | −0.25% |
| general | sort | 158.656 / 84.941 | 162.031 / 84.996 | +2.13% | +3.86% | +0.86% | −4.34% | −4.21% |
| general | input | 162.422 / 2.719 | 162.806 / 2.660 | +0.24% | −5.75% | +6.06% | −0.70% | −0.73% |
| general | int | 21.101 / 2.699 | 21.327 / 2.695 | +1.08% | +45.06% | −4.40% | +2.89% | +2.98% |

Raw samples include the [single-field run](../benchmarks/nested-input-single-438-c7b2526-d55f4cf.jsonl)
and [repeat](../benchmarks/nested-input-single-617-c7b2526-d55f4cf.jsonl), the
[slurp run](../benchmarks/nested-input-slurp-438-c7b2526-d55f4cf.jsonl) and
[repeat](../benchmarks/nested-input-slurp-617-c7b2526-d55f4cf.jsonl), and the
[general run](../benchmarks/nested-input-general-438-c7b2526-d55f4cf.jsonl) and
[repeat](../benchmarks/nested-input-general-617-c7b2526-d55f4cf.jsonl).
The shared host also ran other jobs, including the scale checks during the
shuffled runs. In the first run the large single-key and conditional
controls took 6.85% and 13.49% longer. In the repeat they took 1.50% and
2.08% less time. The smaller conditional slowed by 12.01% in the first
alternating check. Sorting took longer in both shuffled runs. The integer
sum took 45.06% longer in the repeat and 4.40% less time in the first
alternating check. The large slurped field sum used 19.83% more CPU time
on CPU 39. Its wall time varied from −31.77% to +17.65% across the four
runs. This variability limits conclusions about control timings.
The largest increase in median peak RSS across both shuffled runs was
0.0625 MiB.

On a mixed 65,536-row input with seed 3 and `// 7`, the alternating check
measured 151.968 / 104.070 before and 150.803 / 4.836 after (−0.77%).
Five rows per eight used the fallback, one held zero, and two held 1 and 2.
Both builds returned `311299`.

### Reproduce the nested sums

Build `//:rjaq` at `c7b2526` and `130ed39`. Compare each executable
with `bazel-bin/rjaq.verdict` and save them as `before` and `candidate` on
`PATH`. In the updated checkout on Linux with GNU time, choose an available CPU.

```sh
set -eu
python3 tests/nested_input.py candidate
for seed in 438 617
do
  for suite in nested-input input-fold slurp-add general
  do
    set -- --suite "$suite" --rjaq candidate --before before --repeat 11 --seed "$seed"
    taskset -c 43 python3 scripts/bench-queries.py "$@" > "$suite-$seed.jsonl"
    python3 scripts/bench-queries.py "$@" --check-report "$suite-$seed.jsonl"
  done
done
```

### Published tools on nested counters

The 2026-12-27 [survey](../benchmarks/nested-input-survey-c7b2526-d55f4cf.json)
records release artifacts, commands, expected bytes, results and exclusions.
We verified published rjaq against its formula. Across 19 tools and three
queries, each command ran 11 checks. For errors we required nonzero status,
empty stdout and a diagnostic. With a bad addition followed by malformed
input, the status and diagnostic had to match the bad addition alone.
For example, sjq printed a total before reporting a truncated row.
Only five tools passed all checks. All used the identical `-nc` filters.
The [separate published runs](../benchmarks/nested-input-peers-c7b2526-d55f4cf.jsonl)
used the same files and units with one warm-up and five measured rounds.

| Published tool | Rows | Nested `// 0` | Single key `// 0` | Nested `if` |
|---|---:|---:|---:|---:|
| rjaq stable | 8,192 | 19.263 / 18.297 | 15.015 / 4.820 | 16.893 / 4.887 |
| rjaq stable | 65,536 | 126.383 / 111.883 | 103.381 / 4.828 | 115.011 / 4.828 |
| jq | 8,192 | 85.245 / 2.703 | 83.117 / 2.715 | 84.472 / 2.695 |
| jq | 65,536 | 657.717 / 2.699 | 642.129 / 2.699 | 665.247 / 2.703 |
| jaq | 8,192 | 52.767 / 12.371 | 50.747 / 12.359 | 59.189 / 12.348 |
| jaq | 65,536 | 392.265 / 12.406 | 379.270 / 12.398 | 436.585 / 12.391 |
| gojq | 8,192 | 53.586 / 11.152 | 53.153 / 11.047 | 53.815 / 11.102 |
| gojq | 65,536 | 389.662 / 11.457 | 401.671 / 11.328 | 393.885 / 11.281 |
| qj | 8,192 | 14.454 / 17.039 | 14.489 / 17.047 | 14.242 / 17.070 |
| qj | 65,536 | 91.689 / 17.082 | 89.801 / 17.051 | 85.498 / 17.004 |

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
The [Linux scale test](../../tests/stream_scale.py) checks memory at both
sizes under a 320 MiB address-space limit.

### When a fold can release each row

A [fold](../../src/eval/fold.rt) can have several active accumulators. A
later branch can revisit the same input, so the shared cursor keeps
earlier rows. The new rule selects the existing one-pass loop for
`-n`, the built-in `inputs`, one row variable, a numeric literal seed
and addition of a single mandatory field with a numeric literal default.
The lookup and addition yield one result or an error. The evaluator
still runs the original expression and keeps the current row in memory.

The Rattle contracts check the eligibility decision given those facts.
[Native tests](../../src/eval/fold/tests.rt) check the actual cursor choice,
including a redefined `inputs`, optional keys, multiple seeds and a fallback
that reads input. The [CLI tests](../../tests/flags.py) exercise branch replay,
early cancellation and error order. After a counter of 2, a string counter
causes an addition error even if the next record is truncated. Truncation
immediately after the valid counter produces an input error. Both cases
exit with status 5 and empty stdout in plain and JSON diagnostic modes.

### Input fold measurements and controls

Both programs report `rjaq 0.14.0` and matched their verdicts from
[Rattle `3237c14`](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56).
The [fold samples](../benchmarks/input-fold-b1e407b.jsonl) and
[general controls](../benchmarks/general-input-fold-b1e407b.jsonl) include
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

## Streaming slurped add with a default

For [#414](https://github.com/Constantine3/rjaq/issues/414), adding the last
`// 0` to a token total made `-s` retain an entire JSONL file. On 2026-12-27,
the candidate kept median peak RSS at **2.672 MiB** on 65,536 records in
both runs, down from about 114 MiB. The two runs took 30.57% and 24.82%
less time. Every timed total printed the decimal row count and a newline,
exited 0 and left stderr empty.

The [development build record](../benchmarks/slurp-add-builds-2e3571a-1cf0ebc.json)
pins the two revisions, executable digests, Rattle toolchain, host and
`--explain` results. Both executables matched their Rattle verdicts.
The record pairs each locally measured candidate with a public commit
that has the same Git tree.
The [generator](../../scripts/bench-queries.py) writes the same bytes as the
issue, including a 1 KiB unused `body` per row. Each filter runs with `-cs`.

- **plain** uses `map(.usage.total_tokens // 0) | add`.
- **default** appends ` // 0` to plain.
- **field** uses `map(.n) | add // 0`.
- **reduce** uses `reduce .[] as $r (0; . + ($r.usage.total_tokens // 0))`
  as a numeric control.

Only default and field changed from `records` to streaming `aggregate`.
The mapper must read a fixed, non-optional string-key path. The inner zero
is optional. The last zero applies only if `add` succeeds with `null` or
`false`, including on empty input. The accumulator still starts at `null`. Strings,
arrays and objects can grow with the result. The numeric reduction has
different semantics for those values.

[Native tests](../../src/planner/tests/reference.rt) compare exact output,
diagnostics and exit status with whole-record evaluation. A later map error
wins over a failed addition and invalid JSON wins over both. The
[CLI regression](../../tests/agent_cli.py) checks the complete `usage`
diagnostic for `--max-group-bytes` before reading input. Recognizing this
as an ordinary fold before limit checks would change the category to `io`.

### Development builds and controls

Cells give median elapsed ms / median peak MiB. Time changes use unrounded
medians within each run. The two shuffled runs used seeds 414 and 617.
The raw [first run](../benchmarks/slurp-add-414-2e3571a-1cf0ebc.jsonl) and
[repeat](../benchmarks/slurp-add-617-2e3571a-1cf0ebc.jsonl) include every measured
sample, argument vector, input and output digest, and round position.

| Rows · filter | rjaq before (seed 414) | rjaq candidate (seed 414) | Time | rjaq before (seed 617) | rjaq candidate (seed 617) | Time |
|---|---:|---:|---:|---:|---:|---:|
| 8,192 · plain | 12.357 / 2.676 | 12.422 / 2.676 | +0.53% | 11.959 / 2.676 | 11.805 / 2.672 | -1.28% |
| 8,192 · default | 25.664 / 18.422 | 12.324 / 2.676 | -51.98% | 16.903 / 18.422 | 12.559 / 2.613 | -25.70% |
| 8,192 · field | 21.744 / 18.418 | 14.814 / 2.613 | -31.87% | 15.834 / 18.426 | 10.841 / 2.676 | -31.53% |
| 8,192 · reduce | 14.490 / 2.551 | 13.752 / 2.609 | -5.09% | 12.729 / 2.613 | 11.918 / 2.609 | -6.37% |
| 65,536 · plain | 99.277 / 2.672 | 90.168 / 2.672 | -9.18% | 79.673 / 2.672 | 83.613 / 2.676 | +4.95% |
| 65,536 · default | 139.735 / 113.766 | 97.021 / 2.672 | -30.57% | 115.273 / 113.703 | 86.668 / 2.672 | -24.82% |
| 65,536 · field | 145.180 / 113.789 | 92.079 / 2.672 | -36.58% | 101.618 / 113.789 | 82.896 / 2.676 | -18.42% |
| 65,536 · reduce | 89.281 / 2.609 | 83.373 / 2.613 | -6.62% | 88.019 / 2.613 | 79.593 / 2.613 | -9.57% |

The same runner checked six [general controls](../benchmarks/slurp-add-general-414-2e3571a-1cf0ebc.jsonl)
and [repeated them](../benchmarks/slurp-add-general-617-2e3571a-1cf0ebc.jsonl).

| Control | rjaq before (seed 414) | rjaq candidate (seed 414) | Time | rjaq before (seed 617) | rjaq candidate (seed 617) | Time |
|---|---:|---:|---:|---:|---:|---:|
| copy | 287.625 / 2.484 | 287.282 / 2.484 | -0.12% | 301.210 / 2.418 | 287.699 / 2.543 | -4.49% |
| dynamic | 333.870 / 2.566 | 342.448 / 2.508 | +2.57% | 334.090 / 2.566 | 337.099 / 2.566 | +0.90% |
| update | 408.245 / 2.559 | 401.935 / 2.559 | -1.55% | 399.030 / 2.559 | 410.235 / 2.559 | +2.81% |
| sort | 146.423 / 84.969 | 154.999 / 84.969 | +5.86% | 152.089 / 84.969 | 158.123 / 84.906 | +3.97% |
| input | 158.604 / 2.691 | 161.372 / 2.691 | +1.75% | 160.047 / 2.746 | 162.453 / 2.691 | +1.50% |
| int | 21.181 / 2.672 | 21.420 / 2.672 | +1.13% | 21.664 / 2.676 | 21.481 / 2.672 | -0.84% |

Sorting took 5.86% and 3.97% longer. Dynamic access and input reduction
also slowed in both runs. Plain took 4.95% longer on the larger file in the
repeat. The largest RSS increase was 0.125 MiB for copy. A separate
[alternating-order check](../benchmarks/slurp-add-controls-2e3571a-1cf0ebc.jsonl)
measured sort at 215.354 / 84.969 before and 196.801 / 84.910 after
(−8.62%), and input at 178.667 / 2.688 and 182.445 / 2.691 (+2.11%).
Both controls used `records` on both builds. Run-to-run variation on this
shared host limits conclusions about their speed.

An [earlier development build](../benchmarks/slurp-add-preliminary-2e3571a-51a9fc9.jsonl)
stored a flag on every aggregate plan. Its alternating check showed
+10.61% for sort and +4.47% for input. The candidate keeps the default
specific to `add`. The build record identifies this intermediate revision
separately. Its samples are excluded from the tables.

### Published tools on the same JSONL task

The 2026-12-27 [survey](../benchmarks/slurp-add-survey-2e3571a-1cf0ebc.json) records
release URLs, source revisions, binary hashes, probe bytes and expected
answers. We checked the published rjaq asset against the formula. The
[per-command results](../benchmarks/slurp-add-peers-2e3571a-1cf0ebc.jsonl) contain
arguments, status, stdout, diagnostic references and raw timings. These
published builds ran separately from the development pair.

We tested empty input, signed counters, missing fields, `false`, `null`,
zero, mixed types and a malformed last row. The three `add` filters also
had to concatenate strings and arrays and merge objects. Valid input
required exact bytes, status 0 and empty stderr. Errors required positive
status, no stdout and a diagnostic. Error wording can differ across tools.
Of 44 command/filter pairs and 442 probes, 20 pairs qualified for timing
at both sizes. All used the identical `-cs` argument and filter.

| Published tool | Rows | Plain | Default | Field | Reduce |
|---|---:|---:|---:|---:|---:|
| [rjaq stable](https://github.com/Constantine3/rjaq) | 8,192 | 11.162 / 2.699 | 17.134 / 18.457 | 15.066 / 18.383 | 11.918 / 2.637 |
| [rjaq stable](https://github.com/Constantine3/rjaq) | 65,536 | 77.545 / 2.641 | 112.182 / 113.672 | 95.236 / 113.746 | 75.831 / 2.637 |
| [jq](https://github.com/jqlang/jq) | 8,192 | 99.884 / 19.223 | 101.281 / 19.242 | 96.905 / 19.242 | 97.839 / 18.852 |
| [jq](https://github.com/jqlang/jq) | 65,536 | 841.236 / 139.559 | 874.716 / 139.559 | 784.793 / 139.559 | 801.649 / 136.961 |
| [jaq](https://github.com/01mf02/jaq) | 8,192 | 59.099 / 28.227 | 56.631 / 28.277 | 55.080 / 26.203 | 56.527 / 28.180 |
| [jaq](https://github.com/01mf02/jaq) | 65,536 | 443.003 / 132.195 | 424.896 / 132.199 | 412.331 / 134.238 | 428.171 / 130.199 |
| [gojq](https://github.com/itchyny/gojq) | 8,192 | 60.973 / 23.309 | 59.855 / 23.379 | 61.010 / 23.355 | 60.564 / 22.891 |
| [gojq](https://github.com/itchyny/gojq) | 65,536 | 455.988 / 138.090 | 470.531 / 139.551 | 444.199 / 139.152 | 480.521 / 132.262 |
| [qj](https://github.com/6/qj) | 8,192 | 16.739 / 28.684 | 16.679 / 28.586 | 14.038 / 28.641 | 15.581 / 28.664 |
| [qj](https://github.com/6/qj) | 65,536 | 103.812 / 114.340 | 100.910 / 115.020 | 77.098 / 115.102 | 98.267 / 112.871 |

All five published readers above passed the probes. Keep the shared filter
syntax and exact output. The published rjaq build still retains the input
for default and field. These other identical invocations failed checks.

- [sjq](https://github.com/simdjson/sjq) and [zq](https://github.com/Enriquefft/zq)
  emitted a partial total on malformed input. zq also returned zero for a
  failed mixed addition with the final default and for a reduction expecting 3.
  Keep validating skipped input and propagate errors before defaulting.
- [qq](https://github.com/JFryy/qq) sent failures to stdout. Keep diagnostics
  on stderr. [jj](https://github.com/tidwall/jj) rejected `-c`. Its key-path
  interface needs external aggregation for this task.

Native commands used their own syntax. None qualified for timing.

- [yq](https://mikefarah.gitbook.io/yq/operators/reduce) used `eval-all`
  and `ireduce` on all four filters. It combined a number and a string
  into `"1x"`. Keep the mixed-type error.
- The remaining native checks covered only the numeric reduction. They
  have no direct equivalent of the full polymorphic `add` in this survey.
  [fx](https://fx.wtf/input-formats) returned `1x` for mixed values.
  [Miller](https://miller.readthedocs.io/en/latest/reference-dsl-introduction/)
  printed `(error)` with status 0 and emitted a partial total on malformed
  input. Both behaviors could pass an incorrect value to the next process.
- [DuckDB](https://duckdb.org/docs/stable/data/json/loading_json) accepted
  the trailing comma and printed 2. Keep strict JSON validation.
  [qsv](https://github.com/dathere/qsv/blob/master/src/cmd/sqlp.rs) failed
  on a pipe. With regular file stdin, the JSONL command printed a named
  object instead of the scalar and rejected empty input. Preserve unframed
  scalar output on both pipes and files.

### Reproduce the slurped add measurements

Build each recorded development revision with `RJAQ_PREBUILT=1 ./scripts/setup.sh`
and run `cmp bazel-bin/rjaq bazel-bin/rjaq.verdict`. Copy the binaries into
`out/issue-414` in the candidate checkout, naming them `before` and
`candidate`. The measurements used Linux x86-64, one process at a time
on logical CPU 31 of an AMD EPYC 7K83, Python and GNU time. Choose an
available CPU. Timings include process launch. Peak RSS uses GNU time's
`%M` in KiB divided by 1024. There was no group spill.

```sh
set -eu
export PATH="$PWD/out/issue-414:$PATH" LC_ALL=C.UTF-8 TZ=UTC
for seed in 414 617
do
  for suite in slurp-add general
  do
    set -- --suite "$suite" --rjaq candidate --before before --repeat 11 --seed "$seed"
    report="out/issue-414/$suite-$seed.jsonl"
    taskset -c 31 python3 scripts/bench-queries.py "$@" > "$report"
    python3 scripts/bench-queries.py "$@" --check-report "$report"
  done
done
```

Each suite shuffles one warm-up round and eleven measured rounds with
regular files for stdin and stdout. The separate control check calls
`measure` from the same script on `general`, first sort then input.
For each case, call the builds A (before) and B (candidate). Warm up in
ABBA order, then repeat BAAB followed by ABBA six times, giving 24
measured samples per build. The preliminary file concatenates the two
seeds and suites, then these four control rows.

For peers, use the survey's release assets and loader settings. Feed
each listed input to the corresponding `argv` and check the contract above.
For each eligible pair use both `slurp_add` files as stdin and capture
stdout and stderr through pipes. The survey lists the initial task order.
Use one Python `random.Random(414)` to shuffle a fresh copy of the jobs
before each round. Run one warm-up and five measured rounds, checking
the same exact result every time. The `order` array includes the warm-up
at index zero. Survey tools are separate from required CI.

## Updating counters in a fold

On 2027-01-02 we compared the verified development builds `1c018ae` and
`400469a` on one Linux CPU. These are local measurements of object
updates, separate from the stable release comparison. Each query
reduced JSONL from stdin into a single object. A counter reference
held by a previous result still requires a copy. Without a reference
the new update can reuse the object.

The table gives medians of five measured runs per build after one
warm-up each. Each pair lists the earlier and later value in order.
Wall time includes process startup and draining stdout. First result
means the first complete line read from a pipe. With one final object,
that measures almost the whole query. Peak RSS comes from GNU time.

| Rows and update | Wall (ms) | First result (ms) | Peak RSS (KiB) |
| --- | ---: | ---: | ---: |
| 8,192 distinct keys, `+= 1` | 677.79 → 10.76 | 677.48 → 10.55 | 9,248 → 4,668 |
| 8,192 distinct keys, nested `.n += 1` | 733.21 → 13.51 | 732.89 → 13.31 | 10,440 → 8,536 |
| 100,000 rows, 64 keys, increment with `\|=` | 206.78 → 95.04 | 206.37 → 94.72 | 2,868 → 2,620 |
| 100,000 rows, 64 keys, assign the last ID | 61.69 → 91.46 | 61.40 → 91.23 | 2,612 → 2,620 |

The last-ID control regressed by 48% in elapsed time and used 8 KiB
more peak RSS. Direct assignment already reused the object. It now
builds a path and reads the previous value even when overwriting it.
Object size still grows with key cardinality.

The [raw samples](../benchmarks/counter-updates.jsonl) include trial zero,
the full revisions, binary and input digests, commands and output
digests. The harness alternates run order and checks every successful
output by length, line count and digest against pinned jq. It
rejects any diagnostics or a nonzero status. Only the two rjaq
builds are timed for comparison. To reproduce, run `bazel build //:rjaq`
at each revision, copy each binary outside the checkout, then run

```sh
python3 scripts/measure_logs.py counters --jq "$JQ" \
  --before "$BEFORE" 1c018ae5b5a9ad63043019ae440aac22903ba889 \
  --after "$AFTER" 400469a6e068141ee72136f06529a2f6c3dc386a
```

## Keeping direct overwrites in a fold

We restored the single-key assignment route, skipping the old value
lookup on an overwrite. On 2027-01-02 we used the same counter fixture,
single CPU, five measured trials, warm-ups and jq checks described
above. Each pair shows the median before and after the change.

| Comparison and case | Wall (ms) | First result (ms) | Peak RSS (KiB) |
| --- | ---: | ---: | ---: |
| Intermediate to final, unique | 10.27 → 8.98 | 10.10 → 8.81 | 4,668 → 4,668 |
| Intermediate to final, nested | 12.56 → 12.68 | 12.39 → 12.52 | 8,536 → 8,544 |
| Intermediate to final, repeat | 94.90 → 81.83 | 94.51 → 81.57 | 2,620 → 2,620 |
| Intermediate to final, assign | 91.49 → 59.07 | 90.82 → 58.74 | 2,620 → 2,620 |
| Original to final, unique | 677.46 → 9.47 | 677.09 → 9.27 | 9,248 → 4,668 |
| Original to final, nested | 728.71 → 13.15 | 728.38 → 12.97 | 10,440 → 8,536 |
| Original to final, repeat | 209.94 → 82.59 | 208.67 → 82.21 | 2,868 → 2,620 |
| Original to final, assign | 61.83 → 59.68 | 61.55 → 59.33 | 2,612 → 2,620 |

In the [intermediate comparison](../benchmarks/direct-overwrite.jsonl)
the nested case was 0.12 ms slower and used 8 KiB more peak RSS.
In the [full comparison](../benchmarks/fold-counters.jsonl) direct assignment
still used 8 KiB more peak RSS. Treat small differences as observations
on this host. Neither run measures memory for a fixed grouping budget.

Repeat the previous command with `--after` set to the verified binary
at `ef4b7110e17c3099e1d38ccf6519f62215060a43` and that full revision.
Use `400469a` and `1c018ae` respectively for the two earlier builds,
with the full revisions above.

## Appending after an empty branch

On 2027-01-02 we ran `reduce range(100000) as $x ([]; empty, . + [$x])`
and the same query without `empty,` on one JSON null. This isolates
the cost of repeatedly copying the growing array. The final array is
still held in memory. Both development builds produced the same compact
output as jq. Medians exclude the warm-up for each build and use five
alternating trials on one CPU. First result includes the entire array and
its final newline. See the [raw samples](../benchmarks/append-after-empty.jsonl).

| Case | Wall (ms) | First result (ms) | Peak RSS (KiB) |
| --- | ---: | ---: | ---: |
| Plain append | 10.61 → 10.47 | 10.42 → 10.35 | 6,488 → 6,488 |
| After empty | 17,568.04 → 10.84 | 17,567.68 → 10.62 | 48,216 → 6,488 |

The plain timings were close. Small differences may reflect run-to-run
variation. Reproduce with the verified binaries for the two revisions.

```sh
python3 scripts/measure_logs.py append --jq "$JQ" \
  --before "$BEFORE" ec33319baffd5700408c662dd46b7f1ce2dccd00 \
  --after "$AFTER" e6439de8f9da1445bf6f62df0410761fe1577993
```
