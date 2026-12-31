# 性能对比

[English](stable-comparison.md) | 简体中文

## 首条响应与整批完成时间

**稳定版 · 2026-12-31** · 7 个工具使用相同参数，各运行 100 次。以 rjaq 为例，`rjaq -c .usage.total_tokens < events.jsonl`，从 40,000 条 JSONL 记录中提取词元数。每个工具先预热一次，每轮随机排序、串行运行，使用默认缓冲。

![七种命令行工具首条响应和整批耗时的中位数与 P95](benchmark-latency.zh-CN.svg)

从启动进程前开始计时，读取端收到输出管道中的第一个换行符时记下首条延迟，读完两个输出流并等待进程退出后记下整批耗时。每次都核对完整输出、空标准错误和成功退出码。P50 是中位数，P95 取升序第 95 项。

左图的大标记表示中位数，虚线表示帕累托前沿。阴影区内的点在两项指标上都落后于至少一种工具。右图的竖线和倒三角分别标出首条响应延迟的 P50 和 P95。

每个浅色点代表一次 `regular` 正式测量，所有点都参与统计。第 0 轮预热和 `pause` 组单独保留。两次实验的计时方式、输出去向和 jaq 构建不同，请在各图内比较。

[延迟实验条件和程序标识](benchmarks/latency-2026-12-31/manifest.json) · [逐次测量记录](benchmarks/latency-2026-12-31/samples.jsonl)

## 五项任务的耗时和内存

**稳定版 · 2026-12-30** · Linux x86-64 · 8 个可用核心 · AMD EPYC

每项先预热一次，耗时和峰值常驻内存分别取中位数。仅统计输出通过校验的工具。相同命令和原生等价查询分开列出，请在各组内比较。

每列使用相同命令，文件重定向到标准输入。单元格显示 5 次测量的中位数。下划线标出各列最小值，颜色按对数刻度表示相对该值的倍数。输出不符或执行失败的结果不参与排名。

![五项任务的整批耗时与峰值常驻内存中位数](benchmark-workloads.zh-CN.svg)

[测量条件](benchmarks/stable.json) · [程序和命令](benchmarks/stable-tools.json) · [全部样本和失败记录](benchmarks/stable.jsonl)

按任务展开各组，查看命令、所有结果和排除原因。分布图只绘制已核验的结果，圆点为中位数，线段为最小值至最大值，横轴使用对数刻度。

用同一条命令从标准输入按模型汇总 SWE-smith 记录，qj 耗时中位数为 312.33 ms，rjaq 为 359.15 ms。通过文件名读取时，另测一组 rjaq 作为对照。

分组时，yq 先提取 `model` 和 `resolved`。qq 用 JSON 模式一次读入全部记录，避开 JSONL 模式的长行限制。DuckDB 和 Polars 直接读取文件，计时包括查询和输出。qsv 和 dsq 按各自的输出格式单独核验字节和顺序。

统计总数时，dasel 和 jp 的命令要先把多条记录转成一个数组，转换后的结果未纳入对比。jql 返回各行的索引，jj 返回各行的长度。按模型分组时，jg 提取了分组所需的字段。这三项都还需要另行汇总。

logq 直接读文件。sq 从标准输入读 JSONL 时会丢弃数组，因而无法统计消息数和对话轮数。jdx 只测长记录，整数用 YAML 标量输出以保留行尾换行符。对照小样中，jdx 的通配符返回整个数组，无法逐条提取所需的值。

## 统计 SWE-smith 消息数

3,013 条记录 · 369,037,209 字节

<details><summary>相同命令 · 文件重定向到标准输入 · 8 核 · 7/7 项通过</summary>

```sh
rjaq -c -s 'map(.messages | length) | add' < traces.jsonl
```

