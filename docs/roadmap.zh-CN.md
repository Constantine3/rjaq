# rjaq 路线图

[English](roadmap.md) | 简体中文

下一阶段优先改进面向智能体工具的命令行接口，并在长轨迹和模型日志上验证其行为。
[AI 基准测试](ai-benchmarks.md)跟踪耗时和峰值常驻内存（RSS）。

以下版本号暂定，体现工作优先级。具体范围和时间取决于正确性检查、实测结果和
Rattle 工具链的支持。每次发布都应带来用户可感知的改进，并在发布说明中给出验证依据。

## 拉取请求与发布

[工作流](../.github/workflows/ci.yml)在每个拉取请求上检查方言、双语文档、图表和发布脚本。
发布前[在本地验证候选程序](guide.zh-CN.md)，运行 Rattle 证明、原生测试、命令行测试、
差分测试、[上游测试](../tests/upstream/README.md)和性能对比。
随版本发布 `verification.zip`，方便读者比较耗时、峰值 RSS、吞吐量和溢写开销。

## 0.15.0 候选版 · 文件保护与日志查询

- 在首次替换前拒绝 `-i` 和 `-o` 的路径冲突，[保护输入文件](../tests/agent_cli.py)。
  输出失败时标明目标路径，过滤器语法错误时标明模块和字节偏移。
