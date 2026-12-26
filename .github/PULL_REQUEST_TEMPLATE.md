English | [简体中文](https://github.com/Constantine3/rjaq/blob/main/.github/PULL_REQUEST_TEMPLATE.zh-CN.md)

Answer once in either language. 中英文任选其一。使用中文模板时，请复制上方中文版的 Markdown 替换本模板。
Use synthetic data. Remove private prompts, credentials, identifiers and local paths.
Report suspected security issues [privately](https://github.com/Constantine3/rjaq/blob/main/SECURITY.md).

<!--
See https://github.com/Constantine3/rjaq/blob/main/CONTRIBUTING.md for local checks.
For suspected security issues, follow https://github.com/Constantine3/rjaq/blob/main/SECURITY.md privately.
本地检查见 https://github.com/Constantine3/rjaq/blob/main/CONTRIBUTING.zh-CN.md
请使用模拟数据，移除私有提示词、凭据、标识符和本地路径。
疑似安全问题请私下报告，详见 https://github.com/Constantine3/rjaq/blob/main/SECURITY.zh-CN.md
-->

## Summary

Link related issues. Explain the problem, user-visible change and any remaining limits.
<!-- 请附上相关 issue，说明原问题、用户能感知的变化和仍有的限制。 -->

## Evidence

Give a small example or regression test. Note any changes to output, exit status or jq/jaq compatibility.
<!-- 请给出小示例或回归测试，注明输出、退出码及 jq/jaq 兼容性有无变化。 -->
For optimizations, link the raw samples and both build identities. Report slowdowns and memory increases too.
<!-- 优化请附原始样本链接和两个构建的标识，同时报告耗时或内存用量的增加。 -->

For benchmarks and design reviews, link the [dated survey](https://github.com/Constantine3/rjaq/blob/main/docs/ai-benchmarks.md#choosing-comparison-tools) and decisions for this workload.
Default to published stable artifacts. Link machine-readable identities and digests.
Give commands, checked results or exclusions for each tool and case. Separate native equivalents.
Use names and dates in public comparisons. Link README strengths to all results, including slower cases.
Rank only verified matches.
<!-- 仅限基准测试和设计评审。请链接本次任务的调研日期、记录和取舍。
默认使用正式发布的稳定版产物，链接机器可读的版本标识和摘要。
按工具和用例列出命令、核验结果或排除依据。原生等价写法单列，只对核验一致的结果排名。
公开对比写工具名和日期。README 中的优势要链接到包含较慢用例的完整结果。
https://github.com/Constantine3/rjaq/blob/main/docs/ai-benchmarks.md#choosing-comparison-tools -->

## Checks
<!-- 提交前运行 python3 scripts/check-dialect.py，
核对受影响的中英文文档并运行 python3 scripts/check-readmes.py。 -->

[Local checks](https://github.com/Constantine3/rjaq/blob/main/CONTRIBUTING.md#prepare-a-change)
List commands, results and any checks you skipped.
<!-- 本地验证请列出命令、结果和跳过的检查。 -->

[GitHub Actions](https://github.com/Constantine3/rjaq/blob/main/.github/workflows/ci.yml) can be pending when you open the PR.
Before merging, confirm both `checks` (docs and offline validation) and `core` (proof-checked build and runtime tests) pass on the latest commit.
<!-- A push can cancel an older run on this PR.
可在 CI 结束前发起 PR。推送可能取消本 PR 的旧任务。合并前请确认最新提交的 checks（文档和离线校验）与 core（含证明校验的构建和运行时测试）均通过。 -->

- [ ] Ran `python3 scripts/check-dialect.py` before committing.
- [ ] Checked affected English and Simplified Chinese docs together and ran `python3 scripts/check-readmes.py`.
- [ ] Recorded user-visible features, fixes and trade-offs in both changelogs under [Unreleased](https://github.com/Constantine3/rjaq/blob/main/CHANGELOG.md#unreleased), or explained why this does not apply.
  For optimizations, link both entries to the relevant [benchmark results](https://github.com/Constantine3/rjaq/blob/main/docs/ai-benchmarks.md), including any regressions.
  <!-- For internal or docs-only changes, give a short reason for N/A.
  中文变更记录见 https://github.com/Constantine3/rjaq/blob/main/CHANGELOG.zh-CN.md#尚未发布
  用户可见的功能、修复和取舍请同步写入两份变更记录。优化需从两处链接到基准报告的对应章节，列出性能回退。内部或文档改动可简述不适用的原因。 -->
