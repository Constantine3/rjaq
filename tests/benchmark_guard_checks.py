"""Offline checks of the review boundary using synthetic, pre-validated summaries."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from benchmark_guard import assess
from stable_evidence import CLI, WORKLOADS, group_info


class Guard(unittest.TestCase):
    def setUp(self):
        self.old = dict(platform="Linux x86-64", cpu="AMD EPYC", cores=8, cpus=list(range(8)), groups=[])
        for name in WORKLOADS:
            group = group_info(name, name, "stdin-file", 8)
            group["rows"] = [dict(tool=tool, status="verified", ms=10, mib=2) for tool in CLI]
            self.old["groups"].append(group)
        self.new = deepcopy(self.old)
        self.row = self.new["groups"][0]["rows"][0]
        self.latency = dict(samples={name: dict(first=[0.4] * 100, full=[10] * 100) for name in CLI})
        self.updated = deepcopy(self.latency)

    def report(self):
        result = assess(self.old, self.new, self.latency, self.updated)
        json.dumps(result, allow_nan=False)
        return result

    def test_small_changes_and_gains_are_reported(self):
        self.row.update(ms=11.999, mib=1.5)
        self.new["groups"].reverse()
        self.new["groups"][-1]["rows"].reverse()
        report = self.report()
        self.assertEqual(report["review"], [])
        self.assertEqual(len(report["changes"]), len(WORKLOADS) * 2 + 4)
        changes = {entry["metric"]: entry for entry in report["changes"] if entry["group"] == "swe-messages"}
        self.assertAlmostEqual(changes["ms"]["percent"], 19.99)
        self.assertEqual(changes["mib"]["percent"], -25)

    def test_inclusive_relative_and_absolute_limits(self):
        self.row.update(ms=12, mib=2.499)
        self.updated["samples"]["rjaq"]["first"] = [0.499] * 100
        self.assertEqual(len(self.report()["review"]), 1)
        self.row.update(ms=10, mib=2.5)
        self.updated["samples"]["rjaq"]["first"] = [0.5] * 100
        flagged = {entry["metric"] for entry in self.report()["changes"] if entry["review"]}
        self.assertEqual(flagged, {"mib", "first_p50_ms", "first_p95_ms"})

    def test_even_median_on_absolute_boundary(self):
        self.latency["samples"]["rjaq"]["first"] = [0.2] * 50 + [0.4] * 50
        review, = self.report()["review"]
        self.assertIn("first_p50_ms", review)

    def test_latency_tail_is_separate_from_the_median(self):
        self.updated["samples"]["rjaq"]["full"][:5] = [15] * 5
        self.assertEqual(self.report()["review"], [])
        self.updated["samples"]["rjaq"]["full"][5] = 12
        review, = self.report()["review"]
        self.assertIn("full_p95_ms", review)
        self.assertIn("20.00%", review)

    def test_known_mismatch_new_failure_and_recovery(self):
        self.old["groups"][0]["rows"][1]["status"] = "mismatch"
        peer = self.new["groups"][0]["rows"][1]
        peer["status"] = "mismatch"
        self.assertEqual(self.report()["review"], [])
        peer["detail"] = ["Different error"]
        self.assertIn("reason changed", self.report()["review"][0])
        peer["status"] = "verified"
        self.assertEqual(self.report()["review"], [])
        self.assertEqual(self.report()["outcomes"][0]["after"], "verified")
        for status in ("failed", "mismatch", "excluded"):
            self.new["groups"][1]["rows"][1]["status"] = status
            review, = self.report()["review"]
            self.assertIn(status, review)

    def test_different_settings_cannot_be_ranked(self):
        del self.new["groups"][0]["transport"]
        self.new["groups"][1]["query"] = "rjaq .other"
        self.new["groups"].pop()
        result = self.report()
        self.assertEqual(len(result["review"]), 3)
        self.assertFalse({"swe-messages", "swe-outcomes", "wide"} & {c["group"] for c in result["changes"]})
        self.new["cpus"] = list(range(1, 9))
        self.assertFalse(self.report()["changes"])
        self.assertTrue(assess(None, self.new, None, self.updated)["review"])

    def test_incomplete_and_invalid_evidence(self):
        self.new["groups"][0]["rows"].pop()
        self.new["groups"][1]["rows"].pop(0)
        self.row["ms"] = float("nan")
        self.updated["samples"]["rjaq"]["first"].pop()
        reasons = " ".join(self.report()["review"])
        for note in ("outcome changed", "Missing verified", "Invalid rjaq", "Invalid latency"):
            self.assertIn(note, reasons)
        self.updated = None
        self.assertIn("Missing or changed latency cohort", self.report()["review"])


if __name__ == "__main__":
    unittest.main()
