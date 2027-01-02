# rjaq roadmap

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq home">](../README.md)

## Highest priority · jq compatibility

[100% jq feature and syntax compatibility](compatibility.md#jq-compatibility-policy) governs every workstream.
Check [observed disagreements](semantics.md#checking-the-target) against official jq
and investigate [upstream bugs](compatibility.md#upstream-bugs) before adopting a rule.
[Project #812](https://github.com/Constantine3/rjaq/issues/812) uses a formal model as supporting evidence. New semantic proofs are paused until jq discrepancies are resolved. The default memory safety proof stays enabled.
The production proofs cover `.`, `empty`, ordered concatenation, pipes, `map` on finite arrays,
terminating nullary self-calls in tail position and ordinary `try … catch`.
The execution proofs cover serial evaluation on finite JSON input and single-field projection
with a constant default.
[Proof coverage of the model](semantics.md) is 9/12 (75.00%). The denominator covers 10 language rules and 2 execution strategies.
The `reduce` proof covers one callback. The old branching model differs from jq's last update rule.
The single-slot update proof remains in CI. It cannot establish jq's deferred deletions.
CI counts complete production proofs after AnTT and regression checks. [Function contracts · #547](https://github.com/Constantine3/rjaq/issues/547) are measured separately.

## Current release

[0.19.0 · Memory budgets for long logs · #267](https://github.com/Constantine3/rjaq/issues/267)
adds [`--max-row-bytes`](scripting.md#limit-the-size-of-a-csv-or-tsv-record) for logical CSV and TSV records.
Skipped columns count. The default stays unlimited. [`--from yaml-stream`](guide.md#read-yaml-before-the-pipe-closes)
can deliver complete documents before EOF.

Supported queries can count repeated keys in memory, share a grouping budget for conditional counts
or sum array lengths without retaining every item. [Release checks · #593](https://github.com/Constantine3/rjaq/issues/593)
cover file safety, diagnostics, numeric results and grouping limits.
[Upgrading from 0.18.0](scripting.md#discover-an-option-before-running-a-script) adds one name to `--capabilities`.

## Next release

The 0.20.0 beta plan focuses on [JSONL processing · #302](https://github.com/Constantine3/rjaq/issues/302).
Prioritize jq behavior, predictable memory and controlled output on local exports for agents and SREs.
Remove experimental workers and correct multi-file input, updates, errors, folds and recursion.
Until Rattle is production ready, use restricted offline environments only. Keep rjaq out of live request paths.

## Proposals

For [0.21.0 · Agent output limits · #564](https://github.com/Constantine3/rjaq/issues/564),
plan whole-result byte limits, string truncation, field summaries, line numbers,
reported bad rows, environment isolation and actionable errors.
Check 20 agent queries against jq on 300 MB of JSONL at ≤32 MiB peak RSS each.
Check high-cardinality grouping separately with a user budget and spill.

Prove that new fast paths preserve ordinary results, order and errors.
Expand streaming for filtered grouping, winners, first and last values and percentile projections.
Measure [field selection · #305](https://github.com/Constantine3/rjaq/issues/305) and buffered writes.
Track elapsed time, first-result latency and peak RSS for [file jobs](scripting.md#parallel-files).
Keep one core by default. Verify SIMD string scans against scalar cuts. Pilot no-network and failed-edit safety proofs.

## Formal verification

[PR #558](https://github.com/Constantine3/rjaq/pull/558) added a production contract inventory.
Required checks and release verification compare declarations against a reviewed baseline.
Retain the [tracked guarantees · #547](https://github.com/Constantine3/rjaq/issues/547)
and [tests that reject defects](development.md#review-rattle-contracts) for supported features.

## Contributing, checks and releases

Pick a task from the [open issues](https://github.com/Constantine3/rjaq/issues?q=is%3Aissue+is%3Aopen)
and follow the [contribution guide](../CONTRIBUTING.md). The latest commit must pass [`checks` and `core`](../.github/workflows/ci.yml).
See [upstream test coverage and replay instructions](../tests/upstream/README.md).
Follow the [code of conduct](../CODE_OF_CONDUCT.md) and
[report security issues privately](../SECURITY.md).
See the [MIT license](../LICENSE) and [third-party notices](../THIRD_PARTY_NOTICES.md).

Under the [version policy](releasing.md#choose-the-version), compatible fixes and local optimizations can ship as `0.x` patches.
New capabilities, resource guarantees and breaking changes require a minor release. [Check release readiness](releasing.md#decide-when-to-ship).
See the [changelog](../CHANGELOG.md) for upgrade notes,
[GitHub Releases](https://github.com/Constantine3/rjaq/releases) for downloads
and checksums, and the [comparison](stable-comparison.md) for timing and peak memory.
The [archive](ai-benchmarks.md) keeps earlier measurements and their test conditions.

## Long-term · Stability and support before 1.0

These goals can ship independently across 0.x releases. Open an issue when a change has a testable outcome.

- Define stable flags, output formats, exit statuses, diagnostic fields and
  memory limits. Link each guarantee to a test or example. Identify extensions
  and [differences from pinned jaq and jq](compatibility.md).
- Document compatibility changes, deprecations, maintenance releases, tested
  platforms, toolchain revisions and regression reporting.
- Keep the [development guide](development.md#formal-verification-with-rattle) explicit about which properties have proofs
  and which rely on tests. Measure bootstrap and proof times separately.

## Released milestones

Each heading links to its release notes. The
[original roadmap](https://github.com/Constantine3/rjaq/blob/a2b17535d960bd75c0a0a2071c7fb536d6c69963/docs/roadmap.md)
keeps the measurements, caveats and issue links under the same headings.

### [0.4.0 · Streaming summaries](https://github.com/Constantine3/rjaq/releases/tag/v0.4.0)

### [0.5.0 · Large strings and out-of-order traces](https://github.com/Constantine3/rjaq/releases/tag/v0.5.0)

### [0.6.0 · Large out-of-order groups](https://github.com/Constantine3/rjaq/releases/tag/v0.6.0)

### [0.7.0 · Spilling groups and looking up parents](https://github.com/Constantine3/rjaq/releases/tag/v0.7.0)

### [0.8.0 · Faster spills, nested groups and output](https://github.com/Constantine3/rjaq/releases/tag/v0.8.0)

### [0.9.0 · Trace filters and a shared grouping budget](https://github.com/Constantine3/rjaq/releases/tag/v0.9.0)

### [0.10.0 · Trace memory and later grouping stages](https://github.com/Constantine3/rjaq/releases/tag/v0.10.0)

### [0.11.0 · Token usage, MCP and repeated grouping](https://github.com/Constantine3/rjaq/releases/tag/v0.11.0)

### [0.12.0 · Nested groups and complex traces](https://github.com/Constantine3/rjaq/releases/tag/v0.12.0)

### [0.13.0 · Scripting and Linux release checks](https://github.com/Constantine3/rjaq/releases/tag/v0.13.0)

### [0.14.0 · Stream filters and JSON text sequences](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0)

### [0.15.0 · File safety and log queries](https://github.com/Constantine3/rjaq/releases/tag/v0.15.0)

### [0.15.1 · Wide objects in ordinary evaluation](https://github.com/Constantine3/rjaq/releases/tag/v0.15.1)

### [0.16.0 · Group memory, wide outputs and jq filters](https://github.com/Constantine3/rjaq/releases/tag/v0.16.0)

### [0.17.0 · Agent CLI reliability and query preflight](https://github.com/Constantine3/rjaq/releases/tag/v0.17.0)

### [0.18.0 · CLI option discovery and upgrade checks](https://github.com/Constantine3/rjaq/releases/tag/v0.18.0)

### [0.19.0 · Memory budgets for long logs](https://github.com/Constantine3/rjaq/releases/tag/v0.19.0)
