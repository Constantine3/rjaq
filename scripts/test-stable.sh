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

# Neither binary may run, even for --version, until both hashes match.
manifest=$PWD/scripts/stable.sha256
(cd "$controls" && sha256sum --strict --check "$manifest")
chmod +x "$controls/jq" "$controls/jaq"
./scripts/test.sh --no-build --stable "$controls/jq" "$controls/jaq"
