#!/usr/bin/env bash
# GitHub Actions runs check and core. Releases run verify and bench separately.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.cargo/bin:$HOME/.local/bin:$PATH"
export LC_ALL=C.UTF-8 TZ=UTC
export RUSTUP_TOOLCHAIN="${RUSTUP_TOOLCHAIN:-nightly-2026-08-15}"
reports=${CI_REPORTS:-out/ci}
program=./bazel-bin/rjaq
set -x

case ${1:-} in
    check)
        python3 scripts/check-dialect.py
        python3 scripts/check-readmes.py
        python3 scripts/doc_lengths.py
        python3 scripts/contract_coverage.py --check
        python3 scripts/semantic_coverage.py --check
        python3 scripts/paper.py --check
        exit 0
        ;;
    core|verify|bench) ;;
    *) echo "Usage: $0 check|core|verify|bench" >&2; exit 2 ;;
esac

if [[ $1 != core ]]; then
    # Only a complete local run can certify both sets of release reports.
    mkdir -p "$reports"
    : > "$reports/verified.sha256"
    if [[ $1 == bench ]]; then
        reports="$reports/performance"
        mkdir -p "$reports"
    fi
fi

# Keep timing in this shell. A stage ends at the next boundary or on exit.
# All proof comparisons and test commands still run under errexit.
core_clock() {
    if [[ -n ${EPOCHREALTIME:-} ]]; then
        core_now=${EPOCHREALTIME/./}
    else
        core_now=$((SECONDS * 1000000))
    fi
}

core_record() {
    local status=$1 elapsed row
    core_clock
    elapsed=$(( (core_now - core_start) / 1000 ))
    if (( elapsed < 0 )); then elapsed=0; fi
    printf -v row '| %s | %s | %d.%03d s |' "$core_name" "$status" \
        "$((elapsed / 1000))" "$((elapsed % 1000))"
    core_rows+=("$row")
    printf 'core %s\n' "$row" >&2 || :
}

core_stage() {
    set +x
    if [[ -n $core_name ]]; then core_record passed; fi
    core_name=$1
    core_clock
    core_start=$core_now
    set -x
}

core_finish() {
    set +x
    local result=$1
    # A broken summary destination must never change a test result.
    set +e
    if (( result )); then
        core_record "failed ($result)"
        if [[ $core_name == 'Scale and memory' ]]; then
            echo 'Replay locally with RJAQ_CI_SCALE=1 ./scripts/ci.sh core' >&2
        fi
    else
        if [[ ${core_complete:-} == 1 ]]; then
            core_record passed
        else
            core_record interrupted
        fi
    fi
    if [[ -n ${GITHUB_STEP_SUMMARY:-} && ( ! -e $GITHUB_STEP_SUMMARY || -f $GITHUB_STEP_SUMMARY ) ]]; then
        printf '%s\n' '### Core checks' '' '| Stage | Result | Elapsed |' \
            '|---|---|---:|' "${core_rows[@]}" '' >> "$GITHUB_STEP_SUMMARY" ||
            printf 'Could not append the core timing summary\n' >&2
        if [[ $result == 0 && ${core_complete:-} == 1 ]]; then
            printf '\n%s\n' "$semantic_report" >> "$GITHUB_STEP_SUMMARY" ||
                printf 'Could not append the semantic summary\n' >&2
        fi
    fi
    exit "$result"
}

if [[ $1 == core ]]; then
    core_complete=0
    core_name=
    core_rows=()
    core_stage 'Setup and proof-checked build'
    trap 'core_finish "$?"' EXIT
fi
./scripts/setup.sh
cmp "$program" "$program.verdict"
if [[ $1 == core && ${RJAQ_CI_SCALE:-0} == 1 ]]; then
    # Pin before running any test suite. The scale stage must still see this build.
    scale_sha=$(sha256sum < "$program.verdict")
fi
if [[ $1 == core || $1 == verify ]]; then
    if [[ $1 == core ]]; then core_stage 'Native tests and harness verification'; fi
    bazel test //:rjaq_test --test_output=errors --nocache_test_results
    cmp bazel-bin/rjaq_test_harness.verdict bazel-bin/rjaq_test_harness
    ./scripts/test.sh --check-native
