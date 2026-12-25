# rjaq roadmap

English | [简体中文](roadmap.zh-CN.md)

We are improving the CLI for agent tools and testing its behavior on
long traces and model logs. The [AI benchmarks](ai-benchmarks.md)
track elapsed time and peak resident memory (RSS).

## Release candidate

### 0.17.0 · Agent CLI reliability and query preflight

The [0.17.0 milestone](https://github.com/Constantine3/rjaq/milestone/7) lets agents check a query
before sending a long log, use an error code to identify a failure and inspect resource
use per file after a run. [Tracker #108](https://github.com/Constantine3/rjaq/issues/108)
records progress and evidence for each task. The release date is open.

| Work and priority | Direct prerequisites |
|---|---|
| [#109](https://github.com/Constantine3/rjaq/issues/109) · **P0** · Share static query and grouping limit checks across CLI modes | None |
| [#110](https://github.com/Constantine3/rjaq/issues/110) · **P0** · Validate queries with `--check` before reading data | #109 |
| [#111](https://github.com/Constantine3/rjaq/issues/111) · **P0** · Add stable error codes to `--json-errors` | #109 |
| [#112](https://github.com/Constantine3/rjaq/issues/112) · **P1** · Report input and output counts, group counts and the plan per file in `--group-stats` | #109 |
| [#113](https://github.com/Constantine3/rjaq/issues/113) · **P1** · Show the selected input plan as JSON with `--explain` | #110 |
| [#114](https://github.com/Constantine3/rjaq/issues/114) · **P1** · Prove planner eligibility and grouping limit checks with Rattle contracts | #109 |
| [#115](https://github.com/Constantine3/rjaq/issues/115) · **P1** · Check CLI compatibility and measure performance against 0.16.0 | #110, #111, #112, #113, #114 |
| [#116](https://github.com/Constantine3/rjaq/issues/116) · **P0** · Update bilingual documentation and verify the release | #115 |

Changes #109 through #114 have landed. The [integration tests and raw samples](ai-benchmarks.md#agent-cli-integration-on-bd1c4a1)
for #115 describe changes from 0.16.0. Follow #116 for the candidate,
installation rehearsal and checks after publication.

`--check` and `--explain` skip filter execution and leave input data unread.
Both may load filter files, modules and files
bound to variables.
A successful preflight cannot guarantee valid input or predict peak memory
or spill volume. Use `--group-stats` for runtime measurements.

See the [open issues](https://github.com/Constantine3/rjaq/issues?q=is%3Aissue+is%3Aopen)
for other proposals. Each release needs a user-visible improvement with
evidence in the release notes.

## Contributing, checks and releases

The [contribution guide](../CONTRIBUTING.md) covers reporting issues, running tests
and requesting review. Follow the [code of conduct](../CODE_OF_CONDUCT.md) and
[report security issues privately](../SECURITY.md). rjaq uses the [MIT license](../LICENSE).
See the [third-party notices](../THIRD_PARTY_NOTICES.md) for the library and test materials.

Pull requests to `main` must pass both [workflow jobs](../.github/workflows/ci.yml)
on the latest commit. A push cancels superseded runs on that PR only.
`checks` covers the dialect, bilingual documentation, charts, release scripts
and offline upgrade, benchmark and streaming harnesses.
`core` builds rjaq with a checksum-pinned Rattle compiler, compares the program
and test harness with their proof verdicts and runs native, CLI, streaming,
spill, differential and planner tests. Its 22 upgrade cases check one build
against independent expected results.

Before publishing a release, [verify the candidate locally](guide.md) with Rattle
proofs, native, CLI and differential tests, the [upstream suite](../tests/upstream/README.md)
and performance comparisons. Compare the previous release and candidate
executables separately and inspect the fresh `upgrade.json` report.
Attach `verification.zip` to the release so
readers can compare timing, peak RSS, throughput and spill costs.
The [changelog](../CHANGELOG.md) summarizes upgrade notes.
[GitHub Releases](https://github.com/Constantine3/rjaq/releases) lists downloads and checksums.

## Long-term · Stability and support before 1.0

These goals can ship independently across 0.x releases. Open an issue
when a specific change has a testable outcome.

- Define stable flags, output formats, exit statuses, diagnostic fields and
  memory limits. Link each guarantee to a test or example. Identify extensions
  and [differences from pinned jaq and jq](compatibility.md).
- Document compatibility changes, deprecations, maintenance releases, tested
  platforms, toolchain revisions and regression reporting in both languages.
- Extend Rattle contracts for parser state, field selection and aggregation.
  Keep the [guide](guide.md) explicit about which properties have proofs
  and which rely on tests.
- Measure bootstrap and proof times separately. Revisit
  macOS and Linux ARM64 once a verified toolchain is available. Record
  build, proof, test and installation results before adding platform support.
- Further ideas include incremental parsing for other input formats and
  REPL editing and completion.

## Released milestones

### 0.4.0 · Streaming summaries

- Count and sum records selected by a condition in JSON arrays and JSONL.
- Read several fields and compute multiple statistics in a single pass.
- Summarize traces by status, tool or run, retaining group keys and
  accumulators. Preserve the order and comparison rules of `group_by`.
- Compare with 0.3.0 and stable jq and jaq. Check malformed input, duplicate
  keys, empty selections, mixed group keys and failure ordering.

### 0.5.0 · Large strings and out-of-order traces

- Stream path and length queries over a 1 GiB string with less than 8 MiB
  peak RSS in the [scale check](../tests/stream_scale.py). Preserve full
  values when requested and validate unselected strings.
- Retain the latest snapshot per group with `max_by`, resolve retries and
  handle missing or repeated records. Bound the first streaming table
  with `--max-groups`. Ordered keys can avoid a separate lookup index.
- Ship [examples](../examples/ai/) for Claude, OpenAI and Codex token usage,
  OpenTelemetry spans and MCP tools. Compare 29 workloads with 0.4.0
  and stable jq and jaq.

### 0.6.0 · Large out-of-order groups

- Index positions once per distinct key. Keep integer IDs and integer
  snapshot pairs compact. Reuse the index buffer for the final ordering.
- Fold `add`, `sum` or `length` directly after a supported grouped `map`
  with `-s`. Preserve ties, mixed-key equality and error order.
- Compare 35 AI workloads against 0.5.0 and stable jq and jaq. The
  [scale check](../tests/group_scale.py) exercises 100,000, 1,000,000
  and 10,000,000 interleaved call IDs with a peak RSS budget.

### 0.7.0 · Spilling groups and looking up parents

- Budget the first supported `-s` grouping or distinct count with
  `--max-group-bytes`, `--spill-dir`, `--no-spill` and a global `--max-groups`
  across runs. Test stable merging, errors, failed writes and cleanup.
- Reuse a string index for OpenTelemetry parent lookups. Compare with 0.6.0
  and stable jq and jaq on synthetic logs and [public SWE-smith and BFCL data](ai-benchmarks.md#public-data).
- Compare default time and peak RSS against a 4 MiB sort buffer for
  200,000 and 1,000,000 keys in the [scale check](../tests/group_scale.py).

### 0.8.0 · Faster spills, nested groups and output

- Pack integer snapshots and forward encoded records during merges.
  Improve sorting and aggregation for sparse integers and string IDs.
  Skip final ordering when integer results can be summed exactly.
- Apply `--max-group-bytes` separately to each nested sort buffer and
  the final JSON buffer. Support arrays and terminal `.[]` output.
  Test failed writes, exit status and late projection failures.
- Compare with 0.7.0 and stable jq and jaq. Rerun SWE-smith, BFCL and
  synthetic traces. Add [nested and large result workloads](ai-benchmarks.md#nested-groups-and-output).

### 0.9.0 · Trace filters and a shared grouping budget

- Compile simple trace predicates once per input stream. Read projected
  fields in place and reuse adjacent compound keys for OpenTelemetry spans.
- Share `--max-group-bytes` across outer and nested sorts and staged JSON.
  Spill the largest sibling buffer first and test `--no-spill` at the shared limit.
- Compare 0.8.0 and stable jq and jaq on synthetic AI logs, SWE-smith,
  BFCL and [competing nested statistics](ai-benchmarks.md#nested-groups-and-output).

### 0.10.0 · Trace memory and later grouping stages

- Evaluate fixed projections directly after a trace predicate. Compare median
  peak RSS with 0.9.0 for simple and compound filters.
- Share `--max-group-bytes` across retained group state, merge buffers,
  supported later groups, folds, mapped fields, reverse traversal and output.
  Test simultaneous reservations, stable ties, wide keys and late errors.
- Add `--group-stats` for spill traffic, merge depth and memory peaks.
  Compare 7 [budgeted workloads](ai-benchmarks.md#nested-groups-and-output)
  and the public and synthetic suites with 0.9.0 and stable jq and jaq.

### 0.11.0 · Token usage, MCP and repeated grouping

- With `--max-group-bytes`, stream deduplicated snapshots through the
  [usage](../examples/ai/usage.jq) and [MCP](../examples/ai/mcp.jq) summaries.
  Track missing token counts, keep pending calls separate and count
  overlapping errors once per attempt.
- For a downstream `group_by(.) | map(length)` with few keys, count first
  and sort distinct keys. Charge the index to the shared budget and keep
  partial counts when switching to disk.
- [Issue #7](https://github.com/Constantine3/rjaq/issues/7) adds 1×, 4× and 16×
  [scale measurements](ai-benchmarks.md#streaming-summaries-and-repeated-grouping).
  At 16× with a 1 MiB grouping budget, both full queries reported
  `materialized=false` and median peak RSS below 5 MiB.

### 0.12.0 · Nested groups and complex traces

- [#8](https://github.com/Constantine3/rjaq/issues/8) shares projected integers across
  nested groups to reduce merge writes. Median peak RSS stayed below 16 MiB
  in all 7 [budget workloads](ai-benchmarks.md#nested-groups-and-output).
- Process [retries](../examples/ai/trace-latest.jq) by run and
  [OpenTelemetry spans](../examples/ai/otel.jq) by trace. The
  [scale tests](ai-benchmarks.md#trace-count-and-trace-size) vary trace
  count and individual trace size. One trace still needs a complete group.
- [#15](https://github.com/Constantine3/rjaq/issues/15) proves every month
  length and the Gregorian leap-year rule.

### 0.13.0 · Scripting and Linux release checks

- [CLI options (#9)](https://github.com/Constantine3/rjaq/issues/9) add typed positional
  arguments with `--jsonargs`, per-result flushing with `--unbuffered` and opt-in
  diagnostics with `--json-errors`. [Tests](../tests/agent_cli.py) cover pipes,
  grouped output, errors and mixed argument modes.
- [Release checks (#12)](https://github.com/Constantine3/rjaq/issues/12) compare
  two clean builds with the verified binary. The [dry run](../scripts/release.py)
  checks direct installation, a fresh Homebrew install and an upgrade.

### 0.14.0 · Stream filters and JSON text sequences

- [Stream filters (#10)](https://github.com/Constantine3/rjaq/issues/10) add
  `tostream`, `fromstream` and `truncate_stream` for rebuilding nonempty
  objects from a large array one row at a time.
- [JSON text sequences (#17)](https://github.com/Constantine3/rjaq/issues/17)
  add `--seq` to recover at the next record separator after a damaged text.
  [Tests](../tests/streaming.py) compare output, diagnostics and exit status
  with jq 1.8.2. See [compatibility notes](compatibility.md) for differences.

### 0.15.0 · File safety and log queries

- [Protect inputs](../tests/agent_cli.py) by rejecting conflicts between
  `-i` and `-o` before the first replacement. Identify failed output paths
  and report the module and byte offset for filter syntax errors.
- Support `trimstr` and `totype`. The [compatibility notes](compatibility.md)
  describe the changes to dotfiles and file replacement.
- [Check streaming plans](../tests/planner.py) against ordinary evaluation.
  Keep [source measurements](ai-benchmarks.md#input-planner-integration)
  separate from the versioned [release comparison](ai-benchmarks.md#stable-releases).

### 0.15.1 · Wide objects in ordinary evaluation

- [#98](https://github.com/Constantine3/rjaq/pull/98) fixes the stack overflow
  in [#104](https://github.com/Constantine3/rjaq/issues/104). The evaluator
  iterates over literal keys whose field expressions are known to produce
  one result. Computed keys and branching expressions still use recursion
  and can exhaust the stack.
- [CLI tests](../tests/agent_cli.py) compare complete output at 1,024 and
  2,048 columns after a pipe or a local identity filter, covering dot paths,
  mandatory quoted keys and fixed array indices. [Native tests](../src/tests.rt)
  check generator results, local overrides and error order.

### 0.16.0 · Group memory, wide outputs and jq filters

[0.16.0](https://github.com/Constantine3/rjaq/releases/tag/v0.16.0) follows
0.15.1 directly. It includes the work tentatively assigned to 0.15.2 and
0.15.3 and all the filter additions in the [review plan for #44](https://github.com/Constantine3/rjaq/issues/44#issuecomment-7990625790).

- Without a group budget, a change of type in a `min_by` or `max_by` result
  now affects storage for at most 256 groups
  ([#56](https://github.com/Constantine3/rjaq/issues/56), [PR #94](https://github.com/Constantine3/rjaq/pull/94)).
  The [group benchmarks](ai-benchmarks.md#mixed-winners-in-grouped-logs)
  compare sparse and dense type changes with an integer control.
- [Wide summaries](ai-benchmarks.md#wide-summary-objects) look up folds by
  output position ([#57](https://github.com/Constantine3/rjaq/issues/57), [PR #95](https://github.com/Constantine3/rjaq/pull/95)).
  Materialized `map` rows share a [fixed layout](ai-benchmarks.md#literal-fields-in-materialized-map)
  for dot and bracket paths ([#54](https://github.com/Constantine3/rjaq/issues/54), [PR #96](https://github.com/Constantine3/rjaq/pull/96)).
- Use `-a` or `--ascii-output` to escape non-ASCII characters in JSON
  ([#30](https://github.com/Constantine3/rjaq/issues/30), [PR #99](https://github.com/Constantine3/rjaq/pull/99)).
  `IN/1` and `IN/2` stop at the first match
  ([#31](https://github.com/Constantine3/rjaq/issues/31), [PR #97](https://github.com/Constantine3/rjaq/pull/97)).
  [CLI tests](../tests/agent_cli.py) compare output bytes and error order with jq 1.8.2.
- `builtins/0` lists [public signatures](../src/eval/calls.rt)
  ([#65](https://github.com/Constantine3/rjaq/issues/65), [PR #103](https://github.com/Constantine3/rjaq/pull/103)).
  Build a lookup object with `INDEX` ([#32](https://github.com/Constantine3/rjaq/issues/32), [PR #100](https://github.com/Constantine3/rjaq/pull/100))
  and match rows with `JOIN` ([#33](https://github.com/Constantine3/rjaq/issues/33), [PR #101](https://github.com/Constantine3/rjaq/pull/101)).
  Choose a formatter at runtime with `format/1`
  ([#66](https://github.com/Constantine3/rjaq/issues/66), [PR #102](https://github.com/Constantine3/rjaq/pull/102)).
  The [guide](guide.md) explains how embedded NULs in formatted text differ from jq.
