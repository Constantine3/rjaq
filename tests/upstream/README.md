# Run jaq integration tests through rjaq

The driver exports [jaq at 6ff4cef](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc)
into a temporary directory and compiles the adapters there. Rust is a test
dependency. Each case runs a copy of the selected executable. The driver
returns a nonzero exit code for any failure or change to the test inventory.
See the [driver](run.py) and [jaq license](../../docs/licenses/jaq-MIT.txt).

Use Linux with Python 3.9+, Git, tar, GNU timeout and rustup. From
the repository root, after building rjaq, run

```sh
rustup toolchain install nightly-2026-08-15
./scripts/test-upstream.sh ./bazel-bin/rjaq
```

The driver caches a Git repository and Cargo artifacts under
`out/upstream/`. Pass `--source /path/to/jaq` to use a local Git checkout
containing the pinned commit. Set `CARGO_TARGET_DIR` to move the build cache.
The candidate has a 10-second timeout per invocation and a 16 MiB limit per
regular output file. Use `--timeout SECONDS` for a different timeout.

## Manual and shell examples

The extra 575 examples use the upstream `docs/Makefile` input order,
`snippets.jq`, `jq-tests.jq` and the upstream `Tests` iterator. The
driver verifies the resulting corpus against a pinned SHA-256. By default it
builds the pinned reference for generation. A prebuilt reference can be
supplied with `--reference /path/to/jaq`.

```sh
cargo +nightly-2026-08-15 install jotdown@0.10.0 --features=cli --locked
./scripts/test-upstream.sh ./bazel-bin/rjaq --docs --manual --shell --units --cargo-tests
./scripts/test-upstream.sh ./bazel-bin/rjaq --units \
  --manual-tests out/upstream/manual.tests --shell-tests out/upstream/shell.tests
```

The last invocation reuses the generated examples. For the complete
replay including the candidate’s own test-file parser, run
`python3 scripts/ci-upstream.py`.

The optional `--shell` flag runs 96 reviewed commands from the manual via
`sh` in the temporary working directory. It needs standard Unix programs
in `/usr/bin` or `/bin`, including `yes`, `cat`, `date`, `seq`, `touch` and
`rm`. A private directory at the start of `PATH` supplies the selected
executable as `jaq`. Both `--shell` and `--shell-tests` check the exact input
SHA-256 before parsing it with upstream `shelltest.rs --highlight`. The
commands and expected lines come from that parser. Both the Makefile's
shelltest and the per-case replay use Bash as `sh` on a private PATH so
`echo` preserves literal backslashes in the reviewed logfmt input. The driver merges
standard output and error as the upstream checker does, and requires a
successful exit. Shell examples run with a 1 GiB address space limit per
process because two examples stream unbounded input from `yes`.

## Original Makefile

Use `--docs` to exercise the complete upstream documentation build with the
pinned jaq control. This requires GNU Make, sed, standard Unix utilities and
jotdown 0.10.0. The driver runs the unmodified `docs/Makefile` in the
fresh export before installing any test adapters.

```sh
./scripts/test-upstream.sh ./bazel-bin/rjaq --docs
```

The control generates `snippets.json` from XHTML. Both programs must extract
the full digest-pinned manual and shell corpora. The driver then runs
`make -k all` with the control. This builds `MANUAL.xhtml`
and `jaq.1`, executes the control's `--run-tests` and the upstream
shell runner, and checks internal links. Both documents must be nonempty,
579 filter examples and 100 shell commands must pass, and the link check
must return `[]`. Each Make invocation has a ten-minute timeout.

The Makefile is an independent check outside the JSON Lines counts. Add
`--manual --shell` for individual example results. These options use
reference-generated inputs for comparison and count each retained example
once. The driver verifies both the raw and retained SHA-256 values before
running examples. It removes only the numbered blocks listed in [run.py](run.py)
for retired formats. The generated replay files contain the retained cases.

## What the report measures

| Candidate checks | Cases | Groups |
| --- | ---: | ---: |
| Default integration tests | 652 | 370 |
| Additional `--manual` examples | 575 | 575 |
| Additional `--shell` commands | 96 | 96 |
| Additional `--units` CLI probes | 133 | 23 |
| Total with all three options | 1,456 | 1,064 |

Every case in a group must pass for the group to pass.
The JSON Lines report at `out/upstream/results.jsonl` records one case
per row, with the upstream revision, candidate SHA-256, suite, test,
case number, result and diagnostic details. Override it with `--report PATH`.
The [CI verifier](../../scripts/ci-upstream.py) uses a fresh report and
checks the [pinned inventory](inventory.py) and candidate digest before
replaying a copy of the manual with `--run-tests`. In cases 105 and 106,
that copy puts each expected boolean on a separate line. The source joins
three booleans without whitespace. The adapter checks the filter, input
and exact concatenation of the expected values before adding separators.
It never reads the candidate's output to make this change.

