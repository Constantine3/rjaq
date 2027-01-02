# Contributing to rjaq

[<img src="docs/rjaq-logo.png" width="92" align="right" alt="rjaq home">](README.md)

English | [简体中文](CONTRIBUTING.zh-CN.md)

You can help by reducing a failing query, testing a release, translating an
example or changing the interpreter. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
Submit only work you have permission to share under the [MIT license](LICENSE).

Use English only for issue and pull request titles and descriptions, task claims,
comments, reviews, replies and follow-ups. Keep the English and Simplified Chinese
documentation in sync.

## Preserve jq behavior

[100% jq feature and syntax compatibility](docs/compatibility.md#jq-compatibility-policy)
governs every change. For affected behavior, show the same command and input
on official jq and rjaq, including a boundary or rejection case. Check output
order, input consumption, diagnostics and exit status. Follow jq and
[investigate suspected upstream bugs](docs/compatibility.md#upstream-bugs)
before changing behavior. A proof against another model cannot waive a difference.
Keep extensions opt-in and preserve existing jq invocations.

## Find an open task

Browse [good first issue](https://github.com/Constantine3/rjaq/issues?q=is%3Aissue%20is%3Aopen%20no%3Aassignee%20label%3A%22good%20first%20issue%22)
or [help wanted](https://github.com/Constantine3/rjaq/issues?q=is%3Aissue%20is%3Aopen%20no%3Aassignee%20label%3A%22help%20wanted%22).
Both searches show open issues without an assignee and exclude pull requests.
Someone may already be working on an unassigned issue. Read the prerequisites
and comments, check linked PRs and look through the
[open PRs](https://github.com/Constantine3/rjaq/pulls).

If you decide to start, you can leave a short comment describing your plan.
When your PR fixes the issue, link it in the description with `Closes #NNN`,
replacing `NNN` with the issue number.

For example, you can translate a CLI example and run the
[offline checks](#prepare-a-change) without building Rattle. For interpreter
changes, see the [interpreter tests](#test-interpreter-changes).

## Reproduce a problem without building Rattle

On Linux x86-64, [install the release binary](docs/guide.md) and try a
small example with synthetic log records.

```sh
rjaq --version
printf '%s\n' '{"status":"ok"}' '{"status":"error"}' |
  rjaq -cs 'map(select(.status == "error")) | length'
# 1
```

For a small regression, put a filter, one input and each expected output
on separate lines. End each case with a blank line. Here `.[]` yields two
values and `empty` yields none.

```sh
(
  d=$(mktemp -d) || exit 1
  trap 'rm -f "$d/quick.tests" "$d/log" && rmdir "$d"' EXIT
  printf '%s\n' '.[]' '[1,2]' '1' '2' '' 'empty' 'null' '' > "$d/quick.tests" || exit 1
  rjaq --run-tests "$d/quick.tests" > "$d/log" || exit $?
  summary=$(tail -n 1 "$d/log") || exit 1
  printf '%s\n' "$summary"
  test "$summary" = '2 out of 2 tests passed'
)
```

Check the command status before reading the last line. Changing the
expected `2` to `3` makes `--run-tests` exit 1. An empty file exits 0
with `0 out of 0 tests passed`, so the count check catches it.
See the [development guide](docs/development.md#tests) for the full suite.

Check the [changelog](CHANGELOG.md) and [existing issues](https://github.com/Constantine3/rjaq/issues).
If you [open an issue](https://github.com/Constantine3/rjaq/issues/new/choose),
include the version, platform, command, minimal input, expected and actual
output, stderr and exit status. For compatibility reports, include the exact
jq or jaq version and check the [known differences](docs/compatibility.md).

Use invented data in public reports and tests. Remove credentials, private
prompts, identifiers and local paths. Report suspected security issues
privately as described in [SECURITY.md](SECURITY.md).

## Prepare a change

Fork the repository and create a branch from `main`. Check the
[roadmap](docs/roadmap.md) for planned work. For a new filter or a change
to existing behavior, a small input and the desired output help reviewers
discuss the design early.

From the repository root on Linux, run these checks with Bash, Python 3,
Git, GNU `sha256sum` and GNU time at `/usr/bin/time`. They work without
the compiler.

```sh
./scripts/ci.sh check
python3 tests/ci_checks.py
python3 tests/release_checks.py
```

These commands reproduce the required `checks` job. The second command
runs the upgrade fixtures and the offline harness tests in `tests/bench_ai.py`,
`tests/bench_queries.py` and `tests/streaming_paths.py` once each. They use
synthetic data and local stand-ins. The third checks the ordered upgrade
results and inventory digests on sealing and repacking. Run performance
measurements separately on the release host. For full local verification
before publication, follow the [Linux release runbook](docs/releasing.md).

Run `python3 scripts/doc_lengths.py` to check page lengths or
`./scripts/ci.sh check` for all static checks. Each language counts separately.
Examples and tables count toward nonblank physical lines. The character count
excludes whitespace and is for reference. The `line_limits` in
`scripts/doc-pages.json` warn at 90% through the limit and fail only above it.

Keep each README within 100 lines, each roadmap within 90 and each user guide
within 850. Move longer examples to the guide, task details to issues and
maintainer instructions to the development or release guide. The 350-line
limit applies to the benchmark overview once its pair is registered.
Keep detailed comparisons and history on linked pages. Archives and generated
reports have no length limit and still undergo integrity checks.
Explain any limit change in the PR with before and after counts in both languages.

- Before every commit, run `python3 scripts/check-dialect.py` and fix any
  failures. This check also runs in `./scripts/ci.sh check`.
- Update English and Simplified Chinese documentation together. Run
  `python3 scripts/check-readmes.py` and review the translated prose.
- Reuse the [rjaq logo](docs/rjaq-logo.png) in both languages. The
  [chart generator](scripts/benchmark_charts.py) highlights rjaq in terracotta
  (`#B8745D` in light mode and `#D9957E` in dark mode). After changing the chart style or
  [historical comparison](docs/ai-benchmarks.md#stable-releases), run
  `python3 scripts/benchmark_charts.py` and check both languages again.
- For optimizations, follow [AGENTS.md](AGENTS.md). Compare both builds,
  record their revisions and SHA-256 digests, save raw samples under
  `docs/benchmarks/` and report regressions alongside improvements.

## Choose tools for a comparison

For every benchmark or design review, [refresh the survey](docs/ai-benchmarks.md#choosing-comparison-tools)
for the task. Search current upstream documentation and releases. Include
additional relevant projects. Record the date, URL, exact version or commit,
command, observation, limits and what rjaq should adopt or avoid.

Default to the latest published stable artifacts. Verify rjaq against the
release and formula. Save tags, revisions, build IDs and digests in
machine-readable evidence. Use tool names and an observation date without
version numbers in new README highlights, benchmark prose, tables and charts.
Both READMEs may feature selected verified strengths with the workload,
conditions and a link to the full comparison, including slower results,
exclusions and raw data. Label source builds and historical runs separately.
Keep the live comparison from [#310](https://github.com/Constantine3/rjaq/issues/310)
separate from the historical tables and their original release identities.

Run each applicable tool under the same conditions. Show a checked result or
the evidence for exclusion for every tool and case. Keep native equivalents
separate from identical commands. Rank only verified matches. Record input
and output checks, hardware, concurrency, file or pipe, warmups, raw samples,
elapsed time, peak RSS and relevant temporary I/O. Report regressions and
update both languages. Keep correctness and upgrade tests in place. Required
CI must work without downloading comparison tools. Ordinary bug reports
do not need a survey.

## Test interpreter changes

Use `.rt` files under `src/` for the interpreter and native tests. Preserve
`#![dialect(Rattle)]` in `src/main.rt` and its inheritance in child modules.
Do not add `.rs` files or switch dialects. Add a regression test for a fix.
External CLI tests live in [tests/](tests/).

Read the [build prerequisites](docs/development.md#build) first. To build rjaq and
run native and CLI tests with the same prebuilt compiler as CI, run the
following command. It checks the compiler download against a pinned SHA-256
digest. The offline upgrade comparison reuses that build for 22 behavioral
cases and requires discovery on both sides, even when the version still
matches the previous release.

```sh
RJAQ_PREBUILT=1 ./scripts/ci.sh core
```

For the default setup, run `./scripts/ci.sh core`. It calls `./scripts/setup.sh`
to build the pinned compiler if needed. To reuse a matching Rattle checkout,
set `RATTLE_HOME` before the first setup.

After edits, rebuild with `bazel build //:rjaq` before running CLI tests.
For a focused check, run `python3 tests/agent_cli.py ./bazel-bin/rjaq`.
Use `./scripts/test.sh` for broader coverage. The [development guide](docs/development.md#tests)
explains how to compare results with jq and jaq.

To cite extra CLI tests in a PR review, reserve a clean checkout and its
build output directory for one run. Record the commit and tree with
`git rev-parse HEAD 'HEAD^{tree}'`. For a test merge also record the base
and PR head. Wait for `core` to pass, then confirm the same commit, tree
and clean checkout. A missing, interrupted or different run cannot support
the review. Two stale files can pass `cmp`.

Run `cmp bazel-bin/rjaq bazel-bin/rjaq.verdict`. On success, copy the CLI
bytes to a fresh directory for this run and record the copy's SHA-256.
Run the extra tests against that copy. Check its digest before and after
testing and discard the results if it changes. Cite the commit, tree,
digest, command and outcome. Different trees can produce identical bytes.

### Replay the long-log checks

Hosted `core` reuses the proof-checked CLI. To run just its 61 long-log
cases offline on Linux, use the same build, GNU time and a fresh output
path. The runner generates local inputs and records 109 samples. Reading
the report checks the digest and results without running the CLI.

```sh
cmp bazel-bin/rjaq bazel-bin/rjaq.verdict
sha=$(sha256sum < bazel-bin/rjaq.verdict | cut -d' ' -f1)
python3 scripts/long_logs.py run bazel-bin/rjaq --sha256 "$sha" --output logs.json
python3 scripts/long_logs.py read logs.json --sha256 "$sha"
```

Add `--case csv-2097152-skip-before` to both commands to inspect that case
with its 64 KiB control. A focused report cannot pass the full check.
Keep the first failure and its replay command.

The gate checks exact bytes, row counts and exits. For small outputs,
each peak must stay below 8,192 KiB. When the skipped field grows from
64 KiB to 2 MiB, the median of three peaks may grow by at most 1,024 KiB
for each CSV and TSV projection or field count. Returning a large value
or a full record has a separate size-dependent bound. With a 65,536-byte
group budget, two keys must fit in memory. For 30,000 distinct keys,
spilling must occur when allowed and `--no-spill` must exit 5 with
`spill_disabled` and no output. The checks use raw KiB and bytes.
Elapsed time is recorded separately.

## Translation review

Either language can lead a change. Keep the paired section and its links current
when changing a constraint, default or example. Use the
[shared glossary](docs/translation-glossary.md) for terms and literal identifiers.

- English first: changing “checked by default” to “not checked by default”
  also changes “默认检查” to “默认不检查”. Review the Chinese sentence in context.
- Chinese first: changing “最多重试 3 次” to “最多重试 2 次” changes the English
  limit from “at most 3 retries” to “at most 2 retries”. Check the unit and limit.

Before requesting review, compare the paired diff for negation, defaults,
limits, units, ordering, code, error text, qualifications and performance
regressions. Keep runnable commands and their output byte-for-byte equivalent.

Every pair in `scripts/doc-pages.json` uses the review format from the
[README pilot](https://github.com/Constantine3/rjaq/issues/346), including
generated Markdown reports. Register the English path under `required`.
Keep the review beside the pages, replacing the English `.md` suffix with
`.i18n.json`. When moving a pair, update its path and links and move its
review file too. After a split, review each resulting pair and remove
records for pages that no longer exist.

Check both languages by hand, including image descriptions, expandable
examples, output and any new benchmark highlights. From the repository
root, refresh just the pair you reviewed, English first. For example,

```sh
python3 scripts/check-readmes.py --refresh README.md README.zh-CN.md
```

Review the `README.i18n.json` diff with both pages. Section `0` is the
preamble with path `[]`. Later paths follow the English heading hierarchy.
Each label ends in `[n]`, counting identical headings under one parent from
`1`. Each side has its own SHA-256 of the UTF-8 bytes of
`json.dumps([level, heading, body], ensure_ascii=False, separators=(",", ":"))`.
The paired parser reads UTF-8, normalizes CRLF and CR to LF and separates
the heading level and text. The full body includes blank lines, comments,
code fences and expected output such as `# true`.

Both modes validate structure, links, examples, terminal illustrations and
benchmark evidence before checking or refreshing the record. CI reads the
records without rewriting them. It rejects missing, stale or orphaned records.
Refresh each reviewed pair separately, then run `python3 scripts/check-readmes.py`
without arguments to check all records together.
A refresh records your review. It cannot verify meaning or run the example.
The `core` job runs the first example against the executable.

Run `python3 scripts/check-readmes.py`, `./scripts/ci.sh check`,
`python3 tests/ci_checks.py` and `python3 tests/release_checks.py` on Linux.

## Request review

Pushing a new commit cancels superseded checks on that pull request.
Look for both `checks` and `core` on the latest revision. Runs on other
pull requests, pushes to `main` and manual runs proceed independently.

Open a focused pull request against `main`. Fill in the
[pull request template](.github/PULL_REQUEST_TEMPLATE.md) in English.
Link related issues and explain what changes for users. List the commands
you ran, results and untested cases. Highlight changes in output, errors
or resource use. If you update the patch during review, rerun the affected
checks and share the results.

## Maintainer merge queue

The repository owner can test 1 to 8 reviewed PRs together. Use a trusted
checkout of `main`, Git with `merge-tree --write-tree`, current Python 3
and `gh` signed in to GitHub. Set the local Git author identity. Keep
workflow changes in separate PRs. Run `python3 tests/merge_queue_checks.py`
for an offline rehearsal.

Choose an order. Set `BASE` to the exact current main commit, `N` and `M`
to PR numbers and `A` and `B` to their approved head commits. Use full
commit IDs. Each command previews by default. Review its output and repeat
with `--apply` to write.

```sh
python3 scripts/merge_queue.py stage --base "$BASE" "$N@$A" "$M@$B"
python3 scripts/merge_queue.py land --pr "$PR" --head "$HEAD" --base "$BASE" "$N@$A" "$M@$B"
```

If `stage` prints `Created` and a queue commit but the PR request is
interrupted, set `QUEUE_HEAD` to that full commit ID. Keep the original
`BASE`, member commits and order. Preview recovery before trying to write.

```sh
python3 scripts/merge_queue.py recover --base "$BASE" --head "$QUEUE_HEAD" "$N@$A" "$M@$B"
```

For a single matching open PR, `recover` reports its link and CI status,
even while checks are pending. Only if no PR has ever matched can
`--apply` attempt to open one after fresh checks. A changed branch, a
closed or merged PR, multiple matches or an uncertain result stops the write.
Recovery never changes branches, merges or retries a write. If the response
is lost again, repeat the preview.

A conflict normally stops the queue. For competing additions at the top
of both pending changelogs, the owner can request a separate preview.

```sh
python3 scripts/merge_queue.py stage --preview-paired --base "$BASE" "$N@$A" "$M@$B"
```

The queue first tests each approved head alone against `BASE`. Update any
PR that conflicts with `main` before trying again. To combine members, the
queue can resolve conflicts only if Git finds a single merge base and
exactly three ordinary files in conflict, namely
`CHANGELOG.md`, `CHANGELOG.zh-CN.md` and `CHANGELOG.i18n.json`. The trusted
resolver checks the existing reviews and prepends the new member's bullets
in both languages. It keeps Git's other clean merges, takes no replacement
files and runs no member code.

At each affected step, compare the meaning of the two diffs and check the
three blob IDs and the full tree ID. Set `DIGEST` to the displayed SHA-256
only after reviewing the base, ordered PRs, approved heads and every
intermediate tree.

```sh
python3 scripts/merge_queue.py stage --apply --confirm-paired "$DIGEST" --base "$BASE" "$N@$A" "$M@$B"
```

For `recover` and `land`, add `--preview-paired` to the commands above.
Check the digest again, then replace that flag with
`--apply --confirm-paired "$DIGEST"` to write. Each command rebuilds the
trees. Temporary commit times may differ. Recovery and landing still
require the exact pushed tip and both parents at each step.

Review the next group while the current group runs. A member that is
behind `main` can keep its approved head if it merges cleanly and passes
its checks. Resolve conflicts or changed dependencies before staging.
Bring a standalone PR up to date with `main` when it reaches the front.

Once the previous merge and its tree are confirmed, `stage` can start
while both jobs on that push are running or passing. Check the local
results and the linked main run before `land`. The `land` command requires
both the push run on `BASE` and the integration PR to pass. If the push
check fails, stop and investigate.

Before each write, the queue rechecks the base push and the latest PR state.
If a rerun replaces a job during the check, the queue stops.
Review new commits and resolve open discussions before previewing again.

1. Run `stage` first. Each member needs a current owner approval, resolved
   threads and successful `checks` and `core`. The queue checks the dialect
   at each merge and opens one PR from a new `queue/*` branch. Original
   commits stay in the history.
2. Inspect the combined diff, linked issues and full CI logs. Set `PR` and
   `HEAD` from that integration PR. Require up-to-date GitHub Actions results
   on the protected branch. Rerun the whole workflow together if needed.
   Use `land` with the same ordered inputs. It
   verifies the test merge and uses a merge commit. Squashing or rebasing
   loses the ancestry that lets GitHub mark the original PRs merged.
3. Verify the resulting tree, member PRs, issues and the new push run.
   Stop if anything differs. A moved branch or new review can invalidate a
   batch. Close a superseded integration PR, retain its evidence and rebuild
   from the current inputs. For a failing combination, split it into smaller
   groups. Never force an existing branch or bypass a failed check.
   If staging stops after creating a branch, compare its tip with the
   printed commit. If a matching PR exists, continue reviewing it.
   Otherwise inspect the leftover branch before retrying. `stage` will
   not reuse it. Preserve the branch if its history or ownership is unclear.
