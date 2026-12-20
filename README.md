# rjaq

English | [简体中文](README.zh-CN.md)

rjaq is a command-line interpreter for the [jaq filter language](https://github.com/01mf02/jaq),
written in Anthropic’s [Rattle](https://github.com/anthropics/rattle).
It targets [jaq at 6ff4cef](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc).
The executable parses and evaluates filters itself. Running it requires
neither jaq nor a Rust toolchain.

## Why rjaq

**AI workloads are a development priority.** rjaq is designed for jobs
where an agent needs a small answer from a large input. We test long
agent traces, tool retries and full model contexts.

- **Rattle checks proofs at build time.** [Formal verification](#formal-verification-with-rattle)
  covers memory safety and checks such as array bounds and arithmetic
  overflow. For example, the JSON reader’s [cursor](src/cursor.rt) must
  stay within the buffer for every possible offset and advance width.
- **Use familiar filters on large logs.** rjaq can [aggregate as it reads](#why-these-queries-are-faster).
  In our [test with a single JSON record over 1 GiB](docs/ai-benchmarks.md#memory-and-compatibility-limits),
  `.messages | map(.tokens) | add` summed token counts across 131,073
  messages with just 2.09 MiB of peak resident memory.
- **Choose when to return an answer.** A fixed path checks the whole JSON
  record and honors the last occurrence of a duplicate key. On an open
  pipe, `rjaq -nc --stream 'first(inputs)'` returns the first event
  without waiting for the rest of the record.
- **Keep agent tool responses small.** Pass data on stdin, bind parameters
  with `--arg` or `--argjson` and use `-c` for compact output. Given the
  [sample model log](examples/ai/context.json) on stdin,
  `rjaq -ce '.response.usage.total_tokens'` returns just `314`. With `-e`,
  a count of `0` succeeds and a missing field returns `null` with exit
  status `1`. See the [agent examples](#agent-traces-and-model-context-logs).

The interpreter and its native tests are **100% Native Rattle**. This
count includes every source file under [`src/`](src/). It excludes
external tests and their adapters in [`tests/`](tests/), build scripts
and external dependencies.

## Installation

### Homebrew on Linux

The [formula](Formula/rjaq.rb) installs the Linux x86-64 release binary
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

Try the synthetic [agent trace](examples/ai/trace.jsonl) and
[model request and response](examples/ai/context.json) from the repository root.

```sh
# Give the agent only the matching failures, without the prompt or arguments.
rjaq -c --arg run trip 'select(.run_id == $run and .status == "error") |
  {call_id, tool, attempt}' examples/ai/trace.jsonl

# Summarize token use, tool retries and failures per run.
rjaq -cs -f examples/ai/trace.jq examples/ai/trace.jsonl

# Check which tools returned results and measure the request's message text.
rjaq -c -f examples/ai/context.jq examples/ai/context.json
```

The [trace filter](examples/ai/trace.jq) uses the highest `seq` for each
model span and tool attempt within a run. Repeated or late snapshots do
not inflate totals. The `trip` run uses 380 input and 86 output tokens.
Its weather call succeeds on the second attempt after 285 ms across both
attempts. This example uses `-s` to load the whole file into memory. For a live stream,
inspect individual failures as they arrive with
`rjaq -c 'select(.event == "tool" and .status == "error") | {run_id, call_id, attempt}'`.

The [context filter](examples/ai/context.jq) processes one JSON object at a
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

### AI workload measurements

These stable releases ran on the same logical CPU under Linux. Each cell
shows **elapsed ms / peak RSS in MiB**, the median of 5 measured runs
after warmup. The synthetic context is 64.35 MiB and the tool trace is
33.14 MiB.

| Workload | rjaq 0.3.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Select failed tool calls | 65.47 / 1.84 | 254.43 / 2.25 | 234.25 / 12.36 |
| Filter tool calls by status and duration | 74.69 / 1.84 | 256.98 / 2.25 | 240.38 / 12.28 |
| Read final token count via `--stream` | 55.74 / 1.84 | 313.41 / 2.25 | — |
| Read final token count | 23.77 / 1.84 | 334.29 / 71.00 | 96.63 / 80.36 |
| Count 8,192 messages | 23.47 / 1.84 | 330.21 / 71.00 | 94.76 / 80.53 |
| Total tokens with `map` and `add` | 24.63 / 2.09 | 334.76 / 71.25 | 99.46 / 80.32 |
| Total tokens with `reduce` | 24.46 / 2.09 | 333.53 / 71.00 | 99.54 / 82.34 |
| 64 MiB prompt length | 22.83 / 1.84 | 407.86 / 130.25 | 93.62 / 154.54 |
| Count 100,000 JSONL records | 44.41 / 1.84 | 319.20 / 114.76 | 162.57 / 140.54 |
| Total tool duration with `reduce` | 53.43 / 2.09 | 350.45 / 114.52 | 216.82 / 142.32 |

jaq 3.2.0 lacks `--stream`. See the [fixtures, commands and full results](docs/ai-benchmarks.md).

### Why these queries are faster

Consider `.messages | map(.tokens) | add`. In the [benchmark input](scripts/bench-ai.py),
8,192 messages carry 8 KiB of text each. That accounts for 64 MiB of the
64.35 MiB record, and the sum needs only the token counts.

In their default JSON modes, [jq 1.8.2](https://github.com/jqlang/jq/blob/jq-1.8.2/src/jv_parse.c#L158-L239)
and [jaq 3.2.0](https://github.com/01mf02/jaq/blob/v3.2.0/jaq-json/src/read.rs#L128-L147)
build a complete top-level value before running the filter. rjaq's
[aggregate planner](src/aggregate.rt) recognizes this filter before
reading the input. The [JSON reader](src/json.rt) scans the message text
for quotes, escapes and control characters, checking up to 8 bytes at a
time. It checks the whole record without allocating strings for the
message bodies. Each token count goes straight into a running total,
so there is no intermediate array of counts to build or traverse.

For `select(.status == "error") | .call_id`, rjaq 0.3.0 keeps only
`status` and `call_id`, checks the rest of the record and compares the
field value directly. This preserves the last occurrence of a duplicate
key. Filtering 100,000 tool calls took 65.47 ms, down from 93.30 ms in
0.2.0. Filters that can return the whole record still read all fields.

With `--stream`, strings can cross input buffers at different offsets.
Growing split strings in powers of 2 lets the allocator reuse storage.
Peak RSS on the context dropped from 4.16 to 1.84 MiB. Each string still
forms one event. A single 64 MiB prompt took 66.09 MiB of peak RSS.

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

## Formal verification with Rattle

The [default build](BUILD.bazel) requires proofs for the interpreter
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
  produce NaN, [rjaq’s arithmetic](src/ops.rt) uses `MaybeNan<f64>`
  to represent that possibility explicitly.
- **Function behavior.** Callers establish `requires`. A function must
  satisfy `ensures` whenever it returns. A `ghost` field can carry an
  invariant without occupying runtime storage. Under Rattle’s scheduling
  assumptions, `#[total]` proves termination and rules out panics.
  `#[unconfined]` permits external I/O and process exit.
- **Executable.** The `theorem` step checks the program’s contracts and
  proofs on Rattle’s intermediate representation (MIR), using the
  [AnTT default tactic](proofs/Lib.antt). The `verdict` step combines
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

For 0.3.0 we also reran the `verdict` step for both targets with
`--no-fallback` to disable optimizer retries. The outputs matched the
binaries we tested.
[Source counts](scripts/check-dialect.py) include 52 `#[total]` annotations
and 191 `ensures` clauses across `src/`. Each operation can generate
additional proof obligations.

### Examples of checked contracts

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

### Limits of the proofs

The guarantees depend on [Rattle’s assumptions and known limitations](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md),
including the compiler front end and the machine model. Stack or heap
exhaustion can still stop execution. These proofs do not establish
termination of arbitrary filters, equivalence to jaq, correctness of
every codec or any performance bound. We check compatibility with
[tests](#tests) and measure time and memory [separately](docs/ai-benchmarks.md).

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
