"""Exercise full verification with local stand-ins for builds and individual suites."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class VerifyChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="verify checks ")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        scripts = self.work / "scripts"
        shutil.copytree(ROOT / "scripts", scripts)
        tests = self.work / "tests"
        shutil.copytree(ROOT / "tests/upstream", tests / "upstream")
        (tests / "jq").mkdir()
        shutil.copy(ROOT / "tests/jq/cases.jsonl", tests / "jq")

        def tool(name, body):
            path = self.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
            path.chmod(0o755)
            return path

        for name in ("bazel", "scripts/setup.sh", "cargo", "jotdown"):
            tool(name, "exit 0")
        tool("git", "echo revision")
        for name in ("rjaq", "rjaq_test_harness"):
            path = tool("bazel-bin/" + name, "echo rjaq")
            shutil.copy(path, path.with_suffix(".verdict"))
        tool(".rattle/rattle/build/rattle", "exit 0")
        shutil.copy(ROOT / "tests/native.py", tests)
        (self.work / "bazel-bin/rjaq.tests.test-list").write_text("0123456789abcdef rjaq::one\n")
        log = self.work / "bazel-testlogs/rjaq_test/test.log"
        log.parent.mkdir(parents=True)
        log.write_text("ok rjaq::one\n1 passed, 0 failed\n")
        self.pin = tool("target dir/debug/jaq", "echo pinned")
        self.explicit = tool("local jaq", "echo explicit")
        self.calls = self.work / "calls"
        self.env = dict(os.environ, HOME=tmp.name, PATH=tmp.name + os.pathsep + os.environ["PATH"],
                        CARGO_TARGET_DIR=str(self.pin.parents[1]), JAQ_SOURCE=str(self.work / "jaq source"),
                        CI_REPORTS=str(self.work / "reports"), TMPDIR=tmp.name, JAQ_REFERENCE="")

        # Keep the upstream driver's actual argument parsing, inventory and filter dispatch.
        driver = tests / "upstream/run.py"
        driver.rename(driver.with_name("driver.py"))
        driver.write_text("""
import os
from pathlib import Path
import driver

def export(source, work):
    assert source == Path(os.environ['JAQ_SOURCE'])
    (work / 'source').touch()

def generate(work, args):
    # build_reference has already selected the executable. The stub emits
    # no manual or shell corpus, so leave those suites out of this dispatch test.
    assert args.manual and args.shell and args.units and args.reference.is_file()
    args.manual_tests = args.shell_tests = None

def inventory(candidate, work):
    if os.environ['FAIL'] == 'inventory':
        raise SystemExit(19)

driver.export = export
driver.registry.check = inventory
driver.unit_cases = driver.prepare = lambda work: None
driver.generate_examples = generate
# A single fixture row cannot stand in for a real suite whose indexed
# jq controls refer to original upstream case numbers.
suite = 'fixture/dispatch'
driver.build = lambda work: {Path(suite): work / 'dispatch'}
driver.run_suite = lambda *args: [dict(test='dispatch', passed=True)]
driver.expected_suites = lambda **options: {suite: (1, 1)}
raise SystemExit(driver.main())
""")
        self.cli = ("cli flags agent_cli streaming jq_compatibility spill codecs "
                    "roundtrip integers builtins semantics unicode").split()
        for name in [*self.cli, "builtin_differential", "filters", "differential", "../scripts/check-dialect",
                     "../scripts/contract_coverage", "../scripts/semantic_coverage"]:
            (tests / (name + ".py")).write_text("""
import json, os, sys
from pathlib import Path
name = Path(sys.argv[0]).stem
args = sys.argv[1:]
if '--source' in args:
    assert (Path(args[args.index('--source') + 1]) / 'source').exists()
with open(os.environ['HOME'] + '/calls', 'a') as log:
    print(json.dumps([name, *args]), file=log)
if name == os.environ['FAIL']:
    raise SystemExit(19)
""")

    def dispatch(self, *cmd, fail="", reference=""):
        self.calls.write_text("")
        run = subprocess.run(cmd, cwd=self.work, env=dict(self.env, FAIL=fail, JAQ_REFERENCE=str(reference)),
                             text=True, capture_output=True, timeout=20)
        if fail:
            self.assertNotEqual(run.returncode, 0, run.stderr)
        else:
            self.assertEqual(run.returncode, 0, run.stderr)
        return [json.loads(row) for row in self.calls.read_text().splitlines()]

    def test_verify(self):
        for reference in ("", self.explicit):
            with self.subTest(reference=reference):
                calls = self.dispatch("./scripts/ci.sh", "verify", reference=reference)
                self.assertEqual([args for name, *args in calls if name == "contract_coverage"], [["--check"]])
                self.assertEqual(calls[-1], ["semantic_coverage", "--core", "./bazel-bin/rjaq"])
                filters = [args for name, *args in calls if name == "filters"]
                self.assertEqual(len(filters), 1, filters)
                args, = filters
                self.assertEqual(len(args), 5)
                self.assertEqual(args[1:4], ["--reference", str(reference or self.pin), "--source"])
                self.assertEqual([name for name, *_ in calls if name in self.cli or name == "builtin_differential"],
                                 [*self.cli, "builtin_differential"])
                self.assertIn(["jq_compatibility", "./bazel-bin/rjaq"], calls)
                report = json.loads((self.work / "reports/upstream.jsonl").read_text())
                self.assertEqual((report["suite"], report["case"], report["passed"]),
                                 ("fixture/dispatch", 1, True))
                self.assertNotIn("oracle", report)
                for name, *args in calls:
                    if name in ("cli", "agent_cli", "codecs", "integers", "builtins", "semantics", "unicode",
                                "builtin_differential"):
                        self.assertEqual(args, ["./bazel-bin/rjaq", "--reference", str(reference or self.pin)])
                self.assertIn("CLI tests passed", (self.work / "reports/build.txt").read_text())

    def test_verify_fails_closed(self):
        calls = self.dispatch("./scripts/ci.sh", "verify", fail="inventory")
        self.assertFalse(any(name == "filters" for name, *_ in calls))
        self.assertNotIn("CLI tests passed", (self.work / "reports/build.txt").read_text())
        for failure in ("contract_coverage", "filters", "jq_compatibility", "builtin_differential", "semantic_coverage"):
            calls = self.dispatch("./scripts/ci.sh", "verify", fail=failure)
            self.assertEqual(calls[-1][0], failure)
            self.assertNotIn("CLI tests passed", (self.work / "reports/build.txt").read_text())

    def test_reference(self):
        args = ("./scripts/test.sh", "--reference", str(self.explicit))
        calls = self.dispatch(*args)
        self.assertEqual(calls[-2], ["filters", "./bazel-bin/rjaq", "--reference", str(self.explicit)])
        self.assertEqual(calls[-1][0], "builtin_differential")
        self.assertEqual(sum(row[0] == "filters" for row in calls), 1)
        self.assertEqual(self.dispatch(*args, fail="filters"), calls[:-1])


if __name__ == "__main__":
    unittest.main()
