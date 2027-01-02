**Use English only for titles, descriptions, comments, reviews, replies, and follow-ups.**

Use synthetic data. Remove private prompts, credentials, identifiers and local paths.
Report suspected security issues [privately](https://github.com/Constantine3/rjaq/blob/main/SECURITY.md).

## Summary

Link related issues. Explain the problem, user-visible change and any remaining limits.

For a release candidate, include the previous tag, proposed version and
[reason for the change](https://github.com/Constantine3/rjaq/blob/main/docs/releasing.md#choose-the-version).
Link the required checks and explain any migration or deferred work.

## Evidence

Show the [jq compatibility](https://github.com/Constantine3/rjaq/blob/main/docs/compatibility.md#jq-compatibility-policy) check or explain why behavior is unchanged.
For affected cases give the same command and input on official jq and rjaq,
the expected and observed output, diagnostics and exit status. Include a boundary case.
Identify any model disagreement. Do not introduce or widen jq differences.
For a suspected upstream bug, cite evidence and separate the observed jq
result from the intended behavior and its regression test.
For optimizations, link the raw samples and both build identities. Report slowdowns and memory increases too.

For benchmarks and design reviews, link the [dated survey](https://github.com/Constantine3/rjaq/blob/main/docs/ai-benchmarks.md#choosing-comparison-tools) and decisions for this workload.
Default to published stable artifacts. Link machine-readable identities and digests.
Give commands, checked results or exclusions for each tool and case. Separate native equivalents.
Use names and dates in public comparisons. Link README strengths to all results, including slower cases.
Rank only verified matches.
<!-- Survey instructions for the PR editor
https://github.com/Constantine3/rjaq/blob/main/docs/ai-benchmarks.md#choosing-comparison-tools -->

## Checks

[Local checks](https://github.com/Constantine3/rjaq/blob/main/CONTRIBUTING.md#prepare-a-change)
List commands, results and any checks you skipped.

[GitHub Actions](https://github.com/Constantine3/rjaq/blob/main/.github/workflows/ci.yml) can be pending when you open the PR.
Before merging, confirm both `checks` (docs and offline validation) and `core` (proof-checked build and runtime tests) pass on the latest commit.
<!-- A push can cancel an older run on this PR. -->

- [ ] Ran `python3 scripts/check-dialect.py` before committing.
- [ ] Checked both editions of the README and user guide and ran `python3 scripts/check-readmes.py`.
- [ ] Recorded user-visible features, fixes and trade-offs in the changelog under [Unreleased](https://github.com/Constantine3/rjaq/blob/main/CHANGELOG.md#unreleased), or explained why this does not apply.
  For optimizations, link the entry to the relevant [benchmark results](https://github.com/Constantine3/rjaq/blob/main/docs/ai-benchmarks.md), including any regressions.
  <!-- For internal or docs-only changes, give a short reason for N/A. -->
