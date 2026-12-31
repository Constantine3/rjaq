# Ordered JSONL output and the first error

English | [简体中文](jsonl_order.zh-CN.md)

Run from the repository root on Linux with local executables. The first
argument is the serial reference. The baseline check requires the published
0.17.0 Linux x86-64 asset and verifies its SHA-256 before execution.

```sh
python3 tests/jsonl_order.py ./bazel-bin/rjaq
python3 tests/jsonl_order.py ./bazel-bin/rjaq --baseline "$public" --candidate "$candidate"
python3 tests/jsonl_order.py ./bazel-bin/rjaq --candidate "$adapter" \
  '--candidate-arg={workers}' --workers 1 2 4 8
```

The last example uses an adapter accepting a count before the ordinary CLI
arguments. Repeat `--candidate-arg` to match a candidate's interface. Each
argument is passed directly without a shell. The driver adds no worker flag on its own.
The wide first row and separated failures span multiple 64 KiB test blocks.
They create uneven work without promising a specific completion order.
Each invocation has a ten-second timeout. The closed consumer drops its
read descriptor before launch. A directory read exercises a deterministic
I/O failure even when running as root.

The driver checks each executable against explicit expectations for
status and both byte streams. It then compares each candidate to the
serial run for the same source and flags. A syntax error after two good
rows must preserve those rows alone. In contrast, `.v, .v[]` can emit
a complete `4` before iteration fails on that value. The permutation tests
keep the line count and status while changing order, multiplicity, the
failure boundary or the completeness of the last value.

## Verify the candidate CLI

The [worker measurements](../docs/benchmarks/jsonl-threads/README.md)
compare the default with explicit requests on the same candidate. The
[peer table](../docs/benchmarks/jsonl-threads/peers/comparison.md)
separates correct results from differences on malformed input.

