# Upgrading scripts that use rjaq

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq home">](../README.md)

[Guide](guide.md) · [Compatibility](compatibility.md#scripting-options) · [Changelog](../CHANGELOG.md)

Use [official jq as the reference](compatibility.md#jq-compatibility-policy) when migrating a jq script.
Include empty input, multiple records and an error followed by another record.
Compare any bytes written before failure as well as the exit status. Test
rjaq-specific options separately. Check whether the script relies on an
[upstream bug](compatibility.md#upstream-bugs) before relying on identical behavior.

## A successful command can write different bytes

Run the following in an empty disposable directory with the release you
want to check on your PATH. The examples overwrite their own test files.
Check the version and the SHA-256 against the [formula](../Formula/rjaq.rb)
at the corresponding tag.

```sh
rjaq --version
printf '[1,2]\n' | rjaq -c -o .csv '.'
od -An -tx1 .csv
printf '[1,2]\n' | rjaq -c --to csv -o .csv '.'
od -An -tx1 .csv
printf '[1,2]\n' | rjaq -c --to json -o .csv '.'
od -An -tx1 .csv
```

All three writes exit 0 and leave stdout and stderr empty. The first
command that writes a file produces `31 2c 32 0a` (CSV) on 0.14.0 and
`5b 31 2c 32 5d 0a` (JSON) on 0.15.0, 0.15.1 and 0.16.0.
Since [the change to extension detection](https://github.com/Constantine3/rjaq/pull/20),
the leading dot in `.csv` alone does not supply an extension.
Pin `--to csv` to keep the earlier bytes or `--to json` to get JSON on
all four releases. See `test_output_paths` in the [CLI tests](../tests/agent_cli.py).

These examples were checked with direct Linux x86-64 release downloads.
The [build script](../scripts/setup.sh) pins Rattle at `3237c14` and the
0.16.0 source build uses Bazel 9.3.1. This describes the tested builds
and makes no commitment about future platforms or maintenance periods.

## Delete original array elements by index

rjaq applies `delpaths` in the order given. Deleting one element shifts each
later element one position to the left. Both commands exit 0.

```sh
printf '%s\n' '[[0,1,2,3,4,5,6,7,8,9]]' | rjaq -c 'delpaths([[0,4],[0,6]])'
printf '%s\n' '[[0,1,2,3,4,5,6,7,8,9]]' | rjaq -c 'delpaths([[0,6],[0,4]])'
```

The first removes the original values `4` and `7`. After the first deletion,
index `6` holds `7`. The second removes the original `6` and `4`, as jq does
in both examples. To remove distinct nonnegative indices in one array,
delete in descending order. This advice does not cover repeated or negative
indices, different parent arrays or overlapping paths.

## What to assert

The following probes use the same disposable directory. Check the status
of each command separately. Some intentionally fail.

```sh
rjaq -nc --args '$ARGS.positional' -- -x
printf '["a","b"]' | rjaq --raw-output0 '.[]' | od -An -tx1
printf '\0361\n\0362\n' | rjaq --seq -c . | od -An -tx1
printf 'true\nfalse\n' | rjaq -ce .
printf '1\n' | rjaq -ce empty
printf '1 2\n' > a.json
printf '3\n' > b.json
rjaq -cs . a.json b.json
printf '9\n' > keep.json
printf '1\n[1,]\n' | rjaq -c -o keep.json .
cat keep.json
printf '1\n[1,]\n' | rjaq --json-errors -c .
```

- **Arguments.** After `--`, `-x` is data. The first result is `["-x"]`
  followed by LF. See `test_arguments` in the [CLI tests](../tests/agent_cli.py).
- **Framing.** Raw strings end in NUL (`61 00 62 00`). Each compact
  sequence value starts with RS and ends with LF (`1e 31 0a 1e 32 0a`).
  See the [sequence tests](../tests/streaming.py) and [delimiter tests](../tests/flags.py).
- **Status.** With `-e`, a final false or null gives 1, no result gives 4
  and any other final value gives 0. Earlier results remain on stdout.
  See `test_exit_status_across_files` in the [flag tests](../tests/flags.py).
- **Files.** JSON inputs form one stream. Use `-n` to run once, or `-s` to
  collect `[1,2,3]` in argument order. With TOML, `-s` keeps the
  document as an object. Use `[.]` for a one-element array.
  The malformed second record exits 5 and leaves
  `keep.json` at `9` plus LF. With `-i`, an earlier successful replacement
  can survive a later failure. Keep `-o` separate from every `-i` input.
  The same name can truncate an input on 0.14.0. From 0.15.0 it exits 2
  before any replacement. See `test_output_failure_diagnostics` and
  `test_in_place_output_conflict` in the [CLI tests](../tests/agent_cli.py).
- **Events.** The final probe exits 5 after printing `1` plus LF. Read
  stderr line by line. In a `--json-errors` diagnostic require the strings
  `kind` (value `diagnostic`), `category` and `message`, and integer `status`.
  Optional fields include string `file`, integer `line`, `column` and `byte`,
  array `path` and boolean `recoverable`. A recovered sequence record has
  status 0. Ignore unfamiliar fields and avoid parsing the wording.
  With both flags, `--group-stats` uses `kind` equal to `group-stats`.
  Treat byte counts and spill volume as measurements. See `test_diagnostics`
  and `test_files_and_statistics` in the [CLI tests](../tests/agent_cli.py).

The [reference comparisons](compatibility.md#scripting-options) use jq 1.8.2
and jaq 3.2.0. Neither accepts rjaq's `--json-errors`. jq accepts
`--jsonargs` and `--unbuffered`, while jaq rejects both. jaq also rejects
`--seq`. See the [sequence differences](compatibility.md#json-text-sequences)
before relying on recovery after a damaged record.

Run the [structured upgrade checks](../tests/upgrade.py) to compare
event order, field types, locations and framing. The [field rules](../tests/upgrade_events.py)
and [failure examples](../tests/upgrade_checks.py) cover both tagged and
untagged statistics, sequence recovery and terminal diagnostics.

## Exit status after in-place edits

With `-i`, rjaq replaces each file it processes successfully. If you add
`-e`, the exit status can be 1 or 4 even after a successful replacement.
A parse, evaluation, output limit or I/O failure cancels the current
replacement. A previous successful file stays replaced. Use a private
local directory with no concurrent changes. The
[commit check](semantics.md#replacing-a-file-after-a-successful-write)
depends on the local filesystem's rename guarantees.
This example writes only to a temporary directory.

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

## JSON input with a BOM or NUL

Check the exit status before replacing a file with captured output.
An earlier record can reach stdout before a read error. This Linux
example captures stderr separately and prints stdout in hex.

```sh
(
  set -e
  d=$(mktemp -d)
  trap 'rm -f "$d/a" "$d/b" "$d/raw" "$d/escaped" "$d/out" "$d/err" && rmdir "$d"' EXIT
  printf '1\n' > "$d/a"
  printf '\357\273\2772\n' > "$d/b"
  printf '1\000 2\n' > "$d/raw"
  printf '%s\n' '"\u0000"' > "$d/escaped"
  show_json_bytes() {
    status=0
    "$tool" -c . "$@" > "$d/out" 2> "$d/err" || status=$?
    printf '%s exit %s\n' "$tool" "$status"
    od -An -tx1 "$d/out"
  }
  for tool in rjaq jq; do
    show_json_bytes "$d/b"
    show_json_bytes "$d/a" "$d/b"
    show_json_bytes "$d/raw"
    show_json_bytes "$d/escaped"
  done
)
```

Each cell gives the exit status and stdout bytes, including the final LF
(`0a`). A dash means empty stdout. The UTF-8 BOM is `ef bb bf`.
A literal zero byte (`00`) differs
from the valid JSON escape `\u0000` inside a string.

| Input | rjaq 0.17.0 | jq 1.8.2 |
| --- | --- | --- |
| BOM before 2 | 5, — | 0, `32 0a` |
| 1, then a file with a BOM before 2 | 5, `31 0a` | 5, `31 0a` |
| Raw NUL after 1 | 5, `31 0a` | 0, `31 0a 32 0a` |
| Escaped NUL in a string | 0, `22 5c 75 30 30 30 30 22 0a` | 0, `22 5c 75 30 30 30 30 22 0a` |

## NUL-delimited output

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
[`-o`](guide.md#output-files-and-exit-status) also exits with status 2, while
leaving an existing `out.bin` intact (`6b 65 65 70 0a`). Adding `-a`
exits with status 0 and emits three quoted strings, encoding the
embedded NUL as the ASCII escape `\u0000` (`5c 75 30 30 30 30`) so only
each trailing `00` byte marks a record boundary.

Since 0.19.0, when `--max-group-bytes` stages output for `--raw-output0`,
a grouped addition, field lookup or `--max-groups` failure takes precedence
over a NUL in a staged string. The command discards those results and exits 5.
If grouping succeeds, the unescaped NUL still causes status 2.

## Repeated argument names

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

## Reading environment variables

On Linux, rjaq 0.19.0 and later omit variables with invalid UTF-8 names or values
from both `$ENV` and `env`. If `RQCHECK` has an invalid value,
`rjaq -nc '$ENV | [has("RQCHECK"), .RQCHECK]'` prints `[false,null]`.
rjaq preserves a literal U+FFFD in a valid name. It does not substitute
that character for malformed bytes or change the process environment.

## Parallel files

The development build accepts `--jobs N` from 1 to 32. Without it rjaq runs
one file at a time. Use it on local JSON or JSONL exports that remain fixed
for the duration of the command. For example, to find failed requests in
two rotated server logs and retrieve their locations, run

```sh
rjaq --jobs 2 -c 'select(.status >= 500) | [input_filename,input_line_number,.request_id]' a.jsonl b.jsonl
```

The caller reads the first file of each batch. Up to N−1 other readers can
work ahead. The caller drains stdout and diagnostics in argument order.
Recoverable evaluation failures still exit 5 after later files. A fatal
input error preserves the accepted prefix and suppresses later files.
Independent readers can read ahead even when a later result is suppressed.

Each waiting file has a queue limited to 256 KiB of payload and 64 pieces.
The caller can hold one extra batch while writing. This excludes readers,
current values, formatted records, thread stacks and allocation overhead.
Start with two jobs and measure peak RSS. Use one job for very large records
or when memory is tight. A single file always uses one reader.

Only inline, independent filters qualify, such as field selection,
comparisons, objects, arrays, selected pure builtins and location queries.
Shared cursors (`-s`, `-n`, stdin, `input`, `inputs`), module files, variables,
side effects, non-JSON input, grouping budgets, shape and bad-line scans,
`--stream`, `--seq`, `--unbuffered`, `--max-output-bytes` and file writes
stay serial. With `--jobs`, `--explain` gives the planned upper bound in
`file_jobs` without opening the files. At runtime missing, nonregular and
empty inputs select serial execution. If a worker cannot start, the
caller reads that file on its turn. To migrate from experimental `--threads`,
drop the old flag. Add `--jobs` only for independent files.

## Output buffering and diagnostics

```sh
printf '%s\n' '{"ids":[3,5]}' | rjaq --unbuffered -c '.ids[]'
# 3
# 5
printf '%s\n' '{"a":[1,]}' | rjaq --json-errors --stream -c .
# [["a",0],1]
# {"kind":"diagnostic","line":1,"column":9,"path":["a",1],"file":"<stdin>","category":"input","message":"Expected another array element at line 1, column 9","status":5,"code":"invalid_input"}
```

With `--unbuffered`, even a single input that yields multiple outputs flushes
each result separately. The development build flushes the first result,
then batches up to 8 KiB until a refill, diagnostic or exit. Slurping
still waits for input to finish and staged groups remain private until all
groups succeed. File replacement still waits for success.

In the last example the first line goes to stdout and the second to stderr.
Place `--json-errors` first so it is active if a later option fails. Each
uncaught CLI error produces a single JSON line with `kind` set to `diagnostic`,
a `category` of `usage`, `compile`, `io`, `input` or `evaluation`, a `message`
and numeric exit `status`. When available, `file` identifies the input or
filter that failed. Since 0.18.0, an `io` diagnostic for a failed
`--rawfile` or `--slurpfile` binding includes the supplied path in `file`,
even for invalid JSON in a slurp file. If rjaq cannot create, flush or rename
the temporary file for `-o`, rjaq 0.15.0 reports the destination in `file`
exactly as supplied. The same applies to the single `usage` diagnostic
when `-i` and `-o` conflict.

On Linux, rjaq 0.19.0 and later report invalid UTF-8 in command-line arguments,
including file names. Arguments are checked in order, so an earlier option error takes precedence.
If an argument fails this check, rjaq exits with status 2 and empty stdout
before `-o` or `-i` can create or replace a file. If rjaq has already parsed
`--json-errors`, it writes one `usage` diagnostic to stderr. Otherwise it
writes a plain text error.

The development build can include a separate `hint` for a misspelled
builtin or a field read on an array. A failed filter can produce a diagnostic
for each failed record. Continue draining both streams and check the final
status. With `--skip-invalid`, the summary of skipped JSONL lines has
`kind` set to `warning`, code `invalid_jsonl`, a `skipped` count and up to
eight `locations` with `file` and `line`. Skips alone leave status unchanged.

Some diagnostics also include a stable string `code`. If it is missing or
unknown, use `category` and `status`. Avoid parsing `message`.

| `code` | Meaning |
|---|---|
| `output_limit_exceeded` | A new result would exceed `--max-output-bytes`. Read only the complete results already sent. |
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

With `--no-spill`, a different buffer allocation can change which operation fails first.
When upgrading, handle both `spill_disabled` and `group_budget_exceeded` for status `5`.
A wider budget sweep of the [three-key example](https://github.com/Constantine3/rjaq/issues/686) shows both changes.

A recovered record keeps `recoverable` set to `true` and `status` set to `0`.
User errors from `error(...)` and statistics never receive these codes.

For filter syntax errors, use `file` and the zero-based UTF-8 `byte` to
locate the error in the full source, including comments and declarations.
This includes errors in `module`, `include` and `import` declarations in the
entry filter. The diagnostic keeps the path as passed to `-f` and omits
`file` for an inline filter.

Since 0.15.0, a syntax error in the body of a module loaded with `import`
or `include` identifies the resolved module path. Starting with 0.18.0, rjaq also
locates errors in that module's header, including metadata and import aliases.
For nested modules the location points to the file with the syntax error.
An offset in `message` can be relative to the parsed body or metadata.

If rjaq cannot read a `.jq` dependency as text, `file` gives the resolved
path of the failing dependency, even for nested imports. The same applies
when reading or parsing a JSON file loaded with `import "data" as $cfg`
fails. Both diagnostics omit `byte` and keep category `compile`, code
`invalid_filter` and status 3. If reading the entry script itself fails,
`file` keeps the path passed to `-f`. The category is `io` and the status is 2.

For JSON records, `line` is the first line of the record,
counted from 1, and the byte offset starts at the beginning of that line.
Stream errors include the reader's line, `column` and `path`. A column can
be 0 at a line break.

In this mode `--group-stats` adds a kind of `group-stats` to its counters.
`--stream-errors` still emits recoverable errors as data on stdout. Expected
`-e` statuses, explicit filter writes to stderr and the test-file
runner keep their own behavior. See the [compatibility notes](compatibility.md#scripting-options).

## Standard input and a lone dash

Use `-` as a file operand to read stdin in argument order. Use `./-` to
read an actual file called `-`. This also applies after `--`. With `--args`,
a dash after the filter is a positional string.
In `rjaq -c -- -` the dash is the filter, so compilation fails with status 3.
Run these examples in an empty directory.

```sh
echo 23 > a.json
echo 42 > ./-
echo 7 | rjaq -c . - a.json
# 7
# 23
echo 7 | rjaq -c . /dev/stdin a.json
# 7
# 23
rjaq -c . ./-
# 42
rjaq -nc --args '$ARGS.positional' -- -
# ["-"]
```

The [option tests](../tests/flags.py) check the input order and the distinction
between `-` and `./-`, including in-place edits.

## Preflight and diagnostics from 0.17.0

Run the last command separately if your shell exits on failure.

```sh
query='group_by(.) | map(length)'
rjaq --check -cs --max-group-bytes 4096 "$query"
printf '1 2 1\n' | rjaq --json-errors -cs --max-group-bytes 4096 --group-stats "$query"
rjaq --json-errors --check -cs --max-group-bytes 4096 length
```

The first command returns 0 with empty stdout and stderr. The second
returns 0, prints `[2,1]` followed by LF and writes one `group-stats` event
to stderr. Expect `plan` equal to `aggregate`, `input_rows` equal to 3,
`group_count` equal to 2 and `output_rows` equal to 1. The last command
returns 2 with empty stdout and a single `diagnostic` on stderr. Its
`category` is `io` and its `code` is `unsupported_group_plan`.

On the 0.16.0 release the preflight flag is unavailable. Use the ordinary
execution path with a disposable input to test a script there. Accept
absent `code` and logical counters from older programs. Fall back to
the exit status and category for an unknown or missing code. Ignore extra
keys and keep missing counts distinct from zero. The [CLI tests](../tests/agent_cli.py)
also exercise an open input pipe.

## Choose an explicit failure status

On Linux, rjaq 0.17.0 keeps the low 8 bits of a signed 32-bit integer
passed to `halt_error`. Run these probes separately. The last one exits 7.

```sh
rjaq -nc '"bad" | halt_error(256)'
rjaq -nce '"bad" | halt_error(-256)'
rjaq --json-errors -nc '0, ("bad" | halt_error(7))'
```

All three write exactly `bad` to stderr without a newline, even with
`--json-errors`. The first two exit 0 with empty stdout. The last prints
`0` and LF before stopping. With `-i` or `-o`, a halt discards the staged
output for that file even when the status is 0.

Reserve `halt_error(0)` for deliberate success. If a script relies on the
exit status to detect failure, use a fixed, tested nonzero code such as
`7` and put the count in the message. Passing a counter as the code can
turn a multiple of 256 into status 0. Even with `-e`, status 0 alone
cannot confirm that an edit was committed. See `test_halt_error_exit_codes` in the
[flag tests](../tests/flags.py).

## Discover an option before running a script

Starting with 0.18.0, `--capabilities` returns a versioned inventory. Read
only the known `schema` and `options` fields and ignore extra fields. This
example prints `true` if the list includes `--ascii-output` and `false` if
it does not. Use `-s` to check that the reply contains exactly one inventory.
Compare the JSON spelling of `schema` with `1` so a decimal rounded to
the same value cannot pass. If discovery fails, the schema is unfamiliar
or any entry is not a long option name, the fallback checks escaping with
a synthetic value.

```sh
query='select(length == 1) | .[0]
  | select(type == "object" and (.schema | tojson == "1") and (.options | type == "array"))
  | .options
  | select(all(.[]; type == "string" and test("^--[a-z][a-z0-9]*(-[a-z0-9]+)*$")))
  | any(. == "--ascii-output")'
if info=$(rjaq --capabilities </dev/null 2>/dev/null) &&
   found=$(printf '%s\n' "$info" | rjaq -sc "$query" 2>/dev/null) &&
   [ -n "$found" ]; then
    printf '%s\n' "$found"
elif escaped=$(rjaq --ascii-output -nc '"雪"' </dev/null 2>/dev/null) &&
     [ "$escaped" = '"\u96ea"' ]; then
    printf '%s\n' true
else
    printf '%s\n' unknown
fi
```

The 0.16.0 and 0.17.0 releases lack discovery but the escape probe gives
`true`. The example prints `unknown` on 0.15.1. A failed command alone
cannot establish that an option is absent. Keep the [upgrade tests](../tests/upgrade.py)
for actual behavior.

For 0.17.0 to 0.18.0, use `--discovery after`. For 0.18.0 (`previous`) to
0.19.0 (`current`), both downloads list options. The new `--max-row-bytes`
entry counts as one `addition`. Run these commands with the verified binaries
from the repository root, using fresh directories. The second command
replays just the inventory check.

```sh
python3 tests/upgrade.py --before "$previous" --after "$current" --agent-cli both --discovery both --output forward
python3 tests/upgrade.py --before "$previous" --after "$current" --discovery both --case discovery --output replay
```

Pin `--discovery` independently of `--agent-cli`. Use `neither` for
two legacy builds, `after` for the first inventory, `both` for two inventories
and `before` to check for loss. A legacy build must give the known unknown-option
response. The first inventory counts as one `addition`. With two inventories,
extra names are additions and removals or renames fail. Omit the flag to keep
the original 22 cases. Share only `report.json`, which gives counts and digests.
Keep `discovery.json` local to inspect failures or changed names.
It can include unexpected file names, contents in `files_hex` and the
`stdin_unread` flag. Each side records up to 16 entries. Only complete
regular files of at most 4 KiB each and 16 KiB in total are retained.
A `null` value means content was skipped. `more_files` indicates further entries.
Use `--discovery both --current-inventory` only when both sides must match
the current source list exactly. A previous release can have fewer names.

## Limit the size of a CSV or TSV record

In 0.19.0 and later, `--max-row-bytes N` accepts a positive integer. The default is unlimited.
The budget starts again with each logical record. Quotes, separators, escapes, multibyte text,
a lone CR and newlines inside CSV quotes all count at their original byte lengths.
Only the final LF or CRLF is free. A trailing CR may require another byte or EOF to decide.

```sh
printf '7,abc\r\n' | rjaq --max-row-bytes 5 --from csv -c '.[0]'
printf '0,ok\n7,abcz' | rjaq --max-row-bytes 5 --from csv -c --json-errors '.[0]'
```

The first command prints `7`. The second prints only `0` and exits with status 5 as soon as
the next record exceeds the budget. The same rule applies to skipped columns, whole rows,
`-s` and records consumed by `input` or `inputs`. Catching the error lets the filter continue,
but it cannot read later records from that input. A failed in-place edit preserves the affected file.
The limit applies per record. A slurped array or total process memory may still be much larger.

With `--json-errors` expect category `input` and code `invalid_input`. The `file` identifies
the input, `line` is the physical starting line counted from 1 and `byte` counts from 0
within the logical record. Here `line` is 2 and `byte` is 5, the sixth byte of that record.
A transport failure still has category `io` and status 2.

Invalid limits or non-CSV/TSV input formats return status 2 before consuming input,
even if only a later filename selects an incompatible format. `--check` and `--explain`
validate the option without reading data. When set, the plan includes `max_row_bytes`.

## Distinguish a failed read from malformed data

Since 0.18.0, record read failures return 2. This includes CSV, TSV,
logfmt and reads through `input` or `inputs`. With `--json-errors`,
expect category `io`, the failing file and no `invalid_input` code. Earlier
results can already be on stdout. Malformed JSON still returns 5 with
category `input` and code `invalid_input`.

The 0.17.0 release can report 5 with category `input` or `evaluation` for
the same read failure. On Linux, run this separate check with 0.18.0 (`previous`)
and 0.19.0 (`current`). It reads one CSV row and then a directory.
Using the published 0.17.0 as either side should fail that side's check.
The default release cases stay unchanged.

```sh
python3 tests/upgrade.py --before "$previous" --after "$current" --case record-io --output record-io
```

## Check the writer before editing a file

An explicit writer can change what the next reader sees. For example, writing
`[1]` and `[2]` with `--to csv` produces two lines, `1` and `2`. A JSON reader
will interpret them as numbers. Select a matching extension and reader.
Work on disposable copies when testing in-place changes.

```sh
printf '[1]\n[2]\n' > n.json
rjaq -c -o rows.csv . n.json
rjaq -c . rows.csv
```

The following upgrade check compares file bytes, permissions, the complete
readback sequence and unchanged originals after a truncated second record.

```sh
python3 tests/upgrade.py --before "$previous" --after "$current" --agent-cli both --case file-edit --output file-edit
```

## Protect edits that select a path with `//`

On 0.17.0, `path(.[input] // .x)` can consume a read error while choosing
the left branch. A retry sees end of input. With `-n`, the command can
exit 0 and replace an existing `-i` or `-o` file with zero bytes.
Use disposable copies to check an older binary.

Since 0.18.0, rjaq propagates uncaught read errors from `input` and `inputs`
through `path`, `=` and `|=`. Malformed data returns 5 and a failed read
returns 2. The affected input or output file keeps its original bytes,
and a new destination stays absent. Earlier stdout can still be visible.
An explicit `try … catch` can handle the error. A false or null value
still selects the fallback.

## Inspect the published upgrade report offline

Start with `rjaq-linux-x86_64` and `verification.zip` from
[0.17.0](https://github.com/Constantine3/rjaq/releases/tag/v0.17.0) in the
current directory. The release's `SHA256SUMS` covers the executable.
This Python 3 example checks the archive against the separate SHA-256 in
the release notes, reads `upgrade.json` in memory and matches the executable
to the candidate recorded in the report. It runs neither binary.

```sh
python3 - <<'PY'
import hashlib, io, json, zipfile
from collections import Counter
from pathlib import Path

archive = Path("verification.zip").read_bytes()
digest = "42658b0451cc32e03cbc07c8f08d03789ee04de4c40075e38bc734507f4d892e"
if hashlib.sha256(archive).hexdigest() != digest:
    raise SystemExit("archive digest mismatch")
with zipfile.ZipFile(io.BytesIO(archive)) as evidence:
    report = json.loads(evidence.read("upgrade.json"))
if report.get("schema") != 2:
    raise SystemExit("unexpected upgrade schema")
binary = Path("rjaq-linux-x86_64").read_bytes()
if hashlib.sha256(binary).hexdigest() != report["after"]["sha256"]:
    raise SystemExit("candidate digest mismatch")

rows = report["cases"]
print(report["before"]["version"], "->", report["after"]["version"])
for outcome, count in sorted(Counter(row["outcome"] for row in rows).items()):
    print(outcome, count)
for row in rows:
    if row["outcome"] != "pass":
        print(row["id"], row["outcome"])
PY
```

```text
0.16.0 -> 0.17.0
addition 1
pass 21
explain addition
```

The one addition was `explain`. This schema 2 report has no `discovery`
row. A source comparison that requests option discovery can produce
schema 3 even with the same version string. On a mismatch or unfamiliar
schema, stop and check the release files and the matching report format
before relying on any results.

## Record an upgrade decision

- **Deliberate change.** Use the dotfile case above as a template. Record the
  last working and first changed versions, both sets of bytes and statuses,
  a linked regression test and the explicit output format that preserves the old result.
- **Deprecation.** For a proposed retirement, name the affected spelling,
  replacement, first warning version and checks for both forms. Mark an
  undecided removal date as unknown. This example announces no deprecation.
- **Regression.** In a [report](https://github.com/Constantine3/rjaq/issues/new/choose),
  give the last working and failing versions, install method, platform and
  binary hashes. Include a minimal synthetic command, input, expected and
  actual streams, status and file bytes. State whether the explicit format
  helps. Exclude real logs, local paths and credentials.
