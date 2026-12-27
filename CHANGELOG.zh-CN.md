# rjaq 变更记录

[<img src="docs/rjaq-logo.png" width="92" align="right" alt="rjaq 首页">](README.zh-CN.md)

[English](CHANGELOG.md) | 简体中文

升级前请用 `rjaq --version` 确认当前版本。各版本号均链接到
[GitHub Releases](https://github.com/Constantine3/rjaq/releases) 上的原始发布说明，
可在那里下载二进制文件和校验文件。日期按 UTC 记录。

## 尚未发布

- XML 输入和 `fromxml` 现在会拒绝同一元素上的重复属性名，避免编辑时只保留
  最后一个值。jaq 目前仍会保留最后一个值。不同元素可以继续使用相同的属性名。
- 命令行使用 `--to toml` 导出时，现在会拒绝超出 64 位有符号整数范围的整数和
  会让 binary64 溢出的十进制数。`-o` 或 `-i` 写入失败时会保留原文件。显式 TOML
  `inf` 和 `nan` 仍受支持。使用 `totoml` 的脚本仍可在 `fromtoml` 处捕获范围错误。
- TSV 输入的最后一条记录没有换行符时，现会保留末尾未配对的反斜杠，文件编辑时也不会改变
  该字段的字节或字符串类型。
- YAML 会保留紧跟在数字后的 `#` 及其后面的文字。读取或原地编辑时，
  `+1#x` 和 `+1#y` 仍是两个不同的键。`12 # note` 中的空格仍能将数字和注释分开。
- 使用 `--json-errors` 时，若 `--rawfile` 或 `--slurpfile` 绑定失败，
  `file` 会保留原始路径，包括读取的 JSON 无效的情况。
- 开发版支持单独运行 `--capabilities`，用 JSON 列出长选项。与其他选项或过滤器混用时返回 2。
  参见[脚本示例和旧版兼容方法](docs/scripting.zh-CN.md)。
- 输出 XML 时，属性值中的 `<` 会写成 `&lt;`，已有的实体引用保持不变。
  读回属性时会保留 `&lt;` 的写法。
- 使用 `--json-errors` 时，捕获输入错误会同时丢弃它的位置和 `invalid_input`
  错误码。之后的求值错误即使消息相同，也会保留自己的分类。
- `--help` 现在说明 `-n` 会对每个文件运行一次，`-s` 会保留 TOML 文档对象。
  输入处理行为保持不变。
- 用 [`tests/upgrade.py --discovery`](docs/scripting.zh-CN.md) 比较版本号相同的构建所提供的选项。
  首次提供清单只记为一项新增。移除选项会导致对比失败。
- 读取 CSV、TSV、logfmt、CBOR 记录或通过 `input`、`inputs` 读取时，读取失败现返回 2，
  类别为 `io`。记录格式错误仍返回 5。参见[升级检查](docs/scripting.zh-CN.md)。
- 使用 `//` 选择路径时，`input` 或 `inputs` 未被捕获的读取错误现会中止编辑，
  避免 `path`、`=` 或 `|=` 将文件替换为空文件。参见[升级说明](docs/scripting.zh-CN.md)。
- `reduce` 和 `foreach` 首次读取 `input` 失败时，即使初始表达式没有产生值，
  也会报告错误，避免 `-i` 或 `-o` 将文件清空。
- XML 读写会保留 `SYSTEM` 和 `PUBLIC` 标识符的引号。
  `doctype.external` 字符串现在包含引号。[自行构造该字段](docs/guide.zh-CN.md)时也要加引号，
  否则输出会失败。
- 读取 XML 时，即使注释、处理指令或声明的引号内含有 `]` 或 `]>`，也会保留完整的
  `DOCTYPE` 内部子集。旧版可能返回被截断的首个节点，并且无法读取后面的根元素。
- [发布验证](docs/guide.zh-CN.md)在封存和重新打包后续候选版时，会核对 `upgrade.json`
  中的选项数量和摘要。0.17.0 验证包仍按原有 22 项用例检查。
- [安装检查](docs/guide.zh-CN.md)在直接安装、Homebrew 全新安装和升级前后分别核对选项清单。
  重跑失败时会清除本地演练记录。
- 导入模块的头部出现语法错误时，`--json-errors` 会在 `file` 中报告出错的模块，
  在 `byte` 中给出从该文件开头算起的 UTF-8 字节偏移。
- 输出 YAML 时，含 U+FEFF 的键和字符串会加引号，避免把数据中的字符误读为字节顺序标记，
  或把它后面的文字误读为文档标记。
- 输出 YAML 时，键和字符串中的 U+0080–U+0084、U+0086–U+009F、U+FFFE 和 U+FFFF
  现在会被转义，原本就需要加引号的文本也一样。导出或原地编辑后，其他 YAML 读取器
  也能读取这些值。
- 输出 YAML 时，`--indent 0` 会使用流式写法来保留映射和序列的嵌套关系。
  通过输出文件名自动选择 YAML 时也适用。
- 使用 `--seq --stream` 时，`fromstream(inputs)` 和[逐行过滤器](docs/guide.zh-CN.md)
  会在解析出错后丢弃未完成的值，避免坏记录中的字段影响下一个结果或退出码。
- 读取 YAML 时，单独一行的根锚点之后的映射或序列会保留其集合类型。
  使用恒等过滤器原地编辑时也能保留原有结构。
- 文档启用 rjaq 标志。所有[基准图表](docs/ai-benchmarks.md#stable-releases)均用陶土橙突出
  rjaq，在浅色和深色模式下都直接标注各工具的测量值。

## [v0.17.0](https://github.com/Constantine3/rjaq/releases/tag/v0.17.0) · 2026-12-25

- 连接数据源之前，用 `--check` 检查查询，用 `--explain` 查看选定的输入计划。
  两者都可能读取过滤器文件、模块和绑定文件，无法预测数据错误或内存峰值。
- `--json-errors` 增加 7 个[诊断码](docs/guide.zh-CN.md)。`--group-stats`
  现在按文件报告计划、输入值数、首阶段分组数和输出值数。请兼容 0.16.0 的缺失字段。
  参见[升级示例](docs/scripting.zh-CN.md)和[命令行测试](tests/agent_cli.py)。
- [计划器合约](src/planner.rt)在已识别首阶段的前提下，验证适用条件和对不支持的限制的拒绝逻辑。
  流水线识别、实际磁盘用量和任意数据的执行结果不在这项证明范围内。

[智能体命令行对比及原始样本](docs/ai-benchmarks.md#agent-cli-integration-on-bd1c4a1)涵盖开发版
`bd1c4a1` 和 Linux x86-64 发行版。两者均显示 `rjaq 0.16.0`。所有测量均在同一台主机上完成。

- 在 6 项通用查询中，开发版耗时中位数增加 0.02% 至 8.90%，峰值常驻内存最多增加 0.113 MiB。
- 在该开发版中开启 `--group-stats` 后，内存分组的耗时中位数增加 0.231 毫秒，
  溢写到磁盘时的耗时中位数减少 0.506 毫秒。

## [v0.16.0](https://github.com/Constantine3/rjaq/releases/tag/v0.16.0) · 2026-12-25

可从 v0.15.1 直接升级。本版同时改进了分组和宽表输出，并新增 jq 过滤器和 ASCII 输出。

### 过滤器与输出

- 用 `builtins` 列出可用的 `name/arity` 签名。`IN/1` 和 `IN/2` 在首次匹配时停止，
  匹配前遇到的错误会向上传递。
- `INDEX` 将键转为字符串，每个键保留最后一行。`JOIN` 要求键为字符串，
  数字 ID 请先用 `tostring` 转换。`JOIN/2` 将结果收集到一个数组中，
  `JOIN/3` 和 `JOIN/4` 则流式输出。
- `format(name)` 可在运行时选择格式化器。`html`、`sh` 和 `csv` 保留嵌入的 NUL，
  jq 1.8.2 会将其替换为 `\0` 这两个字符。
- `-a` 或 `--ascii-output` 转义 JSON 键和字符串中的非 ASCII 字符。
  即使配合 `-r` 或 `-j` 使用，字符串也会加上引号。该选项仅支持 JSON、`raw`
  和 `raw0` 输出。详见[使用指南](docs/guide.zh-CN.md)和[命令行测试](tests/agent_cli.py)。

### 分组与宽表输出

- 未设置分组预算时，分组计算 `min_by` 或 `max_by` 产生的单个非整数结果
  只会改变[最多 256 个分组](docs/ai-benchmarks.md#mixed-winners-in-grouped-logs)的存储方式。
  非整数结果较少时可节省内存，小数密集时耗时可能增加。
- [宽表汇总](docs/ai-benchmarks.md#wide-summary-objects)现在按输出位置查找聚合结果。
  对[已载入内存的数组执行 `map`](docs/ai-benchmarks.md#literal-fields-in-materialized-map) 时，
  `.x.y` 和 `.x["y"]` 这样的固定路径共用同一套优化后的字段投影逻辑。

[升级对比的 44 项查询](docs/ai-benchmarks.md#upgrade-measurements-for-group-and-projection-queries)在两个 Linux x86-64 发行版上的输出完全一致。
与 v0.15.1 相比，7 次运行的中位数有以下变化。

- 400,000 个分组中只有一个分组的结果为小数时，峰值常驻内存从 45.602 降至 18.164 MiB。
  全为整数时，耗时增加 2.1%，峰值常驻内存增加 0.3%。
- 在 2,048 个字段中重复计算长度，耗时减少 78.7%。用方括号路径读取 64 个字段，
  耗时减少 79.8%。读取 16 和 32 个字段时，峰值常驻内存最多增加 0.3%。动态查找耗时增加 2.7%。

### 项目与分发

- rjaq 现采用 [MIT 许可证](LICENSE)。`verification.zip` 包含许可证和
  [第三方声明](THIRD_PARTY_NOTICES.md)。
- 新增[贡献指南](CONTRIBUTING.zh-CN.md)、[问题反馈表单](https://github.com/Constantine3/rjaq/issues/new/choose)
  和[私下报告安全问题的说明](SECURITY.md)。
- [拉取请求](.github/workflows/ci.yml)合入 `main` 前必须通过 `checks` 和 `core`。
  这两项任务会构建 rjaq、核对 Rattle 证明，并运行原生、命令行、流式和差分测试。

## [v0.15.1](https://github.com/Constantine3/rjaq/releases/tag/v0.15.1) · 2026-12-25

- **如果需要生成宽对象，建议从 v0.15.0 升级。** 在管道或局部恒等过滤器之后构造上千个字段，
  可能耗尽栈空间，导致程序退出且没有输出。[#98](https://github.com/Constantine3/rjaq/pull/98)
  修复了这一问题，适用于键名固定且求值器能判定只产生一个结果的字段。
- [回归测试](tests/agent_cli.py)覆盖 1,024 和 2,048 个字段。
  动态计算的键和产生多个结果的表达式仍使用递归。

## [v0.15.0](https://github.com/Constantine3/rjaq/releases/tag/v0.15.0) · 2026-12-25

- **在 v0.14.0 中，原地改写文件时请单独使用 `-i`。** 同时使用 `-o` 并把输入文件
  指定为输出目标时，可能清空该文件。v0.15.0 发现路径冲突时会在改写任何文件前
  以状态码 2 退出。后续文件写入失败时，先前完成的替换仍然保留。
- 新增 `trimstr` 和 `totype`。文件名恰好为 `.csv` 时，默认输出格式改为 JSON。
  使用 `.data.csv` 这类文件名时仍输出 CSV。
- 使用 `--json-errors` 时，输出失败会标明
  目标路径，导入模块中的过滤器语法错误会标明模块路径和字节偏移。

### 流式查询日志

以下优化随 v0.15.0 发布。测量时使用的[开发版](docs/ai-benchmarks.md#input-planner-integration)仍显示 `0.14.0`。

- [固定路径](docs/ai-benchmarks.md#fixed-object-paths)、[带默认值的字段](docs/ai-benchmarks.md#fixed-fields-with-defaults)
  和 [`select` 中的嵌套字段](docs/ai-benchmarks.md#nested-fields-in-select)可以跳过大段提示词。
  提示词为 32 MiB 时，嵌套字段筛选的峰值常驻内存从 34.312 降至 2.066 MiB。
  对照查询 `reduce inputs` 的耗时增加 7.49%。
- [数组求和](docs/ai-benchmarks.md#streaming-map-and-add)遇到括号或恒等过滤器时仍可流式处理。
  对 65,536 条 JSONL 记录中的[可选计数器求和](docs/ai-benchmarks.md#summing-optional-counters)，
  峰值常驻内存从 93.844 降至 4.602 MiB。整数加法对照查询耗时增加 2.18%。
- 使用恒等过滤器[统计不同分组的数量](docs/ai-benchmarks.md#counting-distinct-groups)时，
  处理 200,000 行的峰值常驻内存为 6.094 MiB。通用对照查询耗时增加 0.52% 至 7.16%。
  [显式设置分组上限](docs/ai-benchmarks.md#explicit-group-limits)仍需使用受支持的过滤器写法。

## 早期版本

### 2026-12-23

- [v0.14.0](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0) 新增 `tostream`、`fromstream` 和 `truncate_stream`，并通过 `--seq` 支持 JSON 文本序列。
  [发行版基准](docs/ai-benchmarks.md#stable-releases)对比了 rjaq、jq 和 jaq 的 45 项查询。
- [v0.13.0](https://github.com/Constantine3/rjaq/releases/tag/v0.13.0) 为脚本调用新增 `--jsonargs`、`--unbuffered` 和 `--json-errors`。
- [v0.12.0](https://github.com/Constantine3/rjaq/releases/tag/v0.12.0) 减少嵌套分组的写入量，按运行处理重试，按轨迹处理追踪区段。
  处理 [2,048 条轨迹](docs/ai-benchmarks.md#trace-count-and-trace-size)时，两项查询的峰值常驻内存均降至 6 MiB 以下。
  重试统计和追踪区段关联的临时写入量分别增加 14.5% 和 11.7%。
  [嵌套计数加快，再次分组变慢](docs/ai-benchmarks.md#two-binary-comparison)。

### 2026-12-20

- [v0.11.0](https://github.com/Constantine3/rjaq/releases/tag/v0.11.0) 支持在分组预算下流式汇总 token 用量和 MCP 调用。
- [v0.10.0](https://github.com/Constantine3/rjaq/releases/tag/v0.10.0) 将预算扩展到后续分组阶段，并新增 `--group-stats`。
- [v0.9.0](https://github.com/Constantine3/rjaq/releases/tag/v0.9.0) 让嵌套排序和暂存的 JSON 输出共享预算。
- [v0.8.0](https://github.com/Constantine3/rjaq/releases/tag/v0.8.0) 加快磁盘归并，分别限制嵌套分组和输出的缓冲区大小。
- [v0.7.0](https://github.com/Constantine3/rjaq/releases/tag/v0.7.0) 新增 `--max-group-bytes`、`--spill-dir` 和 `--no-spill`。
- [v0.6.0](https://github.com/Constantine3/rjaq/releases/tag/v0.6.0) 用更紧凑的索引为乱序快照分组。
- [v0.5.0](https://github.com/Constantine3/rjaq/releases/tag/v0.5.0) 支持流式处理长字符串，以及使用 `max_by` 和 `min_by` 的分组查询。
- [v0.4.0](https://github.com/Constantine3/rjaq/releases/tag/v0.4.0) 支持一次扫描计算数组的多项统计值。
- [v0.3.0](https://github.com/Constantine3/rjaq/releases/tag/v0.3.0) 支持在 `select` 后提取固定字段时仅读取筛选和输出所需的字段。
- [v0.2.0](https://github.com/Constantine3/rjaq/releases/tag/v0.2.0) 新增 `sum`，支持对数组和 JSONL 进行增量聚合。
- [v0.1.0](https://github.com/Constantine3/rjaq/releases/tag/v0.1.0) 首次发布预编译的 Linux x86-64 可执行文件。
