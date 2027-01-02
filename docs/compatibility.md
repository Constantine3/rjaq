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

For the filter `[-.0,-.000e5,-0.] | map(tojson)`, jq 1.8.2 prints
`["0.0","0E+2","0"]`. The [upstream unary negation test](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/tests/jq.test#L2786-L2789)
keeps the sign of zero. For these newly supported decimal forms rjaq
prints `["-0.0","-0E+2","-0"]`. The [CLI comparison](../tests/agent_cli.py)
checks both results. This does not cover all arithmetic on signed zeros.

On `[-0.5,-1e100,1e100,-0.0,1114111.9]`, `implode | explode` with
jq 1.8.2 returns `[0,65533,65533,0,1114111]`. Converting the first
fraction to an integer before validating its range produces NUL.
Follow the [upstream code point regression](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/tests/jq.test#L2964-L2981)
and return `[65533,65533,65533,0,1114111]`. The [CLI comparison](../tests/agent_cli.py)
checks both answers. Use `tobytes` for byte arrays and `implode` for Unicode.

On `"aé€🚀b"`, `-c '[match(""; "g") | .offset]'` prints
`[0,1,2,2,3,3,3,4,4,4,4,5]` with jq 1.8.2. Restarting a search
inside a UTF-8 character can duplicate a match or invent a word boundary.
The [upstream correction](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/src/builtin.c#L1226-L1235)
advances a whole character. rjaq returns `[0,1,2,3,4,5]` as in
[the upstream regression](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/tests/onig.test#L26-L29).
Both exit 0 with empty stderr. The [CLI check](../tests/agent_cli.py)
retains both observations. A global replacement also counts each gap
once. On `"aé"`, `-c 'gsub(""; "-")'` gives `"-a-é--"` with jq 1.8.2
and `"-a-é-"` with rjaq and the
[corrected upstream implementation](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/tests/onig.test#L31-L33).
The two successful commands produce no diagnostics.

To verify the pinned Unicode word table and
the 512 scan and match cases, run
`python3 tests/regex_word.py --jq /path/to/jq --candidate bazel-bin/rjaq`.
Seven rows exercise the UTF-8 bug. The remaining 505 agree with the
pinned release. Rebuild the table with `--write` after reviewing any change
in the reference executable or its regex library.

In UTC, jq 1.8.2 converts `-0.5` with `-c 'gmtime | .[:6]'` into
`[1970,0,1,0,0,0.5]`. rjaq returns `[1969,11,31,23,59,59.5]`. Both
exit 0 without diagnostics. The release also treats `-1` and `-2` as
failures after `gmtime | mktime`. Follow the upstream tests for
[negative fractions](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/tests/jq.test#L2154-L2160)
and [valid epoch seconds](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/tests/jq.test#L2254-L2260).
For `[2015,0,1,0,0,3000000000]` and `-c mktime`, jq 1.8.2 silently
clamps seconds and emits `3567554047`. rjaq carries the excess into the
date and emits `4420070400` as in the
[upstream calendar tests](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/tests/jq.test#L2178-L2190).
The [CLI checks](../tests/agent_cli.py) replay both behaviors. The
supported normalized year range remains -9999 through 9999.
In 1.8.2 `fromdate` and `fromdateiso8601` use the UTC format
`%Y-%m-%dT%H:%M:%SZ`. For example `"1970-01-01T00:00:00.123456Z"`
is a format error with status 5. Normalize offsets before export. The
rjaq fractional format extension supports
`strptime("%FT%T.%fZ") | mktime + (.[5] - (.[5] | floor))` for UTC input.

Keep the following exceptions visible in the CLI comparison.

- jq 1.8.2 maps `"2023-02-29T00:00:00Z"` to March 1. rjaq rejects
  this invalid day to avoid counting an event in the wrong bucket.
  See the [upstream ISO parser](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/src/builtin.c#L1797-L1814).
- For `"1970-01-01T00:00:60Z" | fromdate | todate`, 1.8.2 advances
  the minute. rjaq keeps `00:00:59` as in the [leap second test](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/tests/jq.test#L2333-L2336).
- The release emits `0-01-01T00:00:00Z` for the beginning of year
  zero. rjaq preserves the [four-digit year](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/tests/jq.test#L2318-L2322).
  For `-0.25 | todate` use the corrected `1969-12-31T23:59:59Z`
  instead of the release's `1970-01-01T00:00:00Z`.

Use the original event timestamp when grouping subsecond events.
`mktime` consumes whole civil seconds, even on fractional inputs.

On input `true`, jq 1.8.2 with `-c 'contains(false)'` reports incompatible
boolean operands on stderr, emits nothing and exits 5. The
[corrected type check](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/src/builtin.c#L454-L462)
and [upstream test](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/tests/jq.test#L1891-L1893)
treat both flags as booleans. rjaq prints `false` and exits 0 with empty
stderr, also for `false | inside(true)`. The
[CLI comparison](../tests/agent_cli.py) checks both behaviors. A script
should test the result directly. Errors still identify different outer
types, such as a number and a string.

On `"YQ==YmM="`, `jq -r '@base64d'` in 1.8.2 prints only `a` and
succeeds. rjaq follows [the upstream correction](https://github.com/jqlang/jq/pull/3730)
and reports a malformed payload with status 5. Decode each field separately.
For malformed UTF-8, jq 1.8.2 can also discard a valid byte after a truncated
sequence. On `"6WE="` rjaq keeps the final `a`, as in the
[upstream decoder](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/src/jv_unicode.c#L57-L68).
The [CLI tests](../tests/agent_cli.py) check both observations. Use the
explicit `decode_base64` filter when the decoded bytes are binary.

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

On jq 1.8.2, `try` can intercept a lexical `break`. For example,
`label $o | (try (error("E") + (try break $o catch 9)) catch .),42`
on `10` with `-ec` prints `"E"` then `42`. After
[jqlang/jq#3888](https://github.com/jqlang/jq/pull/3888) the jump
escapes both handlers and exits the label. rjaq also produces no
output and returns 4. The `jq.catch/9` comparison keeps both the
1.8.2 output and status differences visible.

The same jump matters in a destructuring alternative. On `1`,
`first(. as $a ?// $b | if $a then 7,error(1) else 8 end)` emits both
`7` and `8` on the pin. rjaq and
[upstream jq](https://github.com/jqlang/jq/tree/f1e5d562ac933c98bb94f761aa45926da9e42e95)
stop at `7`. They also retain the path root when a branch fails.
For `{"x":"a","a":2}`, `(. as [$x] ?// {$x} | .[$x]) = 7` changes
`a` to `7`. The pin rejects that path with status 5. The
[CLI tests](../tests/agent_cli.py) keep the release observations separate.

A catchable error in a `?//` body can trigger another match after earlier
results have been emitted. Each attempt starts with the same source value
and all pattern variables set to `null`. Earlier bindings are available to
computed keys within that attempt. Reads from `input` stay consumed. A
caught error can commit a replacement under `-i`. An uncaught updater
failure cancels the edit instead of redirecting it to a fallback path.

For `printf 0 | jq -c '1 / .'`, jq 1.8.2 reports line zero because
there is no final LF. The [upstream reader](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/src/util.c#L435-L474)
counts the unfinished line. rjaq reports line one with or without LF.
For `printf '1\n2' | jq 'input_line_number'`, jq 1.8.2 prints `1` twice.
rjaq and the corrected upstream reader print `1` then `2`, so a lookup can
retrieve the right record. The same difference applies to `-R`. For
`printf '[1,]' | jq -nce 'empty[input],42'`, both diagnostics identify
line 1, column 4. The header in jq 1.8.2 says `<stdin>:0`. rjaq follows
the corrected reader and prints `<stdin>:1`. The exact `probe.effect/index`
difference remains visible in the pinned replay.
[The CLI regression](../tests/agent_cli.py) checks both results. Each
[jaq control](../tests/upstream/README.md) compares the bare input with
the pinned jq result for the same value followed by LF.

For two files containing a leading UTF-8 BOM followed by `1\n` and
`2\n` respectively, jq 1.8.2 with `-sc .` fails on the second BOM
and exits 5. Follow the [upstream per-file JSON tests](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/tests/shtest#L78-L84)
and return `[1,2]` for both `-sc .` and `-nc '[inputs]'`. Only the
start of each operand qualifies. [CLI tests](../tests/agent_cli.py)
retain the pinned failure separately from the desired output. Keep raw
data byte-for-byte as in 1.8.2 for `-R` and `--rawfile`. A BOM inside a
JSON string is data. For `fromjson` and `--argjson`, retain 1.8.2's
acceptance of a single initial BOM in the supplied JSON text.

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
Strict mode fails on every remaining difference.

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

All 879 upstream programs run with their original inputs. On `"abc"`,
`try (. * 1000000000) catch .` now gives `"Repeat string result too long"`
before allocation, as in jq. The [original audit](../tests/jq/audit.json)
records the former 3,000,000,003 output bytes. The `jq.test:1641` record
retains the historical empty input. Its companion `probe.repeat/runtime`
supplies the upstream input and is checked against the original suite.
The repetition probes use child processes with at most 384 MiB of address
space to catch a regression safely.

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
`-9223372036854775809`. An identity filter preserves ordinary decimal
and exponent spelling. Shorthand such as `.50` and `1.e2` becomes `0.50`
and `1E+2` so the output is valid JSON.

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

Arithmetic and comparison operators generate the right operand first.
For each value, the left operand starts on the original input. On
`null`, `[(1,2) + (10,20)]` produces `[11,12,21,22]`. To request the
old left-first order, bind the left side with `as` and use
`[(1,2) as $x | $x + (10,20)]`. This matters even for commutative
operators because an operand can read, fail or stop the filter.

```sh
printf '10\n' | rjaq -ce '((. as [$a] | $a) + empty),42'
printf '10\n' | rjaq -ce 'try (. as [$a] | ($a + empty)) catch 9'
```

The first command skips the array pattern and prints `42`. In the second,
the binding runs first, fails on the number and the handler prints `9`.
To require validation before an edit, put it outside the binary expression
and leave failures uncaught. A successful empty stream can replace a
file with an empty file, even when `-e` then returns 4.

The order of reads can also change the result. With `-nce` and records
`101`, `102`, the filter
`10 | (try ((. as [$a] | $a) + input) catch 9),input` prints `9` then
`102`. Moving the binding outside the product with
`10 | (try (. as [$a] | ($a + input)) catch 9),input` prints `9` then
`101`.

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

The first command fails before it can print `42`. In the second, the
empty right operand skips the dynamic key and the driver prints `42`
before encountering the next record. Both commands report
`invalid_input` and exit 5 at line 1, byte 3 and line 2, byte 1
respectively. For a single JSON file, `-i` keeps the source and `-o`
leaves the destination unchanged or absent.

A computed key runs before its base, even when the base is `empty`.
On `0 1` with `-nc`, `empty[input|.x],[inputs]` fails on `0` with status 5.
The multi-valued `empty[inputs],[inputs]` consumes both values and yields
`[]`. In `.[input][input]`, the rightmost `input` runs first. Bind
`input as $i | input as $j | .[$i][$j]` for explicit left-to-right reads.
To cancel replacement on read failure, let the error escape. A catch such
as `try empty[input] catch empty` can still replace a file with empty output.
`empty[input]?` makes the lookup optional and leaves the read error uncaught.
See also [failed reads in products](#failed-reads-in-products).

## Failed reads in products

```sh
printf '{}\n{' | rjaq -ce '(input + empty),42'
printf '{}\n{' | rjaq -ce '(empty + input),42'
printf '{}\n{' | rjaq -ce 'try (empty + input) catch 99'
```

In the first command the right operand never yields a value. The
filter prints `42`, then the driver reports the unfinished second
record. In the second command the filter attempts the read before
it can print `42`. Both exit 5. The third command catches the read
failure and prints `99`. With `-n`, a skipped read can leave an
operand unopened. An I/O error on an attempted read has status 2.

A plain JSON syntax diagnostic for an unfinished container uses
the parser's line and column at EOF. When a filter initiates the read,
the error header identifies the file and number of complete lines.
For stable fields such as `invalid_input`, `line` and `byte`, use
`--json-errors`.

```sh
printf '{' | rjaq -nce 'label $o | 11, (try ((break $o) + input) catch 8),42'
printf '10\n20\n30\n' | rjaq -nce '(label $o | (break $o) + input),input'
```

The first command prints `11`, `8` and `42`. The read fails before
the jump can run. The second consumes `10` and prints `20`.
Similarly, `try (halt + input) catch 99` can handle a read failure.
In `try (input + halt) catch 99`, the halt prevents the read.

An uncaught read failure cancels a staged edit. A handler can commit
a replacement even if its result is false or empty and `-e` returns
1 or 4. Use a handler only when you intend to commit its output.
The [file tests](../tests/flags.py) check the original file, the
destination and staged files after failures and early stops.

## Breaking inside try

```sh
printf '10\n' | rjaq -ce 'label $o | ((try break $o catch 9) + empty),42'
printf '10\n' | rjaq -ce 'label $o | 11, ((try break $o catch 9) + 1),42'
printf '10\n20\n' | rjaq -nce '(label $o | (try break $o catch 9) + input),input'
```

The empty right operand skips the jump in the first command, which
prints `42`. In the second command, the jump reaches its label after
`11`. Neither command invokes the handler. In the third command,
`input` consumes `10` before the jump and the last `input` emits
`20`. The [file replacement rules](#failed-reads-in-products) apply.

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
