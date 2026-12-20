# Using and developing rjaq

English | [简体中文](guide.zh-CN.md)

[Project home](../README.md) · [Roadmap](roadmap.md) · [AI benchmarks](ai-benchmarks.md)

## Installation

### Homebrew on Linux

The [formula](../Formula/rjaq.rb) installs the Linux x86-64 release binary
and verifies its SHA-256 checksum. The tap lives in this repository.
The current Rattle toolchain targets Linux x86-64 only. There is no
native macOS or ARM build.

```sh
brew tap constantine3/rjaq https://github.com/Constantine3/rjaq.git
brew install constantine3/rjaq/rjaq
rjaq --version
```

To upgrade, run `brew update` and `brew upgrade constantine3/rjaq/rjaq`.

### Direct download

The [latest stable release](https://github.com/Constantine3/rjaq/releases/latest)
includes a statically linked Linux x86-64 binary and a SHA-256 checksum.
Run these commands in an empty directory. The executable runs without
building Rattle. Source build instructions follow the examples.

```sh
url=https://github.com/Constantine3/rjaq/releases/latest/download
curl -fLO "$url/rjaq-linux-x86_64"
curl -fLO "$url/SHA256SUMS"
sha256sum -c SHA256SUMS &&
  install -Dm755 rjaq-linux-x86_64 "$HOME/.local/bin/rjaq"
export PATH="$HOME/.local/bin:$PATH"
rjaq --version
```

## Quick start

```sh
printf '%s\n' '{"users":[{"name":"Ada","active":true},{"name":"Lin","active":false}]}' |
  rjaq -r '.users[] | select(.active) | .name'
# Ada

rjaq -nc 'def square: . * .; [range(5) | square]'
# [0,1,4,9,16]

echo '{"prices":[2,3,5]}' | rjaq -c '.prices[] *= 2'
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
export PATH="$PWD/bazel-bin:$PATH"
rjaq --help
```

The script checks out [the pinned upstream commit](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) in the ignored `.rattle`
directory and builds the compiler from source. To reuse a matching checkout,
set `RATTLE_HOME` to the top-level directory containing `antt/`, `rattle/`
and `x86-model/` before the first setup. For later edits run
`bazel build //:rjaq`. This target uses the default Rattle proof checks.

## Usage

Run `rjaq [options] [FILTER] [FILE ...]`. The default filter is
`.`. Standard input supplies the values when no file is given. JSON is
pretty printed by default. Pass `-c` for compact records, `-r` for raw
strings and `-n` for one null input. Use `--help` to see all options.

The evaluator supports streams, recursive definitions, filter parameters,
lexical variables, destructuring, labels, conditionals, path expressions,
updates, folds and string interpolation. Modules are resolved with `-L`,
`include` and `import`. Use `-f` to run a filter file. For interactive
evaluation try `rjaq -n repl`. Ctrl-D exits a prompt. Interactive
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
printf 'a=1 b=two\n' | rjaq --from logfmt -c 'keys'
# ["a","b"]

rjaq -nc --arg prefix id '[range(3) | "\($prefix)-\(.)"]'
# ["id-0","id-1","id-2"]
```

With `-e` the exit status is 1 for a final false or null, 4 for no output
and 0 otherwise. Usage and file errors return 2, compilation errors 3 and
input or evaluation errors 5. The `-i` option replaces each input file on
success. Combining `-i` and `-o` with file inputs also empties the output
file, following the pinned CLI.

## Agent traces and model context logs

Try the synthetic [agent trace](../examples/ai/trace.jsonl) and
[model request and response](../examples/ai/context.json) from the repository root.

```sh
# Give the agent only the matching failures, without the prompt or arguments.
rjaq -c --arg run trip 'select(.run_id == $run and .status == "error") |
  {call_id, tool, attempt}' examples/ai/trace.jsonl

# Summarize token use, tool retries and failures per run.
rjaq -cs -f examples/ai/trace.jq examples/ai/trace.jsonl

# Check which tools returned results and measure the request's message text.
rjaq -c -f examples/ai/context.jq examples/ai/context.json
```

The [trace filter](../examples/ai/trace.jq) uses the highest `seq` for each
model span and tool attempt within a run. Repeated or late snapshots do
not inflate totals. The `trip` run uses 380 input and 86 output tokens.
Its weather call succeeds on the second attempt after 285 ms across both
attempts. This example uses `-s` to load the whole file into memory. For a live stream,
inspect individual failures as they arrive with
`rjaq -c 'select(.event == "tool" and .status == "error") | {run_id, call_id, attempt}'`.

The [context filter](../examples/ai/context.jq) processes one JSON object at a
time, including JSONL files. It matches tool results by call ID within each
request and outputs model and tool names, counts and completion status.
Message bodies, tool arguments and image URLs stay out of the summary.
`text_bytes` counts UTF-8 bytes in message strings and text blocks.
`total_tokens` comes from response usage and is `null` when absent.

### Large JSON records

A fixed path such as `.usage.total_tokens` or `.messages[8191].role`
automatically skips unrelated values while validating the entire record.
Quoted keys and nonnegative integer indexes work too. The last duplicate
key wins. A pipeline such as `.messages[0].content | length` can also
use this optimization. Dynamic indexes and general updates use the ordinary
reader. A subtree returned in full still has to fit in memory.

```sh
# Read one field without retaining the request.
rjaq -c '.response.usage.total_tokens' examples/ai/context.json
# 314

# Stop after the first matching event, even if the input is still open.
rjaq -nc --stream \
  'first(inputs | select(.[0] == ["request","model"])) | .[1]' examples/ai/context.json
# "demo-planner"

# Report malformed records with their JSON paths.
printf '%s\n' '{"tokens":bad}' '{"tokens":2}' |
  rjaq -c --stream-errors 'select(.[0] | type == "string")'
# ["Invalid numeric literal at line 1, column 14",["tokens"]]
```

[Streaming events](https://jqlang.org/manual/v1.8/#streaming) preserve input
order and duplicate keys. `--stream` emits `[path,value]` for a scalar or
empty container and `[lastChildPath]` when a nonempty container ends.
For example, `[1,{}]` gives `[[0],1]`, `[[1],{}]`, then `[[1]]`.
The reader retains the open path and current token. A large string is
one event, and filters that collect events need memory for them.

On malformed JSON, `--stream` stops with status 5 after any complete
events. `--stream-errors` enables streaming, emits `[message,path]` and
resumes at the next line. This recovery works best with JSONL. Both
options expect string object keys. Raw input flags keep their usual behavior.

### Streaming aggregates

For a JSON array or JSONL file, rjaq can count or sum values as it reads
them. Use the normal filters. `--stream` would change the input to events.

```sh
# Count messages in one model request.
rjaq '.request.messages | length' examples/ai/context.json
# 7

# Count JSONL records without retaining them all.
rjaq -s length examples/ai/trace.jsonl
# 10

# Three ways to total per-message token counts.
data='{"messages":[{"tokens":120},{"tokens":8}]}'
printf '%s\n' "$data" | rjaq '.messages | map(.tokens) | add'
printf '%s\n' "$data" | rjaq 'sum(.messages[].tokens)'
printf '%s\n' "$data" | rjaq 'reduce .messages[] as $m (0; . + $m.tokens)'
# 128
```

`sum` and `sum(filter)` are rjaq extensions. They ignore `null`, return
`0` for no numbers and reject other nonnumeric values. For a filter
shared with jq and jaq, use `add`, which returns `null` on an empty array.

The optimization covers fixed paths, simple field mappings and single
accumulator reductions with a literal seed. String `length` counts Unicode
characters in chunks. Object `length` retains distinct keys. Multi-result
updates, computed paths and filters reading additional input use the
general evaluator. Large selected values or growing accumulators still
need memory. Syntax errors anywhere in a record prevent its aggregate
from being emitted.

### Multiple statistics in one pass

```sh
rjaq -cs -f examples/ai/trace-summary.jq examples/ai/trace.jsonl
rjaq -cs 'group_by(.status) | map({status:.[0].status,n:length})' examples/ai/trace.jsonl
rjaq -c '{model:.request.model,n:(.request.messages|length),tokens:.response.usage.total_tokens}' examples/ai/context.json
```

The [streaming summary](../examples/ai/trace-summary.jq) groups by `run_id`.
It counts distinct `call_id` values and distinct `[.call_id,.attempt]` pairs.
An `attempt` above 1 is a retry. The `events` and `errors` fields count raw
events, so repeated error snapshots count more than once. The `trip` run has
9 events, 2 calls, 3 attempts, 1 retry and 1 error event. Use the full trace
filter above for the final status by `seq`.

- Use `map(select(...))` with `length`, `add` or `sum`, or a simple filtered
  generator with `reduce`. Combine field comparisons, CLI bindings and
  Boolean operators in the predicate.
- An output object can combine fixed paths, nonnegative array indices and
  several statistics over the same array. Duplicate keys reset only the
  affected branch. Parse errors take precedence over statistical errors,
  which are reported in output field order.
- Use `group_by` followed by `map` to count, sum or read a field at a given
  row position per fixed or composite key. Use `unique_by` with `length` for
  distinct counts. Groups are sorted by key and accumulated in input order.
  Memory grows with groups, distinct keys and the size of each accumulator.
- Queries returning whole groups, reading more inputs or using multi-output
  predicates or dynamic paths can use the general evaluator. Each string
  event in `--stream` still needs room for the full value.

### Why these queries are faster

Consider `.messages | map(.tokens) | add`. In the [benchmark input](../scripts/bench-ai.py),
8,192 messages carry 8 KiB of text each. That accounts for 64 MiB of the
64.35 MiB record, and the sum needs only the token counts.

In their default JSON modes, [jq 1.8.2](https://github.com/jqlang/jq/blob/jq-1.8.2/src/jv_parse.c#L158-L239)
and [jaq 3.2.0](https://github.com/01mf02/jaq/blob/v3.2.0/jaq-json/src/read.rs#L128-L147)
build a complete top-level value before running the filter. rjaq's
[aggregate planner](../src/aggregate.rt) recognizes this filter before
reading the input. The [JSON reader](../src/json.rt) scans the message text
for quotes, escapes and control characters, checking up to 8 bytes at a
time. It checks the whole record without allocating strings for the
message bodies. Each token count goes straight into a running total,
so there is no intermediate array of counts to build or traverse.

## Native Rattle requirements

[The crate root](../src/main.rt) selects the native [Rattle](https://github.com/anthropics/rattle)
dialect with `#![dialect(Rattle)]`. Child modules inherit this setting.
Keep all interpreter code and native tests in `.rt` files. Do not add
`.rs` files or use Rust dialect fallbacks such as `#![dialect(Rust)]`,
including in inline modules.

Run this check from the repository root before every commit. Fix any
failures before committing.

```sh
python3 scripts/check-dialect.py
```

The [checker](../scripts/check-dialect.py) scans `src/` for Rust files and
Rust dialect overrides. It also reports module, line and contract counts.

## Formal verification with Rattle

The [default build](../BUILD.bazel) requires proofs for the interpreter
and its native tests. An unresolved proof obligation fails the build.
These checks also apply to code without hand-written contracts.

- **Memory and ownership.** The type and borrow checkers track how
  values are consumed and which references can read or modify them.
  Rattle generates proof obligations for safety properties that these
  checks cannot establish on their own.
- **Arithmetic and indexing.** [Native operators](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/GUIDE.md#operators-need-proofs)
  require proofs for integer overflow, nonzero divisors, valid shift
  counts, narrowing conversions, array bounds and UTF-8 string slice
  boundaries. For example, `cursor::advance` checks the remaining space
  before adding. Its contract guarantees the exact position when the
  step fits and the buffer end otherwise.
- **Floating point.** Native floating-point arithmetic operators require
  proof that the result cannot be NaN. Where a filter can legitimately
  produce NaN, [rjaq’s arithmetic](../src/ops.rt) uses `MaybeNan<f64>`
  to represent that possibility explicitly.
- **Function behavior.** Callers establish `requires`. A function must
  satisfy `ensures` whenever it returns. A `ghost` field can carry an
  invariant without occupying runtime storage. Under Rattle’s scheduling
  assumptions, `#[total]` proves termination and rules out panics.
  `#[unconfined]` permits external I/O and process exit.
- **Executable.** The `theorem` step checks the program’s contracts and
  proofs on Rattle’s intermediate representation (MIR), using the
  [AnTT default tactic](../proofs/Lib.antt). The `verdict` step combines
  the program and dependency theorems, checks types and produces the
  executable. The [verified backend](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/backend/refinement/README.md)
  carries the MIR guarantees to machine code for this build without
  foreign code.

After [setup](#build), run the proofs and native tests. The `cmp` commands
check that the program and test runner match their respective verdict
outputs byte for byte.

```sh
bazel build //:rjaq
bazel test //:rjaq_test --test_output=all
cmp bazel-bin/rjaq.verdict bazel-bin/rjaq
cmp bazel-bin/rjaq_test_harness.verdict bazel-bin/rjaq_test_harness
```

For 0.4.0 we also reran the `verdict` step for both targets with
`--no-fallback` to disable optimizer retries. The outputs matched the
binaries we tested.
[Source counts](../scripts/check-dialect.py) include 52 `#[total]` annotations
and 191 `ensures` clauses across `src/`. Each operation can generate
additional proof obligations.

### Examples of checked contracts

| Module | Contract coverage |
| --- | --- |
| [Indexing](../src/index.rt) | Positive and negative offsets, saturated slice boundaries, mixed-radix carries for combinations |
| [Integer limbs](../src/bigint/limb.rt) | Decimal digits, base decomposition, arithmetic bounds, carries and borrows |
| [Integer blocks](../src/bigint/block.rt) | Ghost bounds on two-limb blocks, exact add, subtract, decimal extension and multiply-add |
| [Cursors](../src/cursor.rt) | Progress, saturating bounds, parser depth |
| [Stream quotas](../src/quota.rt) | Limit and skip emissions, exhaustion and progress |
| [Unicode](../src/unicode.rt) | Hexadecimal decoding, UTF-16 surrogate validation and scalar reconstruction |
| [CBOR](../src/cli_formats/cbor/width.rt) | Header width round trips, reserved markers and [bignum conversion](../src/cli_formats/cbor/digits.rt) |
| [Text formats](../src/cli_formats/text/scalar_rules.rt) | YAML indentation and TOML Unicode escape bounds |
| [Encoding](../src/builtins/encoding.rt) | Base64 block and alphabet round trips, URI hex pairs |
| [Regex](../src/builtins/progress.rt) | Forward progress after empty matches and disjoint [word boundaries](../src/builtins/regex.rt) |
| [Calendar](../src/builtins/calendar.rt) | Month lengths, day bounds and microsecond decomposition |

[Property tests](../src/laws.rt) check assertions for arbitrary arguments
under `#[total]` and exercise the compiled code on boundary inputs.

### Limits of the proofs

The guarantees depend on [Rattle’s assumptions and known limitations](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md),
including the compiler front end and the machine model. Stack or heap
exhaustion can still stop execution. These proofs do not establish
termination of arbitrary filters, equivalence to jaq, correctness of
every codec or any performance bound. We check compatibility with
[tests](#tests) and measure time and memory [separately](ai-benchmarks.md).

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

The [upstream test driver](../tests/upstream/README.md) runs the original
Rust workspace as a control and exercises the Rattle executable through
adapted integration tests, the REPL and the manual. It also checks all
262 filter signatures across 235 names for name and arity resolution.
[Runtime comparisons](../tests/filters.py) exercise 261 signatures on 2,183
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

[Format compatibility](compatibility.md) shows how rjaq handles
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
