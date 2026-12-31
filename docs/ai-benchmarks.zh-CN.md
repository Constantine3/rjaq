# 用 AI 日志测量 rjaq 性能

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq 首页">](../README.zh-CN.md)

[English](ai-benchmarks.md) | 简体中文

[使用指南](guide.zh-CN.md) · [完整对比](stable-comparison.zh-CN.md) · [历史结果](#历史稳定版) · [复现对比](#复现对比)

本页记录以往的 Linux x86-64 构建处理智能体轨迹、token 用量和工具调用的表现。发行版测量日志截至 2026-12-23。
各专题注明构建、退化、失败和排除项。短任务耗时包含进程启动，会受主机负载影响。

[升级对照与工具选择](benchmark-history/upgrades-and-tools.zh-CN.md) · [轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md) · [分组、溢写与限制](benchmark-history/grouping-and-spill.zh-CN.md)

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md) · [嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md) · [路径、默认值与投影](benchmark-history/paths-and-projections.zh-CN.md)

[事件路径与子树裁剪](benchmark-history/event-paths.zh-CN.md) · [分组与条件求和](benchmark-history/grouped-and-filtered-sums.zh-CN.md) · [下标汇总与筛选](benchmark-history/indexed-summaries-and-selection.zh-CN.md)

[重复键计数与溢写](benchmark-history/repeated-counts.zh-CN.md) · [数组长度求和](benchmark-history/slurped-lengths.zh-CN.md) · [分隔文本列](benchmark-history/delimited-projection.zh-CN.md)

[双构建测量](benchmark-history/paired-builds.zh-CN.md) · [YAML 文档边界](benchmark-history/yaml-stream.zh-CN.md) · [复现历史对比](benchmark-history/reproduction.zh-CN.md)

## 分组与投影查询的升级对照

