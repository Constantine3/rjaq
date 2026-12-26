#!/usr/bin/env bash
# Compare the existing proof-checked Linux CLI with both published controls.
set -euo pipefail
cd "$(dirname "$0")/.."

candidate=./bazel-bin/rjaq
cmp "$candidate" "$candidate.verdict"
sha256sum "$candidate"

controls=$(mktemp -d)
trap 'rm -rf -- "$controls"' EXIT
curl --proto '=https' -fsSL --retry 3 -o "$controls/jq" \
    https://github.com/jqlang/jq/releases/download/jq-1.8.2/jq-linux-amd64
curl --proto '=https' -fsSL --retry 3 -o "$controls/jaq" \
    https://github.com/01mf02/jaq/releases/download/v3.2.0/jaq-x86_64-unknown-linux-gnu

# Hash exactly the two files that will run. Checking only the listed entries
# would accept a manifest that omitted one control or named the other twice.
LC_ALL=C sort scripts/stable.sha256 > "$controls/expected"
(
    cd "$controls"
    sha256sum jq jaq | LC_ALL=C sort > actual
    if ! diff -u expected actual; then
        echo "Expected exactly one matching SHA-256 for each of jq and jaq" >&2
        exit 1
    fi
)
chmod +x "$controls/jq" "$controls/jaq"
./scripts/test.sh --no-build --stable "$controls/jq" "$controls/jaq"
