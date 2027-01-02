# Developing rjaq

[User guide](guide.md) · [Contributing](../CONTRIBUTING.md) · [Release CI](release-ci.md)

Run commands from the repository root. For documentation changes, you can
[run the offline checks](#pull-request-checks) without a compiler.
For interpreter changes, [build rjaq](#build) before running the [tests](#tests).

[100% jq feature and syntax compatibility](compatibility.md#jq-compatibility-policy)
governs implementation and proofs. Start with official jq on identical inputs.
Check the proposed counterexample on jq too. Investigate [upstream bugs](compatibility.md#upstream-bugs)
before narrowing or correcting a claim. Keep the observation in the [CLI replay](../tests/jq_compatibility.py).

## Build

Run the commands below from the root of a `v0.19.0` checkout.
Use x86-64 Linux with AVX2. Install Git, GCC, [rustup](https://rustup.rs/)
and [Bazelisk](https://github.com/bazelbuild/bazelisk) as `bazel`. The
[upstream bootstrap](https://github.com/anthropics/rattle/blob/main/rattle/README.md)
requires network access and 32 GiB RAM. Allow several hours and about 25 GiB
of free space for the compiler, intermediates and Bazel cache on a fresh
machine. Rattle is a research preview and is unsuitable for production deployment.

```sh
./scripts/setup.sh
export PATH="$PWD/bazel-bin:$PATH"
rjaq --version
# rjaq 0.19.0
rjaq --help
```

The script checks out [the pinned upstream commit](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) in the ignored `.rattle`
directory and builds the compiler from source. To reuse a matching checkout,
set `RATTLE_HOME` to the top-level directory containing `antt/`, `rattle/`
and `x86-model/` before the first setup. For later edits run
`bazel build //:rjaq`. This target uses the default Rattle proof checks.

For the same setup as CI, start with a fresh checkout on Linux x86-64
with AVX2, Git, GCC, Python 3 and Bazelisk installed as `bazel`. This path
uses `curl`, GNU `tar`, `zstd` and `sha256sum` in place of a local compiler
bootstrap. Allow 16 GiB of RAM for the build.

```sh
RJAQ_PREBUILT=1 ./scripts/ci.sh core
```

After this build, the Linux CI job uses `strace` to test the
[offline effects](semantics.md#offline-effects-on-selected-paths) of the
verified CLI. In an environment that permits tracing child processes run

```sh
python3 tests/offline.py ./bazel-bin/rjaq
```

The `core` log shows elapsed time for every stage that ran. The first
stage includes setup, compilation and the proof comparison. GitHub Actions
also appends a table to the step summary. A failed stage keeps its exit
status and replay instructions. Timings depend on caches and runner load
and stay outside the benchmark and release evidence.

[Setup](../scripts/setup.sh) checks the SHA-256 of the
[community archive](https://github.com/CS21B043/rattle-bench/releases/tag/rattle-3237c1496)
before extracting the compiler. It checks the executable against our local
bootstrap digest before use, including when reusing an existing compiler.
On a mismatch it stops. Keep a separate checkout for source bootstraps.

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

The [checker](../scripts/check-dialect.py) checks the root declaration and
scans `src/` for Rust files and Rust dialect overrides. It also reports
module, line and contract counts.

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

For 0.12.0 we also reran the `verdict` step for both targets with
`--no-fallback` to disable optimizer retries. The outputs matched the
binaries we tested.
At [9684458](https://github.com/Constantine3/rjaq/commit/9684458d1b9a8b1daf2d03374a6f8ff5ad839dd6),
[the dialect check](../scripts/check-dialect.py) counted 62 `#[total]`
annotations and 218 `ensures` clauses across `src/`. Each operation can
generate additional proof obligations.

### Review Rattle contracts

Count production functions with explicit `ensures`, `requires` and `#[total]`.
The share with postconditions measures declarations. It says nothing about
how much behavior they specify or how many automatic checks Rattle performs.
The offline inventory follows modules from `src/main.rt` and counts written
function bodies, including nested functions and default methods. It excludes
tests and their helpers, declarations without bodies and macro expansions.

```sh
python3 scripts/contract_coverage.py
python3 scripts/contract_coverage.py --json
python3 scripts/contract_coverage.py --check
```

The JSON report includes files and qualified function names. Both `checks`
and release verification compare declarations with the reviewed baseline.
A change to a signature, clause or termination claim can fail the check
even if the totals stay constant. The baseline also covers named `ghost`
fields and model definitions. Pure formatting and function body edits do
not require a new baseline. `core` checks the proofs and runs the tests.

Required `checks` also compares the fraction of production functions with
`ensures` in the tested merge against its first parent, including queue PRs.
The checkout must match the event commit and the second parent must match
the PR head. If the event reports an older base, verify it is the unique
merge base of both parents. A shallow checkout fetches the pinned commit
history into a temporary repository for this check. Missing history or a
mismatch fails the check. A push to `main` uses the previous tip. A manual
run uses the first parent.
For example, 66/1109 and 66/1110 both display as 5.95%, but the latter
is smaller. Adding clauses to one function still counts it once. For a complete
feature removal, [the retirement list](../scripts/retention.py) enumerates deleted
modules, individual declarations, tests and semantic rules. CI reports the original
counts, excludes only that transition and compares the retained production code.
Removing a test from any other feature or partially removing the modules still
triggers review or failure. Refreshing the declaration baseline cannot clear a decrease. Specify a
meaningful guarantee on a real caller path and test that a wrong result
fails the proof. Compare a committed local merge with its first parent
using two levels of history. Source-only checks still work without Git.

```sh
python3 scripts/contract_delta.py --base "$(git rev-parse HEAD^1)"
```

For a deliberate contract change, generate a proposal. `diff` exits with
status 1 when the files differ.

```sh
mkdir -p out
python3 scripts/contract_coverage.py --baseline > out/contracts.tsv
diff -u scripts/contract-baseline.tsv out/contracts.tsv
```

Read the source diff for every changed row. Identify the caller that relies
on the guarantee and check for narrower inputs or weaker results. A matching
digest cannot establish that a formula is useful. For each [tracked rule](https://github.com/Constantine3/rjaq/issues/547),
prove the production code, cover boundary cases in a regression test and
show that a faulty copy fails the intended proof obligation. Include the
evidence in the PR. Only copy the reviewed proposal after checking the diff.

```sh
cp out/contracts.tsv scripts/contract-baseline.tsv
python3 scripts/contract_coverage.py --check
```

For example, [`year_start`](../src/builtins/calendar.rt) counts 365 days per
year from the start of 1970 and adds the difference in cumulative Gregorian
leap days before the two year boundaries. Division rounds down even for
years before zero. The function clamps years outside −10001 through 10001
to the nearer endpoint. Moving only the start of 2001 one day later still satisfies the epoch and
range checks, but violates `year_start`.

### Examples of checked contracts

| Module | Contract coverage |
| --- | --- |
| [Indexing](../src/index.rt) | Positive and negative offsets, saturated slice boundaries, mixed-radix carries for combinations |
| [Signed path index](../src/eval/paths.rt) | On x86-64 the adapter terminates without panicking and any returned index is in bounds, including for `i64::MIN`. Exact signed mapping is tested separately. |
| [Integer limbs](../src/bigint/limb.rt) | Decimal digits, base decomposition, arithmetic bounds, carries and borrows |
| [Integer blocks](../src/bigint/block.rt) | Ghost bounds on two-limb blocks, exact add, subtract, decimal extension and multiply-add |
| [Cursors](../src/cursor.rt) | Progress, saturating bounds, parser depth |
| [Input modes](../src/planner/mode.rt) | Necessary and sufficient conditions for attempting each optimized reader, and which unmatched group limit to report |
| [Group limits](../src/aggregate/group_index.rt) | A new group fits within the cap, or the count has already reached the cap |
| [Grouping byte budget](../src/aggregate/spill.rt) | Check whether a projected row fits without overflowing the byte count |
| [Group reservations](../src/aggregate/budget.rt) | Verify remaining capacity and exact totals after shrinking, replacing or growing a reservation. Growth preserves other charges up to `usize::MAX` and saturates above it. An old charge larger than the total yields the new charge |
| [Stream quotas](../src/quota.rt) | Limit and skip emissions, exhaustion and progress |
| [Unicode](../src/unicode.rt) | Hexadecimal decoding, UTF-16 surrogate validation and scalar reconstruction |
| [Text formats](../src/cli_formats/text/scalar_rules.rt) | YAML indentation and TOML Unicode escape bounds |
| [Encoding](../src/builtins/encoding.rt) | Base64 block and alphabet round trips, URI hex pairs |
| [Regex](../src/builtins/progress.rt) | Forward progress after empty matches and disjoint [word boundaries](../src/builtins/regex.rt) |
| [Calendar](../src/builtins/calendar.rt) | All month lengths including the Gregorian leap-year rule, day bounds and microsecond decomposition |

[Property tests](../src/laws.rt) check assertions for arbitrary arguments
under `#[total]` and exercise the compiled code on boundary inputs.

After format validation the [planner](../src/planner.rt) uses the proved
mode checks to decide which readers it may try. For example, JSON event
projection requires `--stream` or `--stream-errors` and excludes `-n`, `-s`
and both group limits. It permits `--seq` with either stream option.

Before any fallback, the planner calls `Mode::group_decision` with the first
stage reported by the [pipeline recognizer](../src/aggregate.rt). The contracts
prove that group limits are supported exactly when the original pipeline
starts with a grouping table and the input is JSON with `-s`, without `-n`,
`--seq` or `--stream`. With no limits the check always passes. Otherwise
either limit blocks an unsupported plan, with `--max-group-bytes` taking
precedence over `--max-groups`.

The proof assumes the recognizer reports the right stage. For example,
`length` has no grouping table, and `group_by(.k) | . | length` only becomes
an aggregate in a later rewrite. Neither accepts a limit.
[Native tests](../src/planner/tests.rt) exercise recognition and compare all
128 flag combinations with an independent table. [CLI tests](../tests/agent_cli.py)
check that rejected queries leave stdin unread. Static eligibility cannot
predict peak RSS, available disk space or the result on arbitrary data.
[Streaming tests](../tests/streaming.py) cover output, diagnostics and recovery.

### Limits of the proofs

The guarantees depend on [Rattle’s assumptions and known limitations](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md),
including the compiler front end and the machine model. Stack or heap
exhaustion can still stop execution. These proofs do not establish
termination of arbitrary filters, equivalence to jq or jaq, correctness of
every codec or any performance bound. We check compatibility with
[tests](#tests) and measure time and memory [separately](ai-benchmarks.md).

## Tests

Run the local suites with Python 3 after setup. For a release comparison,
pass the official [jq 1.8.2](https://github.com/jqlang/jq/releases/tag/jq-1.8.2) and
[jaq 3.2.0](https://github.com/01mf02/jaq/releases/tag/v3.2.0) executables to
`--stable`. The script prints their versions and uses the supplied binaries.
The `--reference` option selects the jaq development suite used for local verification.

```sh
./scripts/test.sh
./scripts/test.sh --stable /path/to/jq /path/to/jaq
./scripts/test.sh --reference /path/to/jaq-dev
```

The release suite compares stream filters, JSON text sequences and scripting
options with jq. It also checks 256 jaq filter signatures on 2,156 inputs.
See the [compatibility notes](compatibility.md#jaq-conversions) for the
differences between the release and development builds.

In GitHub Actions, the `core` job also runs `./scripts/test-stable.sh` after
the standalone checks. To reproduce it on Linux x86-64, first run
`./scripts/ci.sh core`, then run `./scripts/test-stable.sh` from the same
checkout. It checks the CLI against its verdict again, prints its SHA-256
and uses a temporary directory for the two downloads. Both must match the
[pinned digests](../scripts/stable.sha256) before either runs. This step
needs network access and reuses the existing build.

For a quick native run use `bazel test //:rjaq_test --test_output=all`.
The local suites cover all Unicode scalars, malformed encodings, signed
index limits, large integers, streaming order, lazy cancellation, format
conversion, file replacement, regexes and time zones.

To review a branch sync offline, call `compare(base, candidate)` in
[the native test comparison](../scripts/native_loss.py). Supply two complete
maps from repository-relative `src/**/*.rt` paths to file bytes. The helper
follows modules from `src/main.rt` without executing either tree. It compares
explicit `#[test]` functions and direct `check`, `assert!`, `assert_eq!` and
`assert_ne!` calls, including repeated calls and literal arguments.
A `loss` names a missing test or removed checks. For `review`, inspect both
bodies and any suggested replacement. Changes to loop expressions or
initializers can prompt review. Unsupported conditional attributes on
items or statements raise `ValueError`. The comparison does not evaluate
loop bounds, determine which branches or closures run, establish equivalent
coverage or detect changes inside called helpers. Run
`python3 tests/native_loss_checks.py` to exercise the offline cases.

For pull requests, `checks` uses the same verified base and checked-out test
merge as the production comparison. It reads the committed source and
[changelog](../scripts/changelog_loss.py) blobs without running programs
from either snapshot. On a `queue/*` PR it verifies each merge's two parents
and recomputes its tree in order. It also compares every member's clean
standalone merge on that base with the final test merge. A later member
can remove a change shared by both heads while leaving the totals unchanged.

For example, `queue member #661 native loss` identifies the member whose
test or check is missing. Restore it before landing. A definite native loss
fails the job. Inspect native `review` rows and all changelog findings,
including `loss`, by path and language. For an intentional rename or
replacement, give the reviewer the old and new test paths, qualified names,
body digests and a case-by-case explanation in the PR. An explanation cannot
clear a failing check. Run `python3 tests/retention_checks.py` to replay
both queue orders and the repaired histories offline.

A retained entry can still be wrong. For the grouped error example with
`--max-group-bytes` and `--raw-output0`, check `staged_errors` in
[the CLI regression](../tests/spill.py). A grouped addition error must
exit 5 with empty standard output. Verify the behavior directly. An early
`continue` can bypass assertions still present in the source.

The [upstream test driver](../tests/upstream/README.md) runs the original
Rust workspace as a control and exercises the Rattle executable through
adapted integration tests and the manual. It also checks all 257 retained
signatures across 230 names and rejects five retired signatures.
[Runtime comparisons](../tests/filters.py) exercise 257 signatures on 2,149
inputs against the pinned reference. The full run requires Make, Rust and
jotdown. The driver writes the upstream case report to
`out/upstream/results.jsonl`.

```sh
cargo +nightly-2026-08-15 install jotdown@0.10.0 --features=cli --locked
./scripts/test-upstream.sh ./bazel-bin/rjaq --docs --manual --shell --units --cargo-tests
python3 scripts/ci-upstream.py
```

The full inventory comprises 652 integration checks, 575 manual
examples, 96 shell commands and 133 supplemental CLI probes. Only the
original Rust suite exercises internal Rust APIs directly.

The documentation build and the individual shell examples use Bash as
`sh` on a temporary PATH to preserve backslashes in the logfmt input.
GitHub Actions enables `RJAQ_CI_UPSTREAM=1` for the required `core` job.
After the self-upgrade it runs `python3 scripts/ci-upstream.py` with the
same proof-checked executable. The script uses a fresh report and example
directory, checks all 1,456 cases and 1,064 distinct tests against the
pinned inventory and CLI SHA-256, then replays a copy with [jq expectations](../tests/upstream/README.md) using
`--run-tests`. Each `Testing` line must match the filter for that case
number in the verified report, including repeated filters and whitespace.
The final count must also match. The Cargo control results are separate.
A failure at any stage fails the job.

To repeat just that stage locally, install the tools above and run
`python3 scripts/ci-upstream.py` from the repository root after
`./scripts/ci.sh core`. The latter alone skips the upstream downloads.

### Compare two local builds

Verify the affected jq behavior before interpreting a speedup. Preserve the
same record order, reads, errors and exit status. Keep mismatches visible
and exclude them from speed comparisons.

Set `BEFORE` and `AFTER` to trusted local executables. Run the [offline
comparison](../tests/upgrade.py) from the repository root. Give each run a
fresh directory. To repeat a failure, pass its identifier to `--case`.

```sh
python3 tests/upgrade.py --before "$BEFORE" --after "$AFTER" --output out/upgrade
python3 tests/upgrade.py --before "$BEFORE" --after "$AFTER" --output out/one --case dotfile
python3 tests/upgrade_checks.py
```

The runner records each version and SHA-256 in `report.json`. Each case
uses a clean working directory per executable and a 5-second timeout.
Exit 0 means all selected cases passed or matched an allowed transition.
Exit 1 means a difference or an incorrect answer. Exit 2 signals a setup
or invocation error. The checks include exact stdout, default stderr,
status and files, even when both executables produce the same wrong bytes.

A local failure file such as `dotfile.json` includes arguments, hex-encoded
stdin and starting files, plus observed and expected streams and files.
A null status indicates a timeout. Inspect replays locally. Share only
`report.json`, which omits paths, input data and program output.

By default the 0.14.0 to 0.15.0 comparison flags both [documented
changes](compatibility.md#scripting-options). With `--allow-known` it
reports `transition` only for exact results in that direction.
For `dotfile`, CSV becomes JSON. For `in-place-conflict`, truncation
with success becomes rejection with the original file intact.
Explicit `--to csv` and `--to json` must still agree.

For a comparison crossing the 0.20.0 boundary, add `--jq-slurp after`.
The `per-file` case must change from two arrays to one array in file
order. In `stats-then-error`, a malformed final file must prevent the
entire grouping result and both earlier statistics from being published.
The diagnostic must still identify that file. Use `--jq-slurp both`
when comparing two builds with combined JSON input.

#### Structured events

For a release without query preflight on the left and a build with the
Agent CLI changes on the right, add `--agent-cli after`. Use
`--agent-cli both` when both builds include them. By default the runner
probes each program with `--check -n true` and expects the new fields
on silent success. A build without preflight must exit with status 2,
leave stdout empty and write exactly `Error: unknown option: check`
followed by LF to stderr. Both builds must leave stdin unread and the
working directory empty. A timeout or an unexpected response stops the
comparison before it creates the report directory.

Two builds can print the same version. Pin the profiles
when checking a known release pair or testing preflight itself. A pinned
run also probes both builds. If a selected build exits nonzero or writes
to either stream, or an unselected build succeeds silently, the runner
names the side and stops before writing a report.

```sh
python3 tests/upgrade.py --before "$BEFORE" --after "$AFTER" --agent-cli after --output out/events
```

The [event checks](../tests/upgrade_events.py) validate records in order.
Both builds must preserve framing, required JSON types and locations.
Extra keys, diagnostic wording and resource measurements may differ.
A peak must fit its budget. The selected profile also requires the
documented error codes, logical counters and matching `aggregate` plan.
A successful `--explain` replacing the older usage error is an
`addition` only when the new profile applies to the second build alone.

Report schema 2 records each preflight profile. For example, `recovery after stderr[1].status`
identifies the first stderr record in the second build. JSON false cannot
replace numeric 0. The [upgrade guide](scripting.md) describes the underlying
scripting behavior. Add `--discovery` to select report schema 3 and pin
which builds must list their options. This is independent of preflight.

### Compare memory and time by workload

Use the [paired runner](../scripts/compare_builds.py) on Linux with GNU time
and `prlimit`. Set `BEFORE` and `AFTER` to trusted executables. Supply the
full source commit for each in `OLD_SHA` and `NEW_SHA`, even if both print
the same version. Set `OLD_HASH` and `NEW_HASH` to the corresponding
executable SHA-256 digests from the release or verified build. The runner
checks both digests before the version probes and after the last case.
Use a new output file for every run.

Before hashing, the runner records each resolved file's device, inode,
size, modification time and status change time. It compares both files
with these records before and after each digest, version probe, warm-up
and measured call. The checks run outside the timer. A detected change
stops the run without publishing a report and identifies the side and
phase. Restoring the original bytes can still leave a different change
time. These checks cannot detect a temporary swap that leaves no observable
metadata difference, such as moving a parent directory aside and restoring
it between checks. Keep the programs in a stable directory dedicated to
the comparison.

```sh
python3 scripts/compare_builds.py run \
  --before "$BEFORE" --before-revision "$OLD_SHA" --before-sha256 "$OLD_HASH" \
  --after "$AFTER" --after-revision "$NEW_SHA" --after-sha256 "$NEW_HASH" \
  --output pair.json
python3 scripts/compare_builds.py read pair.json
python3 tests/build_comparison_checks.py
```

The default 25 cases use small local files. Add `--full` to run 61 cases.
The [fixtures](../scripts/paired_cases.py) write at most 64 KiB at a time.
Both programs read the same regular files on stdin. The cases separate
missing values, an indexed default, a signed event path, selection of
a large value and the complete record. Full runs use 8 and 64 MiB JSON
strings. CSV and TSV each use 64 KiB, 2 MiB and 16 MiB fields before
or after the identifier. Measure the small field, `length`, the large
field and the whole row separately.

The full grouping controls count 30,000 records with two keys or 30,000
distinct keys under a 65,536-byte limit. Check sorted counts and
`--group-stats` before comparing the matching `--no-spill` run. If the
first run spilled, disabling spill must give exit 5, `spill_disabled` and
empty stdout. Missing counters are `null`. A measured zero stays zero.

Each case starts with a warm-up pair, then five pairs in alternating order.
`--repeats` accepts odd counts from 1 to 9. The report keeps every elapsed
time in nanoseconds, including process startup, GNU time peak RSS in KiB,
block I/O counts and available grouping counters. Positive changes in the
unrounded medians flag regressions. Failed commands keep their outcomes
and samples without timing comparisons. A successful command that starts
failing under `--no-spill` is an exit regression. Readback rechecks the
case list, input and output digests, rows, diagnostics, order and summary
without running either program. Supply the same revision and digest
options to `read` to check the recorded identities against independent
values. Invalid evidence returns a nonzero status.

### Pull request checks

The [GitHub Actions workflow](../.github/workflows/ci.yml) runs two jobs
on every pull request, on pushes to `main` and on manual runs. Confirm both
jobs pass on the latest commit. A new push cancels superseded runs only
on the same pull request.
The `checks` job always verifies the dialect, documentation, charts, contract
inventory, semantic bindings, examples and jq policy. It compares contracts
against the event's base commit. Reproduce the static checks locally with

```sh
./scripts/ci.sh check
python3 tests/ci_checks.py --product
```

[The dispatcher](../tests/ci_checks.py) compares the checked merge or
push with its first parent. It includes both sides of a rename. Changes
to workflows, Bazel configuration, scripts or test tools run the full
offline fixtures. Updating `scripts/contract-baseline.tsv` alone still
runs the real contract checks. Manual workflow runs and the release CI
run all fixtures. To reproduce these self-tests locally with GNU time run

```sh
python3 tests/ci_checks.py
python3 tests/release_checks.py
```

They exercise failure propagation, upgrade and benchmark harnesses,
contract and proof retention and release evidence. Ordinary product
changes still run both required jobs, including the actual upgrade tests.

The `core` job uses the [prebuilt compiler](#build) to build the CLI and
test harness, checks both Rattle verdicts and runs the native tests.
It then reuses the same executable for the standalone CLI suite, including
streaming and spills, differential and planner comparisons and a self-upgrade
with 22 behavioral cases plus discovery. `--discovery both --current-inventory --jq-slurp both`
checks each side against the exact source inventory, so identical omissions fail. This offline
comparison needs no baseline, jq or jaq.

In GitHub Actions, `RJAQ_CI_FORWARD=1` also checks the upgrade from the
pinned Linux x86-64 release. To replay it locally, run `python3 scripts/ci_forward.py`
from the repository root after `./scripts/ci.sh core`. It downloads 0.17.0
with curl, verifies its SHA-256 before execution and compares it with the
same verified CLI using `--agent-cli both --discovery after --jq-slurp after`.
Even if
the versions match, only the candidate must list the current options.
Each fresh report must show 20 passes, both slurp transitions and one discovery addition.

Run `./scripts/ci.sh core` to use a local compiler. A planner mismatch
saves the case in `out/core/planner/failure.json` and the input in
`out/core/planner/input.jsonl`. Normally, replay both `ordinary` and
`optimized`. For a group-limit check, run only `direct` because the
whole-input wrapper cannot enforce the limit. Pass the saved arguments
to `program` and feed it the saved input. Compare the exit status in the
report and the adjacent stdout and stderr files with the expected results.
An upgrade failure prints the
case, report directory and replay command. Supply the case name and a new
directory. Release verification compares two distinct executables, the
previous release and the candidate, to produce a fresh `upgrade.json`.
It also checks the upstream suite and performance.

### Compare local JSONL tools

Use Linux with GNU time, util-linux and Python with `os.pidfd_open`. Start
with the reviewed stable comparison. Save the preceding release's `channel`,
`release` and `rjaq` fields as `previous.json` and the corresponding formula
as `previous.rb`. Independently verify both releases, tag commits, formulas
and downloaded files. The optional survey uses only local files.

Review `plan.json` before running it. In the private `paths.json`, map the
plan's tool names to absolute paths, for example `{"jq":{"program":"/opt/bin/jq"}}`.
Add one path per entry in the identity's `files`. Omit unavailable programs.
Choose available CPU IDs on different physical cores and unused output paths.

```sh
python3 tests/survey_checks.py
python3 scripts/survey.py plan --before previous.json --formula previous.rb --output plan.json
python3 scripts/survey.py run --plan plan.json --paths paths.json --cpus 0,2 --output report.json
python3 scripts/survey.py read report.json
```

The fixed input covers projection, sparse selection and a string and arithmetic
mapping. Extra controls check an empty result, strings resembling false and null,
a malformed suffix within a record, a bad record after a valid one and
query support. `rjaq-before` and
`rjaq-after` use the same CLI as jq, jaq, gojq, qj and sjq. DuckDB uses
SQL in a separate group. Use the six reviewed tools and regenerate old
plans without `--extra`. Supply just the executable and library paths
listed for each program. A missing program stays visible in the report.
The SQL controls can differ on invalid input. Compare bytes and exit
codes before timing each case.

Each case runs on the first CPU and the full set with a regular file and a
pipe. Check the probe before timing. Round 0 warms up the tool. Five shuffled
rounds follow, stopping a tool on its first failed sample. Keep every attempted
result, including mismatches, unsupported features, different semantics,
missing programs and execution failures. Only compare complete matches within
the same group, mode and CPU set. `wall_ns` includes startup and input delivery.
Divide `cpu_us` by elapsed microseconds to estimate average CPU use, including
the wrapper. GNU time records `peak_kib` and process block I/O. These tiny
cases do not force a spill. `read` counts outcomes without certifying a report.
Keep local path mappings and unreviewed records private.

### Offline general queries

On Linux with GNU time, you can run the queries below from the repository
root without running the AI benchmarks. Release CI runs both `general` and
`equivalent` on the candidate and the previous release. For a single
build, omit `--before "$BEFORE"` from both commands below. For a self-check,
set `BEFORE=./bazel-bin/rjaq`. Choose an available logical CPU for `taskset`.

```sh
bazel build //:rjaq
python3 tests/bench_queries.py
BEFORE=./out/v0.14.0/rjaq-linux-x86_64
taskset -c 26 python3 scripts/bench-queries.py --suite general --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 > general.jsonl
python3 scripts/bench-queries.py --suite general --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 --check-report general.jsonl
```

`copy`, `dynamic`, `update`, `sort` and `input` share a [shuffled trace](../tests/group_scale.py)
of 200,000 records (7,469,780 bytes). `int` reads empty stdin. After each run,
including warmup, Python checks the exit status, empty stderr and exact
stdout bytes against independently computed answers. Elapsed time includes
GNU time, process startup, reading, writing to a regular file and process
exit. Fixture generation and output checks happen outside the timer.

Each JSONL row identifies the case and role (`rjaq` or `before`).
`positions` gives the zero-based slot in the shuffled warmup round followed
by each measured round. `samples` holds elapsed milliseconds and peak RSS
in MiB per run. `ms` and `peak_MiB` are separate medians rounded to three
decimal places. With the same executable paths and options, `--check-report`
checks coverage, commands, order, digests, samples and medians without
timing the queries again.

The [paired sample](benchmarks/general-0de13da.jsonl) used commit `0de13da`
and the local `v0.14.0` release binary. Both print `rjaq 0.14.0` and have
distinct `binary_sha256` values. The host was a Linux x86-64 KVM guest
(AMD EPYC 9K65, 32 logical CPUs, CPU 26, Python 3.15.3, GNU time 1.9).
CPU affinity leaves host contention, clock frequency and cache state
uncontrolled. Treat these samples as a local check.

### Comparing filter spellings

The `equivalent` suite uses the same timing and validation procedure.
It shuffles all 14 commands per build together in each round. Omit
`--before "$BEFORE"` for a single build.

```sh
BEFORE=./out/v0.14.0/rjaq-linux-x86_64
taskset -c 26 python3 scripts/bench-queries.py --suite equivalent --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 > equivalent.jsonl
python3 scripts/bench-queries.py --suite equivalent --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 --check-report equivalent.jsonl
```

Each `family` shares one input. Python checks the answer for every `variant`,
including the final LF. The reference filters are `.usage.total` (4 path
variants, answer 314), `.rows | map(.n) | add` (4 sums, answer 16384) and
`group_by(.call_id) | length` (6 group queries, answer 100000).
For each build, `time_ratio` and `rss_ratio` divide the variant's unrounded
median by the corresponding median for `canonical_id` in that family.
Ratios are rounded to 6 decimal places. The full-input control
`group.ordinary` has `control` set to true and is excluded from optimization
targets.

The [paired baseline](benchmarks/equivalent-dbb7fb1.jsonl) used `dbb7fb1`
and the local `v0.14.0` release on the host above. These queries had the
three largest peak RSS ratios in both builds after excluding the control,
ordered by the current build.

| Query | `rjaq` | `before` |
| --- | ---: | ---: |
| `group_by(. \| .call_id) \| length` | 19.316× | 19.351× |
| `group_by(.call_id) \| . \| length` | 15.408× | 15.435× |
| `(group_by(.call_id) \| length) \| .` | 15.407× | 15.441× |

Matching output on these inputs does not establish that the filters
produce the same errors or report them in the same order. Timing alone
cannot identify the execution plan.

### Local verification and benchmarks

Before a release, use a clean, trusted checkout on a quiet Linux x86-64
machine with AVX2, the [build prerequisites](#build), the test tools above,
GNU time and curl. Allow space under `TMPDIR` for large inputs and spill
files. To check the upgrade to 0.19.0, set `BEFORE` to the verified 0.18.0
release and use a fresh output directory. Both programs support preflight
and list options. Expect 22 passes and one inventory addition for
`--max-row-bytes`. These checks do not seal an archive.

```sh
./scripts/ci.sh verify
./scripts/ci.sh bench
python3 tests/upgrade.py --before "$BEFORE" --after ./bazel-bin/rjaq --agent-cli both --discovery both --jq-slurp after --output out/dev-upgrade
```

GitHub Actions enables `RJAQ_CI_SCALE=1` in the required `core` job.
To replay only the scale stage, run `python3 scripts/ci_scale.py` from the
repository root after `./scripts/ci.sh core`. It uses the verified CLI and
the same workloads as `bench`, checks the pinned 0.10.0 control before use,
then removes the temporary reports. Allow room in `TMPDIR` for large inputs
and spills. The log reports elapsed time and samples free space on the
whole scratch filesystem once a second. Other processes affect this reading.
CI produces no release receipt or published performance measurements.

To investigate input-fold RSS on Linux, replay the 8192-row and 65536-row
cases on the same host with the verified build and a fixed control.

```sh
python3 tests/replay_input_rss.py ./bazel-bin/rjaq --pairs 8 --pages > candidate.jsonl
python3 tests/replay_input_rss.py "$BEFORE" --pairs 8 --pages > control.jsonl
```

Each line records the executable digest, both peaks in launch order and
growth in KiB (large minus small). The order alternates. Any failed pair
makes the replay exit 1 after recording all pairs. Peaks must be below
8192 KiB and growth must not exceed 2048 KiB. Only GNU time decides these
checks. Optional `--pages` adds the child's `smaps_rollup` snapshot with
the highest observed RSS, or `null` if unavailable. Compare `AnonHugePages`
between runs. A snapshot can miss a peak and cannot establish the cause of
an earlier failure.

The Linux scale check samples the two original input folds without a retry.
It also tracks each pair in the nested, flat and conditional sum checks
separately. A failure shows only the affected filter's observations.
If either measurement or the growth check fails, the error keeps both GNU
time readings and the signed growth in KiB when available. For each input
it also reports the number of valid observations and the highest observed
RSS, anonymous memory and anonymous huge pages in KiB from the same snapshot.
A short-lived child, restricted procfs access or an executable mismatch may
leave no valid snapshot. The error then reports zero observations and
unavailable page data. Sampling costs CPU time and may miss the peak.
On interruption, the diagnostic includes any observations so far and only
completed timer readings. The interruption still stops the check.
Successful reports stay unchanged. Omit `--pages` during a separate replay
to compare without sampling.

Run release verification only on a clean, committed candidate with its own
version and formula. The version must exceed the previous tag reachable
from the candidate's parent. For example, at [the 0.16.0 release commit](https://github.com/Constantine3/rjaq/commit/9a192ca4336db0fefc0c5d82cd9c221c36441012)
the preceding tag is `v0.15.1`. Later commits still printing 0.16.0 already
have `v0.16.0` in their history and cannot repeat that upgrade. The helper
clears old evidence and checks the previous tag and formula before either
CI job. The candidate itself can be untagged.

```sh
./scripts/setup.sh
tag=v$(./bazel-bin/rjaq --version | cut -d' ' -f2)
python3 scripts/release.py verify "$tag"
```

The [release helper](../scripts/release.py) runs the following steps in order.
You can also run each step separately to diagnose a failure.

- `./scripts/ci.sh verify` checks the Rattle verdicts for the executable and
  test harness, runs native, CLI and seeded [differential tests](../tests/differential.py),
  and checks the pinned jaq inventory. The upstream driver compares 2,149
  inputs across 257 signatures and 230 names once, checking the signatures
  against the pinned source. A standalone `./scripts/test.sh --reference`
  still runs the filter comparisons. Set `JAQ_SOURCE` to reuse a local
  clone or `JAQ_REFERENCE` to reuse a matching reference binary.
- `./scripts/ci.sh bench` verifies the SHA-256 of the 0.10.0 baseline,
  runs the stream, response and group scale tests, and compares the two
  binaries on budget, summary and trace workloads. Set `RJAQ_BASELINE`
  to reuse a downloaded binary. Keep other workloads idle while measuring.
- `tests/upgrade.py` compares the candidate with the previous release.
  The helper checks both program identities and every case in `upgrade.json`.

The helper writes `out/ci/verification.zip` after all steps pass on the
same source revision, compiler and executable. Use `--verification DIR`
or `CI_REPORTS` to choose another report directory. The archive includes
build identities, native results, differential seeds and counts, the
per-case upstream report and raw performance samples under `performance/`.
Each sample pair gives elapsed milliseconds and peak RSS in MiB.
The reports also record throughput, spill bytes and merge passes.
Starting with 0.16.0, the archive includes the [MIT license](../LICENSE)
and [third-party notices](../THIRD_PARTY_NOTICES.md) in `licenses/`. Keep
this directory with the binary when redistributing it. New archives
include the English notices. When repacking
an extracted archive, keep the complete directory and its original files.
Use the instructions from the corresponding tag for older releases.

A failed comparison leaves the seed, arguments, input, stdout, stderr
and exit statuses under `differential/` for local replay. Running either
step alone invalidates the local `verified.sha256` manifest. Rerun the full
command before a release. To check an extracted archive, run
`sha256sum -c verified.sha256` from its root.
