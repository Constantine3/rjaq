# Grouping, spill and limits

[Benchmark history](../ai-benchmarks.md)

## Nested groups and output

Six budget queries use 400,000 shuffled snapshots from the grouping test.
For each rjaq invocation the harness adds `--max-group-bytes 1048576`.
All four tools receive the same filters, input and compact output request.
The first query counts distinct calls per sequence. The second emits the
latest value for each of 200,000 IDs. The third emits one array of token
counts per sequence. The fourth sums the projected objects' token
counts. The fifth groups the latest counts again to produce a histogram.
The sixth joins 2,048 text deltas of 8 KiB each for one model response,
using a separate JSONL file. The seventh adds two distinct counts
alongside each nested array.
Every output byte is compared with an independent Python result. The
harness also checks a 16 MiB median peak RSS ceiling for the current
rjaq binary on these fixtures.

```sh
taskset -c 22 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.14.0 \
  --before /path/to/rjaq-0.13.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --budget-suite --budget-stats > budgets.jsonl
taskset -c 18 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.14.0 \
  --before /path/to/rjaq-0.13.0 --jq '' --jaq '' \
  --repeat 5 --budget-suite --budget-stats > control-budgets.jsonl
```

The second command repeats the same workloads with just the two rjaq
binaries. For nested distinct counts the four-program run took 364.68 ms
on 0.13.0 and 392.83 ms on 0.14.0. The two-program run took 360.03 ms
and 354.46 ms respectively. The direction changed between runs, so these
measurements do not establish a consistent speed difference.

```jq
group_by(.seq) | map(unique_by(.call_id) | length)
group_by(.call_id) | map({id:.[0].call_id,tokens:(max_by(.seq)|.tokens)})
group_by(.seq) | map(group_by(.call_id) | map(.[0].tokens))
group_by(.call_id) | map({id:.[0].call_id,tokens:(max_by(.seq)|.tokens)}) | map(.tokens) | add
group_by(.call_id) | map(max_by(.seq)|.tokens) | group_by(.) | map(length)
group_by(.run) | map(map(.delta) | add)
group_by(.seq) | map({calls:(unique_by(.call_id)|length),sizes:(unique_by(.tokens)|length),tokens:(group_by(.call_id)|map(.[0].tokens))})
```

The harness collects `--group-stats` separately for both versions with
`--budget-stats`. It verifies identical stdout and checks the budget. The
table below covers 0.14.0. All sizes are in bytes. Spill traffic includes
intermediate writes and temporary output. Passes count the deepest chain
of merges. Independent peaks can occur at different times.

| Query | Shared peak | Spilled | Passes | Merge peak | Accumulator peak | Pipeline peak | Output peak | Stdout |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| nested distinct | 1,048,575 | 18,206,683 | 2 | 131,088 | 0 | 0 | 32,768 | 16 |
| output objects | 1,048,576 | 23,680,167 | 2 | 73,760 | 0 | 0 | 991,232 | 5,072,892 |
| nested arrays | 1,048,570 | 30,066,137 | 2 | 131,104 | 0 | 0 | 786,432 | 984,006 |
| pipeline fold | 1,048,546 | 18,607,275 | 2 | 73,760 | 0 | 0 | 0 | 9 |
| regroup | 1,048,546 | 18,607,275 | 2 | 73,760 | 0 | 40,192 | 640 | 502 |
| response chunks | 1,045,327 | 46,351,755 | 2 | 73,744 | 524,288 | 0 | 32,768 | 16,777,221 |
| shared budget | 1,048,574 | 40,358,484 | 2 | 131,104 | 0 | 0 | 524,288 | 984,080 |

The response query joins 16 MiB of text under a 1 MiB shared allowance.
The completed string prefixes move to staged output as the accumulator
grows. Peak RSS and execution time include formatting all output bytes.
The [response scale check](../../tests/group_response.py)
also verifies a 384 MiB response byte for byte under a 320 MiB virtual
address space limit. Allow several GiB of disk space in `TMPDIR`.

```sh
python3 tests/group_response.py rjaq
```

