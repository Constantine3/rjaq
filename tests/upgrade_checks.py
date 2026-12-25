"""Offline fixtures for upgrade.py. No installed rjaq or network required."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from upgrade import cases, execute


class UpgradeChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="upgrade checks ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def program(self, name, body, version="0.16.0"):
        path = self.root / name
        path.write_text(f"""#!{sys.executable}
import os, sys, time
from pathlib import Path
if sys.argv[1:] == ['--version']:
    print('rjaq {version}')
    sys.exit()
assert 'PRIVATE_MARKER' not in os.environ
{body}
""")
        path.chmod(0o755)
        return path

    def check(self, before, after, case, status, *, allow=False):
        out = self.root / f"report {len(list(self.root.iterdir()))}"
        cmd = [sys.executable, Path(__file__).with_name("upgrade.py"), "--before", before,
               "--after", after, "--case", case, "--output", out]
        if allow:
            cmd.append("--allow-known")
        p = subprocess.run(cmd, capture_output=True, timeout=15, env=dict(os.environ, PRIVATE_MARKER="secret"))
        self.assertEqual(p.returncode, status, p.stderr)
        raw = (out / "report.json").read_text()
        self.assertNotIn(str(self.root), raw)
        self.assertNotIn("secret", raw)
        report = json.loads(raw)
        for key, exe in [("before", before), ("after", after)]:
            self.assertEqual(report[key]["sha256"], hashlib.sha256(exe.read_bytes()).hexdigest())
        row, = report["cases"]
        self.assertEqual(row["id"], case)
        replay = out / (case + ".json")
        self.assertEqual(replay.exists(), status == 1)
        return row, json.loads(replay.read_text()) if replay.exists() else None

    def test_equal_wrong_outputs_and_different_builds(self):
        wrong = self.program("wrong build", "print('secret', os.getcwd())")
        right = self.program("correct build", "sys.exit(4)")
        row, replay = self.check(right, wrong, "exit-empty", 1)
        self.assertEqual(row["changed"], ["status", "stdout"])
        self.assertEqual(row["before_errors"], [])
        self.assertEqual(replay["args"], ["-ce", "empty"])
        self.assertEqual(bytes.fromhex(replay["stdin_hex"]), b"1\n")
        self.assertEqual(replay["before"]["status"], 4)
        self.assertIn(b"secret", bytes.fromhex(replay["after"]["stdout_hex"]))
        bad = self.program("both wrong", "print('wrong')")
        row, _ = self.check(bad, bad, "exit-empty", 1)
        self.assertEqual(row["changed"], [])
        self.assertEqual(row["before_errors"], ["status", "stdout"])
        self.assertEqual(row["after_errors"], row["before_errors"])
        self.assertEqual(self.check(right, right, "exit-empty", 0)[0]["outcome"], "pass")

    def test_transitions_only_match_exact_files_case_and_versions(self):
        def build(version, data):
            return self.program("tool " + version,
                                f"assert not Path('.csv').exists()\nPath('.csv').write_bytes({data!r})", version)
        old = build("0.14.0", b"1,2\n")
        new = build("0.15.0", b"[1,2]\n")
        row, replay = self.check(old, new, "dotfile", 1)
        self.assertEqual(row["changed"], ["files"])
        self.assertEqual(replay["before"]["files_hex"], {".csv": "312c320a"})
        self.assertEqual(replay["after"]["files_hex"], {".csv": "5b312c325d0a"})
        self.assertEqual(self.check(old, new, "dotfile", 0, allow=True)[0]["outcome"], "transition")
        self.check(old, new, "explicit-csv", 1, allow=True)
        self.check(new, old, "dotfile", 1, allow=True)
        self.check(old, build("0.15.1", b"[1,2]\n"), "dotfile", 1, allow=True)
        self.check(old, build("0.15.0", b"[1,2]"), "dotfile", 1, allow=True)

    def test_stage_replay_and_timeout(self):
        bad = self.program("leaks temporary file", "Path('leftover').touch()")
        row, replay = self.check(bad, bad, "stage-failure", 1)
        self.assertEqual(row["after_errors"], ["status", "stderr", "files"])
        self.assertEqual(replay["initial_hex"], {"keep.json": "390a"})
        self.assertIn("leftover", replay["after"]["files_hex"])
        slow = self.program("slow", "time.sleep(10)")
        self.assertIsNone(execute(slow, next(cases()), 0.1).status)


if __name__ == "__main__":
    unittest.main()
