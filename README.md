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

With 400,000 shuffled snapshots across 200,000 calls, rjaq 0.6.0 summed
the latest token counts in **172.92 ms** with **15.12 MiB** peak RSS.
That was **8.7× faster** with **86% less memory** than 0.5.0 on this input.

The charts show medians of 9 runs on Linux x86-64. Each grouping query
sums the latest counts except the distinct ID count.

![Wall time and peak RSS for rjaq, jq and jaq grouping call snapshots](docs/group-benchmarks.svg)

<details>
<summary>Model context, agent traces and MCP tools</summary>

The first query reads the token count after a 64 MiB prompt using `--stream`.
jaq 3.2.0 does not support this option.

![Wall time and peak RSS for rjaq, jq and jaq across six AI log workloads](docs/ai-benchmarks.svg)

</details>

[Full results and methodology](docs/ai-benchmarks.md) cover 35 synthetic workloads,
3 queries on a 1 GiB prompt and scaling to 10,000,000 distinct IDs.
Memory still grows with group count. Use `-s --max-groups N` to cap
distinct keys in the first streaming table.

## Formal verification with Rattle

**100% Native Rattle** covers all interpreter code and native tests under [`src/`](src/).
It excludes [external tests and adapters](tests/), build scripts and dependencies.
The default build checks proofs for memory safety, bounds, arithmetic and function contracts.
For example, the [JSON cursor](src/cursor.rt) must stay inside its buffer for every advance.
[The guide](docs/guide.md) explains the checks and their limits. Filter compatibility still requires tests.