[5 次测量的耗时与内存分布图](stable-swe-messages-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 358.67 | 2.60 | 输出完全一致 |
| jq | 2240.00 | 593.00 | 输出完全一致 |
| jaq | 1058.69 | 816.42 | 输出完全一致 |
| gojq | 1945.85 | 629.53 | 输出完全一致 |
| qj | 311.92 | 504.21 | 输出完全一致 |
| sjq | 1246.35 | 1422.06 | 输出完全一致 |
| zq | 593.60 | 733.75 | 输出完全一致 |

</details>

<details><summary>原生等价查询 · 文件路径 · 8 核 · 18/23 项通过</summary>

```sh
rjaq -c -s 'map(.messages | length) | add' traces.jsonl
```

[5 次测量的耗时与内存分布图](stable-swe-messages-native-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 350.50 | 2.60 | 输出完全一致 |
| dsq | 30135.98 | 2194.71 | 已核验原生输出格式 |
| DuckDB 1 线程 | 1256.54 | 298.06 | 设定 threads=1 后输出一致 |
| DuckDB 2 线程 | 935.82 | 344.61 | 设定 threads=2 后输出一致 |
| DuckDB 8 线程 | 690.33 | 781.25 | 设定 threads=8 后输出一致 |
| fq | 4816.20 | 3121.09 | 输出完全一致 |
| fx | 3907.60 | 2537.88 | 输出完全一致 |
| jdx | — | — | 已排除 · 无等价查询 |
| jello | 997.92 | 25.98 | 输出完全一致 |
| jg | 1152.14 | 3.08 | 输出完全一致 |
| jj | — | — | 已排除 · 无等价查询 |
| jp | — | — | 已排除 · 需要单独转换 |
| jql | — | — | 已排除 · 无等价查询 |
| jsift | — | — | 结果不符 · 输出字节不符 |
| logq | 2696.95 | 526.34 | 输出完全一致 |
| mlr | 3232.39 | 698.32 | 输出完全一致 |
| polars | 386.22 | 474.46 | 输出完全一致 |
| qq | 18851.75 | 1286.16 | 输出完全一致 |
| qsv | 128.90 | 474.44 | 已核验原生输出格式 |
| SuperDB | 644.80 | 1917.62 | 输出完全一致 |
| tq | 903.05 | 638.59 | 输出完全一致 |
| trdsql | 3395.52 | 249.12 | 输出完全一致 |
| yq | 4168.23 | 1926.83 | 输出完全一致 |

</details>

<details><summary>原生等价查询 · 文件重定向到标准输入 · 8 核 · 1/3 项通过</summary>

```sh
rjaq -c -s 'map(.messages | length) | add' < traces.jsonl
```

[5 次测量的耗时与内存分布图](stable-swe-messages-stdin-native-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 358.00 | 2.60 | 输出完全一致 |
| dasel | — | — | 已排除 · 需要单独转换 |
| sq | — | — | 已排除 · 不支持此输入 |

</details>

## 按模型汇总 SWE-smith 尝试结果

3,013 条记录 · 369,037,209 字节

<details><summary>相同命令 · 文件重定向到标准输入 · 8 核 · 5/7 项通过</summary>

```sh
rjaq -c -s 'group_by(.model) | map({model:.[0].model,attempts:length,solved:(map(select(.resolved))|length)})' < traces.jsonl
```

[5 次测量的耗时与内存分布图](stable-swe-outcomes-benchmarks.zh-CN.svg)

[峰值常驻内存对比](readme-peak-rss.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 359.15 | 2.35 | 输出完全一致 |
| jq | 2248.96 | 593.25 | 输出完全一致 |
| jaq | 1068.96 | 816.87 | 输出完全一致 |
| gojq | — | — | 结果不符 · 输出字节不符 |
| qj | 312.33 | 504.27 | 输出完全一致 |
| sjq | 1251.00 | 1422.30 | 输出完全一致 |
| zq | — | — | 失败 · 命令失败 |

</details>

<details><summary>原生等价查询 · 文件路径 · 8 核 · 17/23 项通过</summary>

```sh
rjaq -c -s 'group_by(.model) | map({model:.[0].model,attempts:length,solved:(map(select(.resolved))|length)})' traces.jsonl
```

[5 次测量的耗时与内存分布图](stable-swe-outcomes-native-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 352.01 | 2.34 | 输出完全一致 |
| dsq | 29842.80 | 2191.20 | 已核验原生输出格式 |
| DuckDB 1 线程 | 293.37 | 94.30 | 设定 threads=1 后输出一致 |
| DuckDB 2 线程 | 174.45 | 128.73 | 设定 threads=2 后输出一致 |
| DuckDB 8 线程 | 93.66 | 249.42 | 设定 threads=8 后输出一致 |
| fq | 4810.40 | 3120.53 | 输出完全一致 |
| fx | 3831.40 | 2082.91 | 输出完全一致 |
| jdx | — | — | 已排除 · 无等价查询 |
| jello | 999.08 | 25.94 | 输出完全一致 |
| jg | — | — | 已排除 · 无等价查询 |
| jj | — | — | 已排除 · 无等价查询 |
| jp | — | — | 已排除 · 无等价查询 |
| jql | — | — | 已排除 · 无等价查询 |
| jsift | — | — | 结果不符 · 输出字节不符 |
| logq | 155.62 | 13.21 | 输出完全一致 |
| mlr | 3229.78 | 663.38 | 输出完全一致 |
| polars | 397.56 | 491.84 | 输出完全一致 |
| qq | 18860.96 | 1287.16 | 输出完全一致 |
| qsv | 113.71 | 469.85 | 已核验原生输出格式 |
| SuperDB | 381.63 | 762.13 | 输出完全一致 |
| tq | 906.72 | 640.55 | 输出完全一致 |
| trdsql | 3095.86 | 241.48 | 输出完全一致 |
| yq | 4229.26 | 1932.55 | 输出完全一致 |

</details>

<details><summary>原生等价查询 · 文件重定向到标准输入 · 8 核 · 2/3 项通过</summary>

```sh
rjaq -c -s 'group_by(.model) | map({model:.[0].model,attempts:length,solved:(map(select(.resolved))|length)})' < traces.jsonl
```

[5 次测量的耗时与内存分布图](stable-swe-outcomes-stdin-native-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 358.95 | 2.35 | 输出完全一致 |
| dasel | — | — | 已排除 · 需要单独转换 |
| sq | 3244.40 | 1645.73 | 输出完全一致 |

</details>

## 统计 BFCL 对话轮数

200 条记录 · 392,651 字节

<details><summary>相同命令 · 文件重定向到标准输入 · 8 核 · 7/7 项通过</summary>

```sh
rjaq -c -s 'map(.question | length) | add' < bfcl.jsonl
```

[5 次测量的耗时与内存分布图](stable-bfcl-turns-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 2.79 | 2.60 | 输出完全一致 |
| jq | 6.91 | 4.50 | 输出完全一致 |
| jaq | 5.84 | 12.56 | 输出完全一致 |
| gojq | 7.62 | 7.78 | 输出完全一致 |
| qj | 4.09 | 12.34 | 输出完全一致 |
| sjq | 6.24 | 5.53 | 输出完全一致 |
| zq | 2.90 | 2.04 | 输出完全一致 |

</details>

<details><summary>原生等价查询 · 文件路径 · 8 核 · 18/23 项通过</summary>

```sh
rjaq -c -s 'map(.question | length) | add' bfcl.jsonl
```

[5 次测量的耗时与内存分布图](stable-bfcl-turns-native-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 3.14 | 2.60 | 输出完全一致 |
| dsq | 41.44 | 59.44 | 已核验原生输出格式 |
| DuckDB 1 线程 | 44.77 | 47.20 | 设定 threads=1 后输出一致 |
| DuckDB 2 线程 | 45.44 | 47.00 | 设定 threads=2 后输出一致 |
| DuckDB 8 线程 | 45.56 | 47.45 | 设定 threads=8 后输出一致 |
| fq | 102.54 | 41.00 | 输出完全一致 |
| fx | 16.90 | 21.20 | 输出完全一致 |
| jdx | — | — | 已排除 · 无等价查询 |
| jello | 40.81 | 22.39 | 输出完全一致 |
| jg | 3.47 | 1.56 | 输出完全一致 |
| jj | — | — | 已排除 · 无等价查询 |
| jp | — | — | 已排除 · 需要单独转换 |
| jql | — | — | 已排除 · 无等价查询 |
| jsift | — | — | 结果不符 · 输出字节不符 |
| logq | 4.11 | 6.59 | 输出完全一致 |
| mlr | 29.38 | 41.64 | 输出完全一致 |
| polars | 299.24 | 71.82 | 输出完全一致 |
| qq | 12.58 | 31.16 | 输出完全一致 |
| qsv | 19.89 | 59.03 | 已核验原生输出格式 |
| SuperDB | 15.11 | 39.99 | 输出完全一致 |
| tq | 6.83 | 16.77 | 输出完全一致 |
| trdsql | 12.00 | 16.40 | 输出完全一致 |
| yq | 18.65 | 23.89 | 输出完全一致 |

</details>

<details><summary>原生等价查询 · 文件重定向到标准输入 · 8 核 · 1/3 项通过</summary>

```sh
rjaq -c -s 'map(.question | length) | add' < bfcl.jsonl
```

[5 次测量的耗时与内存分布图](stable-bfcl-turns-stdin-native-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 2.60 | 2.60 | 输出完全一致 |
| dasel | — | — | 已排除 · 需要单独转换 |
| sq | — | — | 已排除 · 不支持此输入 |

</details>

## 提取 JSONL 词元数

40,000 条记录 · 14,229,526 字节

<details><summary>相同命令 · 文件重定向到标准输入 · 8 核 · 7/7 项通过</summary>

```sh
rjaq -c .usage.total_tokens < events.jsonl
```

[5 次测量的耗时与内存分布图](stable-projection-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 56.45 | 2.35 | 输出完全一致 |
| jq | 110.61 | 2.25 | 输出完全一致 |
| jaq | 104.56 | 10.30 | 输出完全一致 |
| gojq | 183.74 | 11.95 | 输出完全一致 |
| qj | 6.34 | 52.95 | 输出完全一致 |
| sjq | 9.99 | 19.79 | 输出完全一致 |
| zq | 12.37 | 17.20 | 输出完全一致 |

</details>

<details><summary>原生等价查询 · 文件路径 · 8 核 · 21/23 项通过</summary>

```sh
rjaq -c .usage.total_tokens events.jsonl
```

[5 次测量的耗时与内存分布图](stable-projection-native-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 56.29 | 2.35 | 输出完全一致 |
| dsq | 366.39 | 122.93 | 已核验原生输出格式 |
| DuckDB 1 线程 | 82.15 | 74.91 | 设定 threads=1 后输出一致 |
| DuckDB 2 线程 | 87.02 | 88.16 | 设定 threads=2 后输出一致 |
| DuckDB 8 线程 | 85.53 | 89.00 | 设定 threads=8 后输出一致 |
| fq | 16230.05 | 129.07 | 输出完全一致 |
| fx | 409.15 | 72.69 | 输出完全一致 |
| jdx | — | — | 已排除 · 无等价查询 |
| jello | 335.36 | 22.40 | 输出完全一致 |
| jg | 51.71 | 1.56 | 输出完全一致 |
| jj | 31.36 | 22.12 | 输出完全一致 |
| jp | — | — | 已排除 · 需要单独转换 |
| jql | 34.21 | 71.21 | 输出完全一致 |
| jsift | 7.55 | 8.54 | 输出完全一致 |
| logq | 18.08 | 5.59 | 输出完全一致 |
| mlr | 293.76 | 100.63 | 输出完全一致 |
| polars | 311.51 | 95.72 | 输出完全一致 |
| qq | 165.08 | 136.41 | 输出完全一致 |
| qsv | 23.49 | 76.38 | 已核验原生输出格式 |
| SuperDB | 43.43 | 71.24 | 输出完全一致 |
| tq | 2694.80 | 14.30 | 输出完全一致 |
| trdsql | 203.08 | 20.50 | 输出完全一致 |
| yq | 445.79 | 19.02 | 输出完全一致 |

</details>

<details><summary>原生等价查询 · 文件重定向到标准输入 · 8 核 · 3/3 项通过</summary>

```sh
rjaq -c .usage.total_tokens < events.jsonl
```

[5 次测量的耗时与内存分布图](stable-projection-stdin-native-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 57.02 | 2.35 | 输出完全一致 |
| dasel | 296.12 | 154.04 | 输出完全一致 |
| sq | 988.06 | 153.98 | 输出完全一致 |

</details>

<details><summary>相同命令 · 管道 · 8 核 · 7/7 项通过</summary>

```sh
cat events.jsonl | rjaq -c .usage.total_tokens
```

[5 次测量的耗时与内存分布图](stable-projection-pipe-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 59.38 | 2.35 | 输出完全一致 |
| jq | 118.40 | 2.25 | 输出完全一致 |
| jaq | 106.98 | 10.29 | 输出完全一致 |
| gojq | 191.39 | 11.61 | 输出完全一致 |
| qj | 17.43 | 32.27 | 输出完全一致 |
| sjq | 14.04 | 4.53 | 输出完全一致 |
| zq | 13.44 | 3.85 | 输出完全一致 |

</details>

<details><summary>相同命令 · 文件重定向到标准输入 · 1 核 · 7/7 项通过</summary>

```sh
rjaq -c .usage.total_tokens < events.jsonl
```

[5 次测量的耗时与内存分布图](stable-projection-single-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 56.59 | 2.35 | 输出完全一致 |
| jq | 112.87 | 2.25 | 输出完全一致 |
| jaq | 104.66 | 10.33 | 输出完全一致 |
| gojq | 208.40 | 11.01 | 输出完全一致 |
| qj | 14.84 | 18.04 | 输出完全一致 |
| sjq | 9.93 | 19.79 | 输出完全一致 |
| zq | 35.45 | 15.39 | 输出完全一致 |

</details>

## 跳过 64 MiB 尾字段

1 条记录 · 67,108,905 字节

<details><summary>相同命令 · 文件重定向到标准输入 · 8 核 · 7/7 项通过</summary>

```sh
rjaq -c .usage.total_tokens < wide64.json
```

[5 次测量的耗时与内存分布图](stable-wide-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 21.21 | 2.35 | 输出完全一致 |
| jq | 323.81 | 130.25 | 输出完全一致 |
| jaq | 92.18 | 152.34 | 输出完全一致 |
| gojq | 172.32 | 262.78 | 输出完全一致 |
| qj | 36.39 | 138.03 | 输出完全一致 |
| sjq | 16.27 | 65.79 | 输出完全一致 |
| zq | 93.42 | 193.00 | 输出完全一致 |

</details>

<details><summary>原生等价查询 · 文件路径 · 8 核 · 22/23 项通过</summary>

```sh
rjaq -c .usage.total_tokens wide64.json
```

[5 次测量的耗时与内存分布图](stable-wide-native-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 21.07 | 2.35 | 输出完全一致 |
| DuckDB 1 线程 | 753.66 | 490.89 | 设定 threads=1 后输出一致 |
| DuckDB 2 线程 | 762.98 | 490.64 | 设定 threads=2 后输出一致 |
| DuckDB 8 线程 | 765.66 | 490.91 | 设定 threads=8 后输出一致 |
| fq | 327.48 | 389.45 | 输出完全一致 |
| fx | 356.64 | 374.45 | 输出完全一致 |
| jdx | 62.88 | 133.98 | 输出完全一致 |
| jello | 169.95 | 214.33 | 输出完全一致 |
| jg | 19.51 | 65.56 | 输出完全一致 |
| jj | 14.28 | 68.02 | 输出完全一致 |
| jp | 227.15 | 272.12 | 输出完全一致 |
| jql | 31.02 | 141.23 | 输出完全一致 |
| jsift | 69.04 | 64.79 | 输出完全一致 |
| logq | 41.07 | 71.09 | 输出完全一致 |
| mlr | 327.43 | 284.64 | 输出完全一致 |
| polars | 491.66 | 452.68 | 输出完全一致 |
| qq | 158.99 | 349.41 | 输出完全一致 |
| qsv | 258.77 | 388.42 | 已核验原生输出格式 |
| SuperDB | 232.84 | 614.68 | 输出完全一致 |
| tq | — | — | 失败 · 命令失败 |
| tq (128 MiB) | 83.19 | 158.71 | 设定 --max-token-bytes 134217728 后输出一致 |
| trdsql | 405.73 | 398.89 | 输出完全一致 |
| yq | 257.50 | 526.89 | 输出完全一致 |

</details>

<details><summary>原生等价查询 · 文件重定向到标准输入 · 8 核 · 3/4 项通过</summary>

```sh
rjaq -c .usage.total_tokens < wide64.json
```

[5 次测量的耗时与内存分布图](stable-wide-stdin-native-benchmarks.zh-CN.svg)

| 工具 | 耗时（ms） | 峰值常驻内存（MiB） | 结果 |
|---|---:|---:|---|
| rjaq | 21.48 | 2.35 | 输出完全一致 |
| dasel | 191.51 | 393.29 | 输出完全一致 |
| dsq | 392.95 | 838.11 | 已核验原生输出格式 |
| sq | — | — | 失败 · 命令失败 |

</details>

## 复现本次对比

每轮按固定种子打乱顺序。耗时包括启动进程，峰值常驻内存由 GNU time 记录。输入转换在计时前完成。每次限 120 秒和 4 GiB 常驻内存。记录失败、超限和输出差异，均不参与排名。DuckDB 用相同的 SQL 分别设置 1、2、8 个线程，内存参数为 2 GB。原生输出格式单独核验，单核对照只给命令行组分配 1 个逻辑 CPU。

先核对发布页、标签指向的提交和下载文件摘要，候选版则核对源提交和本地构建。离线检查只能核对所记录的证据。按工具清单准备私有的 `paths.json`，为每个工具填入 `program` 和 `files` 中各项的绝对路径，例如 `{"jq":{"program":"/opt/bin/jq"}}`。包含 `rjaq`，省略复用程序的 `duckdb-single`、`duckdb-eight`、`tq-raised`。

在上述 Linux 环境中使用带 `hashlib.file_digest` 的 Python、DuckDB 的 Python 包、jq、curl、GNU time 和 util-linux。以下命令会下载固定输入，并复用本次记录的 CPU 编号。若本机拓扑不同，请调整 `cpus`，选取 8 个不同的物理核。指定尚不存在的输出目录。逐次核对 `wall_ns`、`peak_kib`、退出码和输出摘要。

```sh
mkdir -p inputs
PYTHONPATH=scripts python3 - <<'PY'
from pathlib import Path
import public_data as data
for source in (data.SWE, data.BFCL):
    data.checked(Path('inputs'), source, True)
PY
jq '{channel, rjaq, release}' docs/benchmarks/stable.json > identity.json
cpus=$(jq -r '.cpus | join(",")' docs/benchmarks/stable.json)
taskset -c "$cpus" python3 scripts/stable_trials.py --identity identity.json --paths paths.json --public inputs --output new-run
```

分组的输出键依次为 `model`、`attempts`、`solved`。仅键序不同也算字节不符。要检查 gojq 的键序，可将 rjaq 的分组结果传给 `jq -cS .`，再将其摘要与 gojq 的实际摘要比较。下列命令逐项显示预期摘要、各轮退出码和实际摘要，首轮为预热。zq 的退出码也在其中。

```sh
jq -c 'select(.group == "swe-outcomes") | [.tool, .expected_sha256, [.samples[] | [.exit, .stdout]]]' docs/benchmarks/stable.jsonl
```

## 历史数据

[历史对比](ai-benchmarks.zh-CN.md#历史稳定版) · [原始样本](ai-benchmarks.zh-CN.md#测量记录) · [复现方法](ai-benchmarks.zh-CN.md#复现对比)
