# Third-party notices

English | [简体中文](THIRD_PARTY_NOTICES.zh-CN.md)

The [MIT license](LICENSE) covers original rjaq code and documentation.
Third-party material retains its own terms. Keep these notices with copies
of the corresponding material.

## Linux executable

rjaq links the standard library of [Rattle at 3237c1496](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56).

> Rattle
>
> Copyright 2026 Anthropic PBC
>
> This product includes software developed at Anthropic PBC.

See the [Apache License 2.0](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/LICENSE),
[project notice](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/NOTICE)
and [Rattle notices](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/NOTICE).
The latter identifies the separately licensed parts of the library,
including Unicode data and code adapted from other projects. Starting
with 0.16.0, the release helper includes these texts in `verification.zip` under
`licenses/`. Keep the notices with the binary when redistributing it.

## Test materials

The upstream suite uses [jaq at 6ff4cef](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc).
Cases in the verification report include fixtures and filter expressions
from that project. See the [jaq MIT license](docs/licenses/jaq-MIT.txt).
The jq and jaq executables used for comparison are separate test tools.

The [jq fixtures](tests/jq/cases.jsonl) adapt programs, inputs and modules from
[Stephen Dolan and the jq contributors](https://github.com/jqlang/jq/tree/34f7186b86743a083a589741b6cea95293524108/tests).
We extracted test cases into JSON and recorded CLI observations. Retain the
[jq MIT notice](docs/licenses/jq-MIT.txt) and credit for the
[manual examples](https://jqlang.org/manual/v1.8/) under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).

## Development tools

The optional prebuilt compiler comes from a [community build](https://github.com/CS21B043/rattle-bench/releases/tag/rattle-3237c1496).
That release provides a separate archive of compiler notices. rjaq does
not ship the compiler. See the [upstream instructions](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bootstrap/notices.sh)
if you redistribute the compiler itself.
