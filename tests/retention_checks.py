"""Exercise the checks entry point on real, local PR and queue histories."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from changelog_loss_checks import GAMMA, PLAIN, YAML, snapshot
import merge_queue as queue

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
COMMON = """fn value() ensures one { result ≡ 1 } { 1 }
#[test] fn retained() { assert!(true); }
"""
ADDED = COMMON.replace("true);", "true); assert_eq!(1, 1);") + "#[test] fn added() { assert!(2 > 0); }\n"
OTHER = "#[test] fn unrelated() { assert!(3 > 0); assert!(4 > 0); }\n"


class History(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.repo = self.root / "source.git"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GITHUB_"))}
        for who in ("AUTHOR", "COMMITTER"):
            self.env[f"GIT_{who}_NAME"] = "fixture"
            self.env[f"GIT_{who}_EMAIL"] = "test@example.invalid"
        self.env.update(GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_COUNT="1",
                        GIT_CONFIG_KEY_0=f"url.{self.repo.as_uri()}.insteadOf",
                        GIT_CONFIG_VALUE_0="https://github.com/fixture/project.git",
                        GITHUB_REPOSITORY="fixture/project", GITHUB_EVENT_PATH=str(self.root / "event.json"),
                        GITHUB_REF="refs/pull/17/merge", GITHUB_EVENT_NAME="pull_request")
        self.repo.mkdir()
        self.git("init", "--bare", "--quiet")
        self.git("config", "uploadpack.allowFilter", "true")
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")
        self.blobs = {}
        self.base = self.commit(self.tree(COMMON, snapshot(PLAIN)), "M")
        self.shared = self.commit(self.tree(ADDED, snapshot(PLAIN, GAMMA)), "P", self.base)
        self.a = self.commit(self.tree(ADDED, snapshot(PLAIN, GAMMA), "a"), "A", self.shared)
        self.b = self.commit(self.tree(COMMON + OTHER, snapshot(PLAIN, YAML), "b"), "B", self.shared)

    def git(self, *args, data=b"", repo=None):
        return subprocess.check_output(["git", *args], cwd=repo or self.repo, env=self.env,
                                       input=data).decode().strip()

    def blob(self, data):
        if data not in self.blobs:
            self.blobs[data] = self.git("hash-object", "-w", "--stdin", data=data)
        return self.blobs[data]

    def tree(self, source, notes, marker=None):
        main = self.blob(source.encode())
        src = self.git("mktree", data=f"100644 blob {main}\tmain.rt\n".encode())
        # Export attributes and programs in snapshots must have no effect.
        trap = self.blob(f"open({str(self.root / 'ran')!r}, 'w').close()\n".encode())
        scripts = self.git("mktree", data=f"100644 blob {trap}\tnative_loss.py\n".encode())
        files = {".gitattributes": b"src export-ignore\n", **notes}
        if marker:
            files[marker] = b"independent change"
        rows = [f"100644 blob {self.blob(data)}\t{path}\n" for path, data in files.items()]
        rows.extend([f"040000 tree {src}\tsrc\n", f"040000 tree {scripts}\tscripts\n"])
        return self.git("mktree", data="".join(rows).encode())

    def commit(self, tree, message, *parents):
        links = [arg for parent in parents for arg in ("-p", parent)]
        return self.git("commit-tree", tree, *links, "-m", message)

    def event(self, base, tip, sha, *, branch="feature", body=None, depth=None, fails=False):
        path = Path(self.env["GITHUB_EVENT_PATH"])
        pr = {"base": {"sha": base}, "head": {"sha": tip, "ref": branch}, "body": body}
        path.write_text(json.dumps({"number": 17, "pull_request": pr}))
        self.git("update-ref", "refs/heads/integration", sha)
        self.git("symbolic-ref", "HEAD", "refs/heads/integration")
        local = self.repo
        if depth:
            local = self.root / f"shallow-{sha}-{depth}"
            self.git("clone", "-q", "--bare", "--depth", str(depth), self.repo.as_uri(), str(local))
        run = subprocess.run([sys.executable, "-B", str(SCRIPTS / "contract_delta.py"), "--ci"],
                             cwd=local, env=dict(self.env, GITHUB_SHA=sha), capture_output=True, text=True)
        self.assertEqual(run.returncode, int(fails), run)
        self.assertFalse((self.root / "ran").exists())
        self.assertEqual(self.git("rev-parse", "HEAD", repo=local), sha)
        if depth:
            self.assertEqual(self.git("rev-parse", "--is-shallow-repository", repo=local), "true")
        return run

    def losses(self, output, label):
        def findings(name):
            prefix = f"{label} {name} loss "
            return [json.loads(line[len(prefix):]) for line in output.splitlines() if line.startswith(prefix)]
        native = findings("native")
        self.assertEqual([(r["path"], r["test"]) for r in native],
                         [("src/main.rt", "added"), ("src/main.rt", "retained")])
        self.assertIn("assert_eq", native[1]["missing"][0])
        entries = findings("changelog")
        self.assertEqual([(r["path"], r["language"]) for r in entries],
                         [("CHANGELOG.md", "en"), ("CHANGELOG.zh-CN.md", "zh-CN")])
        self.assertTrue(all("lgamma" in row["entry"] for row in entries))

    def test_exact_merge_ignores_earlier_lookup_and_moved_main(self):
        # Like #614, another lookup could name an earlier base. The event and
        # actual checkout agree. Neither the tip alone nor that base shows loss.
        tip = self.commit(self.tree(COMMON, snapshot(PLAIN), "feature"), "PR", self.base)
        tree = self.tree(COMMON + OTHER, snapshot(PLAIN, YAML))
        sha = self.commit(tree, "test", self.shared, tip)
        self.git("update-ref", "refs/heads/main", self.b)
        result = self.event(self.shared, tip, sha, depth=2, fails=True)
        self.assertIn(f"PR native {self.shared} -> {sha}", result.stdout)
        self.losses(result.stdout, "PR")
        twin = self.commit(f"{tip}^{{tree}}", "same tree", self.base)
        other = self.commit(tree, "test", self.shared, twin)
        for base, checked in [(self.a, sha), (self.shared, other)]:
            failure = self.event(base, tip, checked, fails=True)
            self.assertIn("parents differ", failure.stderr)
            self.assertNotIn("PR native", failure.stdout)
        self.assertIn("parents differ", self.event(self.shared, tip, sha, depth=1, fails=True).stderr)

    def test_reviews_and_independent_reports(self):
        change = ADDED.replace("added()", "renamed()")
        tree = self.tree(change, snapshot(PLAIN, YAML))
        sha = self.commit(tree, "rename", self.shared, self.a)
        result = self.event(self.shared, self.a, sha)
        review = json.loads(result.stdout.split("PR native review ")[1].splitlines()[0])
        self.assertEqual((review["test"], review["candidates"][0]["test"]), ("added", "renamed"))
        self.assertEqual(review["before"], review["candidates"][0]["after"])
        self.assertIn("PR changelog loss", result.stdout)
        for source, notes, error, other in [
                ("mod absent;", snapshot(PLAIN, YAML), "missing Rattle source", "PR changelog loss"),
                (COMMON, {}, "expected bytes for CHANGELOG.md", "PR native loss"),
                (COMMON + "fn plain() {}", snapshot(PLAIN, YAML), "coverage decreased", "PR changelog loss")]:
            sha = self.commit(self.tree(source, notes), "invalid", self.shared, self.a)
            run = self.event(self.shared, self.a, sha, fails=True)
            self.assertIn(error, run.stderr)
            self.assertIn(other, run.stdout)

    def batch(self, members, tamper=None):
        current = self.base
        trees = {}
        for number, head in members.items():
            tree = self.git("merge-tree", "--write-tree", current, head)
            if tamper == "tree" and number == 661:
                tree = self.tree(ADDED, snapshot(PLAIN, GAMMA))
            if tamper == "tree" and number == 663:
                # Restore the exact final tree, including A's independent edit.
                tree = self.git("merge-tree", "--write-tree", self.a, self.b)
            if tamper == "parent" and number == 663:
                head = self.commit(f"{head}^{{tree}}", "empty child", head)
            trees[number] = tree
            current = self.commit(tree, f"step {number}", current, head)
        sha = self.commit(tree, "test merge", self.base, current)
        runs = {number: (123, []) for number in members}
        return dict(base=self.base, tip=current, sha=sha, branch=queue.branch_name(self.base, members),
                    body=queue.description(self.base, members, trees, runs, (456, 1)))

    def test_shared_commit_and_restoration_in_both_orders(self):
        fixed = self.commit(self.tree(ADDED + OTHER, snapshot(PLAIN, GAMMA, YAML), "b"), "repair", self.shared)
        for reverse in (False, True):
            for head in (self.b, fixed):
                pairs = [(661, self.a), (663, head)]
                batch = self.batch(dict(reversed(pairs) if reverse else pairs))
                run = self.event(**batch, depth=2 if reverse else None, fails=head == self.b)
                if head == self.b:
                    self.losses(run.stdout, "queue member #661")
                    self.assertEqual(run.stdout.count(" loss "), 4)
                else:
                    self.assertNotIn(" loss ", run.stdout)
                self.assertNotIn(" review ", run.stdout)

    def test_inner_history_before_comparison(self):
        members = {661: self.a, 663: self.b}
        correct = self.batch(members)
        for change, number in [("parent", 663), ("tree", 661)]:
            bad = self.batch(members, change)
            self.assertEqual(self.git("rev-parse", bad["sha"] + "^{tree}"),
                             self.git("rev-parse", correct["sha"] + "^{tree}"))
            run = self.event(**bad, fails=True)
            self.assertIn(f"queue member #{number}", run.stderr)
            self.assertNotIn("PR native", run.stdout)
        for body in (None, correct["body"].replace(self.a, self.b), correct["body"].replace("#661", "#665")):
            run = self.event(**dict(correct, body=body), fails=True)
            self.assertNotIn("PR native", run.stdout)

    def test_missing_queue_ancestry_and_non_pr_events(self):
        batch = self.batch({661: self.a, 663: self.b})
        self.env["GIT_CONFIG_KEY_0"] = f"url.{(self.root / 'missing').as_uri()}.insteadOf"
        failure = self.event(**batch, depth=2, fails=True)
        self.assertIn("comparison failed", failure.stderr)
        self.assertNotIn("PR native", failure.stdout)

        # Only a PR needs queue ancestry, even on a merge with two parents.
        for event in ("push", "workflow_dispatch"):
            payload = dict(before=self.base, after=batch["sha"]) if event == "push" else {}
            Path(self.env["GITHUB_EVENT_PATH"]).write_text(json.dumps(payload))
            run = subprocess.run([sys.executable, "-B", str(SCRIPTS / "contract_delta.py"), "--ci"],
                                 cwd=self.repo, env=dict(self.env, GITHUB_SHA=batch["sha"], GITHUB_EVENT_NAME=event),
                                 text=True, capture_output=True, check=True)
            self.assertIn(f'{self.base} -> {batch["sha"]}', run.stdout)
            self.assertNotIn("PR native", run.stdout)

    def test_offline_source_archive(self):
        archive = self.root / "archive"
        (archive / "scripts").mkdir(parents=True)
        (archive / "src").mkdir()
        (archive / "src/main.rt").write_text(COMMON)
        shutil.copy(SCRIPTS / "contract_coverage.py", archive / "scripts")
        subprocess.run([sys.executable, "-B", "scripts/contract_coverage.py", "--json"],
                       cwd=archive, env=self.env, check=True, capture_output=True)


if __name__ == "__main__":
    unittest.main()
