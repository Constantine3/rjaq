"""Exercise the offline dispatcher with tiny, isolated Python suites."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from ci_checks import dispatch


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
        for name in ("ci_checks.py", "doc_review_checks.py", "release_checks.py"):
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
        for name in ("ci_checks.py", "doc_review_checks.py", "release_checks.py"):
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
