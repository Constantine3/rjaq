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

如果 Homebrew 提示配方尚未受信任，请先查看[配方](Formula/rjaq.rb)。
确认后运行 `brew trust --formula constantine3/rjaq/rjaq`，再重试安装。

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

从 0.14.0 起，`tostream` 和 `fromstream` 可以在 JSON 值与路径事件之间转换。
配合 `truncate_stream` 可逐条重建大数组中的非空对象。处理跨行的 JSON 文本序列时，
用 `--seq` 在下一个记录分隔符处恢复读取。详见[示例和限制](docs/guide.zh-CN.md)。

从 0.13.0 起，可以从 `--args` 切换到 `--jsonargs`，保留位置参数的 JSON 类型。
用 `--unbuffered` 逐条刷新结果。把 `--json-errors` 放在最前面，即可从标准错误读取
[结构化诊断](docs/guide.zh-CN.md)。

```sh
rjaq -nc --args '$ARGS.positional' worker --jsonargs 3 false '{"ok":true}'
# ["worker",3,false,{"ok":true}]
```

## AI 日志性能

在 [2,048 条轨迹](docs/ai-benchmarks.md#trace-scaling)上，rjaq 0.14.0
使用 `-s --max-group-bytes 1048576` 执行以下两项查询，峰值常驻内存（RSS）均低于 **6 MiB**。
耗时和峰值 RSS 取 [Linux x86-64 上 3 次测量](docs/benchmarks/v0.14.0.jsonl)的中位数。
另加 `--group-stats` 单独测量临时文件写入量。

| 查询 | ms | RSS (MiB) | `spill_bytes` |
|---|---:|---:|---:|
| [重试汇总](examples/ai/trace-latest.jq) | 1,328.27 | 4.82 | 113,651,401 |
| [OpenTelemetry 追踪区段关联](examples/ai/otel.jq) | 505.71 | 5.82 | 43,475,106 |

各分组缓冲区共享 1 MiB 预算。rjaq 每次只处理一组数据，重试按运行分组，区段关联按轨迹分组。
单个分组及其组内数组较大时，RSS 仍会增长。

[分组与输出测试](docs/ai-benchmarks.md#nested-groups-and-output)中，rjaq 沿用相同的预算，
jq 和 jaq 使用默认设置。下图取 5 次测量的中位数。

![分组、流水线和大结果输出的耗时与峰值常驻内存](docs/budget-benchmarks.zh-CN.svg)

<details>
<summary>查看分组内存与磁盘用量</summary>

用 `--group-stats` 将溢写字节数、归并轮次和内存峰值以 JSON 形式写入标准错误。
下面的示例调低预算，让小文件也能触发溢写。

```sh
rjaq -cs --max-group-bytes 1024 --group-stats 'group_by(.run_id) | map(length)' examples/ai/trace.jsonl
# [1,9]
```

[使用指南](docs/guide.zh-CN.md)介绍了 `--spill-dir`、`--no-spill`、`--max-groups`
和预算外的内存开销。进程常驻内存可能超过预算。

</details>

<details>
<summary>公开数据集 SWE-smith 和 Berkeley BFCL</summary>

3,013 条 [SWE-smith 轨迹](https://huggingface.co/datasets/SWE-bench/SWE-smith-trajectories)含 182,865 条消息。
图中还包括 200 个 [Berkeley BFCL 任务](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard)。
结果取 5 次测量的中位数，请在同一行内比较条形长度。

![SWE-smith 和 BFCL 的耗时与峰值常驻内存](docs/public-benchmarks.zh-CN.svg)

</details>

<details>
<summary>轨迹筛选、调用 ID、模型上下文和 MCP 工具</summary>

以下图表取默认内存设置下 9 次测量的中位数。第一张图涵盖轨迹筛选和追踪区段查询。
第二张图使用内存索引处理调用 ID。最后一张图的首项使用 `--stream`，
jaq 3.2.0 不支持该选项。

![轨迹筛选和 OpenTelemetry 父子关系查询的耗时与峰值常驻内存](docs/trace-benchmarks.zh-CN.svg)

![调用快照分组的耗时与峰值常驻内存](docs/group-benchmarks.zh-CN.svg)

![五个 AI 场景下的耗时与峰值常驻内存](docs/ai-benchmarks.zh-CN.svg)

</details>

[完整数据、各轮测量值和复现步骤](docs/ai-benchmarks.md)还涵盖早期版本对照和 1 GiB 提示词测试。

## Rattle 形式化验证

**100% Native Rattle** 的统计范围包括 [`src/`](src/) 下的全部解释器源码和原生测试，
不包括[外部测试及适配器](tests/)、构建脚本和依赖。
默认构建会检查内存安全、边界、算术运算和函数合约的证明。
例如，[JSON 游标](src/cursor.rt)每次前进都必须保持在缓冲区范围内。
[使用指南](docs/guide.zh-CN.md)介绍了校验内容和局限。过滤器兼容性仍需通过测试验证。