The integer accumulators use fixed storage, so their variable-size
peak is zero. Scalar output can bypass staging. A spilled array uses an
output copy buffer even when the final result is short. The
[CLI tests](../../tests/spill.py) cover growing string and array sums,
indivisible objects, tight budgets, failed writes, wide keys and late
errors. They also verify exact spill traffic and merge depth on small runs.

## Disk spill

The [scale check](../../tests/group_scale.py) interleaves two snapshots per
call using two deterministic permutations. The newest snapshot arrives
first. Both queries set `--max-groups` to the exact distinct count.
The input order differs from the randomly shuffled fixtures above.
Each cell gives **ms / peak RSS in MiB** for three measured runs after one
warmup on CPU 16. The budgeted runs use `--max-group-bytes 4194304`.

```sh
for bin in /path/to/rjaq-0.13.0 /path/to/rjaq-0.14.0; do
  taskset -c 16 python3 tests/group_scale.py "$bin" --groups 200000 1000000 --repeat 3
  taskset -c 16 python3 tests/group_scale.py "$bin" --groups 200000 1000000 \
    --repeat 3 --max-group-bytes 4194304 --group-stats
done
```

| Query | Keys | 0.13.0 default | 0.14.0 default | 0.13.0 with 4 MiB | 0.14.0 with 4 MiB |
|---|---:|---:|---:|---:|---:|
| Distinct count | 200,000 | 115.17 / 11.79 | 97.99 / 12.07 | 205.41 / 6.29 | 272.25 / 6.57 |
| Latest token sum | 200,000 | 166.52 / 15.04 | 161.44 / 15.32 | 273.82 / 6.57 | 346.22 / 6.57 |
| Distinct count | 1,000,000 | 833.72 / 50.04 | 853.69 / 50.32 | 1076.68 / 6.57 | 1069.38 / 6.57 |
| Latest token sum | 1,000,000 | 1060.92 / 65.54 | 1022.36 / 65.82 | 1356.42 / 6.57 | 1358.98 / 6.57 |

Choose a disk-backed `TMPDIR` with space for the runs when spilling. A memory-backed filesystem
can still consume system memory.

