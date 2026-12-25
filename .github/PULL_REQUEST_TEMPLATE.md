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

[Local checks](https://github.com/Constantine3/rjaq/blob/main/CONTRIBUTING.md#prepare-a-change)
<!-- List commands, results and any checks you skipped. 本地验证请列出命令、结果和跳过的检查。 -->

[GitHub Actions](https://github.com/Constantine3/rjaq/blob/main/.github/workflows/ci.yml) can be pending when you open the PR.
Before merging, confirm both `checks` (docs and offline validation) and `core` (proof-checked build and runtime tests) pass on the latest commit.
<!-- A push can cancel an older run on this PR.
可在 CI 结束前发起 PR。推送可能取消本 PR 的旧任务。合并前请确认最新提交的 checks（文档和离线校验）与 core（含证明校验的构建和运行时测试）均通过。 -->

- [ ] Ran `python3 scripts/check-dialect.py` before committing.
- [ ] Checked affected English and Simplified Chinese docs together and ran `python3 scripts/check-readmes.py`.
