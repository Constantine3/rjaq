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
compiler=.rattle/rattle/build/rattle
if [[ ${RJAQ_PREBUILT:-0} == 1 ]]; then
    # Pin both the transport archive and the executable we bootstrapped locally.
    # Never extract an archive into a checkout or replace a different compiler.
    digest=f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0
    if [[ ! -e $compiler && ! -L $compiler ]]; then
        archive_digest=05c736b843a8db2713e532f3c047bb35ba4d3f7d05e24341dc5c36dc4b74af8d
        tag=rattle-${revision:0:9}
        name=$tag-x86_64-linux
        tmp=$(mktemp -d)
        trap 'rm -rf -- "$tmp"' EXIT
        curl --proto '=https' -fsSL --retry 3 -o "$tmp/compiler.tar.zst" \
            "https://github.com/CS21B043/rattle-bench/releases/download/$tag/$name.tar.zst"
        echo "$archive_digest  $tmp/compiler.tar.zst" | sha256sum --check
        tar --zstd -xOf "$tmp/compiler.tar.zst" "$name/rattle" > "$tmp/rattle"
        echo "$digest  $tmp/rattle" | sha256sum --check
        install -Dm755 "$tmp/rattle" "$compiler"
    fi
    echo "$digest  $compiler" | sha256sum --check
elif [[ ! -x $compiler ]]; then
    for tool in gcc rustup; do
        command -v "$tool" >/dev/null || { echo "Missing $tool. See docs/guide.md." >&2; exit 1; }
    done
    (cd .rattle/antt && rustup toolchain install --no-self-update && rustup target add x86_64-unknown-linux-musl)
    (cd .rattle/rattle && ./bootstrap.sh)
fi
bazel build //:rjaq
