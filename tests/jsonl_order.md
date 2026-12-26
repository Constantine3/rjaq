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
argument is passed directly without a shell. This test adds no worker flag.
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
