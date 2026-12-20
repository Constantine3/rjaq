# rjaq

[English](README.md) | 简体中文

rjaq 是用 Anthropic 的 [Rattle](https://github.com/anthropics/rattle) 编写的 JSON 命令行工具。
它支持常见的 jq 过滤器，以兼容 [jaq 命令行](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc)为目标。
项目优先支持 **AI 场景和智能体工具调用**，让智能体从超长轨迹或完整模型上下文中只取所需结果。

[使用指南](docs/guide.zh-CN.md) · [AI 示例](examples/ai/) · [兼容性](docs/compatibility.md) · [路线图](docs/roadmap.zh-CN.md)

## 安装

目前仅支持 **Linux x86-64**。Homebrew 安装预编译的二进制文件并校验 SHA-256。
暂时没有原生 macOS 或 ARM 版本。

```sh
brew tap constantine3/rjaq https://github.com/Constantine3/rjaq.git
brew install constantine3/rjaq/rjaq
rjaq --version
```

升级时依次运行 `brew update` 和 `brew upgrade constantine3/rjaq/rjaq`。
也可以[直接下载二进制文件和校验文件](https://github.com/Constantine3/rjaq/releases/latest)。

## 查询智能体轨迹和模型上下文

```sh
printf '%s\n' '{"status":"ok"}' '{"status":"error"}' |
  rjaq -cs --arg s error 'map(select(.status == $s)) | length'
# 1
```

在仓库根目录运行以下命令，一次扫描提取[模型日志](examples/ai/context.json)中的多项数据，
或按运行分组[区分重试与最终失败](examples/ai/trace-latest.jq)，输入来自[示例轨迹](examples/ai/trace.jsonl)。

```sh
rjaq -c '{model:.request.model,n:(.request.messages|length),tokens:.response.usage.total_tokens}' examples/ai/context.json
# {"model":"demo-planner","n":7,"tokens":314}

rjaq -cs -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
```

作为智能体工具使用时，用 `--arg` 或 `--argjson` 传参，配合 `-c` 返回紧凑的 JSON。
开启 `-e` 后，计数为 `0` 时命令成功，字段缺失返回 `null` 时退出码为 `1`。
用 `--stream` 读取路径事件，或用 `--stream-errors` 在出错后从 JSONL 的下一行恢复读取。

## AI 日志性能

rjaq 0.7.0 统计 3,013 条 [SWE-smith 轨迹](https://huggingface.co/datasets/SWE-bench/SWE-smith-trajectories)中的
182,865 条消息，耗时 **529 ms**，峰值常驻内存 **10.27 MiB**。
下图还涵盖 200 个 [Berkeley BFCL 任务](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard)。
数据取 Linux x86-64 上 5 次测量的中位数，请在同一行内比较条形长度。

![在公开的 SWE-smith 和 BFCL 数据上测得的耗时与峰值常驻内存](docs/public-benchmarks.zh-CN.svg)

处理 1,000,000 个调用 ID 时，设置 4 MiB 排序缓冲区使峰值常驻内存从 **65.86 MiB 降至
8.11 MiB**，耗时从 **1.09 秒增至 3.82 秒**。对支持的分组查询使用
`-s --max-group-bytes 4194304`，预算只约束首个排序缓冲区。
[溢写选项与限制](docs/guide.zh-CN.md)介绍了临时存储、`--no-spill` 和 `--max-groups`。

<details>
<summary>模型上下文、OpenTelemetry 和 MCP 工具</summary>

与 0.6.0 相比，OpenTelemetry 父节点查询耗时降低 15.3%，峰值常驻内存降低 26.7%。
两张合成数据图均取 9 次测量的中位数。第一项查询使用 `--stream`，jaq 3.2.0 不支持该选项。

![六个 AI 场景下的耗时与峰值常驻内存](docs/ai-benchmarks.zh-CN.svg)

</details>

<details>
<summary>调用快照分组</summary>

这些查询使用默认的内存索引。除 ID 去重计数外，其余查询均按组汇总最新的 token 数。

![调用快照分组的耗时与峰值常驻内存](docs/group-benchmarks.zh-CN.svg)

</details>

[完整结果、原始测量值与复现步骤](docs/ai-benchmarks.md)涵盖上述公开数据、35 个合成场景
和 3 项针对 1 GiB 提示词的查询。

## Rattle 形式化验证

**100% Native Rattle** 的统计范围包括 [`src/`](src/) 下的全部解释器源码和原生测试，
不包括[外部测试及适配器](tests/)、构建脚本和依赖。
默认构建会检查内存安全、边界、算术运算和函数合约的证明。
例如，[JSON 游标](src/cursor.rt)每次前进都必须保持在缓冲区范围内。
[使用指南](docs/guide.zh-CN.md)介绍了校验内容和局限。过滤器兼容性仍需通过测试验证。
