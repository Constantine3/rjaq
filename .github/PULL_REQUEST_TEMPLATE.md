<!--
See https://github.com/Constantine3/rjaq/blob/main/CONTRIBUTING.md for local checks.
Use synthetic data. Remove private prompts, credentials, identifiers and local paths.
For suspected security issues, follow https://github.com/Constantine3/rjaq/blob/main/SECURITY.md privately.
-->

## Summary

<!-- Link related issues. Explain the problem, user-visible change and any remaining limits. -->

## Evidence

<!-- Give a small example or regression test. Note any changes to output, exit status or jq/jaq compatibility. -->
<!-- For optimizations, link the raw samples and both build identities. Report slowdowns and memory increases too. -->

## Checks

<!-- List commands, results and any checks you skipped. -->

- [ ] Ran `python3 scripts/check-dialect.py` before committing.
- [ ] Checked affected English and Simplified Chinese docs together and ran `python3 scripts/check-readmes.py`.
- [ ] Recorded user-visible features, fixes and trade-offs in [Unreleased](https://github.com/Constantine3/rjaq/blob/main/CHANGELOG.md#unreleased) and [尚未发布](https://github.com/Constantine3/rjaq/blob/main/CHANGELOG.zh-CN.md#尚未发布), or explained why this does not apply.
  For optimizations, link both entries to the relevant [benchmark results](https://github.com/Constantine3/rjaq/blob/main/docs/ai-benchmarks.md), including any regressions.
  <!-- For internal or docs-only changes, give a short reason for N/A.
  用户可见的功能、修复和取舍请同步写入两份变更记录。优化需从两处链接到基准报告的对应章节，列出性能回退。内部或文档改动可简述不适用的原因。 -->
