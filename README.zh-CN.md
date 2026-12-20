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

每格为**耗时（毫秒）/ 峰值常驻内存（MiB）**，分别取 Linux x86-64 上 5 次测量的中位数。
[完整基准](docs/ai-benchmarks.md)覆盖 29 个合成场景和 3 项独立的 1 GiB 查询，并列出与 rjaq 0.4.0 的对比。

| 场景 | rjaq 0.5.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| 用 `--stream` 跨过 64 MiB 提示词读取 token 数 | 21.34 / 2.10 | 323.67 / 130.25 | — |
| 提取 4 项上下文信息 | 24.75 / 2.10 | 334.79 / 71.00 | 103.65 / 82.54 |
| 汇总 18,432 条乱序快照 | 42.80 / 10.18 | 245.08 / 42.03 | 178.65 / 62.78 |
| 汇总 1,536 轮对话的 token 用量 | 21.80 / 7.00 | 115.30 / 28.50 | 82.95 / 44.63 |
| 检查 128 条轨迹的父子关系和缺失的父区段 | 20.74 / 9.11 | 129.91 / 30.50 | 80.49 / 46.87 |
| 统计 4,096 次 MCP 工具调用尝试 | 37.26 / 11.88 | 205.95 / 48.48 | 142.43 / 64.77 |

横线表示不支持该选项。0.5.0 支持部分 `--stream` 过滤器跳过无关正文或分块统计字符数。
[1 GiB 单字符串测试](tests/stream_scale.py)的峰值常驻内存最高为 2.10 MiB。返回完整字符串仍需相应内存。
可配合 `-s` 使用 `--max-groups` 限制首个流式分组表的键数。

## Rattle 形式化验证

**100% Native Rattle** 的统计范围包括 [`src/`](src/) 下的全部解释器源码和原生测试，
不包括[外部测试及适配器](tests/)、构建脚本和依赖。
默认构建会检查内存安全、边界、算术运算和函数合约的证明。
例如，[JSON 游标](src/cursor.rt)每次前进都必须保持在缓冲区范围内。
[使用指南](docs/guide.zh-CN.md)介绍了校验内容和局限。过滤器兼容性仍需通过测试验证。
