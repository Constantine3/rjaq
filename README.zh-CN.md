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

从 100,000 次工具调用中筛选失败记录，rjaq 0.9.0 用时 **39.33 ms**，0.8.0 用时
65.43 ms。峰值常驻内存从 2.10 MiB 增至 2.32 MiB。OpenTelemetry 父子关系查询
用时从 17.96 ms 降至 **15.35 ms**。下图取 Linux x86-64 上 9 次测量的中位数。

![轨迹筛选和 OpenTelemetry 父子关系查询的耗时与峰值常驻内存](docs/trace-benchmarks.zh-CN.svg)

<details>
<summary>嵌套分组与大结果输出</summary>

`-s --max-group-bytes 1048576` 让首层排序、嵌套排序和暂存的 JSON 输出共享 1 MiB。
在 400,000 条快照上同时计算 3 项嵌套统计，峰值常驻内存从 8.60 MiB 降至 6.07 MiB，
耗时从 1,098.27 ms 降至 770.30 ms。下图取 3 次测量的中位数，jq 和 jaq 使用默认设置。
[使用指南](docs/guide.zh-CN.md)说明了共享额度、额外内存开销以及 `--spill-dir`、
`--no-spill` 和 `--max-groups` 的用法。

![嵌套分组和大结果输出的耗时与峰值常驻内存](docs/budget-benchmarks.zh-CN.svg)

</details>

<details>
<summary>公开数据集 SWE-smith 和 Berkeley BFCL</summary>

3,013 条 [SWE-smith 轨迹](https://huggingface.co/datasets/SWE-bench/SWE-smith-trajectories)含 182,865 条消息。
图中还包括 200 个 [Berkeley BFCL 任务](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard)。
结果取 5 次测量的中位数，请在同一行内比较条形长度。

![SWE-smith 和 BFCL 的耗时与峰值常驻内存](docs/public-benchmarks.zh-CN.svg)

</details>

<details>
<summary>调用 ID、模型上下文和 MCP 工具</summary>

以下两图取 9 次测量的中位数。第一张图采用默认内存索引，统计不同 ID 的数量或
按组汇总最新 token 数。第二张图的首项使用 `--stream`，jaq 3.2.0 不支持该选项。

![调用快照分组的耗时与峰值常驻内存](docs/group-benchmarks.zh-CN.svg)

![五个 AI 场景下的耗时与峰值常驻内存](docs/ai-benchmarks.zh-CN.svg)

</details>

[完整数据、各轮测量值和复现步骤](docs/ai-benchmarks.md)还涵盖上版对照和 1 GiB 提示词测试。

## Rattle 形式化验证

**100% Native Rattle** 的统计范围包括 [`src/`](src/) 下的全部解释器源码和原生测试，
不包括[外部测试及适配器](tests/)、构建脚本和依赖。
默认构建会检查内存安全、边界、算术运算和函数合约的证明。
例如，[JSON 游标](src/cursor.rt)每次前进都必须保持在缓冲区范围内。
[使用指南](docs/guide.zh-CN.md)介绍了校验内容和局限。过滤器兼容性仍需通过测试验证。
