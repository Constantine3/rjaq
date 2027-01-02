# rjaq 开发指南

[English](development.md) | 简体中文

[使用指南](guide.zh-CN.md) · [参与贡献](../CONTRIBUTING.zh-CN.md) · [发布 CI](release-ci.zh-CN.md)

请在仓库根目录运行命令。修改文档时，可以直接[运行离线检查](#拉取请求检查)，无需编译器。
修改解释器时，请先[构建 rjaq](#构建)，再运行[测试](#测试)。

[功能和语法 100% 兼容 jq](compatibility.zh-CN.md#jq-兼容原则)是实现和证明的共同要求。
先用相同输入运行官方 jq，拟用的反例也要核对。缩小命题范围或修正命题前先排查
[上游缺陷](compatibility.zh-CN.md#上游缺陷)。在[命令行回放](../tests/jq_compatibility.py)中保留实测记录。

## 构建

检出 `v0.19.0` 后，在仓库根目录运行以下命令。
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
rjaq --version
# rjaq 0.19.0
rjaq --help
```

安装脚本会在 Git 忽略的 `.rattle` 目录中检出
[指定的上游提交](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56)，
并从源码构建编译器。如果本地已有相同版本的源码，可在首次运行脚本前将
`RATTLE_HOME` 设为包含 `antt/`、`rattle/` 和 `x86-model/` 的顶层目录，以便复用。
之后修改代码时，运行 `bazel build //:rjaq` 即可。该目标使用 Rattle 默认的证明检查。

如需使用与 CI 相同的环境，请在支持 AVX2 的 Linux x86-64 上准备一份新检出的仓库，
安装 Git、GCC、Python 3 和可通过 `bazel` 调用的 Bazelisk。此方式使用 `curl`、
GNU `tar`、`zstd` 和 `sha256sum` 获取并校验编译器，可省去本地自举。构建请预留 16 GiB 内存。

```sh
RJAQ_PREBUILT=1 ./scripts/ci.sh core
```

`core` 日志会列出已运行阶段的耗时。首项包括环境准备、编译和证明产物比对。
GitHub Actions 还会在步骤摘要中追加表格。失败阶段保留退出码和重放说明。
耗时受缓存与机器负载影响，不计入基准测试或发布证据。

[安装脚本](../scripts/setup.sh)先校验[社区构建压缩包](https://github.com/CS21B043/rattle-bench/releases/tag/rattle-3237c1496)
的 SHA-256，再提取编译器。使用前，脚本会将可执行文件的摘要与本项目本地自举的结果比对，
复用已有编译器时也会检查。校验不符时脚本会停止。需要从源码自举时请另用一份仓库。

## 原生 Rattle 要求

[crate 根文件](../src/main.rt)通过 `#![dialect(Rattle)]` 选择原生
[Rattle](https://github.com/anthropics/rattle) 方言，子模块继承该设置。
所有解释器代码和原生测试都必须写在 `.rt` 文件中。禁止添加 `.rs` 文件，
禁止通过 `#![dialect(Rust)]` 等方式回退到 Rust 方言，内联模块也不例外。

每次提交前都必须在仓库根目录运行以下检查。若有失败项，修复后再提交。

```sh
python3 scripts/check-dialect.py
```

[检查脚本](../scripts/check-dialect.py)会核对根模块的方言声明，扫描 `src/` 中的
Rust 文件和切换到 Rust 方言的声明，并报告模块数、代码行数和合约数量。

## Rattle 形式化验证

[默认构建](../BUILD.bazel)要求解释器和原生测试通过证明检查。有任何证明义务
未能完成，构建就会失败。即使某段代码没有手写合约，Rattle 也会检查其安全性。

- **内存和所有权。** 类型检查器和借用检查器跟踪值如何被消耗，以及哪些引用可以
  读取或修改它们。对于仅靠这些检查无法确认的安全性质，Rattle 会生成证明义务。
- **算术和索引。** [原生运算符](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/GUIDE.md#operators-need-proofs)
  要求证明整数运算不会溢出、除数非零、移位量合法、窄化转换不会丢失数值、
  数组下标有效，字符串切片落在 UTF-8 字符边界上。例如，`cursor::advance`
  先检查剩余空间再做加法。合约保证空间足够时返回精确位置，否则返回缓冲区末尾。
- **浮点运算。** 原生浮点算术运算符要求证明结果不会是 NaN。当过滤器允许产生
  NaN 时，[rjaq 的算术实现](../src/ops.rt)使用 `MaybeNan<f64>` 显式表示这种可能性。
- **函数行为。** 调用方必须证明 `requires` 前置条件成立，函数返回时必须满足
  `ensures` 后置条件。`ghost` 字段可以记录不变量，不占用运行时存储空间。
  在 Rattle 的调度假设下，`#[total]` 保证函数终止且不会触发 panic。
  `#[unconfined]` 允许执行外部 I/O 和退出进程。
- **可执行文件。** `theorem` 阶段在 Rattle 的中间表示（MIR）上检查程序合约和证明，
  使用 [AnTT 默认证明策略](../proofs/Lib.antt)。`verdict` 阶段汇总程序和依赖的定理、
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

发布 0.12.0 时，我们还用 `--no-fallback` 禁用优化器重试，分别对程序和测试运行器重新执行
`verdict` 校验。产物均与实际测试的二进制文件一致。在提交
[9684458](https://github.com/Constantine3/rjaq/commit/9684458d1b9a8b1daf2d03374a6f8ff5ad839dd6) 中，
[方言检查](../scripts/check-dialect.py)统计出 `src/` 下有 62 个 `#[total]` 标注和 218 条 `ensures` 子句。
具体操作还会产生额外的证明义务。

### 审查 Rattle 合约

分别统计显式声明 `ensures`、`requires` 和 `#[total]` 的生产函数。
后置条件的声明占比无法说明这些条件约束了多少行为，也无法反映 Rattle 自动执行的检查数量。
离线统计从 `src/main.rt` 开始遍历模块，统计直接写出的函数体，包括嵌套函数和默认方法。
排除测试及其辅助代码、没有函数体的声明和宏展开生成的函数。

```sh
python3 scripts/contract_coverage.py
python3 scripts/contract_coverage.py --json
python3 scripts/contract_coverage.py --check
```

JSON 报告列出文件和函数的限定名称。`checks` 和发布验证都会把合约声明与已审查的基线逐项比对。
即使总数不变，修改函数签名、条款或终止性声明也可能导致检查失败。
基线还涵盖具名的 `ghost` 字段和模型定义。仅改排版或函数体无需更新基线。`core` 负责校验证明并运行测试。

必跑的 `checks` 还会按试合提交的第一父提交，核对带 `ensures` 的生产函数占比，队列 PR 同样适用。
检出版本必须与事件提交一致，第二父提交必须与 PR 分支头一致。若事件记录的是更早的基线，
必须验证它是双亲唯一的合并基点。浅检出会在临时仓库获取该固定提交的历史来完成校验。
历史缺失或不匹配都会失败。推送到 `main` 时与推送前的分支头比较，手动运行时与第一父提交比较。
比如 66/1109 和 66/1110 都显示为 5.95%，后者实际更低。
同一个函数增加多条约束仍只算一次。刷新声明基线不能消除占比回退。
应在真实调用路径上明确有效保证，并用错误结果验证证明器能拒绝它。
在本地核对已提交的合并结果与第一父提交时，保留两层历史即可。仅检查源码仍无需 Git。

```sh
python3 scripts/contract_delta.py --base "$(git rev-parse HEAD^1)"
```

有意修改合约时，先生成候选基线。文件存在差异时，`diff` 的退出码为 1。

```sh
mkdir -p out
python3 scripts/contract_coverage.py --baseline > out/contracts.tsv
diff -u scripts/contract-baseline.tsv out/contracts.tsv
```

逐行对照源代码改动，找出依赖该保证的调用方，检查是否收窄了允许的输入或削弱了结果约束。
摘要相符无法说明公式有用。对[专项跟踪的每项规则](https://github.com/Constantine3/rjaq/issues/547)，
须让生产代码通过证明，用回归测试覆盖边界，并在副本中引入错误，验证目标证明义务确实失败。
在 PR 中附上证据。核对差异后再复制已审查的候选基线。

```sh
cp out/contracts.tsv scripts/contract-baseline.tsv
python3 scripts/contract_coverage.py --check
```

例如，[`year_start`](../src/builtins/calendar.rt) 从 1970 年元旦算起，每年计 365 天，
再加上两个元旦之前累计公历闰日数的差值。即使年份小于零，除法也向下取整。
超出 −10001 到 10001 范围的年份取较近的端点。
如果只把 2001 年元旦推迟一天，纪元和范围检查仍能通过，却会违反 `year_start`。

### 已验证的合约示例

| 模块 | 合约覆盖范围 |
| --- | --- |
| [索引](../src/index.rt) | 正负偏移量、切片边界的饱和处理、组合枚举中的混合进制进位 |
| [路径有符号索引](../src/eval/paths.rt) | 在 x86-64 上，适配函数会终止且不会触发 panic，返回的下标均在范围内，包括输入为 `i64::MIN` 时。有符号下标的具体映射另用测试核对。 |
| [大整数数位](../src/bigint/limb.rt) | 十进制数字、按基数分解、算术运算范围、进位与借位 |
| [大整数分块](../src/bigint/block.rt) | 用幽灵字段（ghost）约束双数位块的取值范围，验证加法、减法、十进制扩展和乘加运算的精确性 |
| [游标](../src/cursor.rt) | 游标推进、边界饱和处理、解析深度 |
| [输入模式](../src/planner/mode.rt) | 尝试各优化读取器的充要条件，以及聚合未匹配时应报告哪种分组限制 |
| [分组上限](../src/aggregate/group_index.rt) | 新增一组后仍在上限以内，或当前组数已达到上限 |
| [分组字节预算](../src/aggregate/spill.rt) | 检查投影记录是否放得下，并防止字节相加溢出 |
| [分组空间预留](../src/aggregate/budget.rt) | 验证剩余额度以及缩减、替换或增加预留空间后的总用量。增加预留时保留其他用量，超过 `usize::MAX` 时饱和到上限。原预留量大于总用量时返回新预留量 |
| [流配额](../src/quota.rt) | 限制和跳过输出、配额耗尽与处理进度 |
| [Unicode](../src/unicode.rt) | 十六进制解码、UTF-16 代理项验证与标量值重建 |
| [CBOR](../src/cli_formats/cbor/width.rt) | 数据头宽度的往返转换、保留标记和[大整数转换](../src/cli_formats/cbor/digits.rt) |
| [文本格式](../src/cli_formats/text/scalar_rules.rt) | YAML 缩进和 TOML Unicode 转义的边界 |
| [编码](../src/builtins/encoding.rt) | Base64 数据块和字符表的往返转换、URI 十六进制数字对 |
| [正则表达式](../src/builtins/progress.rt) | 空匹配后继续推进，以及[单词边界](../src/builtins/regex.rt)判定条件的互斥性 |
| [日历](../src/builtins/calendar.rt) | 全部月份的天数及公历闰年规则、日期范围和微秒分解 |

[性质测试](../src/laws.rt)在 `#[total]` 下检查断言对任意参数是否成立，
并用边界输入运行编译后的代码。

格式校验通过后，[规划器](../src/planner.rt)根据已证明的模式条件决定可以尝试哪些读取器。
例如，JSON 事件投影要求启用 `--stream` 或 `--stream-errors`，且不能启用 `-n`、`-s`
或任一分组限制。两种流式选项都可以配合 `--seq` 使用。

在尝试回退前，规划器将[管道识别器](../src/aggregate.rt)给出的首阶段传给
`Mode::group_decision`。合约证明，支持分组限制的充要条件是原始管道的首阶段
使用分组表，输入为 JSON，启用 `-s`，且未启用 `-n`、`--seq` 或 `--stream`。
不指定限制时检查总会通过。否则，任一限制都会阻止不符合条件的计划回退。
若同时设置 `--max-group-bytes` 和 `--max-groups`，则优先报告字节限制错误。

证明以识别器正确判断首阶段为前提。例如，`length` 没有分组表，
`group_by(.k) | . | length` 则要到后续改写时才会变成聚合计划。两者都不接受分组限制。
[原生测试](../src/planner/tests.rt)覆盖表达式识别，并用独立的真值表核对全部 128 种开关组合。
[命令行测试](../tests/agent_cli.py)验证被拒绝的查询不会读取标准输入。
静态检查无法预测峰值 RSS、可用磁盘空间或任意数据上的求值结果。
[流式测试](../tests/streaming.py)检查输出、诊断和错误恢复。

尚未发布的候选版中，[工作线程数合约](../src/parallel/dispatch.rt)证明，当请求数不在 2 至 8 的范围内，
或可用 CPU 少于 2 个时，工作线程数为零，否则取两者中的较小值。证明以传入的计数为前提，
运行时检查仍可能选择串行执行。
[协调器](../src/parallel.rt)允许每个工作线程最多有一批尚未提交的记录，每批最多 64 条。
输入窗口为 512 KiB，另有 512 KiB 回复预算，由各工作线程均分。记录副本、解析后的值、
线程栈和串行回退都可能使 RSS 超出这些预算。[原生测试](../src/parallel/tests.rt)覆盖延迟返回和按序提交。
[命令行回放](../tests/jsonl_order.zh-CN.md)检查实际启动的线程数、失败处理和输出顺序。

### 证明的适用范围

这些保证依赖于 [Rattle 的假设和已知限制](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md)，
包括编译器前端和机器模型。栈或堆耗尽仍可能导致程序停止。
证明范围不涵盖任意过滤器的终止性、与 jq 或 jaq 的等价性、所有编解码器的正确性或性能上限。
我们通过[测试](#测试)检查兼容性，并[单独测量耗时和内存](ai-benchmarks.zh-CN.md)。

## 测试

完成环境配置后，用 Python 3 运行本地测试套件。要与正式版对比，给
`--stable` 传入 [jq 1.8.2](https://github.com/jqlang/jq/releases/tag/jq-1.8.2) 和
[jaq 3.2.0](https://github.com/01mf02/jaq/releases/tag/v3.2.0) 官方发布的可执行文件。
脚本会打印版本号并用这两个程序进行对照。`--reference` 选项运行本地验证使用的 jaq 开发版测试套件。

```sh
./scripts/test.sh
./scripts/test.sh --stable /path/to/jq /path/to/jaq
./scripts/test.sh --reference /path/to/jaq-dev
```

正式版测试对照 jq 检查流式过滤器、JSON 文本序列和脚本调用选项，
还用 2,190 个输入检查 jaq 的 260 个过滤器签名。
正式版与开发版的差异见[兼容性说明](compatibility.zh-CN.md#jaq-类型转换)。

在 GitHub Actions 中，`core` 任务还会在独立检查完成后运行 `./scripts/test-stable.sh`。
在 Linux x86-64 上复现时，先运行 `./scripts/ci.sh core`，再在同一工作区运行
`./scripts/test-stable.sh`。脚本再次将命令行程序与验证产物比对，打印程序的 SHA-256，
并把两个发行版下载到临时目录。两者都符合[固定摘要](../scripts/stable.sha256)后才会执行。
这一步需要联网，复用已有构建。

要快速运行原生测试，可使用 `bazel test //:rjaq_test --test_output=all`。
本地测试覆盖所有 Unicode 标量值、格式错误的编码、有符号索引的极限值、大整数、
流式输出顺序、惰性求值的取消、格式转换、文件替换、正则表达式和时区。

离线复核分支同步时，可调用[原生测试对照工具](../scripts/native_loss.py)中的
`compare(base, candidate)`。两份输入均为完整映射，键是相对仓库根目录的
`src/**/*.rt` 路径，值是文件原始字节。工具从 `src/main.rt` 起逐个查找模块，
不执行任何一份源码。它对比显式标注 `#[test]` 的函数和其中直接调用的
`check`、`assert!`、`assert_eq!`、`assert_ne!`，包括重复调用和字面量参数。
`loss` 标出缺少的测试或被删的检查。遇到 `review` 时，请核对改动前后的函数体
以及提示的可能替代项。循环表达式或初始化表达式发生变化时，工具也可能提示复核。
声明或语句上不受支持的条件属性会引发 `ValueError`。工具不求解循环边界，
无法判定哪些分支或闭包会执行，无法证明覆盖范围等价，也无法识别被调用的
辅助函数内部的变化。运行 `python3 tests/native_loss_checks.py` 可核对离线样例。

拉取请求的 `checks` 使用生产合约对照已核实的基线和实际检出的试合提交，
直接读取提交中的源码和[变更记录](../scripts/changelog_loss.py)文件内容，
不执行快照中的程序。对于 `queue/*` 拉取请求，脚本按顺序核对每次合并的
两个父提交并重新计算文件树，再把每个成员在同一基线上的无冲突独立试合结果
与最终试合结果逐一对照。排在后面的成员可能删除两个分支共享的改动，
同时保持总数不变。

例如，`queue member #661 native loss` 表示该成员的测试或检查在最终树中缺失。
请在合入前恢复。确认的原生测试缺失会让作业失败。按路径和语言复核原生测试
的 `review` 提示及所有变更记录提示，包括 `loss`。如有意改名或替换，请在
拉取请求中提供原测试和新测试的路径、限定名称、函数体摘要，并逐个用例向
评审者说明原因。说明无法消除检查失败。运行 `python3 tests/retention_checks.py`
可离线重放两种队列顺序和修复后的历史。

条目仍在且摘要已刷新，内容仍可能有误。以同时启用 `--max-group-bytes`
和 `--raw-output0` 的分组错误为例，请核对[命令行回归测试](../tests/spill.py)
中的 `staged_errors`。分组加法出错时，退出状态必须为 5，标准输出必须为空。
将两种语言的状态同时改为 2，或把中文的“不会输出”改成“会输出”，都可能通过
这项对照。同样，提前执行 `continue` 可能绕过源码中仍然存在的断言。

[上游测试驱动程序](../tests/upstream/README.zh-CN.md)运行原始 Rust 工作区作为对照，
并通过适配后的集成测试、REPL 和手册示例检验 Rattle 可执行文件。它还会检查
235 个过滤器名称对应的全部 262 个签名，验证名称和参数个数的解析。
[运行时对比测试](../tests/filters.py)使用 2,183 个输入，针对其中的 261 个签名与指定版本的参考程序进行对比。
剩余的交互式过滤器 `repl/0` 由上游 Expect 脚本测试。完整测试需要 Make、Expect、Rust 和 jotdown。
上游用例报告写入 `out/upstream/results.jsonl`。

```sh
cargo +nightly-2026-08-15 install jotdown@0.10.0 --features=cli --locked
./scripts/test-upstream.sh ./bazel-bin/rjaq --docs --manual --shell --units --cargo-tests
./bazel-bin/rjaq --run-tests out/upstream/manual.tests
```

完整测试包含 716 项集成和 REPL 检查、579 个手册示例、100 条 shell 命令和
133 项补充命令行检查。只有原始 Rust 测试套件会直接调用 Rust 内部 API。

文档构建和逐条重放 shell 示例时，驱动程序在临时 PATH 中用 Bash 作为 `sh`，
以保留 logfmt 输入中的反斜杠。
GitHub Actions 为必需的 `core` 任务设置 `RJAQ_CI_UPSTREAM=1`。自升级检查完成后，
任务用同一份已通过证明检查的程序运行 `python3 scripts/ci-upstream.py`。
脚本使用新报告和独立的示例目录，按照固定清单及命令行程序的 SHA-256 核验
1,528 项用例和 1,078 个不同的测试，再用 `--run-tests` 重放生成的手册示例。
每一行 `Testing` 输出都必须与已核验报告里对应编号的过滤器完全一致，
包括重复出现的过滤器和空白字符。最后的汇总数字也必须匹配。
Cargo 对照结果单独统计。任何阶段失败都会让任务失败。

如需在本地单独复现这一步，请先安装上面列出的工具，运行 `./scripts/ci.sh core`，
再从仓库根目录运行 `python3 scripts/ci-upstream.py`。单独运行前一条命令不会下载上游测试依赖。

### 对比两个本地构建

判断是否提速前，先核对受影响的 jq 行为。保留记录顺序、读取、错误和退出码。
列出不匹配的用例，将其排除在速度比较之外。

将 `BEFORE` 和 `AFTER` 设为可信的本地可执行文件，在仓库根目录运行
[离线对比工具](../tests/upgrade.py)。每次运行都要指定新目录。
复现失败时，将用例标识传给 `--case`。

```sh
python3 tests/upgrade.py --before "$BEFORE" --after "$AFTER" --output out/upgrade
python3 tests/upgrade.py --before "$BEFORE" --after "$AFTER" --output out/one --case dotfile
python3 tests/upgrade_checks.py
```

工具在 `report.json` 中记录两端的版本和 SHA-256。每个程序的每条用例都使用独立的
空工作目录，超时时间为 5 秒。退出码 0 表示所选用例全部通过或符合允许的变更，
退出码 1 表示有差异或结果错误，退出码 2 表示准备或调用出错。
工具逐字节检查标准输出、默认标准错误和文件，同时核对状态，能识别两个程序返回
相同错误结果的情况。

本地失败文件（如 `dotfile.json`）包含参数、十六进制编码的标准输入和初始文件，
以及实际和预期输出流与文件。状态为空表示超时。请在本地检查复现文件。
分享时只使用 `report.json`，其中不含路径、输入数据或程序输出。

默认情况下，从 0.14.0 到 0.15.0 的对比会标出两项[已有记录的变更](compatibility.zh-CN.md#脚本调用选项)。
指定 `--allow-known` 后，只有该方向且结果完全符合预期时才会标为 `transition`。
`dotfile` 从 CSV 变为 JSON。`in-place-conflict` 从清空文件并成功退出，
变为拒绝操作并保留原文件。显式指定 `--to csv` 和 `--to json` 时，两端结果仍须一致。

#### 结构化事件

左侧为不支持查询预检的发布版、右侧为包含智能体命令行改动的构建时，
加上 `--agent-cli after`。两端都包含这些改动时，使用 `--agent-cli both`。
默认会对每个程序单独执行 `--check -n true`，静默成功时要求该程序提供新字段。
不支持预检的构建必须以状态码 2 退出，标准输出为空，标准错误只写入
`Error: unknown option: check` 和末尾的 LF。两端都必须保留未读的标准输入，
工作目录也必须保持为空。探测超时或响应不符合预期时，对比会在创建报告目录前停止。

不同构建可能输出相同版本号。检查已知版本组合或预检功能本身时，请明确指定检查范围。
指定范围后仍会探测两端。如果选中的程序返回非零状态或向任一输出流写入内容，
或未选中的程序静默成功，工具会指出哪一端与预期不符，并在生成报告前停止。

```sh
python3 tests/upgrade.py --before "$BEFORE" --after "$AFTER" --agent-cli after --output out/events
```

[事件检查](../tests/upgrade_events.py)逐条核对记录顺序。两端都必须保留帧格式、
必需字段的 JSON 类型和位置信息。允许增加字段，诊断文案和资源测量值也可不同。
峰值必须在预算内。选中智能体接口的构建还必须给出约定的错误码、逻辑计数和一致的
`aggregate` 计划。只有第二个构建使用新接口时，`--explain` 从用法错误
变为成功才记为 `addition`。

报告格式版本 2 记录两端的预检要求。例如，`recovery after stderr[1].status`
表示第二个构建的第一条标准错误记录。JSON 假值不能代替数值 0。
具体脚本行为见[升级指南](scripting.zh-CN.md)。加上 `--discovery` 使用报告格式版本 3，
单独指定哪些构建必须列出选项，与预检要求相互独立。

### 逐项对比内存和耗时

在 Linux 上使用[双构建对比程序](../scripts/compare_builds.py)、GNU time 和 `prlimit`。
将 `BEFORE` 和 `AFTER` 设为可信程序的路径。即使两者显示相同版本，也要分别用
`OLD_SHA` 和 `NEW_SHA` 指定源码提交的完整标识。将 `OLD_HASH` 和 `NEW_HASH`
设为发布产物或验证过的构建中相应可执行文件的 SHA-256 摘要。程序在查询版本前
核对两份摘要，最后一个用例结束后再次核对。每次运行都要选用新输出文件。

首次计算摘要前，程序记录两条路径解析后所指文件的设备号、索引节点号、大小、
内容修改时间和状态变更时间。每次计算摘要、查询版本、预热或正式测量前后，
都会对照初始记录核对两份文件。检查用时不计入测量。发现变化时，程序会指出
哪一侧在哪个阶段发生变化，停止运行且不生成报告。即便恢复原始字节，文件的
状态变更时间仍可能改变。若临时替换没有留下可观察的元数据差异，检查就无法发现。
例如，两次核对之间移走父目录又将其还原，就可能出现这种情况。
请把程序放在本次对比专用的目录中，测量期间保持目录不变。

```sh
python3 scripts/compare_builds.py run \
  --before "$BEFORE" --before-revision "$OLD_SHA" --before-sha256 "$OLD_HASH" \
  --after "$AFTER" --after-revision "$NEW_SHA" --after-sha256 "$NEW_HASH" \
  --output pair.json
python3 scripts/compare_builds.py read pair.json
python3 tests/build_comparison_checks.py
```

默认使用本地小文件跑 25 个用例，加 `--full` 可跑 61 个用例。
[样本生成器](../scripts/paired_cases.py)每次最多写入 64 KiB。
两个程序通过标准输入读取同一批普通文件。测试分别覆盖缺失值、带默认值的下标访问、
事件路径中的有符号分量、选取大值与读取完整记录。完整测量使用 8 和 64 MiB 的
JSON 字符串。CSV 和 TSV 各有 64 KiB、2 MiB 和 16 MiB 的字段，分别放在标识符
前后。分别测量小字段、`length`、大字段和整行。

完整分组测试在 65,536 字节预算下对 30,000 条记录计数，一组只有两个键，
另一组有 30,000 个不同的键。先核对按键排序的计数和 `--group-stats`，
再用 `--no-spill` 对照。若首轮发生溢写，禁止溢写时必须以状态 5 退出，
给出 `spill_disabled` 诊断，且标准输出为空。不可用的计数器记作 `null`，
实测为零的仍记作零。

每个用例先让两个程序各预热一次，再交替安排先后顺序，正式测量五轮。
`--repeats` 可设为 1 到 9 之间的奇数。报告保留每轮包含进程启动的耗时（纳秒）、
GNU time 记录的峰值 RSS（KiB）、块 I/O 计数和可用的分组计数器。
按未舍入的中位数计算变化，增大项标为退化。命令失败时保留结果和样本，
不比较耗时。原本能通过的 `--no-spill` 命令变为失败时，标记为退出状态退化。
读回时无需运行这两个程序，即可复核用例清单、输入输出摘要、行数、诊断、顺序和汇总。
向 `read` 传入相同的提交与摘要选项，可利用独立取得的值核对记录中的构建身份。
证据无效时返回非零状态。

### 拉取请求检查

[GitHub Actions 工作流](../.github/workflows/ci.yml)在每个拉取请求、推送到 `main` 的提交
和手动触发时运行两项任务。合并前请确认最新提交的两项任务都通过。
新推送只会取消同一拉取请求上被取代的旧任务。
`checks` 检查方言、双语文档、图表和发布元数据，还会确认有意构造的错误样例能触发失败，
重放一个失败的差分用例，并离线测试升级、基准和流式测试工具，
确认封存和重新打包时均会拒绝被篡改的选项清单证据。
在仓库根目录运行以下命令即可，无需编译器。

```sh
./scripts/ci.sh check
python3 tests/ci_checks.py
python3 tests/release_checks.py
```

`core` 任务使用[预构建编译器](#构建)构建命令行程序和测试运行器，
核对两份 Rattle 验证产物并运行原生测试。随后复用同一个程序，运行独立命令行套件
（包括流式处理和溢写）、差分和计划器对比，并将程序与自身比较，检查 22 项行为和选项清单。
`--discovery both --current-inventory` 分别按源码预期清单逐项核对两端，双方缺少同一项时也会失败。
这项离线对比无需下载基线、jq 或 jaq。

GitHub Actions 通过 `RJAQ_CI_FORWARD=1` 额外检查从固定 Linux x86-64 发行版升级的行为。
要在本地重放，请在仓库根目录运行 `./scripts/ci.sh core` 后执行 `python3 scripts/ci_forward.py`。
脚本用 curl 下载 0.17.0，在执行前核验其 SHA-256，然后使用 `--agent-cli both --discovery after`
将该发行版与刚通过证明检查的同一份命令行程序进行对比。即使两端版本号相同，也仅应由候选版
列出当前选项。每次运行都检查新生成的报告，要求 22 项通过，另有一项新增的选项发现能力。

用本地编译器时运行 `./scripts/ci.sh core`。计划器不一致时，`out/core/planner/failure.json`
会保存用例，输入保存在 `out/core/planner/input.jsonl`。通常需要重放 `ordinary` 和
`optimized` 两条命令。分组限制检查只重放 `direct`，因为整批读取的对照命令无法执行该限制。
将保存的参数传给 `program` 并送入保存的输入。把报告中的退出状态及同目录下的标准输出、
标准错误文件与预期结果对比。
升级检查失败时会输出用例、报告目录和重放命令。请填入用例名并指定新目录。
发布验证会对比上一发布版和候选版的两个可执行文件，生成新的 `upgrade.json`，
并检查上游测试套件和性能。

### 对比本地 JSONL 工具

请在 Linux 上使用 GNU time、util-linux 和支持 `os.pidfd_open` 的 Python。
从通过审阅的稳定版对比开始。将上一个正式版记录里的 `channel`、
`release` 和 `rjaq` 字段保存到 `previous.json`，将对应配方保存为 `previous.rb`。
独立核验两个发行版、标签对应的提交、配方和下载文件。此项可选对比只用本地文件。

执行前审阅 `plan.json`。在私有的 `paths.json` 里把计划中的工具名映射到绝对路径，
例如 `{"jq":{"program":"/opt/bin/jq"}}`。为身份记录中 `files` 的各项补上路径。
无法取得的程序可以省略。选择分属不同物理核心的可用 CPU 编号及尚不存在的输出路径。

```sh
python3 tests/survey_checks.py
python3 scripts/survey.py plan --before previous.json --formula previous.rb --output plan.json
python3 scripts/survey.py run --plan plan.json --paths paths.json --cpus 0,2 --output report.json
python3 scripts/survey.py read report.json
```

固定输入覆盖投影、稀疏筛选和字符串加算术映射。额外对照检查空结果、看起来像
false 和 null 的字符串、同一条记录中损坏的尾部、合法记录之后的坏记录及查询支持情况。
`rjaq-before`
和 `rjaq-after` 与 jq、jaq、gojq、qj、sjq、zq 使用相同的命令行参数。
yq 的原生命令单列。要增加原生读取器，给 `plan` 传 `--extra extra.json`，
在新工具名下沿用 `plan.json` 中 yq 的结构。每个参数用独立字符串表示，
普通文件名位置填 `{input}`。缺少某项能力时，可把参数对象替换成
`{"reason":"unsupported","evidence":"…"}`，语义不同则注明 `different`。
公开前审阅这些观察记录。

每项用例都对普通文件和管道分别测试，先用第一个 CPU，再用全部指定的 CPU。
探测通过后才计时。第 0 轮预热，随后按打乱的顺序测量五轮。某个工具出现失败样本后，
该项停止继续测量。保留所有已尝试的结果，包括输出不符、缺少相应能力、语义不同、
程序缺失与执行失败。只在分组、输入模式和 CPU 集合相同的完整匹配项之间比较。
`wall_ns` 包括启动和传送输入。用 `cpu_us` 除以换算成微秒的耗时，可估算包含
计时程序在内的平均 CPU 用量。GNU time 记录 `peak_kib` 和进程块 I/O。
这些小用例不强制溢写。`read` 只统计结果，不认证报告。不要公开本机路径映射或未经审阅的记录。

### 离线通用查询基准

在装有 GNU time 的 Linux 上，可以从仓库根目录单独运行以下查询，无需同时运行 AI 基准。
发布 CI 会对候选版和上一发行版分别运行 `general` 和 `equivalent` 两组测试。
只测一个构建时，从下面两条命令中都去掉 `--before "$BEFORE"`。要用同一个程序自检，
可设置 `BEFORE=./bazel-bin/rjaq`。请为 `taskset` 选择一个可用的逻辑 CPU。

```sh
bazel build //:rjaq
python3 tests/bench_queries.py
BEFORE=./out/v0.14.0/rjaq-linux-x86_64
taskset -c 26 python3 scripts/bench-queries.py --suite general --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 > general.jsonl
python3 scripts/bench-queries.py --suite general --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 --check-report general.jsonl
```

`copy`、`dynamic`、`update`、`sort` 和 `input` 共用一份含 200,000 条记录、
共 7,469,780 字节的[乱序追踪数据](../tests/group_scale.py)。`int` 的标准输入为空。
每次运行（包括预热）结束后，Python 都会检查退出码，确认标准错误为空，并将标准输出
与独立计算的答案逐字节比较。计时包括 GNU time 的开销、进程启动、读取输入、写入普通文件
和进程退出。生成输入和检查输出都在计时区间外完成。

每行 JSONL 标明用例和程序角色（`rjaq` 或 `before`）。`positions` 依次记录该用例在随机
打乱的预热轮和各测量轮中的执行位置，从零开始计数。`samples` 保存各轮的耗时（毫秒）
和峰值 RSS（MiB）。`ms` 和 `peak_MiB` 分别为两项的中位数，四舍五入到小数点后三位。
使用相同的可执行文件路径和选项时，`--check-report` 会检查用例是否齐全，核对命令、
执行顺序、摘要、样本和中位数，无需重新计时。

[双构建样本](benchmarks/general-0de13da.jsonl)使用提交 `0de13da` 构建的程序和本地
`v0.14.0` 发布版。两者均输出 `rjaq 0.14.0`，可通过 `binary_sha256` 区分。测试环境为
Linux x86-64 KVM 虚拟机（AMD EPYC 9K65，32 个逻辑 CPU，绑定 CPU 26，Python 3.15.3，
GNU time 1.9）。绑定 CPU 后，宿主机资源争用、时钟频率和缓存状态仍不可控。
这些样本仅用于本地核验。

### 比较过滤器的不同写法

`equivalent` 套件沿用上述计时和校验方法。每轮把所有构建的命令放在一起随机打乱，
每个构建有 14 条命令。只测一个构建时，去掉 `--before "$BEFORE"`。

```sh
BEFORE=./out/v0.14.0/rjaq-linux-x86_64
taskset -c 26 python3 scripts/bench-queries.py --suite equivalent --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 > equivalent.jsonl
python3 scripts/bench-queries.py --suite equivalent --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 --check-report equivalent.jsonl
```

每组（`family`）共用一份输入。Python 逐一核对每种写法（`variant`）的答案，包括末尾的换行符。
三组的基准过滤器分别为 `.usage.total`（4 种字段访问，结果为 314）、
`.rows | map(.n) | add`（4 种求和，结果为 16384）和
`group_by(.call_id) | length`（6 种分组查询，结果为 100000）。
计算 `time_ratio` 和 `rss_ratio` 时，用该写法的耗时和峰值内存中位数，分别除以同一构建、
同组基准写法（`canonical_id`）的对应中位数。计算前保留原始精度，比值保留 6 位小数。
读取完整输入的对照项 `group.ordinary` 的 `control` 为真，不列入优化目标。

[双构建基线报告](benchmarks/equivalent-dbb7fb1.jsonl)使用上述机器，测量了提交 `dbb7fb1`
构建的程序和本地 `v0.14.0` 发布版。排除对照项后，以下三种写法在两个构建中的峰值 RSS
比值均位居前三，表格按当前构建的比值降序排列。

| 查询 | `rjaq` | `before` |
| --- | ---: | ---: |
| `group_by(. \| .call_id) \| length` | 19.316× | 19.351× |
| `group_by(.call_id) \| . \| length` | 15.408× | 15.435× |
| `(group_by(.call_id) \| length) \| .` | 15.407× | 15.441× |

在这些输入上输出相同，不能证明不同写法会产生相同的错误或按相同顺序报错。
仅凭耗时也无法判断执行计划。

### 本地验证与基准测试

发布前，在支持 AVX2、负载较低的 Linux x86-64 机器上检出可信提交，保持工作区干净。
准备好[构建环境](#构建)、上述测试工具、GNU time 和 curl，在 `TMPDIR` 下为大文件和溢写
预留空间。要检查升级到 0.19.0 时的变化，把 `BEFORE` 设为已经核验的 0.18.0
发行版，并使用全新的输出目录。两端都支持预检和选项查询。预期 22 项通过，
选项清单因新增 `--max-row-bytes` 记为一项新增。这些检查不会封存验证包。

```sh
./scripts/ci.sh verify
./scripts/ci.sh bench
python3 tests/upgrade.py --before "$BEFORE" --after ./bazel-bin/rjaq --agent-cli both --discovery both --output out/dev-upgrade
```

GitHub Actions 在必需的 `core` 任务中启用 `RJAQ_CI_SCALE=1`。如需单独重放规模检查，
请在仓库根目录运行 `./scripts/ci.sh core` 后执行 `python3 scripts/ci_scale.py`。
它复用通过验证的命令行程序和 `bench` 的全部负载，在使用前核验固定的 0.10.0 对照程序，
结束后删除临时报告。请在 `TMPDIR` 下为大文件和溢写预留空间。日志记录耗时，
每秒采样一次临时目录所在文件系统的整体可用空间，读数也会受其他进程影响。
CI 不生成发布验证凭据，也不发布性能测量结果。

在 Linux 上排查输入折叠的 RSS 时，请在同一台机器上用通过验证的构建和固定的对照程序，
分别重放 8192 行和 65536 行的用例。

```sh
python3 tests/replay_input_rss.py ./bazel-bin/rjaq --pairs 8 --pages > candidate.jsonl
python3 tests/replay_input_rss.py "$BEFORE" --pairs 8 --pages > control.jsonl
```

每行记录可执行文件的摘要、按启动顺序排列的两个峰值，以及以 KiB 为单位的增长量
（大输入减小输入）。每组交换启动顺序。任一组失败，重放程序都会在记录完所有组后
以状态码 1 退出。峰值必须低于 8192 KiB，增长量不得超过 2048 KiB。这两项检查只依据
GNU time 的读数。可选的 `--pages` 会附上观测到的 RSS 最高时子进程的 `smaps_rollup`
快照，无法采样时记为 `null`。可对比各次运行的 `AnonHugePages`。快照可能错过峰值，
也无法确定历史故障的原因。

Linux 规模检查会在原来的两次输入折叠运行中采样，不会重试。嵌套字段、顶层字段和
条件求和也分别按输入大小配对，失败时只报告对应过滤器的观测值。任一测量或增幅检查失败时，
错误信息会保留能读到的两次 GNU time 峰值和带符号的增幅，单位为 KiB。每种输入还会
列出有效观测次数，以及观测到的 RSS 最高时同一份快照中的 RSS、匿名内存和匿名大页，
单位为 KiB。子进程退出过快、procfs 访问受限或可执行文件不匹配都可能导致无法取得
有效快照，此时错误信息会显示观测次数为零、内存页数据不可用。采样会消耗 CPU 时间，
也可能错过峰值。若运行中断，诊断会列出已有的观测值和已完成的计时读数，检查仍会中止。
检查成功时报告保持不变。单独重放时可去掉 `--pages`，对照未采样的结果。

仅在候选版本号和配方均已提交且工作区干净时执行发布验证。候选版本必须高于从该提交的
父提交回溯找到的上一版标签。例如，[0.16.0 发布提交](https://github.com/Constantine3/rjaq/commit/9a192ca4336db0fefc0c5d82cd9c221c36441012)
对应的上一版为 `v0.15.1`。之后仍输出 0.16.0 的提交，其历史中已包含 `v0.16.0`，
无法重复这次升级。脚本在启动任一 CI 任务前清除旧的成功标记和验证包，核对上一版标签及配方。
候选提交本身无需提前打标签。

```sh
./scripts/setup.sh
tag=v$(./bazel-bin/rjaq --version | cut -d' ' -f2)
python3 scripts/release.py verify "$tag"
```

[发布脚本](../scripts/release.py)依次执行以下步骤。排查失败原因时可以单独运行每一步。

- `./scripts/ci.sh verify` 核对程序和测试运行器的 Rattle 验证产物，运行原生测试、
  命令行测试和固定种子的[差分测试](../tests/differential.py)，并核对指定版本的 jaq 用例清单。
  上游测试驱动会对照固定版本的源码核对签名，并对覆盖 234 个名称、261 个签名的
  2,183 个输入执行一轮比较。单独运行 `./scripts/test.sh --reference` 仍会执行过滤器比较。
  用 `JAQ_SOURCE` 复用本地克隆，或用 `JAQ_REFERENCE` 复用匹配的参考程序。
- `./scripts/ci.sh bench` 校验 0.10.0 基线的 SHA-256，运行流式处理、长响应和分组规模测试，
  再对比两个程序在内存预算、摘要和轨迹场景中的性能。用 `RJAQ_BASELINE` 复用已下载的程序。
  测量期间暂停其他负载。
- `tests/upgrade.py` 比较候选版本和上一发布版。发布脚本核对 `upgrade.json` 中的
  两端程序信息和每条用例结果。

所有步骤都通过，且源码提交、编译器和可执行文件一致后，脚本会生成 `out/ci/verification.zip`。
可用 `--verification DIR` 或 `CI_REPORTS` 指定其他报告目录。压缩包包含构建信息、
原生测试结果、差分测试种子与用例数、逐例上游报告，以及 `performance/` 下的原始性能样本。
每对采样值依次为耗时（毫秒）和峰值 RSS（MiB）。报告还记录吞吐量、溢写字节数和归并轮数。
从 0.16.0 起，验证包的 `licenses/` 目录包含 [MIT 许可证](../LICENSE)和
[第三方声明](../THIRD_PARTY_NOTICES.zh-CN.md)。再分发二进制文件时，请随附此目录。
新生成的验证包同时包含英文和简体中文声明。重新打包解压后的验证包时，请完整保留
这个目录及其原始文件。核验旧版本时，请使用对应标签中的说明。

差分对比失败时，`differential/` 会在本地保留种子、参数、输入、标准输出、标准错误和退出码，
供重放使用。单独运行任一步骤都会使本地 `verified.sha256` 清单失效，发布前需重新运行完整命令。
解压报告后，在解压目录根部运行 `sha256sum -c verified.sha256` 即可校验文件。
