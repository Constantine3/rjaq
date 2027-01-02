"""Exercise the source inventory and coverage comparison on synthetic inputs."""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import contract_coverage as contracts
import contract_delta as delta
from changelog_loss_checks import PLAIN, snapshot


def notes(git):
    # The PR job compares these alongside the production source tree.
    rows = []
    for path, data in snapshot(PLAIN).items():
        oid = git("hash-object", "-w", "--stdin", data=data.decode())
        rows.append(f"100644 blob {oid}\t{path}\n")
    return "".join(rows)


class Inventory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, name, text):
        path = self.root / "src" / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding="utf-8")

    def scan(self, code):
        self.write("main.rt", code)
        return contracts.inventory(self.root)

    def test_production_scope(self):
        self.write("laws.rt", "mod helpers; fn only_in_tests() {}")
        self.write("laws/helpers.rt", "#[total] fn check() ensures { true } {}")
        self.write("cli_tests.rt", "pub fn run() {}")
        report = self.scan("""
            #![dialect(Rattle)]
            #[cfg(test)] mod laws;
            mod cli_tests;
            #[test] #[total] fn marked() ensures { true } {}
            #[cfg(test)] impl Helper { fn hidden() {} }
            #[cfg(test)] mod inline { fn hidden() {} }
            #[cfg(test)] pub(crate) fn helper() {}
            #[cfg(not(test))] fn production() { fn nested() {} }
            mod inner { pub fn read() {} }
            trait Reader { fn signature(); fn default() {} }
        """)
        self.assertEqual(report["modules"]["src/laws/helpers.rt"]["functions"], 0)
        self.assertEqual([r["function"] for r in report["functions"]],
                         ["run", "inner::read", "production", "production::nested", "trait Reader::default"])
        self.assertEqual(report["production"]["total"], 0)
        self.assertEqual(report["production"]["ensures"], 0)

    def test_nested_blocks(self):
        report = self.scan("""
            #[cfg(test)] const _: () = { fn test_helper() {} };
            fn outer() {
                #[cfg(test)] { fn excluded() {} }
                let _ = Some({ fn nested() {} 1 });
                let _ = [{ fn other() {} 1 }];
                if !{ fn negated() {} true } {}
            }
        """)
        self.assertEqual([r["function"] for r in report["functions"]],
                         ["outer", "outer::negated", "outer::nested", "outer::other"])

    def test_methods_and_clauses(self):
        report = self.scan("""
            #[total] pub(super) fn value() ensures bound { result <= 1 } {}
            impl<'a> First<'a> {
                fn value(&self)
                    requires { true }
                    ensures sum_requires {
                        (x : ℕ) → result ≡ x
                    }
                    ensures { true }
                { 1 }
            }
            impl Second { fn value(&self) {} }
            fn just_pre() requires { true } {}
            #[total] fn just_total() {}
        """)
        self.assertEqual(report["production"], dict(functions=5, total=2, ensures=3,
                                                    requires=2, with_ensures=2, with_requires=2))
        self.assertEqual(len({r["function"] for r in report["functions"]}), 5)
        self.assertEqual(sum("sha256" in r for r in report["functions"]), 4)

    def test_non_code(self):
        report = self.scan(r'''
            /* fn fake() {} /* nested */ #[total] fn fake() {} */
            macro_rules! wrap { () => { #[total] fn a() ensures { true } {} }; }
            make! { fn b() {} }
            // fn line() ensures { true } {}
            fn real() {
                let a = "escaped \" fn hidden() {";
                let b = br##"fn hidden() {} "# ensures { false }"##;
                let chars = [b'{', b'}', b'\''];
            }
        ''')
        self.assertEqual(report["production"]["functions"], 1)
        self.assertEqual(report["production"]["ensures"], 0)

    def test_unclassified_or_ambiguous_code_fails(self):
        for code in ["fn f() {} fn f() {}", "fn f() {", "/* unfinished",
                     "fn f() ensures bad;", "#[cfg(feature)] mod optional;",
                     "fn f() -> V<{1+1}> ensures { true } {}", "fn f() { #![cfg(test)] }",
                     "fn f() { #[cfg(test)] let a = { fn g() {} }; }"]:
            with self.subTest(code=code), self.assertRaises(ValueError):
                self.scan(code)
        self.write("forgotten.rt", "fn lost() {}")
        with self.assertRaisesRegex(ValueError, "forgotten.rt"):
            self.scan("fn main() {}")

    def test_baseline_follows_declarations(self):
        original = """
            impl First {
                #[total]
                fn read(n: u8) -> u8
                    requires { n < 10 }
                    ensures bound { result ≤ n }
                { n }
            }
            impl Second { fn read(n: u8) -> u8 { n } }
        """
        path = self.root / "review.tsv"
        before = contracts.baseline(self.scan(original))
        path.write_text(before, encoding="utf-8")
        for changed in [
            original.replace("result ≤ n", "result ≤ result"),
            original.replace("bound", "weaker"),
            original.replace("requires { n < 10 }", ""),
            original.replace("n < 10", "n < 5"),
            original.replace("#[total]", ""),
            original.replace("#[total]", "#[cfg(test)] #[total]"),
            original.replace("First", "Tmp").replace("Second", "First").replace("Tmp", "Second"),
            original.replace("u8", "u16"),
            original + "\n#[total] fn new() {}",
            "",
        ]:
            with self.subTest(changed=changed), contextlib.redirect_stderr(io.StringIO()) as error:
                with self.assertRaisesRegex(ValueError, "contract mismatch"):
                    contracts.check(self.scan(changed), path)
                self.assertIn("src/main.rt", error.getvalue())
                self.assertEqual(path.read_text(encoding="utf-8"), before)

        # Bodies go through Rattle, not the baseline. Formatting has no effect.
        harmless = original.replace("result ≤ n", "result\n/* comment */ ≤    n").replace("{ n }", "{ 0 }")
        contracts.check(self.scan(harmless + "\nfn helper() {}"), path)

    def test_ghost_fields_and_models(self):
        original = """
            ghost { from RattleIntegers.Integer use ◌%ℤ◌ };
            #[cfg(test)] struct Test { ghost hidden: { true }, }
            struct Digit { value: u64, ghost bound: { value < 10 }, }
            impl Model for Digit {
                ghost Value = { ℕ };
                ghost Digit = { λ value. value };
            }
        """
        report = self.scan(original)
        self.assertEqual(report["production"]["functions"], 0)
        self.assertEqual(len(report["ghosts"]), 3)
        before = contracts.baseline(report)
        self.assertIn("struct Digit::ghost bound", before)
        self.assertIn("impl Model for Digit::ghost Digit", before)
        for changed in [original.replace("< 10", "< 11"), original.replace(". value", ". 0"),
                        original.replace("Digit", "Other"), original.replace("ℕ", "ℤ")]:
            self.assertNotEqual(contracts.baseline(self.scan(changed)), before)

    def test_register_is_exact_and_read_only(self):
        self.scan("#[total] fn value() ensures { true } {}")
        script = self.root / "scripts/contract_coverage.py"
        script.parent.mkdir()
        script.write_bytes((ROOT / "scripts/contract_coverage.py").read_bytes())
        path = script.parent / contracts.BASELINE.name

        def run(option, expected=0):
            p = subprocess.run([sys.executable, "-I", str(script), option],
                               text=True, capture_output=True, cwd=self.root)
            self.assertEqual(p.returncode, expected, p.stderr)
            return p

        self.assertIn(path.name, run("--check", 1).stderr)
        self.assertFalse(path.exists())
        proposed = run("--baseline").stdout
        self.assertEqual(proposed, run("--baseline").stdout)
        self.assertFalse(path.exists())
        for text in ("", "malformed\n", proposed + proposed.splitlines(keepends=True)[1]):
            path.write_text(text, encoding="utf-8")
            self.assertIn("mismatch", run("--check", 1).stderr)
            self.assertEqual(path.read_text(encoding="utf-8"), text)
        path.write_text(proposed, encoding="utf-8")
        self.assertIn("1/1 functions", run("--check").stdout)
        data = json.loads(run("--json").stdout)
        self.assertEqual(data["production"]["with_ensures"], 1)
        self.assertEqual(data["functions"][0]["function"], "value")

    def test_initial_guarantees(self):
        # Even a regenerated file cannot silently lower the initial counts.
        # Review actual formula changes in the baseline diff, separately.
        report = contracts.inventory(ROOT)
        contracts.check(report, contracts.BASELINE)
        self.assertGreaterEqual(len(report["ghosts"]), 6)
        for metric, floor in dict(with_ensures=58, ensures=249, with_requires=6,
                                  requires=6, total=55).items():
            self.assertGreaterEqual(report["production"][metric], floor, metric)


