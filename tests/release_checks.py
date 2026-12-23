"""Exercise the release guards without a compiler, Homebrew or network."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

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
            build, upstream = root / "build.txt", root / "upstream.jsonl"
            digest = "a" * 64
            build.write_text(f"rjaq revision abc\nRattle revision def\nrjaq 1.2.3\n{digest}  ./bazel-bin/rjaq\n")
            upstream.write_text(json.dumps(dict(binary_sha256=digest, passed=True)) + "\n")
            marker = root / "verified.sha256"
            marker.write_text(f"{release.sha(build)}\n{release.sha(upstream)}\n")
            self.assertEqual(release.verification(root, "abc", "def", "v1.2.3"), digest)
            with self.assertRaisesRegex(ValueError, "revision"):
                release.verification(root, "other", "def", "v1.2.3")
            upstream.write_text("")
            with self.assertRaisesRegex(ValueError, "incomplete"):
                release.verification(root, "abc", "def", "v1.2.3")


if __name__ == "__main__":
    unittest.main()
