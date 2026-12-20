# rjaq roadmap

The priority is to answer common questions about agent traces and model
contexts without retaining payloads that the query will never read. The
[AI benchmarks](ai-benchmarks.md) track time and peak resident memory.
The milestones below describe priorities. Timing depends on correctness
checks, measurements and support in the Rattle toolchain.

## 0.4.0 · Streaming summaries

- Count and sum records selected by a condition in JSON arrays and JSONL.
- Read several fields and compute multiple statistics in a single pass.
- Summarize traces by status, tool or run, retaining group keys and
  accumulators. Preserve the order and comparison rules of `group_by`.
- Compare with 0.3.0 and stable jq and jaq. Check malformed input, duplicate
  keys, empty selections, mixed group keys and failure ordering.

## 0.5.0 · Large strings and out-of-order traces

- Stream path and length queries over a 1 GiB string with less than 8 MiB
  peak RSS in the [scale check](../tests/stream_scale.py). Preserve full
  values when requested and validate unselected strings.
- Retain the latest snapshot per group with `max_by`, resolve retries and
  handle missing or repeated records. Bound the first streaming table
  with `--max-groups`. Ordered keys can avoid a separate lookup index.
- Ship [examples](../examples/ai/) for Claude, OpenAI and Codex token usage,
  OpenTelemetry spans and MCP tools. Compare 29 workloads with 0.4.0
  and stable jq and jaq.

## 0.6.0 · Large out-of-order groups

- Index positions once per distinct key. Keep integer IDs and integer
  snapshot pairs compact. Reuse the index buffer for the final ordering.
- Fold `add`, `sum` or `length` directly after a supported grouped `map`
  with `-s`. Preserve ties, mixed-key equality and error order.
- Compare 35 AI workloads against 0.5.0 and stable jq and jaq. The
  [scale check](../tests/group_scale.py) exercises 100,000, 1,000,000
  and 10,000,000 interleaved call IDs with a peak RSS budget.

## 0.7.0 · Spilling groups and looking up parents

- Budget the first supported `-s` grouping or distinct count with
  `--max-group-bytes`, `--spill-dir`, `--no-spill` and a global `--max-groups`
  across runs. Test stable merging, errors, failed writes and cleanup.
- Reuse a string index for OpenTelemetry parent lookups. Compare with 0.6.0
  and stable jq and jaq on synthetic logs and [public SWE-smith and BFCL data](ai-benchmarks.md#public-data).
- Compare default time and peak RSS against a 4 MiB sort buffer for
  200,000 and 1,000,000 keys in the [scale check](../tests/group_scale.py).

## 0.8.0 · Faster spills, nested groups and output

- Pack integer snapshots and forward encoded records during merges.
  Improve sorting and aggregation for sparse integers and string IDs.
  Skip final ordering when integer results can be summed exactly.
- Apply `--max-group-bytes` separately to each nested sort buffer and
  the final JSON buffer. Support arrays and terminal `.[]` output.
  Test failed writes, exit status and late projection failures.
- Compare with 0.7.0 and stable jq and jaq. Rerun SWE-smith, BFCL and
  synthetic traces. Add [nested and large result workloads](ai-benchmarks.md#nested-groups-and-output).

## 0.9.0 · Trace filters and a shared grouping budget

- Compile simple trace predicates once per input stream. Read projected
  fields in place and reuse adjacent compound keys for OpenTelemetry spans.
- Share `--max-group-bytes` across outer and nested sorts and staged JSON.
  Spill the largest sibling buffer first and test `--no-spill` at the shared limit.
- Compare 0.8.0 and stable jq and jaq on synthetic AI logs, SWE-smith,
  BFCL and [competing nested statistics](ai-benchmarks.md#nested-groups-and-output).

## 0.10.0 · Trace memory and later grouping stages

- Evaluate fixed projections directly after a trace predicate. Compare median
  peak RSS with 0.9.0 for simple and compound filters.
- Share `--max-group-bytes` across retained group state, merge buffers,
  supported later groups, folds, mapped fields, reverse traversal and output.
  Test simultaneous reservations, stable ties, wide keys and late errors.
- Add `--group-stats` for spill traffic, merge depth and memory peaks.
  Compare 7 [budgeted workloads](ai-benchmarks.md#nested-groups-and-output)
  and the public and synthetic suites with 0.9.0 and stable jq and jaq.

## Next · Reduce repeated grouping work

- Avoid sorting an entire second time for small sets of repeated keys.
  Track spill bytes, elapsed time and peak RSS on the same fixtures.
- Reduce merge overhead in nested arrays. Extend streaming to more filters
  that currently need a complete array. Use `materialized` to check coverage.

## Ongoing · Reliability and releases

- Run dialect, bilingual documentation, Rattle proof and compatibility
  checks in CI. Keep the large builds and performance runs on suitable
  dedicated workers.
- Publish reproducible release assets and checksums, update the Homebrew
  formula and validate both clean installs and upgrades automatically.
- Move more seeded differential cases into the repository. Track peak
  memory and throughput over releases. Extend contracts for parser state,
  field selection and aggregate invariants.
- Document the project license once the owner selects the terms.

## Later · CLI goals and the path to 1.0

- Evaluate `fromstream`, `tostream`, `truncate_stream`, `--jsonargs`, `--seq`
  and `--unbuffered`. Document intentional jq and jaq differences.
- Explore machine-readable diagnostics, incremental parsing for other
  input formats, and REPL editing and completion.
- Follow Rattle releases, reduce bootstrap costs and revisit macOS and
  Linux ARM64 when the verified toolchain supports them.
- Before 1.0, define a stable CLI, compatibility commitments and a
  maintenance policy.
