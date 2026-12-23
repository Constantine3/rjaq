#!/usr/bin/env bash
# Build and prove the program and test crate before exercising the public CLI.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/check-dialect.py
bazel build //:rjaq
bazel test //:rjaq_test --test_output=errors
program=./bazel-bin/rjaq
python3 tests/cli.py "$program" "$@"
python3 tests/flags.py "$program"
python3 tests/agent_cli.py "$program" "$@"
python3 tests/streaming.py "$program"
python3 tests/spill.py "$program"
python3 tests/repl.py "$program"
python3 tests/codecs.py "$program" "$@"
python3 tests/roundtrip.py "$program"
python3 tests/integers.py "$program" "$@"
python3 tests/builtins.py "$program" "$@"
python3 tests/semantics.py "$program" "$@"
python3 tests/unicode.py "$program" "$@"
if (( $# )); then
    python3 tests/filters.py "$program" "$@"
    python3 tests/builtin_differential.py "$program" "$@"
fi
