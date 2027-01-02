"""Offline controls for local survey inputs, adapters, process cleanup and outcome retention."""

from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import survey
from stable_evidence import ASSET, MANIFEST, PRE_BETA, sha
from stable_evidence_checks import fixture
from survey_cases import cases
from survey_tools import SAME, inventory, resolve, validate


class Inputs(unittest.TestCase):
    def test_fixed_bytes_and_order(self):
        project, sparse, mapping, empty, typed, malformed, tail, feature = cases()
        self.assertEqual(tuple(cases()), cases())
        self.assertEqual(sha(project.source), "18ea84404fbb3add0003d55ac5f3cbced99c69787a3ea62bb5c526b731d853b9")
        self.assertEqual(sha(project.expected), "f163c740b8781ff5394a76ae62a14b581ae1a282304ec42d4c5393c4bd188068")
        rows = [json.loads(row) for row in project.source.splitlines()]
        self.assertEqual([json.loads(line) for line in mapping.expected.splitlines()],
                         [[r["id"], r["model"].upper(), 7 + 3 * r["usage"]["total_tokens"]] for r in rows])
        self.assertEqual(sparse.expected, b'[35,"A10",8]\n[10,"D40",24]\n[82,"C30",11]\n[57,"B20",27]\n[89,"A10",22]\n')
        self.assertFalse(empty.source.endswith(b"\n"))
        self.assertEqual(empty.expected, b"")
        self.assertEqual(typed.expected, b'"false"\n"null"\n0\n"0"\n')
        self.assertEqual(malformed.expected, b"8\n")
        with self.assertRaises(ValueError):
            json.loads(malformed.source.splitlines()[1])
        with self.assertRaises(ValueError):
            json.loads(tail.source)
        self.assertEqual(json.loads(tail.source.replace(b",]", b"]"))["usage"]["total_tokens"], 314)
        self.assertEqual(tail.expected, b"")
        self.assertEqual(feature.expected, b"1\n-2\n")
        self.assertFalse(any(c.timed for c in cases()[3:]))


def release_pair(root):
    """Stage the current fixture and return a separate older receipt and formula."""
    current, tools, _ = fixture(root)
    current["rjaq"] = tools["rjaq"]
    (root / "docs" / MANIFEST).write_text(json.dumps(current))
    old = json.loads(json.dumps(current).replace("1.2.3", "1.2.2").replace("2025-", "2024-"))
    previous = sha(b"previous release")
    old["rjaq"]["sha256"] = previous
    old["release"]["revision"] = "d" * 40
    assets = {item["name"]: item for item in old["release"]["assets"]}
    assets[ASSET]["digest"] = "sha256:" + previous
    assets["SHA256SUMS"]["digest"] = "sha256:" + sha(f"{previous}  {ASSET}\n".encode())
    formula = (root / "Formula/rjaq.rb").read_bytes().replace(b"1.2.3", b"1.2.2")
    return old, formula.replace(current["rjaq"]["sha256"].encode(), previous.encode())


