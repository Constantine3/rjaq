"""Exercise the same offline command CI uses, with no checkout history or build tools."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
REPORT = "docs/ai-benchmarks.md"


class Lengths(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        (self.root / "scripts").mkdir()
        for script in ("doc_lengths.py", "doc_pairs.py"):
            shutil.copy(ROOT / "scripts" / script, self.root / "scripts")
        self.register = self.root / "scripts/doc-pages.json"
        policy = json.loads((ROOT / "scripts/doc-pages.json").read_text(encoding="utf-8"))
        self.rules = dict(required=list(policy["line_limits"]), bilingual=policy["bilingual"],
                          line_limits=policy["line_limits"])
        self.save()
        self.pages = self.rules["required"] + ["README.zh-CN.md", "docs/guide.zh-CN.md"]
        for name in self.pages:
            self.write(name, 3)

    def write(self, name, count):
        page = self.root / name
        page.parent.mkdir(exist_ok=True)
        page.write_text("x\n" * count)

    def save(self):
        self.register.write_text(json.dumps(self.rules))

    def report(self, status=0, actions=False):
        env = dict(os.environ, GITHUB_ACTIONS="true" if actions else "false")
        run = subprocess.run([sys.executable, "scripts/doc_lengths.py"], cwd=self.root, env=env,
                             capture_output=True, text=True, timeout=10)
        self.assertEqual(run.returncode, status, run)
        self.assertNotIn("Traceback", run.stderr)
        return run

    def test_only_readme_and_guide_have_two_languages(self):
        run = self.report()
        for page in self.pages:
            self.assertIn(page, run.stdout)
        self.assertEqual(run.stdout.count("zh-CN "), 2)
        self.write("docs/roadmap.zh-CN.md", 1)
        self.assertIn("unregistered", self.report(1).stderr)

    def test_thresholds_in_each_registered_language(self):
        for page in self.pages:
            limit = self.rules["line_limits"][page.replace(".zh-CN.md", ".md")]
            threshold = (9 * limit + 9) // 10
            with self.subTest(page=page):
                self.write(page, threshold - 1)
                self.assertEqual(self.report().stderr, "")
                for size in (threshold, limit):
                    self.write(page, size)
                    self.assertIn("warning: " + page, self.report().stderr)
                self.write(page, limit + 1)
                self.assertIn("::error file=" + page + "::", self.report(1, actions=True).stderr)
                self.write(page, 3)

    def test_physical_lines_and_nonspace_characters(self):
        name = "docs/guide.zh-CN.md"
        (self.root / name).write_bytes("a\r\n \t\r\n雪\u2028b\rc\n\n".encode())
        row, = (r for r in self.report().stdout.splitlines() if name in r)
        self.assertEqual(row.split()[:3], ["zh-CN", "2", "4"])

    def test_cannot_drop_a_translation_or_limit(self):
        for page in self.pages:
            (self.root / page).unlink()
            self.assertIn("missing", self.report(1).stderr)
            self.write(page, 1)
        self.rules["bilingual"].pop()
        self.save()
        self.assertIn("Invalid documentation entries", self.report(1).stderr)
        self.rules["line_limits"].pop(REPORT)
        self.save()
        self.assertIn("expected line_limits", self.report(1).stderr)

    def test_policy_rejects_duplicate_and_invalid_limits(self):
        for value in (-1, 0, 1.2, True, "12", []):
            self.rules["line_limits"][REPORT] = value
            self.save()
            self.assertIn("positive integer", self.report(1).stderr)
        self.register.write_text('{"required": [], "required": []}')
        self.assertIn("duplicate key", self.report(1).stderr)


if __name__ == "__main__":
    unittest.main()
