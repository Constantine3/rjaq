"""Exercise the offline dispatcher with tiny, isolated Python suites."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ci_checks
from ci_checks import dispatch, tools_changed


class ToolScope(unittest.TestCase):
    def test_diff_includes_removed_tools_and_excludes_contract_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.org",
                                "-c", "commit.gpgSign=false", "-c", "core.hooksPath=/dev/null", *args],
                               cwd=root, check=True, capture_output=True)

            def change(*paths):
                for name in paths:
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(name)
                git("add", "-A")
                git("commit", "-qm", "fixture")

            git("init", "-q")
            change("scripts/original.py")
            change("src/main.rt", "tests/agent_cli.py", "scripts/contract-baseline.tsv",
                   "specs/Allows.antt", "docs/guide.md", "README.md")
            for event in ("push", "pull_request"):
                self.assertFalse(tools_changed(event, root))
            for event in (None, "workflow_dispatch", "other"):
                self.assertTrue(tools_changed(event, root))
            (root / "scripts/original.py").rename(root / "docs/moved.py")
            change()
            self.assertTrue(tools_changed("pull_request", root))
            for name in [".github/workflows/ci.yml", ".bazelrc", "MODULE.bazel.lock", "BUILD.bazel",
                         "scripts/build.py", "tests/dispatch_checks.py", "tests/upgrade_events.py",
                         "tests/upstream/test_log.py", "tests/semantic_mutations.py"]:
                with self.subTest(name=name):
                    change(name)
                    self.assertTrue(tools_changed("push", root))

    def test_ci_never_treats_a_failed_comparison_as_an_empty_diff(self):
        with patch("subprocess.check_output", side_effect=subprocess.CalledProcessError(1, "git")):
            with self.assertRaises(subprocess.CalledProcessError):
                tools_changed("pull_request")

    def test_ci_only_dispatches_release_fixtures_after_full_success(self):
        with patch.object(ci_checks, "tools_changed") as changed, patch.object(ci_checks, "check_product") as product, \
                patch.object(ci_checks, "verify_gnu_time") as timer, patch.object(ci_checks, "dispatch") as suites, \
                patch("subprocess.run") as run:
            changed.return_value = False
            ci_checks.main(["--ci"])
            product.assert_called_once()
            timer.assert_not_called()
            suites.assert_not_called()
            run.assert_not_called()
            changed.return_value = True
            ci_checks.main(["--ci"])
            timer.assert_called_once()
            suites.assert_called_once()
            run.assert_called_once_with([sys.executable, ci_checks.ROOT / "tests/release_checks.py"],
                                        cwd=ci_checks.ROOT, check=True)
            run.reset_mock()
            suites.side_effect = subprocess.CalledProcessError(1, "fixtures")
            with self.assertRaises(subprocess.CalledProcessError):
                ci_checks.main(["--ci"])
            run.assert_not_called()


class DispatchChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tests = Path(tmp.name)
        self.log = self.tests / "runs"
        self.sentinel = self.tests / "unexpected"
        self.steps = ("first_checks.py", "second_checks.py", "last_checks.py", "bench.py")
        self.record = (
            "from pathlib import Path\n"
            "with Path(__file__).with_name('runs').open('a') as log:\n"
            "    print(Path(__file__).name, file=log)\n"
        )
        for name in self.steps:
            (self.tests / name).write_text(self.record)
        for name in ("ci_checks.py", "release_checks.py"):
            self.unexpected(name)

    def unexpected(self, name):
        (self.tests / name).write_text(
            "from pathlib import Path\nPath(__file__).with_name('unexpected').touch()\n"
        )

    def rejected(self, steps, message):
        with self.assertRaises(SystemExit) as error:
            dispatch(self.tests, steps)
        self.assertEqual(str(error.exception), message)
        self.assertFalse(self.log.exists())
        self.assertFalse(self.sentinel.exists())

    def test_new_file_is_not_run(self):
        self.unexpected("forgotten_checks.py")
        self.rejected(self.steps, "unregistered suites: forgotten_checks.py")

    def test_missing(self):
        (self.tests / "last_checks.py").unlink()
        self.rejected(self.steps, "missing suites: last_checks.py")

    def test_duplicate(self):
        self.rejected((*self.steps, "second_checks.py"), "duplicate suites: second_checks.py")

    def test_alias_cannot_repeat_a_suite_or_run_the_dispatcher(self):
        for name in ("./first_checks.py", "./ci_checks.py", "sub/../second_checks.py"):
            with self.subTest(name=name):
                self.rejected((*self.steps, name), f"expected a relative suite name without aliases: {name}")

    def test_exceptions_are_not_dispatched(self):
        for name in ("ci_checks.py", "release_checks.py"):
            with self.subTest(name=name):
                self.rejected((*self.steps, name), f"excluded suites: {name}")

    def test_once_in_order(self):
        def in_process():
            with self.log.open("a") as log:
                print("inline", file=log)

        dispatch(self.tests, iter((self.steps[0], in_process, *self.steps[1:])))
        expected = ["first_checks.py", "inline", "second_checks.py", "last_checks.py", "bench.py"]
        self.assertEqual(self.log.read_text().splitlines(), expected)
        self.assertFalse(self.sentinel.exists())

    def test_stop_on_failure(self):
        (self.tests / "second_checks.py").write_text(self.record + "raise SystemExit(19)\n")
        with self.assertRaises(subprocess.CalledProcessError) as error:
            dispatch(self.tests, self.steps)
        self.assertEqual(error.exception.returncode, 19)
        self.assertEqual(self.log.read_text().splitlines(), ["first_checks.py", "second_checks.py"])
        self.assertFalse(self.sentinel.exists())


if __name__ == "__main__":
    unittest.main()
