# Ordered JSONL peer survey

[简体中文](README.zh-CN.md) · [Results](comparison.md) · [Program identities](programs.json) · [Commands and host](evidence.json)

On 2026-12-31 we checked published programs for [worker dispatch](https://github.com/Constantine3/rjaq/issues/308) and [short-record handoffs](https://github.com/Constantine3/rjaq/issues/712). This is an external CLI control. The candidate measurements establish the actual worker counts, handoffs and pending bytes. These observations on one shared Linux machine are unsuitable as timing thresholds.

## Recompute offline

Use Python 3.11 or newer in this directory. The verifier finds the repository by looking for `scripts/jsonl_first_result.py` in its ancestors. A standalone copy can supply `--repo`. The following checks regenerate the inputs, validate the observations and reproduce both tables without invoking the peer programs.

```sh
sha256sum --quiet -c SHA256SUMS
python3 -IBS verify.py
scratch=$(mktemp -d)
python3 -IBS present.py --subset 308 > "$scratch/table.md"
python3 -IBS present.py --subset 308 --zh > "$scratch/table.zh-CN.md"
cmp comparison.md "$scratch/table.md"
cmp comparison.zh-CN.md "$scratch/table.zh-CN.md"
python3 -IBS present.py --subset 712 --json > "$scratch/short.json"
python3 -IBS present.py --metric first_ns > "$scratch/first.md"
```

The `308` view covers all seven cases. The `712` view selects the first four cases from the same randomized sequence. Both retain file and pipe observations. Use `--metric` to display `peak_kib`, `mib_per_s`, `core_equivalents`, `block_in` or `block_out`. Each entry in [summary.json](summary.json) has the same zero-based index as its command in [evidence.json](evidence.json).

## Inputs and eligibility

- [cases.py](cases.py) reproduces the 32,768 short rows and growth file from the internal worker tests. Field, sparse and strings read the same file. They use `.n`, `select(.ok) | .n` and `"x" * .n`. One row in 32 passes the predicate.
- Skew changes the first padding field to 393,216 bytes. Outlier changes the padding at index 16,384 to 524,288 bytes, making that record larger than the input window. Both use `.n`.
- Tiny projects a string, an integer and a non-ASCII string. The Growth case repeats the string 2, 1,048,576 and 1 times. The Strings case uses the short records and stays within the per-reply budget.
- The [three-row pilot](pilot.json) retains all 268 attempts, including the 12 original argument vectors revised for trdsql, SuperDB and jonq. [controls.py](controls.py) then exercises the same commands on seven nonperiodic rows with a leading miss, duplicate values and a nested decoy key. Seven [small-input successes](controls.json) failed on the real sizes. The long lines exceeded qq’s scanner limit and jonq reported a chunk limit.
- A [preliminary run](preflight.json) stopped after 468 probes, 345 warm-ups and 209 measurements to add malformed-input checks. Those times are excluded. The complete run starts with [fresh probes](probes.jsonl). [audit.py](audit.py) reconstructs both streams for the three-row, nonperiodic and full valid-input probes and checks their lengths and hashes.
- [invalid.py](invalid.py) puts a malformed second row between two valid rows, with a trailing comma in an array after the selected field. [Each command](invalid.json) ran before the fresh warm-up. The released CLI emitted only the first result, exited 5 and diagnosed line 2, byte 27. A preserved prefix with a different diagnostic does not establish matching error semantics. The tables withhold times for successes on the malformed input and for missing prefixes or diagnostics.

## Reading the measurements

[commands.py](commands.py) separates identical arguments, explicit `--threads 8` requests, native file arguments and redirected files. Pipe runs feed a real stdin pipe from the same file. The last file group redirects the regular file to stdin without a pipe. The parent pumps input while draining both outputs. The survey uses the original unsplit inputs and checks the unmodified output. A valid-input run must send all pipe input, exit zero, leave stderr empty and match every stdout byte including the last LF.

[run.py](run.py) pins the sampler and children to eight distinct physical cores. The recorded affinity limits scheduling. The environment bounds supported thread pools, and the explicit request gives no assurance of actual worker dispatch. The sampler shuffles all eligible combinations before each round with seed 308. [samples.jsonl](samples.jsonl) starts with round zero for warm-up, then five measured rounds. A mismatch in any round excludes the combination. The `columns` array names each field, `job` indexes `jobs` and the two stream IDs index `streams`. All indices start at zero.

[meter.py](meter.py) verifies the resolved GNU time file and its SHA-256 immediately before and after each invocation. The sampler executes that same resolved path. For longer runs, `observed_timer` records a live same-file check through procfs. Wall time includes startup, pipe feeding where used, output draining and waiting for exit. First-result latency is measured at the first LF ending a valid JSON value, including buffering. CPU time from wait4 includes the wrapper and child. CPU time divided by elapsed time estimates core use. Input throughput and CPU ratios are computed per run before taking medians.

GNU time reports peak RSS in KiB and file system input and output counts with `%M %I %O`. The `remaining_bytes` field counts regular files left in the isolated work directory before cleanup, excluding the timer report. Block counters include other I/O and the final directory size misses files deleted during execution. A watchdog checks the direct child every 50 ms. Limits are 120 seconds and 4 GiB RSS, with another peak check after exit.

## Take new measurements

Use the recorded CPython 3.13 environment for the original sampler. Offline verification also works with 3.11 and 3.12. Those decoders point to the closing bracket instead of the trailing comma. The recorded CLI diagnostic and its byte offset must still match exactly.

Following [the survey policy](https://github.com/Constantine3/rjaq/issues/296), the inventory records release URLs, checked documentation, observed versions, revisions and executable digests. ELF build IDs remain null where unavailable. The rjaq asset matches its published checksum and installation formula. The [dependency lock](package-lock.json) pins the npm entry points and dependencies. Prepare the recorded binaries, loader libraries and Python wheels locally. Run `npm ci --ignore-scripts` in a private copy of the package files. Use absolute paths in a private copy of [paths.example.json](paths.example.json). The sampler verifies runtime identities and blocks new sockets and outbound connections with libseccomp.

From this directory, supply the private configuration, repository, new data and results directories, eight logical CPUs on separate cores, and one CPU for the independent controls. Capture a new run separately from the published evidence.

```sh
python3 -IBS run.py "$paths" "$repo" "$data" "$results" "$cpus"
python3 -IBS controls.py "$paths" "$repo" "$results" "$cpu" > "$results/controls.json"
```
