"""Offline rollover tests for publication, archival and the staged sampler."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import benchmark_history as history
import benchmark_snapshot as snapshot
import stable_report
import stable_trials as trials
from stable_evidence import CLI, PRE_BETA, peer_digest, sha


class Snapshot(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory)
        Path("docs/benchmarks").mkdir(parents=True)
        Path("scripts").mkdir()
        self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError("external command")))

    def test_staged_inventory_is_used_for_checks_and_replay(self):
        header = dict(rjaq=dict(version="1.0.0"), seed=1)
        paths = dict(rjaq=dict(program="binary"), duckdb={})
        mocked = {key: self.enterContext(patch.object(trials, key)) for key in
                  ("check_inventory", "check_programs", "inputs", "check_version",
                   "schedule", "prefix", "read_comparison")}
        mocked["schedule"].return_value = []
        root = Path("inputs")
        self.assertEqual(trials.execute(header, {}, paths, Path("."), [], Path("."), root=root), [])
        mocked["check_inventory"].assert_called_once_with(root, header, {})
        mocked["read_comparison"].assert_called_once_with(root, header, {}, [])

    def test_previous_comparison_uses_only_unchanged_retained_rows(self):
        folder = Path(__file__).resolve().parents[1] / "docs" / PRE_BETA
        original = {Path(name).name: (folder / Path(name).name).read_bytes() for name in snapshot.INPUTS}
        peers = json.loads(original["stable-tools.json"])
        lock = peer_digest(peers) + "\n"
        (Path("docs") / snapshot.RUN_LOCK).write_text(sha(original["stable.json"]) + "\n")
        snapshot.LOCK.write_text(lock)
        for name in ("Formula/rjaq.rb", "src/main.rt"):
            snapshot.write(Path(name), b"fixture")
        with patch("stable_evidence.check_inventory") as inventory:
            data = snapshot.prior_comparison(Path("."), original)
        inventory.assert_called_once()
        self.assertEqual(set(data["cli"]), set(CLI))
        self.assertEqual({r["tool"] for g in data["groups"] for r in g["rows"]}, {*CLI, "duckdb"})
        self.assertEqual(snapshot.LOCK.read_text(), lock)
        for key in ("stable-tools.json", "stable.jsonl"):
            with self.assertRaisesRegex(ValueError, "changed historical comparison"):
                snapshot.prior_comparison(Path("."), {**original, key: original[key] + b" "})

    def test_archives_are_append_only(self):
        prior = "docs/benchmarks/old.json"
        blob = b"{}\n"
        Path(prior).write_bytes(blob)
        history.INVENTORY.write_text(f"path\tbytes\tsha256\n{prior}\t{len(blob)}\t{sha(blob)}\n")
        folder = "benchmarks/latency-2026-01-01-abcdef012345"
        routes = json.dumps({snapshot.REPORT: [prior, "#history"]})
        snapshot.MAP.write_text('{"unlinked": [\n    "' + prior + '"\n], "incoming": ' + routes + '}')
        files = {"previous/stable-tools.json": blob, "samples.jsonl": b"1\n", "manifest.json": b"2\n",
                 "survey.json": b"3\n", "assessment.json": b"4\n"}
        additions, paths = snapshot.archive(folder, files)
        self.assertEqual(paths["previous/stable-tools.json"], prior)
        snapshot.register(folder, additions)
        self.assertEqual(snapshot.benchmark_latency.active_directory(), folder)
        self.assertEqual(set(history.load_inventory()), set(additions) | {prior})
        index = json.loads(snapshot.MAP.read_text())
        self.assertEqual(set(index["unlinked"]), set(additions) | {prior})
        self.assertEqual(index["incoming"][snapshot.REPORT], [paths[name] for name in
                         ("manifest.json", "samples.jsonl", "survey.json", "assessment.json")] + ["#history"])
        self.assertEqual(Path(prior).read_bytes(), blob)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            snapshot.archive(folder, {"manifest.json": files["manifest.json"]})
        with self.assertRaisesRegex(ValueError, "replace"):
            snapshot.archive(folder, {"manifest.json": b"changed\n"})

    def test_no_publication_of_candidate_or_unreviewed_samples(self):
        Path("stable.json").write_text('{"channel":"candidate"}')
        with self.assertRaisesRegex(ValueError, "Candidate"):
            snapshot.verify(Path("."), None, None)
        with patch.object(snapshot, "previous", return_value=({}, {}, {})), \
                patch.object(snapshot, "verify", return_value=("folder", {"review": ["slowdown"]})), \
                self.assertRaisesRegex(ValueError, "Manual review"):
            snapshot.install(Path("."), "main", "approval")
        with patch.object(snapshot, "previous", return_value=({}, {}, {})), \
                patch.object(snapshot, "verify", return_value=("folder", {"review": []})), \
                patch.object(snapshot, "sample_digest", return_value="changed"), \
                self.assertRaisesRegex(ValueError, "observations changed"):
            snapshot.install(Path("."), "main", "approval")

    def test_protect_generated_files_before_retiring(self):
        manifest = Path("docs") / snapshot.MANIFEST
        manifest.write_text('{"rjaq":{"version":"1.0.0"}}')
        for name in (snapshot.RAW, snapshot.RUN_LOCK):
            (Path("docs") / name).write_bytes(b"trials")
        chart = Path("docs/benchmark-latency.zh-CN.svg")
        chart.write_bytes(b"edited")
        figure = Path("docs/retired-chart.svg")
        figure.write_bytes(b"original")
        with patch.object(stable_report, "comparison_files", return_value=[(chart, None), (figure, None)]), \
                patch.object(stable_report, "comparison") as render, \
                patch.object(subprocess, "check_output", side_effect=lambda cmd:
                             b"original" if cmd[-1].endswith(".svg") else Path(cmd[-1][5:]).read_bytes()):
            snapshot.retire("v1.0.0")
            with self.assertRaisesRegex(ValueError, "Review local changes"):
                snapshot.retire("v2.0.0")
            chart.write_bytes(b"original")
            figure.write_bytes(b"local edit")
            with self.assertRaisesRegex(ValueError, "Review local changes"):
                snapshot.retire("v2.0.0", preflight=True)
            figure.unlink()
            figure.symlink_to(chart.resolve())
            with self.assertRaisesRegex(ValueError, "Review local changes"):
                snapshot.retire("v2.0.0")
            figure.unlink()
            figure.write_bytes(b"original")
            snapshot.retire("v2.0.0", preflight=True)
            self.assertTrue(manifest.exists())
            render.assert_not_called()
            snapshot.retire("v2.0.0")
            render.assert_called_once_with(None, write=True)
            self.assertEqual(figure.read_bytes(), b"original")
            self.assertFalse(manifest.exists())


if __name__ == "__main__":
    unittest.main()