The pinned jaq source supplies the cases. Where expectations conflict,
[the adapter](oracles.py) checks the original filter and input, records
`jaq_match`, and requires the exact status, stdout and stderr from one
of [121 pinned jq controls](../jq/cases.jsonl) or the
[eight extension cases](extensions.jsonl). Three of them combine jq's
Unicode behavior with `tobytes`, YAML or TOML. The CLI tests compare
malformed UTF-8 against jq and the pinned `implode` probes cover negative
and out-of-range code points. The `format_urid_invalid` case
uses the jaq-only `tobytes`. Its expected failure is checked separately
against jq on `"%FF" | @urid` in `probe.urid/byte`.
Shell tests retain their merged
output stream. The jq controls use a final newline to avoid the
[line-zero bug](../../docs/compatibility.md#upstream-bugs). The jaq bridge
still sends the original input. Failing a control or unexpectedly
matching the superseded result fails the suite.

The replay copy keeps all 575 cases in order. For 19 runtime errors
it checks the catch value and any preceding output. Four internal
infinities keep their original expectations because `--run-tests` compares
values before JSON serialization. The CLI comparison separately checks the
serialized numbers. The source manual and its digest remain unchanged.

- The original filter test bodies, macros and expected values from
  `jaq-core`, `jaq-std`, `jaq-json` and `jaq-fmts` run with an adapted
  `yields` function. The candidate's output is parsed and compared using
  upstream `jaq_json::Val` semantics. Expected runtime failures require
  status 5 and matching messages after removing the CLI prefix.
- The golden tests keep their argument lists, fixtures and whitespace
  comparison. Format tests use equivalent CLI reads for TOML and logfmt.
- Manual examples are evaluated individually through the CLI for per-case reporting.
- The supplemental `--units` checks cover CLI behavior associated with 20
  upstream Rust unit tests and two doctests, plus deep tail recursion.
  They reuse the original logfmt, YAML, floating-point and compiler inputs.
  For private APIs they exercise visible effects like deduplication,
  compilation, large reductions and lazy evaluation. Rust-specific internals
  such as compiler call tags, pointer lifetimes, exact hash values and
  pre-conversion float bits remain covered by the original Cargo tests.

For a control, pass the pinned jaq executable as the candidate. The
optional `--cargo-tests` also runs `cargo test --workspace --locked` on
the original exported jaq tree before installing any adapters. The Cargo
control and native Rattle proofs are separate from the CLI totals.

## Mapping the supplemental probes

The generated `unit_probes.rs` suite contains 87 cases and
`unit_formats.rs` contains 46. This mapping uses the pinned workspace's
default feature set on x86-64 Linux.

`--units` also runs [registry.py](registry.py) against the fresh export.
This separate compiler check extracts 262 signatures across 235 names
from native registrations and jq definitions. Retired signatures must be
rejected and the remaining 257 must resolve. Each call appears in a dead
branch to exercise name and arity resolution without invoking the filter.
An unknown name and `length` with an extra argument must both fail with
status 3. The driver stops on a registry mismatch. These probes are reported
separately from the per-case totals.

With a reference from `--manual`, `--shell` or `--reference`, `--units` also
runs [filters.py](../filters.py). It checks that the exercised signatures
match the retained inventory.
It compares compact output bytes for deterministic filters, uses numerical
tolerances for special functions, and checks exit status and both output
streams for process-control filters. Clock readings must fall within the
invocation interval with one second of slack. These 2,149 extra comparisons
are independent of the 1,456 cases in the full upstream report.

| Source in jaq | Groups | Cases | Observation in rjaq |
| --- | ---: | ---: | --- |
| `jaq-core/src/compile.rs` | 1 | 7 | Compile the same filters with empty input. Several would diverge on a nonempty stream. |
| `jaq-core/src/filter.rs` | 1 | 1 | Stop before an error using `first`. |
| `jaq-core/src/load/prec_climb.rs` | 1 | 1 | Respect precedence in a mixed arithmetic expression. |
| `jaq-core/src/rc_list.rs` | 1 | 9 | Iterate, skip and index the three-element list. |
| `jaq-core/src/rc_lazy_list.rs` | 1 | 1 | Sum 100,000 values and exit cleanly. |
| `jaq-json/src/num.rs` | 2 | 12 | Check negative and out-of-range indices and deduplicate numeric pairs. |
| `jaq-std/src/lib.rs` | 1 | 52 | Check four rounding operations over 13 floating-point inputs. |
| `jaq-fmts/src/read/logfmt.rs` | 9 | 9 | Decode the original rows, including quoted and malformed keys. |
| `jaq-fmts/src/write/logfmt.rs` | 2 | 9 | Encode the original strings as field values. |
| `jaq-fmts/src/write/yaml.rs` | 1 | 28 | Apply the original quoting expectations to YAML output. |
| `jaq-core/src/lib.rs` and `load/mod.rs` doctests | 2 | 2 | Execute the examples' filters and compare output streams. |
| Additional tail-recursion checks | 1 | 2 | Execute 100,000 direct and nested tail calls. |
