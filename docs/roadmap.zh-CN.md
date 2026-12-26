# rjaq 路线图

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq 首页">](../README.zh-CN.md)

[English](roadmap.md) | 简体中文

## 提案

以下三项提案仍在讨论中，范围和发布日期尚未确定。

- [命令行升级 · #119](https://github.com/Constantine3/rjaq/issues/119)。
  确认已安装的程序支持哪些选项，以及升级是否改变输出字节、文件或退出码。
  当前基线是 0.17.0。`--capabilities` 已合入 `main`，是否发布尚待决定。
- [内存预算 · #267](https://github.com/Constantine3/rjaq/issues/267)。
  正在改进长记录读取和重复键计数，让内存用量可预测。
  `main` 上的读取器已能区分 I/O 故障和输入格式错误，内存与溢写量的测量工作仍待完成。
- [按序处理 JSONL · #302](https://github.com/Constantine3/rjaq/issues/302)。
  提议先加快单核字段提取，再提供可选的多核并行处理。
  并行处理须保持输出和错误的顺序，默认仍采用串行处理。

## 贡献、检查与发布

从[开放的议题](https://github.com/Constantine3/rjaq/issues?q=is%3Aissue+is%3Aopen)中选择任务，
按[贡献指南](../CONTRIBUTING.zh-CN.md)提交改动。
最新提交必须通过 [`checks` 和 `core`](../.github/workflows/ci.yml)。
参见[上游测试的覆盖范围和重放方法](../tests/upstream/README.zh-CN.md)。
请遵守[社区行为准则](../CODE_OF_CONDUCT.md)，安全问题请[私下报告](../SECURITY.md)。
许可信息见 [MIT 许可证](../LICENSE)和[第三方声明](../THIRD_PARTY_NOTICES.md)。

每次发布都应提供用户可感知的改进及其验证依据。
升级注意事项见[变更记录](../CHANGELOG.zh-CN.md)，下载文件和校验值见
[GitHub Releases](https://github.com/Constantine3/rjaq/releases)，
耗时和峰值内存见[基准测试](ai-benchmarks.md)。

## 长期跟踪 · 1.0 之前的稳定性与支持范围

以下目标可在不同的 0.x 版本中独立交付。具体改动有了可验证的验收标准后，再单独开 issue。

- 明确哪些命令行选项、输出格式、退出码、诊断字段和内存限制保持稳定。
  为每项承诺关联测试或示例，列出扩展功能以及[与指定版本 jaq 和 jq 的差异](compatibility.md)。
- 用中英双语说明兼容性变更、弃用流程、维护版本、已测试平台、工具链版本和回归问题的报告方式。
- 为解析器状态、字段选择和聚合补充 Rattle 合约。
  在[使用指南](guide.zh-CN.md)中区分已证明的性质和仅由测试覆盖的行为。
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
