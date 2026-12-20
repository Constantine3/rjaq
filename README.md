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
or [count calls and retries](examples/ai/trace-summary.jq) per run in the [trace](examples/ai/trace.jsonl).

```sh
rjaq -c '{model:.request.model,n:(.request.messages|length),tokens:.response.usage.total_tokens}' examples/ai/context.json
# {"model":"demo-planner","n":7,"tokens":314}

rjaq -cs -f examples/ai/trace-summary.jq examples/ai/trace.jsonl
```

For agent tools, bind inputs with `--arg` or `--argjson` and return compact JSON with `-c`.
With `-e`, a count of `0` succeeds and a missing field returning `null` exits with status `1`.
Use `--stream` for path events or `--stream-errors` to recover at the next JSONL line.

## Performance on AI logs

Each cell shows **milliseconds / peak RSS in MiB**, medians of 5 runs on Linux x86-64.
The [full benchmark](docs/ai-benchmarks.md) covers 22 synthetic workloads and compares against rjaq 0.3.0.

| Workload | rjaq 0.4.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| Count errors in 100,000 calls | 57.47 / 2.08 | 412.43 / 114.77 | 269.95 / 140.53 |
| Sum assistant tokens in 8,192 messages | 25.01 / 2.08 | 344.04 / 71.00 | 107.52 / 80.36 |
| Read 4 context statistics | 25.45 / 2.08 | 351.14 / 71.00 | 114.38 / 82.57 |
| Summarize 5,000 runs | 80.41 / 5.33 | 548.17 / 127.04 | 405.78 / 152.84 |
| Deduplicate retries in 32,768 events | 54.17 / 12.87 | 297.54 / 50.04 | 268.40 / 72.82 |

In 0.4.0, supported filters can read several fields, aggregate matching rows and
summarize groups in one pass. Skipping unused text while validating it saves
allocations. Memory still grows with distinct keys and retained values.
More complex filters use the general evaluator.

## Formal verification with Rattle

**100% Native Rattle** covers all interpreter code and native tests under [`src/`](src/).
It excludes [external tests and adapters](tests/), build scripts and dependencies.
The default build checks proofs for memory safety, bounds, arithmetic and function contracts.
For example, the [JSON cursor](src/cursor.rt) must stay inside its buffer for every advance.
[The guide](docs/guide.md) explains the checks and their limits. Filter compatibility still requires tests.
