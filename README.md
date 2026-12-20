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

rjaq 0.7.0 counted 182,865 messages in **529 ms** with **10.27 MiB** peak RSS
on 3,013 [SWE-smith trajectories](https://huggingface.co/datasets/SWE-bench/SWE-smith-trajectories).
The chart also covers 200 [Berkeley BFCL tasks](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard).
It shows medians of 5 runs on Linux x86-64. Compare bars within each row.

![Time and peak RSS on public SWE-smith and BFCL inputs](docs/public-benchmarks.svg)

For 1,000,000 call IDs, a 4 MiB sort buffer cut peak RSS from **65.86 to
8.11 MiB** and increased elapsed time from **1.09 to 3.82 s**. Use
`-s --max-group-bytes 4194304` for supported grouping queries. The budget
covers the first sort buffer. [Spill options and limits](docs/guide.md)
explain temporary storage, `--no-spill` and `--max-groups`.

<details>
<summary>Model context, OpenTelemetry and MCP tools</summary>

The OpenTelemetry parent lookup took 15.3% less time and 26.7% less peak
RSS than 0.6.0. Both synthetic charts show medians of 9 runs. The first
query uses `--stream`, which jaq 3.2.0 does not support.

![Wall time and peak RSS across six AI workloads](docs/ai-benchmarks.svg)

</details>

<details>
<summary>Grouping call snapshots</summary>

These queries use the default in-memory index. Each sums the latest
token counts except the distinct ID count.

![Time and peak RSS for grouped call snapshots](docs/group-benchmarks.svg)

</details>

[Full results, samples and reproduction steps](docs/ai-benchmarks.md) cover
the public data, 35 synthetic workloads and 3 queries on a 1 GiB prompt.

## Formal verification with Rattle

**100% Native Rattle** covers all interpreter code and native tests under [`src/`](src/).
It excludes [external tests and adapters](tests/), build scripts and dependencies.
The default build checks proofs for memory safety, bounds, arithmetic and function contracts.
For example, the [JSON cursor](src/cursor.rt) must stay inside its buffer for every advance.
[The guide](docs/guide.md) explains the checks and their limits. Filter compatibility still requires tests.
