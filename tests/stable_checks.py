"""Check the release controls offline, including the actual --stable dispatch."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class StableChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="stable check ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tools = self.root / "tools"
        self.tools.mkdir()
        for name in ("bash", "cat", "chmod", "cmp", "cp", "diff", "dirname", "mktemp", "rm", "sha256sum", "sort"):
            (self.tools / name).symlink_to(shutil.which(name))
        shutil.copytree(Path(__file__).resolve().parents[1] / "scripts", self.root / "scripts")
        (self.root / "bazel-bin").mkdir()
        for name in ("rjaq", "rjaq.verdict"):
            (self.root / "bazel-bin" / name).write_bytes(b"candidate")
        self.downloads = self.root / "downloads"
        self.downloads.mkdir()
        self.calls = self.root / "calls"

        def tool(name, body):
            path = self.tools / name
            path.write_text("#!/bin/sh\nset -eu\n" + body)
            path.chmod(0o755)

        tool("curl", """while [ "$1" != -o ]; do shift; done
case "$3" in
    https://github.com/jqlang/jq/releases/download/jq-1.8.2/jq-linux-amd64) name=jq ;;
    https://github.com/01mf02/jaq/releases/download/v3.2.0/jaq-x86_64-unknown-linux-gnu) name=jaq ;;
    *) exit 17 ;;
esac
cp "$name" "$2"
""")
        tool("python3", """[ "$2" = ./bazel-bin/rjaq ]
echo "$1" >> "$CALLS"
case "$1" in
    tests/streaming.py|tests/jq_compatibility.py) [ "$3" = --jq ] && [ "$4" = "$(cat jq.path)" ] || exit 18 ;;
    tests/filters.py) [ "$3" = --jaq-release ] && [ "$4" = "$(cat jaq.path)" ] || exit 18 ;;
esac
if [ "$1" = "$FAIL" ]; then exit 19; fi
""")
        manifest = []
        for name in ("jq", "jaq"):
            body = f'#!/bin/sh\necho {name} >> "$CALLS"\necho "$0" > {name}.path\n[ "$1" = --version ]\n'
            (self.root / name).write_text(body)
            manifest.append(f"{hashlib.sha256(body.encode()).hexdigest()}  {name}\n")
        (self.root / "scripts/stable.sha256").write_text("".join(manifest))

    def compare(self, fail=""):
        env = dict(os.environ, PATH=str(self.tools), TMPDIR=str(self.downloads),
                   CALLS=str(self.calls), FAIL=fail)
        p = subprocess.run(["./scripts/test-stable.sh"], cwd=self.root, env=env,
                           text=True, capture_output=True, timeout=10)
        self.assertEqual(list(self.downloads.iterdir()), [])
        return p

    def test_stable_inventory_and_failure(self):
        p = self.compare()
        self.assertEqual(p.returncode, 0, p.stderr)
        calls = self.calls.read_text().splitlines()
        self.assertEqual(calls[:2], ["jq", "jaq"])
        self.assertIn("tests/streaming.py", calls)
        self.assertEqual(calls.count("tests/jq_compatibility.py"), 1)
        self.assertEqual(calls[-2:], ["tests/filters.py", "tests/builtin_differential.py"])
        self.calls.unlink()
        self.assertEqual(self.compare("tests/filters.py").returncode, 19)
        self.assertEqual(self.calls.read_text().splitlines(), calls[:-1])
        self.calls.unlink()
        self.assertEqual(self.compare("tests/jq_compatibility.py").returncode, 19)
        self.assertEqual(self.calls.read_text().splitlines(), calls[:calls.index("tests/jq_compatibility.py") + 1])

    def test_manifest_must_cover_each_control_once(self):
        manifest = self.root / "scripts/stable.sha256"
        jq, jaq = manifest.read_bytes().splitlines(keepends=True)
        for entries in (jq, jaq, jq + jq, jaq + jaq, jq + jaq + jq, jaq + jq + jaq):
            with self.subTest(entries=entries):
                manifest.write_bytes(entries)
                self.assertNotEqual(self.compare().returncode, 0)
                self.assertFalse(self.calls.exists())
        manifest.write_bytes(jaq + jq)
        self.assertEqual(self.compare().returncode, 0)
        self.assertEqual(self.calls.read_text().splitlines()[:2], ["jq", "jaq"])

    def test_wrong_candidate_or_controls(self):
        for name in ("jq", "jaq", "bazel-bin/rjaq"):
            path = self.root / name
            original = path.read_bytes()
            for bad in (None, b"wrong", original[:-1]):
                with self.subTest(name=name, bad=bad):
                    if bad is None:
                        path.unlink()
                    else:
                        path.write_bytes(bad)
                    self.assertNotEqual(self.compare().returncode, 0)
                    self.assertFalse(self.calls.exists())
                    path.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
