# <img src="docs/rjaq-banner.svg" width="100%" alt="rjaq">

English | [简体中文](README.zh-CN.md)

**Keep the logs local. Give your agent just the answer.**

rjaq is a JSON and JSONL command-line tool for AI agents. Use familiar
[jq filters](docs/compatibility.md) to find a timeout, count tokens or
summarize a run before sending anything to the model.

[Install](#install) · [Benchmarks](#benchmarks) · [Examples](#agent-workflows) · [Guide](docs/guide.md) · [Script upgrades](docs/scripting.md)

<picture>
  <source media="(max-width: 640px)" srcset="docs/rjaq-demo-narrow.svg">
  <img src="docs/rjaq-demo.svg" width="100%" alt="rjaq returns only the failed tool call. The weather tool timed out on the first attempt.">
</picture>

<details>
<summary>Copy the command</summary>

```sh
printf '%s\n' \
  '{"tool":"search","status":"ok"}' \
  '{"tool":"weather","status":"error","error":"timeout","attempt":1}' |
  rjaq -c 'select(.status == "error") | {tool, error, attempt}'
# {"tool":"weather","error":"timeout","attempt":1}
```

</details>

- **Trim the model input** to just the fields you need. Use `-c` for one compact JSON line per result.
- **Process large traces** by streaming records and spilling groups to disk when buffers fill up.
- **Deploy one binary** for shell pipelines, CI jobs and agent tools.

## Install

**Linux x86-64 only.** [Download the static binary and checksum](https://github.com/Constantine3/rjaq/releases/latest)
or install with Homebrew.

```sh
brew tap constantine3/rjaq https://github.com/Constantine3/rjaq.git
brew install constantine3/rjaq/rjaq
rjaq --version
```

See the [installation guide](docs/guide.md) for verification, Homebrew trust prompts and upgrades.

## Benchmarks

**351.94 MiB of agent logs. 2.32 MiB peak RSS.**

[rjaq 0.14.0](docs/ai-benchmarks.md#stable-releases) grouped 3,013 public
SWE-smith trajectories by model and counted attempts and solved tasks in **356.54 ms**.
The chart shows historical Linux x86-64 results, with medians of 5 runs per query.

![Time and peak memory for rjaq, jq and jaq on SWE-smith and BFCL](docs/public-benchmarks.svg)

[Datasets and filters](docs/ai-benchmarks.md#public-data) · [Raw samples](docs/ai-benchmarks.md#measurement-log) · [Reproduce the comparison](docs/ai-benchmarks.md#reproduce-the-comparison)

## Agent workflows

Run these examples from the repository root with the [sample logs](examples/ai/).

### Did the retry work?

The weather tool timed out on its first attempt. The [retry filter](examples/ai/trace-latest.jq)
uses sequence numbers to resolve out-of-order events. Both calls in the `trip` run succeeded.

```sh
rjaq -cs --max-group-bytes 1048576 \
  -f examples/ai/trace-latest.jq examples/ai/trace.jsonl |
  rjaq -c '.[] | select(.run_id == "trip") | {calls, retries, failed_calls}'
# {"calls":2,"retries":1,"failed_calls":0}
```

The 1 MiB budget covers grouping buffers. The process can use more memory.

With 0.17.0, try `--check` before sending the log. It loads the filter and
leaves the trace unread. Success is silent with status 0. Use `--explain`
to inspect the plan and `--group-stats` for measurements during execution.

```sh
rjaq --check -cs --max-group-bytes 1048576 \
  -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
```

### How many tokens did the model use?

Extract the model, message count and token usage while keeping the conversation text out of the result.

```sh
rjaq -c '{
  model: .request.model,
  messages: (.request.messages | length),
  tokens: .response.usage.total_tokens
}' examples/ai/context.json
# {"model":"demo-planner","messages":7,"tokens":314}
```

## Built with Rattle

The [interpreter and native tests](src/) are 100% [Rattle](https://github.com/anthropics/rattle).
The default build checks proofs for memory safety, bounds, arithmetic and function contracts.
See the [guide](docs/guide.md) for the scope of these checks and the
[jq and jaq compatibility notes](docs/compatibility.md) for differences that may affect your filters.

[Roadmap](docs/roadmap.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Report an issue](https://github.com/Constantine3/rjaq/issues/new/choose) · [Security](SECURITY.md)

[MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
