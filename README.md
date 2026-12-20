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

Each cell shows **milliseconds / peak RSS in MiB**, medians of 5 runs on Linux x86-64.
The [full benchmark](docs/ai-benchmarks.md) compares 29 synthetic workloads and 3 separate 1 GiB queries against rjaq 0.4.0.

| Workload | rjaq 0.5.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Find tokens past a 64 MiB prompt with `--stream` | 21.34 / 2.10 | 323.67 / 130.25 | — |
| Read 4 context fields and statistics | 24.75 / 2.10 | 334.79 / 71.00 | 103.65 / 82.54 |
| Resolve 18,432 out-of-order snapshots | 42.80 / 10.18 | 245.08 / 42.03 | 178.65 / 62.78 |
| Sum token usage across 1,536 turns | 21.80 / 7.00 | 115.30 / 28.50 | 82.95 / 44.63 |
| Find span links and missing parents in 128 traces | 20.74 / 9.11 | 129.91 / 30.50 | 80.49 / 46.87 |
| Measure 4,096 MCP tool attempts | 37.26 / 11.88 | 205.95 / 48.48 | 142.43 / 64.77 |

A dash marks an unsupported option. In 0.5.0, supported `--stream` filters can
skip unused strings or count characters in chunks. The [1 GiB test](tests/stream_scale.py)
peaked at 2.10 MiB RSS. Returning a whole string still needs memory for it.
Use `--max-groups` with `-s` to cap distinct keys in the first streaming table.

## Formal verification with Rattle

**100% Native Rattle** covers all interpreter code and native tests under [`src/`](src/).
It excludes [external tests and adapters](tests/), build scripts and dependencies.
The default build checks proofs for memory safety, bounds, arithmetic and function contracts.
For example, the [JSON cursor](src/cursor.rt) must stay inside its buffer for every advance.
[The guide](docs/guide.md) explains the checks and their limits. Filter compatibility still requires tests.
