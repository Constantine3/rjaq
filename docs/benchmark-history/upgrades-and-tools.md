# Upgrades and tool selection

English | [简体中文](upgrades-and-tools.zh-CN.md)

[Benchmark history](../ai-benchmarks.md)

## Upgrade measurements for group and projection queries

These 44 paired queries compare the Linux x86-64 binaries for two adjacent
releases. The [45-query comparison with jq and jaq](../ai-benchmarks.md#stable-releases)
uses rjaq 0.14.0. The individual optimization sections below identify
their own development builds.

| Git tag | Executable SHA-256 |
|---|---|
| [v0.15.1](https://github.com/Constantine3/rjaq/tree/v0.15.1) | `1a2cb860905781213df132747a0a9bbadbf21d0180ec5bddb405dab9f3b37001` |
| [v0.16.0](https://github.com/Constantine3/rjaq/tree/v0.16.0) | `cdb674684c4193ae88f621d41967f317153eed5ed7c5515a1ea0e532fc56df46` |

- [Grouped winners](../benchmarks/v0.16.0-winners.jsonl). At 400,000 groups,
  a temporary string or a single decimal winner used 54.1% to 60.2% less
  peak RSS. The all-integer case took 2.1% longer and used 0.3% more memory.
  When every group had a decimal winner, time fell 1.5% and peak RSS fell 8.3%.
- [Summaries](../benchmarks/v0.16.0-summary.jsonl). For 256 rows with 2,048
  output fields each, repeated lengths took 78.7% less time and distinct
  sums over empty arrays took 78.5% less time. Reading a plain field took
  4.5% less time.
- [Projections](../benchmarks/v0.16.0-projections.jsonl). Across 20,000 rows,
  bracket paths took 0.99 to 1.01 times as long as dot paths in 0.16.0.
  At 64 fields, bracket paths took 79.8% less time than in 0.15.1. At
  16 and 32 fields, peak RSS increased by up to 0.3%.
- [General controls](../benchmarks/v0.16.0-general.jsonl). Dynamic lookup
  took 2.7% longer and integer reduction took 0.2% longer. The other
  four controls ran faster in this sample.

Each suite ran on CPU 26 of an AMD EPYC 9K65. Each binary ran each case
once to warm up and seven more times in shuffled order. Every run matched
the expected output byte for byte with exit status 0 and empty stderr.
The files record the full arguments, input and output digests and samples.
Small differences can reflect scheduling and process startup costs.

To repeat the measurement, place the executables at the paths below,
choose an available CPU and run from the repository root. Append
`--check-report "docs/benchmarks/v0.16.0-$suite.jsonl"` to check the
recorded samples instead of timing the binaries again.

```sh
for suite in winners summary projections general; do
  taskset -c 26 python3 scripts/bench-queries.py --suite "$suite" \
    --before ./out/v0.15.1/rjaq-linux-x86_64 --rjaq ./bazel-bin/rjaq \
    --repeat 7 --seed 617
done
```

Cells show median **ms / peak RSS in MiB**. Changes use the displayed
medians, relative to 0.15.1.

| Case | 0.15.1 | 0.16.0 | Time change | RSS change |
|---|---:|---:|---:|---:|
| `groups10000.integer` | 3.916 / 3.102 | 3.832 / 2.832 | -2.1% | -8.7% |
| `groups10000.lost` | 4.461 / 3.852 | 3.873 / 2.832 | -13.2% | -26.5% |
| `groups10000.final` | 4.432 / 3.852 | 4.240 / 2.832 | -4.3% | -26.5% |
| `groups10000.early` | 4.425 / 3.602 | 3.774 / 2.832 | -14.7% | -21.4% |
| `groups10000.dense` | 5.503 / 3.602 | 5.145 / 3.332 | -6.5% | -7.5% |
| `groups100000.integer` | 23.589 / 6.602 | 24.059 / 6.332 | +2.0% | -4.1% |
| `groups100000.lost` | 28.128 / 13.602 | 23.981 / 6.332 | -14.7% | -53.4% |
| `groups100000.final` | 28.320 / 13.602 | 26.565 / 6.332 | -6.2% | -53.4% |
| `groups100000.early` | 27.644 / 12.102 | 24.236 / 6.332 | -12.3% | -47.7% |
| `groups100000.dense` | 37.502 / 12.102 | 36.654 / 11.082 | -2.3% | -8.4% |
| `groups400000.integer` | 90.562 / 18.102 | 92.498 / 18.164 | +2.1% | +0.3% |
| `groups400000.lost` | 110.383 / 45.602 | 94.982 / 18.164 | -14.0% | -60.2% |
| `groups400000.final` | 111.684 / 45.602 | 102.532 / 18.164 | -8.2% | -60.2% |
| `groups400000.early` | 107.878 / 39.602 | 93.232 / 18.184 | -13.6% | -54.1% |
| `groups400000.dense` | 143.497 / 39.418 | 141.350 / 36.160 | -1.5% | -8.3% |
| `columns128.repeated` | 7.291 / 2.602 | 5.972 / 2.582 | -18.1% | -0.8% |
| `columns128.plain` | 8.053 / 2.352 | 7.544 / 2.332 | -6.3% | -0.9% |
| `columns128.distinct` | 7.300 / 2.852 | 5.973 / 2.832 | -18.2% | -0.7% |
| `columns256.repeated` | 16.681 / 3.102 | 10.655 / 3.082 | -36.1% | -0.6% |
| `columns256.plain` | 14.860 / 2.602 | 13.784 / 2.582 | -7.2% | -0.8% |
| `columns256.distinct` | 16.503 / 3.352 | 10.793 / 3.332 | -34.6% | -0.6% |
| `columns512.repeated` | 41.200 / 3.602 | 20.410 / 3.582 | -50.5% | -0.6% |
| `columns512.plain` | 27.373 / 2.852 | 25.577 / 2.832 | -6.6% | -0.7% |
| `columns512.distinct` | 40.748 / 4.102 | 20.339 / 4.082 | -50.1% | -0.5% |
| `columns1024.repeated` | 123.501 / 4.602 | 40.521 / 4.582 | -67.2% | -0.4% |
| `columns1024.plain` | 53.282 / 3.352 | 49.824 / 3.332 | -6.5% | -0.6% |
| `columns1024.distinct` | 121.834 / 5.602 | 40.557 / 5.582 | -66.7% | -0.4% |
| `columns2048.repeated` | 401.772 / 6.602 | 85.721 / 6.582 | -78.7% | -0.3% |
| `columns2048.plain` | 107.801 / 4.352 | 102.898 / 4.332 | -4.5% | -0.5% |
| `columns2048.distinct` | 401.911 / 10.039 | 86.222 / 10.027 | -78.5% | -0.1% |
| `columns16.dot` | 32.382 / 40.902 | 28.177 / 40.973 | -13.0% | +0.2% |
| `columns16.bracket` | 84.262 / 40.859 | 28.495 / 40.973 | -66.2% | +0.3% |
| `columns32.dot` | 62.145 / 67.699 | 45.268 / 67.773 | -27.2% | +0.1% |
| `columns32.bracket` | 163.240 / 67.578 | 44.967 / 67.715 | -72.5% | +0.2% |
| `columns33.dot` | 169.832 / 143.762 | 46.103 / 71.598 | -72.9% | -50.2% |
| `columns33.bracket` | 212.753 / 143.711 | 46.283 / 71.602 | -78.2% | -50.2% |
| `columns64.dot` | 293.200 / 213.211 | 75.075 / 116.934 | -74.4% | -45.2% |
| `columns64.bracket` | 372.135 / 213.086 | 75.229 / 116.871 | -79.8% | -45.2% |
| `copy` | 179.865 / 2.352 | 178.887 / 2.059 | -0.5% | -12.5% |
| `dynamic` | 213.777 / 2.352 | 219.496 / 2.059 | +2.7% | -12.5% |
| `update` | 248.496 / 2.352 | 243.715 / 2.332 | -1.9% | -0.9% |
| `sort` | 90.216 / 84.707 | 89.799 / 84.703 | -0.5% | ≈0.0% |
| `input` | 92.695 / 2.316 | 90.857 / 2.309 | -2.0% | -0.3% |
| `int` | 13.703 / 2.316 | 13.726 / 2.309 | +0.2% | -0.3% |

## Choosing comparison tools

Start each benchmark or design review with the user operation, input format
and observable contract. Search for that operation in current project
manuals, release notes and repositories. Follow links to alternatives and
try the relevant ones, including new projects. Recheck commands and the
latest applicable releases on each task. Historical measurements cover
only the builds, tools and cases named there.

Default to the latest published stable artifacts, excluding prereleases.
Verify rjaq against the release and the formula. Keep exact tags, revisions,
build IDs and digests in machine-readable evidence. Label development
builds and historical measurements separately. Use names and observation
dates without version numbers in new benchmark text, tables, charts and
README highlights. The READMEs can select verified strengths with a direct
link to the complete results, including slower cases, failures and exclusions.

| Workload | Starting points for discovery |
|---|---|
| JSON queries | [jq](https://github.com/jqlang/jq), [jaq](https://github.com/01mf02/jaq), [gojq](https://github.com/itchyny/gojq), [6/qj](https://github.com/6/qj), [simdjson/sjq](https://github.com/simdjson/sjq), [Enriquefft/zq](https://github.com/Enriquefft/zq) |
| Record analytics | [Miller](https://github.com/johnkerl/miller), [qsv](https://github.com/dathere/qsv), [DuckDB](https://github.com/duckdb/duckdb), [Polars](https://github.com/pola-rs/polars) |
| YAML | [Mike Farah yq](https://github.com/mikefarah/yq), [PyYAML](https://github.com/yaml/pyyaml) |
| Inspection | [fx](https://github.com/antonmedv/fx), [jqp](https://github.com/noahgorstein/jqp), [jless](https://github.com/PaulJuliusMartinez/jless), [gron](https://github.com/tomnomnom/gron) |

For ordered JSON events, also check [tq](https://github.com/commandzero/tq).
The [event path survey](../ai-benchmarks.md#other-readers-on-event-paths) separates ordinary
streaming, error recovery and token-size limits.

For each project record the date, URL, exact version or revision, build
source, command, observation, limitations and a decision for rjaq. Keep one
result per tool and case. A tool can match one filter and fail another.
Run all applicable peers. Separate identical commands from native equivalents.
Use independent expected bytes and order, status, diagnostics and any file
effects. Check edge cases and malformed input before timing. Record mismatches,
unsupported features, different semantics, unavailable builds and execution
failures with the actual probe or build evidence. Never rank those results.

For timings, keep both rjaq revisions and executable SHA-256 digests. Record
the generator, seed, input size and digest, output checks, host, CPU limits,
concurrency, file or pipe, warmups and interleaved repetitions. Save raw
wall time, peak RSS and relevant temporary I/O under [benchmarks](../benchmarks/).
Report slowdowns and memory increases alongside gains in both languages.
Keep the full [correctness and upgrade checks](../../CONTRIBUTING.md#test-interpreter-changes)
and pinned references. Use local fixtures in required CI. Survey tools
require no downloads there.

For fixed paths in JSON event streams, see the
[subtree survey](../ai-benchmarks.md#other-readers-on-the-subtree-workload) for the distinction
between column projection, ordered path events and recovery after an error.

On 2026-12-29 we [checked the release sources and ran untimed probes](../benchmarks/peer-review-2026-12-29.json).
We updated jello and sq and retained the DuckDB thread controls.
[SuperDB](https://github.com/superdb/super/blob/b57661b49662d9ccc352f0d2940d082e905451ed/book/src/command/input.md#L23-L32)
matched the expected bytes on each file using native queries and compact JSON.
Missing fields and truncated input behaved differently from rjaq.

[flatjsonl](https://github.com/vearutop/flatjsonl/blob/af23716c5a658284a90333fb240582717eaacb01/README.md#L333-L336)
matched the projected values but still wrote [status messages](https://github.com/vearutop/flatjsonl/blob/af23716c5a658284a90333fb240582717eaacb01/flatjsonl/processor.go#L548-L550)
to stderr with progress disabled. The wide record also needed a larger buffer.
We left these projections unranked. Extracting a column alone cannot produce
the required totals or grouped counts.

jqp and jless are interactive. gron outputs assignments, jonq delegates to jq,
and PyYAML is a library. The survey lists tools without a verified runtime separately.

The separate timed comparison on 2026-12-29 used the published rjaq executable and
[these tools](https://github.com/Constantine3/rjaq/blob/8f7ceb33b1aa5f75acb272698345c6515fd3e58c/docs/benchmarks/stable-tools.json).
Of 180 entries, 153 matched the expected bytes, 20 were inapplicable, 4 had different
output and 3 failed. Only exact matches received timings in the tables.
The [manifest](https://github.com/Constantine3/rjaq/blob/8f7ceb33b1aa5f75acb272698345c6515fd3e58c/docs/benchmarks/stable.json) identifies the executable and machine.
The [raw log](https://github.com/Constantine3/rjaq/blob/8f7ceb33b1aa5f75acb272698345c6515fd3e58c/docs/benchmarks/stable.jsonl) retains all 960 invocations, including warm-ups.

On 2026-12-30 we [rechecked 28 tools and 9 other projects](../benchmarks/peer-review-2026-12-30.json).
Only sq had a new release. Both sq builds gave identical exit codes, stdout and
stderr on 9 untimed probes. The 2 array counts remain excluded.
The earlier timed results retain their original tools.

During SWE-smith grouping on redirected input, qj and jaq slowed in trials
3 through 5 of the [first run](../benchmarks/stable-repeat-2026-12-30/first.json).
We preserved [all 960 calls](../benchmarks/stable-repeat-2026-12-30/first.jsonl).
Before repeating the full comparison, we [chose to display the repeat](../benchmarks/stable-repeat-2026-12-30/selection.json)
regardless of rank. The first attempt to repeat the run began at 03:47 UTC and
stopped before writing any raw samples or manifest. We restarted from scratch at
03:52 UTC. Both complete runs used the same tools, inputs and CPUs. We kept each
run intact and never combined samples from different runs.

| Tool | First run range (ms) | Repeat range (ms) |
|---|---:|---:|
| rjaq | 354.69–356.40 | 349.09–361.18 |
| qj | 311.10–2489.73 | 307.75–312.68 |
| jaq | 1077.23–5510.94 | 1064.68–1084.61 |

Each range covers 5 timed trials and excludes the warm-up.

The repeat used the same published rjaq executable and [the refreshed tools](https://github.com/Constantine3/rjaq/blob/fe8a7f1ac78094b51746dab42eb0339182937285/docs/benchmarks/stable-tools.json).
The [repeat manifest](https://github.com/Constantine3/rjaq/blob/fe8a7f1ac78094b51746dab42eb0339182937285/docs/benchmarks/stable.json) records the executable and CPU selection.
The [repeat log](https://github.com/Constantine3/rjaq/blob/fe8a7f1ac78094b51746dab42eb0339182937285/docs/benchmarks/stable.jsonl) retains all 960 runs, including warm-ups.
Of 180 entries, 153 matched the expected bytes, 20 were inapplicable,
4 differed and 3 failed. Only verified results enter the rankings.

### Completed comparison of raw line status

On 2026-12-26 we checked a Linux script that accepts `ready` with LF or
CRLF but treats a final CR without LF as data. This is an exit-status
comparison, with each tool reading the same three pipes. The
[build and result record](../benchmarks/tool-survey-2026-12-26.json) covers
both examples and identifies the qj source build. Put the recorded tools
on `PATH` with their usual executable names.

```sh
for tool in rjaq jq jaq gojq qj sjq zq yq jj
do
  for ending in '\n' '\r\n' '\r'
  do
    status=0
    printf "ready$ending" | "$tool" -Rce '. == "ready"' || status=$?
    printf '%s %s exit %s\n' "$tool" "$ending" "$status"
  done
done
```

Each T is `true\n` with exit 0 and each F is `false\n` with exit 1.
Both have empty stderr. U means exit 1, empty stdout and an unknown
`-R` option on stderr. The links above identify the projects. We also
checked [tidwall/jj](https://github.com/tidwall/jj), a JSON stream editor.

| Tool on Linux x86-64 | LF | CRLF | Final CR | Decision |
|---|---|---|---|---|
| rjaq, jaq | T | T | F | Keep the single CRLF conversion. |
| jq, gojq, qj, sjq | T | F | F | Warn users about a changed branch on CRLF. |
| zq | T | T | T | Preserve a final data CR in rjaq. |
| yq, jj | U | U | U | Exclude these commands from raw-line comparisons. |

### Design example without timing

Should a YAML reader fold an indented `...` into a plain scalar after
a root anchor? On 2026-12-26 we sent the same input to two readers with
identical flags, then checked native YAML interfaces separately.

```sh
printf '&r\nabc\n  ...\n' | rjaq -c --from yaml .
printf '&r\nabc\n  ...\n' | jaq -c --from yaml .
printf '&r\nabc\n  ...\n' | gojq -c --yaml-input .
printf '&r\nabc\n  ...\n' | yq -p yaml -o json -I=0 .
printf '&r\nabc\n  ...\n' | python3 -c 'import sys, yaml; print(repr(yaml.safe_load(sys.stdin)))'
```

rjaq, gojq and yq printed `"abc ..."` and exited 0. PyYAML returned
the same string. jaq exited 5 with an
unexpected end of plain scalar and no stdout. Keep the indented text and
test column-zero boundaries separately, following
[the YAML document marker rule](https://yaml.org/spec/1.2.2/#912-document-markers).
This one document says nothing about parser throughput or general YAML support.

### Wide integer division

On 2026-12-26 we replayed [the scaling example and its exclusions](https://github.com/Constantine3/rjaq/issues/400).
The [raw probes and timings](../benchmarks/integer-division-2026-12-26.json)
record the two development revisions, binary digests, exact commands,
input bytes, diagnostics and exit status. We rechecked the latest release
tags and executable hashes against [the tool inventory](../benchmarks/tool-survey-2026-12-26.json)
and the rjaq asset against its release and formula. qj uses its tagged
source build. The original issue covers additional modes outside this replay.

For either scale the expected result is `[1.25,0.75,-2.5]`. Use
`float(Fraction(a, b))` in Python as the numerical oracle. Only the new
development build passed both scales. Exclude all of these alternatives
from speed comparisons for this operation.

| Command family | Observation and decision |
|---|---|
| Identical filter and flags, published rjaq, earlier build and jaq | Small control passed. Wide input gave `[NaN,0.0,-Infinity]`. Round the ratio before converting either operand. |
| Identical, jq, stable gojq and qj | Small passed. Wide gave null, zero and a saturated negative value. Keep these as compatibility controls. The [gojq development fix](https://github.com/itchyny/gojq/pull/362) is separate from the tested release. |
| Identical, sjq and zq | Small passed. Both rejected a wide number. zq also accepted the truncated array. Keep independent input checks. |
| Native yq JSON options | Small passed, wide input failed while decoding. Exclude this reader for large integer ratios. |
| jj path probe | No division result for either input. Path lookup cannot substitute for this query. |

To reproduce the local cost check, generate each file once and redirect it
into each proof-checked executable. For a single probe use one copy. Remove
the final closing bracket of the small record for the malformed control.

```sh
python3 - <<'PY'
import json
from pathlib import Path
for name, n, count in [('small', 1, 80000), ('wide', 5 * 10**307, 6000)]:
    row = json.dumps([[5*n,4*n],[3*n,4*n],[-5*n,2*n]], separators=(',', ':')) + '\n'
    Path(name + '.jsonl').write_bytes(row.encode() * count)
PY
taskset -c 12 rjaq -c 'map(.[0] / .[1])' < wide.jsonl
```

One process used one CPU on Linux with cached file input and captured
stdout. After one warmup per build, alternate the order for eight rounds.
Time each invocation with Python's monotonic performance counter around
GNU time, record peak RSS and file I/O, and verify the complete output
against that build's probe. All timed calls exited 0 with empty stderr.

| Records | Earlier median | Updated median | Median peak RSS, KiB |
|---|---:|---:|---:|
| 80,000 small | 776.168 ms | 759.343 ms | 2,584 → 2,624 |
| 6,000 wide | 103.799 ms (wrong result) | 145.928 ms | 2,712 → 2,752 |

Small-input samples overlap. The wide fix cost about 42 ms here and
median peak RSS rose by 40 KiB in each case. The earlier wide result is
included solely to quantify the cost of correcting it.

## Agent CLI integration on bd1c4a1

Both programs print `rjaq 0.16.0`. This is a development comparison.
The input planning and error changes were measured together.

| Revision | Linux x86-64 executable SHA-256 |
|---|---|
| [0.16.0 release](https://github.com/Constantine3/rjaq/tree/v0.16.0) | `cdb674684c4193ae88f621d41967f317153eed5ed7c5515a1ea0e532fc56df46` |
| [Source bd1c4a1](https://github.com/Constantine3/rjaq/tree/bd1c4a17cd60e60ca48d85142457a224850c740a) | `ef946e4d5653324ddb841bb9a0bc32248a122062c3078928520a351f6b4c8a1f` |

On an AMD EPYC 7K62, each suite used CPU 7, one warm-up and five
shuffled rounds with seed 617. Every run checked exact output bytes.
The logs contain the input, answer and executable digests, sample order,
elapsed milliseconds and peak RSS in MiB. Cells show median ms / median peak RSS in MiB.
Percentages and on/off differences use the unrounded samples.
The source uses the same interpreter as the linked revision. Apply the
benchmark runner from this change to reproduce the added statistics suite.

### Functional checks

The [integration test](../../tests/agent_cli.py) runs the synthetic trace through
preflight, plan inspection and execution at 1,048,576 and 4,096 bytes.
Both limits yielded 10 inputs, 6 first-stage keys and one array of two runs.
Only the smaller budget spilled. The 281 output bytes including LF had SHA-256
`8c319d00b6e7b8a8cac13aa1e7f4b2ed53adc4db23887ea29fa1ea3e05cf5d4d`
on both builds. With either budget, `length` failed in all three source modes
with status 2, category `io` and code `unsupported_group_plan`.

The source passed both Rattle verdict comparisons and the
[planner contracts](https://github.com/Constantine3/rjaq/pull/127),
268 native tests, 67 differential cases, 2,830 planner comparisons,
637 spill CLI runs plus formatting comparisons, 1,051 streaming comparisons
with the release baseline and 1,528 cases from the pinned upstream profile.
Run `python3 tests/ci_checks.py` to inject and replay planner and differential
failures, including wrong answers returned by both sides of a comparison.

### Timing and memory

[General controls](../benchmarks/agent-bd1c4a1-general.jsonl).
No median increased by both more than 10% and more than 2 ms.
Peak RSS growth stayed below 2 MiB. No second batch was required.

| Query | 0.16.0 | Source | Time change |
|---|---:|---:|---:|
| copy | 648.123 / 2.137 | 648.245 / 2.250 | +0.02% |
| dynamic | 692.167 / 2.262 | 702.335 / 2.250 | +1.47% |
| update | 788.683 / 2.262 | 812.124 / 2.375 | +2.97% |
| sort | 218.113 / 84.840 | 218.355 / 84.832 | +0.11% |
| input | 218.114 / 2.387 | 219.544 / 2.375 | +0.66% |
| int | 32.216 / 2.387 | 35.082 / 2.375 | +8.90% |

[Equivalent spellings](../benchmarks/agent-bd1c4a1-equivalent.jsonl).
Across 14 queries the median time changes ranged from -2.11% to +3.78%.
Each spelling is compared with itself on the other executable.

[Reporting cost](../benchmarks/agent-bd1c4a1-group-stats.jsonl).
Each run grouped 65,536 input integers into 128 keys and produced one
array of counts. The byte limits were 16,777,216 for memory and 65,536
for spill. With statistics enabled the runner checked the spill route and
output size, plus per-file logical counters on the source build.

| Query | 0.16.0 | Source | Time change |
|---|---:|---:|---:|
| memory.off | 37.597 / 7.262 | 37.458 / 7.250 | -0.37% |
| memory.on | 38.564 / 7.262 | 37.688 / 7.250 | -2.27% |
| spill.off | 102.941 / 2.637 | 101.380 / 2.625 | -1.52% |
| spill.on | 103.202 / 2.637 | 100.874 / 2.625 | -2.26% |

Within the source build, the difference between the on and off medians was
+0.231 ms in memory and -0.506 ms with spills.
For the release it was +0.967 ms and +0.261 ms,
respectively. Small differences can reflect run-to-run variation.

Use the verified release binary at `./out/rjaq-0.16.0` and the checked
source executable at `./bazel-bin/rjaq`. Run from the repository root.
Choose an available CPU on the measurement host.

```sh
for suite in general equivalent group-stats
do
  set -- --suite "$suite" --before ./out/rjaq-0.16.0 --rjaq ./bazel-bin/rjaq --repeat 5 --seed 617
  taskset -c 7 python3 scripts/bench-queries.py "$@" > "out/$suite.jsonl"
  python3 scripts/bench-queries.py "$@" --check-report "out/$suite.jsonl"
done
```
