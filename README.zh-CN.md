# <img src="docs/rjaq-banner.svg" width="100%" alt="rjaq">

[English](README.md) | 简体中文

**把长日志留在本地，只把答案交给 AI。**

rjaq 是面向 AI 智能体的 JSON 和 JSONL 命令行工具。用熟悉的
[jq 过滤器](docs/compatibility.md)找出超时的工具调用、统计 token 用量、汇总一次运行的结果，
再把需要的信息交给模型。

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

**汇总 351.94 MiB 智能体日志，峰值常驻内存仅 2.32 MiB。**

[rjaq 0.14.0](docs/ai-benchmarks.md#stable-releases) 按模型汇总 SWE-smith 公开数据集中的
3,013 条执行轨迹，统计各模型的尝试次数和解决的任务数，耗时 **356.54 ms**。
下图为 Linux x86-64 上的历史测试结果，每项查询取 5 次运行的中位数。

![rjaq、jq 和 jaq 处理 SWE-smith 与 BFCL 数据的耗时和峰值常驻内存](docs/public-benchmarks.zh-CN.svg)

[数据集和查询](docs/ai-benchmarks.md#public-data) · [原始样本](docs/ai-benchmarks.md#measurement-log) · [复现方法](docs/ai-benchmarks.md#reproduce-the-comparison)

## 智能体工作流

在仓库根目录运行以下命令，查询随仓库提供的[示例日志](examples/ai/)。

### 超时后重试成功了吗？

天气工具首次调用超时。[重试统计脚本](examples/ai/trace-latest.jq)按序号还原乱序事件，
可以看到 `trip` 这次运行中的两次工具调用最终都成功了。

```sh
rjaq -cs --max-group-bytes 1048576 \
  -f examples/ai/trace-latest.jq examples/ai/trace.jsonl |
  rjaq -c '.[] | select(.run_id == "trip") | {calls, retries, failed_calls}'
# {"calls":2,"retries":1,"failed_calls":0}
```

这里的 1 MiB 预算只限制分组缓冲区，进程实际占用的内存可能更高。

也可以先用 0.17.0 的 `--check` 预检，成功时返回 0，不输出内容。它会加载过滤器，
但不会读取轨迹数据。`--explain` 可查看计划，`--group-stats` 则在执行时报告实际用量。

```sh
rjaq --check -cs --max-group-bytes 1048576 \
  -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
```

### 模型用了多少 token？

只提取模型名、消息数和 token 用量，结果中不含对话正文。

```sh
rjaq -c '{
  model: .request.model,
  messages: (.request.messages | length),
  tokens: .response.usage.total_tokens
}' examples/ai/context.json
# {"model":"demo-planner","messages":7,"tokens":314}
```

## 用 Rattle 构建

[解释器和原生测试](src/) 100% 使用 [Rattle](https://github.com/anthropics/rattle) 编写。
默认构建会检查内存安全、边界、算术运算和函数合约的证明。
[使用指南](docs/guide.zh-CN.md)介绍了验证范围，[jq 和 jaq 兼容性说明](docs/compatibility.md)列出了可能影响查询结果的差异。

[路线图](docs/roadmap.zh-CN.md) · [变更记录](CHANGELOG.zh-CN.md) · [参与贡献](CONTRIBUTING.zh-CN.md) · [反馈问题](https://github.com/Constantine3/rjaq/issues/new/choose) · [安全报告](SECURITY.md)

[MIT 许可证](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md)
