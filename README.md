# <img src="docs/rjaq-banner.svg" width="100%" alt="rjaq">

English | [简体中文](README.zh-CN.md)

**Keep the logs local. Give your agent just the answer.**

rjaq is a beta tool for agents and SREs investigating large JSONL files offline.
Narrow the time window and service in your log platform, then run
[jq filters](docs/compatibility.md) on a local export. Stream the records,
check for errors and send only relevant results to the agent.

Until Rattle is ready for production, use rjaq in a restricted environment
for offline diagnostics only. Keep it out of live request handling.

We require [**100% jq feature and syntax compatibility**](docs/compatibility.md#jq-compatibility-policy).
We track [upstream bugs](docs/compatibility.md#upstream-bugs) separately.
Some scripts still behave differently. Check the [known differences](docs/compatibility.md#what-the-audit-found) before switching.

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

[Compare the tools](docs/stable-comparison.md) or browse the [earlier runs and raw samples](docs/ai-benchmarks.md#stable-releases).

## Agent workflows

Try the [sample logs](examples/ai/) from the repository root. Use the [development examples](docs/guide.md#claude-code-codex-and-server-logs) to inspect Claude Code, Codex and server exports, preview failures and retrieve one record.

### Did the retry work?

The timeout arrived after the retry succeeded. The [filter](examples/ai/trace-latest.jq) takes the latest status by sequence number for each attempt, then checks the last attempt of each call.

```sh
rjaq -cs --max-group-bytes 1048576 \
  -f examples/ai/trace-latest.jq examples/ai/trace.jsonl |
  rjaq -c '.[] | select(.run_id == "trip") | {calls, retries, failed_calls}'
# {"calls":2,"retries":1,"failed_calls":0}
```

The 1 MiB budget covers grouping buffers. The process can use more memory.
Use `--check` to load the filter without reading the trace. Success is silent with exit status 0.

```sh
rjaq --check -cs --max-group-bytes 1048576 \
  -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
```

### Which MCP call needs a status check?

The [MCP filter](examples/ai/mcp.jq) flags `write` because its duration is missing. Check whether it took effect before retrying.

```sh
rjaq -cs -f examples/ai/mcp.jq examples/ai/mcp.jsonl |
  rjaq -c '.[] | select(.pending > 0) | {tool, pending}'
# {"tool":"write","pending":1}
```

### Which agent used more tokens?

Compare the reviewer and planner in session `s1`. The [filter](examples/ai/usage.jq) counts each turn once.

```sh
rjaq -cs -f examples/ai/usage.jq examples/ai/usage.jsonl |
  rjaq -c '.[] | select(.session_id == "s1") |
    {agent_id, input_tokens, output_tokens}'
# {"agent_id":"reviewer","input_tokens":200,"output_tokens":60}
# {"agent_id":"planner","input_tokens":180,"output_tokens":54}
```

### How many tokens did the model use?

This turn used 314 tokens. Check a 350-token budget before starting the next turn.
With `-e`, a missing count or a count above the limit yields `false` and exit status 1.

```sh
rjaq -e '.response.usage.total_tokens |
  type == "number" and . >= 0 and . <= 350' examples/ai/context.json
# true
```

### Where did the run fail?

Pass trace and span IDs from flattened OpenTelemetry logs to the next agent. Leave out prompts and tool arguments.

```sh
rjaq -c 'select(.status.code == 2) |
  {traceId, spanId, name}' examples/ai/otel.jsonl
# {"traceId":"abc","spanId":"02","name":"tools/call"}
```

## Built with Rattle

The [interpreter and native tests](src/) are 100% [Rattle](https://github.com/anthropics/rattle).
The default build checks proofs for memory safety, bounds, arithmetic and function contracts.
See the [development guide](docs/development.md#formal-verification-with-rattle) for the scope of these checks and the
[jq and jaq compatibility guide](docs/compatibility.md) for differences that may affect your filters.

[Roadmap](docs/roadmap.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Report an issue](https://github.com/Constantine3/rjaq/issues/new/choose) · [Report a security issue privately](SECURITY.md)

[MIT license](LICENSE) · [Third-party license notices](THIRD_PARTY_NOTICES.md)
