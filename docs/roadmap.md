# rjaq roadmap

English | [简体中文](roadmap.zh-CN.md)

Our next goal is to summarize long agent traces and model logs without
retaining every intermediate result. The [AI benchmarks](ai-benchmarks.md)
track elapsed time and peak resident memory (RSS).

The planned versions are tentative. Scope and timing depend on
correctness checks, measurements and Rattle support. Each release needs
a user-visible improvement with evidence in the release notes.

## 0.12.0 · Nested groups and complex traces (P1)

- [Reduce merge costs in #8](https://github.com/Constantine3/rjaq/issues/8)
  for nested arrays, distinct counts and concurrent statistics. The
  [source build measurements](ai-benchmarks.md#nested-groups-and-trace-joins)
  cover time, spill bytes and merge passes for all 7 budget workloads. Keep
  median peak RSS below 16 MiB for each workload.
- Extend the scale checks to [retries](../examples/ai/trace-latest.jq) and
  [OpenTelemetry spans](../examples/ai/otel.jq). Vary trace count and
  individual trace size separately. Process completed traces incrementally
  and check final failures, pending calls, missing parents and edge order.

## Ongoing · CI and release automation (P1)

- Set up [continuous integration (#11)](https://github.com/Constantine3/rjaq/issues/11)
  to check the dialect, bilingual documentation and charts on pull requests.
  Check in seeded differential tests. Run Rattle proofs, native tests,
  [upstream compatibility checks](../tests/upstream/README.md) and performance
  comparisons on dedicated workers. Track peak RSS and throughput over releases.
- Automate [Linux x86-64 releases (#12)](https://github.com/Constantine3/rjaq/issues/12)
  with reproducible binaries, checksums and updates to the [Homebrew formula](../Formula/rjaq.rb).
  Match the tag to `--version` and verify both clean installs and upgrades.

## 0.13.0 · CLI options for agents (P2)

- Evaluate [structured diagnostics and CLI options (#9)](https://github.com/Constantine3/rjaq/issues/9).
  Test opt-in diagnostics alongside `--unbuffered` and `--jsonargs`. Check output before the input
  pipe closes, typed positional arguments and interactions with `--group-stats`.
  Preserve default output, diagnostics and exit codes.

## 0.14.0 · jq streaming compatibility (P2)

- Evaluate [jq stream filters and JSON text sequences (#10)](https://github.com/Constantine3/rjaq/issues/10).
  Test `fromstream`, `tostream`, `truncate_stream` and `--seq` for event ordering, round trips,
  malformed records and recovery. Document supported behavior and intentional
  differences from jq and jaq in the [compatibility notes](compatibility.md).

## Before 1.0 · Stability and support (P2)

- Define [CLI stability and maintenance policies (#13)](https://github.com/Constantine3/rjaq/issues/13),
  including compatibility commitments. Document the license once the
  project owner selects the terms.
- Extend Rattle contracts for parser state, field selection and aggregation.
  Reduce bootstrap costs and revisit macOS and Linux ARM64 when a verified
  toolchain is available.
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
