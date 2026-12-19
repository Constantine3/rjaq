# rjaq

An experimental JSON filter interpreter written in [Rattle](https://github.com/anthropics/rattle).
It implements a small subset of [jaq](https://github.com/01mf02/jaq) and uses jaq 3.2.0 as its compatibility reference.
> Prototype status: CLI behavior has been exercised with a Rust compatibility build.
> Native Rattle compilation and proof checking are still pending.


The interpreter uses Rattle’s Rust dialect. The array index normalizer in
[`src/index.rt`](src/index.rt) uses native Rattle contracts for termination,
bounds and the meaning of forward and backward indices. These contracts cover
one function. Full interpreter correctness remains a research goal.

## Build

Use x86-64 Linux with AVX2. Install Git, GCC, [rustup](https://rustup.rs/)
and [Bazelisk](https://github.com/bazelbuild/bazelisk) as `bazel`. The
[upstream bootstrap](https://github.com/anthropics/rattle/blob/main/rattle/README.md)
requires network access, about 10 GB of disk and 32 GiB RAM. Allow several
hours for the first build. Rattle is a research preview and is unsuitable for
production deployment.

```sh
./scripts/setup.sh
bazel-bin/rjaq --help
```

The script checks out a pinned upstream commit in the ignored `.rattle`
directory and builds the compiler from source. To reuse a matching checkout,
set `RATTLE_HOME` to the top-level directory containing `antt/`, `rattle/`
and `x86-model/` before the first setup. For later edits run
`bazel build //:rjaq`. This target uses the default Rattle proof checks.

## Examples

```sh
printf '%s\n' '[{"name":"Alice"},{"name":"Bob"}]' | bazel-bin/rjaq -r '.[].name'
# Alice
# Bob

echo '{"prices":[2,3,5]}' | bazel-bin/rjaq '[.prices[] | . * 2]'
# [4,6,10]

bazel-bin/rjaq -n '[(1,2) * (3,4)]'
# [3,4,6,8]
```

## Supported subset

- Read whitespace-separated JSON values from stdin or files, including multi-line values. Emit compact JSON, one value per line.
- Use `.`, `.key`, `.["key"]`, `.[-1]`, `.[]`, dynamic indices, pipes, commas, parentheses, `empty`, scalar literals and array construction.
- Use arithmetic, comparisons and `+` for string and array concatenation or shallow object merging.
- Append `?` to skip a failing path step. For input `[[1],2,[3]]`, `.[][]?` emits 1 and 3. In `(.[][])?`, the first error ends the whole group after 1.
- Use `-n` for null input, `-r` for raw string output, `-c` for compact output and `-e` for a result-based exit status. Pass `--` before a filter that resembles an option.

Input integers and integer arithmetic must fit signed 64 bits. Decimal and
exponent literals use finite binary64 numbers. Overflow, non-finite results
and division by zero report errors. Inputs and filters have a nesting limit
of 128. Object construction in filters, slices, named functions, assignments,
modules and non-JSON formats are outside this first version.

## Test

Python 3 runs the CLI suite without additional packages. The optional
reference also runs the shared cases against jaq. Cases specific to rjaq
include strict JSON parsing and numeric limits.

```sh
python3 tests/cli.py ./bazel-bin/rjaq
python3 tests/cli.py ./bazel-bin/rjaq --reference /path/to/jaq
```
