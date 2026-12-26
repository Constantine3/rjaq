"""Offline checks for the shared native stage of core and verify."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import native

ROOT = Path(__file__).resolve().parents[1]
FIRST = "0123456789abcdef rjaq::one"
SECOND = "123456789abcdef0 rjaq::two"
LIST = f"{FIRST}\n{SECOND}\n"
LOG = "ok      rjaq::two\nok      rjaq::one\n2 passed, 0 failed\n"


class NativeChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inventory = self.root / "bazel-bin/rjaq.tests.test-list"
        self.log = self.root / "bazel-testlogs/rjaq_test/test.log"
        self.inventory.parent.mkdir()
        self.log.parent.mkdir(parents=True)
        self.inventory.write_text(LIST)
        self.log.write_text(LOG)

    def test_order_and_growth(self):
        self.assertEqual(native.check(self.inventory, self.log), 2)
        self.inventory.write_text(LIST + "2222222222222222 rjaq::three panics 4142\n")
        header = 'exec ${PAGER:-/usr/bin/less} "$0" || exit 1\nExecuting tests from //:rjaq_test\n-----\n'
        self.log.write_text(header + "ok rjaq::three\n" + LOG.replace("2 passed", "3 passed"))
        self.assertEqual(native.check(self.inventory, self.log), 3)

    def test_invalid_inventory(self):
        for bad in ["", LIST[:-1], FIRST + "\n" + FIRST + "\n", LIST.replace("two", "one"),
                    LIST.replace("123456789abcdef0", "0123456789abcdef"),
                    LIST.replace("one", "one ignored"), LIST.replace("\n", " ignored\n"),
                    LIST.replace("two", "two panics f"), LIST.replace(" rjaq::two", "")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.inventory.write_text(bad)
                native.check(self.inventory, self.log)

    def test_invalid_results(self):
        for bad in ["", LOG[:-1], LOG.replace("two", "one"), LOG.replace("two", "unrelated"),
                    LOG.replace("ok", "ignored", 1), LOG.replace("ok", "FAILED", 1),
                    LOG.split("\n", 1)[1], LOG.split("2 passed")[0], LOG + "2 passed, 0 failed\n",
                    LOG.replace("0 failed", "1 failed"), LOG.replace("2 passed", "1 passed"),
                    LOG.replace("rjaq::one", ""), LOG.replace("ok      ", "ok\x00 ")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.log.write_text(bad)
                native.check(self.inventory, self.log)
        for path, text in [(self.inventory, LIST), (self.log, LOG)]:
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                native.check(self.inventory, self.log)
            path.write_text(text)

    def test_both_stages_stop_on_mismatch(self):
        for name in ("scripts/ci.sh", "scripts/test.sh", "tests/native.py"):
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            shutil.copy(ROOT / name, path)
        for name in ("scripts/setup.sh", "bazel"):
            path = self.root / name
            path.write_text("#!/bin/sh\nexit 0\n")
            path.chmod(0o755)
        for name in ("rjaq", "rjaq_test_harness"):
            for suffix in ("", ".verdict"):
                (self.inventory.parent / (name + suffix)).write_bytes(b"checked")
        self.log.write_text(LOG.replace("two", "unrelated"))
        env = dict(os.environ, HOME=str(self.root), PATH=f"{self.root}:{os.environ['PATH']}",
                   CI_REPORTS=str(self.root / "reports"))
        for stage in ("core", "verify"):
            with self.subTest(stage=stage):
                p = subprocess.run(["./scripts/ci.sh", stage], cwd=self.root, env=env,
                                   capture_output=True, text=True, timeout=10)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn("Native test check failed", p.stderr)
                self.assertIn("rjaq::unrelated", p.stderr)
                self.assertNotIn("scripts/test.sh --no-build", p.stderr)
                self.assertNotIn("git rev-parse", p.stderr)


if __name__ == "__main__":
    unittest.main()
