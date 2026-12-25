# rjaq

English | [简体中文](README.zh-CN.md)

rjaq is a JSON command-line tool written in Anthropic’s [Rattle](https://github.com/anthropics/rattle).
It runs familiar jq filters and targets the [jaq CLI](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc).
We prioritize **AI workloads and agent tools** that need a small answer from a long trace or a full model context.

[Guide](docs/guide.md) · [Script upgrades](docs/scripting.md) · [AI examples](examples/ai/) · [Compatibility](docs/compatibility.md) · [Roadmap](docs/roadmap.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

## Install

**Linux x86-64** only. Homebrew installs the prebuilt binary and verifies its SHA-256 checksum.
There is no native macOS or ARM build yet.

```sh
brew tap constantine3/rjaq https://github.com/Constantine3/rjaq.git
brew install constantine3/rjaq/rjaq
rjaq --version
```

If Homebrew flags an untrusted formula, review the [formula](Formula/rjaq.rb).
If you trust it, run `brew trust --formula constantine3/rjaq/rjaq` and retry installation.

To upgrade, run `brew update` and `brew upgrade constantine3/rjaq/rjaq`.
You can also [download the binary and checksums](https://github.com/Constantine3/rjaq/releases/latest).

## Join tool calls with metadata in 0.16.0

Use `builtins` to check which filters are available. Here `JOIN/4` means
that the filter takes four arguments.

```sh
rjaq -nc 'builtins | map(select(startswith("JOIN/")))'
# ["JOIN/2","JOIN/3","JOIN/4"]

printf '%s\n' '{"tools":[{"id":"s","name":"检索&QA"}],"calls":[{"tool":"s","status":"timeout"}]}' |
  rjaq -ac 'INDEX(.tools[]; .id) as $tools |
            JOIN($tools; .calls[] | select(.status | IN("error","timeout"));
                 .tool; .[1].name | format("html"))'
# "\u68c0\u7d22&amp;QA"
```

`INDEX` builds a lookup table by tool ID. `IN` selects failures and
timeouts, then `JOIN` looks up the tool for each selected call. The
projection uses `format` to escape the name for HTML. `-a` (`--ascii-output`)
escapes non-ASCII characters in JSON. Use string keys for lookups.
For the limits of raw output and embedded NULs, see the [guide](docs/guide.md).

This release also reduces memory use for groups with a few non-integer
winners and speeds up wide summaries and materialized `map` queries.
The [changelog](CHANGELOG.md) covers the upgrade from 0.15.1.

## Wide objects in 0.15.1

If you generate filters with thousands of output fields, use 0.15.1 or later.
In 0.15.0, building a wide object after a pipe could exhaust the stack and
exit without output. The [regression tests](tests/agent_cli.py) cover 1,024
and 2,048 fixed keys with single-result expressions. Computed keys and
expressions that yield multiple values can still exhaust the stack.

## File safety and filters in 0.15.0

**On 0.14.0, avoid combining `-i` and `-o`**. Naming any input as
the output can empty it even on success. In 0.15.0, rjaq [checks for
conflicts](tests/agent_cli.py) before rewriting the first file and
exits with status 2 on a conflict. Replacements are per file. If a later
file fails, earlier changes remain.

Check `rjaq --version` before using these filters. They require
`rjaq 0.15.0` or later. See the [guide](docs/guide.md) for alternatives
on 0.14.0.

```sh
printf '%s\n' '"::agent::"' | rjaq -r 'trimstr("::")'
# agent
printf '%s\n' '[7,"8","false"]' | rjaq -c 'map(totype(isnumber; null))'
# [7,8,null]
```

## Query a trace or model context

```sh
printf '%s\n' '{"status":"ok"}' '{"status":"error"}' |
  rjaq -cs --arg s error 'map(select(.status == $s)) | length'
# 1
```

From the repository root, try a single pass over the [model log](examples/ai/context.json)
or [separate retries from final failures](examples/ai/trace-latest.jq) per run in the [trace](examples/ai/trace.jsonl).

```sh
rjaq -c '{model:.request.model,n:(.request.messages|length),tokens:.response.usage.total_tokens}' examples/ai/context.json
# {"model":"demo-planner","n":7,"tokens":314}

rjaq -cs -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
```

For agent tools, bind inputs with `--arg` or `--argjson` and return compact JSON with `-c`.
With `-e`, a count of `0` succeeds and a missing field returning `null` exits with status `1`.
Use `--stream` for path events or `--stream-errors` to recover at the next JSONL line.

In 0.14.0, `tostream` and `fromstream` convert between JSON values and path events.
Use `truncate_stream` to rebuild nonempty objects one at a time from a large array.
For multiline JSON text sequences, `--seq` recovers at the next record separator.
See the [examples and limits](docs/guide.md).

In 0.13.0, switch from `--args` to `--jsonargs` to pass typed positional values.
Use `--unbuffered` to flush each result and put `--json-errors` first for
[structured diagnostics](docs/guide.md) on stderr.

```sh
rjaq -nc --args '$ARGS.positional' worker --jsonargs 3 false '{"ok":true}'
# ["worker",3,false,{"ok":true}]
```

## Performance on AI logs

### Agent CLI development measurements

The [source build and raw samples](docs/ai-benchmarks.md#agent-cli-integration-on-bd1c4a1)
compare `bd1c4a1` with the 0.16.0 Linux x86-64 release. Across 6 general
controls, median time changed by +0.02% to +8.90% and peak RSS grew
by at most 0.113 MiB. On that source build, enabling `--group-stats`
changed the in-memory median by +0.231 ms and the spill median by
-0.506 ms. These are measurements from one host.

### From 0.15.1 to 0.16.0

Both Linux x86-64 binaries produced identical output in all
[44 cases](docs/ai-benchmarks.md#upgrade-measurements-for-group-and-projection-queries).
Cells show median **ms / peak RSS in MiB** over 7 runs on CPU 26.

| Query | 0.15.1 | 0.16.0 |
|---|---:|---:|
| 400,000 groups, one decimal winner | 111.684 / 45.602 | 102.532 / 18.164 |
| 400,000 groups, integers only | 90.562 / 18.102 | 92.498 / 18.164 |
| 2,048 repeated lengths | 401.772 / 6.602 | 85.721 / 6.582 |
| 64 fields with `.x["y"]` | 372.135 / 213.086 | 75.229 / 116.871 |
| Dynamic lookup | 213.777 / 2.352 | 219.496 / 2.059 |

At 400,000 groups with one temporary or final non-integer result, the upgrade reduced
peak RSS by 54.1% to 60.2%. With integers only, time grew
by 2.1% and peak RSS by 0.3%. Dynamic lookup took 2.7% longer.
Projections with 16 or 32 fields used up to 0.3% more memory.

### All three planner optimizations

The [combined check](docs/ai-benchmarks.md#input-planner-integration)
compared source builds `9c8e41a` and `9c9ff4b` on Linux x86-64. Both
report `0.14.0`. In all 5 batches, median peak RSS on `9c9ff4b` was
**2.059 MiB** for 4 object paths, **2.344 MiB** for 4 array folds and
**6.094 MiB** for 5 indexed group counts.

All 13 filters met their time limits together in batches 2, 4 and 5.
Two group counts each exceeded their limit once and passed both
[rechecks](docs/ai-benchmarks.md#rechecks-and-raw-samples). The largest
slowdown among the 6 general controls was 3.18%. The sections below
compare each optimization with its own parent build.

### Wide summary objects

For 256 records with 2,048 output fields, [looking up folds by output
position](docs/ai-benchmarks.md#wide-summary-objects) cut time by 77.59%
for repeated lengths and 77.61% for sums of different fields. The plain
`.n` control took 1.61% longer. Median peak RSS stayed the same.

Both source builds reported `0.14.0`. Each cell shows median **ms / peak
RSS in MiB** over 7 runs on Linux x86-64.

| Columns | `24f93b4` | `357d112` |
|---|---:|---:|
| Repeated length | 381.896 / 6.602 | 85.598 / 6.602 |
| Distinct sums | 379.628 / 10.039 | 85.017 / 10.039 |
| Plain field | 100.101 / 4.066 | 101.716 / 4.066 |

### Streaming map and add

When summing a fixed field in an array, the [source build with #42](docs/ai-benchmarks.md#streaming-map-and-add)
reads ordinary JSON records one array item at a time. This now works with
parentheses around the first two stages or a single `.` before `add`.
For 16,384 items with 1 KiB names,
peak RSS for these two filters fell from **about 26.61 MiB to 2.344 MiB**.
They took 20.19% and 21.21% less time. All four filters returned `16384`.

Both builds report `0.14.0`. Each cell shows median **ms / peak RSS in MiB**
over 5 runs on Linux x86-64.

| Filter | `547b82e` | [#42](https://github.com/Constantine3/rjaq/issues/42) |
|---|---:|---:|
| `.rows \| map(.n) \| add` | 11.133 / 2.344 | 10.999 / 2.344 |
| `(.rows \| map(.n)) \| add` | 13.969 / 26.609 | 11.149 / 2.344 |
| `.rows \| map(.n) \| . \| add` | 14.099 / 26.613 | 11.109 / 2.344 |
| `[.rows[].n] \| add` | 11.212 / 2.344 | 11.151 / 2.344 |

An empty array still returns `null`, and [errors from field lookups](docs/ai-benchmarks.md#error-order-and-fallback)
still take precedence over addition errors. In the other measurements,
the largest slowdowns were 1.03% among general controls and 4.03% for
the direct group count.

### Counting distinct groups

With ordinary JSON input and `-s`, the [source build with #43](docs/ai-benchmarks.md#counting-distinct-groups)
can count distinct values of a single mandatory field using just a key index.
On 200,000 rows, all five filters returned `100000`. For the three filters
with an identity stage (`.`), peak RSS fell from **93.664–117.418 MiB to
6.094 MiB** and wall time fell by 62.00%–82.99%.

Both builds report `0.14.0`. Each cell shows median **ms / peak RSS in MiB**
over 5 runs on Linux x86-64.

| Filter | `eb97104` | [#43](https://github.com/Constantine3/rjaq/issues/43) |
|---|---:|---:|
| `group_by(.call_id) \| length` | 41.021 / 6.090 | 40.906 / 6.094 |
| `group_by(.call_id) \| . \| length` | 107.322 / 93.664 | 39.745 / 6.094 |
| `(group_by(.call_id) \| length) \| .` | 105.921 / 93.664 | 40.252 / 6.094 |
| `group_by(.["call_id"]) \| length` | 41.693 / 6.090 | 40.348 / 6.094 |
| `group_by(. \| .call_id) \| length` | 236.649 / 117.418 | 40.251 / 6.094 |

The three forms with `.` still exit with status 2 when given
`--max-groups` or `--max-group-bytes`. Use the first or fourth filter
with [explicit limits](docs/ai-benchmarks.md#explicit-group-limits).
The six general controls ran 0.52%–7.16% slower. The ordinary evaluator
took 4.47% longer on the same count.

### Mixed winners in grouped logs

For `group_by(.k) | map(max_by(.seq) | .n) | add` without a group
budget, a non-integer winner changes storage for at most 256 groups.
With 400,000 groups and one temporary string or one final decimal,
peak RSS fell **60.76%**, from 45.602 to 17.895 MiB. With decimals in
every group, time increased 9.13% and peak RSS fell 8.89%.

These [paired results](docs/ai-benchmarks.md#mixed-winners-in-grouped-logs)
compare the planned integration tree `8160a54` with `c1e8930` after
applying `dcbc24b`. Both builds print `0.15.0`. The change first shipped
in 0.16.0. Cells show median **ms / peak RSS in MiB**
over 7 runs on Linux x86-64, CPU 26.

| Values | `8160a54` | `c1e8930` |
|---|---:|---:|
| Integers | 96.718 / 18.102 | 98.065 / 17.895 |
| Temporary string | 117.145 / 45.602 | 98.293 / 17.895 |
| One final decimal | 117.545 / 45.602 | 108.382 / 17.895 |
| Early string | 113.602 / 39.602 | 98.197 / 17.914 |
| All decimals | 149.846 / 39.395 | 163.527 / 35.891 |

The earlier change `aca8370` passed on `24f93b4` but exceeded both
time limits on `8160a54`. Across the revised low-load runs on CPUs
18, 24 and 26, the largest time increases were 2.38% for integers and
12.02% for dense decimals. The report retains the initial noisy run
and all six general controls.

### Summing optional counters

The [source build with #63](docs/ai-benchmarks.md#summing-optional-counters)
can sum a fixed field across a JSONL log without retaining previous rows.
For `rjaq -nc 'reduce inputs as $r (0; . + ($r.n // 0))'` on 65,536 rows,
peak RSS fell from **93.844 MiB to 4.602 MiB** and wall time fell by 15.83%.
The current record and accumulator still need to fit in memory.

Both builds report `0.14.0`. Each row has a 1 KiB payload. Cells show
median **ms / peak RSS in MiB** over 5 runs on Linux x86-64.

| Input rows | `b1e407b` | [#63](https://github.com/Constantine3/rjaq/issues/63) |
|---:|---:|---:|
| 8,192 | 10.175 / 16.078 | 8.805 / 4.602 |
| 65,536 | 67.729 / 93.844 | 57.011 / 4.602 |

Among the six general controls, sorting took 1.77% longer and integer
addition took 2.18% longer.

### Fixed fields with defaults

On ordinary JSON records, the [source build with #25](docs/ai-benchmarks.md#fixed-fields-with-defaults)
can read a fixed field with `// 0` or `// empty` without keeping the prompt in
memory. With a 64 MiB prompt, peak RSS for both filters fell from
**66.312 MiB to 2.062 MiB**. They took 48.80% and 50.25% less time.
All three filters returned `314` and stayed below 8 MiB even with a 1 GiB prompt.

Both builds report `0.14.0`. Each cell shows median **ms / peak RSS in MiB**
over 5 runs on Linux x86-64 with the 64 MiB prompt.

| Filter | `8ceeb6c` | [#25](https://github.com/Constantine3/rjaq/issues/25) |
|---|---:|---:|
| `.usage.total_tokens` | 20.894 / 2.062 | 20.382 / 2.062 |
| `.usage.total_tokens // 0` | 39.925 / 66.312 | 20.443 / 2.062 |
| `.usage.total_tokens // empty` | 40.649 / 66.312 | 20.224 / 2.062 |

The direct lookup with a 32 MiB nested prompt took 1.65% longer.
The largest slowdown among the [other controls](docs/ai-benchmarks.md#fixed-fields-with-defaults)
was 4.05% for a dynamic lookup.

### Nested fields in select

The [source build with #50](docs/ai-benchmarks.md#nested-fields-in-select)
can skip a 32 MiB string beside `.usage.total` even when a filter tests
another field first. With `.ok` set to `true`, the first query returned
`314` and the second emitted nothing. Both still validate the entire record.

Both builds report `0.14.0`. Cells show median **ms / peak RSS in MiB**
over 5 runs on Linux x86-64.

| Filter | `d4bc18e` | [#50](https://github.com/Constantine3/rjaq/issues/50) |
|---|---:|---:|
| `select(.ok) \| .usage.total` | 19.920 / 34.312 | 11.100 / 2.066 |
| `select(.ok == false) \| .usage.total` | 20.148 / 34.312 | 10.926 / 2.066 |

The largest slowdown among the general controls was 7.49% for
`reduce inputs`. The parenthesized sum took 3.24% longer.

### Fixed object paths

The [source build with #41](docs/ai-benchmarks.md#fixed-object-paths) reads
`usage.total` without storing a 32 MiB prompt beside it. With a pipe or
parentheses, peak RSS fell from **34.555 MiB to 2.305 MiB**. All four filters
returned `314`. This applies to ordinary JSON records and mandatory string keys.

Both builds report `0.14.0`. Each cell shows median **ms / peak RSS in MiB**
over 5 runs on Linux x86-64.

| Filter | `de9f908` | [#41](https://github.com/Constantine3/rjaq/issues/41) |
|---|---:|---:|
| `.usage.total` | 11.910 / 2.305 | 11.863 / 2.305 |
| `.usage \| .total` | 21.780 / 34.555 | 11.780 / 2.305 |
| `(.usage).total` | 21.631 / 34.555 | 12.011 / 2.305 |
| `.usage["total"]` | 11.962 / 2.305 | 11.548 / 2.305 |

The largest slowdowns in the [other measurements](docs/ai-benchmarks.md#fixed-object-paths)
were 2.34% for integer addition and 5.14% for a group count with an identity stage.

### Literal fields in materialized map

With 20,000 input rows, `.x.y` and `.x["y"]` now share one output
layout across rows. In [two reruns](docs/ai-benchmarks.md#literal-fields-in-materialized-map)
the bracket spelling took at most 1.015 times as long as the dot spelling.
The first run reached 1.582 times at 16 columns during a load change.
In all three runs, peak RSS for copy, dynamic lookup and update rose
from 2.066 to 2.355 MiB.

Both builds reported `0.14.0`. The table shows median **ms / peak RSS in
MiB** over 7 rounds in the last run on Linux x86-64.

| Columns and lookup | `24f93b4` | `7725dbc` |
|---|---:|---:|
| 16 `.x.y` | 33.092 / 40.895 | 29.626 / 40.961 |
| 16 `.x["y"]` | 218.584 / 58.273 | 29.145 / 40.961 |
| 32 `.x.y` | 62.395 / 67.695 | 45.147 / 67.758 |
| 32 `.x["y"]` | 493.660 / 101.879 | 45.268 / 67.703 |
| 33 `.x.y` | 172.299 / 143.762 | 46.838 / 71.582 |
| 33 `.x["y"]` | 546.472 / 143.184 | 46.760 / 71.582 |
| 64 `.x.y` | 293.364 / 213.242 | 74.299 / 116.922 |
| 64 `.x["y"]` | 1522.095 / 282.602 | 74.110 / 117.008 |

### Earlier results for 0.12.0

rjaq 0.12.0 processes the [retry](examples/ai/trace-latest.jq) and
[OpenTelemetry](examples/ai/otel.jq) summaries one run or trace at a time
with `-s --max-group-bytes 1048576`. The filters work unchanged.
On [2,048 traces](docs/ai-benchmarks.md#trace-count-and-trace-size), both
queries kept peak RSS below **6 MiB**. The table shows median peak RSS
over 3 runs on Linux x86-64 and the change in temporary bytes written.

| Query | 0.11.0 | 0.12.0 | Δ `spill_bytes` |
|---|---:|---:|---:|
| Retry summaries | 58.75 MiB | 4.82 MiB | +14.5% |
| Span links | 40.19 MiB | 5.82 MiB | +11.7% |

The 1 MiB allowance covers shared grouping buffers. A single large
trace can still increase RSS because the evaluator needs the current
group and its local arrays.

In a [two-version comparison](docs/ai-benchmarks.md#two-binary-comparison)
over 5 runs, nested distinct counts, nested arrays and three concurrent
statistics took **27.7%, 30.9% and 21.2% less time**. Output objects,
the pipeline fold and regrouping took 8.0%, 12.2% and 10.7% longer.

### Release benchmarks for 0.14.0

<!-- release-benchmark: historical -->
The [rjaq 0.14.0](docs/benchmarks/v0.14.0.jsonl) results below use the Linux
x86-64 release binary. The source builds above use different executables
even when they print the same version. The [release table](docs/ai-benchmarks.md#stable-releases)
covers 45 queries. The [log notes](docs/ai-benchmarks.md#measurement-log)
list sample counts, executable digests and CPU assignments.

On [2,048 traces](docs/ai-benchmarks.md#trace-scaling), rjaq
kept peak RSS below **6 MiB** for both queries with `-s --max-group-bytes 1048576`.
Time and peak RSS are medians of 3 runs on Linux x86-64.
A separate `--group-stats` run measured writes to temporary files.

| Query | ms | RSS (MiB) | `spill_bytes` |
|---|---:|---:|---:|
| [Retry summaries](examples/ai/trace-latest.jq) | 1,328.27 | 4.82 | 113,651,401 |
| [OpenTelemetry span links](examples/ai/otel.jq) | 505.71 | 5.82 | 43,475,106 |

The 1 MiB budget covers shared grouping buffers. rjaq processes retries
one run at a time and span links one trace at a time. A large group and
its local arrays can still raise RSS.

The [grouping and output benchmarks](docs/ai-benchmarks.md#nested-groups-and-output)
use the same budget for rjaq and default settings for jq and jaq.
The chart shows medians of 5 runs. Compared with 0.13.0, nested distinct
counts ran slower in the four-program comparison and faster in the
two-version control. See also [disk spill](docs/ai-benchmarks.md#disk-spill)
and the [1 GiB string tests](docs/ai-benchmarks.md#single-1-gib-string).

![Time and peak RSS for groups, pipelines and large outputs](docs/budget-benchmarks.svg)

<details>
<summary>Inspect grouping memory and disk use</summary>

Use `--group-stats` to send spill bytes, merge passes and memory peaks
to stderr as JSON. This small example uses a lower budget to trigger a spill.

```sh
rjaq -cs --max-group-bytes 1024 --group-stats 'group_by(.run_id) | map(length)' examples/ai/trace.jsonl
# [1,9]
```

The [guide](docs/guide.md) covers `--spill-dir`, `--no-spill`, `--max-groups`
and allocations outside the budget. Process RSS can exceed the limit.

</details>

<details>
<summary>Public SWE-smith and Berkeley BFCL data</summary>

The 3,013 [SWE-smith trajectories](https://huggingface.co/datasets/SWE-bench/SWE-smith-trajectories)
contain 182,865 messages. The chart also covers 200
[Berkeley BFCL tasks](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard).
It shows medians of 5 runs. Compare bars within each row.

![Time and peak RSS on SWE-smith and BFCL](docs/public-benchmarks.svg)

</details>

<details>
<summary>Trace filters, call IDs, model context and MCP tools</summary>

These charts show medians of 9 runs with default memory settings.
The first covers trace filters and span lookups. The second uses the
in-memory index for call IDs. The last starts with a `--stream` query,
which jaq 3.2.0 does not support.

![Time and peak RSS for trace filters and OpenTelemetry parent lookups](docs/trace-benchmarks.svg)

![Time and peak RSS for grouped call snapshots](docs/group-benchmarks.svg)

![Wall time and peak RSS across five AI workloads](docs/ai-benchmarks.svg)

</details>

[Full results, samples and reproduction steps](docs/ai-benchmarks.md)
also cover earlier versions and a 1 GiB prompt.

## Formal verification with Rattle

**100% Native Rattle** covers all interpreter code and native tests under [`src/`](src/).
It excludes [external tests and adapters](tests/), build scripts and dependencies.
The default build checks proofs for memory safety, bounds, arithmetic and function contracts.
For example, the [JSON cursor](src/cursor.rt) must stay inside its buffer for every advance.
[The guide](docs/guide.md) explains the checks and their limits. Filter compatibility still requires tests.

## Contributing and license

Start with the [contribution guide](CONTRIBUTING.md) and [code of conduct](CODE_OF_CONDUCT.md).
You can [report a bug or a compatibility difference](https://github.com/Constantine3/rjaq/issues/new/choose)
with a small synthetic example. [Report security concerns privately](SECURITY.md).

[Every pull request](.github/workflows/ci.yml) builds rjaq with proof checks and runs
native, CLI and differential tests. See the [guide](docs/guide.md) to run them locally.

rjaq is licensed under [MIT](LICENSE). The Rattle standard library and upstream
test materials retain their [own licenses](THIRD_PARTY_NOTICES.md).
