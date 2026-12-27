#!/usr/bin/env bash
# Build and prove the program and test crate before exercising the public CLI.
set -euo pipefail
cd "$(dirname "$0")/.."

# The core job already compared the CLI and test harness with their verdicts.
build=true
if [[ ${1:-} == --no-build ]]; then
    build=false
    shift
    if (( $# )) && [[ $1 != --stable ]]; then
        echo "Usage: $0 --no-build [--stable /path/to/jq /path/to/jaq]" >&2
        exit 2
    fi
fi

# The jaq release and the pinned development build have the same version string but
# different filters. Select the inventory explicitly and show both controls.
jq_args=()
filter_args=("$@")
if [[ $# == 1 && $1 == --check-native ]]; then
    # Replay the just-completed native run without rebuilding or rerunning it.
    exec python3 tests/native.py bazel-bin/rjaq.tests.test-list bazel-testlogs/rjaq_test/test.log
fi
if [[ ${1:-} == --stable ]]; then
    if (( $# != 3 )); then
        echo "Usage: $0 --stable /path/to/jq /path/to/jaq" >&2
        exit 2
    fi
    jq_program=$(command -v -- "$2") || { echo "Cannot find jq: $2" >&2; exit 2; }
    jaq_program=$(command -v -- "$3") || { echo "Cannot find jaq: $3" >&2; exit 2; }
    "$jq_program" --version
    "$jaq_program" --version
    jq_args=(--jq "$jq_program")
    filter_args=(--jaq-release "$jaq_program")
    set -- --reference "$jaq_program"
fi

if [[ $build == true ]]; then
    python3 scripts/check-dialect.py
    bazel build //:rjaq
    bazel test //:rjaq_test --test_output=errors
fi
program=./bazel-bin/rjaq
python3 tests/cli.py "$program" "$@"
python3 tests/flags.py "$program"
python3 tests/agent_cli.py "$program" "$@" "${jq_args[@]}"
python3 tests/streaming.py "$program" "${jq_args[@]}"
python3 tests/spill.py "$program"
python3 tests/repl.py "$program"
python3 tests/codecs.py "$program" "$@"
python3 tests/roundtrip.py "$program"
python3 tests/integers.py "$program" "$@"
python3 tests/builtins.py "$program" "${filter_args[@]}"
python3 tests/semantics.py "$program" "$@"
python3 tests/unicode.py "$program" "$@"
if (( $# )); then
    python3 tests/filters.py "$program" "${filter_args[@]}"
    python3 tests/builtin_differential.py "$program" "$@"
fi
