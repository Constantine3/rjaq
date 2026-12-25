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

After every change to `README.md` or `README.zh-CN.md`, check the English
and Simplified Chinese versions together. Update both in the same change.
Compare the meaning of each section, installation and build commands,
examples, links, supported platforms, limitations, versions and performance
figures. Run `python3 scripts/check-readmes.py` from the repository root
and review the translated prose before committing.

For each optimization, including one without a version bump, run the
affected benchmarks on the previous and updated builds. Save the raw
samples in `docs/benchmarks/`, identify both executables by revision and
SHA-256, and report regressions alongside improvements. Publish the
results in both READMEs and [the report](docs/ai-benchmarks.md) together.
Run `python3 scripts/benchmark_charts.py` and include any changed charts
in both languages. Run `python3 scripts/check-readmes.py` again.

Keep the stable comparison separate from source builds that print the
same version. In each README, put `<!-- release-benchmark: historical -->`
below the versioned heading, then link `[rjaq X.Y.Z](docs/benchmarks/vX.Y.Z.jsonl)`
on the next line. Record the release asset digest in the report. Use
`current` in place of `historical` only for the current CLI and formula asset.

## Version changes

Every version bump must ship a concrete, verifiable improvement. Describe
the user-visible change in the release notes and include evidence such as
a regression test, a reproducible measurement or an installation check.
Do not bump the version for a planned milestone or a version-only change.
Verify the examples, limits and user-visible changes in both READMEs.
Refresh current benchmark claims or explicitly keep the previous results
as historical with their measured version and digest.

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
