# rjaq roadmap

English | [简体中文](roadmap.zh-CN.md)

We are improving the CLI for agent tools and testing its behavior on
long traces and model logs. The [AI benchmarks](ai-benchmarks.md)
track elapsed time and peak resident memory (RSS).

The planned versions are tentative. Scope and timing depend on
correctness checks, measurements and Rattle support. Each release needs
a user-visible improvement with evidence in the release notes.

## Pull requests and releases

The [workflow](../.github/workflows/ci.yml) checks the dialect, bilingual
documentation, charts and release scripts on each pull request. Before
publishing a release, [verify the candidate locally](guide.md) with Rattle
proofs, native, CLI and differential tests, the [upstream suite](../tests/upstream/README.md)
and performance comparisons. Attach `verification.zip` to the release so
readers can compare timing, peak RSS, throughput and spill costs.

## 0.15.0 candidate · File safety and log queries

- [Protect inputs](../tests/agent_cli.py) by rejecting conflicts between
  `-i` and `-o` before the first replacement. Identify failed output paths
  and report the module and byte offset for filter syntax errors.
- Support `trimstr` and `totype`. The [compatibility notes](compatibility.md)
  describe the changes to dotfiles and file replacement.
- [Check streaming plans](../tests/planner.py) against ordinary evaluation.
  Keep [source measurements](ai-benchmarks.md#input-planner-integration)
  separate from the versioned [release comparison](ai-benchmarks.md#stable-releases).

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
- Measure bootstrap costs and document how to reuse the compiler. Revisit
  macOS and Linux ARM64 once a verified toolchain is available. Record
  build, proof, test and installation results before adding platform support.
- Once the project owner selects a license, add the approved text and
  document the policy in both languages.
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
