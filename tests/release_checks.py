"""Exercise the release guards without a compiler, Homebrew or network."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import release


class ReleaseChecks(unittest.TestCase):
    def test_repository_versions(self):
        formula = (ROOT / release.FORMULA).read_text()
        fields = release.formula_fields(formula)
        tag = "v" + fields["version"]
        release.check_formula(formula, tag, fields["sha256"])
        self.assertRegex(fields["sha256"], r"^[a-f0-9]{64}$")
        self.assertIn(f'println!("rjaq {tag[1:]}")', (ROOT / "src/main.rt").read_text())

    def test_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            binary = stage / release.ASSET
            binary.write_text("#!/bin/sh\necho rjaq 1.2.3\n")
            binary.chmod(0o755)
            tag = "v1.2.3"
            digest = release.sha(binary)
            manifest = stage / "SHA256SUMS"
            manifest.write_text(f"{digest}  {release.ASSET}\n")
            template = (ROOT / release.FORMULA).read_text()
            original = release.FORMULA
            self.addCleanup(setattr, release, "FORMULA", original)
            release.FORMULA = stage / "formula.rb"
            for key, old in release.formula_fields(template).items():
                new = release.metadata(tag, digest)[key]
                template = template.replace(f'  {key} "{old}"', f'  {key} "{new}"')
            release.FORMULA.write_text(template)
            self.assertEqual(release.check_assets(stage, tag), digest)
            for key, original_value in release.metadata(tag, digest).items():
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, f"formula {key} mismatch"):
                    release.check_formula(template.replace(f'  {key} "{original_value}"', f'  {key} "wrong"'),
                                          tag, digest)
            with self.assertRaisesRegex(ValueError, "binary version"):
                release.executable(binary, "v1.2.4", digest)
            manifest.write_text(f"{digest}  other-name\n")
            with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
                release.check_assets(stage, tag)
            binary.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "sha256 mismatch"):
                release.check_assets(stage, tag)

    def test_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "performance").mkdir()
            digest, compiler = "a" * 64, "b" * 64
            build = (f"rjaq revision abc\nRattle revision def\nrjaq 1.2.3\n{digest}  ./bazel-bin/rjaq\n"
                     f"{compiler}  .rattle/rattle/build/rattle\n")
            (root / "build.txt").write_text(build + "CLI tests passed\n")
            bench = root / "performance/build.txt"
            bench.write_text(build + "rjaq 0.10.0\n")
            upstream = root / "upstream.jsonl"
            upstream.write_text(json.dumps(dict(binary_sha256=digest, passed=True)) + "\n")
            for name in ("native.txt", "differential.txt", "performance/stream.txt", "performance/response.txt"):
                (root / name).write_text("passed\n")
            metrics = dict(samples=[[10, 2]], throughput_MiB_s=[100], group_stats=dict(spill_bytes=5, merge_passes=1))
            (root / "performance/groups.jsonl").write_text(
                "".join(json.dumps(dict(metrics, groups=n)) + "\n" for n in (200000, 1000000)))
            pair = [json.dumps(dict(metrics, case="regroup", program=program, version=version)) + "\n"
                    for program, version in [("rjaq", "rjaq 1.2.3"), ("before", "rjaq 0.10.0")]]
            for name in ("budgets", "summaries", "traces"):
                (root / f"performance/{name}.jsonl").write_text("".join(pair))
            (root / "private.log").write_text("local log")
            archive = root / release.ARCHIVE

            def verify(revision="abc", fresh=False):
                return release.verification(root, revision, "def", compiler, "v1.2.3", archive, fresh=fresh)

            self.assertEqual(verify(fresh=True), digest)
            with zipfile.ZipFile(archive) as bundle:
                self.assertEqual(set(bundle.namelist()), {*release.REPORTS, "verified.sha256"})
                self.assertIsNone(bundle.testzip())
            checksum = release.sha(archive)
            self.assertEqual(verify(), digest)
            self.assertEqual(release.sha(archive), checksum)
            with self.assertRaisesRegex(ValueError, "revision"):
                verify("other")
            bench.write_text(build.replace(digest, "c" * 64))
            with self.assertRaisesRegex(ValueError, "different build"):
                verify(fresh=True)
            bench.write_text(build + "rjaq 0.10.0\n")
            traces = root / "performance/traces.jsonl"
            traces.write_text(pair[0])
            with self.assertRaisesRegex(ValueError, "incomplete"):
                verify()
            with self.assertRaisesRegex(ValueError, "missing comparison"):
                verify(fresh=True)
            traces.write_text("".join(pair).replace("merge_passes", "other"))
            with self.assertRaisesRegex(ValueError, "incomplete measurements"):
                verify(fresh=True)
            traces.write_text("".join(pair))
            upstream.write_text(json.dumps(dict(binary_sha256=digest, passed=False)) + "\n")
            with self.assertRaisesRegex(ValueError, "upstream"):
                verify(fresh=True)

    def test_failed_rerun(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "verified.sha256"
            archive = root / release.ARCHIVE
            for failed_step in ("verify", "bench"):
                marker.write_text("previous success")
                archive.write_bytes(b"previous archive")
                failure = subprocess.CalledProcessError(1, failed_step)
                results = [failure] if failed_step == "verify" else [None, failure]
                with patch("subprocess.run", side_effect=results) as run:
                    with self.assertRaises(subprocess.CalledProcessError):
                        release.verify(root, "abc", "v1.2.3")
                self.assertEqual(run.call_args.args[0][-1], failed_step)
                self.assertEqual(marker.read_bytes(), b"")
                self.assertFalse(archive.exists())


if __name__ == "__main__":
    unittest.main()