For the unreleased [worker option](../docs/guide.md#request-workers-for-one-json-file),
use the verified 0.19.0 executable as `stable` and the exact candidate as `candidate`.
Keep `--baseline` for the historical 0.17.0 replay. Compare all 90 cases at
each count, including pipe input and the prefix before the first error.

```sh
python3 tests/jsonl_order.py "$stable" --candidate "$candidate" \
  --candidate-arg=--threads '--candidate-arg={workers}' --workers 1 2 3 4 5 6 7 8
```

To check actual starts and exits, run the [dispatch test](jsonl_dispatch.py)
separately from timing. It requires Linux, `strace` with fault injection,
at least 8 available logical CPUs and unlimited soft limits for `RLIMIT_AS`
and `RLIMIT_DATA`.

```sh
python3 tests/jsonl_dispatch.py "$stable" "$candidate" > dispatch.json
```

The test checks both executable digests before and after the run. It varies
CPU affinity and requests independently, exercises startup failure and verifies
serial fallback. On the small file with `.n` values `"a"`, `0` and `"雪"`,
both `--to json -j` and `-j --to json` emit `"a"0"雪"` in 9 bytes with no LF.
The controls are 12 bytes for `--to json` and 5 bytes for `-j`. All stay serial.

## Observations on 2026-12-26

All 90 cases across the 16 fixtures agreed between the public asset and the
development build. No deliberate differences were needed. A file diagnostic
names its source. The corresponding pipe diagnostic omits the filename in
plain mode and uses `<stdin>` in structured mode. Keep the serial prefix,
the first failure and the last emitted value for `-e`, even across ranges
that produce no output.

[Evidence](jsonl_order.json) records the inputs' digests, builds, release
URLs and exact observations. Each `case/source/mode` row follows `columns`.
Each number indexes a zero-based `[returncode, stdout, stderr]` result.
A negative return code denotes a signal. A null cell is outside the native
comparison below. To replay one column with its pinned binary, run

```sh
python3 tests/jsonl_order_peers.py jq "$jq"
python3 tests/jsonl_order_peers.py qj "$qj"
```

The optional replay is separate from the serial assertions. The six
jq-style tools received the same arguments, including tests of unsupported
options. The published qj needs a newer glibc here, so the recorded run uses
its tagged source build. Check release metadata and each tool's help when
refreshing the set.

- jq, jaq, gojq and qj kept the two good rows in `bad-tail` on files and
  pipes. Only jaq among these four stopped before the later `11` in
  `evaluation-first`. All four and sjq rejected `--json-errors`.
- sjq also printed the selected string from the malformed row. zq printed
  the suffix `3` on a pipe but omitted it on a file. Its structured errors
  use a different format.
- The additional yq and jj probes cover simple `.v` projections only.
  yq used explicit JSON input and output in ordinary and exit modes.
  jj used its native `-n v` lookup and `-i` for files. It returned only
  the first value in `bad-tail`. Neither native probe claims jq filter
  or structured-error compatibility.

This is an offline correctness comparison. It changes no release inventory,
benchmark samples or interpreter behavior.

## Record independence on 2026-12-29

With four records numbered 1 through 4, `def f(g): input; def f(g): g; f(.n)`
emits every number. Change the call to `f(input) | .n` and only 2 and 4 remain.
The [internal classifier](../src/planner/records.rt) checks arguments in the caller
and definitions in declaration order. It permits mandatory object paths, constants
and a small set of operations with at most one result. Variable reads, expansions,
diagnostics, unknown calls and `-e` stay serial. This check neither starts workers
nor changes `--explain`.

The [effect probes](jsonl_effects.json) record commands, input, build identities
and decisions. Pipe the UTF-8 `input` to each executable with the argument list
in `cases` and the recorded environment. Compare both output streams and status.
jaq matched all 13 cases. jq, gojq, qj and sjq differed in debug spacing. The
qj release required a newer glibc, so the probe used the tagged source build.
zq returned success with no output for the extra read. qq rejected the stream
by default and treated it as an array with the separate `-i jsonl` option.

## Internal JSONL workers on 2026-12-31

This development test covers parts A, B and C of [#307](https://github.com/Constantine3/rjaq/issues/307).
In that build the public executable called `serial_files` after validation.
The worker module was compiled under `#[cfg(test)]` only. Native tests and a separate
[test adapter](jsonl_worker_adapter.rt) request workers through that same
validated entry point. There is no new public option, environment switch,
dispatch policy or version change.

### Ordering and memory

The [coordinator](../src/parallel.rt) checks the mode and then the expression
before examining a regular file descriptor. On the same file, `-e input`
selects `Serial::ExitStatus`, `input` selects `Serial::Input`, and `.n` can
start workers. Named output and in-place editing stay in the existing output
transaction. A 16-byte file passes a 16-byte minimum and starts no workers
at 17 bytes. Empty files, directories and unrecognized plans stay serial.

For 1, 2, 4 or 8 workers, the caller frames records with `JsonRanges`.
Each [worker](../src/parallel/worker.rt) owns one mailbox. The default is
64 records per batch with at most one outstanding batch per worker.
A full ring makes the caller consume the oldest reply first. Only this caller
writes and flushes, then commits the range. An empty result advances the
cursor without changing the last emitted value. `.n, .n` takes the real
`Serial::Expansion` path with zero starts. The worker subset admits at most
one result per input.

The 512 KiB input window includes separators and read-ahead. Copies of
uncommitted record bytes occupy at most one more window. Each worker reserves
`waiting / workers` of the separate 512 KiB reply budget, including unused
output vector capacity. This also reserves space for a delayed first reply.
[Query preparation](../src/parallel/query.rt) limits each literal path to
32 segments and 4,096 key bytes, and a repeated literal to 4,096 bytes.
The worker uses checked multiplication before allocating even if `length`
will discard the string. A conservative encoding check precedes printing.
Pretty containers and values that cannot fit defer to serial execution.

The reply budget covers retained output capacity only. A worker parses a
whole framed record locally, including fields that a serial projection can
skip. Its value tree, any local diagnostic string, temporary string and
encoding scratch space can coexist with the input and earlier replies.
Metadata, sorting, stacks and allocator overhead also contribute to RSS.
On a failure or budget stop, all workers are signalled and joined and
speculative results are dropped before `into_serial` resumes at the last
committed end on the same descriptor. Serial execution may need the full
selected value, intermediate, diagnostic and encoded output. One large
record can therefore exceed the worker budgets in process memory.

[Native tests](../src/parallel/tests.rt) hold the first batch until a later
reply is ready where concurrency permits. With 131,072 padding bytes,
41 records and a 512-byte reply budget, all workers participate and the
ring fills. Competing failures on `4` and `8` retain just `3\n` before the
error on `4` with status 5. A short writer gets one record, status 141 and
no diagnostic. Partial startup, malformed suffixes, literal dotted keys,
an 8,192-byte selected string and an empty tail after `false` also run.

Both growth probes use 30 bytes, the three LF-terminated records
`{"n":2}`, `{"n":1048576}` and `{"n":1}`. With a 256-byte input window
and a 1,024-byte reply budget, only the first record commits at byte end 7.
The serial suffix completes `"x" * .n` with 1,048,588 output bytes and
`("x" * .n) | length` with `2\n1048576\n1\n` (12 bytes). Both return 0
with empty stderr. The default-budget benchmark also observes that stop.
It submits the three records as one batch, so only one worker evaluates
them before serial resumption, regardless of the requested pool size.

### Reproduce the internal call

From a checkout with the pinned Rattle toolchain, set `before` to the
proof-checked executable from the preceding development revision in the
[build and survey record](../docs/benchmarks/jsonl-workers/evidence.json).
The additional [manual target](BUILD.bazel) links the actual test crate.
The public CLI, test harness and adapter each matched their own verdict.
Adding the target reproduced the test harness byte for byte. The
public executable measured 3,159,976 bytes before and 3,164,768 bytes after,
an increase of 4,792 bytes. Its `.text` section grew by 1,936 bytes.
The symbol check in the build record found 24 worker symbols in the adapter.
Neither public build contained those symbols.

```sh
bazel test //tests:jsonl_worker_adapter //:rjaq_test --nocache_test_results \
  '--remote_download_regex=.*(jsonl_worker_adapter|rjaq_test_harness)[.]verdict$' \
  '--remote_download_regex=.*rjaq[.]tests[.]test-list$'
./scripts/test.sh --check-native
adapter=./bazel-bin/tests/jsonl_worker_adapter
cmp "$adapter" "$adapter.verdict"
python3 tests/jsonl_order.py "$before" --candidate "$adapter" --candidate-arg=run --candidate-arg=0
for mode in run late; do
  python3 tests/jsonl_order.py "$before" --candidate "$adapter" \
    "--candidate-arg=$mode" '--candidate-arg={workers}' --workers 1 2 4 8
done
```

All 90 checks matched the preceding build and the stable release in serial
mode and under both schedules for every pool size. The `late` schedule uses
one record per batch. The 435 native tests include 9 worker tests.
The capture helper fixes monochrome output so an interactive
terminal cannot silently select serial formatting. Under a real PTY with
`NO_COLOR` unset, all nine passed. Separate CLI checks attached stdout to a
raw PTY. Automatic color and `-C` matched serial bytes with zero starts.
With `-M` or `NO_COLOR=1` all requested workers started. These checks
exercise the actual parser and printer settings.

The production contract on `command_status` preserves the last status with
`-e` and returns 0 otherwise, only after successful evaluation. At the actual
command boundary, `empty` returns 4 with `-e` and 0 without it.
A trailing empty result after `false` preserves 1 with `-e`. Production
coverage moves from 169/1,129 to 170/1,133 functions and from 594 to 596
clauses. Six additional contracts in the test build cover descriptor
eligibility, cursor advance, default limits, accepted request bounds, reply
arithmetic and formatting. All eight independent mutations compiled. Two
failed the respective production status obligations and six failed the
intended worker obligations. Ordering, cancellation, memory use and replay
rely on executable tests.

### Measure regular files

The [offline runner](../docs/benchmarks/jsonl-workers/run.py) uses Linux,
GNU time and Python with `pidfd_open` and `hashlib.file_digest`. Select
available CPU IDs on different physical cores. In `$bin` place the verified release
as `stable`, the previous and updated public builds as `before` and `public`,
the test adapter as `internal` and GNU time as `time`. The published asset
matched both the release digest and formula. Use an unused output directory.

```sh
taskset -c 0,2,4,6,8,10,12,14 python3 docs/benchmarks/jsonl-workers/run.py \
  --bin "$bin" --output "$local_out" --tools stable before public serial w1 w2 w4 w8 --measure
```

For the full survey, add each named tool and a `polars` directory with its
Python package and runtime. The recorded run used an alternate glibc loader
for qj, qsv, jdx, trdsql and tq. Its directory supplies the first library
path. qsv and jdx also used the two additional library directories in order.
Omit the loader arguments on compatible hosts. No peer is fetched by CI.

```sh
taskset -c 0,2,4,6,8,10,12,14 python3 docs/benchmarks/jsonl-workers/run.py \
  --bin "$bin" --loader "$loader" --extra-lib "$lib1" --extra-lib "$lib2" --output "$out" --measure
```

The [controls](../docs/benchmarks/jsonl-workers/controls.json) include the
CPU topology, thread settings, input and output hashes, counts of active and
joined workers and 15 file-effect checks across 12 invocations per check.
They compare status, both byte streams, filenames, contents and modes,
including an output alias of the input. Each benchmark uses a regular file.
sq and dasel read it on stdin. The 2,512,598-byte file has 32,768 records.
`field` runs `.n` (88,790 bytes) and `select` runs `select(.ok) | .n`
(1,024 results, 2,774 bytes). Every requested worker evaluates records
on both, and all records commit without resumption. `repeat` and `length`
use the small growth file above. `multiple` runs `.n, .n` and `input` runs
`-e -c input`. The last two measure serial fallback without worker startup.

The [probes](../docs/benchmarks/jsonl-workers/probes.jsonl) check exact stdout,
empty stderr and status 0 before timing. Of 216 combinations, 146 passed,
42 lacked a matching operation and 28 differed.
Every command finished within 30 seconds.
The [samples](../docs/benchmarks/jsonl-workers/samples.jsonl) retain the
warm-up (iteration 0) and 5 measured rounds, shuffled with seed 307.
Every timed run repeats the byte and status checks.
All 876 invocations, including the warm-up, matched.

### Development results

Each column shows its own median. Wall time includes process launch through
the observed exit of GNU time. First output is the first complete LF-terminated
record seen by the parent, including normal buffering. The raw rows also
record the first byte. Effective cores divide user plus system CPU time,
including the wrapper, by wall time. GNU time measures the child's peak RSS
and filesystem input and output operations. The mask selects 8 physical
cores on one AMD EPYC socket. `serial` uses the adapter with zero workers.
`w1`, `w2`, `w4` and `w8` use the same adapter with a pool request.

For `field`, `w4` shortened median wall time from 43.56 to 32.49 ms
against the adapter's serial mode. First output rose from 1.80 to 2.25 ms,
effective cores from 1.00 to 1.85 and peak RSS from 2.75 to 3.13 MiB.
On `select` the same wall-time comparison rose from 20.58 to 23.53 ms.
Including startup and serial resumption, `repeat` took 7.74 and 8.46 ms,
and `length` took 2.55 and 3.21 ms, respectively.

The updated public binary had higher median wall time on two cases.
`length` rose from 2.35 to 2.37 ms and `multiple` from 65.67 to 66.30 ms.
These are local observations on a shared host. The mixed results do not
justify automatic dispatch.

| Case | Program | Wall ms | First ms | Effective cores | RSS MiB |
|---|---|---:|---:|---:|---:|
| field | stable | 42.49 | 1.74 | 1.00 | 2.55 |
| field | before | 43.52 | 1.57 | 1.00 | 2.55 |
| field | public | 42.69 | 1.63 | 1.00 | 2.49 |
| field | serial | 43.56 | 1.80 | 1.00 | 2.75 |
| field | w1 | 63.82 | 2.01 | 1.05 | 3.09 |
| field | w2 | 33.27 | 2.10 | 1.78 | 3.18 |
| field | w4 | 32.49 | 2.25 | 1.85 | 3.13 |
| field | w8 | 33.06 | 2.51 | 1.88 | 3.28 |
| select | stable | 20.16 | 1.67 | 0.99 | 2.47 |
| select | before | 20.26 | 1.52 | 1.00 | 2.46 |
| select | public | 20.08 | 1.60 | 0.99 | 2.35 |
| select | serial | 20.58 | 1.74 | 0.99 | 2.55 |
| select | w1 | 55.79 | 1.99 | 1.06 | 3.15 |
| select | w2 | 26.92 | 2.06 | 1.86 | 3.18 |
| select | w4 | 23.53 | 2.03 | 2.14 | 3.18 |
| select | w8 | 25.29 | 2.65 | 2.06 | 3.22 |
| repeat | stable | 4.28 | 1.79 | 0.80 | 4.62 |
| repeat | before | 7.88 | 1.73 | 0.74 | 4.63 |
| repeat | public | 7.73 | 1.65 | 0.72 | 4.63 |
| repeat | serial | 7.74 | 1.76 | 0.73 | 4.77 |
| repeat | w1 | 7.73 | 1.87 | 0.76 | 5.47 |
| repeat | w2 | 8.52 | 2.09 | 0.77 | 5.48 |
| repeat | w4 | 8.46 | 2.04 | 0.82 | 5.61 |
| repeat | w8 | 9.36 | 2.21 | 0.95 | 5.54 |
| length | stable | 2.60 | 1.90 | 0.95 | 3.75 |
| length | before | 2.35 | 1.76 | 0.95 | 3.70 |
| length | public | 2.37 | 1.78 | 0.94 | 3.76 |
| length | serial | 2.55 | 1.90 | 0.95 | 3.83 |
| length | w1 | 2.83 | 1.91 | 0.98 | 4.65 |
| length | w2 | 2.86 | 1.97 | 1.04 | 4.66 |
| length | w4 | 3.21 | 2.02 | 1.16 | 4.61 |
| length | w8 | 3.21 | 2.07 | 1.51 | 4.67 |
| multiple | stable | 65.15 | 1.68 | 1.00 | 2.55 |
| multiple | before | 65.67 | 1.77 | 1.00 | 2.55 |
| multiple | public | 66.30 | 1.64 | 1.00 | 2.49 |
| multiple | serial | 67.71 | 1.81 | 1.00 | 2.75 |
| multiple | w1 | 65.87 | 1.73 | 1.00 | 2.82 |
| multiple | w2 | 66.88 | 1.68 | 1.00 | 2.76 |
| multiple | w4 | 66.53 | 1.62 | 1.00 | 2.76 |
| multiple | w8 | 67.34 | 1.79 | 1.00 | 2.81 |
| input | stable | 35.33 | 1.80 | 1.00 | 2.62 |
| input | before | 37.49 | 1.82 | 1.00 | 2.62 |
| input | public | 37.07 | 1.70 | 1.00 | 2.49 |
| input | serial | 36.08 | 1.89 | 1.00 | 2.70 |
| input | w1 | 36.40 | 1.80 | 1.00 | 2.76 |
| input | w2 | 35.87 | 1.70 | 1.00 | 2.77 |
| input | w4 | 36.47 | 1.77 | 1.00 | 2.76 |
| input | w8 | 37.13 | 1.80 | 1.00 | 2.76 |

### Peer results

The survey refreshed upstream releases and documentation for the observed
tools. The build record pins each source, binary or runtime, documentation
digest and decision. jqp and jless target interactive sessions. gron emits
path assignments. All three are excluded from every batch case. The tables
give median wall milliseconds. `≠` marks a mismatch and `—` an unavailable
operation.

The first group received identical arguments. zq returned success without
the expected extra reads. Matching bytes on these inputs alone do not
establish general filter compatibility.

| Tool | field | select | repeat | length | multiple | input |
|---|---:|---:|---:|---:|---:|---:|
| jq | 56.27 | 56.96 | 18.74 | 5.52 | 65.21 | 67.68 |
| jaq | 52.72 | 61.39 | 8.61 | 2.80 | 83.50 | 46.17 |
| gojq | 139.66 | 113.32 | 10.21 | 4.52 | 181.80 | 136.86 |
| qj | 6.86 | 7.64 | 9.39 | 4.08 | 12.49 | 24.30 |
| sjq | 6.45 | 5.58 | 12.96 | 8.53 | 8.57 | 51.19 |
| zq | 5.92 | 6.10 | 14.32 | 5.56 | 7.33 | ≠ |

The remaining tools used native equivalents. qsv retained a header on
projections, dsq returned wrapped records, sq quoted the repeated string as
CSV and logq omitted its JSON quotes. jq-style extra reads were attempted
for qq and tq. The probes retain the exact commands and mismatch details.
Avoid comparing a changed framing or reordered result as a speedup.

| Tool | field | select | repeat | length | multiple | input |
|---|---:|---:|---:|---:|---:|---:|
| qq | 119.58 | 86.60 | 20.05 | 11.94 | 158.71 | ≠ |
| tq | 3374.32 | 2666.45 | ≠ | ≠ | 4018.16 | 2594.37 |
| fq | 23652.80 | 19611.33 | 41.46 | 36.24 | 28468.48 | — |
| yq | 546.53 | 196.16 | 13.77 | 6.08 | 847.32 | — |
| fx | 443.42 | 276.34 | 42.77 | 9.60 | 530.40 | — |
| jello | 413.09 | 154.06 | 62.22 | 54.12 | 587.35 | — |
| mlr | 177.08 | 160.03 | 27.29 | 20.89 | 161.36 | — |
| polars | 207.99 | 206.35 | 245.84 | 239.30 | 203.69 | — |
| duckdb | 75.58 | 75.02 | 57.41 | 51.98 | 75.70 | — |
| qsv | ≠ | ≠ | ≠ | ≠ | ≠ | — |
| dsq | ≠ | ≠ | ≠ | ≠ | ≠ | — |
| sq | 546.79 | 508.13 | ≠ | 76.78 | 583.03 | — |
| trdsql | 92.91 | 80.50 | 23.36 | 18.01 | 105.12 | — |
| logq | 7.23 | 7.22 | ≠ | 16.72 | ≠ | — |
| jsift | 5.73 | 4.04 | — | — | — | — |
| super | 35.07 | 33.61 | ≠ | ≠ | 43.19 | — |
| jg | 23.12 | — | — | — | — | — |
| jdx | ≠ | ≠ | — | — | — | — |
| jql | 17.80 | ≠ | — | — | — | — |
| jp | ≠ | ≠ | — | — | — | — |
| jj | ≠ | ≠ | — | — | — | — |
| dasel | ≠ | ≠ | — | — | — | — |
