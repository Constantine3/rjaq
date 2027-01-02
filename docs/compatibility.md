# Compatibility with jq and jaq

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq home">](../README.md)

[Guide](guide.md) · [Script upgrades](scripting.md) · [AI benchmarks](ai-benchmarks.md)

For stable releases see [scripting options](#scripting-options),
[jaq conversions](#jaq-conversions), [stream filters](#stream-filters)
and [JSON text sequences](#json-text-sequences). The format examples below were reproduced
with [jaq at 6ff4cef](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc)
on x86-64 Linux. Those results describe that revision only. Run the examples
again with `rjaq` in place of `jaq` to compare. The [native tests](../src/tests.rt)
cover the conversion filters and the [CLI tests](../tests/flags.py) check
the bytes read and written by the executable.

## jq compatibility policy

**All features and syntax must be 100% compatible with jq.** This is a requirement
for every change. The [open differences](../tests/jq/gaps.jsonl) show where rjaq
still falls short. A jq program must run unchanged. Preserve accepted and rejected
syntax, precedence, scoping, builtin arity, CLI options and defaults. Check which
inputs are read, which values are emitted and in what order, including duplicates,
formatting, error prefixes, diagnostics, exit status and file effects. Isolate
extensions behind explicit choices that leave jq invocations intact.

Start with the [official manual](https://jqlang.org/manual/v1.8/) and
[jq tests](https://github.com/jqlang/jq/tree/34f7186b86743a083a589741b6cea95293524108/tests).
Reproduce disagreements with the [pinned jq release](../scripts/test-stable.sh)
on identical arguments, input and environment. Record any ambiguity or upstream
version difference. Follow the documented jq behavior, using the pinned executable
to check it. Investigate [upstream bugs](#upstream-bugs) before changing the target.
Keep jaq, ujq,
papers and older rjaq releases as separate comparisons. A proof, speedup or
version change cannot justify a new incompatibility.

### Upstream bugs

A release can contain bugs. Keep the exact observation separate from the
behavior we intend to guarantee.

1. Reduce the case to a command and input. Record versions, environment,
   output, diagnostics, status and effects. For a crash or risk of data loss,
   use a safe fixture or upstream evidence. Never reproduce the damage.
2. Check the manual, official tests, other affected versions and upstream
   reports or fixes. A surprising result or a disagreement with jaq alone
   proves nothing. If the evidence is inconclusive, mark the case **unresolved**.
   Retain the observation and defer the disputed change and proof.
3. For a confirmed bug, cite the evidence and explain the intended behavior,
   affected versions and impact on scripts. Preserve the correct behavior.
   Add a regression for it and a separate comparison with the pinned jq.
   Document the difference in the compatibility guide and revisit it on upgrade.

Keep every mismatch visible in strict mode. Neither a suspected nor a confirmed
bug counts as a match or licenses a broader exception. Never rewrite a recording,
add an exemption or weaken a proof to make the comparison pass.

For `printf '2\n0\n3\n' | jq -c '6 / .'`, jq 1.8.2 prints both valid
results and reports the division error, but a later success hides the
failure status. [The upstream correction](https://github.com/jqlang/jq/pull/3753)
preserves the failure. rjaq also returns 5 in this case, including with
`-e`. The pinned `probe.record/controls` comparisons keep the status
differences visible. [File and transaction tests](../tests/agent_cli.py)
check that valid records survive and failed replacements do not commit.

A second confirmed issue affects a source that reads the original
input after an initializer produces another seed. On
`{"a":1,"b":2,"c":3,"d":4}` the filter
`reduce (.a,.b) as $x ((.c,.d); ((.+$x, .-$x)|.))` produces `0` and
then fails on jq 1.8.2. With [the upstream fix](https://github.com/jqlang/jq/pull/3633)
both traversals see the input and yield `0`, then `1`. The
`jq.reduce/17` recording keeps the release observation. The
[semantic replay](../tests/semantic_replay.py) checks the corrected behavior.

### Checking a change

Add a minimal passing case and a boundary or failing case for the affected
behavior. Include effects such as `input` or a consumer stop when relevant.
Compare against jq before choosing a proof statement or optimizing. If the model
disagrees, keep the counterexample, state which assumptions fail and correct the
target, implementation and tests together. Retain useful conditional proofs.

```sh
python3 tests/jq_compatibility.py ./bazel-bin/rjaq
python3 tests/jq_compatibility.py ./bazel-bin/rjaq --jq "$JQ" --source "$JQ_SOURCE"
python3 tests/jq_compatibility.py ./bazel-bin/rjaq --strict
```

The first command works offline. Set `JQ` to the [pinned Linux x86-64 binary](../scripts/stable.sha256)
and `JQ_SOURCE` to the matching [source tree](https://github.com/jqlang/jq/tree/34f7186b86743a083a589741b6cea95293524108)
for the second. It checks the original test locations with `jq --run-tests`, then
runs both CLIs. Hosted CI repeats the CLI comparison with the pinned binary.
Strict mode fails on every remaining difference or unchecked runtime case.

To reproduce only the [historical study](../tests/jq/audit.json), set `BASE`
to the recorded main executable and `JAQ` to the recorded jaq. This separate
command checks their hashes and keeps jaq out of the acceptance criteria.

```sh
python3 tests/jq_compatibility.py "$BASE" --jq "$JQ" --audit-jaq "$JAQ"
```

Each [case](../tests/jq/cases.jsonl) records its ID, flags, program, stdin and
jq's exit status, stdout and stderr. The [runner](../tests/jq_compatibility.py)
compares bytes, using length and SHA-256 for large or non-UTF-8 streams.
One imported module diagnostic omits the temporary root on both sides.
Each recorded difference names one case, one channel and its exact old observation.
A changed discrepancy fails the check. Delete a resolved entry in the fixing PR.
[History checks](../scripts/contract_delta.py) preserve the cases and prevent adding
or widening differences. Never copy a candidate's output into the jq expectations.

### What the audit found

On [main `43548f8`](https://github.com/Constantine3/rjaq/commit/43548f8156a33e3f6aeb2f5c0246f36a741450a5),
the pinned jq passed all 879 original tests in 7 files. With the programs
run separately as `-L tests/modules -c -- FILTER`, rjaq rejected 49 of 860
programs accepted by jq and accepted 7 of 19 compile failures. These counts
include builtin and module resolution. For example, check `?//`, `$__loc__`
and `{(0):1}`. They give no percentage for the language as a whole.

Routine checks supply the original input except at `jq.test:1641`.
On `"abc"`, `try (. * 1000000000) catch .` returned a short error value in jq
and 3,000,000,003 output bytes in rjaq. We compile that program with empty
stdin to bound routine output. The runtime discrepancy remains open.
[Model replays and targeted probes](semantics.md#checking-the-target) form
separate groups. A green regression check can still report differences.

## A negative number becomes two records

```sh
printf '%s\n' '-042' | jaq -cs .
printf '%s\n' '[-042]' | jaq -c .
jaq -nc '"-042" | [fromjson]'
```

The first and third commands print `[0,42]` and exit successfully. The
second fails with status 5. The [XJON grammar](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/docs/formats.dj#L35-L40)
explicitly includes `-042`. For comparison, `042` and `+042` both produce a
single input, and `jaq -n -- '-042'` evaluates the filter literal as `-42`.
The [input reader](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/jaq-json/src/read.rs#L114-L128)
uses hifijson 0.5.1. Its [number scanner](https://github.com/01mf02/hifijson/blob/62eb097afa7f777f5da35f89cfd40296bc14048a/src/num.rs#L80-L104)
ends the integer part after a minus followed by zero.

rjaq reads one negative number and prints `[-42]` in all three examples.
It removes leading zeros from integers even when they exceed the signed
64-bit range. For example, `-009223372036854775809` compares equal to
`-9223372036854775809`. Decimal and exponent spelling survive an identity
filter.

## YAML changes string types and merges keys

```sh
printf '%s\n' '{"a ":1,"a":2}' | jaq --to yaml | jaq -c --from yaml
jaq -nc '["+1", ".5", "amy "] | toyaml | fromyaml'
```

The first pipeline succeeds but prints only `{"a":2}`. The space in
the first key disappears and the second value replaces the first. The
second command yields `[1,0.5,"amy"]`. The [YAML writer](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/jaq-fmts/src/write/yaml.rs#L148-L173)
leaves these scalars unquoted. rjaq quotes them, preserving both keys,
the string types and the trailing space.

### Block text at the end of a file

```sh
printf 'prompt: |\n  answer briefly' | jaq -c --from yaml '.prompt'
printf 'prompt: |\n  answer briefly\n' | jaq -c --from yaml '.prompt'
```

The pinned jaq reader returns `"answer briefly\n"` for both inputs.
rjaq follows the [YAML 1.2.2 block chomping rules](https://yaml.org/spec/1.2.2/#8112-block-chomping-indicator)
and preserves a final line break only when present. The first command
returns `"answer briefly"` with rjaq. The second returns `"answer briefly\n"`.

### Long mapping keys

[YAML limits implicit keys](https://yaml.org/spec/1.2.2/#822-block-mappings)
to 1,024 Unicode characters, including quotes and escapes. The pinned
jaq writer can produce a longer implicit key that its own block reader
rejects. rjaq marks these keys explicitly with a question mark.

### Each document has its own anchors

```sh
printf '%s\n' '--- &v 1' '--- *v' | jaq -c --from yaml .
```

The pinned jaq version prints `1` twice. rjaq prints the first value,
then reports an unknown alias in the second document and exits with
status 5. Define the anchor in the same document as its alias. The CLI
reads the full UTF-8 text up front and parses documents as requested,
so a filter that asks only for the first document succeeds.

## TOML cannot read back an empty key

```sh
printf '%s\n' '{"":1}' | jaq --to toml
printf '%s\n' '{"":1}' | jaq --to toml | jaq -c --from toml
```

The [TOML writer](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/jaq-fmts/src/write/toml.rs#L68-L78)
outputs ` = 1`. Reading that line fails with status 5, even though this
input falls within the [documented round-trip scope](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/docs/formats.dj#L239-L242).
rjaq emits `"" = 1`, which both readers accept.

## Destructuring in a product

```sh
printf '10\n' | rjaq -ce '((. as [$a] | $a) + empty),42'
printf '10\n' | rjaq -ce '((. as [$a] | $a) + empty),error("END")'
printf '1\n2\n4\n' | rjaq -nce '10 | ((. as [$a] | $a) + (input|empty)),input'
```

The array pattern fails on `10`. The right operand supplies no partner
for that failure, so the development build continues. Like jq 1.8.2 and
jaq 3.2.0, it prints `42` (status 0), reports `END` first (status 5), or
prints `2` (status 0), respectively. In the third command the right side
reads `1` before producing no output. rjaq 0.19.0 stopped at the indexing
error in all three cases. Replacing `empty` with `1` in the first command
still reports that error once.

Check scripts that catch an indexing error before editing files. On a single
JSON file containing `10`, `try ((. as [$a] | $a) + empty) catch 9` used to
print `9`. The empty partner now leaves no error for the handler. The filter
succeeds with no output, so `-i` or `-o` can replace the target with an empty
file even when `-e` returns 4. In this example, move the product into the
body to make the pattern fail before the product starts.

```sh
printf '10\n' | rjaq -ce 'try (. as [$a] | ($a + empty)) catch 9'
```

This prints `9` and exits 0. An uncaught read failure in a dynamic
key aborts the edit. For `((. as {(input):$a} | $a) + empty),42` on
`{}\n{`, the second record is malformed. The CLI reports line 2, byte 1,
exits 5 and leaves the destination untouched. A read error from the
operating system retains status 2.

An unpaired pattern error can also expose a later read. On `10\n{`,
`(((.,input) as [$a] | $a) + empty),42` continues past the pattern error
on `10` and reaches `input`. The incomplete record stops the edit before
`42`. An enclosing `try` can catch the read failure and permit replacement.

The right operand can consume a record even when a handler catches
the pattern error. With `-nce` and records `101` and `102`,
`10 | (try ((. as [$a] | $a) + input) catch 9),input` prints `9` then `102`.
The right side has already read `101` when the handler runs. In this example,
`10 | (try (. as [$a] | ($a + input)) catch 9),input` keeps the old output
of `9` then `101`.

The location of a jump matters during destructuring.

```sh
printf '10\n' | rjaq -ce 'label $out | 11, ((. as {(break $out):$a} | $a) + empty), 99'
printf '10\n' | rjaq -ce 'label $out | 11, ((. as $a | try break $out catch empty) + empty), 99'
```

The first command jumps directly to `$out` while preparing the dynamic
key. rjaq still prints only `11`. In the second command the binding
succeeds. The [jump inside `try`](#breaking-inside-try) has no partner,
so rjaq now prints `11` and `99`. jq 1.8.2 and jaq 3.2.0 print `11` and
`99` in both examples. All three tools exit successfully.

## Grouping nonstandard numeric keys

Standard JSON does not include `NaN`. In XJON, `NaN` compares unequal to
itself, including inside arrays and objects. Each such key therefore forms
a separate group. Starting with 0.4.0, when both keys compare less than
each other, `group_by` orders them by reverse encounter order. This keeps
the streaming summary and the ordinary evaluator consistent even when
the number of duplicate rows changes. jaq 3.2.0 and older rjaq releases
can produce a different relative order for these groups. If the order
matters across implementations, normalize nonstandard keys before grouping.

## Breaking from an update target

```sh
printf '0\n' | rjaq -c 'label $out | 1, ((break $out) |= 3), 2'
printf '0\n' | rjaq -c 'label $out | 1, (try ((break $out) |= 3) catch 9), 2'
```

Both commands print only `1` and exit successfully in the development build
and jaq 3.2.0. The [update rule](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/semantics.md#L529-L545)
sends control to the matching lexical label. The updater and the `catch`
handler never run. jq 1.8.2 agrees on the first command but prints
`1`, `9`, `2` on the second. rjaq 0.19.0 reported an invalid path after
`1` on the first command (status 5) and printed `1`, `9`, `2` on the second.

A jump in the target of `|=` skips its right-hand side. The jump also works
in `del` and in assignments such as `=`, `+=` and `//=`, which evaluate
their right-hand side first.

For a single JSON file, `label $out | ((break $out) |= 3)` produces no
output. **`-i` empties the input file and `-o` empties the destination**,
even when `-e` returns 4. To cancel replacement, use an uncaught
`error("stop")` in place of `break $out`. To keep skipped records unchanged,
use `if .skip then . else (.v |= . + 1) end`.

## Reading a dynamic key

```sh
printf '[1,]' | rjaq --json-errors -nce 'empty[input],42'
printf '{}\n{' | rjaq --json-errors -ce '(.a[input] + empty),42'
```

Earlier builds printed `42` and exited 0. The development build reports
`invalid_input` and exits 5 at line 1, byte 3 and line 2, byte 1 respectively.
Reading a directory on Linux fails with status 2. In these cases
stdout retains earlier output. For a single JSON file, `-i` keeps the source
and `-o` leaves the destination unchanged or absent.

A single-valued key can read before the base yields. On `0 1` with `-nc`,
`empty[input|.x],[inputs]` still yields `[1]` because the lookup error waits
for a selection. The multi-valued `empty[inputs],[inputs]` yields `[0,1]`.
To cancel replacement on read failure, let the error escape. A catch such
as `try empty[input] catch empty` can still replace a file with empty output.
`empty[input]?` makes the lookup optional and leaves the read error uncaught.
See also [failed reads in products](#failed-reads-in-products).

## Failed reads in products

```sh
printf '{}\n{' | rjaq -ce '(input + empty),42'
printf '{}\n{' | rjaq -ce '7,(inputs + empty),42'
printf '{}\n{' | rjaq -ce 'try (input + empty) catch 99'
```

The first command prints nothing. The second prints only `7`. Both read
the incomplete record inside the filter, report line 2, byte 1 and exit 5.
With `--json-errors` the code is `invalid_input`. An I/O failure keeps
status 2. The third command catches the failure and prints `99`.
In rjaq 0.19.0 the first two commands also printed `42`, and the third
produced no output. An empty partner could hide the read failure.

The same rule applies to reads in object fields and string interpolation.
An evaluation error still needs a partner. In `error("E") + input`, a
successful read exposes `"E"`, a failed read reports the input failure,
and end of input produces no output. In `(empty + input),42` the filter
never reads. The outer loop can report bad input after printing `42`.
With `-n`, `first(7,input)` leaves the first record unread.

A pending `halt` or `break` can still disappear with an empty partner.
For example, `(halt + empty),42` prints `42`. In `try (halt + input) catch 99`,
a value or a failed read lets the earlier `halt` cancel the edit.
This also covers a failed read in `.a[input]`. In `try (input + halt) catch 99`
a read failure comes first and the handler can write `99`.

```sh
printf '{' | rjaq -nce 'label $o | 11, (try ((break $o) + input) catch 8),42'
printf '10\n20\n30\n' | rjaq -nce '(label $o | (break $o) + input),input'
```

In the first command the jump carries the failed read to its label.
Only `11` reaches stdout. The command reports line 1, byte 1 and exits 5.
An explicit handler outside the label can catch that failure. In rjaq
0.19.0 the jump could hide the failure and commit just the prefix.
The second command still consumes `10` and prints `20`. A malformed
second record fails on the last `input` and cancels the edit.

Order matters. In `error("cancel") + (break $o)` the left error wins.
In `error("cancel") + ((break $o) + input)` a failed read can reach the
label before the outer product gets a partner. A successful read still
exposes `"cancel"`. A read that has already failed while buffering an
update, a fold branch or a path source also survives a consumer stopping
at `first`.

With `-nce` on a single malformed record, the buffered source in
`path(foreach ((1,input)|.) as $x (.;empty)),42` has already attempted
the read. It exits 5 with no output. Even with `(.;.)`, the buffered
`[]` stays unpublished. Removing `|.` from the first example makes
`(1,input)` incremental. The empty step stops it before the read, so
the filter prints `42` and leaves the record unread.

**An uncaught read failure in these products cancels the edit.** With
the first two filters, `-i` keeps the source and `-o` neither replaces
nor creates a file. Earlier stdout stays visible. A handler that returns
`false` or no output can write `false` or an empty file before `-e`
returns 1 or 4. This includes `(input + empty)?`, which catches the
failure and produces no output. Use a handler only if you intend to
commit its result.

## Breaking inside try

```sh
printf '10\n' | rjaq -ce 'label $o | ((try break $o catch 9) + empty),42'
printf '10\n' | rjaq -ce 'label $o | 11, ((try break $o catch 9) + 1),42'
printf '10\n20\n' | rjaq -nce '(label $o | (try break $o catch 9) + input),input'
```

The first command prints `42` and exits 0. With no partner for the jump,
evaluation continues. In rjaq 0.19.0 it exited 4 without output and
`-i` or `-o` could write an empty file. The second command still prints
only `11`. The paired jump reaches its label. Neither jump invokes the
handler. Removing `try` and `catch 9` gives the same results.

The third command consumes `10` while pairing and prints `20`. A failed
read can now surface there. The [file replacement rules](#failed-reads-in-products)
still apply. An uncaught read failure cancels replacement, and a successful
filter with no output can still write an empty file.

## Scripting options

The [CLI cases](../tests/agent_cli.py) compare [rjaq 0.15.0](guide.md#build)
with the official [jq 1.8.2](https://github.com/jqlang/jq/releases/tag/jq-1.8.2) and
[jaq 3.2.0](https://github.com/01mf02/jaq/releases/tag/v3.2.0) releases.
The [upstream suite](../tests/upstream/README.md) uses a later jaq development snapshot.

For rjaq 0.17.0 and jq 1.8.2, compare exit codes and partial output with
a UTF-8 BOM, a raw NUL or a JSON escape in the
[scripting notes](scripting.md#json-input-with-a-bom-or-nul).

The [rjaq v0.14.0 release](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0)
rejects `trimstr` and `totype` and writes CSV for `-o .csv`.
In 0.15.0, [#20](https://github.com/Constantine3/rjaq/pull/20) adds both
filters and changes the default for that filename to JSON. The
[guide](guide.md#filters-and-dotfiles) shows alternatives for 0.14.0
and how to force JSON with `--to json` on either version.

```sh
python3 tests/agent_cli.py ./bazel-bin/rjaq --jq jq --reference jaq
```

- jq's [`trimstr` cases](https://github.com/jqlang/jq/blob/jq-1.8.2/tests/jq.test#L1528-L1542)
  cover both ends and the empty pattern. The rjaq source tests also check
  overlapping patterns, multiple arguments from a generator and multibyte text.
- jaq's [`-o` examples](https://github.com/01mf02/jaq/blob/v3.2.0/docs/cli.dj#L198-L220)
  use the destination extension to select TOML or JSON. Both jaq 3.2.0 and
  rjaq 0.15.0 can write a full-length filename and replace one of several
  inputs after all succeed.
  A leading dot alone does not introduce an extension on input or output.
- With file inputs, `-i` rewrites each input and a separate `-o` destination
  ends up empty on success. If the destination names an input, jaq 3.2.0
  and the rjaq 0.14.0 release can erase that input and exit 0. To prevent
  this, rjaq 0.15.0 exits 2 before rewriting any file.
  It compares the filename and the resolved parent directory. A symlink
  to the parent still triggers the check. Distinct hard links and symlinks
  in the final component remain separate entries.
- All three support string positionals with `--args` and named JSON with
  `--argjson`. jq and rjaq allow `--jsonargs` and `--args` to switch modes
  mid-command. Both exit with status 2 for truncated or multiple positional
  values. rjaq accepts the same XJON extensions as its named JSON reader,
  including `+3`. The existing invalid `--argjson` status remains 5.
- When `--arg`, `--rawfile`, `--slurpfile` and `--argjson` bind the same
  name, rjaq 0.17.0 and jaq 3.2.0 apply them in that fixed order, so
  `--argjson` wins even when it appears first, and repeating one option
  keeps its last value. jq 1.8.2 differed in 10 of the 16 ordered pairs
  checked for this note, keeping the earlier `--arg` value in cases such
  as `--arg x alpha --argjson x 2`. Use distinct names and choose in the
  filter for portable scripts. See the [guide](guide.md#scripting-options)
  for examples covering `$x` and `$ARGS.named.x`.
- jq and rjaq support `--unbuffered` and emit results while stdin stays open.
  rjaq also flushes at record boundaries by default. Its budgeted grouping
  plans retain the existing all-or-nothing output rule.
- jaq 3.2.0 rejects `--jsonargs` and `--unbuffered`. The
  [JSON error format](guide.md#scripting-options) is specific to rjaq.
  Neither reference accepts `--json-errors`. Default rjaq text errors and
  untagged grouping statistics remain available without this flag.
  The optional diagnostic `code` identifies unsupported limits
  (`unsupported_group_plan`, including both the `usage` and `io` paths),
  distinct-key overflow (`group_limit_exceeded`), a working set that cannot
  fit (`group_budget_exceeded`), a prohibited spill (`spill_disabled`) or a
  spill file failure (`spill_io_error`). Compilation and input parsing use
  `invalid_filter` and `invalid_input` respectively. This includes recovered
  sequence diagnostics with status 0. Fall back to `category` and `status`
  for missing or unknown codes. Filter-defined errors, statistics and
  `--stream-errors` data do not acquire a code.

## jaq conversions

`totype(p; e)` is available in
[jaq 3.2.0](https://github.com/01mf02/jaq/blob/v3.2.0/jaq-json/src/defs.jq#L1-L4)
and [rjaq 0.15.0](#scripting-options).
It can emit several results from one string. For
example, `"1 false 2" | totype(isnumber; null)` yields `1`, `null`, then
`2`. A JSON parse error propagates to the caller.

For `tonumber`, rjaq keeps the single-number behavior shared with jq 1.8.2.
With input `"1 2"`, `[try tonumber catch null]` gives `[null]` in both
tools. jaq 3.2.0 returns `[1,2]`. The builtin tests check these results
separately, including trailing whitespace and malformed text.

The jaq release and the development build used for local verification both report `jaq 3.2.0`.
Use `--jaq-release` with the official binary and its matching source tree.
The [filter suite](../tests/filters.py) checks 256 signatures from the
release, excluding the five retired signatures. The development suite keeps
its separate inventory with `fromlogfmt` and `tologfmt` in place of `totype`.

```sh
release=$(command -v jaq)
python3 tests/builtins.py ./bazel-bin/rjaq --jaq-release "$release"
python3 tests/filters.py ./bazel-bin/rjaq --jaq-release "$release" --source /path/to/jaq-3.2.0
```

## Stream filters

The [stream cases](../tests/streaming.py) include the
[jq 1.8.2 manual examples](https://github.com/jqlang/jq/blob/jq-1.8.2/tests/man.test#L956-L968).
They check output bytes, exit status and diagnostics, including each CLI's
error prefix. jaq 3.2.0 reports all three filters as undefined (status 3).

```sh
python3 tests/streaming.py ./bazel-bin/rjaq --jq jq
python3 tests/stream_scale.py ./bazel-bin/rjaq
```

- `tostream` traverses an already parsed value in insertion order. Parsing
  has resolved duplicate keys. With `--stream`, repeated keys reach
  `fromstream(inputs)` in order. The last value at an identical path wins.
  Distinct children of a repeated key can survive together.
- `fromstream(f)` emits a root on `[[],value]` or a close event at depth one.
  It drops an unfinished root at end of input. It retains the current root
  in memory. Use the [row example](guide.md#reconstruct-values-from-events)
  for large arrays of nonempty objects. The Linux scale test round-trips
  16,384 rows under an 8 MiB peak RSS limit.
- `n | truncate_stream(f)` runs `f` on `null` with the caller's bindings.
  For nonnegative integer `n`, it discards events at depth `n` or less and
  removes the first `n` components from each remaining path.
- Reconstruction supports JSON paths with string keys and array indices.
  It accepts paths up to 512 components and allows at most 1,048,576 implicit
  nulls per event when filling gaps in arrays. This padding limit is specific
  to rjaq. Dense arrays do not consume it. Slice objects in paths and exact
  jq diagnostics for arbitrary malformed events are outside this scope.

## JSON text sequences

[Sequence cases](../tests/streaming.py) pin [jq 1.8.2](https://github.com/jqlang/jq/tree/jq-1.8.2)
and include its [shell examples](https://github.com/jqlang/jq/blob/jq-1.8.2/tests/shtest#L60-L97).
Run the stream commands above to compare stdout and stderr byte for byte,
including RS and LF, and to check exit status. Both jaq 3.2.0 and the
pinned development revision reject `--seq` with status 2.

- The reader skips the prefix before the first RS. With no RS at all, it
  reports an abandoned text at EOF. Empty frames are allowed. Keep a newline
  after each number. At EOF or an immediate RS, ordinary mode discards a
  potentially truncated number. Event mode emits it. Incomplete containers
  followed by whitespace and RS are silently discarded in ordinary mode.
- Plain warnings retain jq's `jq: ignoring parse error: ` prefix. A warning
  does not change the last result for `-e`. With `--json-errors`, status 0
  on a recoverable diagnostic describes that record. Evaluation failures
  still stop the command. `--stream-errors` sends recovery events to stdout.
- rjaq always discards the damaged suffix up to the next RS. For instance,
  after `\036bad\n99\n\0362\n`, jq 1.8.2 can emit both 99 and 2. rjaq emits
  only 2 and reports the first error once. It applies the same recovery
  to `input` and `inputs`, where jq may raise an evaluation error. Exact
  diagnostics for arbitrary malformed tokens, nonstandard numbers and
  incomplete string fragments can differ. Streaming events already emitted
  cannot be retracted. Use whole records to keep partial data out of a filter.
- The [Linux scale check](../tests/stream_scale.py) measures a 1 GiB string
  and skips a damaged text of the same size under an 8 MiB peak RSS limit
  with selected event paths. Materializing a whole value or slurping all
  records requires memory proportional to the data retained.
