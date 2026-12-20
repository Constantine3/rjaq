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

## Version changes

Every version bump must ship a concrete, verifiable improvement. Describe
the user-visible change in the release notes and include evidence such as
a regression test, a reproducible measurement or an installation check.
Do not bump the version for a planned milestone or a version-only change.

## Required before every commit

Run the dialect check from the repository root and fix any failures
before committing.

```sh
python3 scripts/check-dialect.py
```
