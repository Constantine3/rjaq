# rjaq

[English](README.md) | 简体中文

rjaq 是 [jaq 过滤器语言](https://github.com/01mf02/jaq)的命令行解释器，兼容性以
[jaq 的 6ff4cef 提交](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc)为准。
可执行文件自行解析并执行过滤器，运行时无需安装 jaq 或 Rust 工具链。

**AI 场景是项目的重点方向**，测试覆盖超长智能体轨迹、工具重试和完整模型上下文。
rjaq 适合作为 **Agent 调用的命令行工具**。通过标准输入传递数据，用 `--arg`
或 `--argjson` 绑定参数，只返回下一步需要的字段。用 `-c` 逐条输出紧凑记录，
用 `-e` 让调用方按退出状态决定下一步。参见[智能体示例](#智能体执行轨迹与模型上下文日志)。

解释器及其原生测试均为 **100% Native Rattle**。统计范围涵盖
[`src/`](src/) 下的全部源码文件，不包括 [`tests/`](tests/) 中的外部测试及其适配器、
构建脚本和外部依赖。

```sh
printf '%s\n' '{"users":[{"name":"Ada","active":true},{"name":"Lin","active":false}]}' |
  bazel-bin/rjaq -r '.users[] | select(.active) | .name'
# Ada

bazel-bin/rjaq -nc 'def square: . * .; [range(5) | square]'
# [0,1,4,9,16]

echo '{"prices":[2,3,5]}' | bazel-bin/rjaq -c '.prices[] *= 2'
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
bazel-bin/rjaq --help
```

安装脚本会在 Git 忽略的 `.rattle` 目录中检出
[指定的上游提交](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56)，
并从源码构建编译器。如果本地已有相同版本的源码，可在首次运行脚本前将
`RATTLE_HOME` 设为包含 `antt/`、`rattle/` 和 `x86-model/` 的顶层目录，以便复用。
之后修改代码时，运行 `bazel build //:rjaq` 即可。该目标使用 Rattle 默认的证明检查。

## 用法

运行 `bazel-bin/rjaq [options] [FILTER] [FILE ...]`。默认过滤器是 `.`。
未指定文件时，rjaq 从标准输入读取数据。默认输出带缩进的 JSON。
用 `-c` 紧凑输出每条记录，用 `-r` 直接输出字符串内容，用 `-n` 将单个 null
作为输入。使用 `--help` 查看全部选项。

求值器支持流、递归定义、过滤器参数、词法作用域变量、解构、标签、条件表达式、
路径表达式、更新、折叠和字符串插值。用 `-L`、`include` 和 `import` 指定模块搜索路径并加载模块。
用 `-f` 执行过滤器文件。运行 `bazel-bin/rjaq -n repl` 进入交互式求值环境，
按 Ctrl-D 退出。如果用户缓存目录可用，交互会话会将命令追加到其中的 `jaq-history` 文件。
缓存目录由 `XDG_CACHE_HOME` 指定，默认为 `$HOME/.cache`。终端行模式下，按上方向键再按回车键
可调出上一条命令。此模式使用终端的行编辑功能，不提供 rustyline 的实时编辑界面。

读写器支持扩展 JSON、原始记录、以 NUL 分隔的记录，以及 CBOR、CSV、TSV、logfmt、
XML、TOML 和 YAML。十进制字面量经过恒等过滤器后会保留原始写法。
整数加、减、乘和取余运算可自动提升到任意精度。浮点运算使用 binary64。

```sh
printf 'a=1 b=two\n' | bazel-bin/rjaq --from logfmt -c 'keys'
# ["a","b"]

bazel-bin/rjaq -nc --arg prefix id '[range(3) | "\($prefix)-\(.)"]'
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
bazel-bin/rjaq -c --arg run trip 'select(.run_id == $run and .status == "error") |
  {call_id, tool, attempt}' examples/ai/trace.jsonl

# 按运行汇总 token 用量、工具重试和失败。
bazel-bin/rjaq -cs -f examples/ai/trace.jq examples/ai/trace.jsonl

# 检查工具是否返回结果，统计请求中的文本量。
bazel-bin/rjaq -c -f examples/ai/context.jq examples/ai/context.json
```

[轨迹过滤器](examples/ai/trace.jq)按运行汇总 token 用量、工具重试和失败情况。
在每次运行中，每个模型调用的追踪区段（span）和每次工具调用尝试都只取 `seq` 最大的快照，
避免因快照重复或延迟到达而多计。示例中的 `trip` 运行使用了 380 个输入 token 和
86 个输出 token。天气工具第二次调用成功，两次尝试共耗时 285 毫秒。
`-s` 会将整个文件载入内存。处理实时流时，可用
`bazel-bin/rjaq -c 'select(.event == "tool" and .status == "error") | {run_id, call_id, attempt}'`
逐条查看刚发生的失败。

[上下文过滤器](examples/ai/context.jq)每次处理一个 JSON 对象，也支持 JSONL 文件。
它在每个请求内按调用 ID 匹配工具结果，输出模型和工具名称、计数及完成状态。
摘要不包含消息正文、工具参数或图片 URL。`text_bytes` 统计消息字符串和文本块中的
UTF-8 字节数。`total_tokens` 取自响应中的用量信息，缺失时为 `null`。

### 超大单条 JSON

查询 `.usage.total_tokens` 或 `.messages[8191].role` 这类固定路径时，
rjaq 会自动跳过无关值，仍会校验整条记录。支持带引号的键名和非负整数下标，
重复键取最后一次出现的值。`.messages[0].content | length` 这类管道也可使用该优化。
动态下标、更新表达式和 `-s` 沿用常规解析。选中的子树仍需放进内存。

```sh
# 只取响应里的一个字段，跳过请求正文。
bazel-bin/rjaq -c '.response.usage.total_tokens' examples/ai/context.json
# 314

# 匹配到第一个事件就返回，无需等待输入结束。
bazel-bin/rjaq -nc --stream \
  'first(inputs | select(.[0] == ["request","model"])) | .[1]' examples/ai/context.json
# "demo-planner"

# 只输出坏记录的错误信息和 JSON 路径。
printf '%s\n' '{"tokens":bad}' '{"tokens":2}' |
  bazel-bin/rjaq -c --stream-errors 'select(.[0] | type == "string")'
# ["Invalid numeric literal at line 1, column 14",["tokens"]]
```

[流式事件](https://jqlang.org/manual/v1.8/#streaming)保留输入顺序和重复键。
`--stream` 遇到标量或空容器时输出 `[路径,值]`，非空容器结束时输出
`[最后一个子项的路径]`。例如 `[1,{}]` 会依次产生 `[[0],1]`、`[[1],{}]` 和 `[[1]]`。
解析器只保留当前路径和正在读取的值。单个超长字符串仍是一个事件，
收集事件的过滤器也会占用相应内存。

遇到 JSON 语法错误时，`--stream` 保留已输出的事件，以状态码 5 退出。
`--stream-errors` 自动开启流式解析，输出 `[错误信息,路径]`，从下一行继续读取，
适合处理 JSONL。两种模式都要求对象键为字符串。原始文本输入选项仍按原有方式工作。

### AI 场景性能实测

每格为**耗时（毫秒）/ 峰值 RSS（MiB）**。在 Linux 上绑定一个 AMD EPYC 9K65
逻辑核，预热后取五次运行的中位数。旧版 rjaq 和 jaq 不支持这两个流式选项。

| 合成数据场景 | rjaq | rjaq `4782848` | jq 1.8.2 | jq `dd3604a` | jaq `6ff4cef` |
|---|---:|---:|---:|---:|---:|
| 取 64.25 MiB 上下文末尾的 token 数 | **22.96 / 1.84** | 40.73 / 85.75 | 286.87 / 70.96 | 262.46 / 70.98 | 94.86 / 80.25 |
| 通过 `--stream` 取同一字段 | 46.51 / 4.18 | — | 276.13 / 3.28 | 250.39 / 3.22 | — |
| 跳过单个 64 MiB 提示词 | **19.60 / 1.84** | 38.72 / 65.81 | 300.77 / 131.23 | 273.95 / 131.22 | 90.12 / 152.27 |
| 统计全部 8,192 条消息 | 39.99 / 86.28 | 40.15 / 86.00 | 284.36 / 71.03 | 260.38 / 70.96 | 95.68 / 80.36 |
| 筛选 10 万行工具轨迹中的失败调用 | 84.59 / 1.84 | 83.43 / 1.81 | 223.47 / 3.28 | 198.64 / 3.23 | 223.22 / 12.29 |

用固定路径取 token 数时，峰值 RSS 降低了 97.9%。`.messages | length` 仍需保留
整个消息数组，轨迹筛选在这次测试中慢了 1.4%。详见[测量方法、错误恢复和复现步骤](docs/ai-benchmarks.md)
及[基准测试脚本](scripts/bench-ai.py)。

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

## 验证

默认构建会检查程序和测试 crate，包括可执行文件的定理（theorem）和验证结论（verdict）。
可能执行外部 I/O 的函数都声明了 `#[unconfined]`，其中包括调用用户过滤器的函数。
部分操作使用 `#[total]` 和功能合约，通过 [AnTT 默认证明策略](proofs/Lib.antt)检查。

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

这些性质仅适用于表中列出的操作。证明范围不涵盖过滤器与 jaq 的等价性、
任意用户程序的终止性或所有编解码器的正确性。指定版本的 jaq 源码提供了 Rust 测试、
文档测试、REPL 脚本和文档示例，没有单独的形式化证明套件。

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
