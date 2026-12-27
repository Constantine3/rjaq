# Upgrading scripts that use rjaq

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq home">](../README.md)

English | [简体中文](scripting.zh-CN.md)

[Guide](guide.md) · [Compatibility](compatibility.md#scripting-options) · [Changelog](../CHANGELOG.md)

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
- **Files.** Both `-n` and `-s` work per file. For JSON, expect `[1,2]` and
  `[3]` on separate lines in argument order. With TOML, `-s` keeps the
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

## Discover an option before running a script

Development builds with `--capabilities` return a versioned inventory. Read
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

From the repository root, compare the verified 0.17.0 download (`stable`)
with a development build (`dev`) that prints the same version. Use fresh
directories. The second command replays just the inventory check.

```sh
python3 tests/upgrade.py --before "$stable" --after "$dev" --agent-cli both --discovery after --output forward
python3 tests/upgrade.py --before "$stable" --after "$dev" --discovery after --case discovery --output replay
```

Pin `--discovery` independently of `--agent-cli`. Use `neither` for
two legacy builds, `after` for the first inventory, `both` for two inventories
and `before` to check for loss. A legacy build must give the known unknown-option
response. The first inventory counts as one `addition`. With two inventories,
extra names are additions and removals or renames fail. Omit the flag to keep
the original 22 cases. Share only `report.json`, which gives counts and digests.
Keep `discovery.json` local to inspect failures or changed names.
Use `--discovery both --current-inventory` only when both sides must match
the current source list exactly. A previous release can have fewer names.

## Distinguish a failed read from malformed data

Development builds return 2 for a record read failure, including CSV, TSV,
logfmt, CBOR and reads through `input` or `inputs`. With `--json-errors`,
expect category `io`, the failing file and no `invalid_input` code. Earlier
results can already be on stdout. Malformed JSON and truncated CBOR still
return 5 with category `input` and code `invalid_input`.

The 0.17.0 release can report 5 with category `input` or `evaluation` for
the same read failure. On Linux, run this separate upgrade check with two
builds that should have the fix. It reads one CSV row and then a directory.
Using the published 0.17.0 as either side should fail that side's check.
The default release cases stay unchanged.

```sh
python3 tests/upgrade.py --before "$dev" --after "$candidate" --case record-io --output record-io
```

## Protect edits that select a path with `//`

On 0.17.0, `path(.[input] // .x)` can consume a read error while choosing
the left branch. A retry sees end of input. With `-n`, the command can
exit 0 and replace an existing `-i` or `-o` file with zero bytes.
Use disposable copies to check an older binary.

Development builds propagate uncaught reads from `input` and `inputs`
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
