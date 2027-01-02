# Using and developing rjaq

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq home">](../README.md)

English | [简体中文](guide.zh-CN.md)

[Project home](../README.md) · [Development](development.md) · [Script upgrades](scripting.md) · [Roadmap](roadmap.md) · [AI benchmarks](ai-benchmarks.md)

The [compatibility requirement](compatibility.md#jq-compatibility-policy) is
100% jq feature and syntax compatibility. Some differences remain. Before
replacing jq in a pipeline, run the same filter on representative inputs
and compare output, diagnostics and exit status. Use the [script upgrade guide](scripting.md)
to check byte-sensitive workflows. Report [suspected upstream bugs](compatibility.md#upstream-bugs)
with a minimal safe example.

For incident response, filter by time window and service in the logging
platform first. Use rjaq offline on a local JSONL export, typically a few
hundred MB to several GB. Check stderr and the exit status before trusting
partial results. A streaming filter can still retain a large record or many
distinct keys. Until Rattle is production ready, run in a restricted
environment and keep rjaq out of live request handling.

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

If Homebrew flags an untrusted formula, review the [formula](../Formula/rjaq.rb).
If you trust it, run `brew trust --formula constantine3/rjaq/rjaq` and retry installation.

To upgrade, run `brew update` and `brew upgrade constantine3/rjaq/rjaq`.

### Direct download

[rjaq 0.19.0](https://github.com/Constantine3/rjaq/releases/tag/v0.19.0)
includes a statically linked Linux x86-64 binary and a SHA-256 checksum.
Run these commands in an empty directory. The executable runs without
building Rattle. For a local build, see the [development guide](development.md#build).

```sh
url=https://github.com/Constantine3/rjaq/releases/download/v0.19.0
curl -fLO "$url/rjaq-linux-x86_64" &&
  curl -fLO "$url/SHA256SUMS" &&
  sha256sum -c SHA256SUMS &&
  install -Dm755 rjaq-linux-x86_64 "$HOME/.local/bin/rjaq" &&
  export PATH="$HOME/.local/bin:$PATH" &&
  rjaq --version
# rjaq 0.19.0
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

[Build rjaq from source or use the prebuilt compiler from CI](development.md#build).

## Usage

The examples using `-a` (`--ascii-output`), `builtins`, `IN`, `INDEX`, `JOIN`
and `format` require rjaq 0.16.0 or later.

Run `rjaq [options] [FILTER] [FILE ...]`. Defaults are `.`, stdin and
indented JSON. Use `-c` for compact records, `-r` for raw strings and
`-n` to run the filter once on null across all JSON inputs. See `--help`
for all options. Load filters with `-f` and modules with `-L`, `include` or `import`.

For logs where `event` is an object or an array containing one object,
use `. as {event:{$id}} ?// {event:[{$id}]} | $id`. A catchable error
while matching or evaluating the body tries the next pattern. A missing
field can bind `null` successfully. Use `//` for a value default.

String substitutions run from right to left. With inputs `1` and `2`,
`rjaq -n '"\(input):\(input)"'` returns `"2:1"`. For the opposite order
use `input as $a | input as $b | "\($a):\($b)"`.

Nested calls, argument bindings, suspended pattern matches, substitutions
and recursive updates share 256 active frames. A call with arguments can use several.
Each recursive filter can have 16,384 pending comma branches. Exceeding
either limit raises an error that `try` can catch (status 5 if uncaught).
Use `reduce` for accumulation. Tail calls that reuse a frame can still loop forever.

The reader and writer handle extended JSON, raw and NUL-separated records,
CSV, TSV, logfmt, TOML and YAML. Decimal literals retain their
spelling through identity filters. Integer addition, subtraction,
multiplication and remainder promote to arbitrary precision. Floating-point
operations use binary64.

Since 0.18.0, when two integers are divided and either has at
least 309 decimal digits, a nonzero divisor gives the exact ratio rounded
once to binary64 (nearest, ties to even). For example, scaling both 5 and
4 by `10^400` still gives 1.25. Subnormal results are retained. A true
underflow can give signed zero and overflow can give infinity. Smaller
operands and mixed floating-point division convert each operand to
binary64 first. A zero divisor raises an evaluation error. Use
`try (1 / .) catch null` to emit a placeholder instead.
JSON output converts NaN to `null` and infinity to the largest finite
binary64 value of the same sign. To distinguish these in logs, test
with `isnan` or `isinfinite` before formatting.

```sh
printf 'a=1 b=two\n' | rjaq --from logfmt -c 'keys'
# ["a","b"]

rjaq -nc --arg prefix id '[range(3) | "\($prefix)-\(.)"]'
# ["id-0","id-1","id-2"]
```

### Inspect field paths and types

In the development build, `rjaq -c --shape [FILE ...]` reads JSON values
from files or stdin without a filter. It combines all files and emits one
object per path and type at EOF, in order of first path then first type.

```sh
printf '%s\n' '{"tools":[{"ms":5},{"ms":null}]}' '{"tools":[]}' | rjaq -c --shape
# {"path":[],"type":"object","count":2}
# {"path":["tools"],"type":"array","count":2}
# {"path":["tools",null],"type":"object","count":2}
# {"path":["tools",null,"ms"],"type":"number","count":1}
# {"path":["tools",null,"ms"],"type":"null","count":1}
```

`[]` is the root. A null path component denotes any array element.
A key such as `"x.y"` stays one string. Counts include each occurrence,
even within one row. Absent fields add nothing. Field names can themselves
contain sensitive data. Only the current value and schema are retained.
More than 32,768 paths including the root or 2 MiB of distinct field names
counted per parent gives status 5 without a partial summary. Narrow the
export or pipe a projection into `rjaq --shape` for dynamic keys.

### Limit output to complete results

In the development build, `rjaq -c --max-output-bytes 8192 '.message' log.jsonl`
allows up to 8192 output bytes across all files. Zero is valid. Escapes,
indentation, color, record separators, newlines and NUL terminators count.
The first result that would exceed the limit stays off stdout. The command
reports the limit on stderr and exits 5 (`output_limit_exceeded` with
`--json-errors`). A single array counts as one result. Use `.[]` to allow
complete elements through. With `-o` or `-i`, a failed replacement leaves
that destination unchanged. Earlier successful `-i` files stay updated.
The cap applies to query results, including `--shape`, and allows a large
input or intermediate value. Help, plans and diagnostics are separate.

By default rjaq flushes the first result immediately and batches later
results in an 8 KiB buffer. It flushes before waiting for more input and
before exit. Use `--unbuffered` to flush every result. Staged grouped
output and file replacement still wait for successful completion.

### Read independent files concurrently

In the development build, `rjaq --jobs 2 -c 'select(.status >= 500)' a.jsonl b.jsonl` can evaluate
independent files together. Results and errors follow file order. The default is one job (range 1–32).
Use [immutable exports](scripting.md#parallel-files). Shared input, output limits and edits stay serial.

### Preview long strings

Use `rjaq -c --truncate-strings 120 '{id,message}' log.jsonl` in the
development build. Each string value displays at most 120 Unicode code
points including a final `…` when shortened. Keys, binary values and
filter evaluation are unchanged. The positive limit applies before escaping
and `--max-output-bytes`. Omit it for complete exports and `--shape`, which
needs exact field paths. With `-i` the shortened values replace the originals.

### Locate a record and retrieve it

For JSONL, `rjaq -c 'select(.level=="error") | {file:input_filename,line:input_line_number,id}' log.jsonl`
identifies matches. Retrieve line 42 with
`rjaq -nc 'first(inputs | select(input_line_number==42))' log.jsonl`.
The development build counts physical lines per file, including blank lines
and a final line without LF. A multi-line value reports its closing line.
Before the first read the number is zero. Capture it before calling `input`
again. Use the same export for both commands.

### Skip malformed JSONL lines

The development build accepts `rjaq --skip-invalid --json-errors -c '.id' log.jsonl`.
Each nonempty UTF-8 line must contain one value accepted by the JSON reader.
Blank, broken and multi-value lines are skipped. A single warning on stderr
reports `skipped` and the first eight `locations` (file and line) among lines
read. The warning alone leaves exit status unchanged. Filter and I/O errors
still fail the command. Allow memory for one full line and an extra validation
pass. Use this with JSONL only. It conflicts with `-i`, `--seq` and `--stream`.

### Hide environment variables

With `rjaq --no-env -nc '[$ENV,env]'` the development build emits `[{},{}]`.
The option skips the environment snapshot for the filter, including modules
and `--run-tests`. Pass selected values with `--arg`. Files, explicit bindings,
module search paths and process settings such as `TZ` are separate.
Use a restricted offline environment even with this option.

### Get a correction

Use `--json-errors` to read an optional `hint` in the development build.
For `lenght` it suggests `length`. For `.a` on an array it suggests `.[].a`.
An interactive terminal shows the same advice. Plain redirected stderr,
caught values and exit statuses stay unchanged.

### Preserve string identifiers in delimited data

An unquoted field can become a number, a boolean or, for an empty field,
`null`. If identifiers must stay strings, use quoted CSV for rows like
this one. Each command shows the encoded row as a JSON string, then the
decoded values and their types.

```sh
row='["-042","042","true",""]'
printf '%s\n' "$row" | rjaq -c 'totsv | ., (fromtsv | [., map(type)])'
# "-042\t042\ttrue\t"
# [[-42,42,true,null],["number","number","boolean","null"]]
printf '%s\n' "$row" | rjaq -c 'tocsv | ., (fromcsv | [., map(type)])'
# "\"-042\",\"042\",\"true\",\"\""
# [["-042","042","true",""],["string","string","string","string"]]
```

On this TSV input rjaq reads `-042` as the number `-42`. jaq 3.2.0
keeps `"-042"` as text. Both writers produce the same TSV bytes.

[`--max-row-bytes N`](scripting.md#limit-the-size-of-a-csv-or-tsv-record) limits each CSV or TSV record as it arrives, counting raw bytes except the final LF or CRLF. The default is unlimited.

### Discover options on an executable

Starting with 0.18.0, run this command alone to list long options.
The 0.17.0 release lacks this option. Builds with identical version strings
can differ. See the [scripting guide](scripting.md) for a fallback.

```sh
rjaq --capabilities
```

Success returns 0 with empty stderr and one JSON object on a single stdout line.
`schema` is the integer 1. `options` lists unique canonical long names in ASCII
order with the `--` prefix, including `--capabilities` itself. It omits short
aliases, operand counts and the standalone `--` terminator. Discovery leaves
stdin unread, skips bindings and filter execution and writes no files.
Use `builtins` for filter signatures and `--check` for a specific query.

In option position, repeating the flag or combining it with any other argument
returns 2 with empty stdout. A preceding `--json-errors` selects a `usage`
diagnostic. For example, `--capabilities --run-tests` fails, while
`--run-tests --capabilities` treats the second argument as a test filename.
The same spelling after `--` or as an option value remains data.

### Check a query before sending data

Releases since 0.17.0 support `--check`. After a direct download or
Homebrew installation, run these commands from the repository root. Both
exit 0 with empty stdout and stderr even if the producer keeps stdin open.

```sh
rjaq --json-errors --check -s --max-group-bytes 1048576 -f examples/ai/trace-latest.jq
rjaq --check 'error("must not run")'
```

`--check` loads bindings and modules, compiles the filter once and checks
the output format. It plans each input name in order, or stdin if there
are no names. For example, a grouped query with a byte limit can pass for
`a.json` and fail for `b.csv` even when neither exists. Use `--from json`
to override both extensions. The first failure keeps the usual diagnostic
and status. Place `--json-errors` first for structured diagnostics.

The check may read auxiliary files through `-f`, imports, `--rawfile` and
`--slurpfile`. It never opens positional data files, reads input records,
evaluates the filter or creates spill files. `-e` has no result to test.
`-i` and `-o` leave files untouched, including temporary files. Path conflicts,
disk access, data validity and actual memory use are checked only at runtime.
Putting `--check` before `--run-tests` is a usage error (status 2).
After `--run-tests` the remaining arguments belong to the test runner.
After `--` option parsing ends.

### Inspect the input plan

`--explain` uses the same validation and auxiliary files as `--check`. It
writes one compact JSON line per input to stdout, in argument order, only
after every name passes planning. A planning failure leaves stdout empty.
No positional files or input records are opened or read.

```sh
rjaq --explain -s --max-group-bytes 4194304 'group_by(.id) | map(length)'
# {"file":"<stdin>","format":"json","plan":"aggregate","streaming":true,"group_limits":true,"max_groups":null,"max_group_bytes":4194304,"spill_allowed":true}
```

- `file` is the supplied name or `<stdin>` when no names were given.
  `format` is the inferred input format or the `--from` override.
- `plan` names the reader. Possible values are `records`, `path`, `fields`,
  `direct`, `summary`, `events`, `projected-events`, `shape` and `aggregate`.
- `streaming` is true when the reader can process input incrementally.
  Regular slurp, null input, `--from yaml` and TOML reads report
  false. An incremental fold may still wait for EOF before emitting output.
- `group_limits` is true if the first grouping table supports limits, even
  when none are set. With `-s`, `length` and `group_by(.k) | length` both
  use `aggregate`. Only the latter supports limits.
- `max_groups` and `max_group_bytes` are the configured integer limits or
  `null` when absent. `spill_allowed` is true only with a byte budget and
  without `--no-spill`. Use `--group-stats` during execution for observed
  counters. Runtime fallback, materialization, peak RSS and spill volume
  depend on the data.

Combining `--explain` with `--check`, `-i`, `-o` or a following
`--run-tests` is a usage error (status 2). Other output settings are
validated but do not format the JSON plans. Neither filter source nor
bound values appear in them. Filenames are visible.

### Start under a process memory limit

On Linux x86-64 the candidate reserves 192 MiB of virtual address space for
Rattle's generic type and method tables. The default 256 MiB reservation
could prevent Linux from loading even `rjaq --version`.

The [startup tests](../tests/agent_cli.py) set the soft limit for address
space (`RLIMIT_AS`) or the data segment (`RLIMIT_DATA`) to 256 MiB, one at a
time. The remaining 64 MiB must cover other memory counted by that limit.
The tests check `--version`, a field projection on stdin and a file, and a
structured input error. Other jobs may require more memory. Resident memory
and container quotas are separate measures.

With too little space, Linux can still fail to load the program before it can
print a diagnostic. Exhausting the smaller table or running out of memory
during execution can also terminate the process.

### Check which filters are available

Use `builtins` to query this executable before choosing a filter.
The jq-compatible result is one sorted array of unique `name/arity`
strings. Each overload has its own entry. The list includes public
constants, named formatters such as `@html/0` and `builtins/0` itself.
Operators such as `..`, lexical definitions, module aliases and variables
are excluded. A local definition can shadow the call without changing
the underlying list.

```sh
rjaq -nc 'builtins | any(. == "trimstr/1")'
# true
rjaq -nc 'builtins | map(select(startswith("sum/")))'
# ["sum/0","sum/1"]
```

With `-n` the probe leaves standard input unread. Check the signature
you need, since inventories can differ between builds with the same
version string and between rjaq, jq and jaq.

### Filters and dotfiles

If you installed v0.14.0 via Homebrew or direct download, see the
[v0.14.0 guide](https://github.com/Constantine3/rjaq/blob/v0.14.0/docs/guide.md).
Check `rjaq --version` before running the examples below. They require
`rjaq 0.15.0` or later. For a local [build](#build), use `./bazel-bin/rjaq`.

Version 0.15.0 includes [#20](https://github.com/Constantine3/rjaq/pull/20),
which adds `trimstr` and `totype` and changes the default format for a file
named exactly `.csv` from CSV to JSON. The v0.14.0 release reports either
filter as undefined and exits with status 3.

```sh
printf '%s\n' '"::agent::"' | rjaq -r 'trimstr("::")'
# agent

printf '%s\n' '[7,"8","false"]' | rjaq -c 'map(totype(isnumber; null))'
# [7,8,null]
```

`trimstr(s)` removes one matching prefix, then one matching suffix from
what remains. An empty string leaves the input unchanged.

`totype(p; e)` keeps the input if it satisfies `p`. Otherwise it uses
`fromjson` to decode the input and tests each decoded value again. Only
values that still fail the test go through `e`. Invalid JSON raises a
parse error. Use `try` to handle it.

On v0.14.0, these commands give the same results for the two inputs above.
The second command returns `null` for any string it cannot convert to a number.

```sh
printf '%s\n' '"::agent::"' | rjaq -r 'ltrimstr("::") | rtrimstr("::")'
# agent

printf '%s\n' '[7,"8","false"]' | rjaq -c 'map(try tonumber catch null)'
# [7,8,null]
```

### Select a text formatter at runtime

The jq 1.8.2 extension `format(name)` runs each selected formatter on
the original input in order. Use `text`, `json`, `csv`, `tsv`, `html`,
`uri`, `urid`, `sh`, `base64` or `base64d`. Unknown names and non-string
arguments raise catchable errors. An empty name stream produces no output.

```sh
rjaq -nc '"a b&" | format("uri","html")'
# "a%20b%26"
# "a b&amp;"
printf '%s\n' '"雪"' | rjaq -c --arg fmt uri 'format($fmt)'
# "%E9%9B%AA"
```

The names select the built-in formatters directly, even if a local filter
shadows a static formatter. The same XJON and byte-string rules apply as
with the static forms. `@base64d` and `format("base64d")` accept unpadded
input and return text, replacing invalid UTF-8 sequences with U+FFFD. Use
`decode_base64` for canonical padding checks and lossless bytes.
`@urid` and `format("urid")` require two hex digits after each `%` and a
valid UTF-8 result. They preserve `+`. For raw bytes or partial escapes,
use `decode_uri`.
Even in Unicode JSON, `html`, `sh` and `csv` preserve embedded NUL characters
in rjaq. jq 1.8.2 replaces each NUL with a backslash followed by the
digit 0 (`\0`).

### Evaluate files separately or together

With JSON files, `-n` runs the filter once. `inputs` reads the files in
argument order, opening each only when needed. `-s` collects the same
stream in one array. Use `-` to read stdin at a specific position.
If a file ends without LF, rjaq follows the [upstream JSON boundary
fix](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/src/util.c#L338-L347).
jq 1.8.2 can combine adjacent numbers into one. `-Rs` concatenates raw
bytes without inserting separators. For separate totals, run once per file.

Run in a temporary directory.

```sh
printf '11\n' > first.json
printf '22\n' > second.json
rjaq -nc 'reduce inputs as $n (0; . + $n)' first.json second.json
# 33
rjaq -cs . first.json second.json
# [11,22]
for f in first.json second.json; do rjaq -cs add "$f"; done
# 11
# 22
```

`-i` and formats other than JSON and raw input retain separate file boundaries.
With `-s`, a single YAML document becomes an array,
but a TOML document stays an object whether selected by a `.toml` filename
or by `--from toml`. Use `[.]` to wrap it in a one-element array.

```sh
printf 'a: 1\n' | rjaq -cs --from yaml .
# [{"a":1}]
printf 'a = 1\n' | rjaq -cs --from toml .
# {"a":1}
printf 'a = 1\n' | rjaq -cs --from toml '[.]'
# [{"a":1}]
```

### Read YAML before the pipe closes

Since 0.19.0, `rjaq --from yaml-stream --unbuffered -c .` prints each completed document.
To check support without sending data, run `rjaq --check --from yaml-stream .`.
The `--capabilities` inventory lists option names and omits format values.

Send a full `...` line or start the next document with `---` and a space, tab or line break.
A final document without a boundary waits for EOF. With `-nc 'first(inputs)'` the
process can exit early. Anchors reset per document. A later syntax or UTF-8 error leaves
earlier output on stdout. If `-i` fails, that file stays intact. Use `--to yaml` for YAML output.
The writer quotes the exact strings `<<` and `=` in keys and values so older readers preserve them as text.
Memory includes the active document and retained values. `-s` collects the entire file.
With `.`, `--explain` reports `"plan":"records"` and `"streaming":true`.
You cannot combine this mode with `--stream` or `--seq`.
The mode is input only. `--from yaml`, `.yaml`, `.yml` and `fromyaml` still read whole text.

### Compare raw lines from LF and CRLF files

On Linux, `-R` in rjaq and jaq 3.2.0 drops one CR immediately before LF.
jq 1.8.2 keeps it, which can change a script's exit status.

```sh
for tool in rjaq jq; do
  status=0
  printf 'ready\r\n' | "$tool" -Rce '. == "ready"' || status=$?
  printf '%s exit %s\n' "$tool" "$status"
done
# true
# rjaq exit 0
# false
# jq exit 1
printf 'ready\r\n' | rjaq -Rce 'rtrimstr("\r") == "ready"'
# true
```

If records end in LF or CRLF and a trailing CR cannot be data, the
last comparison returns `true` with status 0 on all three tools.
A final CR without LF is data in all three. Applying `rtrimstr("\r")`
would remove it too. Use `-Rs` to read the whole input with line endings intact.

### Output files and exit status

Use `-o FILE` or `--output FILE` to collect results in a file. Without `-i`,
the destination can be one of the inputs. rjaq writes to a temporary file in
the same directory and replaces the destination only after success. Version
0.15.0 uses a short temporary filename.

Both builds infer CSV for `.data.csv`. If the filename is just `.csv`,
v0.14.0 writes the array below as `1,2` by default and v0.15.0
writes `[1,2]`. Use `--to json` to write JSON on either build.

```sh
d=$(mktemp -d) &&
  rjaq -nco "$d/.csv" --to json '[1,2]' &&
  cat "$d/.csv"
# [1,2]
```

With `-i`, rjaq replaces each input file after processing it successfully.
If you also pass `-o`, a separate destination will be empty on success.
**Naming an input as the destination can erase it** in the rjaq 0.14.0
release and jaq 3.2.0. Version 0.15.0 detects this conflict and
exits with status 2 before changing any file. The check covers alternate
spellings such as `data.json` and `./data.json`, including paths through
a symlink to the parent directory. A distinct hard link or a symlink in
the final path component is a separate directory entry. If a later file
fails during processing, earlier replacements remain in place.

When reading JSON records and writing to stdout, an evaluation error
stops work on that record. Earlier output stays visible and the next
record still runs. For example, `printf '2\n0\n3\n' | rjaq -c '6 / .'`
prints `3` and `2`, reports line 2 on stderr and exits with status 5.
Use `try (6 / .) catch null` for an explicit fallback. Invalid JSON
still stops the reader. A failed `-i` or `-o` replacement is discarded.

On success with `-e`, the last value emitted **across all inputs** determines the
status. A final `false` or `null` gives 1, any other value gives 0, and
no output at all gives 4. A fully filtered last file leaves the previous
result in effect.
See the [in-place editing example](scripting.md#exit-status-after-in-place-edits).

**Statuses 1 and 4 can both follow a successful replacement.** With
`-o FILE`, a final `false` or `null` is written to the destination, and
no output replaces it with an empty file. A `halt` or evaluation error
discards the pending replacement, even for `halt` with status 0.
Usage and file errors return 2, compilation errors 3 and input or
evaluation errors 5.

### ASCII output

Use `-a` or `--ascii-output` for jq-compatible ASCII escapes in JSON
strings and object keys. This also quotes strings with `-r`, `-j` or
`--raw-output0`. `-j` omits the newline. With `--seq`, raw strings still
omit the record separator.

```sh
printf '%s\n' '{"é":"🚀"}' | rjaq -ac .
# {"\u00e9":"\ud83d\ude80"}
printf '%s\n' '"雪"' | rjaq --ascii-output -r .
# "\u96ea"
```

The option applies to JSON, `raw` and `raw0` output. Other writers,
including those selected by the file extension, fail with status 2.
Use `--to json` to override the extension. Input decoding, `tojson` and
the default UTF-8 output are unchanged.

Without `-a`, `--raw-output0` writes unquoted strings terminated by a
`0x00` framing byte and rejects any string containing a decoded NUL.
Check the exit status of `rjaq` before reading captured bytes, and keep
binary output in files because shell variables cannot hold NUL bytes.
See [NUL-delimited output](scripting.md#nul-delimited-output).

### Scripting options

In 0.13.0, `--args` and `--jsonargs` select how subsequent operands after the
filter enter `$ARGS.positional`. The former keeps strings. The latter parses
each argument as a single value using the same extended JSON reader as
`--argjson`. Quote JSON strings inside the shell argument. Invalid positional
JSON exits with status 2. Named bindings keep their existing behavior. Use
`--` to end option parsing without changing the selected mode.

```sh
rjaq -nc --args '$ARGS.positional' worker --jsonargs 3 false '{"ok":true}'
# ["worker",3,false,{"ok":true}]
```

- Use distinct names for [argument bindings](scripting.md#repeated-argument-names)
  in portable scripts.
- Put `--json-errors` first to get [structured diagnostics](scripting.md#output-buffering-and-diagnostics)
  when a later option fails.
- To read [standard input alongside files](scripting.md#standard-input-and-a-lone-dash),
  pass `/dev/stdin` explicitly.

## Agent traces and model context logs

### Claude Code, Codex and server logs

The development build can query these synthetic, abbreviated exports
from the repository root. [Claude Code](https://code.claude.com/docs/en/headless)
uses `--output-format stream-json`. [Codex](https://learn.chatgpt.com/docs/non-interactive-mode)
uses `codex exec --json`. Select events by type. The first two commands
locate a failed result and count output tokens for each completed turn.

```sh
rjaq -c 'select(.type=="result" and .is_error) | {line:input_line_number,subtype,duration_ms}' examples/ai/claude-code.jsonl
rjaq -c 'select(.type=="turn.completed") | {line:input_line_number,tokens:.usage.output_tokens}' examples/ai/codex.jsonl
rjaq -c --shape examples/ai/server.jsonl
rjaq --no-env --max-output-bytes 512 --truncate-strings 16 -c 'select(.status>=500) | {line:input_line_number,request_id,status,message}' examples/ai/server.jsonl
rjaq -nc 'first(inputs | select(input_line_number==2))' examples/ai/server.jsonl
```

The last three commands inspect server fields, preview HTTP failures, then
retrieve line 2 with the full message. Inspect locally before sharing. Replace
the file and line number together when you use your own export.

### Match tools and model calls

Try the synthetic [agent trace](../examples/ai/trace.jsonl) and
[model request and response](../examples/ai/context.json) from the repository root.

Give the agent only the matching failures, without the prompt or arguments.

```sh
rjaq -c --arg run trip 'select(.run_id == $run and .status == "error") |
  {call_id, tool, attempt}' examples/ai/trace.jsonl
```

Summarize token use, tool retries and failures per run.

```sh
rjaq -cs -f examples/ai/trace.jq examples/ai/trace.jsonl
```

Check which tools returned results and measure the request's message text.

```sh
rjaq -c -f examples/ai/context.jq examples/ai/context.json
```

The [trace filter](../examples/ai/trace.jq) uses the highest `seq` for each
model span and tool attempt within a run. Repeated or late snapshots do
not inflate totals. The `trip` run uses 380 input and 86 output tokens.
Its weather call succeeds on the second attempt after 285 ms across both
attempts. This example uses `-s` to load the whole file into memory. For larger
exports, inspect failures one record at a time with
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

With [fixed fields and defaults](ai-benchmarks.md#fixed-fields-with-defaults),
`.usage.total_tokens // 0` returns zero for a missing field, `null` or `false`.
Use `.usage.total_tokens // empty` to skip those results. For a top-level
`//`, rjaq 0.15.0 can skip unrelated data when the path uses only
mandatory object keys and the fallback is a scalar literal or the built-in
`empty`. Starting with 0.18.0, rjaq also supports [fixed nonnegative array indexes](ai-benchmarks.md#indexed-paths-with-defaults)
in these paths. For example, `.messages[0].usage.total_tokens // 0` skips the
message content while still checking its syntax. Negative, optional, dynamic
and sliced lookups stay outside this rule. A fallback such as `.tail.num`
can read the original record, so the reader keeps it in full.

Read one field without retaining the request.

```sh
rjaq -c '.response.usage.total_tokens' examples/ai/context.json
# 314
```

Stop after the first matching event, even if the input is still open.

```sh
rjaq -nc --stream \
  'first(inputs | select(.[0] == ["request","model"])) | .[1]' examples/ai/context.json
# "demo-planner"
```

Report malformed records with their JSON paths.

```sh
printf '%s\n' '{"tokens":bad}' '{"tokens":2}' |
  rjaq -c --stream-errors 'select(.[0] | type == "string")'
# ["Invalid numeric literal at line 1, column 14",["tokens"]]
```

[Streaming events](https://jqlang.org/manual/v1.8/#streaming) preserve input
order and duplicate keys. `--stream` emits `[path,value]` for a scalar or
empty container and `[lastChildPath]` when a nonempty container ends.
For example, `[1,{}]` gives `[[0],1]`, `[[1],{}]`, then `[[1]]`.
Use `length == 2` to exclude close events that repeat the last child path.
The two queries below return the model name and its Unicode character count.

```sh
rjaq --stream 'select(length == 2 and .[0] == ["request","model"]) | .[1]' examples/ai/context.json
rjaq --stream 'select(length == 2 and .[0][-1] == "model") | (.[1] | length)' examples/ai/context.json
```

In `--stream` or `--stream-errors`, the reader can test an exact path or
a component at a literal integer index before allocating a string value.
For example, combine `.[0][0] == "messages"` with `.[0][-2] == "usage"` to
check the first and penultimate components. A missing component compares
as `null`. Dynamic indices and slices use ordinary events.
The reader validates skipped text
and counts decoded Unicode scalars in chunks, including escapes split over
reads. A path-only `.[0]` projection also skips the payload. The open path,
including object keys, must still fit in memory. Requesting an actual value
or collecting complete events can require space for the full string.
Filters that inspect arbitrary input, `-s` and `-n` use ordinary events.

On malformed JSON, `--stream` stops with status 5 after any complete
events. `--stream-errors` enables streaming, emits `[message,path]` and
resumes at the next line. This recovery works best with JSONL. Both
options expect string object keys. Raw input flags keep their usual behavior.

### Reconstruct values from events

`tostream` emits events for an existing value. `fromstream(f)` reads events
from `f` and emits each complete value. With `-n --stream`, use `inputs`
to give the filter control over the first event as well as the rest.

```sh
printf '%s\n' '{"k":[1,{}]}' | rjaq -c 'fromstream(tostream)'
# {"k":[1,{}]}

printf '%s\n' '[{"id":1},0,[],{},{"id":2}]' | \
  rjaq -nc --stream 'fromstream(1 | truncate_stream(inputs))'
# {"id":1}
# {"id":2}
```

The second query reconstructs one row at a time. Each row must fit in memory.
`1 | truncate_stream(inputs)` keeps only paths deeper than one component
and removes the first component. This skips scalar and empty rows as well
as the closing event for the outer array. Wrap the whole filter in `first(...)`
to stop after the first complete row. See the [stream limits](compatibility.md#stream-filters)
for sparse arrays and incomplete input.

### JSON text sequences

Since 0.14.0, `--seq` reads JSON texts prefixed with the ASCII record
separator (RS, `0x1e`). Each JSON result starts with RS and ends with a
newline by default. The first command reports the damaged text on stderr
and keeps both numbers on stdout. The second extracts one object ID at a
time from a multiline array. The third keeps the completed row with ID 3,
discards the unfinished row with ID 77 and emits `null` for the next row.
The command exits with status 1.

```sh
printf '\0361\n\036bad\n\0362\n' | rjaq --seq -c . | od -An -tx1
# 1e 31 0a 1e 32 0a

printf '\036[\n{"id":1},\n{"id":2}\n]\n' |
  rjaq --seq -nc --stream 'fromstream(1 | truncate_stream(inputs)) | .id'

printf '\036[{"id":3},{"id":77,}]\n\036[{"ok":1}]\n' |
  rjaq --seq -nce --stream 'fromstream(1 | truncate_stream(inputs)) | .id'
```

After a parse error, `--seq` discards everything up to the next RS.
`--stream` keeps events already emitted. During recovery, `fromstream(inputs)`
discards its unfinished value. With `1 | truncate_stream(inputs)` it
discards only the unfinished row. One or more identity pipes after either live
producer, such as `inputs | . | .`, preserve the same recovery boundary.
The same applies to zero-argument local aliases that resolve lexically to
either producer. Recursive aliases, shadowed built-ins and aliases that
construct or filter events do not carry the boundary.
With `--stream-errors` the error
appears as `[message,path]` on stdout. Otherwise, put `--json-errors` first
to get a JSON diagnostic with `"recoverable":true` and `"status":0` on
stderr. With `-e` the last result still determines the exit status.
Without `--seq`, `--stream-errors` continues to recover at the next JSONL line.

Ordinary mode holds the current value in memory and `-s` collects the entire
file. Use `--stream` to select paths or measure very long strings. Keep the
newline after a top-level number so the reader can tell it is complete.
Raw string output has no RS prefix. Other codecs and group memory limits
are unavailable in sequence mode. See the [compatibility notes](compatibility.md#json-text-sequences).

### Stream membership

Uppercase `IN` is a jq 1.8.2 extension to the jaq 3.2.0 filters.
`IN(s)` compares the input with each value from `s`. For each candidate
from `s`, `IN(src; s)` runs `src` again on the original input. Both
forms stop at the first match and return `true`, or return `false`
when the search ends. Errors reached before a match propagate.

```sh
printf '%s\n' '{"kind":"timeout"}' '{"kind":"ok"}' |
  rjaq -c 'select(.kind | IN("error","timeout"))'
# {"kind":"timeout"}
printf '%s\n' '[2,3]' | rjaq -c 'IN(.[]; 1,2)'
# true
```

### Streaming aggregates

For a JSON array or JSONL file, rjaq can count or sum values as it reads
them. Use the normal filters. `--stream` would change the input to events.

Count messages in one model request.

```sh
rjaq '.request.messages | length' examples/ai/context.json
# 7
```

Count JSONL records without retaining them all.

```sh
rjaq -s length examples/ai/trace.jsonl
# 10
```

Three ways to total per-message token counts.

```sh
data='{"messages":[{"tokens":120},{"tokens":8}]}'
printf '%s\n' "$data" | rjaq '.messages | map(.tokens) | add'
printf '%s\n' "$data" | rjaq 'sum(.messages[].tokens)'
printf '%s\n' "$data" | rjaq 'reduce .messages[] as $m (0; . + $m.tokens)'
# 128
```

`sum` and `sum(filter)` are rjaq extensions. They ignore `null`, return
`0` for no numbers and reject other nonnumeric values. For a filter
shared with jq and jaq, use `add`, which returns `null` on an empty array.

To return zero even for an empty JSONL file, put the last `// 0` after `add`.

```sh
printf '%s\n' '{"usage":{"total_tokens":5}}' '{}' '{"usage":{"total_tokens":false}}' |
  rjaq -cs 'map(.usage.total_tokens // 0) | add // 0'
# 5
```

With `-s`, this streams fixed paths of required string keys. The inner
`// 0` handles missing, `null` or `false` counters. Omit it to pass each
value directly to `add`, as in `map(.n) | add // 0`. The final default
applies only when `add` succeeds and returns `null` or `false`. Strings,
arrays and objects keep their usual addition rules and the result can
grow in memory.

The optimization covers fixed paths, simple field mappings and single
accumulator reductions with a literal seed. String `length` counts Unicode
characters in chunks. Object `length` retains distinct keys. Multi-result
updates, computed paths and filters reading additional input use the
general evaluator. Large selected values or growing accumulators still
need memory. Syntax errors anywhere in a record prevent its aggregate
from being emitted.

For a JSONL log with missing counters, use `-n` so the built-in `inputs`
reads every record, including the first one.

```sh
printf '%s\n' '{"tokens":2}' '{}' '{"tokens":false}' '{"tokens":3}' |
  rjaq -nc 'reduce inputs as $row (0; . + ($row.tokens // 0))'
# 5
```

The [single-field sum](ai-benchmarks.md#summing-optional-counters) keeps
only the current record and accumulator. Since 0.18.0, the same applies
to [nested counters](ai-benchmarks.md#summing-nested-counters).

```sh
printf '%s\n' '{"usage":{"total_tokens":2}}' '{}' '{"usage":{"total_tokens":0}}' |
  rjaq -nc 'reduce inputs as $row (0; . + ($row.usage.total_tokens // 7))'
# 9
```

Use one row variable, a numeric literal as the initial value and an update
of the form `. + ($row.path.to.key // 7)`. Each step must be a fixed
string key without `?`. The default can be any numeric literal. It applies
to missing fields, `null` and `false`. Zero counts as a value. Empty input
returns the initial value. Multiple initial values or a fallback that
produces several results can require keeping earlier records for other branches.

### Index rows by key

Uppercase `INDEX` adds jq 1.8.2 indexing to the jaq 3.2.0 filters.
`INDEX(key)` visits the values of the input array or object.
`INDEX(stream; key)` takes each row from `stream` instead. Each result
of `key` on that row becomes a field name via `tostring`. A row with
no keys is skipped. For repeated names, the last row wins and the
first occurrence sets the position. One object is emitted on success.
Memory use grows with the retained keys and rows.

```sh
printf '%s\n' '[{"id":"a"},{"id":"b"}]' | rjaq -c 'INDEX(.id)'
# {"a":{"id":"a"},"b":{"id":"b"}}
printf '%s\n' '{"id":7}' '{"id":"7","n":2}' | rjaq -nc 'INDEX(inputs; .id)'
# {"7":{"id":"7","n":2}}
```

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
  predicates or dynamic paths can use the general evaluator.

When generating a wide report, use 0.15.1 or later. In 0.15.0, a filter
like `.data | {total: (.a.r | map(.x) | add)}` could exhaust the stack
when expanded to thousands of fields. The general evaluator now builds
objects iteratively for fixed keys with recognized single-result expressions.
The [CLI tests](../tests/agent_cli.py) cover 1,024 and 2,048 fields,
including quoted paths and fixed array indices. Computed keys and fields
that can yield multiple results still use recursion.

### Join rows with an object

Uppercase `JOIN` extends the jaq 3.2.0 filters with jq 1.8.2 object
lookups. `JOIN(index; key)` collects one array of results for the
input's values. `JOIN(index; rows; key)` emits a separate array for
each row. It starts with that row and appends one lookup result per
key. Missing fields yield `null`. Keys must be strings, so use
`tostring` for numeric IDs. `JOIN(index; rows; key; project)` runs
`project` on each such array and emits its results as they arrive.

```sh
printf '%s\n' '[{"id":"a"},{"id":"b"}]' | rjaq -c 'JOIN({"a":9}; .[]; .id; .[1])'
# 9
# null
```

### Out-of-order traces and group limits

From the repository root, keep the latest snapshot for each attempt. Use stable
IDs and numeric `seq` values. The last snapshot wins a tie.

```sh
rjaq -cs --max-groups 10000 -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
```

`--max-groups` limits distinct keys in the first streaming table across the input stream.
A new key beyond the limit returns status 5 without a partial summary.
[Grouping examples](grouping.md#out-of-order-traces-and-group-limits) cover retries,
token usage, OpenTelemetry and MCP.

### Budget the grouping buffer

Use `--max-group-bytes` to limit memory charged to grouping buffers.
The process can use more memory. This example allows 4 MiB and writes
one JSON statistics record per successful aggregation to stderr. A joined
stream uses `"<multiple>"` as the file name.

```sh
rjaq -cs --max-group-bytes 4194304 --group-stats -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
```

Spill files are unencrypted. Use `--spill-dir DIR` to choose a location or
`--no-spill` to stop with status 5 when a spill is needed.
See [what the budget covers](grouping.md#budget-the-grouping-buffer) and
[how to read the statistics](grouping.md#read-group-statistics).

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

For `select(.status == "error") | .call_id`, rjaq compiles the predicate
and fixed projection once, skips the general evaluator on successful
records and replays type errors for accurate diagnostics. Skipped fields
still undergo syntax checks. In [0.15.0](ai-benchmarks.md#nested-fields-in-select),
`select(.ok) | .usage.total` can skip a large sibling inside `usage`.
Requesting `.usage` itself still keeps the entire object.

## Native Rattle requirements

[Check the dialect of the interpreter and native tests before committing](development.md#native-rattle-requirements).

## Formal verification with Rattle

[Run the proof checks and compare the executables with their verdicts](development.md#formal-verification-with-rattle).

### Examples of checked contracts

[Find the properties checked in each module](development.md#examples-of-checked-contracts).

### Limits of the proofs

[Review the assumptions behind the proofs and what remains unchecked](development.md#limits-of-the-proofs).

## Tests

[Run the native and CLI suites or compare results with jq and jaq](development.md#tests).

### Compare two local builds

[Check an upgrade and replay a failing case offline](development.md#compare-two-local-builds).

#### Structured events

[Choose which builds must support preflight and option discovery](development.md#structured-events).

### Pull request checks

[Reproduce the CI jobs locally and investigate failures](development.md#pull-request-checks).

### Offline general queries

[Measure general queries and validate a saved report](development.md#offline-general-queries).

### Comparing filter spellings

[Compare equivalent filters on the same input](development.md#comparing-filter-spellings).

### Local verification and benchmarks

[Check release readiness and diagnose memory growth](development.md#local-verification-and-benchmarks).

## Linux release rehearsal

Follow the [Linux release runbook](releasing.md) for local verification,
installation checks and publication. [Release CI](release-ci.md) validates
the frozen branch automatically.

## Scope

[Format compatibility](compatibility.md) shows how rjaq handles
XJON, YAML and TOML values that the pinned jaq version splits, changes
or cannot read back. For YAML it also covers final line breaks, long keys
and the scope of anchors across documents.

This project targets the jq CLI on x86-64 Linux. Use it for offline diagnostics
in restricted environments while Rattle matures. The JSON reader accepts
512 nested containers. Filter parsing rejects a depth of 512, including
long chains of operators. Modules and some other formats have separate
128-level limits. The codecs, regex engine, mathematical
functions and time-zone handling are independent implementations. The
pinned compatibility suite exercises specific inputs and leaves room for
differences in other inputs, diagnostics, numerical rounding and resource
limits.
