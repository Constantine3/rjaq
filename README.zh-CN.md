# rjaq

[English](README.md) | 简体中文

rjaq 使用 Anthropic 的 [Rattle](https://github.com/anthropics/rattle) 实现，
是 [jaq 过滤器语言](https://github.com/01mf02/jaq)的命令行解释器，兼容性以
[jaq 的 6ff4cef 提交](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc)为准。
可执行文件自行解析并执行过滤器，运行时无需安装 jaq 或 Rust 工具链。

## 为什么选择 rjaq

**AI 场景是项目的重点方向**。当智能体只需要从大量输入中提取少量结果时，
rjaq 尤其适用。测试覆盖超长智能体轨迹、工具重试和完整模型上下文。

- **Rattle 在构建时检查证明。** [形式化验证](#rattle-形式化验证)覆盖内存安全、
  数组下标边界和算术溢出等问题。例如，JSON 读取器的[游标](src/cursor.rt)
  对任意起始位置和推进长度都必须保证结果不超出缓冲区。
- **用熟悉的过滤器处理大日志。** rjaq 可以[边读边聚合](#为什么这些查询更快)。
  在[单条 JSON 超过 1 GiB 的测试](docs/ai-benchmarks.md#memory-and-compatibility-limits)中，
  `.messages | map(.tokens) | add` 汇总了 131,073 条消息的 token 数，
  峰值常驻内存为 2.09 MiB。
- **按需选择返回时机。** 固定路径查询会校验整条 JSON 记录，重复键取最后一次出现的值。
  对于仍在写入的管道，`rjaq -nc --stream 'first(inputs)'` 拿到第一个事件就返回，
  无需等待记录的剩余部分。
- **让 Agent 工具只返回必要信息。** 通过标准输入传入数据，用 `--arg` 或 `--argjson`
  绑定参数，用 `-c` 紧凑输出。将[示例模型日志](examples/ai/context.json)作为标准输入，
  执行 `rjaq -ce '.response.usage.total_tokens'`，
  只会得到 `314`。加上 `-e` 后，计数为 `0` 时命令仍然成功，字段缺失时则输出
  `null` 并返回退出码 `1`。参见[智能体示例](#智能体执行轨迹与模型上下文日志)。

解释器及其原生测试均为 **100% Native Rattle**。统计范围涵盖
[`src/`](src/) 下的全部源码文件，不包括 [`tests/`](tests/) 中的外部测试及其适配器、
构建脚本和外部依赖。

## 安装

### 在 Linux 上使用 Homebrew

本仓库同时用作 Homebrew tap。[配方](Formula/rjaq.rb)会安装 Linux x86-64
发行版二进制文件，并校验 SHA-256。当前 Rattle 工具链只支持 Linux x86-64，
暂时没有原生 macOS 或 ARM 版本。

```sh
brew tap constantine3/rjaq https://github.com/Constantine3/rjaq.git
brew install constantine3/rjaq/rjaq
rjaq --version
```

升级时依次运行 `brew update` 和 `brew upgrade constantine3/rjaq/rjaq`。

### 直接下载

[最新稳定版](https://github.com/Constantine3/rjaq/releases/latest)提供静态链接的
Linux x86-64 二进制文件和 SHA-256 校验文件。请在空目录执行以下命令。
运行时无需编译 Rattle。源码构建步骤见下文。

```sh
url=https://github.com/Constantine3/rjaq/releases/latest/download
curl -fLO "$url/rjaq-linux-x86_64"
curl -fLO "$url/SHA256SUMS"
sha256sum -c SHA256SUMS &&
  install -Dm755 rjaq-linux-x86_64 "$HOME/.local/bin/rjaq"
export PATH="$HOME/.local/bin:$PATH"
rjaq --version
```

## 快速开始

```sh
printf '%s\n' '{"users":[{"name":"Ada","active":true},{"name":"Lin","active":false}]}' |
  rjaq -r '.users[] | select(.active) | .name'
# Ada

rjaq -nc 'def square: . * .; [range(5) | square]'
# [0,1,4,9,16]

echo '{"prices":[2,3,5]}' | rjaq -c '.prices[] *= 2'
# {"prices":[4,6,10]}
```

## 构建

请使用支持 AVX2 的 x86-64 Linux 系统。安装 Git、GCC、
[rustup](https://rustup.rs/) 和 [Bazelisk](https://github.com/bazelbuild/bazelisk)，
并确保可以通过 `bazel` 命令调用 Bazelisk。
[上游编译器的自举过程](https://github.com/anthropics/rattle/blob/main/rattle/README.md)
需要联网和 32 GiB 内存。在新机器上首次构建时，请预留几个小时和约 25 GiB
可用磁盘空间，用于存放编译器、中间产物和 Bazel 缓存。Rattle 目前处于研究预览阶段，
不适合部署到生产环境。

```sh
./scripts/setup.sh
export PATH="$PWD/bazel-bin:$PATH"
rjaq --help
```

安装脚本会在 Git 忽略的 `.rattle` 目录中检出
[指定的上游提交](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56)，
并从源码构建编译器。如果本地已有相同版本的源码，可在首次运行脚本前将
`RATTLE_HOME` 设为包含 `antt/`、`rattle/` 和 `x86-model/` 的顶层目录，以便复用。
之后修改代码时，运行 `bazel build //:rjaq` 即可。该目标使用 Rattle 默认的证明检查。

## 用法

运行 `rjaq [options] [FILTER] [FILE ...]`。默认过滤器是 `.`。
未指定文件时，rjaq 从标准输入读取数据。默认输出带缩进的 JSON。
用 `-c` 紧凑输出每条记录，用 `-r` 直接输出字符串内容，用 `-n` 将单个 null
作为输入。使用 `--help` 查看全部选项。

求值器支持流、递归定义、过滤器参数、词法作用域变量、解构、标签、条件表达式、
路径表达式、更新、折叠和字符串插值。用 `-L`、`include` 和 `import` 指定模块搜索路径并加载模块。
用 `-f` 执行过滤器文件。运行 `rjaq -n repl` 进入交互式求值环境，
按 Ctrl-D 退出。如果用户缓存目录可用，交互会话会将命令追加到其中的 `jaq-history` 文件。
缓存目录由 `XDG_CACHE_HOME` 指定，默认为 `$HOME/.cache`。终端行模式下，按上方向键再按回车键
可调出上一条命令。此模式使用终端的行编辑功能，不提供 rustyline 的实时编辑界面。

读写器支持扩展 JSON、原始记录、以 NUL 分隔的记录，以及 CBOR、CSV、TSV、logfmt、
XML、TOML 和 YAML。十进制字面量经过恒等过滤器后会保留原始写法。
整数加、减、乘和取余运算可自动提升到任意精度。浮点运算使用 binary64。

```sh
printf 'a=1 b=two\n' | rjaq --from logfmt -c 'keys'
# ["a","b"]

rjaq -nc --arg prefix id '[range(3) | "\($prefix)-\(.)"]'
# ["id-0","id-1","id-2"]
```

使用 `-e` 时，若最后一个输出为 false 或 null，退出码为 1。没有输出时为 4，
其余情况为 0。用法或文件错误返回 2，编译错误返回 3，输入或求值错误返回 5。
使用 `-i` 时，rjaq 会在成功处理每个输入文件后替换该文件。指定输入文件并同时使用
`-i` 和 `-o` 时，还会清空输出文件，这与指定版本的 jaq 命令行行为一致。

## 智能体执行轨迹与模型上下文日志

可以在仓库根目录试用两组模拟数据，分别是[智能体执行轨迹](examples/ai/trace.jsonl)
和[模型请求与响应](examples/ai/context.json)。

```sh
# 只把匹配的失败记录交给智能体，省略提示词和工具参数。
rjaq -c --arg run trip 'select(.run_id == $run and .status == "error") |
  {call_id, tool, attempt}' examples/ai/trace.jsonl

# 按运行汇总 token 用量、工具重试和失败。
rjaq -cs -f examples/ai/trace.jq examples/ai/trace.jsonl

# 检查工具是否返回结果，统计请求中的文本量。
rjaq -c -f examples/ai/context.jq examples/ai/context.json
```

[轨迹过滤器](examples/ai/trace.jq)按运行汇总 token 用量、工具重试和失败情况。
在每次运行中，每个模型调用的追踪区段（span）和每次工具调用尝试都只取 `seq` 最大的快照，
避免因快照重复或延迟到达而多计。示例中的 `trip` 运行使用了 380 个输入 token 和
86 个输出 token。天气工具第二次调用成功，两次尝试共耗时 285 毫秒。
该示例用 `-s` 将整个文件载入内存。处理实时流时，可用
`rjaq -c 'select(.event == "tool" and .status == "error") | {run_id, call_id, attempt}'`
逐条查看刚发生的失败。

[上下文过滤器](examples/ai/context.jq)每次处理一个 JSON 对象，也支持 JSONL 文件。
它在每个请求内按调用 ID 匹配工具结果，输出模型和工具名称、计数及完成状态。
摘要不包含消息正文、工具参数或图片 URL。`text_bytes` 统计消息字符串和文本块中的
UTF-8 字节数。`total_tokens` 取自响应中的用量信息，缺失时为 `null`。

### 超大单条 JSON

查询 `.usage.total_tokens` 或 `.messages[8191].role` 这类固定路径时，
rjaq 会自动跳过无关值，仍会校验整条记录。支持带引号的键名和非负整数下标，
重复键取最后一次出现的值。`.messages[0].content | length` 这类管道也可使用该优化。
动态下标和常规更新表达式沿用通用解析。直接输出的子树仍需放进内存。

```sh
# 只取响应里的一个字段，跳过请求正文。
rjaq -c '.response.usage.total_tokens' examples/ai/context.json
# 314

# 匹配到第一个事件就返回，无需等待输入结束。
rjaq -nc --stream \
  'first(inputs | select(.[0] == ["request","model"])) | .[1]' examples/ai/context.json
# "demo-planner"

# 只输出坏记录的错误信息和 JSON 路径。
printf '%s\n' '{"tokens":bad}' '{"tokens":2}' |
  rjaq -c --stream-errors 'select(.[0] | type == "string")'
# ["Invalid numeric literal at line 1, column 14",["tokens"]]
```

[流式事件](https://jqlang.org/manual/v1.8/#streaming)保留输入顺序和重复键。
`--stream` 遇到标量或空容器时输出 `[path,value]`，非空容器结束时输出
`[lastChildPath]`。例如 `[1,{}]` 会依次产生 `[[0],1]`、`[[1],{}]` 和 `[[1]]`。
解析器只保留当前路径和正在读取的值。单个超长字符串仍是一个事件，
收集事件的过滤器也会占用相应内存。

遇到 JSON 语法错误时，`--stream` 保留已输出的事件，以状态码 5 退出。
`--stream-errors` 自动开启流式解析，输出 `[message,path]`，从下一行继续读取，
适合处理 JSONL。两种模式都要求对象键为字符串。原始文本输入选项仍按原有方式工作。

### 流式聚合

对 JSON 数组或 JSONL 文件，rjaq 能边读边计数或求和。直接使用普通过滤器即可。
`--stream` 会把过滤器接收的输入改为事件。

```sh
# 统计一次模型请求中的消息数。
rjaq '.request.messages | length' examples/ai/context.json
# 7

# 统计 JSONL 记录数，无需保留所有记录。
rjaq -s length examples/ai/trace.jsonl
# 10

# 对每条消息的 token 数求和，以下三种写法等价。
data='{"messages":[{"tokens":120},{"tokens":8}]}'
printf '%s\n' "$data" | rjaq '.messages | map(.tokens) | add'
printf '%s\n' "$data" | rjaq 'sum(.messages[].tokens)'
printf '%s\n' "$data" | rjaq 'reduce .messages[] as $m (0; . + $m.tokens)'
# 128
```

`sum` 和 `sum(filter)` 是 rjaq 扩展。它们忽略 `null`，没有数值时返回 `0`，
遇到其他非数值会报错。要与 jq、jaq 共用过滤器，可使用 `add`，空数组会返回 `null`。

优化覆盖固定路径、简单字段映射，以及用字面量初始化的单累加器归约。
字符串的 `length` 分块统计 Unicode 字符，对象的 `length` 会保留去重后的键。
多结果更新、动态路径和读取额外输入的过滤器沿用通用求值器。
选中的大字段或持续增长的累加器仍会占用相应内存。
记录中任何位置存在语法错误时，都不会输出该条记录的聚合结果。

### AI 场景性能实测

以下为三个稳定版在 Linux 同一逻辑核上的实测结果。每格为**耗时（毫秒）/ 峰值 RSS（MiB）**，
预热后取 5 次运行的中位数。合成模型上下文为 64.35 MiB，工具轨迹为 33.14 MiB。

| 场景 | rjaq 0.3.0 | jq 1.8.2 | jaq 3.2.0 |
|---|---:|---:|---:|
| 筛选失败的工具调用 | 65.47 / 1.84 | 254.43 / 2.25 | 234.25 / 12.36 |
| 按状态和耗时筛选工具调用 | 74.69 / 1.84 | 256.98 / 2.25 | 240.38 / 12.28 |
| 用 `--stream` 读取末尾 token 总数 | 55.74 / 1.84 | 313.41 / 2.25 | — |
| 读取末尾 token 总数 | 23.77 / 1.84 | 334.29 / 71.00 | 96.63 / 80.36 |
| 统计 8,192 条消息 | 23.47 / 1.84 | 330.21 / 71.00 | 94.76 / 80.53 |
| 用 `map` 和 `add` 汇总 token | 24.63 / 2.09 | 334.76 / 71.25 | 99.46 / 80.32 |
| 用 `reduce` 汇总 token | 24.46 / 2.09 | 333.53 / 71.00 | 99.54 / 82.34 |
| 统计 64 MiB 提示词字符数 | 22.83 / 1.84 | 407.86 / 130.25 | 93.62 / 154.54 |
| 统计 100,000 条 JSONL 记录 | 44.41 / 1.84 | 319.20 / 114.76 | 162.57 / 140.54 |
| 用 `reduce` 汇总工具耗时 | 53.43 / 2.09 | 350.45 / 114.52 | 216.82 / 142.32 |

jaq 3.2.0 不支持 `--stream`。详见[测试数据、复现命令和完整结果](docs/ai-benchmarks.md)。

### 为什么这些查询更快

以 `.messages | map(.tokens) | add` 为例。[基准测试数据](scripts/bench-ai.py)中有
8,192 条消息，每条正文 8 KiB。整条记录共 64.35 MiB，其中 64 MiB 都是正文，
而求和只需要每条消息的 token 数。

在默认 JSON 模式下，[jq 1.8.2](https://github.com/jqlang/jq/blob/jq-1.8.2/src/jv_parse.c#L158-L239)
和 [jaq 3.2.0](https://github.com/01mf02/jaq/blob/v3.2.0/jaq-json/src/read.rs#L128-L147)
会先构造完整的顶层值，再执行过滤器。rjaq 的[聚合规划器](src/aggregate.rt)在读取输入前
就能识别这条查询。[JSON 读取器](src/json.rt)每次最多检查 8 个字节，查找引号、
转义符和控制字符。它会校验整条记录，省去为消息正文分配内存和复制字符串的开销。
每读出一个 token 数就直接累加，无需构造和遍历保存这些计数的中间数组。

执行 `select(.status == "error") | .call_id` 时，rjaq 0.3.0 只保留
`status` 和 `call_id`，校验记录的其余部分，直接比较字段值。遇到重复键时，
仍以最后一次出现的值为准。筛选 100,000 条工具调用的耗时从 0.2.0 的
93.30 ms 降至 65.47 ms。可能返回整条记录的过滤器仍会读取全部字段。

使用 `--stream` 时，字符串可能在不同位置跨越输入缓冲区。分段字符串按
2 的幂次扩容，方便分配器复用内存。模型上下文测试的峰值 RSS 从 4.16 MiB
降至 1.84 MiB。每个字符串仍会形成一个完整事件，因此单个 64 MiB 提示词的
峰值 RSS 为 66.09 MiB。

## 原生 Rattle 要求

[crate 根文件](src/main.rt)通过 `#![dialect(Rattle)]` 选择原生
[Rattle](https://github.com/anthropics/rattle) 方言，子模块继承该设置。
所有解释器代码和原生测试都必须写在 `.rt` 文件中。禁止添加 `.rs` 文件，
禁止通过 `#![dialect(Rust)]` 等方式回退到 Rust 方言，内联模块也不例外。

每次提交前都必须在仓库根目录运行以下检查。若有失败项，修复后再提交。

```sh
python3 scripts/check-dialect.py
```

[检查脚本](scripts/check-dialect.py)会扫描 `src/`，检查是否存在 Rust 文件或切换到
Rust 方言的声明，并报告模块数、代码行数和合约数量。

## Rattle 形式化验证

[默认构建](BUILD.bazel)要求解释器和原生测试通过证明检查。有任何证明义务
未能完成，构建就会失败。即使某段代码没有手写合约，Rattle 也会检查其安全性。

- **内存和所有权。** 类型检查器和借用检查器跟踪值如何被消耗，以及哪些引用可以
  读取或修改它们。对于仅靠这些检查无法确认的安全性质，Rattle 会生成证明义务。
- **算术和索引。** [原生运算符](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/GUIDE.md#operators-need-proofs)
  要求证明整数运算不会溢出、除数非零、移位量合法、窄化转换不会丢失数值、
  数组下标有效，字符串切片落在 UTF-8 字符边界上。例如，`cursor::advance`
  先检查剩余空间再做加法。合约保证空间足够时返回精确位置，否则返回缓冲区末尾。
- **浮点运算。** 原生浮点算术运算符要求证明结果不会是 NaN。当过滤器允许产生
  NaN 时，[rjaq 的算术实现](src/ops.rt)使用 `MaybeNan<f64>` 显式表示这种可能性。
- **函数行为。** 调用方必须证明 `requires` 前置条件成立，函数返回时必须满足
  `ensures` 后置条件。`ghost` 字段可以记录不变量，不占用运行时存储空间。
  在 Rattle 的调度假设下，`#[total]` 保证函数终止且不会触发 panic。
  `#[unconfined]` 允许执行外部 I/O 和退出进程。
- **可执行文件。** `theorem` 阶段在 Rattle 的中间表示（MIR）上检查程序合约和证明，
  使用 [AnTT 默认证明策略](proofs/Lib.antt)。`verdict` 阶段汇总程序和依赖的定理、
  检查类型并生成可执行文件。本项目的构建没有链接外部语言代码，
  [经验证的编译器后端](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/backend/refinement/README.md)
  将 MIR 层的保证延伸到机器码。

完成[构建环境配置](#构建)后，运行以下命令检查证明并执行原生测试。
两条 `cmp` 命令分别核对程序和测试运行器是否与各自的验证产物逐字节一致。

```sh
bazel build //:rjaq
bazel test //:rjaq_test --test_output=all
cmp bazel-bin/rjaq.verdict bazel-bin/rjaq
cmp bazel-bin/rjaq_test_harness.verdict bazel-bin/rjaq_test_harness
```

发布 0.3.0 时，我们还用 `--no-fallback` 禁用优化器重试，分别对程序和测试运行器重新执行
`verdict` 校验。产物均与实际测试的二进制文件一致。[源码统计](scripts/check-dialect.py)
显示，`src/` 中有 52 个 `#[total]` 标注和 191 条 `ensures` 子句。
具体操作还会产生额外的证明义务。

### 已验证的合约示例

| 模块 | 合约覆盖范围 |
| --- | --- |
| [索引](src/index.rt) | 正负偏移量、切片边界的饱和处理、组合枚举中的混合进制进位 |
| [大整数数位](src/bigint/limb.rt) | 十进制数字、按基数分解、算术运算范围、进位与借位 |
| [大整数分块](src/bigint/block.rt) | 用幽灵字段（ghost）约束双数位块的取值范围，验证加法、减法、十进制扩展和乘加运算的精确性 |
| [游标](src/cursor.rt) | 游标推进、边界饱和处理、解析深度 |
| [流配额](src/quota.rt) | 限制和跳过输出、配额耗尽与处理进度 |
| [Unicode](src/unicode.rt) | 十六进制解码、UTF-16 代理项验证与标量值重建 |
| [CBOR](src/cli_formats/cbor/width.rt) | 数据头宽度的往返转换、保留标记和[大整数转换](src/cli_formats/cbor/digits.rt) |
| [文本格式](src/cli_formats/text/scalar_rules.rt) | YAML 缩进和 TOML Unicode 转义的边界 |
| [编码](src/builtins/encoding.rt) | Base64 数据块和字符表的往返转换、URI 十六进制数字对 |
| [正则表达式](src/builtins/progress.rt) | 空匹配后继续推进，以及[单词边界](src/builtins/regex.rt)判定条件的互斥性 |
| [日历](src/builtins/calendar.rt) | 每月天数、日期范围和微秒分解 |

[性质测试](src/laws.rt)在 `#[total]` 下检查断言对任意参数是否成立，
并用边界输入运行编译后的代码。

### 证明的适用范围

这些保证依赖于 [Rattle 的假设和已知限制](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md)，
包括编译器前端和机器模型。栈或堆耗尽仍可能导致程序停止。
证明范围不涵盖任意过滤器的终止性、与 jaq 的等价性、所有编解码器的正确性或性能上限。
我们通过[测试](#测试)检查兼容性，并[单独测量耗时和内存](docs/ai-benchmarks.md)。

## 测试

完成环境配置后，用 Python 3 运行本地测试套件。第二条命令还会用参考程序核对共同的预期结果。

```sh
./scripts/test.sh
./scripts/test.sh --reference /path/to/jaq
```

要快速运行原生测试，可使用 `bazel test //:rjaq_test --test_output=all`。
本地测试覆盖所有 Unicode 标量值、格式错误的编码、有符号索引的极限值、大整数、
流式输出顺序、惰性求值的取消、格式转换、文件替换、正则表达式和时区。

[上游测试驱动程序](tests/upstream/README.md)运行原始 Rust 工作区作为对照，
并通过适配后的集成测试、REPL 和手册示例检验 Rattle 可执行文件。它还会检查
235 个过滤器名称对应的全部 262 个签名，验证名称和参数个数的解析。
[运行时对比测试](tests/filters.py)使用 2,183 个输入，针对其中的 261 个签名与指定版本的参考程序进行对比。
剩余的交互式过滤器 `repl/0` 由上游 Expect 脚本测试。完整测试需要 Make、Expect、Rust 和 jotdown。
上游用例报告写入 `out/upstream/results.jsonl`。

```sh
cargo +nightly-2026-08-15 install jotdown@0.10.0 --features=cli --locked
./scripts/test-upstream.sh ./bazel-bin/rjaq --docs --manual --shell --units --cargo-tests
./bazel-bin/rjaq --run-tests out/upstream/manual.tests
```

完整测试包含 716 项集成和 REPL 检查、579 个手册示例、100 条 shell 命令和
133 项补充命令行检查。只有原始 Rust 测试套件会直接调用 Rust 内部 API。

## 适用范围

[格式兼容性](docs/compatibility.md)举例说明了 rjaq 如何处理指定版本的 jaq 会拆分、
改变或无法读回的 XJON、YAML、TOML 和 XML 数据。YAML 部分还介绍了末尾换行、
长键和多文档中锚点的作用域。

本项目面向 x86-64 Linux 上的 jaq 命令行工具。Rust 库 API 和浏览器交互环境是上游的独立产品。
JSON 读取器支持最多 512 层嵌套容器。过滤器解析深度达到 512 层时会被拒绝，
过长的运算符链也计入这一深度。模块和部分其他格式另有 128 层的限制。
编解码器、正则表达式引擎、数学函数和时区处理均为独立实现。针对指定版本的兼容性测试
只覆盖特定输入，在其他输入、诊断信息、数值舍入和资源限制方面仍可能存在差异。
