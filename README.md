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

Filtering 100,000 tool calls for failures took **39.33 ms** in rjaq 0.9.0,
down from 65.43 ms in 0.8.0. Peak RSS rose from 2.10 to 2.32 MiB.
OpenTelemetry parent lookups fell from 17.96 to **15.35 ms**.
The chart shows medians of 9 runs on Linux x86-64.

![Time and peak RSS for trace filters and OpenTelemetry parent lookups](docs/trace-benchmarks.svg)

<details>
<summary>Nested groups and large results</summary>

`-s --max-group-bytes 1048576` shares 1 MiB across the outer sort, nested
sorts and staged JSON output. Computing 3 nested statistics together on
400,000 snapshots reduced peak RSS from 8.60 to 6.07 MiB and elapsed time
from 1,098.27 to 770.30 ms. The chart shows medians of 3 runs with jq and
jaq at their defaults. The [guide](docs/guide.md) explains the shared
limit, additional memory use, `--spill-dir`, `--no-spill` and `--max-groups`.

![Time and peak RSS for nested groups and large outputs](docs/budget-benchmarks.svg)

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
