"""Check archived measurements on disposable copies. No compiler, network or timing run."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import benchmark_history as history


class Inventory(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.listing = self.root / history.INVENTORY
        self.listing.parent.mkdir()
        self.log = self.root / history.DIRECTORY / "v0.7.0.jsonl"
        self.report = self.log.with_name("winner-cpu-8160a54.json")
        self.log.parent.mkdir(parents=True)
        lines = (ROOT / history.INVENTORY).read_bytes().splitlines(keepends=True)
        subset = [lines[0]]
        for dest in (self.log, self.report):
            name = dest.relative_to(self.root)
            shutil.copyfile(ROOT / name, dest)
            subset.extend(row for row in lines if row.startswith(name.as_posix().encode() + b"\t"))
        self.listing.write_bytes(b"".join(subset))
        self.assertEqual(len(history.check_inventory(self.root)), 2)

    def reject(self, message):
        before = self.listing.read_bytes()
        with self.assertRaisesRegex(ValueError, message):
            history.check_inventory(self.root)
        self.assertEqual(self.listing.read_bytes(), before)

    def test_reviewed_snapshots(self):
        # Pin the independent record even if a change rewrites both a sample and its row.
        # Append future measurements after the reviewed groups.
        files = history.check_inventory(ROOT)
        rows = (ROOT / history.INVENTORY).read_bytes().splitlines(keepends=True)[1:]
        for revision, group, logs, size, digest in (
            ("a40c9444", rows[:94], 86, 3275834, "681f6ee23a78b6e2b69481ebbe1d2f636465c9763ec42db0cb77f82e897bbb6b"),
            ("a1491ef0", rows[94:103], 6, 194223, "a7d04c3a7ea3957b7433962b648794ee45f1ce06218abf677123c3fe82def2d9"),
            ("14b9b449", rows[103:107], 2, 192400, "0d326fd14183d38e77eede4904aaf517ef0d9b33b2486a22c53d0411a304f0eb"),
            ("96252996", rows[107:111], 2, 285980, "7031d4e022b70e819672c721b7d18449b348c55cf6210939a53c342045a2620d"),
            ("9e370086", rows[111:115], 2, 292959, "73f3b96eccd7af9ea378b8743d075039697084ff7e284be0f66b2782882ce453"),
            ("568e8373", rows[115:120], 2, 1230921, "b3bb691c2c4ace033031bec99de51f4304ba8d8394df36d8de96127e58646333"),
            ("latency-2026-12-31", rows[200:202], 1, 270506,
             "2a273f7af0325a604db9731756649cb9758c2550f9e9162aa2a8cd9324d49643"),
        ):
            with self.subTest(revision=revision):
                self.assertEqual(hashlib.sha256(b"".join(group)).hexdigest(), digest)
                names = [row.decode().split("\t")[0] for row in group]
                self.assertEqual(sum(name.endswith(".jsonl") for name in names), logs)
                self.assertEqual(sum(files[name].size for name in names), size)

    def test_rename_and_removal(self):
        moved = self.log.rename(self.log.with_name("renamed.jsonl"))
        self.reject("missing .*v0.7.0.jsonl.*unreviewed .*renamed.jsonl")
        moved.unlink()
        self.reject("missing .*v0.7.0.jsonl")

    def test_same_length_rewrite_and_truncation(self):
        data = self.report.read_bytes()
        changed = data.replace(b"1.002", b"1.003", 1)
        self.assertEqual(sum(a != b for a, b in zip(data, changed)), 1)
        self.report.write_bytes(changed)
        self.reject("winner-cpu-8160a54.json: SHA-256")
        self.assertEqual(self.report.read_bytes(), changed)
        self.report.write_bytes(data[:-1])
        self.reject("winner-cpu-8160a54.json: expected 3539 bytes")

    def test_review_file_for_a_registered_report(self):
        folder = self.log.parent / "run"
        folder.mkdir()
        record = folder / "report.i18n.json"
        record.write_bytes(b"[]\n")
        english = folder / "report.md"
        english.write_text("Report")
        self.reject("unreviewed .*report.i18n.json")
        registry = self.root / "scripts/doc-pages.json"
        registry.write_text(json.dumps({"required": [english.relative_to(self.root).as_posix()]}))
        self.reject("unreviewed .*report.i18n.json")
        (folder / "report.zh-CN.md").write_text("报告")
        self.assertEqual(len(history.check_inventory(self.root)), 2)
        (folder / "extra.i18n.json").write_bytes(b"[]\n")
        self.reject("unreviewed .*extra.i18n.json")

    def test_reviewed_addition(self):
        # A nested namesake is historical, even when the live comparison uses that name.
        added = self.log.parent / "more/stable.jsonl"
        added.parent.mkdir()
        data = b'{"trial": 7}\n'
        added.write_bytes(data)
        self.reject("unreviewed .*more/stable.jsonl")
        name = added.relative_to(self.root).as_posix()
        with self.listing.open("ab") as out:
            out.write(f"{name}\t{len(data)}\t{hashlib.sha256(data).hexdigest()}\n".encode())
        files = history.check_inventory(self.root)
        self.assertEqual(files[name].size, len(data))
        with self.assertRaises(TypeError):
            files[name] = files[name]

    def test_duplicate_path_and_duplicate_identity(self):
        original = self.listing.read_bytes()
        row = original.splitlines(keepends=True)[1]
        self.listing.write_bytes(original + row)
        self.reject("duplicate path .*v0.7.0.jsonl")
        shutil.copyfile(self.log, self.log.with_name("copy.jsonl"))
        self.listing.write_bytes(original + row.replace(b"v0.7.0", b"copy"))
        self.reject("duplicate identity .*copy.jsonl.*v0.7.0.jsonl")

    def test_invalid_records_and_aliases(self):
        original = self.listing.read_bytes()
        for bad in (b"//extra.jsonl", b"./entry.jsonl", b"../entry.jsonl", b"stable.json",
                    b"stable.jsonl", b"stable-tools.json", b"not-a-log.txt"):
            with self.subTest(name=bad):
                self.listing.write_bytes(original.replace(b"v0.7.0.jsonl", bad))
                self.reject("invalid historical path")
        for bad in (original[:-1], original + b"\n", original.replace(b"\n", b"\r\n"),
                    original.replace(b"89800", b"-1"), original[:-2] + b"G\n"):
            self.listing.write_bytes(bad)
            self.reject("benchmark-history.tsv")

    def test_do_not_follow_links(self):
        self.log.unlink()
        self.log.symlink_to(ROOT / self.log.relative_to(self.root))
        self.reject("v0.7.0.jsonl: unexpected symlink")
        self.log.unlink()
        (self.log.parent / "alias").symlink_to(self.root, target_is_directory=True)
        self.reject("alias: unexpected symlink")

    def test_current_comparison_keeps_its_own_checks(self):
        def run():
            return subprocess.run([sys.executable, ROOT / "scripts/benchmark_history.py"],
                                  cwd=self.root, capture_output=True, text=True)

        for name in ("docs/benchmarks/stable-tools.json", "scripts/stable-peers.sha256"):
            shutil.copyfile(ROOT / name, self.root / name)
        first = run()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.log.with_name("stable.jsonl").write_bytes(b"{}\n")
        broken = run()
        self.assertNotEqual(broken.returncode, 0)
        self.assertIn("incomplete comparison", broken.stderr)


if __name__ == "__main__":
    unittest.main()
