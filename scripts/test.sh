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
if [[ ${1:-} == --stable ]]; then
    if (( $# != 3 )); then
        echo "Usage: $0 --stable /path/to/jq /path/to/jaq" >&2
        exit 2
    fi
    jq_program=$(command -v -- "$2") || { echo "Cannot find jq: $2" >&2; exit 2; }
    jaq_program=$(command -v -- "$3") || { echo "Cannot find jaq: $3" >&2; exit 2; }
    "$jq_program" --version
    "$jaq_program" --version
    set -- --stable "$jq_program" "$jaq_program"
fi

if [[ $build == true ]]; then
    python3 scripts/check-dialect.py
    bazel build //:rjaq
    bazel test //:rjaq_test --test_output=errors
fi
source scripts/cli-suites.sh
run_cli_suites standalone ./bazel-bin/rjaq "$@"
