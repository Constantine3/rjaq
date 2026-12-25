# rjaq

[English](README.md) | 简体中文

rjaq 是用 Anthropic 的 [Rattle](https://github.com/anthropics/rattle) 编写的 JSON 命令行工具。
它支持常见的 jq 过滤器，以兼容 [jaq 命令行](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc)为目标。
项目优先支持 **AI 场景和智能体工具调用**，让智能体从超长轨迹或完整模型上下文中只取所需结果。

[使用指南](docs/guide.zh-CN.md) · [脚本升级](docs/scripting.zh-CN.md) · [AI 示例](examples/ai/) · [兼容性](docs/compatibility.md) · [路线图](docs/roadmap.zh-CN.md) · [变更记录](CHANGELOG.zh-CN.md) · [贡献指南](CONTRIBUTING.zh-CN.md)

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

## 在 0.16.0 中关联工具调用与元数据

用 `builtins` 查看可用的过滤器。这里的 `JOIN/4` 表示该过滤器接受四个参数。

```sh
rjaq -nc 'builtins | map(select(startswith("JOIN/")))'
# ["JOIN/2","JOIN/3","JOIN/4"]

printf '%s\n' '{"tools":[{"id":"s","name":"检索&QA"}],"calls":[{"tool":"s","status":"timeout"}]}' |
  rjaq -ac 'INDEX(.tools[]; .id) as $tools |
            JOIN($tools; .calls[] | select(.status | IN("error","timeout"));
                 .tool; .[1].name | format("html"))'
# "\u68c0\u7d22&amp;QA"
```

`INDEX` 按工具 ID 建立索引。`IN` 筛选失败或超时的调用，`JOIN` 再逐条查找对应的工具。
最后用 `format` 对工具名做 HTML 转义。`-a`（`--ascii-output`）将 JSON 中的非 ASCII 字符
转义。查找时请使用字符串键。原始输出和嵌入式 NUL 的限制见[使用指南](docs/guide.zh-CN.md)。

此版本还降低了少量分组的极值结果为非整数时的内存占用，加快了宽表汇总和
物化数组的 `map` 查询。从 0.15.1 升级的注意事项见[变更记录](CHANGELOG.zh-CN.md)。

## 0.15.1 修复宽对象构造问题

如果你生成的过滤器有上千个输出字段，请使用 0.15.1 或更高版本。
在 0.15.0 中，管道后构造宽对象可能耗尽栈空间，导致程序退出且没有输出。
[回归测试](tests/agent_cli.py)覆盖了 1,024 和 2,048 个固定键、每个字段只产生一个结果的情况。
动态计算的键和产生多个结果的表达式仍可能耗尽栈空间。

## 0.15.0 的文件保护与新增过滤器

**在 0.14.0 中，请避免同时使用 `-i` 和 `-o`**。把任一输入文件指定为输出目标，
即使命令成功也可能清空该文件。0.15.0 在改写第一个文件前[检查路径冲突](tests/agent_cli.py)，
发现冲突时以状态码 2 退出。文件逐个替换，后续文件处理失败时，已完成的更改仍然保留。

使用下列过滤器前请先检查 `rjaq --version`，需要 `rjaq 0.15.0` 或更高版本。
0.14.0 的替代写法见[使用指南](docs/guide.zh-CN.md)。

```sh
printf '%s\n' '"::agent::"' | rjaq -r 'trimstr("::")'
# agent
printf '%s\n' '[7,"8","false"]' | rjaq -c 'map(totype(isnumber; null))'
# [7,8,null]
```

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

### 智能体命令行开发版测量

[源码构建与原始样本](docs/ai-benchmarks.md#agent-cli-integration-on-bd1c4a1)对比了
`bd1c4a1` 与 0.16.0 的 Linux x86-64 发布版。在 6 项通用查询中，
耗时中位数变化为 +0.02% 至 +8.90%，RSS 峰值最多增长 0.113 MiB。
该源码构建开启 `--group-stats` 后，内存场景耗时中位数变化为 +0.231 毫秒，
溢写场景为 -0.506 毫秒。这些结果来自同一台主机。

### 从 0.15.1 升级到 0.16.0

两个 Linux x86-64 发行版在[全部 44 个用例](docs/ai-benchmarks.md#upgrade-measurements-for-group-and-projection-queries)中的输出完全一致。
下表列出在 CPU 26 上运行 7 次的中位数，格式为**耗时（毫秒）/ 峰值常驻内存（MiB）**。

| 查询 | 0.15.1 | 0.16.0 |
|---|---:|---:|
| 400,000 组，一个小数结果 | 111.684 / 45.602 | 102.532 / 18.164 |
| 400,000 组，全为整数 | 90.562 / 18.102 | 92.498 / 18.164 |
| 2,048 列，重复计算长度 | 401.772 / 6.602 | 85.721 / 6.582 |
| 64 列，使用 `.x["y"]` | 372.135 / 213.086 | 75.229 / 116.871 |
| 动态查找 | 213.777 / 2.352 | 219.496 / 2.059 |

在 400,000 个分组中，若只有一个分组的中间或最终结果为非整数，升级后峰值内存降低
54.1% 至 60.2%。全为整数时，耗时增加 2.1%，峰值内存增加 0.3%。
动态查找耗时增加 2.7%。提取 16 或 32 列时，峰值内存最多增加 0.3%。

### 三项输入规划优化的综合结果

[综合测试](docs/ai-benchmarks.md#input-planner-integration)在 Linux x86-64 上
对比了源码构建 `9c8e41a` 和 `9c9ff4b`，两者的版本号均为 `0.14.0`。
在全部 5 批测试中，`9c9ff4b` 的峰值常驻内存（RSS）中位数保持一致。
4 种对象路径写法均为 **2.059 MiB**，4 种数组求和写法均为 **2.344 MiB**，
5 种使用索引的分组计数写法均为 **6.094 MiB**。

第 2、4、5 批中，13 种写法的耗时均达标。两种分组计数写法各超限一次，
随后各自的两次[复测](docs/ai-benchmarks.md#rechecks-and-raw-samples)均达标。
6 项通用对照的耗时最大增幅为 3.18%。下文分别将各项优化与各自的父提交构建进行比较。

### 宽汇总对象

在 256 条记录、每条输出 2,048 个字段的测试中，
[按输出位置查找聚合结果](docs/ai-benchmarks.md#wide-summary-objects)使重复计算长度的耗时
减少 77.59%，对不同字段求和的耗时减少 77.61%。直接读取 `.n` 的对照耗时增加 1.61%。
峰值 RSS 中位数均未变化。

两个源码构建的版本号均为 `0.14.0`。下表列出 Linux x86-64 上 7 次测量的中位数，
每格依次为**耗时（ms）/ 峰值 RSS（MiB）**。

| 列内容 | `24f93b4` | `357d112` |
|---|---:|---:|
| 重复计算长度 | 381.896 / 6.602 | 85.598 / 6.602 |
| 对不同字段求和 | 379.628 / 10.039 | 85.017 / 10.039 |
| 直接读取字段 | 100.101 / 4.066 | 101.716 / 4.066 |

### 逐项读取数组并求和

对普通 JSON 记录中数组元素的固定字段求和时，
[包含 #42 的源码构建](docs/ai-benchmarks.md#streaming-map-and-add)可以逐项读取数组。
前两个步骤用括号括起，或在 `add` 前插入一个 `.`，也能这样处理。
在包含 16,384 项、每项名称长 1 KiB 的数组上，这两种写法的峰值常驻内存（RSS）
从**约 26.61 MiB 降至 2.344 MiB**，耗时分别缩短了 20.19% 和 21.21%。
四种写法均返回 `16384`。

两个构建的版本号均为 `0.14.0`。下表列出 Linux x86-64 上 5 次测量的中位数，
每格依次为**耗时（ms）/ 峰值 RSS（MiB）**。

| 过滤器 | `547b82e` | [#42](https://github.com/Constantine3/rjaq/issues/42) |
|---|---:|---:|
| `.rows \| map(.n) \| add` | 11.133 / 2.344 | 10.999 / 2.344 |
| `(.rows \| map(.n)) \| add` | 13.969 / 26.609 | 11.149 / 2.344 |
| `.rows \| map(.n) \| . \| add` | 14.099 / 26.613 | 11.109 / 2.344 |
| `[.rows[].n] \| add` | 11.212 / 2.344 | 11.151 / 2.344 |

空数组仍返回 `null`，[读取字段时的错误](docs/ai-benchmarks.md#error-order-and-fallback)
仍优先于加法错误。在其他测试中，通用对照的耗时最大增幅为 1.03%，
直接分组计数的耗时增加了 4.03%。

### 统计不同分组的数量

对普通 JSON 输入使用 `-s` 时，[包含 #43 的源码构建](docs/ai-benchmarks.md#counting-distinct-groups)
可以只用键索引统计单个非可选字段的不同取值数。在 200,000 行输入上，五种写法均返回
`100000`。其中三种带恒等步骤（`.`）的写法，峰值常驻内存（RSS）从
**93.664–117.418 MiB 降至 6.094 MiB**，耗时缩短了 62.00%–82.99%。

两个构建的版本号均为 `0.14.0`。下表列出 Linux x86-64 上 5 次测量的中位数，
每格依次为**耗时（ms）/ 峰值 RSS（MiB）**。

| 过滤器 | `eb97104` | [#43](https://github.com/Constantine3/rjaq/issues/43) |
|---|---:|---:|
| `group_by(.call_id) \| length` | 41.021 / 6.090 | 40.906 / 6.094 |
| `group_by(.call_id) \| . \| length` | 107.322 / 93.664 | 39.745 / 6.094 |
| `(group_by(.call_id) \| length) \| .` | 105.921 / 93.664 | 40.252 / 6.094 |
| `group_by(.["call_id"]) \| length` | 41.693 / 6.090 | 40.348 / 6.094 |
| `group_by(. \| .call_id) \| length` | 236.649 / 117.418 | 40.251 / 6.094 |

指定 `--max-groups` 或 `--max-group-bytes` 时，上述三种带 `.` 的写法仍以状态码 2 退出。
需要[显式限制](docs/ai-benchmarks.md#explicit-group-limits)时，请用表中第一种或第四种写法。
六项通用对照的耗时增加了 0.52%–7.16%，普通求值器执行同一计数的耗时增加了 4.47%。

### 分组日志中的混合类型极值

执行 `group_by(.k) | map(max_by(.seq) | .n) | add` 且未设置分组预算时，
一个非整数结果最多影响 256 个分组的存储方式。在 400,000 个分组中，
无论是临时出现一个字符串，还是最终保留一个小数，峰值 RSS 都从 45.602
降至 17.895 MiB，**下降 60.76%**。每组都保留小数时，耗时增加 9.13%，
峰值 RSS 下降 8.89%。

这组[配对测量](docs/ai-benchmarks.md#mixed-winners-in-grouped-logs)
对比了计划集成时的基线源码树 `8160a54` 和应用 `dcbc24b` 后的源码树
`c1e8930`。两个构建的版本号均为 `0.15.0`，这项改动首次随 0.16.0 发布。
下表列出 Linux x86-64 上固定在 CPU 26 运行 7 次的中位数，
每格依次为**耗时（ms）/ 峰值 RSS（MiB）**。

| 取值 | `8160a54` | `c1e8930` |
|---|---:|---:|
| 纯整数 | 96.718 / 18.102 | 98.065 / 17.895 |
| 临时出现字符串 | 117.145 / 45.602 | 98.293 / 17.895 |
| 最终保留一个小数 | 117.545 / 45.602 | 108.382 / 17.895 |
| 首组提前出现字符串 | 113.602 / 39.602 | 98.197 / 17.914 |
| 全部为小数 | 149.846 / 39.395 | 163.527 / 35.891 |

早期改动 `aca8370` 在 `24f93b4` 上达标，但在 `8160a54` 上超过了两项耗时上限。
修正后，在 CPU 18、24 和 26 的低负载测量中，纯整数和密集小数场景的耗时
最多分别增加 2.38% 和 12.02%。报告还保留了首轮受干扰的测量和六项通用对照。

### 对可能缺失的计数求和

[包含 #63 的源码构建](docs/ai-benchmarks.md#summing-optional-counters)
对 JSONL 日志中的固定字段求和时，无需保留之前的记录。
用 `rjaq -nc 'reduce inputs as $r (0; . + ($r.n // 0))'` 处理 65,536 行时，
峰值常驻内存（RSS）从 **93.844 MiB 降至 4.602 MiB**，耗时缩短了 15.83%。
当前记录和累加器仍需放进内存。

两个构建的版本号均为 `0.14.0`。每行包含 1 KiB 的正文。下表列出 Linux x86-64 上
5 次测量的中位数，每格依次为**耗时（ms）/ 峰值 RSS（MiB）**。

| 输入行数 | `b1e407b` | [#63](https://github.com/Constantine3/rjaq/issues/63) |
|---:|---:|---:|
| 8,192 | 10.175 / 16.078 | 8.805 / 4.602 |
| 65,536 | 67.729 / 93.844 | 57.011 / 4.602 |

六项通用对照中，排序耗时增加了 1.77%，整数加法耗时增加了 2.18%。

### 带默认值的固定字段

对普通 JSON 记录，[包含 #25 的源码构建](docs/ai-benchmarks.md#fixed-fields-with-defaults)
用 `// 0` 或 `// empty` 读取固定字段时，无需在内存中保留提示词。
提示词为 64 MiB 时，两种写法的峰值常驻内存（RSS）均从
**66.312 MiB 降至 2.062 MiB**，耗时分别缩短了 48.80% 和 50.25%。
提示词增至 1 GiB 时，三种写法仍都返回 `314`，峰值 RSS 均低于 8 MiB。

两个构建的版本号均为 `0.14.0`。下表列出 Linux x86-64 上使用 64 MiB 提示词
测量 5 次的中位数，每格依次为**耗时（ms）/ 峰值 RSS（MiB）**。

| 过滤器 | `8ceeb6c` | [#25](https://github.com/Constantine3/rjaq/issues/25) |
|---|---:|---:|
| `.usage.total_tokens` | 20.894 / 2.062 | 20.382 / 2.062 |
| `.usage.total_tokens // 0` | 39.925 / 66.312 | 20.443 / 2.062 |
| `.usage.total_tokens // empty` | 40.649 / 66.312 | 20.224 / 2.062 |

提示词嵌套在对象内且大小为 32 MiB 时，直接读取字段的耗时增加了 1.65%。
[其他对照](docs/ai-benchmarks.md#fixed-fields-with-defaults)中，动态字段查询的耗时增幅最大，为 4.05%。

### 在 select 中读取嵌套字段

[包含 #50 的源码构建](docs/ai-benchmarks.md#nested-fields-in-select)先检查其他字段时，
也能跳过与 `.usage.total` 同级的 32 MiB 字符串。当 `.ok` 为 `true` 时，
第一项查询返回 `314`，第二项没有输出。两者仍会校验整条记录。

两个构建的版本号均为 `0.14.0`。下表列出 Linux x86-64 上 5 次测量的中位数，
每格依次为**耗时（ms）/ 峰值 RSS（MiB）**。

| 过滤器 | `d4bc18e` | [#50](https://github.com/Constantine3/rjaq/issues/50) |
|---|---:|---:|
| `select(.ok) \| .usage.total` | 19.920 / 34.312 | 11.100 / 2.066 |
| `select(.ok == false) \| .usage.total` | 20.148 / 34.312 | 10.926 / 2.066 |

通用对照中，`reduce inputs` 的耗时增幅最大，为 7.49%。
带括号的求和查询耗时增加了 3.24%。

### 固定对象路径

[包含 #41 的源码构建](docs/ai-benchmarks.md#fixed-object-paths)读取 `usage.total` 时，
无需在内存中保留同一对象内的 32 MiB 提示词。使用管道或括号时，峰值常驻内存（RSS）
从 **34.555 MiB 降至 2.305 MiB**。四种写法都返回 `314`。
这一优化适用于普通 JSON 记录中仅含非可选字符串键的路径。

两个构建的版本号均为 `0.14.0`。下表列出 Linux x86-64 上 5 次测量的中位数，
每格依次为**耗时（ms）/ 峰值 RSS（MiB）**。

| 过滤器 | `de9f908` | [#41](https://github.com/Constantine3/rjaq/issues/41) |
|---|---:|---:|
| `.usage.total` | 11.910 / 2.305 | 11.863 / 2.305 |
| `.usage \| .total` | 21.780 / 34.555 | 11.780 / 2.305 |
| `(.usage).total` | 21.631 / 34.555 | 12.011 / 2.305 |
| `.usage["total"]` | 11.962 / 2.305 | 11.548 / 2.305 |

[其他测试](docs/ai-benchmarks.md#fixed-object-paths)中，耗时增幅最大的两项是
整数加法和带恒等步骤的分组计数，分别增加了 2.34% 和 5.14%。

### 物化数组 map 中的字面量字段

输入为 20,000 行时，`.x.y` 和 `.x["y"]` 现在可以跨行复用同一输出布局。
[两轮复测](docs/ai-benchmarks.md#literal-fields-in-materialized-map)中，
括号写法的耗时最多为点写法的 1.015 倍。首次测试期间负载发生变化，
16 列时该比值达到 1.582 倍。三轮测试中，复制、动态查找和更新的
峰值 RSS 均从 2.066 升至 2.355 MiB。

两个构建都报告 `0.14.0`。下表是 Linux x86-64 上最后一次测试中
7 轮的中位数，单位为**毫秒 / 峰值 RSS（MiB）**。

| 列数与查找方式 | `24f93b4` | `7725dbc` |
|---|---:|---:|
| 16 `.x.y` | 33.092 / 40.895 | 29.626 / 40.961 |
| 16 `.x["y"]` | 218.584 / 58.273 | 29.145 / 40.961 |
| 32 `.x.y` | 62.395 / 67.695 | 45.147 / 67.758 |
| 32 `.x["y"]` | 493.660 / 101.879 | 45.268 / 67.703 |
| 33 `.x.y` | 172.299 / 143.762 | 46.838 / 71.582 |
| 33 `.x["y"]` | 546.472 / 143.184 | 46.760 / 71.582 |
| 64 `.x.y` | 293.364 / 213.242 | 74.299 / 116.922 |
| 64 `.x["y"]` | 1522.095 / 282.602 | 74.110 / 117.008 |

### 0.12.0 的历史结果

使用 `-s --max-group-bytes 1048576` 时，rjaq 0.12.0 可以按运行汇总
[重试](examples/ai/trace-latest.jq)，逐条轨迹汇总
[OpenTelemetry 追踪区段](examples/ai/otel.jq)，原有过滤器无需改动。
在 [2,048 条轨迹](docs/ai-benchmarks.md#trace-count-and-trace-size)上，
两项查询的峰值常驻内存（RSS）均低于 **6 MiB**。下表取 Linux x86-64 上
3 次测量的峰值 RSS 中位数，并列出临时文件写入量的变化。

| 查询 | 0.11.0 | 0.12.0 | Δ `spill_bytes` |
|---|---:|---:|---:|
| 重试汇总 | 58.75 MiB | 4.82 MiB | +14.5% |
| 追踪区段关联 | 40.19 MiB | 5.82 MiB | +11.7% |

各分组缓冲区共享 1 MiB 预算。求值器仍需保留当前组和组内数组，
单条轨迹很大时，RSS 仍会增长。

[单独对比两个版本](docs/ai-benchmarks.md#two-binary-comparison)时，
5 次测量的结果显示，嵌套去重计数、嵌套数组和同组多项统计的耗时分别
**降低了 27.7%、30.9% 和 21.2%**。输出对象、流水线归约和二次分组的耗时
分别增加了 8.0%、12.2% 和 10.7%。

### 0.14.0 发布版基准

<!-- release-benchmark: historical -->
以下数据来自 [rjaq 0.14.0](docs/benchmarks/v0.14.0.jsonl) 的 Linux x86-64 发布包。
上面的源码构建即使显示相同版本号，也使用了不同的可执行文件。
[发布版对比表](docs/ai-benchmarks.md#stable-releases)涵盖 45 项查询。
[原始日志说明](docs/ai-benchmarks.md#measurement-log)列出各组样本、程序摘要和 CPU 分配。

在 [2,048 条轨迹](docs/ai-benchmarks.md#trace-scaling)上，rjaq
使用 `-s --max-group-bytes 1048576` 执行以下两项查询，峰值常驻内存（RSS）均低于 **6 MiB**。
耗时和峰值 RSS 取 Linux x86-64 上 3 次测量的中位数。
另加 `--group-stats` 单独测量临时文件写入量。

| 查询 | ms | RSS (MiB) | `spill_bytes` |
|---|---:|---:|---:|
| [重试汇总](examples/ai/trace-latest.jq) | 1,328.27 | 4.82 | 113,651,401 |
| [OpenTelemetry 追踪区段关联](examples/ai/otel.jq) | 505.71 | 5.82 | 43,475,106 |

各分组缓冲区共享 1 MiB 预算。rjaq 每次只处理一组数据，重试按运行分组，区段关联按轨迹分组。
单个分组及其组内数组较大时，RSS 仍会增长。

[分组与输出测试](docs/ai-benchmarks.md#nested-groups-and-output)中，rjaq 沿用相同的预算，
jq 和 jaq 使用默认设置。下图取 5 次测量的中位数。
与 0.13.0 相比，嵌套去重计数在四个程序的对比中变慢，在只测两个版本时变快。
另见[磁盘溢写](docs/ai-benchmarks.md#disk-spill)和 [1 GiB 字符串测试](docs/ai-benchmarks.md#single-1-gib-string)。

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

## 参与贡献与许可

请先阅读[贡献指南](CONTRIBUTING.zh-CN.md)和[社区行为准则](CODE_OF_CONDUCT.md)。
可以用简短的模拟数据[报告缺陷或兼容性差异](https://github.com/Constantine3/rjaq/issues/new/choose)。
安全问题请[私下报告](SECURITY.md)。

[每个拉取请求](.github/workflows/ci.yml)都会构建 rjaq、核对证明，并运行原生测试、命令行测试和差分测试。
本地运行方法见[使用指南](docs/guide.zh-CN.md)。

rjaq 采用 [MIT 许可证](LICENSE)。Rattle 标准库和上游测试材料保留[各自的许可条款](THIRD_PARTY_NOTICES.md)。
