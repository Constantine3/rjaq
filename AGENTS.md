# Working on rjaq

English | [简体中文](AGENTS.zh-CN.md)

## 100% Native Rattle

The dialect count covers all interpreter source code and native tests
under `src/`. It excludes external tests and their adapters in `tests/`,
build scripts and external dependencies.

- Write interpreter code and native tests in `.rt` files under `src/`.
- Do not introduce `.rs` files.
- Keep `#![dialect(Rattle)]` in `src/main.rt`. Child modules inherit it.
  Never fall back to the Rust dialect, including through
  `#![dialect(Rust)]` in a file or an inline module.

## Write the READMEs for new users

Keep `README.md` and `README.zh-CN.md` short and focused on what rjaq
does for an agent. Lead with a runnable example. Make installation,
platform support and a few useful workflows easy to find. Link to the
guide for details and to the changelog for release history.

Both READMEs may highlight selected verified strengths of the current
stable build. State the workload and conditions and link directly to the
[complete comparison](docs/ai-benchmarks.md#stable-releases), including
slower cases, regressions, exclusions and raw data. Use the localized
chart if including one. Individual changes and releases do not need a
README edit unless they affect the introduction, examples or evidence.

Update both languages in the same change. Compare the meaning of each
section, commands, examples, links, platforms, limitations, versions and
figures. Run `python3 scripts/check-readmes.py` from the repository root
and review the translated prose before committing.

## Record changes and measurements

Summarize each user-visible improvement, fix and trade-off in both
[changelog](CHANGELOG.md) files, `CHANGELOG.md` and `CHANGELOG.zh-CN.md`.
Group pending entries under `Unreleased` and `尚未发布`, then move them
under the dated release heading when they ship.

For every benchmark and design review, refresh the
[workload-specific tool survey](docs/ai-benchmarks.md#choosing-comparison-tools).
Check current project docs and releases, add relevant alternatives and give
a dated, reproducible observation and a decision for each. Run every
applicable tool on every case. Keep failures and exclusions with evidence.
Separate identical commands from native equivalents. Only compare speeds
for verified matches. Keep the pinned correctness and upgrade checks intact.
Required CI must work without fetching any survey tools.

Default to the latest published stable artifacts. Verify rjaq against the
release and formula. Pin exact tags, revisions, build IDs and digests in
machine-readable evidence. Use tool names and an observation date without
version numbers in new README highlights, benchmark prose, tables and charts.
Label development and historical evidence separately. Preserve the existing
numbered historical link until [#310](https://github.com/Constantine3/rjaq/issues/310)
migrates its validator. Never relabel an archived run as current.

For each optimization, including one without a version bump, run the
affected benchmarks on the previous and updated builds. Save the raw
samples in `docs/benchmarks/`, identify both executables by revision and
SHA-256, and report regressions alongside improvements. Put full results
and reproduction steps in [the report](docs/ai-benchmarks.md). Link to
that section from the changelog entries in both languages.

Keep the stable comparison separate from source builds that print the
same version. In the report's `Measurement log`, keep a single
`<!-- release-benchmark: historical -->` marker followed by
`[rjaq X.Y.Z](benchmarks/vX.Y.Z.jsonl)` on the next line. Record the
release asset digest there. Use `current` only for the current CLI and
formula asset. After changing the stable table run
`python3 scripts/benchmark_charts.py` and include changed charts in both
languages. Run `python3 scripts/check-readmes.py` again.

## Version changes

Every version bump must ship a concrete, verifiable improvement. Describe
the user-visible change in the release notes and include evidence such as
a regression test, a reproducible measurement or an installation check.
Do not bump the version for a planned milestone or a version-only change.
Verify the examples and limits in both READMEs against the release.
Refresh current benchmark claims or mark the previous results as
historical with their measured version and digest in the report.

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
