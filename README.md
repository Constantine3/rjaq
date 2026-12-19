# rjaq

An experimental JSON filter interpreter written in [Rattle](https://github.com/anthropics/rattle).
It implements a small subset of [jaq](https://github.com/01mf02/jaq) and uses jaq 3.2.0 as its compatibility reference.

The interpreter uses Rattle’s Rust dialect. The native Rattle build checks
the contracts on [`offset`](src/index.rt). It terminates, returns the expected
in-bounds position for forward and backward indices, and returns `None` for
out-of-range positions. Full interpreter correctness remains a research goal.

## Build

Use x86-64 Linux with AVX2. Install Git, GCC, [rustup](https://rustup.rs/)
and [Bazelisk](https://github.com/bazelbuild/bazelisk) as `bazel`. The
[upstream bootstrap](https://github.com/anthropics/rattle/blob/main/rattle/README.md)
requires network access and 32 GiB RAM. Allow several hours and about 25 GiB
of free space for the compiler, intermediates and Bazel cache on a fresh
machine. Rattle is a research preview and is unsuitable for production deployment.

```sh
./scripts/setup.sh
bazel-bin/rjaq --help
```

The script checks out [the pinned upstream commit](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) in the ignored `.rattle`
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

With `-e`, the exit status is 1 if the last output is false or null, 4 if
there are no outputs and 0 otherwise. Usage and file-open errors return 2,
filter syntax errors return 3 and input or evaluation errors return 5.

Input integers and integer arithmetic must fit signed 64 bits. Decimal and
exponent literals use finite binary64 numbers. Overflow, non-finite results
and division by zero report errors. Inputs and filters have a nesting limit
of 128. Object construction in filters, slices, named functions, assignments,
modules and non-JSON formats are outside this first version.

## Test

Python 3 runs both suites without additional packages. The CLI suite exercises
75 cases, including 47 that can also run against jaq with `--reference`.
The round-trip suite sends 12,001 values through the identity filter and
checks types, numeric precision, escapes and object key order.

```sh
python3 tests/cli.py ./bazel-bin/rjaq
python3 tests/cli.py ./bazel-bin/rjaq --reference /path/to/jaq
python3 tests/roundtrip.py ./bazel-bin/rjaq
```
