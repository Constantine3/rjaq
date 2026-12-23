#!/usr/bin/env bash
# Local entry points shared with GitHub Actions.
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
    verify|bench) ;;
    *) echo "Usage: $0 check|verify|bench" >&2; exit 2 ;;
esac

mkdir -p "$reports"
if [[ $1 == verify ]]; then : > "$reports/verified.sha256"; fi
./scripts/setup.sh
cmp "$program" "$program.verdict"
{
    printf 'rjaq revision '
    git rev-parse HEAD
    printf 'Rattle revision '
    git -C .rattle rev-parse HEAD
    "$program" --version
    sha256sum "$program"
} | tee "$reports/build.txt"

if [[ $1 == verify ]]; then
    export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$PWD/out/upstream/target}"
    source_args=()
    if [[ -n ${JAQ_SOURCE:-} ]]; then source_args=(--source "$JAQ_SOURCE"); fi
    # The upstream driver builds its reference from the pinned git archive.
    # A prebuilt copy of that revision may be supplied by the runner.
    reference_args=()
    if [[ -n ${JAQ_REFERENCE:-} ]]; then reference_args=(--reference "$JAQ_REFERENCE"); fi
    bazel test //:rjaq_test --test_output=errors
    cmp bazel-bin/rjaq_test_harness.verdict bazel-bin/rjaq_test_harness
    python3 tests/differential.py "$program" --output "$reports/differential"
    ./scripts/test-upstream.sh "$program" --manual --shell --units --report "$reports/upstream.jsonl" \
        "${source_args[@]}" "${reference_args[@]}"
    reference=${JAQ_REFERENCE:-$CARGO_TARGET_DIR/debug/jaq}
    "$reference" --version | tee -a "$reports/build.txt"
    sha256sum "$reference" | tee -a "$reports/build.txt"
    ./scripts/test.sh --reference "$reference"
    # A partial or failed run must never qualify as a release verification.
    sha256sum "$reports/build.txt" "$reports/upstream.jsonl" | cut -d' ' -f1 > "$reports/verified.sha256"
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
sha256sum "$baseline" | tee -a "$reports/build.txt"
python3 tests/stream_scale.py "$program" | tee "$reports/stream.txt"
python3 tests/group_response.py "$program" | tee "$reports/response.txt"
python3 tests/group_scale.py "$program" --groups 200000 1000000 --max-group-bytes 4194304 \
    --group-stats > "$reports/groups.jsonl"
common=(--rjaq "$program" --before "$baseline" --jq '' --jaq '')
python3 scripts/bench-ai.py "${common[@]}" --budget-suite --budget-stats --repeat 5 > "$reports/budgets.jsonl"
python3 scripts/bench-ai.py "${common[@]}" --summary-scale --repeat 3 > "$reports/summaries.jsonl"
python3 scripts/bench-ai.py "${common[@]}" --trace-scale --repeat 3 > "$reports/traces.jsonl"
