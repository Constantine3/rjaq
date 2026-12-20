# rjaq

English | [简体中文](README.zh-CN.md)

rjaq is a JSON command-line tool written in Anthropic’s [Rattle](https://github.com/anthropics/rattle).
It runs familiar jq filters and targets the [jaq CLI](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc).
We prioritize **AI workloads and agent tools** that need a small answer from a long trace or a full model context.

[Guide](docs/guide.md) · [AI examples](examples/ai/) · [Compatibility](docs/compatibility.md) · [Roadmap](docs/roadmap.md)

## Install

**Linux x86-64** only. Homebrew installs the prebuilt binary and verifies its SHA-256 checksum.
There is no native macOS or ARM build yet.

```sh
brew tap constantine3/rjaq https://github.com/Constantine3/rjaq.git
brew install constantine3/rjaq/rjaq
rjaq --version
```

To upgrade, run `brew update` and `brew upgrade constantine3/rjaq/rjaq`.
You can also [download the binary and checksums](https://github.com/Constantine3/rjaq/releases/latest).

## Query a trace or model context

```sh
printf '%s\n' '{"status":"ok"}' '{"status":"error"}' |
  rjaq -cs --arg s error 'map(select(.status == $s)) | length'
# 1
```

From the repository root, try a single pass over the [model log](examples/ai/context.json)
or [separate retries from final failures](examples/ai/trace-latest.jq) per run in the [trace](examples/ai/trace.jsonl).

```sh
rjaq -c '{model:.request.model,n:(.request.messages|length),tokens:.response.usage.total_tokens}' examples/ai/context.json
# {"model":"demo-planner","n":7,"tokens":314}

rjaq -cs -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
```

For agent tools, bind inputs with `--arg` or `--argjson` and return compact JSON with `-c`.
With `-e`, a count of `0` succeeds and a missing field returning `null` exits with status `1`.
Use `--stream` for path events or `--stream-errors` to recover at the next JSONL line.

## Performance on AI logs

For 100,000 tool calls, filtering failures in rjaq 0.10.0 used
**2.08 MiB** peak RSS, down from 2.32 MiB in 0.9.0. Time went
from 39.04 to **38.99 ms**. Fixed projections read only the fields
the filter can see and skip general evaluation on successful records.
The chart shows medians of 9 runs on Linux x86-64.

![Time and peak RSS for trace filters and OpenTelemetry parent lookups](docs/trace-benchmarks.svg)

<details>
<summary>Groups, pipelines and large results</summary>

With `-s --max-group-bytes 1048576`, sorts, retained group values, merge
buffers, supported later stages and staged JSON share 1 MiB. On 400,000
snapshots, projecting the latest values and summing them took **298.92 ms**
at **3.83 MiB** peak RSS, down from 514.74 ms and 75.75 MiB.
Grouping those values again used 3.83 MiB instead of 19.82 MiB
and took 340.62 ms versus 272.50 ms. The chart shows medians of
3 runs with jq and jaq at their defaults.

Use `--group-stats` to send spill bytes, merge passes and memory peaks
to stderr as JSON. This small example uses a lower budget to trigger a spill.

```sh
rjaq -cs --max-group-bytes 1024 --group-stats 'group_by(.run_id) | map(length)' examples/ai/trace.jsonl
# [1,9]
```

The [guide](docs/guide.md) covers `--spill-dir`, `--no-spill`, `--max-groups`
and allocations outside the budget. Process RSS can exceed the limit.

![Time and peak RSS for groups, pipelines and large outputs](docs/budget-benchmarks.svg)

</details>

<details>
<summary>Public SWE-smith and Berkeley BFCL data</summary>

The 3,013 [SWE-smith trajectories](https://huggingface.co/datasets/SWE-bench/SWE-smith-trajectories)
contain 182,865 messages. The chart also covers 200
[Berkeley BFCL tasks](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard).
It shows medians of 5 runs. Compare bars within each row.

![Time and peak RSS on SWE-smith and BFCL](docs/public-benchmarks.svg)

</details>

<details>
<summary>Call IDs, model context and MCP tools</summary>

These charts show medians of 9 runs. The first uses the default in-memory
index to count distinct IDs or sum the latest token counts. The second
starts with a `--stream` query, which jaq 3.2.0 does not support.

![Time and peak RSS for grouped call snapshots](docs/group-benchmarks.svg)

![Wall time and peak RSS across five AI workloads](docs/ai-benchmarks.svg)

</details>

[Full results, samples and reproduction steps](docs/ai-benchmarks.md)
also cover the previous version and a 1 GiB prompt.

## Formal verification with Rattle

**100% Native Rattle** covers all interpreter code and native tests under [`src/`](src/).
It excludes [external tests and adapters](tests/), build scripts and dependencies.
The default build checks proofs for memory safety, bounds, arithmetic and function contracts.
For example, the [JSON cursor](src/cursor.rt) must stay inside its buffer for every advance.
[The guide](docs/guide.md) explains the checks and their limits. Filter compatibility still requires tests.
