**标题、正文、评论、评审、回复和后续跟进一律使用英文。**

本页仅供中文读者参考。提交时请填写英文模板 [English](https://github.com/Constantine3/rjaq/blob/main/.github/PULL_REQUEST_TEMPLATE.md)。
请使用模拟数据，移除私有提示词、凭据、标识符和本地路径。
疑似安全问题请按[安全政策](https://github.com/Constantine3/rjaq/blob/main/SECURITY.zh-CN.md)私下报告。

<!--
本地检查见 https://github.com/Constantine3/rjaq/blob/main/CONTRIBUTING.zh-CN.md
安全问题请私下报告，详见 https://github.com/Constantine3/rjaq/blob/main/SECURITY.zh-CN.md
-->

## 概要

请附上相关 Issue，说明原问题、用户能感知的变化和仍有的限制。

提交发布候选时，请写明上一版标签、拟用版本和[选版理由](https://github.com/Constantine3/rjaq/blob/main/docs/releasing.zh-CN.md#选择版本号)。
请链接必做项的验收检查，说明迁移步骤和推迟的工作。

## 验证依据

请展示 [jq 兼容性](https://github.com/Constantine3/rjaq/blob/main/docs/compatibility.zh-CN.md#jq-兼容原则)检查或说明行为为何不变。
对于受影响的用例，给出官方 jq 和 rjaq 上相同的命令和输入、期望与实际的输出、诊断及退出码。
包含边界用例，指出模型分歧，不得引入或扩大与 jq 的差异。
怀疑上游有缺陷时，给出证据，分别说明 jq 实测结果、预期行为和相应的回归测试。
优化请附原始样本链接和两个构建的标识，同时报告耗时或内存用量的增加。

基准测试和设计评审请链接本次工作负载的[调研记录与日期](https://github.com/Constantine3/rjaq/blob/main/docs/ai-benchmarks.zh-CN.md#选择对照工具)，说明工具取舍。
默认使用正式发布的稳定版产物，链接机器可读的版本标识和摘要。
按工具和用例列出命令、核验结果或排除依据。原生等价写法单列，只对核验一致的结果排名。
公开对比写工具名和日期。README 中提到优势时，请链接包含较慢用例的完整结果。

## 检查

[本地检查](https://github.com/Constantine3/rjaq/blob/main/CONTRIBUTING.zh-CN.md#准备改动)
请列出运行的命令、结果和跳过的检查。

[GitHub Actions](https://github.com/Constantine3/rjaq/blob/main/.github/workflows/ci.yml) 仍在运行时即可提交拉取请求。
合并前请确认最新提交的 `checks`（文档和离线校验）与 `core`（构建及证明校验和运行时测试）均通过。
<!-- 推送新提交可能取消此拉取请求先前的检查。 -->

- [ ] 提交前已运行 `python3 scripts/check-dialect.py`。
- [ ] 已核对受影响的中英文文档，并运行 `python3 scripts/check-readmes.py`。
- [ ] 已在两份变更记录的[尚未发布](https://github.com/Constantine3/rjaq/blob/main/CHANGELOG.zh-CN.md#尚未发布)部分记录用户可见的功能、修复和取舍，或已解释不适用的原因。
  优化需从两处链接到相应的[基准结果](https://github.com/Constantine3/rjaq/blob/main/docs/ai-benchmarks.zh-CN.md)，包括性能回退。
  <!-- 内部或文档改动可简述不适用的原因。
  英文变更记录见 https://github.com/Constantine3/rjaq/blob/main/CHANGELOG.md#unreleased -->
