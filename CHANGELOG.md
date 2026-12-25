# rjaq changelog

English | [简体中文](CHANGELOG.zh-CN.md)

Check `rjaq --version` before upgrading. Each version links to its original
notes on [GitHub Releases](https://github.com/Constantine3/rjaq/releases),
where you can download the binaries and checksums. Dates are in UTC.

## Unreleased

- Added the [MIT license](LICENSE) to the repository. Future releases will
  include the license and [third-party notices](THIRD_PARTY_NOTICES.md) in `verification.zip`.
- Added a [contribution guide](CONTRIBUTING.md), [issue forms](https://github.com/Constantine3/rjaq/issues/new/choose)
  and [private reporting instructions](SECURITY.md) for security concerns.
- [Pull requests](.github/workflows/ci.yml) now build rjaq with Rattle proof
  checks and run native, CLI and differential tests.

## [v0.15.1](https://github.com/Constantine3/rjaq/releases/tag/v0.15.1) · 2026-12-25

- **Upgrade from v0.15.0 if you generate wide objects.** After a pipe or a
  local identity filter, constructing thousands of fields could exhaust
  the stack and exit without output. [#98](https://github.com/Constantine3/rjaq/pull/98)
  fixes this for literal keys with recognized single-result expressions.
- [Regression tests](tests/agent_cli.py) cover 1,024 and 2,048 fields.
  Computed keys and expressions that produce multiple results still use recursion.

## [v0.15.0](https://github.com/Constantine3/rjaq/releases/tag/v0.15.0) · 2026-12-25

- **On v0.14.0, use `-i` alone for in-place edits.** Combining it with `-o`
  could empty an input file named as the output. On a path conflict, v0.15.0
  exits with status 2 before rewriting any file. A later write failure still
  leaves earlier replacements in place.
- Added `trimstr` and `totype`. An output file named exactly `.csv` now defaults
  to JSON. A name like `.data.csv` still selects CSV.
- More log queries can stream fixed paths and sums. With `--json-errors`,
  output failures identify the destination and filter syntax errors in
  imported modules include the module path and byte offset.

## Earlier releases

### 2026-12-23

- [v0.14.0](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0) added `tostream`, `fromstream`, `truncate_stream` and JSON text sequences with `--seq`.
- [v0.13.0](https://github.com/Constantine3/rjaq/releases/tag/v0.13.0) added `--jsonargs`, `--unbuffered` and `--json-errors` for scripts.
- [v0.12.0](https://github.com/Constantine3/rjaq/releases/tag/v0.12.0) reduced nested group writes and processed retries by run and spans by trace.

### 2026-12-20

- [v0.11.0](https://github.com/Constantine3/rjaq/releases/tag/v0.11.0) streamed token usage and MCP summaries under a grouping budget.
- [v0.10.0](https://github.com/Constantine3/rjaq/releases/tag/v0.10.0) extended the budget to later grouping stages and added `--group-stats`.
- [v0.9.0](https://github.com/Constantine3/rjaq/releases/tag/v0.9.0) shared a budget across nested sorts and buffered JSON output.
- [v0.8.0](https://github.com/Constantine3/rjaq/releases/tag/v0.8.0) sped up disk merges and added separate limits for nested groups and output.
- [v0.7.0](https://github.com/Constantine3/rjaq/releases/tag/v0.7.0) added `--max-group-bytes`, `--spill-dir` and `--no-spill`.
- [v0.6.0](https://github.com/Constantine3/rjaq/releases/tag/v0.6.0) compacted group indexes for out-of-order snapshots.
- [v0.5.0](https://github.com/Constantine3/rjaq/releases/tag/v0.5.0) streamed long strings and grouped `max_by` and `min_by` queries.
- [v0.4.0](https://github.com/Constantine3/rjaq/releases/tag/v0.4.0) combined multiple statistics over an array in one pass.
- [v0.3.0](https://github.com/Constantine3/rjaq/releases/tag/v0.3.0) let fixed projections after `select` read just the predicate and output fields.
- [v0.2.0](https://github.com/Constantine3/rjaq/releases/tag/v0.2.0) added `sum` and incremental aggregation for arrays and JSONL.
- [v0.1.0](https://github.com/Constantine3/rjaq/releases/tag/v0.1.0) shipped the first prebuilt Linux x86-64 executable.