- 支持 `trimstr` 和 `totype`。[兼容性说明](compatibility.md)介绍了隐藏文件和文件替换行为的变化。
- 用通用求值器[核对流式执行计划](../tests/planner.py)。
  [源码构建的测量结果](ai-benchmarks.md#input-planner-integration)和
  [指定发行版的对比数据](ai-benchmarks.md#stable-releases)分别记录。

## 长期跟踪 · 1.0 之前的稳定性与支持范围

以下目标可在不同的 0.x 版本中独立交付。具体改动有了可验证的验收标准后，再单独开 issue。

- 明确哪些命令行选项、输出格式、退出码、诊断字段和内存限制保持稳定。
  为每项承诺关联测试或示例，列出扩展功能以及[与指定版本 jaq 和 jq 的差异](compatibility.md)。
- 用中英双语说明兼容性变更、弃用流程、维护版本、已测试平台、工具链版本和回归问题的报告方式。
- 为解析器状态、字段选择和聚合补充 Rattle 合约。
  在[使用指南](guide.zh-CN.md)中区分已证明的性质和仅由测试覆盖的行为。
- 测量自举成本，记录复用编译器的方法。在经验证的工具链可用后重新评估 macOS 和 Linux ARM64。
  增加平台支持前，记录构建、证明、测试和安装结果。
- 项目所有者确定许可证后，加入批准的许可文本，并用中英双语说明许可政策。
- 其他探索方向包括更多输入格式的增量解析，以及 REPL 编辑与补全。

## 已发布的里程碑

### 0.4.0 · 流式摘要

- 在 JSON 数组和 JSONL 中按条件筛选、计数和求和。
- 一次扫描提取多个字段，同时计算多项统计值。
- 按状态、工具或运行分组，保留组键和累加器，遵循 `group_by` 的排序和比较规则。
- 对比 0.3.0 以及 jq、jaq 稳定版，检查格式错误、重复键、空结果、混合类型组键和报错顺序。

### 0.5.0 · 超长字符串与乱序轨迹

- [规模测试](../tests/stream_scale.py)覆盖 1 GiB 单个字符串的路径和长度查询，
  峰值常驻内存低于 8 MiB。需要原值时保留完整内容，未选中的字符串也会校验。
- 用 `max_by` 保留每组最新快照，区分重试、缺失记录和重复上报。
  用 `--max-groups` 限制首个流式分组表。有序键可以省去额外的查找索引。
- 提供 Claude、OpenAI 和 Codex 的 token 用量、OpenTelemetry 追踪区段和 MCP 工具
  [示例](../examples/ai/)。对比 0.4.0 和 jq、jaq 稳定版的 29 个场景。

### 0.6.0 · 大规模乱序分组

- 为每个不同的键索引一次位置。紧凑存储整数 ID 和由两个整数构成的快照，
  复用索引空间完成最终排序。
- 在支持的 `-s` 分组查询中，直接对 `map` 结果执行末尾的 `add`、`sum` 或 `length`。
  保持同序号记录的取舍、混合键的相等判断和报错顺序。
- 用 35 个 AI 场景对比 0.5.0 和 jq、jaq 稳定版。
  [规模测试](../tests/group_scale.py)覆盖 100,000、1,000,000 和 10,000,000 个
  交错上报的调用 ID，并检查峰值常驻内存是否超出预算。

### 0.7.0 · 分组溢写与父节点查找

- 对首个支持的 `-s` 分组或去重计数启用 `--max-group-bytes`，支持 `--spill-dir`、
  `--no-spill` 和跨分段的 `--max-groups`。验证稳定归并、错误处理、磁盘写入失败和清理。
- 为 OpenTelemetry 父节点查找复用字符串索引。对比 0.6.0 和 jq、jaq 稳定版，
  补充 [SWE-smith 与 BFCL 公开数据基准](ai-benchmarks.md#public-data)。
- [规模测试](../tests/group_scale.py)对比 200,000 和 1,000,000 个键在默认设置与
  4 MiB 排序缓冲区下的耗时和峰值常驻内存。

### 0.8.0 · 减少溢写开销并限制嵌套分组和输出

- 紧凑存储整数快照，归并时转发已编码的记录。优化稀疏数字 ID 和字符串 ID
  的排序与汇总。整数结果可精确求和时，跳过最终排序。
- 对每个嵌套分组排序缓冲区和最终 JSON 输出缓冲区分别应用 `--max-group-bytes`。
  支持数组和末尾为 `.[]` 的输出，验证写盘错误、退出码和最后一组失败时的行为。
- 对比 0.7.0、jq 和 jaq 稳定版。复测 SWE-smith、BFCL 和合成轨迹，
  新增[嵌套分组及大结果测试](ai-benchmarks.md#nested-groups-and-output)。

### 0.9.0 · 轨迹筛选与分组共享预算

- 每个输入流只编译一次简单的筛选条件，直接从输入缓冲区读取所需字段，
  并在处理 OpenTelemetry span 时复用相邻记录的复合键。
- 首层排序、嵌套排序和暂存的 JSON 输出共享 `--max-group-bytes`，
  优先溢写同级统计中占用最大的缓冲区，验证达到共享上限时 `--no-spill` 的行为。
- 在合成 AI 日志、SWE-smith、BFCL 和[多项嵌套统计](ai-benchmarks.md#nested-groups-and-output)上
  对比 0.8.0、jq 和 jaq 稳定版。

### 0.10.0 · 轨迹筛选内存与后续分组

- 在轨迹筛选条件通过后直接执行固定投影，对比简单筛选和复合筛选相对 0.9.0 的
  峰值常驻内存中位数。
- 将 `--max-group-bytes` 扩展到保留的单组状态、归并缓冲区、支持的后续分组、
  归约、字段映射、逆序读取和输出。测试同时占用、并列排序、宽键和末尾报错。
- 增加 `--group-stats`，报告溢写流量、归并深度和各项内存峰值。
  用 7 项[预算测试](ai-benchmarks.md#nested-groups-and-output)、公开数据集和
  合成日志与 0.9.0、jq 和 jaq 稳定版对比。

### 0.11.0 · Token 用量、MCP 与二次分组

- 启用 `--max-group-bytes` 时，[用量](../examples/ai/usage.jq)与
  [MCP](../examples/ai/mcp.jq) 汇总逐组处理已去重的快照。
  用量统计保留缺失计数。MCP 单独统计未完成调用，同一次调用的多种错误只计一次。
- 二次分组的键较少时，`group_by(.) | map(length)` 先计数，再对不同的键排序。
  索引计入共享预算，切换到磁盘排序时保留计数。
- [#7](https://github.com/Constantine3/rjaq/issues/7) 增加了 1×、4×、16×
  [规模测试](ai-benchmarks.md#streaming-summaries-and-repeated-grouping)。
  在 1 MiB 分组预算下，16× 的两个完整查询均报告 `materialized=false`，
  峰值 RSS 中位数均低于 5 MiB。

### 0.12.0 · 嵌套分组与复杂轨迹

- [#8](https://github.com/Constantine3/rjaq/issues/8) 让嵌套分组共享整数投影，减少归并写入。
  全部 7 项[预算基准](ai-benchmarks.md#nested-groups-and-output)的峰值 RSS 中位数均低于 16 MiB。
- 按运行处理[重试](../examples/ai/trace-latest.jq)，逐条轨迹处理
  [OpenTelemetry 追踪区段](../examples/ai/otel.jq)。
  [规模测试](ai-benchmarks.md#trace-count-and-trace-size)分别增加轨迹数量和单条轨迹大小。
  单条轨迹仍需保留完整分组。
- [#15](https://github.com/Constantine3/rjaq/issues/15) 为全部月份的天数和公历闰年规则补上合约证明。

### 0.13.0 · 脚本调用与 Linux 发布检查

- [命令行选项（#9）](https://github.com/Constantine3/rjaq/issues/9)新增 `--jsonargs`
  传递带类型的位置参数、`--unbuffered` 逐条刷新结果，以及 `--json-errors` 按需输出
  结构化诊断。[测试](../tests/agent_cli.py)覆盖管道、分组输出、错误和参数模式切换。
- [发布检查（#12）](https://github.com/Constantine3/rjaq/issues/12)将两次干净构建与
  已验证的二进制文件比对。[演练脚本](../scripts/release.py)检查直接安装、
  Homebrew 全新安装和升级。

### 0.14.0 · 流式过滤器与 JSON 文本序列

- [流式过滤器（#10）](https://github.com/Constantine3/rjaq/issues/10)支持
  `tostream`、`fromstream` 和 `truncate_stream`，可以按行重建大数组中的非空对象。
- [JSON 文本序列（#17）](https://github.com/Constantine3/rjaq/issues/17)支持 `--seq`，
  遇到坏记录后从下一个记录分隔符恢复。[测试](../tests/streaming.py)对照 jq 1.8.2
  检查输出、诊断和退出码，差异见[兼容性说明](compatibility.md)。
