# Contributing to rjaq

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
- For optimizations, follow [AGENTS.md](AGENTS.md). Compare both builds,
  record their revisions and SHA-256 digests, save raw samples under
  `docs/benchmarks/` and report regressions alongside improvements.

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

Open a focused pull request against `main`. Link any related issues, explain
what changes for users and list the commands you ran, results and untested
cases. Highlight changes in output, errors or resource use. If you update
the patch during review, rerun the affected checks and share the results.