fi
if [[ $1 == core ]]; then
    core_stage 'Standalone CLI tests'
    ./scripts/test.sh --no-build
    if [[ ${RJAQ_CI_SCALE:-0} == 1 ]]; then
        core_stage 'Scale and memory'
        echo "::group::Check scale and memory on the verified CLI"
        python3 scripts/ci_scale.py "${scale_sha%% *}"
        echo "::endgroup::"
    fi
    core_stage 'Differential tests'
    python3 tests/differential.py "$program" --output out/core/differential
    core_stage 'Planner tests'
    python3 tests/planner.py "$program" --output out/core/planner

    if [[ ${RJAQ_CI_FORWARD:-0} == 1 ]]; then
        core_stage 'Forward upgrade'
        echo "::group::Check the forward upgrade from the pinned rjaq release"
        python3 scripts/ci_forward.py
        echo "::endgroup::"
    fi

    core_stage 'Same-build upgrade'
    # Each replay requires a new report directory, including on a local rerun.
    mkdir -p out/core
    upgrade_dir=$(mktemp -d out/core/upgrade.XXXXXXXX)
    profiles=(--agent-cli both --discovery both --current-inventory)
    if ! python3 tests/upgrade.py --before "$program" --after "$program" "${profiles[@]}" --output "$upgrade_dir/report"; then
        echo "See $upgrade_dir/report. Replay locally with a fresh output directory:" >&2
        echo "python3 tests/upgrade.py --before $program --after $program ${profiles[*]} --case CASE --output NEW_DIR" >&2
        exit 1
    fi
    # The hosted job installs the pinned upstream tools. Local core stays offline.
    if [[ ${RJAQ_CI_UPSTREAM:-0} == 1 ]]; then
        core_stage 'Pinned upstream verification'
        echo "::group::Check the pinned upstream inventory and replay the manual"
        python3 scripts/ci-upstream.py
        echo "::endgroup::"
    fi
    # Only successful builds and test runs can report proof-backed rules.
    core_stage 'Semantic rules and CLI replay'
    semantic_report=$(python3 scripts/semantic_coverage.py --core "$program")
    printf '%s\n' "$semantic_report"
    if [[ ${RJAQ_CI_UPSTREAM:-0} == 1 ]]; then
        core_stage 'Reproducible paper PDFs'
        python3 scripts/paper_pdf.py
    fi
    core_complete=1
    exit 0
fi
{
    printf 'rjaq revision '
    git rev-parse HEAD
    printf 'Rattle revision '
    git -C .rattle rev-parse HEAD
    "$program" --version
    sha256sum "$program"
    sha256sum .rattle/rattle/build/rattle
} | tee "$reports/build.txt"

if [[ $1 == verify ]]; then
    export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$PWD/out/upstream/target}"
    source_args=()
    if [[ -n ${JAQ_SOURCE:-} ]]; then source_args=(--source "$JAQ_SOURCE"); fi
    # The upstream driver builds its reference from the pinned git archive.
    # A prebuilt copy of that revision may be supplied locally.
    reference_args=()
    if [[ -n ${JAQ_REFERENCE:-} ]]; then reference_args=(--reference "$JAQ_REFERENCE"); fi
    cat bazel-testlogs/rjaq_test/test.log > "$reports/native.txt"
    python3 tests/differential.py "$program" --output "$reports/differential" | tee "$reports/differential.txt"
    ./scripts/test-upstream.sh "$program" --manual --shell --units --report "$reports/upstream.jsonl" \
        "${source_args[@]}" "${reference_args[@]}"
    reference=${JAQ_REFERENCE:-$CARGO_TARGET_DIR/debug/jaq}
    "$reference" --version | tee -a "$reports/build.txt"
    sha256sum < "$reference" | sed 's/  -$/  jaq/' | tee -a "$reports/build.txt"
    # Run the remaining suites on the same verdict-checked executable.
    python3 scripts/check-dialect.py
    python3 scripts/contract_coverage.py --check
    source scripts/cli-suites.sh
    run_cli_suites after-upstream "$program" --reference "$reference"
    python3 scripts/semantic_coverage.py --core "$program"
    echo 'CLI tests passed' | tee -a "$reports/build.txt"
    exit 0
fi

bash scripts/run-scale.sh "$program" "$reports" out/rjaq-0.10.0
