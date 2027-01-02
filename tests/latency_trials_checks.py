"""Offline tests for the release latency sampler and selection of immutable observations."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import benchmark_latency as latency
import latency_trials as trials
import stable_report
from stable_evidence import CLI, sha


class Probe(unittest.TestCase):
    def run_child(self, source, *, pause=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            event = root / "events.jsonl"
            event.write_bytes(b"{}\n")
            with event.open("rb") as data:
                return trials.trial([sys.executable, "-BIS", "-c", source], data, b"0\n", root,
                                    b"{}\n" if pause else None)

    def test_first_line_and_completion(self):
        row = self.run_child("import os; os.write(1, b'0'); os.write(1, b'\\n')")
        self.assertGreater(row["first_ms"], 0)
        self.assertLessEqual(row["first_ms"], row["elapsed_ms"])
        self.assertEqual((row["stdout_bytes"], row["stdout_sha256"]), (2, sha(b"0\n")))
        self.assertNotIn("within_pause", row)
        after = self.run_child("import sys; sys.stdin.read(); print(0)", pause=True)
        self.assertFalse(after["before_close"])
        self.assertFalse(after["within_pause"])

    def test_bad_output_or_late_failure_rejects_the_trial(self):
        for command in ("pass", "print('0', end='')", "print(1)", "print(0); print(1)",
                        "import sys; print(0); print('oops', file=sys.stderr)", "import sys; print(0); sys.exit(1)"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.run_child(command)
        with patch.object(trials, "TIMEOUT_NS", 50_000_000):
            with self.assertRaises((ValueError, subprocess.TimeoutExpired)):
                self.run_child("import time; time.sleep(60)")


class Observation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "scripts").mkdir()
        source = ROOT / "docs" / latency.LEGACY
        self.header = json.loads((source / "manifest.json").read_bytes())
        self.rows = [json.loads(line) for line in (source / "samples.jsonl").read_bytes().splitlines()]
        self.historical = self.header, self.rows
        self.header = dict(self.header, tools={k: self.header["tools"][k] for k in CLI})
        indexed = {(r["mode"], r["round"], r["tool"]): r for r in self.rows}
        self.rows = [indexed[k] for k in latency.schedule()]
        self.directory = latency.directory_for(self.header)
        self.comparison = dict(channel="stable", highlight="projection", date=self.header["date"],
                               cpu=self.header["cpu"], cpus=self.header["affinity"], cli=deepcopy(self.header["tools"]))

    def test_release_schedule_matches_the_runbook(self):
        trials = [name for mode, i, name in latency.schedule() if mode == "regular" and i]
        self.assertEqual(set(trials), {"rjaq", "jq", "jaq", "gojq", "qj", "sjq"})
        self.assertTrue(all(trials.count(name) == latency.RUNS for name in CLI))
        self.assertIn(f"Keep the {len(trials)} trials", (ROOT / "docs/releasing.md").read_text())

    def test_exact_directory_and_programs_for_every_new_run(self):
        data = latency.validate(self.header, self.rows, self.comparison, self.directory)
        for suffix in ("", ".zh-CN"):
            text = "\n".join(stable_report.overview(data, suffix))
            for name in ("manifest.json", "samples.jsonl", "survey.json", "assessment.json"):
                self.assertIn(f"]({self.directory}/{name})", text)
            self.assertNotIn("jaq build", text)
            self.assertNotIn("jaq 构建", text)
        with self.assertRaisesRegex(ValueError, "stable projection"):
            candidate = dict(self.comparison, channel="candidate")
            latency.validate(self.header, self.rows, candidate, self.directory)
        with self.assertRaisesRegex(ValueError, "directory"):
            latency.validate(self.header, self.rows, self.comparison, self.directory[:-12] + "0" * 12)
        self.comparison["cli"]["jaq"]["sha256"] = "a" * 64
        with self.assertRaisesRegex(ValueError, "differs from stable jaq"):
            latency.validate(self.header, self.rows, self.comparison, self.directory)
        with self.assertRaisesRegex(ValueError, "Unexpected latency tools"):
            latency.validate(*self.historical, self.comparison, self.directory)
        historical = latency.validate(*self.historical, self.comparison, latency.LEGACY)
        self.assertEqual(set(historical["samples"]), set(CLI))
        self.assertIn("jaq build", "\n".join(stable_report.overview(historical, "")))

    def test_switch_without_reimport_and_reject_bad_pointers(self):
        pointer = self.root / latency.ACTIVE
        with self.assertRaises(ValueError):
            latency.active_directory(self.root)
        for choice in (latency.LEGACY, self.directory):
            pointer.write_bytes((choice + "\n").encode())
            self.assertEqual(latency.active_directory(self.root), choice)
        for invalid in (self.directory, self.directory + "\r\n", self.directory + "\nnext\n",
                        "../" + self.directory + "\n", self.directory[:-1] + "Z\n",
                        "benchmarks/latency-2026-12-30\n", "benchmarks/latency-2026-02-31-123456789abc\n"):
            pointer.write_bytes(invalid.encode())
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                latency.active_directory(self.root)
        target = pointer.rename(pointer.with_suffix(".bak"))
        target.write_text(self.directory + "\n")
        pointer.symlink_to(target)
        with self.assertRaises(ValueError):
            latency.active_directory(self.root)

    def test_reject_reordered_rounds_and_bad_pause_records(self):
        for rows in ([self.rows[1], self.rows[0], *self.rows[2:]],
                     [*self.rows, self.rows[-1]],
                     [*self.rows[:-1], dict(self.rows[-1], within_pause=None)]):
            with self.assertRaises(ValueError):
                latency.validate(self.header, rows, self.comparison, self.directory)

    def test_collect_replays_every_command_and_restores_affinity(self):
        # No peer binaries are fetched or run. The archived rows stand in for child output.
        output = self.root / "new"
        tools = self.header["tools"]
        paths = {name: {"program": Path(sys.executable)} for name in CLI}
        cpus = self.comparison["cpus"]
        header = dict(self.comparison, rjaq=tools["rjaq"], seed=self.header["seed"], cores=len(cpus))
        records = iter(self.rows)

        def replay(command, source, expected, work, pause_line=None):
            row = next(records).copy()
            self.assertEqual(command, [row.pop("tool"), *self.header["args"]])
            self.assertEqual(pause_line is not None, row.pop("mode") == "pause")
            row.pop("round")
            self.assertEqual(sha(expected), row["stdout_sha256"])
            return row

        with (patch.object(trials, "check_host"), patch.object(trials, "check_programs") as verify,
              patch.object(trials, "check_version"),
              patch.object(trials, "prefix", side_effect=lambda tool, *_: [tool]),
              patch.object(trials.os, "sched_getaffinity", side_effect=[{1}, set(cpus)]),
              patch.object(trials.os, "sched_setaffinity") as pin,
              patch.object(trials, "trial", side_effect=replay)):
            receipt = trials.collect(header, tools, paths, output, self.header["base"])
        self.assertEqual(pin.call_args_list, [call(0, cpus), call(0, {1})])
        self.assertEqual(verify.call_count, 2)
        self.assertEqual(receipt, json.loads((output / "manifest.json").read_bytes()))
        rows = [json.loads(line) for line in (output / "samples.jsonl").read_bytes().splitlines()]
        self.assertEqual(rows, self.rows)
        result = latency.validate(receipt, rows, self.comparison, latency.directory_for(receipt))
        self.assertEqual(sum(len(row["first"]) for row in result["samples"].values()), 100 * len(CLI))
        with self.assertRaisesRegex(ValueError, "already exists"):
            trials.collect(header, tools, paths, output, self.header["base"])
        header["channel"] = "candidate"
        with (patch.object(trials, "check_host"), patch.object(trials, "check_programs"),
              patch.object(trials.os, "sched_getaffinity", return_value={1}),
              patch.object(trials.os, "sched_setaffinity") as pin,
              patch.object(trials, "measure", side_effect=ValueError("unverified"))):
            with self.assertRaisesRegex(ValueError, "unverified"):
                trials.collect(header, tools, paths, self.root / "partial", self.header["base"])
        self.assertFalse((self.root / "partial").exists())
        self.assertEqual(pin.call_args_list, [call(0, cpus), call(0, {1})])


if __name__ == "__main__":
    unittest.main()