The test checks every answer and peak RSS. These numeric fixtures allow
16 MiB plus either twice the configured buffer or, in default mode, 64 bytes
per key for counts and 96 for sums. The [0.6.0 report](https://github.com/Constantine3/rjaq/blob/v0.6.0/docs/ai-benchmarks.md#scale-with-the-number-of-groups)
also covers ten million keys.

## Counting distinct groups

For ordinary JSON input with `-s`, the [#43 change](https://github.com/Constantine3/rjaq/issues/43)
keeps just the key index when a distinct count includes one identity
filter (`.`) in any of the three positions below. It requires the built-in
`group_by` and `length` and a single mandatory field with a literal string
name. The reader validates the rest of each record. Missing and null keys
share a group, while `1` and `"1"` select different groups.

The [fixture](../../tests/group_scale.py) contains two shuffled passes over
100,000 IDs. All six filters printed `100000` followed by a newline, with
exit status 0 and empty stderr. The last row uses a function to force
the ordinary evaluator, which still builds the groups.

Both source builds report `rjaq 0.14.0`. The parent is
[`eb97104`](https://github.com/Constantine3/rjaq/commit/eb9710415b1653022dbc6a23beadc3ac872ea4e8).
The [equivalent queries](../benchmarks/equivalent-group-count-eb97104.jsonl) and
[general controls](../benchmarks/general-group-count-eb97104.jsonl) record
each executable's SHA-256. Both ran on CPU 26 on Linux x86-64 (AMD EPYC
9K65) with Python 3.15.3 and GNU time 1.9. Each build and filter had one
warmup and five interleaved runs with seed 617. Cells give independent
medians of **wall time in ms / peak RSS in MiB**. The last column compares
each new time with the new first row.

| Filter | `eb97104` | With #43 | Time change | Relative to first row |
|---|---:|---:|---:|---:|
| `group_by(.call_id) \| length` | 41.021 / 6.090 | 40.906 / 6.094 | -0.28% | 1.000× |
| `group_by(.call_id) \| . \| length` | 107.322 / 93.664 | 39.745 / 6.094 | -62.97% | 0.972× |
| `(group_by(.call_id) \| length) \| .` | 105.921 / 93.664 | 40.252 / 6.094 | -62.00% | 0.984× |
| `group_by(.["call_id"]) \| length` | 41.693 / 6.090 | 40.348 / 6.094 | -3.23% | 0.986× |
| `group_by(. \| .call_id) \| length` | 236.649 / 117.418 | 40.251 / 6.094 | -82.99% | 0.984× |
| `def ordinary: .; ordinary \| (group_by(.call_id) \| length)` | 104.161 / 93.520 | 108.816 / 93.523 | +4.47% | 2.660× |

The three new cases took 39.745–40.252 ms, below the 55.18 ms limit
(1.30 times the first row plus 2 ms). Peak RSS fell by 87.570–111.324 MiB.
All five filters that use the index stayed below 12 MiB.

### Explicit group limits

The planner checks the existing limit rules before trying the new forms.
On two input lines, `{"call_id":0}` and `{"call_id":1}`, both builds gave
the following results with `-cs`. Errors produced no stdout. The
[CLI tests](../../tests/planner.py) check exact text and JSON diagnostics.

| Filter | `--max-group-bytes 1048576` | `--max-groups 1` |
|---|---|---|
| Direct or quoted field, no identity | Exit 0, prints `2` | Exit 5, group limit exceeded |
| Any of the three identity forms above | Exit 2, usage error | Exit 2, usage error |

The parentheses in `(group_by(.call_id) | length) | .` matter for limits.
The existing planner can apply a trailing filter in
`group_by(.call_id) | length | .` after the count, so that spelling still
accepts both options.

<details>
<summary>General controls, paths and folds</summary>

The six general controls ran 0.52%–7.16% slower. None exceeded both
10% and 2 ms of extra time or added more than 2 MiB of peak RSS.
The largest increase was 7.16% for `input`. The ordinary group control
above ran 4.47% slower. These are local measurements.

| Case | `eb97104` | With #43 | Time change |
|---|---:|---:|---:|
| `copy` | 176.138 / 2.305 | 183.012 / 2.309 | +3.90% |
| `dynamic` | 219.694 / 2.305 | 220.834 / 2.309 | +0.52% |
| `update` | 248.060 / 2.305 | 250.623 / 2.309 | +1.03% |
| `sort` | 90.127 / 84.695 | 94.789 / 84.695 | +5.17% |
| `input` | 88.872 / 2.305 | 95.236 / 2.309 | +7.16% |
| `int` | 13.612 / 2.305 | 13.748 / 2.309 | +1.00% |
| `path.direct` | 11.640 / 2.305 | 11.422 / 2.309 | -1.87% |
| `path.pipe` | 11.550 / 2.305 | 11.543 / 2.309 | -0.06% |
| `path.parenthesized` | 11.524 / 2.305 | 11.450 / 2.309 | -0.64% |
| `path.quoted` | 11.663 / 2.305 | 11.628 / 2.309 | -0.31% |
| `fold.map` | 11.078 / 2.340 | 11.384 / 2.344 | +2.76% |
| `fold.parenthesized` | 13.969 / 26.605 | 13.888 / 26.605 | -0.58% |
| `fold.identity` | 13.891 / 26.609 | 13.764 / 26.609 | -0.91% |
| `fold.collect` | 11.280 / 2.340 | 11.252 / 2.344 | -0.25% |

</details>

To repeat the comparison, save the parent executable at `$BEFORE` before
building the updated source. Choose the same available CPU for both.
The [runner](../../scripts/bench-queries.py) checks stdout, stderr and status
on every run, including warmups.

```sh
BEFORE=./out/issue-43/rjaq-eb97104
for suite in general equivalent; do
  taskset -c 26 python3 scripts/bench-queries.py --suite "$suite" --rjaq ./bazel-bin/rjaq \
    --before "$BEFORE" --repeat 5 --seed 617 > "$suite.jsonl" || exit 1
  python3 scripts/bench-queries.py --suite "$suite" --rjaq ./bazel-bin/rjaq \
    --before "$BEFORE" --repeat 5 --seed 617 --check-report "$suite.jsonl" || exit 1
done
```

## Mixed winners in grouped logs

For [#56](https://github.com/Constantine3/rjaq/issues/56), each block of
256 group positions owns either integer pairs or general winners. A mixed
rank, value or deferred error promotes only its block. If a later winner
restores all integer pairs, the exact sum can skip sorting again. Mixed
final values still finish in key order. The [implementation](../../src/aggregate/winner.rt)
uses the same first-minimum and last-maximum rule in both representations.
[Spill comparisons](../../tests/spill.py) exercise both extrema and deferred
errors. Explicit group budgets use their existing separate implementation.

### Planned integration after #93 and #98

The [review of #94](https://github.com/Constantine3/rjaq/pull/94#pullrequestreview-6504642556)
found that the integration parent was faster than the original standalone
baseline. At 400,000 groups the review measured 10.2–12.2% more time
for integers and 23.5–26.7% more for dense decimals on CPUs 18, 24
and 26. Our CPU 26 replay of those two executable hashes also exceeded
both [limits](https://github.com/Constantine3/rjaq/issues/56#issuecomment-8057300352)
at 100,000 and 400,000 groups. The original standalone results are
retained below.

[Revision `dcbc24b`](https://github.com/Constantine3/rjaq/commit/dcbc24b98a0f1824af84243c570387cc375e921d)
keeps the plan once on the table. A general slot holds either a rank
error or the winning rank and projected result. The first row in a block
now selects storage before allocating a buffer. With 400,000 decimal
winners this avoids 1,562 initial integer buffers (the first block
already grew on demand). It also removes the second rank and projection
read on each of the 1,563 transitions. Losing rows still skip projection.
A failed projection can be replaced. A failed rank persists to the
ordered finish.

The integration builds print `rjaq 0.15.0` because they include the
version from #93. These local test trees predate the first release
with this optimization, 0.16.0.

| Build | Git tree | Executable SHA-256 |
|---|---|---|
| Parent, #93 + #98 | `8160a54a28e3507f757686ac847ebd064a5cfaf5` | `f2011e484dc035762f755ba49996e88225369c2a8e93c53c4efa1fa9381c721b` |
| Parent + `aca8370` | `44b74ec6c8b30d7791fe4e982320fd00f64ce4a0` | `97a4b9e5e675c5d17a3659c149367aafed2e40b34c9186e86657f853c9c2a6f3` |
| Parent + `dcbc24b` | `c1e89306df2385622f7e892e5fa35c40613ad38a` | `91da76c207493781f5f24b387d52bbb0b074d4237a5ca791e8c88cf4f520f62c` |
| Standalone `24f93b4` | `37eac204817fb6d61e33627a5a0a1acf32f537c8` | `b192741b313355e903a17e306549b3a70f115d2cefe19d9c08da5ccf336ef9f0` |
| Standalone `dcbc24b` | `6ce9884fdaf5cc1ebbd28573599930c3f1b1410b` | `a44482b80a6c0d8be3ff9a77ced531c8c7bbb3d6097d44034fc0a4a36524bd53` |

The standalone builds both print `rjaq 0.14.0`. All comparisons used
the same inputs and query as the original run below. Linux x86-64,
AMD EPYC 9K65, GNU time 1.9, Python 3.15.3, one warmup per case and
executable, seven shuffled rounds with seed 617. Each pair uses one
logical CPU. The runner checked every byte including LF, empty stderr
and exit 0. Percentages use the displayed medians.

#### Results on the planned parent

CPU 26, median **ms / peak RSS in MiB**. A late string that loses
(`lost`) and one decimal that wins (`final`) each used 17.895 MiB at
400,000 groups, matching the integer control and saving 60.76% relative
to the parent. Dense decimals cost 9.13% more time and 8.89% less RSS.

| Fixture | Output | Parent | Revised | Time change | RSS change |
|---|---:|---:|---:|---:|---:|
| 10000 · integer | `10000` | 4.199 / 3.102 | 3.998 / 2.855 | -4.79% | -7.96% |
| 10000 · lost | `10000` | 4.700 / 3.852 | 4.043 / 2.855 | -13.98% | -25.88% |
| 10000 · final | `10000.5` | 4.708 / 3.852 | 4.324 / 2.855 | -8.16% | -25.88% |
| 10000 · early | `10000` | 4.603 / 3.602 | 4.202 / 2.855 | -8.71% | -20.74% |
| 10000 · dense | `15000.0` | 5.723 / 3.602 | 5.869 / 3.355 | +2.55% | -6.86% |
| 100000 · integer | `100000` | 24.178 / 6.602 | 24.477 / 6.355 | +1.24% | -3.74% |
| 100000 · lost | `100000` | 28.398 / 13.602 | 24.434 / 6.355 | -13.96% | -53.28% |
| 100000 · final | `100000.5` | 28.949 / 13.602 | 26.992 / 6.355 | -6.76% | -53.28% |
| 100000 · early | `100000` | 28.269 / 12.102 | 24.727 / 6.355 | -12.53% | -47.49% |
| 100000 · dense | `150000.0` | 38.562 / 12.102 | 42.124 / 10.820 | +9.24% | -10.59% |
| 400000 · integer | `400000` | 96.718 / 18.102 | 98.065 / 17.895 | +1.39% | -1.14% |
| 400000 · lost | `400000` | 117.145 / 45.602 | 98.293 / 17.895 | -16.09% | -60.76% |
| 400000 · final | `400000.5` | 117.545 / 45.602 | 108.382 / 17.895 | -7.80% | -60.76% |
| 400000 · early | `400000` | 113.602 / 39.602 | 98.197 / 17.914 | -13.56% | -54.76% |
| 400000 · dense | `600000.0` | 149.846 / 39.395 | 163.527 / 35.891 | +9.13% | -8.89% |

| General control | Parent | Revised | Time change | RSS change |
|---|---:|---:|---:|---:|
| `copy` | 182.950 / 2.352 | 181.067 / 2.355 | -1.03% | +0.13% |
| `dynamic` | 217.629 / 2.352 | 220.983 / 2.355 | +1.54% | +0.13% |
| `update` | 247.167 / 2.352 | 248.690 / 2.355 | +0.62% | +0.13% |
| `sort` | 90.466 / 84.703 | 91.514 / 84.707 | +1.16% | +0.00% |
| `input` | 91.302 / 2.316 | 91.312 / 2.320 | +0.01% | +0.17% |
| `int` | 14.074 / 2.316 | 13.902 / 2.320 | -1.22% | +0.17% |

#### Repeats and controls

Time changes versus each batch's own parent follow. The limits for both
elapsed time and RSS were +10% for integers and +15% for dense decimals.
Across the three low-load revised integration batches the largest time
increases were 2.38% and 12.02%. Every integer and dense RSS median in
those batches fell. The standalone control on the last line uses
`24f93b4`.

| Change | CPU | 10k int | 10k dense | 100k int | 100k dense | 400k int | 400k dense |
|---|---:|---:|---:|---:|---:|---:|---:|
| Initial | 26 | +6.30% | +12.89% | +11.86% | +25.64% | +15.68% | +25.66% |
| Revised, busy | 18 | -0.36% | +0.38% | +11.03% | +7.03% | +1.06% | +8.58% |
| Revised | 18 | -5.43% | +2.23% | +2.32% | +6.52% | +2.38% | +8.67% |
| Revised | 24 | -5.81% | -0.78% | +0.30% | +7.94% | -2.57% | +12.02% |
| Revised | 26 | -4.79% | +2.55% | +1.24% | +9.24% | +1.39% | +9.13% |
| Standalone revision | 26 | -5.48% | -5.14% | -2.74% | -0.73% | -2.10% | -1.55% |

The first revised CPU 18 run exceeded the integer limit at 100,000
groups. Mean activity on the sibling CPU was 21.3% and reached 81%.
On the repeat it averaged 0.8%. The earlier busy CPU 26 replay of
`aca8370` had a 39.08% dense slowdown at 400,000 groups. The first
standalone CPU 26 run had 82.9% sibling activity. We kept these
batches separate and repeated them. For the standalone repeat,
`copy`, `dynamic` and `update` each added 0.286 MiB. General elapsed
changes ranged from −4.81% to +1.49%. On the revised integration tree
they ranged from −1.22% to +1.54%.

[CPU samples](../benchmarks/winner-cpu-8160a54.json) cover all batches in this table
except the first busy replay. Each sample records elapsed seconds and
the busy percentage of each listed logical CPU from changes in
`/proc/stat` once per second, including the last partial interval.
Busy time excludes idle and I/O wait.

| Before | After | CPU | Winner samples | General samples |
|---|---|---:|---|---|
| `./out/parent` | `./out/failing` | 26 (busy) | [winners](../benchmarks/winners-8160a54-aca8370-26-busy.jsonl) | [general](../benchmarks/general-8160a54-aca8370-26-busy.jsonl) |
| `./out/parent` | `./out/failing` | 26 | [winners](../benchmarks/winners-8160a54-aca8370-26.jsonl) | [general](../benchmarks/general-8160a54-aca8370-26.jsonl) |
| `./out/parent` | `./out/variant-a` | 18 (busy) | [winners](../benchmarks/winners-8160a54-dcbc24b-18-busy.jsonl) | — |
| `./out/parent` | `./out/variant-a` | 18 | [winners](../benchmarks/winners-8160a54-dcbc24b-18.jsonl) | — |
| `./out/parent` | `./out/variant-a` | 24 | [winners](../benchmarks/winners-8160a54-dcbc24b-24.jsonl) | — |
| `./out/parent` | `./out/variant-a` | 26 | [winners](../benchmarks/winners-8160a54-dcbc24b-26.jsonl) | [general](../benchmarks/general-8160a54-dcbc24b-26.jsonl) |
| `./out/base-main` | `./out/standalone-a` | 26 (busy) | [winners](../benchmarks/winners-24f93b4-dcbc24b-26-busy.jsonl) | — |
| `./out/base-main` | `./out/standalone-a` | 26 | [winners](../benchmarks/winners-24f93b4-dcbc24b-26.jsonl) | [general](../benchmarks/general-24f93b4-dcbc24b-26.jsonl) |

#### Reproduce the integration comparison

With the three PR heads available locally, compute the same Git trees
without updating any branch (Git 2.56.1). For each tree, extract
`git archive "$tree"` into a separate empty directory, supply the
same pinned Rattle checkout at `.rattle`, and run `bazel build //:rjaq`.
Check `cmp bazel-bin/rjaq.verdict bazel-bin/rjaq` before saving the
three binaries in the revised directory as `out/parent`, `out/failing`
and `out/variant-a`, in that order.

```sh
parent=$(git merge-tree --write-tree --merge-base=24f93b4 8bd4648 76f166e)
initial=$(git merge-tree --write-tree --merge-base=24f93b4 "$parent" aca8370)
revised=$(git merge-tree --write-tree --merge-base=24f93b4 "$parent" dcbc24b)
printf '%s\n' "$parent" "$initial" "$revised"
```

Run from the revised directory. Use the CPU and exact binary paths in
the table to replay other rows. Use the linked JSONL in place of the
new output for `--check-report` when checking the recorded samples.

```sh
for suite in winners general
do
  set -- --suite "$suite" --before ./out/parent --rjaq ./out/variant-a --repeat 7 --seed 617
  taskset -c 26 python3 scripts/bench-queries.py "$@" > "out/$suite.jsonl" || exit 1
  python3 scripts/bench-queries.py "$@" --check-report "out/$suite.jsonl" || exit 1
done
```

### Original standalone comparison on `24f93b4`

Linux x86-64, AMD EPYC 9K65, logical CPU 26, GNU time 1.9 and Python 3.15.3.
After one warmup per case and executable, we ran 7 shuffled rounds
with seed 617. Cells show median **ms / peak RSS in MiB**. Time includes
process startup. Each run checked complete stdout against a Python
reference, empty stderr and exit status 0. Percentages use the displayed
medians. Both source builds reported `rjaq 0.14.0`.

| Source | Executable SHA-256 |
|---|---|
| [`24f93b4`](https://github.com/Constantine3/rjaq/commit/24f93b4b58fa9d948035144014f1506ae7ee7536) | `b192741b313355e903a17e306549b3a70f115d2cefe19d9c08da5ccf336ef9f0` |
| [`e9d825b`](https://github.com/Constantine3/rjaq/commit/e9d825bc0cc3ee2b4f96559f9854b91b40326028) | `8c2545bd54b7090558927f8a6ca5d2ae9d0c6e992bae1e9a42da00039d3b3fb2` |

The command was `rjaq -cs 'group_by(.k) | map(max_by(.seq) | .n) | add'`.
Each integer key starts at rank 1 with value 1. The integer control
replaces key 0 at ranks 2 and 3 with 0 and 1. In `lost` it sees
`"pending"` then 1 after all keys arrive. In `early` the string comes
immediately after the first row. All three return the group count.
In `final` the replacements are 1 and 1.5, so the result is the count
plus 0.5. In `dense` every key has a single 1.5 and the sum is 1.5 times
the group count. Each answer ends with LF.

| Groups and case | `24f93b4` | `e9d825b` | Time change | RSS change |
|---|---:|---:|---:|---:|
| 10000 · integer | 4.017 / 3.102 | 3.736 / 2.852 | -7.00% | -8.06% |
| 10000 · lost | 4.495 / 3.852 | 3.894 / 2.852 | -13.37% | -25.96% |
| 10000 · final | 4.520 / 3.852 | 4.151 / 2.852 | -8.16% | -25.96% |
| 10000 · early | 4.253 / 3.602 | 3.775 / 2.852 | -11.24% | -20.82% |
| 10000 · dense | 5.878 / 3.602 | 5.818 / 3.602 | -1.02% | 0.00% |
| 100000 · integer | 25.466 / 6.602 | 24.544 / 6.352 | -3.62% | -3.79% |
| 100000 · lost | 29.782 / 13.602 | 24.629 / 6.352 | -17.30% | -53.30% |
| 100000 · final | 30.025 / 13.602 | 26.892 / 6.352 | -10.43% | -53.30% |
| 100000 · early | 28.595 / 12.102 | 24.534 / 6.352 | -14.20% | -47.51% |
| 100000 · dense | 42.419 / 12.102 | 44.393 / 12.316 | +4.65% | +1.77% |
| 400000 · integer | 99.120 / 18.102 | 99.060 / 17.891 | -0.06% | -1.17% |
| 400000 · lost | 115.608 / 45.602 | 95.644 / 17.891 | -17.27% | -60.77% |
| 400000 · final | 117.016 / 45.602 | 105.780 / 17.891 | -9.60% | -60.77% |
| 400000 · early | 111.685 / 39.602 | 95.659 / 17.758 | -14.35% | -55.16% |
| 400000 · dense | 163.494 / 39.395 | 173.042 / 42.102 | +5.84% | +6.87% |

At 400,000 groups both late exceptions used 1.00 times the integer
control's peak RSS and 60.77% less than before. The trade-off is clearest
for dense data at this size, with 5.84% more time and 6.87% more peak
RSS. Across the six general controls, `copy`, `dynamic` and `update`
each gained 0.286 MiB of peak RSS. Times varied by less than 3%.

| General control | `24f93b4` | `e9d825b` | Time change | RSS change |
|---|---:|---:|---:|---:|
| `copy` | 182.152 / 2.066 | 181.214 / 2.352 | -0.51% | +13.84% |
| `dynamic` | 221.322 / 2.066 | 220.603 / 2.352 | -0.32% | +13.84% |
| `update` | 251.457 / 2.066 | 244.250 / 2.352 | -2.87% | +13.84% |
| `sort` | 90.964 / 84.703 | 89.315 / 84.703 | -1.81% | 0.00% |
| `input` | 94.662 / 2.316 | 93.741 / 2.316 | -0.97% | 0.00% |
| `int` | 13.765 / 2.316 | 13.757 / 2.316 | -0.06% | 0.00% |

Raw samples and output hashes — [winners](../benchmarks/winners-blocks-24f93b4.jsonl) · [general](../benchmarks/general-blocks-24f93b4.jsonl).

Save the earlier executable as `./out/24f93b4`, build the second revision
with `bazel build //:rjaq` and run from the repository root. To validate
the committed reports directly, skip the timing command and pass
`docs/benchmarks/$suite-blocks-24f93b4.jsonl` to `--check-report`.

```sh
for suite in winners general
do
  set -- --suite "$suite" --rjaq ./bazel-bin/rjaq --before ./out/24f93b4 --repeat 7 --seed 617
  taskset -c 26 python3 scripts/bench-queries.py "$@" > "out/$suite.jsonl" || exit 1
  python3 scripts/bench-queries.py "$@" --check-report "out/$suite.jsonl" || exit 1
done
```
