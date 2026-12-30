# Record a source-built comparison tool

English | [简体中文](peer-builds.zh-CN.md)

Save a separate `build.json` alongside each new set of observations. The [helper](../scripts/peer_build.py)
reads local files only. It never runs a build command or the recorded program. Keep the original
evidence and its replay driver's executable checks intact.

## Try all three outcomes

Run this example from the repository root. It uses a disposable directory and a fake
executable. The second check changes one byte without changing the length. The third
changes the lockfile. Run `python3 tests/peer_build_checks.py` for the offline tests.

```sh
(
  set -eu
  d=$(mktemp -d)
  trap 'rm -rf -- "$d"' EXIT
  printf 'source' > "$d/main"
  printf 'locked' > "$d/deps.lock"
  printf 'data' > "$d/table"
  printf 'ABC' > "$d/peer"
  chmod 755 "$d/peer"
  printf 'archive' > "$d/unused"
  cat > "$d/inputs.json" <<'JSON'
{
  "revision": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "target": "x86_64-linux",
  "toolchain": "builder-1.2",
  "arguments": ["build", "--locked", "--target", "x86_64-linux"],
  "path_mapping": "source-to-dot",
  "sources": ["main"],
  "lockfile": "deps.lock",
  "executable": "peer",
  "runtime": ["table"]
}
JSON
  python3 scripts/peer_build.py record "$d/inputs.json" --unused-archive "$d/unused" > "$d/build.json"
  expect_peer_status() {
    code=0
    python3 scripts/peer_build.py verify "$d/inputs.json" "$d/build.json" || code=$?
    test "$code" -eq "$1"
  }
  expect_peer_status 0
  printf 'ABD' > "$d/peer"
  expect_peer_status 1
  printf 'changed' > "$d/deps.lock"
  expect_peer_status 2
)
```

## Prepare the inputs

Use a reviewed `inputs.json` for the actual build. Supply the full lowercase Git `revision`,
`target`, versioned `toolchain`, ordered `arguments` and public `path_mapping` policy
(for example, `source-to-dot` maps the source root to `.`). List all `sources`, the
`lockfile`, the `executable` and every required `runtime` file. Use `[]` for no runtime files.
The helper checks the declared files. It cannot infer omitted inputs or establish the revision
from a binary. An all-zero revision is invalid.

Use only public identifiers and argument tokens. When the build tool supports it, pass
`--target` and its value as separate arguments in the build and list them in that order.
The helper rejects `--target=...` and arguments containing path separators. Describe local
path mapping with a public label. Never include private paths, credentials or environment values.

File names in the list are case-sensitive and relative to `inputs.json`. Each component and public build
token uses ASCII letters, digits or `_.+-`. Use `/` between components. List each regular file
once. Symbolic links, empty components, `.` and `..` are rejected. Source and runtime lists are sorted
by relative name. The record compares raw bytes by SHA-256 and POSIX permission and special
bits in octal. The program must be nonempty with an execute bit. Timestamps and ownership
are ignored. Pass the optional `--unused-archive` path on the command line. Only its digest
is recorded, separately. The archive must be a separate file. The helper rejects a build
input or a hard link to one as the unused archive. The archive bytes cannot stand in for
the executable. A recorded digest of an empty program is invalid even for a rebuild.

## Interpret verification

Use `verify` with the current local input list and the trusted record from the original run.

| Exit | Result | Meaning |
| --- | --- | --- |
| 0 | `exact` | All recorded prerequisites match. This cannot establish that a test ran or passed. |
| 1 | `rebuild` | The source inputs match. Only the executable bytes differ. Keep new observations separate. |
| 2 | `invalid` | Missing or contradictory evidence, including any source, lockfile, runtime, mode or build metadata mismatch. |
