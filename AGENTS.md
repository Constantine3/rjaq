# Working on rjaq

## 100% Native Rattle

The dialect count covers all interpreter source code and native tests
under `src/`. It excludes external tests and their adapters in `tests/`,
build scripts and external dependencies.

- Write interpreter code and native tests in `.rt` files under `src/`.
- Do not introduce `.rs` files.
- Keep `#![dialect(Rattle)]` in `src/main.rt`. Child modules inherit it.
  Never fall back to the Rust dialect, including through
  `#![dialect(Rust)]` in a file or an inline module.

## Keep both READMEs in sync

Update both `README.md` and `README.zh-CN.md` in the same commit as
**every performance optimization or rjaq version bump**.

- For an optimization, even without a version bump, rerun the affected
  benchmarks on the previous and updated builds. Report the measured
  changes, including regressions.
- For a version bump, name the new version, summarize user-visible changes
  and verify the examples and limits. Rerun all benchmarks shown in the
  READMEs with the new binary, even for a release with no performance changes.
- Save the samples in `docs/benchmarks/`. Refresh the README summaries,
  tables and [benchmark report](docs/ai-benchmarks.md) from those samples.
  Run `python3 scripts/benchmark_charts.py` to regenerate the charts in both
  languages. Label historical results with the version actually measured.

After every change to `README.md` or `README.zh-CN.md`, check the English
and Simplified Chinese versions together. Update both in the same change.
Compare the meaning of each section, installation and build commands,
examples, links, supported platforms, limitations, versions and performance
figures. Run `python3 scripts/check-readmes.py` from the repository root
and review the translated prose before committing.

## Version changes

Every version bump must ship a concrete, verifiable improvement. Describe
the user-visible change in the release notes and include evidence such as
a regression test, a reproducible measurement or an installation check.
Do not bump the version for a planned milestone or a version-only change.

## Required before every release

Commit the release changes and start from a clean working tree. Set
`tag` to the candidate version in `vX.Y.Z` format. Run the full local
verification from the repository root.

```sh
python3 scripts/release.py verify "$tag"
```

Publish only after verification passes. Follow the
[release procedure](docs/guide.md#linux-release-rehearsal) and attach the
staged `verification.zip` to the GitHub release. Copy the archive's SHA-256
from the `verification_sha256` field of `release.json` into the release notes.

## Required before every commit

Run the dialect check from the repository root and fix any failures
before committing.

```sh
python3 scripts/check-dialect.py
```
