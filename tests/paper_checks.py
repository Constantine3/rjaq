"""Offline regressions for the evidence index, manuscript pair and PDF release boundary."""
from contextlib import nullcontext
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as xml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import paper
import paper_pdf as pdf


class Evidence(unittest.TestCase):
    def test_opening_example_is_replayed_on_the_verified_cli(self):
        cases = paper.semantics.cases(paper.regular(paper.semantics.REPLAY))["jq.pipe"]
        for example in [('empty | error("unreachable")', b'0\n', b''),
                        ('(7, error("left"), 8) | empty', b'0\n', b'', "-c", 5, b'Error: "left"\n')]:
            self.assertIn(example, cases)
            for path in paper.PAIRS:
                self.assertIn(f"printf '0\\n' | rjaq -c '{example[0]}'", paper.regular(path).decode().splitlines())

    def test_complete_worker_slice(self):
        study = paper.workers()
        for zh in (True, False):
            table, chart = paper.worker_view(study, zh)
            self.assertIn("52.01 → 35.34", table)
            self.assertIn("22.57 → 32.40", table)
            self.assertIn("2692 → 4056", table)
            self.assertEqual(len(xml.fromstring(chart).findall(".//{*}circle")), 5 * 5 * 3)

    def test_stale_or_missing_generated_material(self):
        original = paper.regular
        evidence = paper.rules()
        study = paper.workers()
        with patch.object(paper, "rules", return_value=evidence), patch.object(paper, "workers", return_value=study):
            snapshot = paper.outputs(None)
            self.assertIsNone(json.loads(snapshot[paper.INDEX])["stable_latency"])
            self.assertEqual(snapshot, paper.outputs({"channel": "candidate"}))

            def read(path):
                return altered[str(path)].encode() if str(path) in altered else original(path)

            with patch.object(paper, "regular", side_effect=read):
                altered = snapshot.copy()
                paper.update(None)
                for path in snapshot:
                    altered = snapshot.copy()
                    old = altered[path]
                    altered[path] = (old.replace("52.01", "25.01") if path.endswith(".md") else old + " ")
                    with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Stale"):
                        paper.update(None)
                for path in paper.PAIRS:
                    for change, diagnostic in (("<!-- paper:proof -->", "complete paper block"),
                                               ("`jq.pipe`", "Discuss the production scope")):
                        altered = snapshot.copy()
                        altered[path] = altered[path].replace(change, "")
                        with self.subTest(path=path, change=change), self.assertRaisesRegex(ValueError, diagnostic):
                            paper.outputs(None)
                for path in (paper.semantics.MODEL, "src/eval.rt", "src/eval/product.rt"):
                    altered = snapshot.copy()
                    altered[path] = original(path).decode() + "\n"
                    with self.assertRaisesRegex(ValueError, "Stale paper/claims.json"):
                        paper.update(None)

    def test_stable_refresh_and_retirement(self):
        samples = {"first": list(range(1, 101)), "full": list(range(101, 201))}
        run = dict(date="2026-12-31", directory="test", samples=dict(rjaq=samples))
        with patch.object(paper.benchmark_latency, "load_latency", return_value=run):
            stable = paper.latency({"channel": "stable"})
            samples["first"][-6] = 94.5
            changed = paper.latency({"channel": "stable"})
            candidate = paper.latency({"channel": "candidate"})
            for zh in (True, False):
                self.assertIn("50.500/95.000", paper.stable_text(stable, zh))
                self.assertIn("50.500/94.500", paper.stable_text(changed, zh))
                self.assertNotIn("50.500", paper.stable_text(candidate, zh))
                self.assertNotIn("50.500", paper.stable_text(None, zh))

    def test_partial_rules_cannot_enter_the_table(self):
        rules = paper.semantics.checkout(ROOT)
        rules["jq.pipe"].full = False
        with patch.object(paper.semantics, "checkout", return_value=rules):
            proof = paper.rules()
        self.assertIn("jq.pipe", proof["partial"])
        self.assertNotIn("jq.pipe", proof["bindings"])
        for zh in (True, False):
            self.assertNotIn("jq.pipe", paper.proof_table(proof, zh))

    def test_release_links_do_not_follow_main(self):
        text = paper.regular(paper.PAIRS[0]).decode()
        with patch.object(subprocess, "check_output", return_value=b'#link("../proofs/Lib.antt")[proof]'):
            _, typ = pdf.convert("pandoc", text, "https://github.com/Constantine3/rjaq/blob/v1.2.3/paper/")
        self.assertIn("blob/v1.2.3/proofs/Lib.antt", typ)
        self.assertNotIn("blob/main/", typ)


class Papers(unittest.TestCase):
    def setUp(self):
        self.stage = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError("unexpected command")))
        self.enterContext(patch.object(pdf, "tools", return_value=nullcontext(None)))
        self.enterContext(patch.object(pdf, "load_comparison"))
        self.enterContext(patch.object(paper, "update"))

    def test_pinned_cache(self):
        url = "https://example.invalid/typst"
        target = self.stage / "typst"
        digest = paper.sha(b"reviewed")
        with self.assertRaisesRegex(ValueError, "Missing"):
            pdf.fetch(self.stage, url, digest, True)
        target.write_bytes(b"reviewed")
        self.assertEqual(pdf.fetch(self.stage, url, digest, True), target)
        target.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "cached digest"):
            pdf.fetch(self.stage, url, digest, False)

    def test_fresh_pair_and_independent_rebuild(self):
        tag, tree = "v1.2.3", "a" * 40

        def render(kit, source, zh, tag, tree):
            return f"%PDF-1.7\n{source} {zh} {tag} {tree}\n%%EOF".encode()

        with patch.object(pdf, "render", side_effect=render) as renderer:
            hashes = pdf.build(self.stage, tag, tree)
            self.assertEqual(renderer.call_count, 4)
            self.assertEqual(set(hashes), set(pdf.NAMES))
            self.assertEqual(pdf.build(self.stage, tag, tree, check=True), hashes)
            for wrong in (("v1.2.4", tree), (tag, "b" * 40)):
                with self.assertRaisesRegex(ValueError, "differs"):
                    pdf.build(self.stage, *wrong, check=True)
            en, zh = (self.stage / name for name in pdf.NAMES)
            zh.write_bytes(en.read_bytes())
            with self.assertRaisesRegex(ValueError, "differs"):
                pdf.build(self.stage, tag, tree, check=True)
            zh.unlink()
            for linked in (False, True):
                if linked:
                    zh.symlink_to(en)
                with self.assertRaisesRegex(ValueError, "regular file"):
                    pdf.build(self.stage, tag, tree, check=True)

    def test_no_partial_pair_or_mixed_versions(self):
        for outputs, why in (([b"en", b"en", b"zh", b"other"], "differs"), ([b"same"] * 4, "distinct")):
            with patch.object(pdf, "render", side_effect=outputs), self.assertRaisesRegex(ValueError, why):
                pdf.build(self.stage)
            self.assertFalse(list(self.stage.iterdir()))


if __name__ == "__main__":
    unittest.main()
