# rjaq roadmap

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq home">](../README.md)

English | [简体中文](roadmap.zh-CN.md)

## Proposals

These three proposals are open. Scope and release dates are undecided.

- [CLI upgrades · #119](https://github.com/Constantine3/rjaq/issues/119).
  Check which options an installed binary supports and whether an upgrade
  changes output bytes, files or exit status. The baseline is 0.17.0.
  `--capabilities` is on `main` and awaits a release decision.
- [Memory budgets · #267](https://github.com/Constantine3/rjaq/issues/267).
  Work is underway to read long records and count repeated keys within a
  predictable memory budget. The reader on `main` now distinguishes I/O
  failures from malformed input. Memory and spill measurements are still open.
- [Ordered JSONL processing · #302](https://github.com/Constantine3/rjaq/issues/302).
  The proposal starts with faster single-core field selection. Opt-in
  parallel processing would preserve output and error order. The default
  would stay serial.

## Contributing, checks and releases

Pick a task from the [open issues](https://github.com/Constantine3/rjaq/issues?q=is%3Aissue+is%3Aopen)
and follow the [contribution guide](../CONTRIBUTING.md). The latest commit
must pass [`checks` and `core`](../.github/workflows/ci.yml).
See [upstream test coverage and replay instructions](../tests/upstream/README.md).
Follow the [code of conduct](../CODE_OF_CONDUCT.md) and
[report security issues privately](../SECURITY.md).
See the [MIT license](../LICENSE) and [third-party notices](../THIRD_PARTY_NOTICES.md).

Each release needs evidence of a user-visible improvement.
See the [changelog](../CHANGELOG.md) for upgrade notes,
[GitHub Releases](https://github.com/Constantine3/rjaq/releases) for downloads
and checksums, and the [benchmarks](ai-benchmarks.md) for timing and peak memory.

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
