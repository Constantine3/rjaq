# Run jaq integration tests through rjaq

English | [简体中文](README.zh-CN.md)

The driver exports [jaq at 6ff4cef](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc)
into a temporary directory and compiles the adapters there. Rust is a test
dependency. Each case runs a copy of the selected executable. The driver
returns a nonzero exit code for any failure or change to the test inventory.
See the [driver](run.py) and [jaq license](../../docs/licenses/jaq-MIT.txt).

Use Linux with Python 3.9+, Git, tar, GNU timeout, Expect and rustup. From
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

The extra 579 examples use the upstream `docs/Makefile` input order,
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

The last invocation reuses the generated examples. To exercise the
candidate's own test-file parser separately, run
`./bazel-bin/rjaq --run-tests out/upstream/manual.tests`.

The optional `--shell` flag runs 100 reviewed commands from the manual via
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

## Comparing ujq with the command-line tools

Run `python3 scripts/ujq_replay.py` to check the [recorded traces](ujq.jsonl)
and [identities](ujq-tools.json) offline. On 2027-01-01 we replayed 26 of the
579 examples above and 12 small probes on Linux x86-64. The five controls were
stable rjaq, the development snapshot linked from [#860](https://github.com/Constantine3/rjaq/issues/860),
the main snapshot at the time of the run, jq and jaq. The rjaq builds report
the same version. Their revisions and executable hashes distinguish them.

Official [jq](https://jqlang.org/manual/v1.8/) sets the compatibility target for
syntax and behavior. Use ujq to study the model. If the other programs agree
against jq, preserve the counterexample and check the jq behavior before
choosing a proof obligation or changing a default.

Each control receives `null` followed by LF on stdin and runs `-c FILTER`.
[ujq](https://github.com/01mf02/jq-lang-spec/tree/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq)
starts at null. We prepend its library, run its pinned jaq parser, then pass the
AST to the Haskell evaluator. This shares a parser with jaq and cannot establish
parser independence. The parser revision, manual revision and released jaq are
three separate pins. We compare status, stdout and stderr in that order. Empty
output differs from a single null. A CLI prefix cannot reveal every internal event.

The 38 filters produced 37 distinct ASTs. Cases 80 and 81, `(1, error, 2)?`
and `try (1, error, 2)`, give the lowering pass the same input.
All six programs had identical traces on 28 cases. For example, manual case 84
emits `1,3,2,3` in order and nested labels in case 152 leave `1,2,4`.
The ten other cases retain the following differences.

| Cases | Observation |
| --- | --- |
| 41, 42 | This ujq library lacks the symbols `null` and `tobytes`. The initial null input is still available through `.`. jq also rejects `tobytes`. |
| 45 | ujq returns null for index `-1` on `[1,2,3]`. The controls return `3`. |
| 51, `division` | ujq reports an error for a bounded slice and for string division. Its value operations cover a smaller domain. |
| `prefix`, `fault`, `conditional` | The successful prefixes agree. ujq prints the quoted error on stdout and exits 1. The controls diagnose on stderr and exit 5. jq uses a different diagnostic. |
| `protected` | With `try break $o catch 9`, jq prints `1,9,2`. The others transfer control to the label and print only `1`. |
| `order` | For `[(1,2) + (10,20)]`, jq prints `[11,12,21,22]`. The others print `[11,21,12,22]`. |

Manual case numbers start at 1. Named probes isolate a construct or
pair two spellings, including `select` and its conditional. The rule IDs identify
what to inspect. Agreement adds no proof credit. [Section 6 and Appendix C](https://arxiv.org/pdf/2403.20132v2#page=21)
describe the reference and its limits. Table 10 repeats part of Table 5. We use
a tiny update from the family in Table 8 without timing it. We leave the other
553 manual cases unclassified. This comparison excludes module loading, external
I/O, multiple input records and the rest of the extended value formats.

### Replaying with local executables

For a live replay, generate `manual.tests` as above. Place the five binaries
in `$BINS` under the names in the identity file. Use the recorded release
assets. For each pinned rjaq source checkout run `./scripts/setup.sh` and
`cmp bazel-bin/rjaq bazel-bin/rjaq.verdict` before copying the executable.
With the recorded toolchains, run the following from the repository root.
Only this optional rebuild needs the reference sources and their dependencies.

```sh
git clone https://github.com/01mf02/jq-lang-spec "$SPEC"
git -C "$SPEC" checkout --detach 3fb46fd9803f924efae5fb1c37a1853edb2cc861
git -C "$SPEC" submodule update --init jaq
(cd "$SPEC/jaq/jaq-core" && cargo build --locked --example parse)
(cd "$SPEC/ujq" && ghc -dynamic -W -O Main.hs)
python3 scripts/ujq_replay.py --replay "$SPEC" "$BINS" out/upstream/manual.tests
```

The replay checks source revisions, the manual digest, every executable hash,
each parser output and all traces. Debug and dynamic library paths can change the
local parser and evaluator hashes. Use `--rebuilt` only for these local builds.
It reports their new hashes, still requires the five original controls and leaves
the reviewed records untouched.

## Original Makefile

Use `--docs` to exercise the complete upstream documentation build with the
candidate. This requires GNU Make, sed, standard Unix utilities and
jotdown 0.10.0. The driver runs the unmodified `docs/Makefile` in the
fresh export before installing any test adapters.

```sh
./scripts/test-upstream.sh ./bazel-bin/rjaq --docs
```

The candidate first generates `snippets.json`. The driver checks the SHA-256
of both the full manual test stream and the reviewed shell stream before
running `make -k all` with the same candidate. This builds `MANUAL.xhtml`
and `jaq.1`, executes the candidate's own `--run-tests` and the upstream
shell runner, and checks internal links. Both documents must be nonempty,
579 filter examples and 100 shell commands must pass, and the link check
must return `[]`. Each Make invocation has a ten-minute timeout.

The Makefile is an independent check outside the JSON Lines counts. Add
`--manual --shell` for individual example results. These options use
reference-generated inputs for comparison and count each example once.

## What the report measures

| Candidate checks | Cases | Groups |
| --- | ---: | ---: |
| Default integration tests and REPL | 716 | 376 |
| Additional `--manual` examples | 579 | 579 |
| Additional `--shell` commands | 100 | 100 |
| Additional `--units` CLI probes | 133 | 23 |
| Total with all three options | 1,528 | 1,078 |

Every case in a group must pass for the group to pass.
The JSON Lines report at `out/upstream/results.jsonl` records one case
per row, with the upstream revision, candidate SHA-256, suite, test,
case number, result and diagnostic details. Override it with `--report PATH`.
The [CI verifier](../../scripts/ci-upstream.py) uses a fresh report and
checks the [pinned inventory](inventory.py) and candidate digest before
replaying the generated manual with `--run-tests`.

- The original filter test bodies, macros and expected values from
  `jaq-core`, `jaq-std`, `jaq-json` and `jaq-fmts` run with an adapted
  `yields` function. The candidate's output is parsed and compared using
  upstream `jaq_json::Val` semantics. Expected runtime failures require
  status 5 and matching messages after removing the CLI prefix.
- The golden tests keep their argument lists, fixtures and whitespace
  comparison. Format tests use equivalent CLI reads and writes for CBOR,
  XML, TOML and logfmt. Encoded CBOR is also read by the upstream decoder.
- The unmodified REPL Expect script runs in a temporary environment.
  Manual examples are evaluated individually through the CLI for per-case
  reporting.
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
from native registrations and jq definitions. Each call appears in a dead
branch to exercise name and arity resolution without invoking the filter.
An unknown name and `length` with an extra argument must both fail with
status 3. The driver stops on a registry mismatch. These probes are reported
separately from the per-case totals.

With a reference from `--manual`, `--shell` or `--reference`, `--units` also
runs [filters.py](../filters.py). It checks that the exercised signatures
match the exported inventory except for `repl/0`, which runs under Expect.
It compares compact output bytes for deterministic filters, uses numerical
tolerances for special functions, and checks exit status and both output
streams for process-control filters. Clock readings must fall within the
invocation interval with one second of slack. These 2,183 extra comparisons
are independent of the 1,528 cases in the full upstream report.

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
