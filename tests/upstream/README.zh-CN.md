# 用 rjaq 运行 jaq 集成测试

[English](README.md) | 简体中文

测试驱动程序将 [jaq 的 6ff4cef 版本](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc)
导出到临时目录，并在那里编译适配器。测试依赖 Rust。每个用例运行所选可执行文件的副本。
只要有用例失败或测试清单发生变化，驱动程序就会以非零状态退出。
参见[驱动程序源码](run.py)和 [jaq 许可证](../../docs/licenses/jaq-MIT.txt)。

请在 Linux 上使用 Python 3.9+、Git、tar、GNU timeout、Expect 和 rustup。
构建 rjaq 后，在仓库根目录运行以下命令。

```sh
rustup toolchain install nightly-2026-08-15
./scripts/test-upstream.sh ./bazel-bin/rjaq
```

驱动程序在 `out/upstream/` 下缓存 Git 仓库和 Cargo 构建产物。
传入 `--source /path/to/jaq` 可使用包含指定提交的本地 Git 仓库。
设置 `CARGO_TARGET_DIR` 可更改构建缓存的位置。每次调用待测程序的超时时间为 10 秒，
每个普通输出文件的大小上限为 16 MiB。可用 `--timeout SECONDS` 调整超时时间。

## 手册示例和 shell 命令

生成额外的 579 个示例时，驱动程序遵循上游 `docs/Makefile` 的输入顺序，
使用 `snippets.jq`、`jq-tests.jq` 和上游的 `Tests` 迭代器。
它会用固定的 SHA-256 校验生成的样例集。默认情况下，驱动程序会构建指定版本的参考程序来生成样例。
也可通过 `--reference /path/to/jaq` 提供预先构建好的参考程序。

```sh
cargo +nightly-2026-08-15 install jotdown@0.10.0 --features=cli --locked
./scripts/test-upstream.sh ./bazel-bin/rjaq --docs --manual --shell --units --cargo-tests
./scripts/test-upstream.sh ./bazel-bin/rjaq --units \
  --manual-tests out/upstream/manual.tests --shell-tests out/upstream/shell.tests
```

最后一条命令复用已经生成的样例。要单独检验待测程序自己的测试文件解析器，请运行
`./bazel-bin/rjaq --run-tests out/upstream/manual.tests`。

可选的 `--shell` 参数会在临时工作目录中通过 `sh` 运行手册里经过审阅的 100 条命令。
这需要 `/usr/bin` 或 `/bin` 中的标准 Unix 工具，包括 `yes`、`cat`、`date`、`seq`、
`touch` 和 `rm`。驱动程序将一个专用目录放在 `PATH` 开头，让命令以 `jaq` 的名称调用所选程序。
`--shell` 和 `--shell-tests` 都会先严格校验输入的 SHA-256，再用上游的
`shelltest.rs --highlight` 解析输入。命令和预期输出行均取自该解析器。
无论运行 Makefile 的 shelltest 还是逐例重放，驱动程序都在专用 PATH 中用 Bash 作为 `sh`，
让 `echo` 保留已审阅的 logfmt 输入中的反斜杠。驱动程序与上游检查器一样合并标准输出和标准错误，
并要求命令成功退出。由于有两个示例会持续读取 `yes` 生成的无界输入，
运行 shell 示例时每个进程的地址空间上限为 1 GiB。

## 原版 Makefile

用 `--docs` 让待测程序参与上游文档的完整构建。这需要 GNU Make、sed、标准 Unix 工具和
jotdown 0.10.0。驱动程序会在刚导出的源码树中运行未经修改的 `docs/Makefile`，
此时尚未安装任何测试适配器。

```sh
./scripts/test-upstream.sh ./bazel-bin/rjaq --docs
```

待测程序先生成 `snippets.json`。驱动程序校验完整手册测试流和已审阅的 shell 命令流的 SHA-256，
随后用同一待测程序运行 `make -k all`。这一步会构建 `MANUAL.xhtml` 和 `jaq.1`，
执行待测程序自己的 `--run-tests` 和上游 shell 测试程序，并检查内部链接。
两份文档均须非空，579 个过滤器示例和 100 条 shell 命令均须通过，链接检查必须返回 `[]`。
每次调用 Make 的超时时间为十分钟。

Makefile 是一项独立检查，其结果不计入 JSON Lines 报告。
要查看逐例结果，请加上 `--manual --shell`。这两个选项使用参考程序生成的输入进行对比，
每个示例只计一次。

## 报告的统计口径

| 待测程序的检查项 | 用例数 | 测试组数 |
| --- | ---: | ---: |
| 默认的集成测试和 REPL | 716 | 376 |
| `--manual` 增加的手册示例 | 579 | 579 |
| `--shell` 增加的命令 | 100 | 100 |
| `--units` 增加的命令行探针 | 133 | 23 |
| 同时启用三个选项的合计 | 1,528 | 1,078 |

