"""Offline release and publication boundaries. No external Git, network or benchmark commands."""

from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import call, patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import benchmark_release as release
import refresh_benchmarks as refresh
from release_ci import ASSET, REPO, paper_manifest
from stable_evidence import MANIFEST, sha

TAG, BRANCH = "v1.2.3", "release/1.2.3"
REV, BASE, HEAD, TREE = (c * 40 for c in "abcd")
BINARY = b"synthetic release"
DIGEST = sha(BINARY)


def formula(checksum=DIGEST):
    url = f"https://github.com/{REPO}/releases/download/{TAG}/{ASSET}"
    return f'  url "{url}"\n  version "{TAG[1:]}"\n  sha256 "{checksum}"\n'


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(refresh.encode(obj))


class Offline(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, Path.cwd())
        repo = Path(temporary) / "checkout"
        repo.mkdir()
        os.chdir(repo)
        self.state = Path(temporary) / "state"
        self.state.mkdir()
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError("external command")))
        self.command = self.enterContext(patch.object(subprocess, "run"))
        self.output = self.enterContext(patch.object(subprocess, "check_output"))
        self.git = self.enterContext(patch.object(release, "git"))
        self.repo = self.enterContext(patch.object(refresh, "git"))
        self.api = self.enterContext(patch.object(release, "api"))
        self.remote = self.enterContext(patch.object(refresh, "api"))
        self.merge = self.enterContext(patch.object(refresh.merge_queue, "land"))
        self.audit = self.enterContext(patch.object(refresh.merge_queue, "state"))
        self.run_info = dict(id=11, run_attempt=2, head_repository=dict(full_name=REPO), head_branch=BRANCH,
                             head_sha=REV, event="push", path=".github/workflows/release.yml",
                             status="completed", conclusion="success")
        self.payloads = {ASSET: BINARY, "SHA256SUMS": f"{DIGEST}  {ASSET}\n".encode(), "verification.zip": b"zip"}
        self.payloads.update({name: f"%PDF-1.7\n{name}\n%%EOF".encode() for name in release.PAPERS})
        bundle = BytesIO()
        with ZipFile(bundle, "w") as archive:
            hashes = {name: sha(self.payloads[name]) for name in release.PAPERS}
            archive.writestr("papers.json", paper_manifest(TAG, REV, hashes))
        self.payloads["verification.zip"] = bundle.getvalue()
        base = f"https://github.com/{REPO}/releases/download/{TAG}/"
        assets = [dict(name=n, state="uploaded", browser_download_url=base + n, digest="sha256:" + sha(data))
                  for n, data in self.payloads.items()]
        self.latest = dict(sha=REV, tag_name=TAG, draft=False, prerelease=False, published_at="2026-01-01T00:00:00Z",
                           assets=assets)
        self.api.return_value = self.latest
        self.git.side_effect = lambda *args: formula() if args[0] == "show" else REV
        self.command.side_effect = self.download

    def download(self, args, *, check):
        self.assertTrue(check)
        self.assertEqual(args[:2], ["curl", "-q"])
        self.assertIn("=https", args)
        path = Path(args[args.index("--output") + 1])
        self.assertEqual(args[-1], f"https://github.com/{REPO}/releases/download/{TAG}/{path.name}")
        path.write_bytes(self.payloads[path.name])

    def test_download_matches_tag_main_and_all_five_assets(self):
        data = release.public(TAG, self.state)
        self.assertEqual(data["channel"], "stable")
        self.assertEqual(data["release"]["revision"], REV)
        self.assertEqual(data["rjaq"]["sha256"], DIGEST)
        self.assertEqual(self.command.call_count, 5)
        self.assertEqual((self.state / ASSET).stat().st_mode & 0o777, 0o700)
        self.git.assert_any_call("rev-parse", "--verify", f"refs/tags/{TAG}^{{commit}}")
        self.git.assert_any_call("merge-base", "--is-ancestor", REV, "HEAD")
        for rev in (REV, "HEAD"):
            self.git.assert_any_call("show", rev + ":Formula/rjaq.rb")
        for name in self.payloads:
            with self.subTest(asset=name), patch.dict(self.payloads, {name: b"wrong"}), self.assertRaises(ValueError):
                release.public(TAG, self.state)

    def test_paper_assets_are_required_only_for_tags_with_a_paper(self):
        assets = self.latest["assets"]
        with patch.dict(self.latest, assets=assets[:-1]), self.assertRaises(ValueError):
            release.public(TAG, self.state)
        with patch.dict(self.latest, assets=assets + [assets[-1]]), self.assertRaises(ValueError):
            release.public(TAG, self.state)
        for body in (b"plain text", self.payloads[release.PAPERS[0]]):
            with patch.dict(self.payloads, {release.PAPERS[1]: body}), \
                    patch.dict(assets[-1], digest="sha256:" + sha(body)), self.assertRaises(ValueError):
                release.public(TAG, self.state)
        # GitHub has valid digests for both swapped uploads. The rehearsal must still catch it.
        en, zh = release.PAPERS
        swapped = {en: self.payloads[zh], zh: self.payloads[en]}
        with patch.dict(self.payloads, swapped), patch.dict(assets[-1], digest="sha256:" + sha(swapped[zh])), \
                patch.dict(assets[-2], digest="sha256:" + sha(swapped[en])), \
                self.assertRaisesRegex(ValueError, "PDFs differ from verification.zip"):
            release.public(TAG, self.state)
        self.git.side_effect = [REV, "", formula(), formula(), ""]
        with patch.dict(self.latest, assets=assets[:-2]):
            self.assertEqual(len(release.public(TAG, self.state)["release"]["assets"]), 3)

    def test_release_selection_and_formula_prior_to_download(self):
        for change in (dict(tag_name="v1.2.4"), dict(prerelease=True), dict(draft=True), dict(published_at=None)):
            with patch.dict(self.latest, change), self.assertRaises(ValueError):
                release.public(TAG, self.state)
        for change in (dict(state="new"), dict(browser_download_url="https://example.invalid/rjaq"),
                       dict(digest="sha256:" + "e" * 64)):
            with patch.dict(self.latest["assets"][0], change), self.assertRaises(ValueError):
                release.public(TAG, self.state)
        with patch.dict(self.latest, sha=HEAD), self.assertRaisesRegex(ValueError, "Remote tag"):
            release.public(TAG, self.state)
        self.git.side_effect = [REV, "", formula(), formula("e" * 64)]
        with self.assertRaisesRegex(ValueError, "disagree"):
            release.public(TAG, self.state)
        self.command.assert_not_called()

    def archive(self, binary=BINARY, duplicate=None, **changes):
        info = dict(source=REV, tree=TREE, tag=TAG, historical=False, files={ASSET: DIGEST})
        info.update(changes)
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("ci.json", json.dumps(info))
            archive.writestr(ASSET, binary)
            if duplicate:
                with self.assertWarns(UserWarning):
                    archive.writestr(duplicate, b"duplicate")
        self.output.return_value = data.getvalue()
        artifact = dict(id=8, name="release-11-2", expired=False, digest="sha256:" + sha(data.getvalue()))
        self.api.return_value = dict(artifacts=[artifact])
        self.git.side_effect = [REV, "", formula(), TREE]
        return artifact

    def test_candidate_checks_attempt_and_nested_receipt(self):
        self.archive()
        data = release.candidate(self.run_info, self.state)
        self.assertEqual(data["channel"], "candidate")
        self.assertIsNone(data["release"])
        self.assertEqual((self.state / ASSET).read_bytes(), BINARY)
        self.api.assert_called_once_with("actions/runs/11/artifacts?name=release-11-2")
        self.assertEqual(self.output.call_args.args[0][-1], f"repos/{REPO}/actions/artifacts/8/zip")
        (self.state / ASSET).unlink()
        for change in (dict(source=HEAD), dict(tree=BASE), dict(historical=True), dict(tag="v1.2.2"),
                       dict(binary=b"changed"), dict(files={ASSET: "a" * 64}),
                       dict(duplicate=ASSET), dict(duplicate="ci.json")):
            self.archive(**change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                release.candidate(self.run_info, self.state)
        for change in (dict(expired=True), dict(name="release-11-1"), dict(digest="sha256:" + "f" * 64)):
            self.archive().update(change)
            with self.assertRaises(ValueError):
                release.candidate(self.run_info, self.state)
        self.assertFalse((self.state / ASSET).exists())

    def test_reject_unrelated_or_outdated_runs(self):
        for change in (dict(head_repository=dict(full_name="other/fork")), dict(path=".github/workflows/ci.yml"),
                       dict(event="pull_request"), dict(status="in_progress"), dict(conclusion="failure")):
            with self.assertRaises(ValueError):
                release.candidate(dict(self.run_info, **change), self.state)
        for local in ([HEAD], [REV, TAG]):
            self.git.side_effect = local
            with self.assertRaises(ValueError):
                release.candidate(self.run_info, self.state)
        self.api.assert_not_called()
        self.output.assert_not_called()

    def test_scan_prioritizes_latest_and_deduplicates_candidate(self):
        runs = dict(workflow_runs=[dict(self.run_info, head_branch="release/1.2.4")])
        self.remote.side_effect = lambda path: self.latest if path == "releases/latest" else runs
        Path("Formula").mkdir()
        Path("Formula/rjaq.rb").write_text(formula())
        self.assertEqual(refresh.target(self.state), dict(channel="stable", tag=TAG))
        active = release.public(TAG, self.state)
        save(Path("docs") / MANIFEST, active)
        self.repo.side_effect = [REV, "  origin/release/1.2.4", REV, ""]
        self.assertEqual(refresh.target(self.state), dict(channel="candidate", tag="v1.2.4", run=11))
        save(self.state / "candidates" / REV / "complete.json", dict(run=11, digest=DIGEST))
        self.repo.side_effect = [REV]
        self.assertIsNone(refresh.target(self.state))
        self.repo.side_effect = [HEAD]
        with self.assertRaisesRegex(ValueError, "tag moved"):
            refresh.target(self.state)

    def test_existing_open_or_closed_refresh_does_not_restart(self):
        self.enterContext(patch.object(refresh, "require_clean"))
        self.enterContext(patch.object(refresh, "target", return_value=dict(tag=TAG, channel="stable")))
        for state in ("open", "closed"):
            self.remote.return_value = [dict(state=state, html_url="https://example.invalid/test")]
            refresh.scan(self.state, rehearsal=False)
        self.assertFalse(refresh.OUT.exists())
        self.command.assert_not_called()

    def test_candidate_measurements_stay_private(self):
        plan = dict(channel="candidate", run=11, base=BASE, previous=REV, revision=REV, tools={}, survey={},
                    identity=release.identity(TAG, REV, DIGEST))
        save(refresh.PLAN, plan)
        save(refresh.OUT / "private.json", {})
        (refresh.OUT / ASSET).write_bytes(BINARY)
        for name in ("stable.json", "stable.jsonl", "stable-tools.json", "survey.json",
                     "latency/manifest.json", "latency/samples.jsonl"):
            save(refresh.OUT / name, dict(observation=name))
        self.enterContext(patch.object(refresh, "require_clean"))
        self.repo.return_value = BASE
        self.enterContext(patch.object(refresh.snapshot, "previous", return_value=({"cpus": [0]}, None, {})))
        sample = self.enterContext(patch.object(refresh, "sample"))
        with self.assertRaises(ValueError):
            refresh.collect(self.state, "0" * 64)
        approval = sha(refresh.PLAN.read_bytes())
        (refresh.OUT / ASSET).write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            refresh.collect(self.state, approval)
        sample.assert_not_called()
        (refresh.OUT / ASSET).write_bytes(BINARY)
        refresh.collect(self.state, approval)
        sample.assert_called_once()
        cache = self.state / "candidates" / REV
        receipt = refresh.read(cache / "complete.json")
        self.assertEqual(receipt, dict(run=11, digest=refresh.snapshot.sample_digest(cache)))
        self.assertFalse((cache / "private.json").exists())
        self.assertFalse(Path("docs").exists())
        self.remote.assert_not_called()

    def stage(self):
        identity = release.public(TAG, self.state)
        folder = "benchmarks/latency-2026-01-01-" + DIGEST[:12]
        survey = dict(peer_digest="e" * 64)
        plan = dict(channel="stable", rehearsal=False, tag=TAG, base=BASE, previous=REV, revision=REV,
                    tools=dict(sample=refresh.TOOLS), survey=survey, identity=identity)
        save(refresh.PLAN, plan)
        save(refresh.OUT / "private.json", {"local": "private"})
        for name in (*refresh.snapshot.INPUTS, "latency/manifest.json", "latency/samples.jsonl", "survey.json"):
            path = Path(name)
            destination = (Path("docs") / name if name in refresh.snapshot.INPUTS
                           else Path("docs") / folder / path.name)
            source = refresh.OUT / (path.name if name in refresh.snapshot.INPUTS else path)
            data = identity if name == MANIFEST else survey if name == "survey.json" else dict(sample=name)
            save(source, data)
            save(destination, data)
        self.approval = refresh.snapshot.sample_digest(refresh.OUT)
        self.enterContext(patch.object(refresh.snapshot, "previous", return_value=(None, None, {})))
        self.assessment = {"review": []}
        self.enterContext(patch.object(refresh.snapshot, "verify", return_value=(folder, self.assessment)))
        added = {p.as_posix() for p in (Path("docs") / folder).iterdir()}
        self.enterContext(patch.object(refresh.snapshot, "install", return_value=added))
        self.tip = BASE
        self.remote_tip = ""
        self.parents = f"{BASE} {HEAD} {TREE}"
        self.pulls = []
        checks = [dict(context=n, integration_id=15368) for n in ("checks", "core")]
        rules = dict(strict_required_status_checks_policy=True, required_status_checks=checks)
        self.rules = [dict(type="pull_request", parameters={}),
                      dict(type="required_status_checks", parameters=rules)]
        self.tracked = ["README.md", "README.zh-CN.md"]
        for page in self.tracked:
            Path(page).write_text("highlight\n")

        def local(*args):
            if args[0] == "rev-parse":
                return {"HEAD": self.tip, "origin/main": BASE, "--is-shallow-repository": "false",
                        "HEAD^{tree}": TREE}[args[1]]
            if args[:2] == ("diff", "--name-only"):
                return "\n".join(self.tracked)
            if args[0] == "ls-files":
                return "\n".join(sorted(added))
            if args[0] == "ls-remote":
                return self.remote_tip
            if args[0] == "commit":
                self.tip = HEAD
            if args[0] == "show":
                return self.parents
            self.assertIn(args[0], ("commit", "status", "add", "diff", "push", "fetch"))
            return ""

        def github(endpoint, **fields):
            if endpoint == "commits/main":
                return {"sha": BASE}
            if endpoint.startswith("pulls?"):
                self.assertIn("head=" + refresh.merge_queue.OWNER + ":" + refresh.branch(TAG), endpoint)
                return self.pulls
            if endpoint == "rules/branches/main":
                return self.rules
            self.assertEqual(endpoint, "pulls")
            self.assertEqual(fields["base"], "main")
            self.assertEqual(fields["head"], refresh.branch(TAG))
            self.assertNotIn("private", fields["body"])
            pull = dict(html_url="https://example.invalid/test", number=21, state="open", base=dict(sha=BASE),
                        head=dict(sha=HEAD))
            self.pulls.append(pull)
            return pull

        self.repo.side_effect = local
        self.remote.side_effect = github
        self.enterContext(patch.object(release, "public", return_value=identity))
        self.command.reset_mock()
        self.command.side_effect = None
        refresh.render(self.approval)
        return plan

    def test_no_publication_for_stale_or_unreviewed_material(self):
        plan = self.stage()
        for change in (dict(rehearsal=True), dict(channel="candidate"), dict(base=HEAD), dict(identity={})):
            save(refresh.PLAN, dict(plan, **change))
            with self.subTest(change=change), self.assertRaises(ValueError):
                refresh.submit(self.state, self.approval)
        save(refresh.PLAN, plan)
        with self.assertRaises(ValueError):
            refresh.submit(self.state, "0" * 64)
        self.assessment["review"].append("regression")
        with self.assertRaises(ValueError):
            refresh.submit(self.state, self.approval)
        self.assessment["review"].clear()
        self.pulls.append({"state": "closed"})
        with self.assertRaises(ValueError):
            refresh.submit(self.state, self.approval)
        self.pulls.clear()
        save(Path("docs") / MANIFEST, dict(changed=True))
        with self.assertRaises(ValueError):
            refresh.submit(self.state, self.approval)
        self.assertEqual(self.tip, BASE)
        self.assertFalse(self.pulls)

    def test_branch_collision_changed_diff_and_wrong_archive_paths(self):
        self.stage()
        with patch.object(self, "remote_tip", HEAD), self.assertRaises(ValueError):
            refresh.submit(self.state, self.approval)
        Path("README.md").write_text("after review")
        with self.assertRaisesRegex(ValueError, "changed during review"):
            refresh.submit(self.state, self.approval)
        save(refresh.OUT / "added.json", ["outside.py"])
        with self.assertRaisesRegex(ValueError, "archive paths"):
            refresh.check_changes()
        self.assertEqual(self.tip, BASE)
        self.assertFalse(self.pulls)

    def test_unexpected_files_never_reach_the_branch(self):
        self.stage()
        self.tracked.append("other.py")
        Path("other.py").write_text("unexpected")
        with self.assertRaises(ValueError):
            refresh.submit(self.state, self.approval)
        self.assertEqual(self.tip, BASE)
        self.assertFalse(self.pulls)

    def test_staged_files_and_changed_remote_stop_publication(self):
        self.stage()
        original = self.repo.side_effect
        self.repo.side_effect = lambda *args: ("extra" if args[:2] == ("diff", "--cached") else original(*args))
        with self.assertRaisesRegex(ValueError, "staged"):
            refresh.submit(self.state, self.approval)
        self.assertFalse(self.pulls)
        self.repo.side_effect = original
        refresh.submit(self.state, self.approval)
        self.pulls.clear()
        self.tip = BASE
        refs = {"FETCH_HEAD": REV, "FETCH_HEAD^{tree}": TREE}
        self.repo.side_effect = lambda *args: (refs[args[1]] if args[0] == "rev-parse" and args[1] in refs
                                               else original(*args))
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            refresh.resume(self.state, TAG)
        self.assertFalse(self.pulls)
        refs["FETCH_HEAD"] = HEAD
        refresh.resume(self.state, TAG)
        self.assertEqual(len(self.pulls), 1)
        refresh.resume(self.state, TAG)
        self.assertEqual(len(self.pulls), 1)

    def test_publish_and_land_only_the_recorded_tree(self):
        self.stage()
        refresh.submit(self.state, self.approval)
        self.assertEqual(len(self.pulls), 1)
        pushes = [entry.args for entry in self.repo.call_args_list if entry.args[0] == "push"]
        self.assertEqual(pushes, [("push", refresh.merge_queue.REMOTE, "HEAD:refs/heads/" + refresh.branch(TAG))])
        self.assertIn(call(["./scripts/ci.sh", "check"], check=True), self.command.call_args_list)
        self.assertIn(call([sys.executable, "scripts/check-dialect.py"], check=True), self.command.call_args_list)
        for pair in refresh.snapshot.PAIRS:
            self.command.assert_any_call([sys.executable, "scripts/check-readmes.py", "--refresh", *pair], check=True)
        record = refresh.read(self.state / f"submitted-{TAG}.json")
        self.assertEqual((record["head"], record["base"], record["tree"]), (HEAD, BASE, TREE))
        self.assertNotIn("private", json.dumps(record))
        # A clean later checkout must revalidate against the stored receipt alone.
        fresh = self.state.parent / "fresh"
        fresh.mkdir()
        os.chdir(fresh)
        self.tip = BASE
        pull, = self.pulls
        for change in (dict(head=dict(sha=REV)), dict(base=dict(sha=REV)), dict(state="closed")):
            with patch.dict(pull, change), self.assertRaises(ValueError):
                refresh.land(self.state, TAG)
        with patch.object(self, "rules", []), self.assertRaises(ValueError):
            refresh.land(self.state, TAG)
        with patch.object(self, "parents", f"{BASE} {HEAD} {REV}"), self.assertRaises(ValueError):
            refresh.land(self.state, TAG)
        with patch.object(release, "public", return_value={}), self.assertRaisesRegex(ValueError, "release changed"):
            refresh.land(self.state, TAG)
        self.audit.assert_not_called()
        self.audit.side_effect = ValueError("core pending")
        with self.assertRaisesRegex(ValueError, "core pending"):
            refresh.land(self.state, TAG)
        self.merge.assert_not_called()
        self.audit.side_effect = None
        refresh.land(self.state, TAG)
        batch = (21, HEAD, refresh.branch(TAG))
        self.audit.assert_called_with(BASE, {}, batch, before_write=True)
        self.merge.assert_called_once_with(BASE, batch, TREE)


if __name__ == "__main__":
    unittest.main()
