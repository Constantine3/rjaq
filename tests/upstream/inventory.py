"""Pinned jaq revision and expected (distinct tests, cases) per suite."""

REV = "6ff4cef8c8ed6ad4bcf6684771e5776786896cfc"

# Some libtest functions construct dozens of cases. Check both counts.
INTEGRATION = {
    "jaq-core/tests/defs.rs": (21, 25),
    "jaq-core/tests/funs.rs": (24, 29),
    "jaq-core/tests/path.rs": (23, 81),
    "jaq-core/tests/tests.rs": (109, 177),
    "jaq-fmts/tests/formats.rs": (4, 62),
    "jaq-fmts/tests/funs.rs": (23, 23),
    "jaq-json/tests/defs.rs": (13, 30),
    "jaq-json/tests/funs.rs": (35, 91),
    "jaq-std/tests/defs.rs": (50, 75),
    "jaq-std/tests/funs.rs": (52, 101),
    "jaq/tests/golden.rs": (21, 21),
    "jaq/tests/repl.exp": (1, 1),
}


def expected_suites(*, units=False, manual=False, shell=False):
    suites = INTEGRATION.copy()
    if units:
        suites["jaq-core/tests/unit_probes.rs"] = (11, 87)
        suites["jaq-fmts/tests/unit_formats.rs"] = (12, 46)
    if manual:
        suites["docs/jq-tests.jq"] = (579, 579)
    if shell:
        suites["docs/shelltest.rs"] = (100, 100)
    return suites


# scripts/ci.sh verify enables all three options.
RELEASE = expected_suites(units=True, manual=True, shell=True)
