# rjaq

English | [简体中文](README.zh-CN.md)

rjaq is a command-line interpreter for the [jaq filter language](https://github.com/01mf02/jaq).
It targets [jaq at 6ff4cef](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc).
The executable parses and evaluates filters itself. Running it requires
neither jaq nor a Rust toolchain.

The interpreter and its native tests are **100% Native Rattle**. This
count includes every source file under [`src/`](src/). It excludes
external tests and their adapters in [`tests/`](tests/), build scripts
and external dependencies.

```sh
printf '%s\n' '{"users":[{"name":"Ada","active":true},{"name":"Lin","active":false}]}' |
  bazel-bin/rjaq -r '.users[] | select(.active) | .name'
# Ada

bazel-bin/rjaq -nc 'def square: . * .; [range(5) | square]'
# [0,1,4,9,16]

echo '{"prices":[2,3,5]}' | bazel-bin/rjaq -c '.prices[] *= 2'
# {"prices":[4,6,10]}
```

## Build

Use x86-64 Linux with AVX2. Install Git, GCC, [rustup](https://rustup.rs/)
and [Bazelisk](https://github.com/bazelbuild/bazelisk) as `bazel`. The
[upstream bootstrap](https://github.com/anthropics/rattle/blob/main/rattle/README.md)
requires network access and 32 GiB RAM. Allow several hours and about 25 GiB
of free space for the compiler, intermediates and Bazel cache on a fresh
machine. Rattle is a research preview and is unsuitable for production deployment.

```sh
./scripts/setup.sh
bazel-bin/rjaq --help
```

The script checks out [the pinned upstream commit](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) in the ignored `.rattle`
directory and builds the compiler from source. To reuse a matching checkout,
set `RATTLE_HOME` to the top-level directory containing `antt/`, `rattle/`
and `x86-model/` before the first setup. For later edits run
`bazel build //:rjaq`. This target uses the default Rattle proof checks.

## Usage

Run `bazel-bin/rjaq [options] [FILTER] [FILE ...]`. The default filter is
`.`. Standard input supplies the values when no file is given. JSON is
pretty printed by default. Pass `-c` for compact records, `-r` for raw
strings and `-n` for one null input. Use `--help` to see all options.

The evaluator supports streams, recursive definitions, filter parameters,
lexical variables, destructuring, labels, conditionals, path expressions,
updates, folds and string interpolation. Modules are resolved with `-L`,
`include` and `import`. Use `-f` to run a filter file. For interactive
evaluation try `bazel-bin/rjaq -n repl`. Ctrl-D exits a prompt. Interactive
sessions append commands to `jaq-history` in the user cache directory
(`XDG_CACHE_HOME` or `$HOME/.cache`) when available. In terminal line mode
press Up then Enter to recall a previous command. This uses terminal line
editing and lacks rustyline's live editing interface.

The reader and writer handle extended JSON, raw and NUL-separated records,
CBOR, CSV, TSV, logfmt, XML, TOML and YAML. Decimal literals retain their
spelling through identity filters. Integer addition, subtraction,
multiplication and remainder promote to arbitrary precision. Floating-point
operations use binary64.

```sh
printf 'a=1 b=two\n' | bazel-bin/rjaq --from logfmt -c 'keys'
# ["a","b"]

bazel-bin/rjaq -nc --arg prefix id '[range(3) | "\($prefix)-\(.)"]'
# ["id-0","id-1","id-2"]
```

With `-e` the exit status is 1 for a final false or null, 4 for no output
and 0 otherwise. Usage and file errors return 2, compilation errors 3 and
input or evaluation errors 5. The `-i` option replaces each input file on
success. Combining `-i` and `-o` with file inputs also empties the output
file, following the pinned CLI.

## Agent traces and model context logs

Try the synthetic [agent trace](examples/ai/trace.jsonl) and
[model request and response](examples/ai/context.json) from the repository root.

```sh
# Summarize token use, tool retries and failures per run.
bazel-bin/rjaq -cs -f examples/ai/trace.jq examples/ai/trace.jsonl

# Check which tools returned results and measure the request's message text.
bazel-bin/rjaq -c -f examples/ai/context.jq examples/ai/context.json
```

The [trace filter](examples/ai/trace.jq) uses the highest `seq` for each
model span and tool attempt within a run. Repeated or late snapshots do
not inflate totals. The `trip` run uses 380 input and 86 output tokens.
Its weather call succeeds on the second attempt after 285 ms across both
attempts. The `-s` flag loads the whole file into memory. For a live stream,
inspect individual failures as they arrive with
`bazel-bin/rjaq -c 'select(.event == "tool" and .status == "error") | {run_id, call_id, attempt}'`.

The [context filter](examples/ai/context.jq) processes one JSON object at a
time, including JSONL files. It matches tool results by call ID within each
request and outputs model and tool names, counts and completion status.
Message bodies, tool arguments and image URLs stay out of the summary.
`text_bytes` counts UTF-8 bytes in message strings and text blocks.
`total_tokens` comes from response usage and is `null` when absent.

## Native Rattle requirements

[The crate root](src/main.rt) selects the native [Rattle](https://github.com/anthropics/rattle)
dialect with `#![dialect(Rattle)]`. Child modules inherit this setting.
Keep all interpreter code and native tests in `.rt` files. Do not add
`.rs` files or use Rust dialect fallbacks such as `#![dialect(Rust)]`,
including in inline modules.

Run this check from the repository root before every commit. Fix any
failures before committing.

```sh
python3 scripts/check-dialect.py
```

The [checker](scripts/check-dialect.py) scans `src/` for Rust files and
Rust dialect overrides. It also reports module, line and contract counts.

## Verification

The default build checks the program and test crate, including the theorem
and verdict for the executable. Functions that can perform external I/O,
including calls into user filters, declare `#[unconfined]`. Individual
operations use `#[total]` and functional contracts checked with the
[AnTT default tactic](proofs/Lib.antt).

| Module | Contract coverage |
| --- | --- |
| [Indexing](src/index.rt) | Positive and negative offsets, saturated slice boundaries, mixed-radix carries for combinations |
| [Integer limbs](src/bigint/limb.rt) | Decimal digits, base decomposition, arithmetic bounds, carries and borrows |
| [Integer blocks](src/bigint/block.rt) | Ghost bounds on two-limb blocks, exact add, subtract, decimal extension and multiply-add |
| [Cursors](src/cursor.rt) | Progress, saturating bounds, parser depth |
| [Stream quotas](src/quota.rt) | Limit and skip emissions, exhaustion and progress |
| [Unicode](src/unicode.rt) | Hexadecimal decoding, UTF-16 surrogate validation and scalar reconstruction |
| [CBOR](src/cli_formats/cbor/width.rt) | Header width round trips, reserved markers and [bignum conversion](src/cli_formats/cbor/digits.rt) |
| [Text formats](src/cli_formats/text/scalar_rules.rt) | YAML indentation and TOML Unicode escape bounds |
| [Encoding](src/builtins/encoding.rt) | Base64 block and alphabet round trips, URI hex pairs |
| [Regex](src/builtins/progress.rt) | Forward progress after empty matches and disjoint [word boundaries](src/builtins/regex.rt) |
| [Calendar](src/builtins/calendar.rt) | Month lengths, day bounds and microsecond decomposition |

[Property tests](src/laws.rt) check assertions for arbitrary arguments
under `#[total]` and exercise the compiled code on boundary inputs.

These properties apply to the named operations. Filter equivalence to jaq,
termination of arbitrary user programs and correctness of all codecs are
outside the proofs. The pinned jaq checkout supplies Rust tests, doctests,
the REPL script and documentation examples. It has no separate formal proof
suite.

## Tests

Run the local suites with Python 3 after setup. The second command also
checks shared expectations against a reference executable.

```sh
./scripts/test.sh
./scripts/test.sh --reference /path/to/jaq
```

For a quick native run use `bazel test //:rjaq_test --test_output=all`.
The local suites cover all Unicode scalars, malformed encodings, signed
index limits, large integers, streaming order, lazy cancellation, format
conversion, file replacement, regexes and time zones.

The [upstream test driver](tests/upstream/README.md) runs the original
Rust workspace as a control and exercises the Rattle executable through
adapted integration tests, the REPL and the manual. It also checks all
262 filter signatures across 235 names for name and arity resolution.
[Runtime comparisons](tests/filters.py) exercise 261 signatures on 2,183
inputs against the pinned reference. The upstream Expect script runs
the remaining interactive `repl/0` filter. The full run requires Make,
Expect, Rust and jotdown. The driver writes the upstream case report to
`out/upstream/results.jsonl`.

```sh
cargo +nightly-2026-08-15 install jotdown@0.10.0 --features=cli --locked
./scripts/test-upstream.sh ./bazel-bin/rjaq --docs --manual --shell --units --cargo-tests
./bazel-bin/rjaq --run-tests out/upstream/manual.tests
```

The full inventory comprises 716 integration and REPL checks, 579 manual
examples, 100 shell commands and 133 supplemental CLI probes. Only the
original Rust suite exercises internal Rust APIs directly.

## Scope

[Format compatibility](docs/compatibility.md) shows how rjaq handles
XJON, YAML, TOML and XML values that the pinned jaq version splits, changes
or cannot read back. For YAML it also covers final line breaks, long keys
and the scope of anchors across documents.

This project targets the jaq CLI on x86-64 Linux. The Rust library APIs and
browser playground are separate upstream products. The JSON reader accepts
512 nested containers. Filter parsing rejects a depth of 512, including
long chains of operators. Modules and some other formats have separate
128-level limits. The codecs, regex engine, mathematical
functions and time-zone handling are independent implementations. The
pinned compatibility suite exercises specific inputs and leaves room for
differences in other inputs, diagnostics, numerical rounding and resource
limits.
