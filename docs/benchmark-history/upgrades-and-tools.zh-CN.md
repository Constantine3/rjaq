# 升级对照与工具选择

[English](upgrades-and-tools.md) | 简体中文

[历史基准](../ai-benchmarks.zh-CN.md)

## 分组与投影查询的升级对照

我们在两个相邻发行版的 Linux x86-64 二进制程序上逐一运行了 44 条查询。
[与 jq、jaq 对照的 45 条查询](../ai-benchmarks.zh-CN.md#历史稳定版)使用的是 rjaq 0.14.0。
各项优化的测量章节分别注明了所用的开发构建。

| Git 标签 | 可执行文件的 SHA-256 |
|---|---|
| [v0.15.1](https://github.com/Constantine3/rjaq/tree/v0.15.1) | `1a2cb860905781213df132747a0a9bbadbf21d0180ec5bddb405dab9f3b37001` |
| [v0.16.0](https://github.com/Constantine3/rjaq/tree/v0.16.0) | `cdb674684c4193ae88f621d41967f317153eed5ed7c5515a1ea0e532fc56df46` |

- [按组取值](../benchmarks/v0.16.0-winners.jsonl)。分成 400,000 组时，如果某组暂时选中了字符串，
  或者最终只有一组的结果是小数，峰值常驻内存（RSS）减少了 54.1% 至 60.2%。
  结果全为整数时，耗时增加了 2.1%，内存用量增加了 0.3%。
  每组的结果都是小数时，耗时减少了 1.5%，峰值 RSS 减少了 8.3%。
- [汇总](../benchmarks/v0.16.0-summary.jsonl)。对 256 行输入，每行输出 2,048 个字段时，
  重复计算长度的耗时减少了 78.7%，在空数组上按不同字段分别求和的耗时减少了 78.5%。
  直接读取普通字段的耗时减少了 4.5%。
- [投影](../benchmarks/v0.16.0-projections.jsonl)。在 0.16.0 中处理 20,000 行时，
  方括号路径的耗时是点号路径的 0.99 至 1.01 倍。
  读取 64 个字段时，方括号路径的耗时比 0.15.1 减少了 79.8%。
  读取 16 和 32 个字段时，峰值 RSS 最多增加了 0.3%。
- [通用对照](../benchmarks/v0.16.0-general.jsonl)。动态查找的耗时增加了 2.7%，
  整数归约的耗时增加了 0.2%。本次采样中，其余四项对照都运行得更快。

各套测试都在 AMD EPYC 9K65 的 CPU 26 上运行。每个程序对每个用例先预热一次，
再按打乱的顺序运行七次。每次输出都与预期逐字节一致，退出状态为 0，标准错误为空。
记录文件保留了完整参数、输入和输出的摘要及各次样本。微小差异可能来自调度和进程启动开销。

要复测，请将两个可执行文件放到下方指定的位置，选择可用的 CPU，在仓库根目录运行命令。
若只想核对已记录的样本，可在命令末尾加上
`--check-report "docs/benchmarks/v0.16.0-$suite.jsonl"`，这样就不会重新计时。

```sh
for suite in winners summary projections general; do
  taskset -c 26 python3 scripts/bench-queries.py --suite "$suite" \
    --before ./out/v0.15.1/rjaq-linux-x86_64 --rjaq ./bazel-bin/rjaq \
    --repeat 7 --seed 617
done
```

表中每格列出**耗时中位数（ms）/ 峰值 RSS 中位数（MiB）**。
变化幅度按表中显示的中位数计算，以 0.15.1 为基准。

| 用例 | 0.15.1 | 0.16.0 | 耗时变化 | RSS 变化 |
|---|---:|---:|---:|---:|
| `groups10000.integer` | 3.916 / 3.102 | 3.832 / 2.832 | -2.1% | -8.7% |
| `groups10000.lost` | 4.461 / 3.852 | 3.873 / 2.832 | -13.2% | -26.5% |
| `groups10000.final` | 4.432 / 3.852 | 4.240 / 2.832 | -4.3% | -26.5% |
| `groups10000.early` | 4.425 / 3.602 | 3.774 / 2.832 | -14.7% | -21.4% |
| `groups10000.dense` | 5.503 / 3.602 | 5.145 / 3.332 | -6.5% | -7.5% |
| `groups100000.integer` | 23.589 / 6.602 | 24.059 / 6.332 | +2.0% | -4.1% |
| `groups100000.lost` | 28.128 / 13.602 | 23.981 / 6.332 | -14.7% | -53.4% |
| `groups100000.final` | 28.320 / 13.602 | 26.565 / 6.332 | -6.2% | -53.4% |
| `groups100000.early` | 27.644 / 12.102 | 24.236 / 6.332 | -12.3% | -47.7% |
| `groups100000.dense` | 37.502 / 12.102 | 36.654 / 11.082 | -2.3% | -8.4% |
| `groups400000.integer` | 90.562 / 18.102 | 92.498 / 18.164 | +2.1% | +0.3% |
| `groups400000.lost` | 110.383 / 45.602 | 94.982 / 18.164 | -14.0% | -60.2% |
| `groups400000.final` | 111.684 / 45.602 | 102.532 / 18.164 | -8.2% | -60.2% |
| `groups400000.early` | 107.878 / 39.602 | 93.232 / 18.184 | -13.6% | -54.1% |
| `groups400000.dense` | 143.497 / 39.418 | 141.350 / 36.160 | -1.5% | -8.3% |
| `columns128.repeated` | 7.291 / 2.602 | 5.972 / 2.582 | -18.1% | -0.8% |
| `columns128.plain` | 8.053 / 2.352 | 7.544 / 2.332 | -6.3% | -0.9% |
| `columns128.distinct` | 7.300 / 2.852 | 5.973 / 2.832 | -18.2% | -0.7% |
| `columns256.repeated` | 16.681 / 3.102 | 10.655 / 3.082 | -36.1% | -0.6% |
| `columns256.plain` | 14.860 / 2.602 | 13.784 / 2.582 | -7.2% | -0.8% |
| `columns256.distinct` | 16.503 / 3.352 | 10.793 / 3.332 | -34.6% | -0.6% |
| `columns512.repeated` | 41.200 / 3.602 | 20.410 / 3.582 | -50.5% | -0.6% |
| `columns512.plain` | 27.373 / 2.852 | 25.577 / 2.832 | -6.6% | -0.7% |
| `columns512.distinct` | 40.748 / 4.102 | 20.339 / 4.082 | -50.1% | -0.5% |
| `columns1024.repeated` | 123.501 / 4.602 | 40.521 / 4.582 | -67.2% | -0.4% |
| `columns1024.plain` | 53.282 / 3.352 | 49.824 / 3.332 | -6.5% | -0.6% |
| `columns1024.distinct` | 121.834 / 5.602 | 40.557 / 5.582 | -66.7% | -0.4% |
| `columns2048.repeated` | 401.772 / 6.602 | 85.721 / 6.582 | -78.7% | -0.3% |
| `columns2048.plain` | 107.801 / 4.352 | 102.898 / 4.332 | -4.5% | -0.5% |
| `columns2048.distinct` | 401.911 / 10.039 | 86.222 / 10.027 | -78.5% | -0.1% |
| `columns16.dot` | 32.382 / 40.902 | 28.177 / 40.973 | -13.0% | +0.2% |
| `columns16.bracket` | 84.262 / 40.859 | 28.495 / 40.973 | -66.2% | +0.3% |
| `columns32.dot` | 62.145 / 67.699 | 45.268 / 67.773 | -27.2% | +0.1% |
| `columns32.bracket` | 163.240 / 67.578 | 44.967 / 67.715 | -72.5% | +0.2% |
| `columns33.dot` | 169.832 / 143.762 | 46.103 / 71.598 | -72.9% | -50.2% |
| `columns33.bracket` | 212.753 / 143.711 | 46.283 / 71.602 | -78.2% | -50.2% |
| `columns64.dot` | 293.200 / 213.211 | 75.075 / 116.934 | -74.4% | -45.2% |
| `columns64.bracket` | 372.135 / 213.086 | 75.229 / 116.871 | -79.8% | -45.2% |
| `copy` | 179.865 / 2.352 | 178.887 / 2.059 | -0.5% | -12.5% |
| `dynamic` | 213.777 / 2.352 | 219.496 / 2.059 | +2.7% | -12.5% |
| `update` | 248.496 / 2.352 | 243.715 / 2.332 | -1.9% | -0.9% |
| `sort` | 90.216 / 84.707 | 89.799 / 84.703 | -0.5% | ≈0.0% |
| `input` | 92.695 / 2.316 | 90.857 / 2.309 | -2.0% | -0.3% |
| `int` | 13.703 / 2.316 | 13.726 / 2.309 | +0.2% | -0.3% |

## 选择对照工具

每次做基准测试或评审设计时，先明确用户要做什么、输入格式是什么，以及哪些可观察的行为必须符合约定。
查阅各项目的现行手册、发布说明和源码仓库，搜索相应操作。沿着链接查找替代工具，
试用其中适用的工具，也要考虑新项目。每项任务都要重新核对命令和最新适用的发行版。
历史测量只涉及记录中指明的构建、工具和用例。

默认使用最新的稳定版发布产物，排除预发布版。对照发布页和 Homebrew 配方核验 rjaq。
在机器可读的证据中保留准确的标签、修订号、构建 ID 和摘要。分别标明开发构建和历史测量。
新增的基准测试正文、表格、图表和 README 亮点只写名称和观测日期，省去版本号。
两份 README 可以选取核验过的优势，并直接链接到完整结果，方便读者查看较慢的用例、失败记录及基准测试排除项。

| 工作负载 | 可从这些工具开始查找 |
|---|---|
| JSON 查询 | [jq](https://github.com/jqlang/jq)、[jaq](https://github.com/01mf02/jaq)、[gojq](https://github.com/itchyny/gojq)、[6/qj](https://github.com/6/qj)、[simdjson/sjq](https://github.com/simdjson/sjq)、[Enriquefft/zq](https://github.com/Enriquefft/zq) |
| 记录分析 | [Miller](https://github.com/johnkerl/miller)、[qsv](https://github.com/dathere/qsv)、[DuckDB](https://github.com/duckdb/duckdb)、[Polars](https://github.com/pola-rs/polars) |
| YAML | [Mike Farah yq](https://github.com/mikefarah/yq)、[PyYAML](https://github.com/yaml/pyyaml) |
| 数据查看 | [fx](https://github.com/antonmedv/fx)、[jqp](https://github.com/noahgorstein/jqp)、[jless](https://github.com/PaulJuliusMartinez/jless)、[gron](https://github.com/tomnomnom/gron) |

处理有序 JSON 事件时，还要核对 [tq](https://github.com/commandzero/tq)。
[事件路径调研](../ai-benchmarks.zh-CN.md#其他读取工具对事件路径的处理)分别讨论了常规流式处理、出错后的恢复和词元大小限制。

逐个项目记录日期、网址、准确版本或修订号、构建来源、命令、观测结果、限制，以及据此对 rjaq 做出的决定。
每种工具的每个用例都要单独保留结果。同一工具可能在某个过滤器上给出相同结果，在另一个上却失败。
运行所有适用的对照工具，把完全相同的命令与各工具原生语法下的等价查询分开。
独立确定预期的输出字节及顺序、退出状态、诊断信息和对文件的影响。计时前先检查边界情况和格式错误的输入。
遇到结果不符、功能不支持、语义不同、构建不可用或执行失败时，保留实际探测或构建的证据。这些结果一律不参与排名。

计时时，保留两个 rjaq 修订号及各自可执行文件的 SHA-256 摘要。
记录生成器、随机种子、输入大小及摘要、输出检查、主机、CPU 限制、并发度、文件或管道输入、预热及交错重复运行的情况。
将实际耗时、峰值 RSS 和相关临时文件 I/O 的原始数据保存在[基准测试目录](../benchmarks/)。
两种语言都要在报告改进的同时列出变慢和内存用量增加的情况。
保留完整的[正确性与升级检查](../../CONTRIBUTING.zh-CN.md#测试解释器改动)和固定的对照版本。
必跑的 CI 使用本地测试数据，无需下载调研工具。

对于 JSON 事件流中的固定路径，[子树调研](../ai-benchmarks.zh-CN.md#其他读取工具执行子树任务的表现)
介绍了列投影、有序路径事件和出错后恢复之间的区别。

2026-12-29，我们[核对了发布来源并进行了不计时的验证](../benchmarks/peer-review-2026-12-29.json)。
我们更新了 jello 和 sq，保留了 DuckDB 不同线程数的对照。
[SuperDB](https://github.com/superdb/super/blob/b57661b49662d9ccc352f0d2940d082e905451ed/book/src/command/input.md#L23-L32)
用原生查询直接读取各个文件，以紧凑 JSON 输出，结果与预期逐字节一致。
遇到字段缺失或输入截断时，它的行为与 rjaq 不同。

[flatjsonl](https://github.com/vearutop/flatjsonl/blob/af23716c5a658284a90333fb240582717eaacb01/README.md#L333-L336)
提取的值与预期一致，但关闭进度显示后仍向标准错误写入[状态消息](https://github.com/vearutop/flatjsonl/blob/af23716c5a658284a90333fb240582717eaacb01/flatjsonl/processor.go#L548-L550)。
处理长记录还需要增大缓冲区。这些投影结果不参与排名。
单独提取一列无法算出所需的总数或分组计数。

jqp 和 jless 用于交互操作。gron 输出赋值语句，jonq 调用 jq，PyYAML 是程序库。
调研记录单独列出了未核验运行环境的工具。

2026-12-29 的独立计时使用当时公开下载的 rjaq 和
[这些工具](https://github.com/Constantine3/rjaq/blob/8f7ceb33b1aa5f75acb272698345c6515fd3e58c/docs/benchmarks/stable-tools.json)。
180 项中，153 项输出逐字节一致，20 项不适用，4 项输出不同，3 项运行失败。
表格只列出输出完全一致时的耗时。
[运行清单](https://github.com/Constantine3/rjaq/blob/8f7ceb33b1aa5f75acb272698345c6515fd3e58c/docs/benchmarks/stable.json)记录程序和机器信息。
[原始日志](https://github.com/Constantine3/rjaq/blob/8f7ceb33b1aa5f75acb272698345c6515fd3e58c/docs/benchmarks/stable.jsonl)保留含预热在内的全部 960 次调用。

2026-12-30，我们[复核了 28 个工具和另外 9 个项目](../benchmarks/peer-review-2026-12-30.json)。
仅 sq 发布了新版。两个 sq 版本在 9 项不计时验证中的退出码、标准输出和
标准错误完全一致。2 项数组计数仍排除在外。先前的计时记录保留原始工具清单。

用重定向输入按模型汇总 SWE-smith 时，qj 和 jaq 在[首轮](../benchmarks/stable-repeat-2026-12-30/first.json)的
第 3 至 5 次正式测量中都变慢了。我们保留了[全部 960 次调用](../benchmarks/stable-repeat-2026-12-30/first.jsonl)。
在重新运行整套横评之前，我们已[决定展示复测结果](../benchmarks/stable-repeat-2026-12-30/selection.json)，
不受排名影响。首次复测于 UTC 03:47 启动，在写出原始样本和清单前中断，
我们于 UTC 03:52 从头重跑。两轮完整测量使用相同的工具、输入和 CPU。
每轮数据都完整保留，未跨轮拼接样本。

| 工具 | 首轮耗时范围（ms） | 复测耗时范围（ms） |
|---|---:|---:|
| rjaq | 354.69–356.40 | 349.09–361.18 |
| qj | 311.10–2489.73 | 307.75–312.68 |
| jaq | 1077.23–5510.94 | 1064.68–1084.61 |

每个范围均覆盖 5 次正式测量，不含预热。

复测使用同一个公开发布的 rjaq 程序和[更新后的工具](https://github.com/Constantine3/rjaq/blob/fe8a7f1ac78094b51746dab42eb0339182937285/docs/benchmarks/stable-tools.json)。
[复测清单](https://github.com/Constantine3/rjaq/blob/fe8a7f1ac78094b51746dab42eb0339182937285/docs/benchmarks/stable.json)记录了可执行文件和 CPU 选择。
[复测日志](https://github.com/Constantine3/rjaq/blob/fe8a7f1ac78094b51746dab42eb0339182937285/docs/benchmarks/stable.jsonl)保留含预热在内的全部 960 次运行。
180 项中，153 项输出逐字节一致，20 项不适用，4 项输出不同，3 项运行失败。
只有通过验证的结果参与排名。

### 原始行状态的完整对比

2026-12-26，我们在 Linux 上检查了一个脚本。它接受以 LF 或 CRLF 结尾的 `ready`，
但会把末尾单独出现的 CR 当作数据。这里比较的是退出状态，每种工具都通过管道读取相同的三组输入。
[构建与结果记录](../benchmarks/tool-survey-2026-12-26.json)涵盖这里和下一节的两个示例，
并标明了 qj 的源码构建。请将记录中的工具按通常的可执行文件名放在 `PATH` 中。

```sh
for tool in rjaq jq jaq gojq qj sjq zq yq jj
do
  for ending in '\n' '\r\n' '\r'
  do
    status=0
    printf "ready$ending" | "$tool" -Rce '. == "ready"' || status=$?
    printf '%s %s exit %s\n' "$tool" "$ending" "$status"
  done
done
```

T 表示输出 `true\n`，退出状态为 0。F 表示输出 `false\n`，退出状态为 1。
两者的标准错误都为空。U 表示退出状态为 1，标准输出为空，标准错误提示无法识别 `-R` 选项。
上表的链接指向各工具的项目页。我们还检查了 JSON 流编辑器 [tidwall/jj](https://github.com/tidwall/jj)。

| Linux x86-64 上的工具 | LF | CRLF | 末尾单独的 CR | 取舍 |
|---|---|---|---|---|
| rjaq, jaq | T | T | F | 保留对行尾 CRLF 只做一次转换的行为。 |
| jq, gojq, qj, sjq | T | F | F | 提醒用户，遇到 CRLF 时脚本可能走入不同的分支。 |
| zq | T | T | T | rjaq 应保留末尾属于数据的 CR。 |
| yq, jj | U | U | U | 原始行对照排除这两条命令。 |

### 未计时的设计示例

YAML 根节点带锚点时，读取器是否应把后续带缩进的 `...` 折叠进无引号标量？
2026-12-26，我们用相同的选项将同一份输入交给两个读取器，再单独核对各工具原生的 YAML 接口。

```sh
printf '&r\nabc\n  ...\n' | rjaq -c --from yaml .
printf '&r\nabc\n  ...\n' | jaq -c --from yaml .
printf '&r\nabc\n  ...\n' | gojq -c --yaml-input .
printf '&r\nabc\n  ...\n' | yq -p yaml -o json -I=0 .
printf '&r\nabc\n  ...\n' | python3 -c 'import sys, yaml; print(repr(yaml.safe_load(sys.stdin)))'
```

rjaq、gojq 和 yq 都输出 `"abc ..."`，退出状态为 0。PyYAML 返回了相同的字符串。
jaq 提示无引号标量意外结束，退出状态为 5，没有标准输出。
按照 [YAML 文档标记规则](https://yaml.org/spec/1.2.2/#912-document-markers)，
应保留带缩进的文本，并单独测试标记出现在行首时的边界情况。
仅凭这份文档，无法判断解析器的吞吐量或对 YAML 的整体支持程度。

### 宽整数除法

2026-12-26，我们重放了[按比例放大整数的示例及其排除项](https://github.com/Constantine3/rjaq/issues/400)。
[原始探测和计时数据](../benchmarks/integer-division-2026-12-26.json)
记录了两个开发版的修订号、二进制文件摘要、完整命令、输入字节、诊断信息和退出状态。
我们对照[工具清单](../benchmarks/tool-survey-2026-12-26.json)复核了最新的发布标签和可执行文件摘要，
并对照发布页与 Homebrew 配方核验了 rjaq 的发布产物。qj 使用按标签从源码构建的程序。
原问题还涉及本次未重放的其他模式。

两种放大倍数下的预期结果都是 `[1.25,0.75,-2.5]`。用 Python 的 `float(Fraction(a, b))` 作为数值判据。
只有新的开发构建在两种规模下都通过了检查。下表列出的其他程序均不参与本项操作的速度对比。

| 命令类型 | 观测结果与取舍 |
|---|---|
| 相同过滤器和选项，已发布的 rjaq、较早的开发构建及 jaq | 小整数对照通过。宽整数输入得到 `[NaN,0.0,-Infinity]`。应先对比值舍入，避免提前转换任一操作数。 |
| 相同过滤器和选项，jq、稳定版 gojq 和 qj | 小整数对照通过。宽整数输入依次得到 null、零和一个达到饱和下限的负数。保留这些程序作为兼容性对照。[gojq 开发版修复](https://github.com/itchyny/gojq/pull/362)与本次测试的发行版分开看待。 |
| 相同过滤器和选项，sjq 和 zq | 小整数对照通过。两者都拒绝了宽整数。zq 还接受了被截断的数组。保留独立的输入检查。 |
| yq 的原生 JSON 选项 | 小整数对照通过，宽整数输入在解码时失败。计算大整数的比值时排除此读取器。 |
| jj 路径探测 | 两种输入都没有得到除法结果。路径查找无法替代此查询。 |

要在本地复测这项修复的开销，每个文件只生成一次，再分别重定向给通过证明检查的可执行文件。
单次探测只用一条记录。制作错误输入对照时，去掉小整数记录最后的右方括号。

```sh
python3 - <<'PY'
import json
from pathlib import Path
for name, n, count in [('small', 1, 80000), ('wide', 5 * 10**307, 6000)]:
    row = json.dumps([[5*n,4*n],[3*n,4*n],[-5*n,2*n]], separators=(',', ':')) + '\n'
    Path(name + '.jsonl').write_bytes(row.encode() * count)
PY
taskset -c 12 rjaq -c 'map(.[0] / .[1])' < wide.jsonl
```

在 Linux 上用一个进程、一个 CPU 运行。输入文件已在缓存中，测试程序捕获标准输出。
每个构建各预热一次，再运行八轮，逐轮交换两个构建的执行顺序。
每次调用 GNU time 前后读取 Python 的单调高精度计时器，记录峰值 RSS 和文件 I/O，
并逐次对照相应构建的探测结果，核对完整输出。所有计时调用的退出状态都为 0，标准错误均为空。

| 记录 | 较早构建的耗时中位数 | 更新后构建的耗时中位数 | 峰值 RSS 中位数（KiB） |
|---|---:|---:|---:|
| 80,000 条小整数记录 | 776.168 ms | 759.343 ms | 2,584 → 2,624 |
| 6,000 条宽整数记录 | 103.799 ms（结果错误） | 145.928 ms | 2,712 → 2,752 |

小整数输入的两组样本取值范围有重叠。这次修正宽整数除法增加了约 42 ms 的耗时，
两种情况下的峰值 RSS 中位数都增加了 40 KiB。列出较早构建的宽整数结果，仅用于量化修正错误的代价。

## 基于 bd1c4a1 的智能体命令行集成

两个程序都显示 `rjaq 0.16.0`。本节对比开发构建和发行版。
输入规划与错误处理的改动一起测量。

| 修订版本 | Linux x86-64 可执行文件的 SHA-256 |
|---|---|
| [0.16.0 发行版](https://github.com/Constantine3/rjaq/tree/v0.16.0) | `cdb674684c4193ae88f621d41967f317153eed5ed7c5515a1ea0e532fc56df46` |
| [源码 bd1c4a1](https://github.com/Constantine3/rjaq/tree/bd1c4a17cd60e60ca48d85142457a224850c740a) | `ef946e4d5653324ddb841bb9a0bc32248a122062c3078928520a351f6b4c8a1f` |

在 AMD EPYC 7K62 上，每套测试都使用 CPU 7，预热一次，再用随机种子 617 打乱顺序运行五轮。
每次运行都逐字节检查输出。日志包含输入、预期结果和可执行文件的摘要，以及采样顺序、耗时（ms）和峰值 RSS（MiB）。
表中每格列出耗时中位数（ms）/ 峰值 RSS 中位数（MiB）。
百分比及开启和关闭统计功能时的差值均按未经舍入的样本计算。
所用源码中的解释器与上表链接的修订版一致。要复现新增的统计测试，请使用这次改动中的基准测试脚本。

### 功能检查

[集成测试](../../tests/agent_cli.py)在 1,048,576 和 4,096 字节两种预算下，对合成轨迹执行预检、查看计划并实际运行查询。
两种预算下都读入了 10 个值，第一阶段有 6 个分组键，输出一个包含两次运行结果的数组。
只有较小的预算触发了磁盘溢写。两版程序的输出都为 281 字节（含 LF），SHA-256 均为
`8c319d00b6e7b8a8cac13aa1e7f4b2ed53adc4db23887ea29fa1ea3e05cf5d4d`。
无论采用哪种预算，在开发构建的三种模式下执行 `length` 都会失败，退出状态为 2，
错误类别为 `io`，错误码为 `unsupported_group_plan`。

源码通过了两项 Rattle 证明检查结果比对和[计划器合约](https://github.com/Constantine3/rjaq/pull/127)检查。
通过的测试还包括 268 项原生测试、67 个差分用例、2,830 项计划器对照、637 次溢写命令行运行及格式对照、
与发行版基线的 1,051 项流式处理对照，以及固定上游测试集的 1,528 个用例。
运行 `python3 tests/ci_checks.py` 可注入并重放计划器与差分测试中的失败情况，
其中包括对照双方都返回错误结果的情况。

### 耗时与内存

[通用对照](../benchmarks/agent-bd1c4a1-general.jsonl)。
没有一项的耗时中位数同时满足增幅超过 10% 和增加超过 2 ms 这两个条件。
峰值 RSS 增量均低于 2 MiB，无需再测第二批。

| 查询 | 0.16.0 | 源码构建 | 耗时变化 |
|---|---:|---:|---:|
| copy | 648.123 / 2.137 | 648.245 / 2.250 | +0.02% |
| dynamic | 692.167 / 2.262 | 702.335 / 2.250 | +1.47% |
| update | 788.683 / 2.262 | 812.124 / 2.375 | +2.97% |
| sort | 218.113 / 84.840 | 218.355 / 84.832 | +0.11% |
| input | 218.114 / 2.387 | 219.544 / 2.375 | +0.66% |
| int | 32.216 / 2.387 | 35.082 / 2.375 | +8.90% |

[等价写法](../benchmarks/agent-bd1c4a1-equivalent.jsonl)。
在 14 条查询中，耗时中位数的变化范围为 -2.11% 至 +3.78%。
每种写法都用两个可执行文件分别运行，对比同一写法的结果。

[统计开销](../benchmarks/agent-bd1c4a1-group-stats.jsonl)。
每次运行将 65,536 个输入整数按 128 个键分组，输出一个计数数组。
内存分组的预算为 16,777,216 字节，触发溢写的预算为 65,536 字节。
开启统计时，测试脚本会检查溢写行为和输出大小是否符合预期，对开发构建还会逐文件检查逻辑计数器。

| 查询 | 0.16.0 | 源码构建 | 耗时变化 |
|---|---:|---:|---:|
| memory.off | 37.597 / 7.262 | 37.458 / 7.250 | -0.37% |
| memory.on | 38.564 / 7.262 | 37.688 / 7.250 | -2.27% |
| spill.off | 102.941 / 2.637 | 101.380 / 2.625 | -1.52% |
| spill.on | 103.202 / 2.637 | 100.874 / 2.625 | -2.26% |

在开发构建中，用开启统计时的耗时中位数减去关闭时的中位数，内存分组和溢写两种情况下的差值分别为
+0.231 ms 和 -0.506 ms。对发行版，两项差值分别为 +0.967 ms 和 +0.261 ms。
细小差异可能来自不同轮次之间的正常波动。

将核验过的发行版程序放在 `./out/rjaq-0.16.0`，将检查过的源码构建放在 `./bazel-bin/rjaq`。
在测量主机上选择可用的 CPU，从仓库根目录运行命令。

```sh
for suite in general equivalent group-stats
do
  set -- --suite "$suite" --before ./out/rjaq-0.16.0 --rjaq ./bazel-bin/rjaq --repeat 5 --seed 617
  taskset -c 7 python3 scripts/bench-queries.py "$@" > "out/$suite.jsonl"
  python3 scripts/bench-queries.py "$@" --check-report "out/$suite.jsonl"
done
```
