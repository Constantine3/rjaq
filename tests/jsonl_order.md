# Ordered JSONL output and the first error

Run from the repository root on Linux with local executables. The first
argument is the serial reference. The baseline check requires the published
0.17.0 Linux x86-64 asset and verifies its SHA-256 before execution.

```sh
python3 tests/jsonl_order.py ./bazel-bin/rjaq
python3 tests/jsonl_order.py ./bazel-bin/rjaq --baseline "$public" --candidate "$candidate"
```

Repeat `--candidate-arg` to pass extra flags without a shell.
The wide first row and separated failures span multiple 64 KiB test blocks.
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
plain mode and uses `<stdin>` in structured mode.

[Evidence](jsonl_order.json) records the inputs' digests, builds, release
URLs and exact observations. Each `case/source/mode` row follows `columns`.
Each number indexes a zero-based `[returncode, stdout, stderr]` result.
A negative return code denotes a signal. A null cell is outside the historical
comparison. Replay is limited to jq, jaq, gojq, qj and sjq with their pinned binaries.

```sh
python3 tests/jsonl_order_peers.py jq "$jq"
python3 tests/jsonl_order_peers.py qj "$qj"
```

The optional replay is separate from the serial assertions. The retained
jq-style tools received the same arguments, including tests of unsupported
options. The published qj needs a newer glibc here, so the recorded run uses
its tagged source build. Check release metadata and each tool's help when
refreshing the set.

- jq, jaq, gojq and qj kept the two good rows in `bad-tail` on files and
  pipes. Only jaq among these four stopped before the later `11` in
  `evaluation-first`. All four and sjq rejected `--json-errors`.
- sjq also printed the selected string from the malformed row.
