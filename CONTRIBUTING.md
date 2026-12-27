# Contributing to rjaq

[<img src="docs/rjaq-logo.png" width="92" align="right" alt="rjaq home">](README.md)

English | [简体中文](CONTRIBUTING.zh-CN.md)

You can help by reducing a failing query, testing a release, translating an
example or changing the interpreter. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
Submit only work you have permission to share under the [MIT license](LICENSE).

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
See the Tests section of the [guide](docs/guide.md) for the full suite.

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
measurements separately on the release host.

- Before every commit, run `python3 scripts/check-dialect.py` and fix any
  failures. This check also runs in `./scripts/ci.sh check`.
- Update English and Simplified Chinese documentation together. Run
  `python3 scripts/check-readmes.py` and review the translated prose.
- Reuse the [rjaq logo](docs/rjaq-logo.png) in both languages. The
  [chart generator](scripts/benchmark_charts.py) highlights rjaq in terracotta
  (`#B8745D` in light mode and `#D9957E` in dark mode). After changing the chart style or
  [stable comparison](docs/ai-benchmarks.md#stable-releases), run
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
Keep the existing historical link intact until [#310](https://github.com/Constantine3/rjaq/issues/310)
migrates the check that requires its version number.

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

Read the [build prerequisites](docs/guide.md) first. To build rjaq and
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
Use `./scripts/test.sh` for broader coverage. The [guide](docs/guide.md)
explains how to compare results with jq and jaq.

## Request review

Pushing a new commit cancels superseded checks on that pull request.
Look for both `checks` and `core` on the latest revision. Runs on other
pull requests, pushes to `main` and manual runs proceed independently.

Open a focused pull request against `main`. Fill in the
[pull request template](.github/PULL_REQUEST_TEMPLATE.md) once in either language.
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
