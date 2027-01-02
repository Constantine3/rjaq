# Linux release rehearsal

English | [简体中文](releasing.zh-CN.md)

Run the commands from the repository root on Linux x86-64. Review the
[local verification prerequisites](development.md#local-verification-and-benchmarks)
first. [Release CI](release-ci.md) checks a frozen branch while development
continues on the main branch. It cannot publish. Maintainers must complete
local verification before publishing manually.

## Choose the version

Compare the proposed release with the last published stable tag. Choose the
highest applicable change below. Roadmap targets remain provisional.
Issue counts, elapsed time and a green build alone never trigger a release.

Apply the [jq compatibility policy](compatibility.md#jq-compatibility-policy) first.
Run the pinned comparison, review every affected discrepancy and block any
new or wider difference. A version bump or migration note cannot waive this
requirement. Recheck [upstream bugs](compatibility.md#upstream-bugs) on every jq upgrade.
Report remaining limitations separately from model coverage.

| Change users can verify | Version decision |
| --- | --- |
| Documentation, tests, CI, a benchmark refresh or internal refactoring alone | Keep the current version. |
| Restore documented behavior, fix installation or improve a specific query within its existing contract | Increment the patch number. Include a reproducer or paired measurements. |
| Add a flag, query feature, format or supported platform, deprecate an interface, or meet a new workload or resource guarantee | Increment the minor number and reset the patch number to zero. Demonstrate the new capability at its boundary. |
| Require a change to a previously supported script | During `0.x`, use the next minor release and call out the break. After `1.0.0`, increment the major number and reset both lower numbers to zero. |

An isolated fix for a wrong result, lost data or a broken installation can
ship as a patch before a planned feature. Keep unrelated features out of that
patch. Back a single-query speedup with reproducible measurements. A new resource
guarantee also needs a stated limit and a regression check at that limit.
Report slowdowns and increases in memory or disk use alongside improvements.

Review existing invocations for changes to defaults, input parsing, output
bytes and order, file replacement, exit status, structured diagnostics and
resource limits. For a break, identify affected scripts, give old and new
commands and test the migration. Prefer an opt-in transition. A deprecation
must name the replacement and the earliest release that can remove the old
behavior. Never replace the files of an already published version.

The `0.x` rules are rjaq policy. Adopt `1.0.0` only after maintainers approve
a documented public interface with regression coverage, supported platforms,
an upgrade path, a deprecation policy and a maintenance commitment. Then use
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) for that interface.

## Decide when to ship

Record the previous tag, proposed version, user outcome and reason for the
version choice in the candidate PR. Link the acceptance tests, required items
and any deferred work. An isolated patch can use its regression report.
For a milestone, finish the required scope on `main` and verify the combined
result with `checks` and `core`. Optional tasks and later milestones can proceed
independently. Block the release for a known wrong result, data loss, a failed
install or upgrade, an unplanned compatibility break, or a failed required check.
If the scope changes, reassess the version and record the decision.

Freeze the reviewed candidate on `release/*`. Follow the procedure below and
[Release CI](release-ci.md) on the same revision. Verify the upgrade from
the previous stable release, complete benchmarks, reproducible builds, and
fresh and upgraded Homebrew installs. Review both languages, examples,
changelogs and charts. A changed candidate needs fresh evidence. Publish only
with maintainer approval, then verify the public download and installation.

## Prepare the candidate

Use a full checkout with the previous release tag, a working pinned compiler
and a dedicated Linux Homebrew prefix with its dependencies. Allow space
under `TMPDIR` for a clean Bazel build and a private copy of the prefix.
Update the program version and release notes. Check the download and build
examples in the [user guide](guide.md#direct-download) and the
[development guide](development.md#build) in both languages.
Describe a user-visible change and link a regression test, measurement or
installation check. The [release helper](../scripts/release.py) can update
the formula from the proof-checked binary.

```sh
./scripts/setup.sh
tag=v$(./bazel-bin/rjaq --version | cut -d' ' -f2)
python3 scripts/release.py formula "$tag"
```

Run the formula step before editing the README, comparison or paper. A version
change retires the previous live figures and keeps the historical links. It
also withdraws the stable latency claim in the paper and stops on local edits to generated files.
Review the three language pairs, then run
`python3 scripts/check-readmes.py --refresh README.md README.zh-CN.md`,
`python3 scripts/check-readmes.py --refresh docs/stable-comparison.md docs/stable-comparison.zh-CN.md` and
`python3 scripts/check-readmes.py --refresh paper/paper.md paper/paper.zh-CN.md`.
Leave the last measurement in Git until the next verified comparison archives it.

## Verify the clean revision

Check that `tag` has the form `vX.Y.Z`. Review and commit the changes after
the dialect and documentation checks. Run the following commands on that
clean revision. To reuse a successful local verification archive from that
revision, skip the first command and pass `--verification DIR` to `dry-run`
with the path to the extracted reports. Passing the ZIP file itself fails.
Keep `verified.sha256` in both the local and extracted report directories.
The extracted copy also needs the original `licenses/` directory.

```sh
python3 scripts/release.py verify "$tag"
python3 scripts/release.py dry-run "$tag" --brew-template /path/to/linuxbrew
```

## Check the upgrade evidence

Use a full clone. Local verification follows each parent back to the first
formula with a different version. The highest of those versions must match
the latest reachable stable tag. Its URL and checksum must match the tagged
formula. If a tag is missing, run `git fetch --tags origin` and check the
history before retrying. Release CI also checks the latest published GitHub
release for a new candidate.

Before sealing the archive, `verify` runs the [upgrade comparison](../tests/upgrade.py)
against the previous tag. It checks the old binary against that tag's formula
before running it. Set `BEFORE` to a local copy to skip that download.
The performance comparison still uses 0.10.0.

To use the local binary, substitute the first command below for `verify`
above. The next two check the reports in the default output directory.
Run `dry-run` after the final successful verification.

```sh
python3 scripts/release.py verify "$tag" --previous-binary "$BEFORE"
python3 -m json.tool out/ci/upgrade.json
unzip -p out/ci/verification.zip upgrade.json | cmp - out/ci/upgrade.json
```

Inspect `upgrade.json` for the commit, source tree, both versions, executable
digests and ordered results. Reports through 0.17.0 keep schema 2 and 22
cases, including the documented 0.14.0 to 0.15.0 file transitions and the
first `--explain` addition where applicable. Later candidates require schema 3
and a final `discovery` row. The helper pins each side by tag. It expects
an `addition` from 0.17.0 or when new names appear, and a `pass` for
unchanged inventories. Keep the published set fixed when extending the
source list. For example, an upgrade from 43 to 44 names requires only
43 on the older side. Removing a name fails. For each supported side
the helper checks the count and SHA-256 of the sorted names
joined by LF without a trailing LF. No errors or timeouts are allowed.
The manifest covers the report. Repacking checks the same identities and
outcomes again. Archives without this report require fresh verification.
Starting a new `verify` run invalidates the prior `release.json` for that tag.

## Reproduce the build and test installation

The dry run never publishes. It rejects inconsistent metadata and runs
the [negative tests](../tests/release_checks.py). It checks the formula
against the verified binary, builds two clean source exports in separate
Bazel output directories and compares both builds with the verified binary.
Investigate any difference between `build-1` and `build-2` before claiming
reproducibility.

The helper tests direct installation, a clean Homebrew install and an
upgrade. It uses separate copies of the supplied prefix with private caches
and configuration. It seeds the original formula URLs with the staged
downloads. Pass `--previous-binary FILE` to reuse a local asset matching the
previous tag's formula. To avoid downloading this file again, pass
`--previous-binary "$BEFORE"` to `dry-run` as well as `verify`.
Both Homebrew paths run the formula tests and verify the installed executable.
The build record in `out/$tag/release.json` identifies the tested tree, Rattle
revision and checksums.

The `verify` step builds both versions of the [paper](../paper/paper.md) twice.
It seals the tag, tree and named checksums in `papers.json` inside `verification.zip`.
The `dry-run` step rebuilds and compares the PDFs with those checksums.
Internal links use the release tag. Each footer gives the tested tree prefix.
Review `rjaq-paper.pdf` and `rjaq-paper.zh-CN.pdf` in `out/$tag`. The `papers` field
records the two SHA-256 digests. Keep the [tool cache](semantics.md#maintain-the-working-paper)
in `out/paper-tools` for offline rebuilding.

## Replay the installation checks

To rerun just the installation checks, use the same clean checkout, staged
binary and `SHA256SUMS`. Set `BEFORE` to the previous release asset. Keep
`TMPDIR` short enough for Homebrew's Unix sockets. If Homebrew reports
`Inherited sandbox permits writes to` for the private copy, set `TMPDIR` to a
short, writable scratch directory outside `/tmp` and retry with Homebrew's
sandbox enabled.

```sh
python3 scripts/release.py installed "$tag" --brew-template /path/to/linuxbrew --previous-binary "$BEFORE"
```

The command needs no compiler. It prints the stage, tag, digest and cases
for `direct`, `fresh`, `upgrade-before` and `upgrade-after`. Each stage
checks the private executable, raw NUL bytes, a structured compile error,
sequence recovery and preservation of the destination on failure.
Starting with 0.17.0 it also requires silent `--check` success.
Each stage runs `--capabilities` on the executable inside that prefix.
Releases through 0.17.0 must reject the flag with the expected usage error.
Later releases must list exactly the expected long names on every installation path.
An upgrade checks the previous and candidate tags separately, so an option
introduced by the candidate is required only after the upgrade.

A failure names the stage, case and differing result. Only a successful
`dry-run` writes the `installed` summary in `release.json`. Each stage includes
the inventory count and digest, or `null` for a verified legacy response.
An installation replay preserves the receipt on success and clears it on
failure. Installation checks leave `verification.zip` untouched.

## Publish and verify the downloads

Only proceed after local verification and the dry run both pass.
After tagging the same tree locally, run `python3 scripts/release.py check "$tag"`
on that commit. The check stays offline and read-only. In addition to the tag,
tree, staged binary, `SHA256SUMS`, formula and `verification.zip` digest, it
verifies `upgraded_from` and the ordered `installed` stages (`direct`, `fresh`,
`upgrade-before` and `upgrade-after`) in `out/$tag/release.json` against the
previous release tag and formula, expected probe cases, and per-version option
counts and digests. It rebuilds the PDFs and checks the staged bytes and `papers` digests.
If the check passes, publish `rjaq-linux-x86_64`, its `SHA256SUMS` file,
`verification.zip`, `rjaq-paper.pdf` and `rjaq-paper.zh-CN.pdf` from the staged directory.
Copy the archive's SHA-256
from the `verification_sha256` field of `out/$tag/release.json` into the
release notes. Verify the published binary using the
[direct download steps](guide.md#direct-download) and check the published
archive against that checksum. Compare the two downloaded PDFs with the staged copies.

## Refresh the comparison after publication

The [publication workflow](../.github/workflows/published-benchmarks.yml)
verifies the latest stable tag, formula and five public downloads. For the PDFs it also checks `papers.json` in the downloaded archive.
Tags predating the paper retain three downloads. It saves a
read-only receipt. A scheduled maintainer on the trusted Linux x86-64 host
also polls GitHub, so a missed event can be recovered. Keep the host online
with 8 physical AMD EPYC cores, the previous CPU selection, authenticated
`gh` and a full, clean checkout of `origin/main`. Never run PR code on this host.

Set `state` to a private directory outside the checkout with the verified
tool and runtime paths in `paths.json` and the public fixtures in
`public/traces.jsonl` and `public/bfcl.jsonl`. Keep the cache and submission
receipts between runs. The [worker](../scripts/refresh_benchmarks.py) uses
the following steps. Each takes `--state "$state"`.

1. Run `python3 scripts/refresh_benchmarks.py scan --state "$state"`. An active
   comparison needs no work. A passing frozen `release/*` run can be measured
   privately. Only a fresh download of the published binary can update the pages.
   Use `--rehearse` with the scan to preview the current release without publishing.
2. Check the upstream release and README references, digests, loaders and unchanged
   queries in `out/benchmark-refresh/plan.json`. Run `measure --reviewed PLAN_SHA`
   using the printed digest. The worker measures five workloads and records 700
   timed first-result trials separately from warm-ups and paused input.
3. Review the raw samples and `assessment.json`. Changed conditions, new
   failures or mismatches stop publication. So does an increase of at least
   20% in rjaq time or peak RSS when the change also reaches 0.10 ms or
   0.50 MiB respectively. Keep all results and investigate before retrying.
4. Run `render --reviewed SAMPLE_SHA`. Compare the README, comparison page and paper in
   both languages, the latency and workload figures, and the archived evidence.
   Run `submit --reviewed SAMPLE_SHA` with the same digest to open one PR.
5. From a fresh checkout use `resume --tag "$tag"` after an interrupted push
   or a change to main. A changed patch needs review. After the full
   `checks` and `core` jobs pass, `land --tag "$tag"` rechecks the public
   assets and the tested merge tree. Confirm the subsequent main CI run.
