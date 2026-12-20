#!/usr/bin/env bash
# Build the official toolchain once, or reuse an existing checkout.
set -euo pipefail
cd "$(dirname "$0")/.."
revision=3237c1496bb7566637d2bacf51c67d8c984d4e56
export PATH="$HOME/.cargo/bin:$HOME/.local/bin:$PATH"

if [[ "$(uname -sm)" != 'Linux x86_64' ]] || ! grep -qw avx2 /proc/cpuinfo; then
    echo "Rattle requires an x86-64 Linux machine with AVX2." >&2
    exit 1
fi
for tool in git bazel; do
    command -v "$tool" >/dev/null || { echo "Missing $tool. See docs/guide.md." >&2; exit 1; }
done

if [[ ! -e .rattle && ! -L .rattle ]]; then
    if [[ -n "${RATTLE_HOME:-}" ]]; then
        ln -s "$(realpath -e "$RATTLE_HOME")" .rattle
    else
        git init -q .rattle
        git -C .rattle fetch --depth=1 https://github.com/anthropics/rattle.git "$revision"
        git -C .rattle checkout -q --detach FETCH_HEAD
    fi
fi
if [[ "$(git -C .rattle rev-parse HEAD)" != "$revision" ]]; then
    echo "Expected .rattle to be the anthropics/rattle checkout at $revision." >&2
    exit 1
fi
if [[ ! -x .rattle/rattle/build/rattle ]]; then
    for tool in gcc rustup; do
        command -v "$tool" >/dev/null || { echo "Missing $tool. See docs/guide.md." >&2; exit 1; }
    done
    (cd .rattle/antt && rustup toolchain install --no-self-update && rustup target add x86_64-unknown-linux-musl)
    (cd .rattle/rattle && ./bootstrap.sh)
fi
bazel build //:rjaq
