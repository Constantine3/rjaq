# Freezing and verifying a Linux release

English | [简体中文](release-ci.zh-CN.md)

Use the [Linux release runbook](releasing.md) to prepare a clean candidate with
a real user change, both languages, the formula and evidence. A frozen branch lets
development continue on `main`. Release CI has read-only repository access. It
cannot tag, publish or update a branch.

Before freezing a candidate, apply the [jq compatibility policy](compatibility.md#jq-compatibility-policy)
to changed behavior. Record which differences were fixed and which remain.
Keep [upstream bugs](compatibility.md#upstream-bugs) visible in the results.
Passing the regression suite alone cannot establish full compatibility.

## Cut a candidate

The maintainer installs the repository rules once. Inspect the output of
`ruleset` before installing it and run `verify` again before every cut.
Use a trusted checkout of `main`, Python 3.11 and an authenticated GitHub CLI.

```sh
python3 scripts/release_branch.py ruleset
python3 scripts/release_branch.py verify
python3 scripts/release_branch.py cut "release/$VERSION" --sha "$CANDIDATE" --pr "$PR"
```

Set `VERSION` to `X.Y.Z` without a prefix, `PR` to the reviewed candidate PR targeting
`main` and `CANDIDATE` to its full head SHA, or its merge SHA at the tip of `main`.
An open candidate must include current `main`. Keep the candidate diff small.
The helper refuses a comparison that reaches GitHub's 300-file limit.

Check the exact review, version, asset digest and complete `checks` and `core`
logs. Only for the maintainer's own PR, record the independent review and use
`--maintainer-reviewed` on both runs. Preview first, then repeat with `--apply`.
The helper only creates a new ref. The creation exception lets the first release
run start. Wait for that exact commit to pass before accepting a candidate.

## Keep fixes separate

Target a small fix PR at `release/*` and add native regression tests under `src/`.
Do not merge later `main` changes into the branch. Keep workflows, scripts,
external tests, examples, build inputs (including `proofs/` and `specs/`)
and Homebrew install and test logic frozen.
A change to the gate needs review on `main` and a fresh candidate.
Bring accepted fixes back through a separate PR to `main`.

Every update requires resolved discussions and up-to-date `checks`, `core` and
`release` from GitHub Actions. Force pushes and deletions are blocked.
Review the combined result and the subsequent push run. A PR run checks the
actual test merge. A push or a manual branch run checks the branch commit.

## Replay and inspect

Use a published stable `TAG` from `v0.17.0` onward for a historical rehearsal on
`main`. Omit the tag on the frozen branch. Run only the applicable command.

```sh
gh workflow run release.yml --ref main -f tag="$TAG"
gh workflow run release.yml --ref "release/$VERSION"
```

The Linux job runs the revision's checks, stable controls and release verification.
It checks the upgrade from the previous asset, compares 2 clean builds with the
formula digest, tests the binary directly and exercises a private Homebrew install,
upgrade and formula test. The controller loads from protected history.

For the historical `v0.17.0` replay, the Ubuntu runner uses Bash as `sh`
during `verify` in a private mount namespace. This keeps `echo` from changing
the logfmt example before it reaches the CLI. The runner drops privileges
before starting verification. The tag, all 100 examples and the host shell
stay unchanged. A setup failure stops the rehearsal.

## Comparison coverage

The 2026-12-26 [tool survey](ai-benchmarks.md#choosing-comparison-tools) informed
the [pinned commands and asset digests](../scripts/release_bench.py).
Run jq, jaq, gojq, qj, sjq and zq on the common CLI inputs. Record native
queries separately for yq, fx, dasel, jql, jsongrep, jj, jp, qq, Miller,
DuckDB, Polars and qsv. The direct field query on an 8 MiB prompt is required
for every tool. The six common CLI tools must also pass the BFCL turns query.
Keep native framing separate and record unsupported operations or resource
limits without ranking them. Recheck stable releases before updating the pins.

The controller requires at least 17 suites on both builds. They include the
1 GiB prompt, public fixtures, jq-compatible tools and native queries with
matching inputs. The indexed path suite requires all 10 cases across the
8 MiB and 64 MiB inputs. At each size, `event-components` requires 6 queries
covering the first, interior and negative path indices, the last key,
whole-path equality and forced ordinary evaluation.
The `event-subtrees` suite requires 6 named cases. On the same noisy input,
`fixed`, `union`, `suffix` and `ordinary` compare a single path, two paths,
a final key and ordinary evaluation. The `dense` and `split` cases test
repeated matches and a long string spanning reads.
The `-s` sum suite requires all four queries
on both 8,192 and 65,536 rows. At both sizes the `nested-input` suite
requires the nested sum, the single-key sum and the explicit `if` control.
Each measurement has 1 warmup and 5 samples.
The 120-second limit includes process startup and applies to both rjaq
builds and all reference tools, including warmups.

A failure on either build or a required control stops the job. If any
other reference tool times out, the report records the failed round and
excludes the entire measurement. Unsupported commands have a reason and
no timing. The controller reads the reports back to check the workload list,
both time limits, the samples and all required controls. Reported timeouts
must match the comparison limit. Successful rows cannot carry a failed round
or an exclusion reason. Review regressions and exclusions in the raw files.

## Check the artifacts

Download the successful run's artifact within 14 days. Check the source, tree,
controller and digests in `ci.json` against the run and `release.json`.
Verify `SHA256SUMS`, the Linux binary, `verification.zip` and
`benchmarks/manifest.json`. Keep the archive hash with the release notes.
Release CI independently rebuilds `rjaq-paper.pdf` and `rjaq-paper.zh-CN.pdf`.
Check their digests against `papers` in `release.json` and `files` in `ci.json`.
Replays also compare the PDFs with the published digests.
Historical tags that predate the paper retain their original artifact set.
From the extracted artifact, verify the binary before restoring its executable bit.

```sh
sha256sum -c SHA256SUMS && chmod +x rjaq-linux-x86_64
```

A historical run only validates a published revision. Before publishing,
return to the root of the clean candidate checkout. Set `VERSION` to the
candidate version without the prefix, replace `/path/to/linuxbrew` with the
Homebrew prefix and follow the [local runbook](releasing.md#verify-the-clean-revision).
Run `dry-run` after the final `verify`. Starting `verify` invalidates the
previous `release.json` for that tag.

```sh
tag="v$VERSION"
python3 scripts/release.py verify "$tag"
python3 scripts/release.py dry-run "$tag" --brew-template /path/to/linuxbrew
```