一个测试组中的所有用例都通过，该组才算通过。
JSON Lines 报告默认写入 `out/upstream/results.jsonl`，每行记录一个用例，
包括上游修订版本、待测程序的 SHA-256、测试套件、测试名称、用例编号、结果和诊断详情。
可用 `--report PATH` 更改输出路径。
[CI 校验程序](../../scripts/ci-upstream.py)使用新生成的报告，
先核对[固定测试清单](inventory.py)和待测程序的摘要，再用 `--run-tests` 重放生成的手册示例。

- `jaq-core`、`jaq-std`、`jaq-json` 和 `jaq-fmts` 保留原有的过滤器测试主体、宏和预期值，
  通过适配后的 `yields` 函数运行。测试按上游 `jaq_json::Val` 的语义解析并比较待测程序的输出。
  对于预期的运行时失败，退出状态必须为 5，去掉命令行前缀后错误消息也必须匹配。
- 基准输出测试保留原有的参数列表、测试数据和空白字符比较规则。
  格式测试通过等价的命令行读写操作检查 CBOR、XML、TOML 和 logfmt。
  上游解码器还会读回编码后的 CBOR。
- 在临时环境中运行未经修改的 REPL Expect 脚本。
  手册示例通过命令行逐个求值，以便逐例报告结果。
- 补充的 `--units` 检查覆盖与上游 20 个 Rust 单元测试和两个文档测试相关的命令行行为，
  还会检查深度尾递归。它们复用原有的 logfmt、YAML、浮点数和编译器输入。
  对于私有 API，通过去重、编译、大规模归约和惰性求值等可观察的效果进行检查。
  编译器调用标记、指针生命周期、精确哈希值和转换前的浮点位模式等 Rust 内部细节，
  仍由原版 Cargo 测试覆盖。

如需对照，可将指定版本的 jaq 可执行文件作为待测程序。
可选的 `--cargo-tests` 还会在安装任何适配器前，在原样导出的 jaq 源码树中运行
`cargo test --workspace --locked`。Cargo 对照测试和原生 Rattle 证明均单独统计，不计入命令行用例总数。

## 补充探针与上游源码的对应关系

生成的 `unit_probes.rs` 套件包含 87 个用例，`unit_formats.rs` 包含 46 个。
以下对应关系基于指定版本的工作区在 x86-64 Linux 上的默认功能集。

`--units` 还会针对刚导出的源码运行 [registry.py](registry.py)。
这项独立的编译器检查从原生注册项和 jq 定义中提取 235 个名称对应的 262 个签名。
每次调用都放在不会执行的分支中，以便检查名称和参数个数的解析，同时避免实际执行过滤器。
未知名称和多传一个参数的 `length` 都必须以状态 3 失败。注册清单不匹配时，驱动程序会停止。
这些探针单独报告，不计入逐例统计。

如果通过 `--manual`、`--shell` 或 `--reference` 提供了参考程序，
`--units` 还会运行 [filters.py](../filters.py)。除在 Expect 下运行的 `repl/0` 外，
它会核对实际测试的签名与导出的清单是否一致。对确定性过滤器，逐字节比较紧凑格式的输出。
对特殊函数，按数值容差比较。对进程控制过滤器，检查退出状态、标准输出和标准错误。
时钟读数必须落在调用的起止时间范围内，允许一秒的误差。
这 2,183 次额外对比独立于完整上游报告中的 1,528 个用例。

| jaq 中的来源 | 测试组数 | 用例数 | 在 rjaq 中观察的行为 |
| --- | ---: | ---: | --- |
| `jaq-core/src/compile.rs` | 1 | 7 | 在空输入上编译相同的过滤器。其中有几个在非空输入上无法终止。 |
| `jaq-core/src/filter.rs` | 1 | 1 | 用 `first` 在发生错误前停止。 |
| `jaq-core/src/load/prec_climb.rs` | 1 | 1 | 在混合算术表达式中遵循运算符优先级。 |
| `jaq-core/src/rc_list.rs` | 1 | 9 | 遍历含三个元素的列表，跳过元素并按索引取值。 |
| `jaq-core/src/rc_lazy_list.rs` | 1 | 1 | 对 100,000 个值求和并正常退出。 |
| `jaq-json/src/num.rs` | 2 | 12 | 检查负索引和越界索引，并对数值对去重。 |
| `jaq-std/src/lib.rs` | 1 | 52 | 对 13 个浮点输入检查四种舍入操作。 |
| `jaq-fmts/src/read/logfmt.rs` | 9 | 9 | 解码原始记录，包括带引号和格式错误的键。 |
| `jaq-fmts/src/write/logfmt.rs` | 2 | 9 | 将原始字符串编码为字段值。 |
| `jaq-fmts/src/write/yaml.rs` | 1 | 28 | 按上游原有预期检查 YAML 输出中的引号。 |
| `jaq-core/src/lib.rs` 和 `load/mod.rs` 文档测试 | 2 | 2 | 运行示例中的过滤器并比较输出流。 |
| 额外的尾递归检查 | 1 | 2 | 执行 100,000 次直接尾调用和嵌套尾调用。 |
