# Reproduce the archived comparison

[Benchmark history](../ai-benchmarks.md)

## Reproduce the comparison

Use the Linux x86-64 downloads from [rjaq 0.14.0](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0),
[jq 1.8.2](https://github.com/jqlang/jq/releases/tag/jq-1.8.2) and
[jaq 3.2.0](https://github.com/01mf02/jaq/releases/tag/v3.2.0).
Use `jq-linux-amd64` and `jaq-x86_64-unknown-linux-gnu`. Name the three executables `rjaq`, `jq` and `jaq` on `PATH`.
Run the [benchmark](../../scripts/bench-ai.py) with Python 3 and GNU time at `/usr/bin/time`.
It writes about 303 MiB of synthetic data to `TMPDIR` and removes it afterward.

```sh
python3 scripts/bench-ai.py --repeat 9 > results.jsonl
```

For a before-and-after run, also download [rjaq 0.13.0](https://github.com/Constantine3/rjaq/releases/tag/v0.13.0)
and supply it with `--before`. We ran the standard suite on CPU 26 of an
AMD EPYC 9K65. Other suites ran concurrently on separate logical CPUs
on the same host. Load and process startup can affect short timings.
Choose logical CPUs available on your machine.

```sh
taskset -c 26 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.14.0 \
  --before /path/to/rjaq-0.13.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 9 > results.jsonl
```

The [0.11.0 report](https://github.com/Constantine3/rjaq/blob/v0.11.0/docs/ai-benchmarks.md)
covers the earlier changes to usage and MCP. The [0.12.0 comparisons](../ai-benchmarks.md#what-changed-since-rjaq-0110)
cover nested groups, retries and OpenTelemetry span links.

Each invocation reads the same regular file through stdin and uses compact
output. The harness verifies exit status, empty stderr and exact stdout
for every measured sample. It warms up each pair of program and workload once, then
shuffles the order with a fixed seed for each repetition. The timer covers
process launch, parsing, evaluation, writing and waiting for the child.
The peak resident set size comes from GNU time's `%M` in KiB. Each successful
JSONL result contains both medians and all measured samples. The
[measurement log](../benchmarks/v0.14.0.jsonl) includes the command arguments,
program versions, executable SHA-256 digests, logical CPUs and individual time/RSS pairs.
The tables round the medians of the original samples to two decimal places.

## Public data

The [fixture loader](../../scripts/public_data.py) pins both dataset revisions
and verifies SHA-256 before use. Only `--download` fetches missing files.
Once cached, omit that flag to run offline. Allow at least 1 GiB on disk
for the inputs and conversion. Use a virtual environment for DuckDB.

```sh
python3 -m pip install duckdb==1.4.3
taskset -c 24 python3 scripts/bench-ai.py --rjaq /path/to/rjaq-0.14.0 \
  --before /path/to/rjaq-0.13.0 --jq /path/to/jq-1.8.2 \
  --jaq /path/to/jaq-3.2.0 --repeat 5 --public-dir "${TMPDIR:-/tmp}/rjaq-public" \
  --download > public.jsonl
```

- [SWE-smith trajectories](https://huggingface.co/datasets/SWE-bench/SWE-smith-trajectories)
  capture software engineering agents working on generated tasks. The
  [first tool shard](https://huggingface.co/datasets/SWE-bench/SWE-smith-trajectories/tree/08e109b4a59eaeebf80e4675cd125d42e7ac99a4/data)
  has 3,013 trajectories. Convert each row to JSONL with `instance_id`,
  `model`, `traj_id`, `resolved` and all `messages` decoded as an array.
  Omit the separate final patch. The 351.94 MiB result contains 182,865
  messages. The second query counts attempts and resolved tasks per model.
- The [Berkeley Function Calling Leaderboard](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard)
  provides multi-turn tool-use tasks. The unmodified
  [BFCL v3 long-context file](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard/blob/61fc0608cfd831fcfbbaa676ebdfef0ed963eeda/BFCL_v3_multi_turn_long_context.json)
  contains 745 turns in 200 tasks. At 383.45 KiB this is a small-file
  control where process startup matters. It contains task definitions.

Use `-cs` with the following filters in order. The Python harness derives
expected answers independently. Download, conversion and reference
calculations run outside the timer. These are local measurements of JSON
processing. They do not measure the agents' performance on the tasks.

```jq
map(.messages | length) | add
group_by(.model) | map({model:.[0].model,attempts:length,solved:(map(select(.resolved))|length)})
map(.question | length) | add
```
