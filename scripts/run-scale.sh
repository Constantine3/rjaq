#!/usr/bin/env bash
# Shared by the disposable core run and the local release benchmarks.
set -euo pipefail
program=$1
reports=$2
default_baseline=$3

# Pin the control independently of the candidate's version or formula.
baseline=${RJAQ_BASELINE:-$default_baseline}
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
