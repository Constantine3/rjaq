"""Offline checks for the source-built peer record, using only tiny synthetic files."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


HELPER = Path(__file__).resolve().parents[1] / "scripts/peer_build.py"


class PeerBuild(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.spec = {
            "revision": "a" * 40, "target": "x86_64-linux", "toolchain": "builder-1.2",
            "arguments": ["build", "--locked", "--target", "x86_64-linux"],
            "path_mapping": "source-to-dot",
            "sources": ["src/main", "manifest"], "lockfile": "deps.lock",
            "executable": "bin/peer", "runtime": ["lib/table"],
        }
        for name in ["src/main", "manifest", "deps.lock", "bin/peer", "lib/table", "archive"]:
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"ABC" if name == "bin/peer" else name.encode())
            path.chmod(0o755 if name == "bin/peer" else 0o644)
        self.spec_path = self.root / "inputs.json"
        self.reference = self.root / "record.json"
        self.write_spec(self.spec)
        self.reference.write_bytes(self.run_helper("record", "inputs.json", "--unused-archive", "archive"))

    def write_spec(self, data):
        self.spec_path.write_text(json.dumps(data))

    def run_helper(self, *args, status=0):
        proc = subprocess.run([sys.executable, HELPER, *args], cwd=self.root, input=b"",
                              capture_output=True, timeout=5, env={"PEER_TEST": "private"})
        self.assertEqual(proc.returncode, status, proc.stderr)
        for value in (b"PEER_TEST", b"private", str(self.root).encode()):
            self.assertNotIn(value, proc.stdout + proc.stderr)
        if status == 2:
            self.assertEqual(proc.stdout, b"")
            self.assertIn(b"invalid", proc.stderr)
        else:
            self.assertEqual(proc.stderr, b"")
        return proc.stdout

    def verify(self, status):
        result = self.run_helper("verify", "inputs.json", "record.json", status=status)
        self.assertEqual(result, (b"exact\n", b"rebuild\n", b"")[status])

    def test_exact_match_and_rebuild(self):
        recorded = json.loads(self.reference.read_bytes())
        self.assertEqual(recorded["unused_archive_sha256"], hashlib.sha256(b"archive").hexdigest())
        self.assertEqual(recorded["executable"], {
            "path": "bin/peer", "mode": "0755", "sha256": hashlib.sha256(b"ABC").hexdigest(),
        })
        self.assertEqual([f["path"] for f in recorded["sources"]], ["manifest", "src/main"])
        self.spec["sources"].reverse()
        self.write_spec(self.spec)
        self.assertEqual(self.run_helper("record", "inputs.json", "--unused-archive", "archive"),
                         self.reference.read_bytes())
        (self.root / "archive").unlink()
        self.verify(0)
        (self.root / "bin/peer").write_bytes(b"ABD")
        self.verify(1)
        self.assertEqual(json.loads(self.reference.read_bytes()), recorded)

    def test_no_archive_or_runtime_files(self):
        self.write_spec({**self.spec, "runtime": []})
        self.reference.write_bytes(self.run_helper("record", "inputs.json"))
        self.assertIsNone(json.loads(self.reference.read_bytes())["unused_archive_sha256"])
        self.verify(0)

    def test_changed_inputs_and_modes(self):
        for name in ["src/main", "deps.lock", "lib/table"]:
            with self.subTest(name=name):
                path = self.root / name
                saved = path.read_bytes()
                path.write_bytes(b"changed")
                self.verify(2)
                path.write_bytes(saved)
                path.chmod(0o600)
                self.verify(2)
                path.chmod(0o644)
        (self.root / "bin/peer").chmod(0o700)
        self.verify(2)
        (self.root / "bin/peer").chmod(0o644)
        self.run_helper("record", "inputs.json", status=2)

    def test_renamed_runtime_with_identical_bytes(self):
        (self.root / "lib/table").rename(self.root / "lib/other")
        self.write_spec({**self.spec, "runtime": ["lib/other"]})
        self.verify(2)

    def test_release_archive_cannot_replace_the_program(self):
        self.run_helper("record", "inputs.json", "--unused-archive", "bin/peer", status=2)
        (self.root / "bin/peer").write_bytes((self.root / "archive").read_bytes())
        self.verify(2)
        self.run_helper("record", "inputs.json", "--unused-archive", "archive", status=2)
        (self.root / "bin/peer").unlink()
        self.verify(2)
        self.run_helper("record", "inputs.json", "--unused-archive", "archive", status=2)

    def test_unused_archive_must_be_separate_from_build_inputs(self):
        for name in ("src/main", "deps.lock", "lib/table"):
            with self.subTest(name=name):
                self.run_helper("record", "inputs.json", "--unused-archive", name, status=2)
                alias = self.root / "alias"
                os.link(self.root / name, alias)
                self.run_helper("record", "inputs.json", "--unused-archive", "alias", status=2)
                alias.unlink()
                alias.write_bytes((self.root / name).read_bytes())
                evidence = self.run_helper("record", "inputs.json", "--unused-archive", "alias")
                self.reference.write_bytes(evidence)
                self.verify(0)
                alias.unlink()

    def test_empty_executable_digest_cannot_describe_a_rebuild(self):
        record = json.loads(self.reference.read_bytes())
        record["executable"]["sha256"] = hashlib.sha256(b"").hexdigest()
        self.reference.write_text(json.dumps(record))
        self.verify(2)

    def test_null_revision_is_not_a_source_commit(self):
        for size in (40, 64):
            self.write_spec({**self.spec, "revision": "0" * size})
            self.run_helper("record", "inputs.json", status=2)
            self.write_spec({**self.spec, "revision": "0" * (size - 1) + "1"})
            self.run_helper("record", "inputs.json")

    def test_missing_or_contradictory_metadata(self):
        for field in self.spec:
            with self.subTest(field=field):
                self.write_spec({k: v for k, v in self.spec.items() if k != field})
                self.verify(2)
        for changes in [{"target": "other"}, {"revision": "b" * 40}, {"runtime": []},
                        {"toolchain": "other"}, {"path_mapping": "none"},
                        {"arguments": list(reversed(self.spec["arguments"]))}]:
            with self.subTest(changes=changes):
                self.write_spec({**self.spec, **changes})
                self.verify(2)

    def test_malformed_records_and_private_fields(self):
        record = self.reference.read_text()
        for bad in ["{}", record.replace('"0755"', "755"), '{"format":"extra",' + record[1:],
                    record.replace(hashlib.sha256(b"ABC").hexdigest(), "not-a-digest")]:
            self.reference.write_text(bad)
            self.verify(2)
        for changes in [{"environment": {"PEER_TEST": "private"}}, {"arguments": ["--token", "private"]},
                        {"arguments": ["/private/bin"]}, {"arguments": ["--target=x86_64-linux"]},
                        {"sources": ["../private"]}, {"lockfile": "src/main"}, {"runtime": ["lib//table"]}]:
            with self.subTest(changes=changes):
                self.write_spec({**self.spec, **changes})
                self.run_helper("record", "inputs.json", status=2)

    def test_rejects_symlinks_and_non_files(self):
        (self.root / "alias").symlink_to("src")
        (self.root / "link").symlink_to("manifest")
        for name in ("alias/main", "link", "src"):
            self.write_spec({**self.spec, "sources": [name]})
            self.run_helper("record", "inputs.json", status=2)


if __name__ == "__main__":
    unittest.main()
