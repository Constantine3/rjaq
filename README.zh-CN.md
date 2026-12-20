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
或按运行分组[统计调用和重试次数](examples/ai/trace-summary.jq)，输入来自[示例轨迹](examples/ai/trace.jsonl)。

```sh
rjaq -c '{model:.request.model,n:(.request.messages|length),tokens:.response.usage.total_tokens}' examples/ai/context.json
# {"model":"demo-planner","n":7,"tokens":314}

rjaq -cs -f examples/ai/trace-summary.jq examples/ai/trace.jsonl
```

作为智能体工具使用时，用 `--arg` 或 `--argjson` 传参，配合 `-c` 返回紧凑的 JSON。
开启 `-e` 后，计数为 `0` 时命令成功，字段缺失返回 `null` 时退出码为 `1`。
用 `--stream` 读取路径事件，或用 `--stream-errors` 在出错后从 JSONL 的下一行恢复读取。

## AI 日志性能

每格为**耗时（毫秒）/ 峰值常驻内存（MiB）**，分别取 Linux x86-64 上 5 次测量的中位数。
[完整基准](docs/ai-benchmarks.md)覆盖 22 个合成场景，并列出与 rjaq 0.3.0 的对比。

| 场景 | rjaq 0.4.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| 统计 100,000 次调用中的错误数 | 57.47 / 2.08 | 412.43 / 114.77 | 269.95 / 140.53 |
| 对 8,192 条消息中的助手 token 求和 | 25.01 / 2.08 | 344.04 / 71.00 | 107.52 / 80.36 |
| 提取 4 项上下文信息 | 25.45 / 2.08 | 351.14 / 71.00 | 114.38 / 82.57 |
| 按 5,000 次运行分组统计 | 80.41 / 5.33 | 548.17 / 127.04 | 405.78 / 152.84 |
| 对 32,768 条事件中的重试去重 | 54.17 / 12.87 | 297.54 / 50.04 | 268.40 / 72.82 |

0.4.0 可以为支持的过滤器一次扫描提取多个字段、聚合满足条件的记录、按组生成摘要。
解析时会校验未使用的正文，并跳过其内存分配。分组键越多、保留的值越大，内存占用也越高。
较复杂的过滤器仍使用通用求值器。

## Rattle 形式化验证

**100% Native Rattle** 的统计范围包括 [`src/`](src/) 下的全部解释器源码和原生测试，
不包括[外部测试及适配器](tests/)、构建脚本和依赖。
默认构建会检查内存安全、边界、算术运算和函数合约的证明。
例如，[JSON 游标](src/cursor.rt)每次前进都必须保持在缓冲区范围内。
[使用指南](docs/guide.zh-CN.md)介绍了校验内容和局限。过滤器兼容性仍需通过测试验证。
