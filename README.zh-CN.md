# <img src="docs/rjaq-banner.svg" width="100%" alt="rjaq">

[English](README.md) | 简体中文

**把长日志留在本地，只把答案交给 AI。**

rjaq 是面向 AI 智能体的 JSON 和 JSONL 命令行工具。智能体运行时可以在本地
执行 [jq 过滤器](docs/compatibility.zh-CN.md)，核对 token 预算、排查 MCP 调用，或把报错的 span ID 交给另一个智能体。

项目要求[**功能和语法 100% 兼容 jq**](docs/compatibility.zh-CN.md#jq-兼容原则)。
我们单独跟踪[上游缺陷](docs/compatibility.zh-CN.md#上游缺陷)。
部分脚本的行为仍有差异。切换前请先查看[已知差异](docs/compatibility.zh-CN.md#核查发现)。

[安装](#安装) · [性能对比](#性能对比) · [示例](#智能体工作流) · [使用指南](docs/guide.zh-CN.md) · [脚本升级](docs/scripting.zh-CN.md)

<picture>
  <source media="(max-width: 640px)" srcset="docs/rjaq-demo-narrow.svg">
  <img src="docs/rjaq-demo.svg" width="100%" alt="rjaq 只返回失败的调用。天气工具在第一次尝试时超时。">
</picture>

<details>
<summary>复制命令</summary>

```sh
printf '%s\n' \
  '{"tool":"search","status":"ok"}' \
  '{"tool":"weather","status":"error","error":"timeout","attempt":1}' |
  rjaq -c 'select(.status == "error") | {tool, error, attempt}'
# {"tool":"weather","error":"timeout","attempt":1}
```

</details>

- **精简模型输入**，只选需要的字段。加上 `-c`，每条结果输出为一行紧凑的 JSON。
- **流式读取大文件**，分组缓冲区超出预算时可将数据暂存到磁盘。
- **一个可执行文件**就能用于 Shell 管道、CI 任务和智能体工具。

## 安装

目前仅支持 **Linux x86-64**。可[下载静态链接的二进制文件和校验文件](https://github.com/Constantine3/rjaq/releases/latest)，
也可通过 Homebrew 安装。

```sh
brew tap constantine3/rjaq https://github.com/Constantine3/rjaq.git
brew install constantine3/rjaq/rjaq
rjaq --version
```

[安装指南](docs/guide.zh-CN.md)介绍了如何校验下载文件、处理 Homebrew 信任提示和升级。

## 性能对比

从 40,000 条 JSONL 记录提取 `.usage.total_tokens` 时，稳定版 rjaq 返回首条完整结果的延迟中位数为 **0.73 ms**，P95 为 **0.79 ms**（100 次测量）。

![七种命令行工具首条响应和整批耗时的中位数与 P95](docs/benchmark-latency.zh-CN.svg)

2026-12-31 · Linux x86-64 · AMD EPYC · 8 个逻辑 CPU · 文件输入，管道输出，默认缓冲。[完整对比、命令和原始样本](docs/stable-comparison.zh-CN.md)

## 智能体工作流

在仓库根目录用[示例日志](examples/ai/)试试下面的命令。[使用指南](docs/guide.zh-CN.md#智能体执行轨迹与模型上下文日志)还介绍了如何处理实时轨迹、按调用 ID 匹配工具结果。

尚未发布的候选版新增 [`--threads N`](docs/guide.zh-CN.md#为单个-json-文件请求工作线程)，可用于单个 JSON 或 JSONL 文件。默认仍串行执行。

### 超时后重试成功了吗？

超时记录比重试成功的记录更晚到达。[过滤器](examples/ai/trace-latest.jq)按序号选出每次尝试的最新状态，再检查每个调用的最后一次尝试。

```sh
rjaq -cs --max-group-bytes 1048576 \
  -f examples/ai/trace-latest.jq examples/ai/trace.jsonl |
  rjaq -c '.[] | select(.run_id == "trip") | {calls, retries, failed_calls}'
# {"calls":2,"retries":1,"failed_calls":0}
```

1 MiB 预算只限制分组缓冲区，进程实际占用的内存可能更高。
用 `--check` 加载过滤器，无须读取轨迹。成功时退出码为 0，不输出内容。

```sh
rjaq --check -cs --max-group-bytes 1048576 \
  -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
```

### 哪次 MCP 调用需要先查状态？

[MCP 过滤器](examples/ai/mcp.jq)发现 `write` 没有耗时记录。重试前，先确认这次写入是否已生效。

```sh
rjaq -cs -f examples/ai/mcp.jq examples/ai/mcp.jsonl |
  rjaq -c '.[] | select(.pending > 0) | {tool, pending}'
# {"tool":"write","pending":1}
```

### 哪个智能体用了更多 token？

比较会话 `s1` 中审查和规划两个智能体的用量。[用量过滤器](examples/ai/usage.jq)每轮只计一次。

```sh
rjaq -cs -f examples/ai/usage.jq examples/ai/usage.jsonl |
  rjaq -c '.[] | select(.session_id == "s1") |
    {agent_id, input_tokens, output_tokens}'
# {"agent_id":"reviewer","input_tokens":200,"output_tokens":60}
# {"agent_id":"planner","input_tokens":180,"output_tokens":54}
```

### 模型用了多少 token？

本轮用了 314 个 token。开始下一轮前，检查本轮是否在 350 个 token 的预算内。
加上 `-e` 后，用量缺失或超出预算都会输出 `false`，退出码为 1。

```sh
rjaq -e '.response.usage.total_tokens |
  type == "number" and . >= 0 and . <= 350' examples/ai/context.json
# true
```

### 运行中的哪一步报错了？

从展平的 OpenTelemetry 记录中找出报错的 span。把标识符交给下一个智能体排查，无须传递提示词或工具参数。

```sh
rjaq -c 'select(.status.code == 2) |
  {traceId, spanId, name}' examples/ai/otel.jsonl
# {"traceId":"abc","spanId":"02","name":"tools/call"}
```

## 用 Rattle 构建

[解释器和原生测试](src/) 100% 使用 [Rattle](https://github.com/anthropics/rattle) 编写。
默认构建会检查内存安全、边界、算术运算和函数合约的证明。
[开发指南](docs/development.zh-CN.md#rattle-形式化验证)介绍了验证范围，[jq 和 jaq 兼容性指南](docs/compatibility.zh-CN.md)列出了可能影响查询结果的差异。

[论文初稿](paper/paper.zh-CN.md) · [路线图](docs/roadmap.zh-CN.md) · [变更记录](CHANGELOG.zh-CN.md) · [参与贡献](CONTRIBUTING.zh-CN.md) · [反馈问题](https://github.com/Constantine3/rjaq/issues/new/choose) · [私下报告安全问题](SECURITY.zh-CN.md)

[MIT 许可证](LICENSE) · [第三方许可声明](THIRD_PARTY_NOTICES.zh-CN.md)
