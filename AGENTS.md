# Working on rjaq

rjaq is a beta tool for agents and SREs analyzing large JSONL files offline.
Start from a local export narrowed by a log platform. Prioritize trustworthy
jq results, stable memory use and controllable output. Until Rattle is
production ready, limit usage to restricted environments for offline
diagnostics. Keep rjaq out of live request handling.

Keep the verified Rattle build and memory safety checks enabled by default.
Use official jq differential tests for language behavior. Maintain existing
checks for retained code and defer new language proofs during corrections.
For every new fast path, establish output, ordering and error equivalence
to ordinary evaluation before enabling it. Compare total time, time to
first complete result and peak RSS on both builds. Check the twenty log
queries against jq on 300 MB of JSONL with a 32 MiB peak RSS target per
query. Separately check high cardinality under a user budget with spill.

## 100% jq feature and syntax compatibility

This is the governing requirement for every task, from design and proofs to
implementation, optimization, review, documentation and release. A jq script
must run unchanged with the same observable behavior. Preserve valid and
invalid syntax, precedence, builtins, options, input consumption, result order
and multiplicity, errors, side effects and exit status. Keep extensions
explicit and isolated from jq invocations.

Use [official jq](docs/compatibility.md#jq-compatibility-policy) to settle
disagreements with jaq, ujq, papers, proofs or previous rjaq behavior. Reproduce
the case with the pinned jq and add a regression test. Fix rjaq defects.
Never introduce or widen differences for a faster plan, a higher proof count
or a new version. Report model coverage and jq results
separately. 100% is the requirement. Current checks have known gaps.

Keep this requirement and its limitations visible in both READMEs. Before
proving a rule, check the proposed correct and incorrect cases against jq.
If a proposed assertion rejects jq, retain the counterexample. Investigate
[upstream bugs](docs/compatibility.md#upstream-bugs) before revising a law.
Keep unresolved cases open. Never encode a confirmed defect as a requirement.
Test the intended behavior separately and keep the observed difference visible.
Trace each production proof to its domain, a regression
test and a compiling change that breaks the stated guarantee. When fixing a
[recorded difference](tests/jq/gaps.jsonl), remove only the resolved channels
and update conflicting expectations in the same change.

## 100% Native Rattle

The dialect count covers all interpreter source code and native tests
under `src/`. It excludes external tests and their adapters in `tests/`,
build scripts and external dependencies.

- Write interpreter code and native tests in `.rt` files under `src/`.
- Do not introduce `.rs` files.
- Keep `#![dialect(Rattle)]` in `src/main.rt`. Child modules inherit it.
  Never fall back to the Rust dialect, including through
  `#![dialect(Rust)]` in a file or an inline module.

## GitHub discussions

Use English only for issue and pull request titles, descriptions, comments,
reviews, replies and follow-ups. This includes task claims and status updates.
Maintain the README and [user guide](docs/guide.md) in English and Simplified
Chinese. Write all other repository documentation in English.

## Write the READMEs for new users

Keep `README.md` and `README.zh-CN.md` short and focused on what rjaq
does for an agent. Lead with a runnable example. Make installation,
platform support and a few useful workflows easy to find. Link to the
guide for details and to the changelog for release history.

Both READMEs may highlight selected verified strengths of the current
stable build. State the workload and conditions and link directly to the
[complete comparison](docs/stable-comparison.md), including
slower cases, regressions, exclusions and raw data. Use the localized
chart if including one. Individual changes and releases do not need a
README edit unless they affect the introduction, examples or evidence.

Update both languages in the same change. Compare the meaning of each
section, commands, examples, links, platforms, limitations, versions and
figures. Follow the [translation review steps](CONTRIBUTING.md#translation-review)
for each changed pair, then run `python3 scripts/check-readmes.py` from
the repository root before committing.

## Record changes and measurements

Summarize each user-visible improvement, fix and trade-off under
[Unreleased](CHANGELOG.md#unreleased). Include migration instructions for
every breaking change. Move the entries under a dated heading when they ship.

Limit [comparisons](docs/ai-benchmarks.md#choosing-comparison-tools) to
jq, jaq, gojq, qj, sjq and DuckDB. Use official jq for compatibility.
Check the releases and commands for tools relevant to a measurement.
Separate identical commands from native SQL. Keep failures and exclusions
visible. Compare speeds only for verified matches. Keep pinned correctness
and upgrade checks. Required CI must work without fetching comparison tools.

Default to the latest published stable artifacts. Verify rjaq against the
release and formula. Pin exact tags, revisions, build IDs and digests in
machine-readable evidence. Use tool names and an observation date without
version numbers in new README highlights, benchmark prose, tables and charts.
Label development builds, candidates and historical runs separately. Keep the
[archived comparison](docs/ai-benchmarks.md#stable-releases), its charts
and the original logs intact. Never relabel an archived run as current.

For each optimization, including one without a version bump, run the
affected benchmarks on the previous and updated builds. Save the raw
samples in `docs/benchmarks/`, identify both executables by revision and
SHA-256, and report regressions alongside improvements. Put full results
and reproduction steps in [the report](docs/ai-benchmarks.md). Link to
that section from the changelog.

Keep the single `<!-- release-benchmark: historical -->` marker in the
English archive's `Measurement log`, the numbered link on the next line
and the release asset digest. Preserve the English captions and archive.
For new results, verify the run details in
`docs/benchmarks/stable.json`, the tool identities in `docs/benchmarks/stable-tools.json`
and the raw samples in `docs/benchmarks/stable.jsonl`. Review the peer
programs, loaders and queries on main before pinning their digest in
`scripts/stable-peers.sha256`. Review the release or candidate identity and
the sampler's original rows before recording the lowercase SHA-256 of
`docs/benchmarks/stable.json` followed by one LF in `docs/benchmarks/stable-run.sha256`.
Keep that review record with the manifest and raw samples. Leave all three absent
when there is no comparison. Run `python3 scripts/benchmark_charts.py`
to refresh the report, charts and README benchmark sections. Review the
affected documentation and run `python3 scripts/check-readmes.py`.
Leave the homepage free of performance claims until the published binary and its measurements are verified.

Append reviewed historical files to `scripts/benchmark-history.tsv` with
their original paths, byte counts and SHA-256 digests. Update the heading
and link map in `scripts/benchmark-sections.json` for new sections and
incoming links. Preserve existing files, links and headings in the
overview. For each section in `docs/benchmark-history/`, register its
anchor under `topics` and link to the raw data.
Active comparison files and their review digest are checked separately. Review the
inventory diff and run `python3 scripts/check-readmes.py` offline.

## Version changes

Apply the [version policy](docs/releasing.md#choose-the-version) to the
changes since the last stable tag. In the candidate PR, record the version
choice, compatibility impact and evidence for the required scope.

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
[release procedure](docs/releasing.md) and attach the
staged `verification.zip` to the GitHub release. Copy the archive's SHA-256
from the `verification_sha256` field of `release.json` into the release notes.

## Selecting checks

Run `./scripts/ci.sh check` and `python3 tests/ci_checks.py --product`
for ordinary changes. Keep the default verified build, jq comparisons,
resource checks and real upgrades for interpreter changes. Run the
[offline tool self-tests](docs/development.md#pull-request-checks) when
modifying scripts, CI, build configuration or test tools. Manual CI
runs and release CI include the full set.

## Required before every commit

Run the dialect check from the repository root and fix any failures
before committing.

```sh
python3 scripts/check-dialect.py
```
