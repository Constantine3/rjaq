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

## Next · Large values and richer traces

- Avoid building a single huge string when an event filter only needs
  its path or length. Preserve complete values for observable events.
- Track the latest snapshot per run, span, call and attempt for unordered
  logs. Keep retries and duplicate snapshots distinct. Explore bounded
  memory for high-cardinality grouping and spill to disk.
- Extend examples and benchmarks to model-provider logs, OpenTelemetry
  spans and MCP tool traffic. Include out-of-order and partial records.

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

## Later · CLI compatibility and platforms

- Evaluate `fromstream`, `tostream`, `truncate_stream`, `--jsonargs`, `--seq`
  and `--unbuffered`. Document intentional jq and jaq differences.
- Explore machine-readable diagnostics, incremental parsing for other
  input formats, and REPL editing and completion.
- Follow Rattle releases, reduce bootstrap costs and revisit macOS and
  Linux ARM64 when the verified toolchain supports them.
- Before 1.0, define a stable CLI, compatibility commitments and a
  maintenance policy.