class Adapters(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.old, self.formula = release_pair(self.root)
        self.plan = inventory(self.old, self.formula, self.root)

    def test_independent_local_receipts(self):
        self.assertEqual(set(SAME), {"rjaq-before", "rjaq-after", "jq", "jaq", "gojq", "qj", "sjq"})
        self.assertEqual(self.plan["tools"]["duckdb"]["group"], "native")
        with self.assertRaisesRegex(ValueError, "formula"):
            inventory(self.old, self.formula.replace(b"1.2.2", b"1.2.4"), self.root)
        self.old["release"]["prerelease"] = True
        with self.assertRaisesRegex(ValueError, "stable"):
            inventory(self.old, self.formula, self.root)

    def test_inactive_comparison_requires_exact_release_receipt_and_formula(self):
        source = self.root / "docs" / MANIFEST
        prior = self.root / "docs" / PRE_BETA / "stable.json"
        prior.parent.mkdir()
        header = json.loads(source.read_bytes())
        formula = self.root / "Formula/rjaq.rb"
        header["formula_sha256"] = sha(formula.read_bytes())
        prior.write_text(json.dumps(header))
        source.unlink()
        with self.assertRaisesRegex(ValueError, "changed historical release"):
            inventory(self.old, self.formula, self.root)
        with patch("survey_tools.PRE_BETA_SHA", sha(prior.read_bytes())):
            self.assertEqual(inventory(self.old, self.formula, self.root), self.plan)
            formula.write_bytes(formula.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "matching release receipt"):
                inventory(self.old, self.formula, self.root)

    def test_release_order_and_identity(self):
        for value in ("0", "2024-1-01T05:00:00Z", "2024-02-30T05:00:00Z",
                      "2025-01-01T05:00:00Z", "2025-01-01T05:00:01Z"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                old = deepcopy(self.old)
                old["release"]["published_at"] = value
                inventory(old, self.formula, self.root)
        for field in ("version", "build", "sha256"):
            plan = deepcopy(self.plan)
            plan["tools"]["rjaq-before"]["identity"][field] = plan["tools"]["rjaq-after"]["identity"][field]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "distinct release " + field):
                validate(plan)

    def test_only_reviewed_tools_and_commands(self):
        plan = deepcopy(self.plan)
        native = plan["tools"]["duckdb"]
        self.assertNotIn(str(self.root), json.dumps(plan))
        self.assertIn("read_ndjson_objects('{input}')", native["queries"]["empty"]["file"]["argv"][-1])
        self.assertIn("read_ndjson_objects('/dev/stdin')", native["queries"]["empty"]["pipe"]["argv"][-1])
        plan["tools"]["new-reader"] = native
        with self.assertRaisesRegex(ValueError, "unexpected comparison tools"):
            validate(plan)
        del plan["tools"]["new-reader"]
        for bad in ({"argv": "-c ."}, {"argv": [False]}, {"argv": ["/private/input"]},
                    {"argv": ["--file", "no placeholder"]}, {"reason": "unsupported"}):
            native["queries"]["empty"]["file"] = bad
            with self.assertRaises(ValueError):
                validate(plan)
        self.plan["tools"]["jq"]["queries"]["types"]["pipe"]["argv"].append("--extra")
        with self.assertRaises(ValueError):
            validate(self.plan)

    def test_typed_contract_and_private_fields(self):
        for mutate in (lambda p: p.update(schema=True),
                       lambda p: p["cases"][0].update(exit=False),
                       lambda p: p["tools"]["jq"]["identity"].update(source="https://account@example.org/"),
                       lambda p: p["tools"]["jq"]["identity"].update(files={"/local": "0" * 64})):
            plan = deepcopy(self.plan)
            mutate(plan)
            with self.assertRaises(ValueError):
                validate(plan)

    def test_missing_and_changed_executable(self):
        path = self.root / "a tool with spaces"
        ident = self.plan["tools"]["jq"]["identity"]
        files = {"program": str(path)}
        self.assertEqual(resolve("jq", ident, files, self.root)[1], "unavailable")
        path.write_bytes(b"fixed version")
        path.chmod(0o700)
        ident["sha256"] = sha(path.read_bytes())
        self.assertEqual(resolve("jq", ident, files, self.root)[0], [str(path)])
        path.write_bytes(b"fixed version\n")
        self.assertEqual(resolve("jq", ident, files, self.root)[1], "failed")

    def test_interleaved_repeats_and_late_regression(self):
        tools = {n: self.plan["tools"][n] for n in ("jq", "jaq", "duckdb")}
        programs = {n: ([n], None, None) for n in tools}
        programs["duckdb"] = (None, "unavailable", "not mapped")
        calls = []

        def fake(cmd, *_):
            calls.append(cmd[0])
            wrong = cmd[0] == "jq" and calls.count("jq") == 3
            return dict(status="mismatch" if wrong else "match", reason="fixture")

        with patch.object(survey, "capture", side_effect=fake):
            a, b, c = survey.run_group(tools, programs, cases()[0], "pipe", [1], 2, list.reverse)
        self.assertEqual(calls, ["jq", "jaq", "jaq", "jq", "jq", "jaq", "jaq"])
        self.assertEqual([a["status"], b["status"], c["status"]], ["mismatch", "match", "unavailable"])
        self.assertEqual([len(r["samples"]) for r in (a, b, c)], [2, 3, 0])
        self.assertEqual([s["round"] for s in b["samples"]], [0, 1, 2])

    def test_sparse_output_has_to_match_before_timing(self):
        tools = {"jq": self.plan["tools"]["jq"]}
        programs = {"jq": ([sys.executable, "-I", "-c", "print('wrong')"], None, None)}
        row, = survey.run_group(tools, programs, cases()[1], "file", [0], 2, list.reverse)
        self.assertEqual((row["probe"]["exit"], row["status"], row["samples"]), (0, "mismatch", []))
        self.assertNotIn("wall_ns", row["probe"])

    @patch.object(survey, "cpu_topology", return_value=[[0, 1], [0, 1]])
    def test_reject_sibling_threads(self, _topology):
        with patch.object(os, "sched_getaffinity", return_value={0, 2}), \
                patch.object(os, "sched_setaffinity") as limit:
            with self.assertRaisesRegex(ValueError, "physical cores"):
                survey.run(self.plan, {}, [0, 2], 2, self.root)
        limit.assert_not_called()

    @patch.object(survey, "cpu_topology", return_value=[[0, 1], [1, 1]])
    def test_restore_cpu_mask_on_interrupt(self, _topology):
        initial = set(range(5))
        with patch.object(os, "sched_getaffinity", side_effect=[initial, {0}]), \
                patch.object(os, "sched_setaffinity") as limit, \
                patch.object(survey, "run_group", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                survey.run(self.plan, {}, [0, 2], 2, self.root)
        limit.assert_called_with(0, initial)


class Processes(unittest.TestCase):
    def test_independent_diagnostics_and_order(self):
        project, sparse, _, _, typed, invalid, tail, feature = cases()
        run = survey.classify
        self.assertEqual(run(project, 0, project.expected, b"", False)[0], "match")
        self.assertEqual(run(project, 0, project.expected, b"warning", False)[0], "mismatch")
        self.assertEqual(run(sparse, 0, sparse.expected[::-1], b"", False)[0], "mismatch")
        self.assertEqual(run(typed, 0, b'0\n"0"\n', b"", False)[0], "mismatch")
        self.assertEqual(run(invalid, 5, b"8\n", b"parse error", False)[0], "match")
        self.assertEqual(run(invalid, 5, b"", b"parse error", False)[0], "mismatch")
        self.assertEqual(run(invalid, 1, b"8\n", b"invalid character", False)[0], "different")
        self.assertEqual(run(feature, 1, b"", b"invalid input text bsearch(3)", False)[0], "unsupported")
        self.assertEqual(run(tail, 0, b"314\n", b"", False)[0], "mismatch")
        self.assertEqual(run(tail, 5, b"314\n", b"parse error", False)[0], "mismatch")
        self.assertEqual(run(tail, 5, b"", b"parse error", False)[0], "match")
        self.assertEqual(run(feature, 1, b"", b"other", False)[0], "failed")

    def test_file_pipe_and_side_effects(self):
        script = ("import json, sys; stream=open(sys.argv[1]) if len(sys.argv)>1 else sys.stdin\n"
                  "for line in stream: print(json.loads(line)['usage']['total_tokens'])")
        for mode, args in (("file", ["{input}"]), ("pipe", [])):
            out = survey.capture([sys.executable, "-I", "-c", script], args, cases()[0], mode)
            self.assertEqual(out["status"], "match")
            self.assertGreater(out["peak_kib"], 0)
            self.assertGreater(out["wall_ns"], 0)
            self.assertNotIn("events with spaces", json.dumps(out))
        bad = survey.capture([sys.executable, "-I", "-c", "open('unexpected','w').close()"], [], cases()[3], "pipe")
        self.assertTrue(bad["changed"])
        self.assertEqual(bad["status"], "failed")

    def test_timeout_and_interrupt_reap_the_wrapper(self):
        child = [sys.executable, "-I", "-c", "import time; time.sleep(60)"]
        with tempfile.TemporaryDirectory() as d:
            work = Path(d) / "work"
            work.mkdir()
            row = survey.invoke(child, [], cases()[0], "pipe", work, timeout=0.05)
            self.assertEqual((row["status"], row["reason"]), ("failed", "timeout"))
        with patch.object(survey, "feed", side_effect=KeyboardInterrupt) as feed:
            with self.assertRaises(KeyboardInterrupt):
                survey.capture(child, [], cases()[0], "pipe")
            self.assertIsNotNone(feed.call_args.args[0].returncode)


if __name__ == "__main__":
    unittest.main()
