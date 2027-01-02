# Shared by test.sh and ci.sh after building and checking the candidate.
run_cli_suites() {
    local stage=$1 program=$2
    shift 2
    local -a jq_args=() filter_args=("$@")
    if [[ ${1:-} == --stable ]]; then
        jq_args=(--jq "$2")
        filter_args=(--jaq-release "$3")
        set -- --reference "$3"
    fi

    python3 tests/cli.py "$program" "$@"
    python3 tests/flags.py "$program"
    python3 tests/agent_cli.py "$program" "$@" "${jq_args[@]}"
    python3 tests/streaming.py "$program" "${jq_args[@]}"
    python3 tests/jq_compatibility.py "$program" "${jq_args[@]}"
    python3 tests/spill.py "$program"
    python3 tests/repl.py "$program"
    python3 tests/codecs.py "$program" "$@"
    python3 tests/roundtrip.py "$program"
    python3 tests/integers.py "$program" "$@"
    python3 tests/builtins.py "$program" "${filter_args[@]}"
    python3 tests/semantics.py "$program" "$@"
    python3 tests/unicode.py "$program" "$@"
    if (( $# )); then
        # Full verification already compared these filters against the pinned source.
        if [[ $stage != after-upstream ]]; then
            python3 tests/filters.py "$program" "${filter_args[@]}"
        fi
        python3 tests/builtin_differential.py "$program" "$@"
    fi
}
