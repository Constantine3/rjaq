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
./scripts/setup.sh
cmp "$program" "$program.verdict"
if [[ $1 == core || $1 == verify ]]; then
    bazel test //:rjaq_test --test_output=errors --nocache_test_results
    cmp bazel-bin/rjaq_test_harness.verdict bazel-bin/rjaq_test_harness
fi
if [[ $1 == core ]]; then
    ./scripts/test.sh --no-build
    python3 tests/differential.py "$program" --output out/core/differential
    python3 tests/planner.py "$program" --output out/core/planner

    if [[ ${RJAQ_CI_FORWARD:-0} == 1 ]]; then
        echo "::group::Check the forward upgrade from the pinned rjaq release"
        python3 scripts/ci_forward.py
        echo "::endgroup::"
    fi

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
        echo "::group::Check the pinned upstream inventory and replay the manual"
        python3 scripts/ci-upstream.py
        echo "::endgroup::"
    fi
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
    ./scripts/test.sh --reference "$reference"
    echo 'CLI tests passed' | tee -a "$reports/build.txt"
    exit 0
fi

# Pin the control independently of the candidate's version or formula.
baseline=${RJAQ_BASELINE:-out/rjaq-0.10.0}
if [[ ! -f $baseline && -z ${RJAQ_BASELINE:-} ]]; then
    curl --fail --location --retry 3 -o "$baseline" \
        https://github.com/Constantine3/rjaq/releases/download/v0.10.0/rjaq-linux-x86_64
fi
echo "1028b81393102d1bf1f898051d6f87b562ed7cc03b77ec49756700eb61f3ad64  $baseline" | sha256sum --check
if [[ -z ${RJAQ_BASELINE:-} ]]; then chmod +x "$baseline"; fi
"$baseline" --version | tee -a "$reports/build.txt"
sha256sum < "$baseline" | sed 's/  -$/  rjaq-0.10.0/' | tee -a "$reports/build.txt"
python3 tests/stream_scale.py "$program" | tee "$reports/stream.txt"
python3 tests/group_response.py "$program" | tee "$reports/response.txt"
python3 tests/group_scale.py "$program" --groups 200000 1000000 --max-group-bytes 4194304 \
    --group-stats > "$reports/groups.jsonl"
common=(--rjaq "$program" --before "$baseline" --jq '' --jaq '')
python3 scripts/bench-ai.py "${common[@]}" --budget-suite --budget-stats --repeat 5 > "$reports/budgets.jsonl"
python3 scripts/bench-ai.py "${common[@]}" --summary-scale --repeat 3 > "$reports/summaries.jsonl"
python3 scripts/bench-ai.py "${common[@]}" --trace-scale --repeat 3 > "$reports/traces.jsonl"