class CoverageChange(unittest.TestCase):
    def test_intentional_retirement_requires_complete_removal(self):
        import retention
        worker = retention.RETIRED[0]
        files = {name: b"" for name in worker.modules}
        files["src/main.rt"] = b"mod parallel; mod json; mod planner; fn keep() ensures x { true } {}"
        files["src/parallel.rt"] = b"mod tests; mod worker; mod query; mod dispatch; fn worker() ensures ok { true } {}"
        files["src/json.rt"] = b"mod ranges;"
        files["src/json/ranges.rt"] = b"mod tests;"
        files["src/planner.rt"] = b"mod records; mod tests;"
        files["src/planner/tests.rt"] = b"mod records; mod worker;"
        after = {"src/main.rt": b"fn keep() ensures x { true } {}"}
        delta.production_delta(files, after)
        with self.assertRaisesRegex(ValueError, "coverage decreased"):
            delta.production_delta(files, {"src/main.rt": b"fn keep() {}"})
        old = dict(path="src/tests.rt", test="json_range_preserves_raw_separators_and_ambiguous_numbers",
                   after=None, kind="loss")
        for candidate in (dict(after, **{"src/parallel.rt": b""}), after):
            findings = [old.copy(), dict(old, test="unrelated"), dict(old, after="changed")]
            retention.label_retirements(findings, files, candidate)
            self.assertEqual([r["kind"] for r in findings],
                             ["retired" if candidate == after else "loss", "loss", "loss"])

    def test_exact_fraction_and_empty_inventory(self):
        def ratio(marked, all_functions):
            return dict(with_ensures=marked, functions=all_functions)

        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            delta.compare(ratio(1, 3), ratio(2, 6))
            delta.compare(ratio(1, 3), ratio(2, 5))
            with self.assertRaisesRegex(ValueError, "decreased"):
                delta.compare(ratio(66, 1109), ratio(66, 1110))
            for old, new in [((0, 0), (1, 1)), ((1, 1), (0, 0))]:
                with self.assertRaisesRegex(ValueError, "empty"):
                    delta.compare(ratio(*old), ratio(*new))
        self.assertIn("66/1109 (5.95%) -> 66/1110 (5.95%)", log.getvalue())

    def test_required_comparison(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        checks = workflow.split("\n  checks:\n", 1)[1].split("\n  core:\n", 1)[0]
        self.assertIn("          fetch-depth: 2\n", checks)
        self.assertIn("          ./scripts/ci.sh check\n          python3 scripts/contract_delta.py --ci\n", checks)

    def test_event_identity(self):
        a, b, c, d = (x * 40 for x in "abcd")
        pr = {"pull_request": {"base": {"sha": a}, "head": {"sha": b}}}
        push = {"before": a, "after": c}
        self.assertEqual(delta.event_base("pull_request", pr, c, c, [a, b]), a)
        self.assertEqual(delta.event_base("push", push, c, c, [a, b]), a)
        self.assertEqual(delta.event_base("workflow_dispatch", {}, c, c, [b]), b)
        for event, body, head, parents in [
                ("pull_request", pr, d, [a, b]), ("pull_request", pr, c, [b, a]),
                ("pull_request", pr, c, [a, b, d]), ("pull_request", pr, c, [a]),
                ("push", push, c, [b]), ("push", dict(push, after=b), c, [a]),
                ("workflow_dispatch", {}, c, []), ("invalid", {}, c, [a])]:
            with self.subTest(event=event, head=head, parents=parents), self.assertRaises(ValueError):
                delta.event_base(event, body, c, head, parents)

    def test_behind_pr_checks_actual_merge_parent(self):
        # Pin both sides of the real merge even if the event names the fork
        # point. The tip of main has higher coverage than the fork point.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            for who in ("AUTHOR", "COMMITTER"):
                env[f"GIT_{who}_NAME"] = "fixture"
                env[f"GIT_{who}_EMAIL"] = "test@example.invalid"

            def git(*args, data=""):
                return subprocess.check_output(["git", *args], cwd=root, env=env,
                                               input=data, text=True).strip()

            def revision(source, subject, *parents):
                blob = git("hash-object", "-w", "--stdin", data=source)
                src = git("mktree", data=f"100644 blob {blob}\tmain.rt\n")
                tree = git("mktree", data=pages + f"040000 tree {src}\tsrc\n")
                links = [arg for p in parents for arg in ("-p", p)]
                return git("commit-tree", tree, *links, "-m", subject)

            git("init", "--bare", "--quiet")
            pages = notes(git)
            plain = "fn a() {}\n"
            proved = "fn a() ensures rule { true } {}\n"
            old = revision(plain, "older")
            fork = revision(plain, "fork", old)
            base = revision(proved, "main", fork)
            tip = revision(plain, "feature", fork)
            good = revision(proved, "merge", base, tip)
            bad = revision(proved + "fn b() {}\n", "dilution", base, tip)
            another = revision(plain, "same tree", old)
            left = revision(plain, "left", base, tip)
            right = revision(plain, "right", tip, base)
            cross = revision(plain, "ambiguous", left, right)
            git("update-ref", "refs/heads/integration", good)
            git("update-ref", "refs/heads/ambiguous", cross)
            git("update-ref", "refs/heads/diluted", bad)
            shallow = root / "shallow.git"
            git("clone", "--bare", "--quiet", "--depth=2", "--no-single-branch", root.as_uri(), str(shallow))
            # Route the history fetch to the fixture. Forbid any network transport.
            path = root / "event.json"
            env.update(GITHUB_EVENT_NAME="pull_request", GITHUB_EVENT_PATH=str(path),
                       GITHUB_STEP_SUMMARY=str(root / "summary.md"),
                       GITHUB_REPOSITORY="fixture/project", GIT_ALLOW_PROTOCOL="file",
                       GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0=f"url.{root.as_uri()}.insteadOf",
                       GIT_CONFIG_VALUE_0="https://github.com/fixture/project.git")
            self.assertEqual(git("-C", str(shallow), "rev-parse", "--is-shallow-repository"), "true")

            def compare(sha, expected=None, *, reported=fork, pr_head=tip,
                        ref="refs/pull/17/merge", folder=shallow):
                git("-C", str(folder), "update-ref", "--no-deref", "HEAD", sha)
                path.write_text(json.dumps({"number": 17, "pull_request": {
                    "base": {"sha": reported}, "head": {"sha": pr_head, "ref": "feature"},
                }}), encoding="utf-8")
                run = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/contract_delta.py"), "--ci"],
                                     cwd=folder, env=dict(env, GITHUB_SHA=sha, GITHUB_REF=ref),
                                     text=True, capture_output=True)
                self.assertEqual(run.returncode, int(expected is not None), run)
                if expected:
                    self.assertIn(expected, run.stderr)
                return run.stdout

            self.assertIn(f"{base} -> {good}", compare(good))
            self.assertIn(f"{base} -> {good}", compare(good, folder=root))
            self.assertIn("1/1 (100.00%) -> 1/2", compare(bad, "coverage decreased"))
            for mismatched in (old, another, tip):
                compare(good, "parents differ", reported=mismatched)
            for point in (base, tip):
                compare(cross, "parents differ", reported=point, pr_head=right)
            self.assertEqual((root / "summary.md").read_text().count("decreased"), 1)
            compare(good, "parents differ", pr_head=another)
            compare(good, "parents differ", ref="refs/pull/18/merge")
            self.assertEqual(git("-C", str(shallow), "rev-parse", "--is-shallow-repository"), "true")
            env["GIT_CONFIG_KEY_0"] = f"url.{(root / 'missing').as_uri()}.insteadOf"
            compare(good, "comparison failed")
            self.assertIn(f"{base} -> {good}", compare(good, reported=base))

    def test_trees_and_fresh_declaration_baseline(self):
        # Synthetic objects only. No checkout, user repository or network needed.
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            for who in ("AUTHOR", "COMMITTER"):
                env[f"GIT_{who}_NAME"] = "fixture"
                env[f"GIT_{who}_EMAIL"] = "test@example.invalid"

            def git(*args, data=""):
                return subprocess.check_output(["git", *args], cwd=tmp, env=env,
                                               input=data, text=True).strip()

            git("init", "--bare", "--quiet")
            pages = notes(git)

            def tree(text, mode="100644"):
                oid = git("hash-object", "-w", "--stdin", data=text)
                src = git("mktree", data=f"{mode} blob {oid}\tmain.rt\n")
                return git("mktree", data=pages + f"040000 tree {src}\tsrc\n")

            def revision(src, message, *parents):
                links = [arg for p in parents for arg in ("-p", p)]
                return git("commit-tree", src, *links, "-m", message)

            one = "fn a() ensures first { true } {}\n"
            plain = "#[total] fn b() {}\n"
            base = revision(tree(one), "base")
            head = revision(tree(one + plain), "head", base)
            twin = revision(tree(one + plain), "same tree, other commit", base)
            path = Path(tmp) / "event.json"
            summary = Path(tmp) / "summary.md"
            env.update(GITHUB_EVENT_NAME="pull_request", GITHUB_EVENT_PATH=str(path),
                       GITHUB_STEP_SUMMARY=str(summary))

            def check(candidate, expected, second=head, first=base):
                sha = revision(candidate, "test merge", base, second)
                git("update-ref", "HEAD", sha)
                path.write_text(json.dumps({"pull_request": {
                    "base": {"sha": first}, "head": {"sha": head, "ref": "feature"},
                }}), encoding="utf-8")
                cmd = [sys.executable, "-B", str(ROOT / "scripts/contract_delta.py"), "--ci"]
                run = subprocess.run(cmd, cwd=tmp, env=dict(env, GITHUB_SHA=sha),
                                     text=True, capture_output=True)
                self.assertEqual(run.returncode, int(expected is not None), run)
                if expected:
                    self.assertIn(expected, run.stderr)
                return run.stdout

            # Totals, extra clauses and test functions cannot hide dilution.
            self.assertIn("1/1 (100.00%) -> 1/1", check(tree(one + "#[test] fn test() {}"), None))
            two = one.replace("first { true }", "first { true } ensures second { true }")
            for body in (one + plain, two + plain, plain + "#[test] " + one):
                report = contracts.inventory_sources({"src/main.rt": body.encode()})
                tsv = Path(tmp) / "contract-baseline.tsv"
                tsv.write_text(contracts.baseline(report), encoding="utf-8")
                contracts.check(report, tsv)
                check(tree(body), "coverage decreased")
            self.assertEqual(summary.read_text(encoding="utf-8").count("decreased"), 3)
            check(tree(one), "parents differ", second=twin)
            check(tree(one), "parents differ", first="e" * 40)
            check(tree("target", "120000"), "regular Rattle file")
            check(tree("mod absent;"), "missing Rattle source")


if __name__ == "__main__":
    unittest.main()
