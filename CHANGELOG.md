# rjaq changelog

[<img src="docs/rjaq-logo.png" width="92" align="right" alt="rjaq home">](README.md)

English | [简体中文](CHANGELOG.zh-CN.md)

Check `rjaq --version` before upgrading. Each version links to its original
notes on [GitHub Releases](https://github.com/Constantine3/rjaq/releases),
where you can download the binaries and checksums. Dates are in UTC.

## Unreleased

- XML input and `fromxml` reject duplicate attribute names on one element.
  This prevents an edit from silently keeping only the last value, as jaq
  currently does. Different elements can still reuse an attribute name.
- CLI exports with `--to toml` now reject integers outside the signed
  64-bit range and decimals that overflow binary64, preserving existing
  files on failed `-o` or `-i` writes. Explicit TOML `inf` and `nan` still
  work. Scripts using `totoml` can still catch range errors at `fromtoml`.
- TSV input preserves a final unpaired backslash when the last record has no
  newline, keeping the field's bytes and string type during file edits.
- YAML keeps an attached `#` in plain strings, so keys such as `+1#x` and
  `+1#y` survive a read or an in-place edit. In `12 # note` the space
  still separates the number from the comment.
- With `--json-errors`, a failed `--rawfile` or `--slurpfile` binding
  now reports its original path in `file`, including for invalid JSON.
- Run `--capabilities` alone on a development build to list long options as JSON.
  Combining it with another option or a filter returns 2. See the
  [script example and fallback for older builds](docs/scripting.md).
- XML output writes a literal `<` in attribute values as `&lt;` and keeps
  existing entity references intact. Reading the attribute preserves `&lt;`.
- With `--json-errors`, catching an input error now discards its location
  and `invalid_input` code. A later evaluation error with the same message
  keeps its own category.
- `--help` now explains that `-n` runs once per file and `-s` keeps a TOML
  document as an object. Input handling is unchanged.
- Compare option inventories across builds with the same version using
  [`tests/upgrade.py --discovery`](docs/scripting.md). The first inventory
  counts as one addition. Losing an option fails the comparison.
- Record read failures now return 2 with category `io` for CSV, TSV, logfmt,
  CBOR and reads through `input` or `inputs`. Malformed records still return 5.
  See the [upgrade check](docs/scripting.md).
- A failed `input` or `inputs` while choosing a path with `//` now stops
  the edit. This prevents an empty replacement after an uncaught read
  error in `path`, `=` or `|=`. See the [upgrade notes](docs/scripting.md).
- If the first `input` in `reduce` or `foreach` fails, an empty initializer
  no longer hides the error. This protects files edited with `-i` or `-o`.
- XML round trips preserve quoted `SYSTEM` and `PUBLIC` identifiers.
  The `doctype.external` string now includes the quotes. Supply them in
  [constructed values](docs/guide.md) too. Unquoted identifiers fail on output.
- XML reads keep the full `DOCTYPE` internal subset when a comment, processing
  instruction or quoted declaration contains `]` or `]>`. Earlier builds
  could return a truncated first node and fail to read the following root.
- [Release verification](docs/guide.md) now checks the option counts and
  digests in `upgrade.json` when sealing and repacking later candidates.
  The 0.17.0 archive keeps its original 22 cases.
- [Installation checks](docs/guide.md) verify the option inventory after a
  direct install, a fresh Homebrew install and each step of an upgrade.
  A failed replay clears the local rehearsal receipt.
- For syntax errors in imported module headers, `--json-errors` reports
  the failing module in `file` and its full-source UTF-8 offset in `byte`.
- YAML output quotes keys and strings containing U+FEFF so a data character
  cannot be mistaken for a byte order mark or expose a document marker.
- YAML output now escapes U+0080–U+0084, U+0086–U+009F, U+FFFE and U+FFFF
  in keys and strings, including text that already needs quotes. Other YAML
  readers can now read these values after an export or in-place edit.
- YAML output with `--indent 0` uses flow style to keep nested mappings
  and sequences intact, including when the output filename selects YAML.
- With `--seq --stream`, `fromstream(inputs)` and the [row filter](docs/guide.md)
  drop unfinished values on recovery so fields from damaged records cannot
  change the next result or its exit status.
- YAML reads a mapping or sequence following a standalone root anchor as
  a collection. An identity edit now preserves its structure.
- The documentation now uses the rjaq logo. All [benchmark charts](docs/ai-benchmarks.md#stable-releases)
  highlight rjaq in terracotta and label each tool's measurements in light and dark modes.

## [v0.17.0](https://github.com/Constantine3/rjaq/releases/tag/v0.17.0) · 2026-12-25

- Use `--check` to validate a query and `--explain` to inspect the selected
  input plan before connecting a producer. Both may read filter files,
  modules and bindings. They cannot predict data errors or peak memory.
- `--json-errors` adds 7 [diagnostic codes](docs/guide.md). Per-file
  `--group-stats` now reports the plan, inputs, first-stage groups and
  output values. Keep accepting missing fields from 0.16.0. See the
  [upgrade examples](docs/scripting.md) and [CLI tests](tests/agent_cli.py).
- [Planner contracts](src/planner.rt) check eligibility and rejection of
  unsupported limits given the recognized first stage. Pipeline recognition,
  actual disk usage and results on arbitrary data remain outside that proof.

The [Agent CLI comparison and raw samples](docs/ai-benchmarks.md#agent-cli-integration-on-bd1c4a1)
cover development build `bd1c4a1` and the Linux x86-64 release. Both print
`rjaq 0.16.0`. The measurements come from one host.

- Across 6 general queries, the development build took 0.02% to 8.90% longer
  at the median. Peak RSS increased by at most 0.113 MiB.
- On that build, enabling `--group-stats` added 0.231 ms to the median
  in-memory run and reduced the median by 0.506 ms when spilling to disk.

## [v0.16.0](https://github.com/Constantine3/rjaq/releases/tag/v0.16.0) · 2026-12-25

Upgrade directly from v0.15.1. This release combines the grouping and wide
output improvements with new jq filters and ASCII output.

### Filters and output

- Use `builtins` to list available `name/arity` signatures. `IN/1` and `IN/2`
  stop at the first match and propagate errors reached before it.
- `INDEX` converts keys to strings and keeps the last row for each key.
  `JOIN` requires string keys, so use `tostring` for numeric IDs. `JOIN/2`
  collects results in an array. `JOIN/3` and `JOIN/4` stream results.
- `format(name)` selects a formatter at runtime. The `html`, `sh` and `csv`
  formatters preserve embedded NULs. jq 1.8.2 replaces them with the two
  characters `\0`.
- `-a` or `--ascii-output` escapes non-ASCII characters in JSON keys and
  strings. Strings stay quoted even with `-r` or `-j`. Only JSON, `raw`
  and `raw0` output are supported with this flag. See the
  [guide](docs/guide.md) and [CLI tests](tests/agent_cli.py).

### Grouping and wide outputs

- Without a group budget, a non-integer result in grouped `min_by` or
  `max_by` now changes storage for [at most 256 groups](docs/ai-benchmarks.md#mixed-winners-in-grouped-logs).
  This saves memory when exceptions are rare. Dense decimal data can take longer.
- [Wide summaries](docs/ai-benchmarks.md#wide-summary-objects) now look up
  aggregates by output position. In a [materialized `map`](docs/ai-benchmarks.md#literal-fields-in-materialized-map),
  fixed paths such as `.x.y` and `.x["y"]` share the same optimized projection.

The [44-query upgrade comparison](docs/ai-benchmarks.md#upgrade-measurements-for-group-and-projection-queries)
found identical output from both Linux x86-64 releases. Compared with v0.15.1, median results over 7 runs showed these changes.

- With 400,000 groups and one decimal winner, peak RSS fell from 45.602 to
  18.164 MiB. With integers only, time rose 2.1% and peak RSS rose 0.3%.
- Repeating a length calculation across 2,048 fields took 78.7% less time.
  Reading 64 fields with bracket paths took 79.8% less time. At 16 and 32
  fields, peak RSS rose by up to 0.3%. Dynamic lookup took 2.7% longer.

### Project and distribution

- rjaq now ships under the [MIT license](LICENSE). `verification.zip`
  includes the license and [third-party notices](THIRD_PARTY_NOTICES.md).
- Added a [contribution guide](CONTRIBUTING.md), [issue forms](https://github.com/Constantine3/rjaq/issues/new/choose)
  and [private reporting instructions](SECURITY.md) for security concerns.
- [Pull requests](.github/workflows/ci.yml) must pass `checks` and `core`
  before merging into `main`. These jobs build rjaq with Rattle proof checks
  and run native, CLI, streaming and differential tests.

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
- With `--json-errors`, output failures identify the destination and filter syntax errors in
  imported modules include the module path and byte offset.

### Streaming log queries

These changes shipped in v0.15.0. The [development builds](docs/ai-benchmarks.md#input-planner-integration)
used for the measurements still printed `0.14.0`.

- [Fixed paths](docs/ai-benchmarks.md#fixed-object-paths), [fields with defaults](docs/ai-benchmarks.md#fixed-fields-with-defaults)
  and [nested fields in `select`](docs/ai-benchmarks.md#nested-fields-in-select) can skip large prompt values.
  With a 32 MiB prompt, the nested selection used 2.066 MiB peak RSS, down from 34.312 MiB.
  The `reduce inputs` control took 7.49% longer.
- [Array sums](docs/ai-benchmarks.md#streaming-map-and-add) can stream through parentheses or an identity step.
  [Summing optional counters](docs/ai-benchmarks.md#summing-optional-counters) across 65,536 JSONL records
  used 4.602 MiB peak RSS, down from 93.844 MiB. Integer addition took 2.18% longer in the control.
- [Counting distinct groups](docs/ai-benchmarks.md#counting-distinct-groups) with an identity step
  used 6.094 MiB peak RSS for 200,000 rows. General controls took 0.52% to 7.16% longer.
  [Explicit group limits](docs/ai-benchmarks.md#explicit-group-limits) still require a supported filter shape.

## Earlier releases

### 2026-12-23

- [v0.14.0](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0) added `tostream`, `fromstream`, `truncate_stream` and JSON text sequences with `--seq`.
  The [release benchmarks](docs/ai-benchmarks.md#stable-releases) cover 45 queries against jq and jaq.
- [v0.13.0](https://github.com/Constantine3/rjaq/releases/tag/v0.13.0) added `--jsonargs`, `--unbuffered` and `--json-errors` for scripts.
- [v0.12.0](https://github.com/Constantine3/rjaq/releases/tag/v0.12.0) reduced nested group writes and processed retries by run and spans by trace.
  On [2,048 traces](docs/ai-benchmarks.md#trace-count-and-trace-size), peak RSS fell below 6 MiB for both queries.
  Temporary writes rose 14.5% for retries and 11.7% for span links.
  [Nested counts sped up, while regrouping slowed down](docs/ai-benchmarks.md#two-binary-comparison).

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
