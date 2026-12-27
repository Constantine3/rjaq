# Using and developing rjaq

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq home">](../README.md)

English | [简体中文](guide.zh-CN.md)

[Project home](../README.md) · [Script upgrades](scripting.md) · [Roadmap](roadmap.md) · [AI benchmarks](ai-benchmarks.md)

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

[rjaq 0.17.0](https://github.com/Constantine3/rjaq/releases/tag/v0.17.0)
includes a statically linked Linux x86-64 binary and a SHA-256 checksum.
Run these commands in an empty directory. The executable runs without
building Rattle. Source build instructions follow the examples.

```sh
url=https://github.com/Constantine3/rjaq/releases/download/v0.17.0
curl -fLO "$url/rjaq-linux-x86_64" &&
  curl -fLO "$url/SHA256SUMS" &&
  sha256sum -c SHA256SUMS &&
  install -Dm755 rjaq-linux-x86_64 "$HOME/.local/bin/rjaq" &&
  export PATH="$HOME/.local/bin:$PATH" &&
  rjaq --version
# rjaq 0.17.0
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

Run the commands below from the root of a `v0.17.0` checkout.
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
# rjaq 0.17.0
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

[Setup](../scripts/setup.sh) checks the SHA-256 of the
[community archive](https://github.com/CS21B043/rattle-bench/releases/tag/rattle-3237c1496)
before extracting the compiler. It checks the executable against our local
bootstrap digest before use, including when reusing an existing compiler.
On a mismatch it stops. Keep a separate checkout for source bootstraps.

## Usage

The examples using `-a` (`--ascii-output`), `builtins`, `IN`, `INDEX`, `JOIN`
and `format` require rjaq 0.16.0 or later.

Run `rjaq [options] [FILTER] [FILE ...]`. The default filter is
`.`. Standard input supplies the values when no file is given. JSON is
pretty printed by default. Pass `-c` for compact records, `-r` for raw
strings and `-n` to run once on null per file (once for standard input).
Use `--help` to see all options.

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

### Construct an XML doctype

In development builds, `doctype.external` keeps the quotes around each
identifier, as in `SYSTEM "example.dtd"`. Use single or double quotes.
The reader never opens a DTD or expands entity references.

If your script constructs `PUBLIC One two three.dtd`, recover the two
identifiers from the original XML or producer. The old string could mean
`PUBLIC "One two" "three.dtd"` or `PUBLIC "One" "two three.dtd"`.
The writer rejects unquoted identifiers. For the first interpretation,
pass this JSON to the writer.

```sh
printf '%s\n' '{"doctype":{"name":"x","external":"PUBLIC \"One two\" \"three.dtd\""}}' '{"t":"x"}' |
  rjaq --to xml .
# <!DOCTYPE x PUBLIC "One two" "three.dtd">
# <x/>
```

### Discover options on an executable

Run this command alone on a development build with discovery support.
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

The 0.17.0 release binary supports `--check`. After a direct download or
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
  `direct`, `summary`, `events`, `projected-events` and `aggregate`.
- `streaming` is true when the reader can process input incrementally.
  Regular slurp, null input and whole-text YAML, XML and TOML reads report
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
with the static forms. For example, `base64d` can preserve non-UTF-8 bytes.
Even in Unicode JSON, `html`, `sh` and `csv` preserve embedded NUL characters
in rjaq. jq 1.8.2 replaces each NUL with a backslash followed by the
digit 0 (`\0`).

### Evaluate files separately or together

With `-n`, each file starts a new evaluation. In rjaq 0.17.0 the first
reduction below prints one sum per file. With these newline-terminated
records jq 1.8.2 prints a single `33`. For one total in rjaq, emit each
JSON value on its own line and feed that stream to one reduction. This
also separates records when a file lacks a final newline.

Run in a temporary directory.

```sh
printf '11\n' > first.json
printf '22\n' > second.json
rjaq -nc 'reduce inputs as $n (0; . + $n)' first.json second.json
# 11
# 22
rjaq -c . first.json second.json | rjaq -nc 'reduce inputs as $n (0; . + $n)'
# 33
```

`-s` collects values per file. A single YAML document becomes an array,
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

With `-e`, the last value emitted **across all inputs** determines the
status. A final `false` or `null` gives 1, any other value gives 0, and
no output at all gives 4. A fully filtered last file leaves the previous
result in effect. Here both runs empty `b.json`, but only the first run
emits a value (`2` into `a.json`).

```sh
(
  set -e
  d=$(mktemp -d)
  trap 'rm -f "$d/a.json" "$d/b.json" && rmdir "$d"' EXIT
  printf '2\n' > "$d/a.json"
  printf '1\n' > "$d/b.json"
  status=0
  rjaq -cei 'select(.>1)' "$d/a.json" "$d/b.json" || status=$?
  printf 'exit %s, b.json bytes %s\n' "$status" "$(wc -c < "$d/b.json")"
  printf '1\n' > "$d/b.json"
  status=0
  rjaq -cei 'select(.>1)' "$d/b.json" || status=$?
  printf 'exit %s, b.json bytes %s\n' "$status" "$(wc -c < "$d/b.json")"
)
# exit 0, b.json bytes 0
# exit 4, b.json bytes 0
```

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
The subshell below uses a disposable directory and keeps the failing
statuses visible.

```sh
(
  d=$(mktemp -d) || exit 1
  trap 'rm -f "$d/input.json" "$d/raw.bin" "$d/out.bin" "$d/quoted.bin"; rmdir "$d"' EXIT
  printf '%s\n' '["ok","a\u0000b","tail"]' > "$d/input.json" || exit 1
  rc=0
  rjaq --raw-output0 '.[]' "$d/input.json" > "$d/raw.bin" || rc=$?
  echo "$rc"
  # 2
  od -An -tx1 "$d/raw.bin"
  # 6f 6b 00
  printf 'keep\n' > "$d/out.bin" || exit 1
  rc=0
  rjaq --raw-output0 -o "$d/out.bin" '.[]' "$d/input.json" || rc=$?
  echo "$rc"
  # 2
  od -An -tx1 "$d/out.bin"
  # 6b 65 65 70 0a
  rjaq -a --raw-output0 '.[]' "$d/input.json" > "$d/quoted.bin"
  echo "$?"
  # 0
  od -An -tx1 "$d/quoted.bin"
  # 22 6f 6b 22 00 22 61 5c 75 30 30 30 30 62 22 00
  # 22 74 61 69 6c 22 00
)
```

In `input.json`, `\u0000` is a valid JSON escape that decodes to a NUL
character inside the second string. Redirecting stdout without `-a`
flushes the earlier result (`6f 6b 00`), writes a diagnostic to stderr,
omits `tail` and exits with status 2. Staging output with
[`-o`](#output-files-and-exit-status) also exits with status 2, while
leaving an existing `out.bin` intact (`6b 65 65 70 0a`). Adding `-a`
exits with status 0 and emits three quoted strings, encoding the
embedded NUL as the ASCII escape `\u0000` (`5c 75 30 30 30 30`) so only
each trailing `00` byte marks a record boundary.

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

For valid inputs, if the same name is bound more than once with `--arg`,
`--rawfile`, `--slurpfile` or `--argjson`, rjaq 0.17.0 applies them in that
fixed order, whatever order they appear in on the command line, and the last
binding in that fixed application order wins. So `--argjson` wins over the
other three and `--slurpfile` wins over `--rawfile` and `--arg`. Repeating
the same option keeps the last value. Both `$x` and
`$ARGS.named.x` see the winning value:

```sh
rjaq -nc --arg x alpha --arg x beta '[$x,$ARGS.named.x]'
# ["beta","beta"]
rjaq -nc --argjson x 1 --arg x beta '[$x,$ARGS.named.x]'
# [1,1]
```

jq 1.8.2 differs: for valid inputs it takes the first binding on the command
line, so it keeps `alpha` in the first command, and when `--arg` comes before
`--argjson` it also keeps the `--arg` value. Do not rely on a repeated name
when a script must run under both. Give each value its own name and choose
explicitly in the filter instead, for example
`rjaq -nc --arg x_text alpha --argjson x_json 2 '$x_json'`, which selects
the JSON value and prints `2` on rjaq, jq and jaq. In rjaq, an earlier
binding is still read and checked, so an invalid value or a missing file can
fail the command even when a later binding wins: `-nc --argjson x 2 --rawfile x missing '[$x,$ARGS.named.x]'` with an absent file exits with
status 2 on rjaq, with empty stdout and an error on stderr, while jq prints
`[2,2]` and exits with status 0. An invalid earlier `--argjson x '{' --argjson x 2` fails on rjaq with status 5.

```sh
printf '%s\n' '{"ids":[3,5]}' | rjaq --unbuffered -c '.ids[]'
# 3
# 5
printf '%s\n' '{"a":[1,]}' | rjaq --json-errors --stream -c .
# [["a",0],1]
# {"kind":"diagnostic","line":1,"column":9,"path":["a",1],"file":"<stdin>","category":"input","message":"Expected another array element at line 1, column 9","status":5,"code":"invalid_input"}
```

With `--unbuffered`, even a single input that yields multiple outputs flushes
each result separately. The default can batch until the record ends. Slurping
still waits for input to finish and staged groups remain private until all
groups succeed. File replacement still waits for success.

In the last example the first line goes to stdout and the second to stderr.
Place `--json-errors` first so it is active if a later option fails. Each
uncaught CLI error produces a single JSON line with `kind` set to `diagnostic`,
a `category` of `usage`, `compile`, `io`, `input` or `evaluation`, a `message`
and numeric exit `status`. When available, `file` identifies the input or
filter that failed. In development builds an `io` diagnostic for a failed
`--rawfile` or `--slurpfile` binding includes the supplied path in `file`,
even for invalid JSON in a slurp file. If rjaq cannot create, flush or rename
the temporary file for `-o`, rjaq 0.15.0 reports the destination in `file`
exactly as supplied. The same applies to the single `usage` diagnostic
when `-i` and `-o` conflict.

Some diagnostics also include a stable string `code`. If it is missing or
unknown, use `category` and `status`. Avoid parsing `message`.

| `code` | Meaning |
|---|---|
| `unsupported_group_plan` | The query or input mode cannot enforce the requested group limit. |
| `group_limit_exceeded` | A new key would exceed `--max-groups`. |
| `group_budget_exceeded` | A row or other required state cannot fit in `--max-group-bytes`. |
| `spill_disabled` | The next step needs a spill that `--no-spill` forbids. |
| `spill_io_error` | A spill file operation failed. Check the directory and disk. |
| `invalid_filter` | The filter or an imported module failed to compile. |
| `invalid_input` | Parsing an input record failed, including a recovered `--seq` record. |

The code identifies the operation that failed. An accumulator shares
space with live buffers and can exhaust the remaining budget. Enabling
spill may free enough space in that case, but cannot fit a single row
larger than the entire budget. `group_budget_exceeded` alone does not
predict whether retrying with spill will work.

A recovered record keeps `recoverable` set to `true` and `status` set to `0`.
User errors from `error(...)` and statistics never receive these codes.

For filter syntax errors, use `file` and the zero-based UTF-8 `byte` to
locate the error in the full source, including comments and declarations.
Since 0.15.0, a syntax error in the body of a module loaded with `import`
or `include` identifies the resolved module path. Development builds also
locate errors in that module's header, including metadata and import aliases.
For nested modules the location points to the file with the syntax error.
An offset in `message` can be relative to the parsed body or metadata.

For JSON records, `line` is the first line of the record,
counted from 1, and the byte offset starts at the beginning of that line.
Stream errors include the reader's line, `column` and `path`. A column can
be 0 at a line break.

In this mode `--group-stats` adds a kind of `group-stats` to its counters.
`--stream-errors` still emits recoverable errors as data on stdout. Expected
`-e` statuses, explicit filter writes to stderr, the REPL and the test-file
runner keep their own behavior. See the [compatibility notes](compatibility.md#scripting-options).

Among file names, or after `--args`, rjaq skips a lone `-` without a message.
With no input files it still reads stdin. If a file is named too, the piped
records are not read. The usual exit status rules for files, filters and `-e`
still apply.

Once the filter is given, a `-` after `--` counts as a file named `-`, or as a
string for `--args`. For example, `rjaq -c . -- -` reads the file named `-`.
In `rjaq -c -- -` the dash is the filter, so compilation fails with status 3.
Run these examples in an empty directory.

```sh
echo 23 > a.json
echo 42 > ./-
echo 7 | rjaq -c . - a.json
# 23
echo 7 | rjaq -c . /dev/stdin a.json
# 7
# 23
rjaq -c . ./-
# 42
rjaq -nc --args '$ARGS.positional' -- -
# ["-"]
```

jq 1.8.2 treats `-` differently, so check scripts that you port from it.
With `7` on stdin and the two files above, each command exits with status 0
and prints:

| Arguments | rjaq | jq |
| --- | --- | --- |
| `-c . -` | `7` | `7` |
| `-c . - a.json` | `23` | `7`, `23` |
| `-c . -- -` | `42` | `7` |
| `-c . ./-` | `42` | `42` |
| `-nc --args '$ARGS.positional' -` | `[]` | `["-"]` |
| `-nc --args '$ARGS.positional' -- -` | `["-"]` | `["-"]` |

To read stdin together with files, replace `-` with `/dev/stdin`. Write `./-`
for a file named `-`, and put `--` after the filter to pass the string `-`.
Each of these gives the same result in jq. The [option tests](../tests/flags.py)
pin the rjaq results for a lone `-`.

## Agent traces and model context logs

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

With [fixed fields and defaults](ai-benchmarks.md#fixed-fields-with-defaults),
`.usage.total_tokens // 0` returns zero for a missing field, `null` or `false`.
Use `.usage.total_tokens // empty` to skip those results. For a top-level
`//`, rjaq 0.15.0 can skip unrelated data when the path uses only
mandatory object keys and the fallback is a scalar literal or the built-in
`empty`. A fallback such as `.tail.num` can read the original record, so the
reader keeps it in full.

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

In `--stream` or `--stream-errors`, the reader can test an exact path or its
last component before allocating a string value. It validates skipped text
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
time from a multiline array.

```sh
printf '\0361\n\036bad\n\0362\n' | rjaq --seq -c . | od -An -tx1
# 1e 31 0a 1e 32 0a

printf '\036[\n{"id":1},\n{"id":2}\n]\n' |
  rjaq --seq -nc --stream 'fromstream(1 | truncate_stream(inputs)) | .id'
```

After a parse error, `--seq` discards everything up to the next RS.
`--stream` keeps events already emitted. With `--stream-errors` the error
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

Version 0.15.0 [sums these counters in one pass](ai-benchmarks.md#summing-optional-counters).
It keeps the current record and accumulator. This applies to `reduce` with
one row variable, a numeric literal as the initial value and an update of
the form `. + ($row.key // 0)`. The lookup must use a single mandatory string
key. The default can be any numeric literal and applies to missing fields,
`null` and `false`. Zero counts as a value. Empty input returns the initial
value. Multiple initial values or a fallback that produces several results
can require keeping earlier records for other branches.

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

Try these synthetic JSONL examples from the repository root. They assume
an explicit envelope with stable identifiers and numeric sequence numbers.
Adapt a provider export to the sample fields before running these filters.

```sh
rjaq -cs --max-groups 10000 -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
rjaq -cs -f examples/ai/usage.jq examples/ai/usage.jsonl
rjaq -cs -f examples/ai/otel.jq examples/ai/otel.jsonl
rjaq -cs -f examples/ai/mcp.jq examples/ai/mcp.jsonl
```

- [Latest trace](../examples/ai/trace-latest.jq) groups by run, event, span,
  call and attempt. The largest `seq` wins. An equal maximum keeps the last
  occurrence. A failed attempt followed by a successful retry contributes
  to `failed_attempts` and leaves `failed_calls` unchanged. Calls without
  a final outcome are pending. Use stable IDs on every snapshot.
- [Token usage](../examples/ai/usage.jq) reads simplified Claude, OpenAI
  and Codex records. It keeps one cumulative snapshot per turn and totals
  available input and output counts by source, model, session and agent.
  Missing counts increment `incomplete`. These records represent snapshots,
  so convert token deltas before using this example.
- [OpenTelemetry](../examples/ai/otel.jq) takes flattened spans, reports
  parent-child edges and counts missing parents and spans with status code 2.
- [MCP](../examples/ai/mcp.jq) expects joined `tools/call` records with an
  attempt number. A missing `elapsed_ms` marks a pending attempt. The error
  percentage counts RPC errors and tool failures among completed attempts.

The interpreter recognizes `group_by` followed by `map(max_by(.seq) | .status)`
and similar `min_by` or fixed object projections. It keeps a candidate for
each key. With `-s`, the rest of the filter can process the resulting array.
Ordered groups need no lookup index until a key arrives out of order.
The [group index](../src/aggregate/group_index.rt) stores the positions of distinct
keys. Integer IDs use compact storage. Text, arrays, objects and mixed
numeric representations use the same equality rules as the evaluator.

For a supported `-s` grouping that ends in `map(...)` followed by `add`, `sum`
or `length`, rjaq processes the mapped results in group order without
building the intermediate array. A tied `max_by` keeps the last arrival
and a tied `min_by` keeps the first. For example, to sum each call’s latest
token count, run the following command on cumulative snapshots.

```sh
rjaq -cs 'group_by(.call_id) | map(max_by(.seq) | .tokens) | add' calls.jsonl
```

`--max-groups N` is an optional rjaq limit on the first streaming grouping
or distinct-count table per JSONL file with `-s`. Existing keys can update
at capacity. An additional key fails with exit status 5 and no partial
summary for that file. Unsupported plans fail with status 2. This limit
counts keys, so large values, nested tables and subsequent filters can
still use more memory. The default is unlimited.

### Budget the grouping buffer

For a supported `-s` JSON grouping or distinct count, `--max-group-bytes N`
sets one positive byte allowance per file. The default uses an in-memory
index. These examples share 4 MiB across active buffers and put temporary
files in the current directory. The second also reports memory and disk use.

```sh
rjaq -cs --max-group-bytes 4194304 --spill-dir . \
  'group_by(.call_id) | map(max_by(.seq) | .tokens) | add' calls.jsonl
rjaq -cs --max-group-bytes 4194304 --spill-dir . --group-stats \
  'group_by(.call_id) | map(max_by(.seq) | .tokens) | group_by(.) | map(length)' calls.jsonl
```

- Sorts, nested groups, retained keys and accumulator values, merge buffers,
  downstream grouping and staged JSON output draw from the same allowance.
  Spare capacity counts. Shared children count once per reference. A sort
  can flush a large sibling or pending output to make room.
- Merges compare keys from up to 8 runs. Only the selected run supplies
  a payload. Wide keys can be reread from disk. Ties and floating-point
  additions preserve input order. `--max-groups` applies to the first table.
- Supported later groups, distinct counts, folds and simple `map` projections
  consume completed groups directly. A terminal `reverse` can read records
  backwards from disk. Direct array and `.[]` output stays private until
  all groups succeed. A final scalar `add` over strings or arrays can
  stage complete prefixes under pressure.
- rjaq 0.11.0 streams the [usage](../examples/ai/usage.jq) and
  [MCP](../examples/ai/mcp.jq) summaries under this option. It selects
  the provider's token counts per turn and computes per-tool error rates
  and durations from completed attempts. A downstream `group_by(.) | map(length)` can
  count repeated keys before sorting. The index shares the budget and
  partial counts survive a switch to disk. When a branch of `if` or the
  right side of `//` would start a new reduction, rjaq can return to
  ordinary evaluation to skip unused work. See the
  [scale measurements](ai-benchmarks.md#streaming-summaries-and-repeated-grouping).
- In 0.12.0, the [retry](../examples/ai/trace-latest.jq) and
  [span](../examples/ai/otel.jq) queries sort the winning snapshots by run
  or trace and apply the final map to one group at a time. The evaluator
  still needs the current group, its local arrays and the resulting object.
  One very large trace can therefore increase RSS. If the group spills,
  rjaq reads it back as an array before evaluation. Group maps with side
  effects or unsupported expressions keep the ordinary evaluation path.
  See the [two scale tests](ai-benchmarks.md#trace-count-and-trace-size).
- Use `--spill-dir DIR` on a local disk with room for intermediate runs.
  The default is `TMPDIR` or `/tmp`. Temporary files are created exclusively
  with mode `0600`, unlinked before use and reclaimed on close. Data is
  unencrypted. Replace `--spill-dir DIR` with `--no-spill` to exit with
  status 5 when a spill is needed. An indivisible projected row or
  accumulator that cannot fit also exits with status 5. Unsupported initial
  grouping queries and disk errors exit with status 2.

With `--group-stats`, each successfully processed input file adds one JSON
line to stderr in input order. This requires `--max-group-bytes` and
leaves stdout and `-e` behavior unchanged.

- `file` is the input name as supplied, or `<stdin>`. `plan` names the
  selected strategy (`aggregate` for budgeted grouping). A failed file
  adds no statistics. Earlier successful files keep their reports.
- `input_rows` counts input values before filtering. `group_count` counts
  distinct first-stage keys, even when a later stage groups the results
  again. Spill runs and merges do not add to either count. `output_rows`
  counts top-level values, regardless of line breaks or `-j`. For example,
  `group_by(.) | map(length)` on `1 2 1` reads 3 values, finds 2 groups
  and emits 1 array. Empty input produces 0 groups and 1 empty array.
  Appending `.[]` emits 2 values in the first case and 0 in the second.
  These counts describe the workload. The byte limit covers grouping
  buffers and can be lower than process RSS.
- `limit_bytes` and `peak_bytes` give the allowance and peak simultaneous
  charges. `peak_merge_bytes` includes run I/O and cached keys.
  `peak_accumulator_bytes` covers retained group keys and variable-size
  reduction state. `peak_pipeline_bytes` covers later sort, fold and replay
  buffers. `peak_output_bytes` includes staged bytes and output file buffers.
  Peaks can occur at different times. Direct scalar output can have zero
  staging cost even when `output_bytes` includes a line terminator.
- `spill_bytes` counts bytes written to temporary files, including rewrites,
  replay data and staged output. `merge_passes` is the deepest merge path
  across the file, counting a final merge of multiple runs. Reading one run
  adds no pass. `materialized` flags a complete intermediate array replayed
  for general evaluation, including a spilled group or the input to `sort`.
- Version 0.12.0 also reports `merge_write_bytes` (intermediate merge writes
  included in `spill_bytes`), `encoded_rows` (row payloads encoded as XJON),
  `payload_buffers` (temporary XJON row buffers read across passes) and
  `peak_group_rows` (largest group handed to a local map with bindings).
  An in-budget group can have a nonzero row count with `materialized=false`.
  The local map's own temporary arrays fall outside the grouping budget.

**Process RSS can exceed the allowance.** Fixed control structures, the
current input, comparison operands, per-item parsing and formatting scratch,
diagnostics and the general evaluator need additional space. Whole-array
filters, some nested results, duplicate output fields and other formats may
still materialize arrays. See [measured costs](ai-benchmarks.md#disk-spill).

A virtual address space limit (`RLIMIT_AS`) counts mappings that are
not resident. On our Linux host, 0.10.0 and 0.11.0 each mapped about
268 MiB while waiting for input. With a 32 MiB address space limit, both
terminated with `SIGSEGV` even on `--version`. The
[response test](../tests/group_response.py) checks 384 MiB of output
under a 320 MiB address space limit with a 1 MiB grouping budget.

For `select(.status == "error") | .call_id`, rjaq compiles the predicate
and fixed projection once, skips the general evaluator on successful
records and replays type errors for accurate diagnostics. Skipped fields
still undergo syntax checks. In [0.15.0](ai-benchmarks.md#nested-fields-in-select),
`select(.ok) | .usage.total` can skip a large sibling inside `usage`.
Requesting `.usage` itself still keeps the entire object.

In the [OpenTelemetry example](../examples/ai/otel.jq), adjacent snapshots
can reuse the previous compound key. During the second grouping rjaq
builds one sorted index of string IDs per trace for repeated parent
lookups. Mixed types, array subsequence matches and redefined builtins
continue through the general evaluator.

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

### Examples of checked contracts

| Module | Contract coverage |
| --- | --- |
| [Indexing](../src/index.rt) | Positive and negative offsets, saturated slice boundaries, mixed-radix carries for combinations |
| [Integer limbs](../src/bigint/limb.rt) | Decimal digits, base decomposition, arithmetic bounds, carries and borrows |
| [Integer blocks](../src/bigint/block.rt) | Ghost bounds on two-limb blocks, exact add, subtract, decimal extension and multiply-add |
| [Cursors](../src/cursor.rt) | Progress, saturating bounds, parser depth |
| [Input modes](../src/planner/mode.rt) | Necessary and sufficient conditions for attempting each optimized reader, and which unmatched group limit to report |
| [Group limits](../src/aggregate/group_index.rt) | A new group fits within the cap, or the count has already reached the cap |
| [Grouping byte budget](../src/aggregate/spill.rt) | Check whether a projected row fits without overflowing the byte count |
| [Group reservations](../src/aggregate/budget.rt) | Verify remaining capacity and exact totals after shrinking, replacing or growing a reservation. Growth preserves other charges up to `usize::MAX` and saturates above it. An old charge larger than the total yields the new charge |
| [Stream quotas](../src/quota.rt) | Limit and skip emissions, exhaustion and progress |
| [Unicode](../src/unicode.rt) | Hexadecimal decoding, UTF-16 surrogate validation and scalar reconstruction |
| [CBOR](../src/cli_formats/cbor/width.rt) | Header width round trips, reserved markers and [bignum conversion](../src/cli_formats/cbor/digits.rt) |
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
termination of arbitrary filters, equivalence to jaq, correctness of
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
options with jq. It also checks 260 jaq filter signatures on 2,190 inputs.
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

The documentation build and the individual shell examples use Bash as
`sh` on a temporary PATH to preserve backslashes in the logfmt input.
GitHub Actions enables `RJAQ_CI_UPSTREAM=1` for the required `core` job.
After the self-upgrade it runs `python3 scripts/ci-upstream.py` with the
same proof-checked executable. The script uses a fresh report and example
directory, checks all 1,528 cases and 1,078 distinct tests against the
pinned inventory and CLI SHA-256, then replays the generated manual with
`--run-tests`. The Cargo control results are separate. A failure at any
stage fails the job.

To repeat just that stage locally, install the tools above and run
`python3 scripts/ci-upstream.py` from the repository root after
`./scripts/ci.sh core`. The latter alone skips the upstream downloads.

### Compare two local builds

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

#### Structured events

For a release without query preflight on the left and a build with the
Agent CLI changes on the right, add `--agent-cli after`. Use
`--agent-cli both` when both builds include them. By default the runner
probes each program with `--check -n true` and expects the new fields
on silent success. Two builds can print the same version. Pin the profiles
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

### Pull request checks

The [GitHub Actions workflow](../.github/workflows/ci.yml) runs two jobs
on every pull request, on pushes to `main` and on manual runs. Confirm both
jobs pass on the latest commit. A new push cancels superseded runs only
on the same pull request.
The `checks` job covers the dialect, bilingual documentation, charts and
release metadata. It also rejects broken fixtures and replays a failed
differential case. It tests the upgrade, benchmark and streaming harnesses
offline and rejects altered inventory evidence on sealing and repacking.
Run it without a compiler from the repository root.

```sh
./scripts/ci.sh check
python3 tests/ci_checks.py
python3 tests/release_checks.py
```

The `core` job uses the [prebuilt compiler](#build) to build the CLI and
test harness, checks both Rattle verdicts and runs the native tests.
It then reuses the same executable for the standalone CLI suite, including
streaming and spills, differential and planner comparisons and a self-upgrade
with 22 behavioral cases plus discovery. `--discovery both --current-inventory`
checks each side against the exact source inventory, so identical omissions fail. This offline
comparison needs no baseline, jq or jaq.

In GitHub Actions, `RJAQ_CI_FORWARD=1` also checks the upgrade from the
pinned Linux x86-64 release. To replay it locally, run `python3 scripts/ci_forward.py`
from the repository root after `./scripts/ci.sh core`. It downloads 0.17.0
with curl, verifies its SHA-256 before execution and compares it with the
same proof-checked CLI using `--agent-cli both --discovery after`. Even if
the versions match, only the candidate must list the current options.
Each run checks a fresh report for 22 passes and one discovery addition.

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

### Offline general queries

Run this optional suite from the repository root on Linux with GNU time.
It runs separately from the AI benchmarks and release checks. For a single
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
files. On a development checkout that still prints the last release
version, run the checks independently. Set `BEFORE` to the verified 0.17.0
release and use a fresh output directory. Both programs support preflight.
Only the development build lists options. These checks do not seal an archive.

```sh
./scripts/ci.sh verify
./scripts/ci.sh bench
python3 tests/upgrade.py --before "$BEFORE" --after ./bazel-bin/rjaq --agent-cli both --discovery after --output out/dev-upgrade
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
an earlier failure. This diagnostic is separate from CI.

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
  and checks the pinned jaq inventory. Set `JAQ_SOURCE` to reuse a local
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
this directory with the binary when redistributing it.

A failed comparison leaves the seed, arguments, input, stdout, stderr
and exit statuses under `differential/` for local replay. Running either
step alone invalidates the local `verified.sha256` manifest. Rerun the full
command before a release. To check an extracted archive, run
`sha256sum -c verified.sha256` from its root.

## Linux release rehearsal

See [freezing a branch and running Release CI](release-ci.md) to keep development
on the main branch moving during verification.

Use a full checkout with the previous release tag, a working pinned compiler
and a dedicated Linux Homebrew prefix with its dependencies. Allow space
under `TMPDIR` for a clean Bazel build and a private copy of the prefix.
Start by updating the program version, both guides and the release notes.
Describe a user-visible change and link a regression test, measurement or
installation check. The [release helper](../scripts/release.py) can update
the formula from the proof-checked binary.

```sh
./scripts/setup.sh
tag=v$(./bazel-bin/rjaq --version | cut -d' ' -f2)
python3 scripts/release.py formula "$tag"
```

Review and commit the changes after the dialect and documentation checks.
Run the following commands on that clean revision. To reuse a successful
local verification archive from that revision, skip the first command and pass
`--verification DIR` pointing to the extracted reports.

```sh
python3 scripts/release.py verify "$tag"
python3 scripts/release.py dry-run "$tag" --brew-template /path/to/linuxbrew
```

Before sealing the archive, `verify` runs the [upgrade comparison](../tests/upgrade.py)
against the previous tag. It checks the old binary against that tag's formula
before running it. Set `BEFORE` to a local copy to skip that download.
The performance comparison still uses 0.10.0.

```sh
python3 scripts/release.py verify "$tag" --previous-binary "$BEFORE"
python3 -m json.tool out/ci/upgrade.json
unzip -p out/ci/verification.zip upgrade.json | cmp - out/ci/upgrade.json
```

Inspect `upgrade.json` for the commit, source tree, both versions, executable
digests and ordered results. Reports through 0.17.0 keep schema 2 and 22
cases, including the documented 0.14.0 to 0.15.0 file transitions and the
first `--explain` addition where applicable. Later candidates require schema 3
and a final `discovery` row. The helper pins each side by tag. It expects
an `addition` from 0.17.0 or when new names appear, and a `pass` for
unchanged inventories. Keep the published set fixed when extending the
source list. For example, an upgrade from 43 to 44 names requires only
43 on the older side. Removing a name fails. For each supported side
the helper checks the count and SHA-256 of the sorted names
joined by LF without a trailing LF. No errors or timeouts are allowed.
The manifest covers the report. Repacking checks the same identities and
outcomes again. Archives without this report require fresh verification.
Starting a new `verify` run invalidates the prior `release.json` for that tag.

The dry run never publishes. It rejects inconsistent metadata and exercises
the [negative tests](../tests/release_checks.py). It compares two new source
exports with independent Bazel output directories, then checks the result
against the verified binary. Investigate any difference between `build-1`
and `build-2` before claiming reproducibility.

The helper tests direct installation, a clean Homebrew install and an
upgrade. It uses separate copies of the supplied prefix with private caches
and configuration. It seeds the original formula URLs with the staged
downloads. Pass `--previous-binary FILE` to reuse a local asset matching the
previous tag's formula. Both paths run the formula tests and verify the
installed executable. The build record in `out/$tag/release.json` identifies
the tested tree, Rattle revision and checksums.

To rerun just the installation checks, use the same clean checkout, staged
binary and `SHA256SUMS`. Set `BEFORE` to the previous release asset. Keep
`TMPDIR` short enough for Homebrew's Unix sockets. If Homebrew reports
`Inherited sandbox permits writes to` for the private copy, set `TMPDIR` to a
short, writable scratch directory outside `/tmp` and retry with Homebrew's
sandbox enabled.

```sh
python3 scripts/release.py installed "$tag" --brew-template /path/to/linuxbrew --previous-binary "$BEFORE"
```

The command needs no compiler. It prints the stage, tag, digest and cases
for `direct`, `fresh`, `upgrade-before` and `upgrade-after`. Each stage
checks the private executable, raw NUL bytes, a structured compile error,
sequence recovery and preservation of the destination on failure.
Starting with 0.17.0 it also requires silent `--check` success.
Each stage runs `--capabilities` on the executable inside that prefix.
Releases through 0.17.0 must reject the flag with the expected usage error.
Later releases must list exactly the expected long names on every installation path.
An upgrade checks the previous and candidate tags separately, so an option
introduced by the candidate is required only after the upgrade.

A failure names the stage, case and differing result. Only a successful
`dry-run` writes the `installed` summary in `release.json`. Each stage includes
the inventory count and digest, or `null` for a verified legacy response.
An installation replay preserves the receipt on success and clears it on
failure. Installation checks leave `verification.zip` untouched.

After tagging the same tree locally, run `python3 scripts/release.py check "$tag"`
on that commit. Publish `rjaq-linux-x86_64`, its `SHA256SUMS` file and
`verification.zip` from the staged directory. Include the archive checksum
from `verification_sha256` in the release notes. Verify the published binary
using the direct installation steps and check the archive against that checksum.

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
