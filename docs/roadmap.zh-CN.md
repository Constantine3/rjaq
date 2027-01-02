# rjaq 路线图

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq 首页">](../README.zh-CN.md)

[English](roadmap.md) | 简体中文

## 最高优先级 · 用 AnTT 验证 jq 语义

[功能和语法 100% 兼容 jq](compatibility.zh-CN.md#jq-兼容原则)统领所有专项。
出现[实测分歧](semantics.zh-CN.md#核对证明目标)时先核对官方 jq，采纳规则前排查[上游缺陷](compatibility.zh-CN.md#上游缺陷)。
[专项 #812](https://github.com/Constantine3/rjaq/issues/812) 将 jaq 作者形式化的 jq 子集作为模型。
生产证明覆盖 `.`、`empty`、按序拼接、管道、有限数组上的 `map`、有限 `reduce` 的分支回放、
固定非负数组下标的更新、可终止的零参数尾递归和普通的 `try … catch`。
执行策略证明覆盖有限 JSON 输入的串行求值、带常量默认值的单字段投影，以及多核执行时的按序发布和串行回退。
[模型证明覆盖率](semantics.zh-CN.md)为 12/13（92.31%），分母含 10 条语言规则和 3 种执行策略。
CI 仅在 AnTT 与回归检查通过后计入完整的生产证明。[函数合约 #547](https://github.com/Constantine3/rjaq/issues/547) 单独统计。

## 当前版本

[0.19.0 · 长日志的内存预算 · #267](https://github.com/Constantine3/rjaq/issues/267)
新增 [`--max-row-bytes`](scripting.zh-CN.md#限制-csv-或-tsv-单条记录的大小)，可限制单条 CSV 或 TSV 逻辑记录的字节数。
跳过的列也计入，默认不限制。[`--from yaml-stream`](guide.zh-CN.md#在管道关闭前读取-yaml)
可在输入结束前输出完整文档。

对支持的查询，可在内存中统计重复键、为条件计数共用分组预算，或在计算数组长度之和时省去保留每个元素的开销。
[发布验收 #593](https://github.com/Constantine3/rjaq/issues/593)覆盖文件安全、诊断、数值结果和分组上限。
[从 0.18.0 升级](scripting.zh-CN.md#在运行脚本前查询选项)时，`--capabilities` 清单新增一个选项名。

## 下一版本

**次高优先级 · 有序多核执行。** 优先处理上述形式化验证，随后评审多核调度改动并核对串并行行为。

[0.20.0 · 按序处理 JSONL · #302](https://github.com/Constantine3/rjaq/issues/302) 提议先加快单核字段提取，
再提供可选的多核并行处理。并行处理须保持输出和错误的顺序，默认仍采用串行处理。

## 提案

[0.21.0 · 智能体输出限额 · #564](https://github.com/Constantine3/rjaq/issues/564) 提议分别限制结果条数和编码后的字节数。
空字符串可能产生一条结果却不输出任何字节，而一条很大的结果就可能耗尽智能体的字节预算。

## 形式化验证

[PR #558](https://github.com/Constantine3/rjaq/pull/558) 增加了生产代码的合约清单。
必跑检查和发布验证都会将合约声明与已审查的基线比对。
[验证专项 #547](https://github.com/Constantine3/rjaq/issues/547) 中的每条规则
仍须[通过生产代码的证明，并验证 Rattle 会拒绝一个具体的错误实现](development.zh-CN.md#审查-rattle-合约)。

## 贡献、检查与发布

从[开放的议题](https://github.com/Constantine3/rjaq/issues?q=is%3Aissue+is%3Aopen)中选择任务，
按[贡献指南](../CONTRIBUTING.zh-CN.md)提交改动。
最新提交必须通过 [`checks` 和 `core`](../.github/workflows/ci.yml)。
参见[上游测试的覆盖范围和重放方法](../tests/upstream/README.zh-CN.md)。
请遵守[社区行为准则](../CODE_OF_CONDUCT.zh-CN.md)，安全问题请[私下报告](../SECURITY.zh-CN.md)。
许可信息见 [MIT 许可证](../LICENSE)和[第三方声明](../THIRD_PARTY_NOTICES.zh-CN.md)。

按[版本规则](releasing.zh-CN.md#选择版本号)，`0.x` 阶段的兼容修复和局部优化可以发补丁。
新增能力、资源保证或不兼容改动须升次版本。发布前请[检查发布条件](releasing.zh-CN.md#判断何时发布)。
升级注意事项见[变更记录](../CHANGELOG.zh-CN.md)，下载文件和校验值见
[GitHub Releases](https://github.com/Constantine3/rjaq/releases)，
耗时和峰值内存见[横评](stable-comparison.zh-CN.md)。
[历史归档](ai-benchmarks.zh-CN.md)保留了以往的测量结果和测试条件。

## 长期跟踪 · 1.0 之前的稳定性与支持范围

以下目标可在不同的 0.x 版本中独立交付。具体改动有了可验证的验收标准后，再单独开 issue。

- 明确哪些命令行选项、输出格式、退出码、诊断字段和内存限制保持稳定。
  为每项承诺关联测试或示例，列出扩展功能以及[与指定版本 jaq 和 jq 的差异](compatibility.zh-CN.md)。
- 用中英双语说明兼容性变更、弃用流程、维护版本、已测试平台、工具链版本和回归问题的报告方式。
- 为解析器状态、字段选择和聚合补充 Rattle 合约。
  在[开发指南](development.zh-CN.md#rattle-形式化验证)中区分已证明的性质和仅由测试覆盖的行为。
- 分别测量自举和证明耗时。在经验证的工具链可用后重新评估 macOS 和 Linux ARM64。
  增加平台支持前，记录构建、证明、测试和安装结果。
- 其他探索方向包括更多输入格式的增量解析，以及 REPL 编辑与补全。

## 已发布的里程碑

点击标题可查看对应版本的发布说明。
[原版路线图](https://github.com/Constantine3/rjaq/blob/a2b17535d960bd75c0a0a2071c7fb536d6c69963/docs/roadmap.zh-CN.md)
在同名标题下保留了测量数据、适用限制和相关议题链接。

### [0.4.0 · 流式摘要](https://github.com/Constantine3/rjaq/releases/tag/v0.4.0)

### [0.5.0 · 超长字符串与乱序轨迹](https://github.com/Constantine3/rjaq/releases/tag/v0.5.0)

### [0.6.0 · 大规模乱序分组](https://github.com/Constantine3/rjaq/releases/tag/v0.6.0)

### [0.7.0 · 分组溢写与父节点查找](https://github.com/Constantine3/rjaq/releases/tag/v0.7.0)

### [0.8.0 · 减少溢写开销并限制嵌套分组和输出](https://github.com/Constantine3/rjaq/releases/tag/v0.8.0)

### [0.9.0 · 轨迹筛选与分组共享预算](https://github.com/Constantine3/rjaq/releases/tag/v0.9.0)

### [0.10.0 · 轨迹筛选内存与后续分组](https://github.com/Constantine3/rjaq/releases/tag/v0.10.0)

### [0.11.0 · Token 用量、MCP 与二次分组](https://github.com/Constantine3/rjaq/releases/tag/v0.11.0)

### [0.12.0 · 嵌套分组与复杂轨迹](https://github.com/Constantine3/rjaq/releases/tag/v0.12.0)

### [0.13.0 · 脚本调用与 Linux 发布检查](https://github.com/Constantine3/rjaq/releases/tag/v0.13.0)

### [0.14.0 · 流式过滤器与 JSON 文本序列](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0)

### [0.15.0 · 文件保护与日志查询](https://github.com/Constantine3/rjaq/releases/tag/v0.15.0)

### [0.15.1 · 通用求值器中的宽对象](https://github.com/Constantine3/rjaq/releases/tag/v0.15.1)

### [0.16.0 · 分组内存、宽表输出和 jq 过滤器](https://github.com/Constantine3/rjaq/releases/tag/v0.16.0)

### [0.17.0 · 智能体命令行可靠性与查询预检](https://github.com/Constantine3/rjaq/releases/tag/v0.17.0)

### [0.18.0 · 命令行选项查询与升级检查](https://github.com/Constantine3/rjaq/releases/tag/v0.18.0)

### [0.19.0 · 长日志的内存预算](https://github.com/Constantine3/rjaq/releases/tag/v0.19.0)