[升级对照与工具选择](benchmark-history/upgrades-and-tools.zh-CN.md#分组与投影查询的升级对照)

## 选择对照工具

[升级对照与工具选择](benchmark-history/upgrades-and-tools.zh-CN.md#选择对照工具)

### 原始行状态的完整对比

[升级对照与工具选择](benchmark-history/upgrades-and-tools.zh-CN.md#原始行状态的完整对比)

### 未计时的设计示例

[升级对照与工具选择](benchmark-history/upgrades-and-tools.zh-CN.md#未计时的设计示例)

### 宽整数除法

[升级对照与工具选择](benchmark-history/upgrades-and-tools.zh-CN.md#宽整数除法)

## 复现对比

[对照工具、命令与测量条件](benchmark-history/reproduction.zh-CN.md#复现对比)

### 测量记录

[rjaq 0.14.0](benchmarks/v0.14.0.jsonl) 的历史对比日志 SHA-256 摘要为
`5df7fc84d928942bd585f26525aba36b9154f7b624ca1e650a435b09a1732416`。
日志保留[原始字节](https://github.com/Constantine3/rjaq/blob/5eeb86c5cc68dd8dec1fc61529e10beef377a62a/docs/benchmarks/v0.14.0.jsonl)。
252 条成功记录含 1,676 个计时样本，另有三条记录了 jq 错误，未计时。
[发布验证归档](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0)有自己的样本。
各专题另行标明用于对比的源码构建，即使它们显示相同版本号。

| 套件 | CPU | 行数 | 每个成功用例的实测次数 |
|---|---:|---:|---:|
| `public` | 24 | 12 | 5 |
| `results` | 26 | 133 | 9 |
| `budgets` | 22 | 28 | 5 |
| `trace-scale` | 18 | 24 | 3 |
| `summary-scale` | 12 | 18 | 3 |
| `large` | 20 | 10 | 5 |
| `control-budgets` | 18 | 14 | 5 |
| `scale` | 16 | 16 | 3 |

要生成可比的日志，请将各条命令的 JSONL 分别保存。
每条记录都要标明所属 `suite` 和传给 `taskset` 的逻辑 `cpu`。
保留 `bench-ai.py` 提供的 `program` 角色和 `version`。
对于 `group_scale.py`，每轮按实际选用的可执行文件及其 `--version` 输出记录这两个字段。
用 `sha256sum` 对该可执行文件求摘要并填入 `sha256`，再按上表顺序拼接各套件的数据。
保留每个样本、分组统计和失败记录。

| 角色 | 版本 | 可执行文件 SHA-256 |
|---|---|---|
| `rjaq` | 0.14.0 | `adf93445e3bbd8c0fdf93149fb9f9697c3de8fb75c280be3682f359cda634cef` |
| `before` | 0.13.0 | `8d97ddf6cbfd3707ad3c9e4512f7750de8065d6d1f7e58e097972eda521aab9e` |
| `jq` | 1.8.2 | `b1c22172dd303f3be49e935aa56aa48a8b7a46e0bc838b4997d3bb451495870f` |
| `jaq` | 3.2.0 | `6582748a780154f2db96856bf97a075bb38357769d3462c8ab8dfc514cb415e0` |

## 公开数据

[SWE-smith 与 BFCL 的输入和过滤器](benchmark-history/reproduction.zh-CN.md#公开数据)

## 历史稳定版

下表和图表均为历史测量。新一轮测试见[完整对比](stable-comparison.zh-CN.md)。

每格依次列出**实际耗时（ms）和峰值常驻内存（MiB）**，两项均越低越好。
预热一次后，分别计算两个指标的中位数。

- 前三行是公开数据集上的五次测量。
- 接下来的 35 行使用合成输入和默认设置，各测量九次。
- 最后七行是[嵌套分组与输出](#嵌套分组与输出)的五次测量。
  两个 rjaq 发行版都使用 `--max-group-bytes 1048576`，jq 和 jaq 使用默认设置。
- [轨迹规模测试](#轨迹规模)对重试、OpenTelemetry span、token 用量和 MCP 汇总采用同一预算。
- 破折号表示工具不支持相应的过滤器或选项。[溢写到磁盘](#溢写到磁盘)和[单个 1 GiB 字符串](#单个-1-gib-字符串)另有测试。

图表用陶土色突出 rjaq，用暖灰色表示 jq 和 jaq。
对公开数据集，每项任务的每个指标都有独立刻度，以便看清较小的 BFCL 结果。
其余图表的各项任务共用每列上方标出的范围。图中数值均为中位数。

[图表生成器](../scripts/benchmark_charts.py)从英文版的对应表格中选取 25 行绘图，并将历史数值同步到中文版的表格。
依次运行 `python3 scripts/benchmark_charts.py` 和 `python3 scripts/check-readmes.py`，核对两份报告。

![公开数据集](public-benchmarks.zh-CN.svg)

![轨迹筛选与 span 关联](trace-benchmarks.zh-CN.svg)

![调用快照分组](group-benchmarks.zh-CN.svg)

![模型上下文与工具使用](ai-benchmarks.zh-CN.svg)

![分组预算与输出](budget-benchmarks.zh-CN.svg)

| 负载 | rjaq 0.14.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| 统计 3,013 条 SWE-smith 轨迹中的消息数 | 579.06 / 10.23 | 2315.29 / 593.00 | 1065.04 / 816.41 |
| 按模型汇总 SWE-smith 结果 | 356.54 / 2.32 | 2324.62 / 593.25 | 1098.67 / 816.89 |
| 统计 200 项 BFCL 任务的对话轮次 | 2.73 / 2.32 | 6.64 / 4.50 | 5.85 / 12.52 |
| 统计 100,000 次调用中的错误 | 37.80 / 2.32 | 372.48 / 114.77 | 255.07 / 140.55 |
| 汇总 8,192 条消息中助手使用的 token | 57.76 / 2.32 | 373.18 / 71.25 | 114.29 / 80.33 |
| 读取消息数和最终 token 数 | 30.12 / 2.32 | 350.63 / 71.00 | 111.94 / 80.57 |
| 读取 4 项上下文统计值 | 23.44 / 2.32 | 340.61 / 71.00 | 103.48 / 82.53 |
| 按状态统计调用数 | 40.90 / 2.32 | 472.13 / 127.02 | 215.13 / 160.79 |
| 汇总 5,000 次运行 | 50.49 / 5.07 | 550.51 / 127.03 | 406.58 / 152.64 |
| 对 32,768 条事件中的重试去重 | 35.98 / 6.81 | 301.25 / 50.04 | 270.18 / 72.81 |
| 读取最终 token 数 | 22.62 / 2.32 | 332.45 / 71.00 | 96.38 / 80.30 |
| 读取最后一个角色 | 22.64 / 2.28 | 333.83 / 71.00 | 96.02 / 80.29 |
| 用 `--stream` 读取 token 数 | 43.02 / 2.32 | 330.85 / 2.25 | — |
| 跳过 64 MiB 的提示词 | 56.77 / 2.32 | 351.43 / 130.25 | 170.83 / 152.33 |
| 用 `--stream` 跳过一个 64 MiB 字符串后读取 token 数 | 26.81 / 2.28 | 337.08 / 130.25 | — |
| 计算 64 MiB 提示词的长度 | 21.05 / 2.32 | 406.93 / 130.25 | 92.42 / 152.54 |
| 统计 8,192 条消息 | 22.30 / 2.32 | 330.53 / 71.00 | 95.42 / 80.54 |
| 用 `map` 和 `add` 汇总 token | 23.54 / 2.32 | 357.29 / 71.25 | 104.46 / 80.32 |
| 用 `sum` 汇总 token | 23.96 / 2.32 | — | — |
| 用 `reduce` 汇总 token | 23.80 / 2.32 | 334.45 / 71.00 | 100.46 / 82.37 |
| 统计 100,000 条 JSONL 记录 | 46.15 / 2.32 | 328.77 / 114.76 | 160.59 / 140.54 |
| 用 `reduce` 汇总工具耗时 | 50.94 / 2.32 | 356.50 / 114.76 | 215.67 / 142.32 |
| 筛选失败的工具调用 | 38.35 / 2.03 | 254.42 / 2.25 | 238.41 / 12.30 |
| 按状态和耗时筛选工具调用 | 42.09 / 2.03 | 258.83 / 2.25 | 251.74 / 12.30 |
| 用 `--stream-errors` 查找 JSONL 错误 | 3.82 / 2.28 | 20.71 / 2.25 | — |
| 用 `--stream` 统计 64 MiB 字符串的字符数 | 21.07 / 2.28 | 408.11 / 130.25 | — |
| 跳过 64 MiB 字符串后匹配路径末尾分量 | 19.54 / 2.28 | 327.20 / 130.25 | — |
| 对 100,000 个不同的调用 ID 分组 | 51.32 / 15.07 | 578.59 / 147.27 | 466.91 / 156.79 |
| 处理 18,432 条乱序快照 | 29.02 / 7.77 | 258.61 / 42.04 | 182.40 / 60.83 |
| 汇总 1,536 轮对话中的 token 用量 | 17.53 / 7.09 | 123.00 / 28.50 | 86.45 / 44.63 |
| 查找 128 条轨迹中的 span 关联和缺失的父级 | 15.46 / 5.07 | 134.11 / 30.50 | 85.36 / 46.78 |
| 测量 4,096 次 MCP 工具调用尝试 | 26.15 / 9.70 | 225.46 / 48.47 | 148.72 / 64.81 |
| 汇总 200,000 个有序调用 ID 的最新 token 数 | 82.86 / 7.32 | 1204.49 / 337.42 | 826.40 / 268.80 |
| 汇总 200,000 个乱序调用 ID 的最新 token 数 | 131.51 / 15.32 | 2601.19 / 341.17 | 1307.74 / 270.65 |
| 统计 200,000 个乱序调用 ID 中不同 ID 的数量 | 95.69 / 12.07 | 2055.50 / 341.16 | 691.76 / 264.81 |
| 汇总 100,000 个稀疏调用 ID 的最新 token 数 | 63.90 / 9.07 | 1202.96 / 173.58 | 624.36 / 138.79 |
| 汇总 100,000 个字符串调用 ID 的最新 token 数 | 84.86 / 12.32 | 1167.88 / 170.53 | 768.89 / 166.83 |
| 汇总 100,000 对运行 ID 和调用 ID 的最新 token 数 | 129.03 / 23.39 | 1661.37 / 201.50 | 875.28 / 216.80 |
| 统计两个嵌套分组中不同 ID 的数量 | 392.83 / 3.82 | 2841.00 / 321.46 | 1072.51 / 274.80 |
| 输出 200,000 个最新的调用对象 | 329.51 / 3.82 | 3142.87 / 408.37 | 1904.15 / 268.81 |
| 输出两个各含 200,000 个计数的嵌套数组 | 400.72 / 4.32 | 3265.19 / 350.52 | 1149.00 / 274.64 |
| 投影 200,000 个调用对象后汇总 token | 313.03 / 3.82 | 2905.84 / 412.37 | 1860.01 / 268.64 |
| 按最新 token 数对 200,000 次调用再次分组 | 278.49 / 3.82 | 3137.52 / 341.17 | 1299.56 / 270.62 |
| 把 2,048 个响应分片拼接成一个 16 MiB 字符串 | 50.83 / 9.69 | 236.99 / 43.00 | 45.02 / 64.78 |
| 计算三项嵌套统计并输出 token 数组 | 632.46 / 6.07 | 5399.19 / 350.53 | 1924.68 / 280.65 |

## 轨迹规模

[轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md#轨迹规模)

## 相较 rjaq 0.11.0 的变化

[轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md#相较-rjaq-0110-的变化)

### 两个程序的对比

[轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md#两个程序的对比)

### 轨迹数量和大小

[轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md#轨迹数量和大小)

## 按固定对象路径分组求和

[分组与条件求和](benchmark-history/grouped-and-filtered-sums.zh-CN.md#按固定对象路径分组求和)

### 复现按固定对象路径分组求和

[分组与条件求和](benchmark-history/grouped-and-filtered-sums.zh-CN.md#复现按固定对象路径分组求和)

## 嵌套分组与轨迹关联

[轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md#嵌套分组与轨迹关联)

### 重试和 span 关联的规模测试

[轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md#重试和-span-关联的规模测试)

## 流式汇总与重复分组

[轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md#流式汇总与重复分组)

### 两个 rjaq 版本的独立运行

[轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md#两个-rjaq-版本的独立运行)

## 测试数据与过滤器

[轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md#测试数据与过滤器)

### 乱序和高基数轨迹

[轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md#乱序和高基数轨迹)

### 对调用快照分组

[轨迹规模与关联](benchmark-history/traces-and-joins.zh-CN.md#对调用快照分组)

## 嵌套分组与输出

[分组、溢写与限制](benchmark-history/grouping-and-spill.zh-CN.md#嵌套分组与输出)

## 溢写到磁盘

[分组、溢写与限制](benchmark-history/grouping-and-spill.zh-CN.md#溢写到磁盘)

## 输入规划器集成

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#输入规划器集成)

### 同一构建的结果

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#同一构建的结果)

### 复核与原始样本

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#复核与原始样本)

### 检查范围

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#检查范围)

### 复现规划器对比

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#复现规划器对比)

## 带下标汇总的标量默认值

[下标汇总与筛选](benchmark-history/indexed-summaries-and-selection.zh-CN.md#带下标汇总的标量默认值)

### 同时保留数组和下标默认值

[下标汇总与筛选](benchmark-history/indexed-summaries-and-selection.zh-CN.md#同时保留数组和下标默认值)

### 最初的单字段对比

[下标汇总与筛选](benchmark-history/indexed-summaries-and-selection.zh-CN.md#最初的单字段对比)

### 复现带下标汇总的标量默认值

[下标汇总与筛选](benchmark-history/indexed-summaries-and-selection.zh-CN.md#复现带下标汇总的标量默认值)

## 宽汇总对象

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#宽汇总对象)

## 流式执行 map 和 add

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#流式执行-map-和-add)

### 错误顺序与回退

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#错误顺序与回退)

## 统计不同分组数

[分组、溢写与限制](benchmark-history/grouping-and-spill.zh-CN.md#统计不同分组数)

### 显式分组限制

[分组、溢写与限制](benchmark-history/grouping-and-spill.zh-CN.md#显式分组限制)

## 分组日志中混合类型的胜出记录

[分组、溢写与限制](benchmark-history/grouping-and-spill.zh-CN.md#分组日志中混合类型的胜出记录)

### 在 #93 和 #98 后计划集成的改动

[分组、溢写与限制](benchmark-history/grouping-and-spill.zh-CN.md#在-93-和-98-后计划集成的改动)

#### 计划采用的父提交上的结果

[分组、溢写与限制](benchmark-history/grouping-and-spill.zh-CN.md#计划采用的父提交上的结果)

#### 重复测试与对照

[分组、溢写与限制](benchmark-history/grouping-and-spill.zh-CN.md#重复测试与对照)

#### 复现集成对比

[分组、溢写与限制](benchmark-history/grouping-and-spill.zh-CN.md#复现集成对比)

### 基于 `24f93b4` 的原始独立对比

[分组、溢写与限制](benchmark-history/grouping-and-spill.zh-CN.md#基于-24f93b4-的原始独立对比)

## 筛选后对嵌套字段求和

[分组与条件求和](benchmark-history/grouped-and-filtered-sums.zh-CN.md#筛选后对嵌套字段求和)

### 复现筛选后对嵌套字段求和

[分组与条件求和](benchmark-history/grouped-and-filtered-sums.zh-CN.md#复现筛选后对嵌套字段求和)

## 对嵌套计数器求和

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#对嵌套计数器求和)

### 嵌套计数器的测量结果

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#嵌套计数器的测量结果)

### 已有对照和非零默认值

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#已有对照和非零默认值)

### 复现嵌套求和

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#复现嵌套求和)

### 已发布工具对嵌套计数器的处理

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#已发布工具对嵌套计数器的处理)

## 对可选计数器求和

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#对可选计数器求和)

### 累加时何时可以释放每条记录

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#累加时何时可以释放每条记录)

### 输入累加的测量与对照

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#输入累加的测量与对照)

## 流式执行带默认值的整批读取求和

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#流式执行带默认值的整批读取求和)

### 开发构建与对照

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#开发构建与对照)

### 已发布工具执行同一 JSONL 任务的表现

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#已发布工具执行同一-jsonl-任务的表现)

### 复现整批读取求和测量

[嵌套计数与累加](benchmark-history/sums-and-folds.zh-CN.md#复现整批读取求和测量)

## 事件路径中的有符号分量

[事件路径与子树裁剪](benchmark-history/event-paths.zh-CN.md#事件路径中的有符号分量)

### 复现事件测量

[事件路径与子树裁剪](benchmark-history/event-paths.zh-CN.md#复现事件测量)

### 其他读取工具对事件路径的处理

[事件路径与子树裁剪](benchmark-history/event-paths.zh-CN.md#其他读取工具对事件路径的处理)

## [带默认值的下标路径](benchmark-history/paths-and-projections.zh-CN.md#带默认值的下标路径)

### 复现下标路径测量

[路径、默认值与投影](benchmark-history/paths-and-projections.zh-CN.md#复现下标路径测量)

### 其他读取工具对下标路径的处理

[路径、默认值与投影](benchmark-history/paths-and-projections.zh-CN.md#其他读取工具对下标路径的处理)

## 带默认值的固定字段

[路径、默认值与投影](benchmark-history/paths-and-projections.zh-CN.md#带默认值的固定字段)

## 裁剪不相交的事件子树

[事件路径与子树裁剪](benchmark-history/event-paths.zh-CN.md#裁剪不相交的事件子树)

### 开发构建

[事件路径与子树裁剪](benchmark-history/event-paths.zh-CN.md#开发构建)

### 复现子树测量

[事件路径与子树裁剪](benchmark-history/event-paths.zh-CN.md#复现子树测量)

### 其他读取工具执行子树任务的表现

[事件路径与子树裁剪](benchmark-history/event-paths.zh-CN.md#其他读取工具执行子树任务的表现)

## 在 select 后读取固定数组下标

[下标汇总与筛选](benchmark-history/indexed-summaries-and-selection.zh-CN.md#在-select-后读取固定数组下标)

### 复现在 select 后读取固定数组下标

[下标汇总与筛选](benchmark-history/indexed-summaries-and-selection.zh-CN.md#复现在-select-后读取固定数组下标)

## select 中的嵌套字段

[路径、默认值与投影](benchmark-history/paths-and-projections.zh-CN.md#select-中的嵌套字段)

## 固定对象路径

[路径、默认值与投影](benchmark-history/paths-and-projections.zh-CN.md#固定对象路径)

## 用 map 读取已物化数组的字面字段

[路径、默认值与投影](benchmark-history/paths-and-projections.zh-CN.md#用-map-读取已物化数组的字面字段)

### 第 1 批投影

[路径、默认值与投影](benchmark-history/paths-and-projections.zh-CN.md#第-1-批投影)

### 第 2 批投影

[路径、默认值与投影](benchmark-history/paths-and-projections.zh-CN.md#第-2-批投影)

### 第 3 批投影

[路径、默认值与投影](benchmark-history/paths-and-projections.zh-CN.md#第-3-批投影)

### 复现列测量

[路径、默认值与投影](benchmark-history/paths-and-projections.zh-CN.md#复现列测量)

## 单个 1 GiB 字符串

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#单个-1-gib-字符串)

## 查找时区转换时刻

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#查找时区转换时刻)

## 检查键和下标是否存在

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#检查键和下标是否存在)

## 内存与兼容性限制

[规划、汇总与内存](benchmark-history/planning-and-memory.zh-CN.md#内存与兼容性限制)

## 基于 bd1c4a1 的智能体命令行集成

[升级对照与工具选择](benchmark-history/upgrades-and-tools.zh-CN.md#基于-bd1c4a1-的智能体命令行集成)

### 功能检查

[升级对照与工具选择](benchmark-history/upgrades-and-tools.zh-CN.md#功能检查)

### 耗时与内存

[升级对照与工具选择](benchmark-history/upgrades-and-tools.zh-CN.md#耗时与内存)

## [受限分组预算下的重复键计数](benchmark-history/repeated-counts.zh-CN.md#受限分组预算下的重复键计数)

## [宽记录中的数组长度求和](benchmark-history/slurped-lengths.zh-CN.md#宽记录中的数组长度求和)

## [跳过宽大的 CSV 和 TSV 字段](benchmark-history/delimited-projection.zh-CN.md#跳过宽大的-csv-和-tsv-字段)

## 请求 JSON 工作线程

2026-12-31，在四个逻辑 CPU 上用同一个候选程序读取一个包含 32,768 条记录的 JSONL 文件。
使用 [`--threads 4`](guide.zh-CN.md#为单个-json-文件请求工作线程) 后，`.n` 的耗时从默认的
52.01 毫秒降至 35.34 毫秒，首条完整结果的延迟从 2.73 毫秒增至 3.22 毫秒，
峰值 RSS 从 2,684 KiB 增至 3,204 KiB。每 32 条选出一条时，耗时从 22.57 毫秒增至 32.40 毫秒。
以上均为预热一次后测量五次的中位数。默认仍串行执行。

[回放指南](../tests/jsonl_order.zh-CN.md)给出测量方法和同类工具对比。
[构建与夹具](benchmarks/jsonl-threads/manifest.json)和[原始记录](benchmarks/jsonl-threads/samples.jsonl)
涵盖 1、2、4、8 个 CPU 上的文件和管道输入。[调度检查](benchmarks/jsonl-threads/dispatch.json)
单独统计实际启动的线程数。[升级报告](benchmarks/jsonl-threads/upgrade.json)记录新选项。
比较命令前，请结合[同类工具的结果](benchmarks/jsonl-threads/peers/summary.json)
检查[错误输入的处理](benchmarks/jsonl-threads/peers/invalid.json)。

## 按序输出的 JSONL 工作线程计时

2026-12-31，内部测试程序用 `.n` 处理 32,768 条记录，四个工作线程的耗时
从串行的 43.56 毫秒降至 32.49 毫秒。首条完整结果的延迟从 1.80 毫秒增至
2.25 毫秒，峰值 RSS 从 2.75 MiB 增至 3.13 MiB。筛选少数记录时，
耗时也从 20.58 毫秒增至 23.53 毫秒。以上中位数包含启动开销。
当时的公开命令行程序按串行方式执行。

[回放指南](../tests/jsonl_order.zh-CN.md)末尾的“内部 JSONL 工作线程”一节
给出了两个开发构建和正式版的完整结果。可核对[构建与工具调研](benchmarks/jsonl-workers/evidence.json)、
[工作线程活动](benchmarks/jsonl-workers/controls.json)、
[兼容性探测](benchmarks/jsonl-workers/probes.jsonl)和
[全部六轮测量](benchmarks/jsonl-workers/samples.jsonl)。

## [对比长日志内存和落盘](benchmark-history/paired-builds.zh-CN.md#对比长日志内存和落盘)

## [统计 CSV 和 TSV 记录的字节数](benchmark-history/delimited-projection.zh-CN.md#统计-csv-和-tsv-记录的字节数)

## [在输入结束前读取 YAML](benchmark-history/yaml-stream.zh-CN.md#在输入结束前读取-yaml)

## [受限分组预算下的条件计数](benchmark-history/repeated-counts.zh-CN.md#受限分组预算下的条件计数)

## [为条件计数留出分组空间](benchmark-history/repeated-counts.zh-CN.md#为条件计数留出分组空间)
