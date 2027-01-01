"""Offline release branch checks. Every gh invocation uses a fake transport."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ci_jobs
import release_branch as branch
from release_ci_checks import spec_changes


BASE, HEAD, OTHER = "a" * 40, "b" * 40, "c" * 40
NAME = "release/1.2.0"
REF = "refs/heads/" + NAME
URL = "repos/Constantine3/rjaq/"
POLICY = "rjaq release freeze"


def connection(items):
    return {"pageInfo": {"hasNextPage": False}, "nodes": items}


def ref(sha):
    return {"target": {"oid": sha}}


def check(name, number):
    return {"name": name, "head_sha": HEAD, "app": {"id": 15368}, "id": number,
            "status": "completed", "conclusion": "success"}


class ReleaseBranch(unittest.TestCase):
    def setUp(self):
        self.calls, self.writes = [], []
        self.entries = [{"name": POLICY, "id": 9}]
        self.policy = dict(branch.ruleset(), id=9, source_type="Repository", source="Constantine3/rjaq")
        self.pr = dict(number=31, state="OPEN", isDraft=False, baseRefName="main", headRefOid=HEAD,
                       headRefName="topic", headRepository={"nameWithOwner": "writer/rjaq"},
                       mergeCommit=None, reviewDecision="APPROVED", author={"login": "writer"},
                       reviewThreads=connection([{"isResolved": True}]),
                       latestOpinionatedReviews=connection([{"state": "APPROVED", "commit": {"oid": HEAD},
                                                            "author": {"login": "reviewer"},
                                                            "authorAssociation": "OWNER"}]))
        self.repo = dict(main=ref(BASE), branch=None, tag=None, release=None,
                         viewerPermission="ADMIN", pullRequest=self.pr)
        self.viewer = "reviewer"
        self.comparison = dict(status="ahead", merge_base_commit={"sha": BASE}, files=[{"filename": "src/main.rt"}])
        self.source = '    println!("rjaq 1.2.0");\n'
        self.formula = ('  url "https://github.com/Constantine3/rjaq/releases/download/v1.2.0/rjaq-linux-x86_64", '
                        'using: :nounzip\n  version "1.2.0"\n  sha256 "' + "d" * 64 + '"\n')
        self.previous = self.formula.replace("1.2.0", "1.1.0")
        self.runs = dict(total_count=2, check_runs=[check("checks", 11), check("core", 12)])
        self.workflow = dict(state="active", id=101)
        self.run = dict(id=201, workflow_id=101, path=".github/workflows/ci.yml", event="pull_request",
                        head_sha=HEAD, head_branch="topic", head_repository={"full_name": "writer/rjaq"},
                        status="completed", conclusion="success", run_attempt=1, pull_requests=[])
        jobs = []
        for name, number in [("checks", 11), ("core", 12)]:
            steps = [dict(name=n, status="completed", conclusion="success")
                     for n in ci_jobs.step_names(ci_jobs.STEPS[name])]
            jobs.append(dict(check(name, number), steps=steps, run_id=201, run_attempt=1))
        self.jobs = dict(total_count=2, jobs=jobs)
        self.created = dict(ref=REF, object={"sha": HEAD})
        self.before_recheck = None
        # Only mock the GitHub transport. Local Git comparisons use the real subprocess module.
        transport = SimpleNamespace(run=self.fake, TimeoutExpired=subprocess.TimeoutExpired)
        self.transport = patch.object(branch, "subprocess", transport)
        self.transport.start()
        self.addCleanup(self.transport.stop)

    def fake(self, argv, *, input, capture_output, timeout):
        self.assertEqual(argv[:5], ["gh", "api", "--hostname", "github.com", "--method"])
        method, endpoint = argv[5:7]
        self.calls.append(endpoint)
        if endpoint == "graphql":
            body = json.loads(input)
            self.assertEqual(method, "POST")
            self.assertTrue(body["query"].strip().startswith("query("))
            self.assertNotIn("mutation", body["query"])
            self.assertEqual(body["variables"], {"branch": REF, "tag": "refs/tags/v1.2.0",
                                                  "version": "v1.2.0", "pr": 31})
            result = {"data": {"viewer": {"login": self.viewer}, "repository": self.repo}}
        elif endpoint == URL + "git/refs":
            self.assertEqual(method, "POST")
            self.writes.append(json.loads(input))
            result = self.created
        else:
            self.assertEqual(method, "GET")
            self.assertFalse(input)
            table = {
                URL + "rulesets?includes_parents=false&per_page=100": self.entries,
                URL + "rulesets/9": self.policy,
                URL + "actions/workflows/ci.yml": self.workflow,
                URL + "actions/jobs/11": self.jobs["jobs"][0],
                URL + "actions/jobs/541": self.jobs["jobs"][0],
                URL + "actions/runs/201": self.run,
                URL + "actions/runs/201/jobs?filter=latest&per_page=100": self.jobs,
                URL + f"compare/{BASE}...{HEAD}?per_page=1": self.comparison,
                URL + f"contents/src/main.rt?ref={HEAD}": self.source,
                URL + f"contents/Formula/rjaq.rb?ref={HEAD}": self.formula,
                URL + f"contents/Formula/rjaq.rb?ref={BASE}": self.previous,
                URL + f"commits/{HEAD}/check-runs?filter=latest&per_page=100": self.runs,
            }
            result = table[endpoint]
            if self.before_recheck and endpoint.endswith("rulesets?includes_parents=false&per_page=100"):
                if self.calls.count(endpoint) == 2:
                    self.before_recheck()
            if isinstance(result, str):
                self.assertIn("Accept: application/vnd.github.raw+json", argv)
                return subprocess.CompletedProcess(argv, 0, result.encode(), b"")
        return subprocess.CompletedProcess(argv, 0, json.dumps(result).encode(), b"")

    def invoke(self, *args, ok=True):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = branch.main(list(args))
        if ok:
            self.assertEqual((status, err.getvalue()), (0, ""))
            return json.loads(out.getvalue())
        self.assertEqual(status, 1)
        self.assertTrue(err.getvalue())
        self.assertEqual((out.getvalue(), self.writes), ("", []))

    def cut(self, *flags, ok=True):
        return self.invoke("cut", NAME, "--sha", HEAD, "--pr", "31", *flags, ok=ok)

    def reject(self, obj, key, *values, flags=()):
        saved = deepcopy(obj[key])
        for val in values:
            with self.subTest(key=key, value=val):
                obj[key] = val
                self.cut("--apply", *flags, ok=False)
        obj[key] = saved

    def test_expected_rules_and_readonly_inspection(self):
        spec = self.invoke("ruleset")
        self.assertFalse(self.calls)
        self.assertEqual((spec["name"], spec["target"], spec["enforcement"], spec["bypass_actors"]),
                         (POLICY, "branch", "active", []))
        self.assertEqual(spec["conditions"], dict(ref_name=dict(include=["refs/heads/release/*"], exclude=[])))
        self.assertEqual([r["type"] for r in spec["rules"]],
                         ["deletion", "non_fast_forward", "pull_request", "required_status_checks"])
        self.assertEqual(spec["rules"][-1]["parameters"], {
            "strict_required_status_checks_policy": True, "do_not_enforce_on_create": True,
            "required_status_checks": [dict(context=name, integration_id=15368)
                                       for name in ["checks", "core", "release"]]})
        self.policy["rules"].reverse()
        self.policy["rules"][0]["parameters"]["required_status_checks"].reverse()
        self.assertEqual(self.invoke("verify")["ruleset_id"], 9)
        self.assertFalse(self.writes)

    def test_missing_or_weaker_rules(self):
        self.reject(self.policy, "enforcement", "disabled", "evaluate")
        self.reject(self.policy, "target", "tag")
        self.reject(self.policy, "source_type", "Organization")
        self.reject(self.policy, "bypass_actors", [{"actor_type": "RepositoryRole", "actor_id": 5}])
        self.reject(self.policy["conditions"]["ref_name"], "include", ["refs/heads/*"], ["refs/heads/main"])
        self.reject(self.policy["conditions"]["ref_name"], "exclude", ["refs/heads/" + NAME])
        rules = self.policy["rules"]
        self.reject(self.policy, "rules", *[rules[:i] + rules[i+1:] for i in range(4)],
                    rules + [{"type": "creation"}], rules + [rules[0]])
        params = self.policy["rules"][-1]["parameters"]
        self.reject(params, "strict_required_status_checks_policy", False, 1)
        self.reject(params, "do_not_enforce_on_create", False)
        expected = params["required_status_checks"]
        self.reject(params, "required_status_checks", expected[:2], expected[:2] + [expected[0]])
        self.reject(params["required_status_checks"][2], "integration_id", -1, 42)
        del self.policy["bypass_actors"]
        self.cut("--apply", ok=False)

    def test_no_ambiguous_or_inherited_policy(self):
        self.entries *= 2
        self.cut("--apply", ok=False)
        self.entries.clear()
        self.cut("--apply", ok=False)

    def test_canonical_name_and_commit_only(self):
        for bad in ["main", "release", "release/v1.2.0", "release/01.2.0", "release/1.02.0",
                    "release/1.2.00", "release/1.2", "release/1.2.0-rc1", "release/1.2.0\n",
                    "release/1.2.0/x", "refs/heads/" + NAME, "refs/tags/v1.2.0", "release/１.2.0"]:
            self.invoke("cut", bad, "--sha", HEAD, "--pr", "31", "--apply", ok=False)
        for bad in ["main", "HEAD", "0" * 40, "1" * 39, HEAD.upper(), "g" * 40, HEAD + "x", HEAD + "\n"]:
            self.invoke("cut", NAME, "--sha", bad, "--pr", "31", "--apply", ok=False)
        with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
            self.cut("--app")
        self.assertFalse(self.calls)

    def test_preview_then_create_exact_new_ref_only(self):
        result = self.cut()
        self.assertEqual((result["action"], result["ref"], result["sha"]), ("preview", REF, HEAD))
        self.assertEqual(result["formula_sha256"], "d" * 64)
        self.assertFalse(self.writes)
        self.assertEqual(self.cut("--apply")["action"], "created")
        self.assertEqual(self.writes, [{"ref": REF, "sha": HEAD}])
        self.assertEqual(self.calls.count("graphql"), 3)

    def test_no_moving_or_recreating_a_tagged_ref(self):
        self.repo["branch"] = ref(HEAD)
        self.assertEqual(self.cut("--apply")["action"], "existing")
        self.assertFalse(self.writes)
        self.reject(self.repo, "branch", ref(OTHER))
        self.reject(self.repo, "tag", ref(HEAD), ref(OTHER))
        self.reject(self.repo, "release", {"tagName": "v1.2.0"})

    def test_merged_tip(self):
        self.pr.update(state="MERGED", headRefOid=OTHER, mergeCommit={"oid": HEAD})
        self.pr["latestOpinionatedReviews"]["nodes"][0]["commit"]["oid"] = OTHER
        self.cut("--apply", ok=False)
        self.repo["main"] = ref(HEAD)
        self.cut("--apply", ok=False)
        self.run.update(event="push", head_branch="main", head_repository={"full_name": branch.REPO})
        self.assertEqual(self.cut()["review"], "approved")
        self.assertFalse(self.writes)

    def test_revisions_reviews_and_unresolved_threads(self):
        self.reject(self.pr, "state", "CLOSED")
        self.reject(self.pr, "baseRefName", "another")
        self.reject(self.pr, "isDraft", True)
        self.reject(self.pr, "headRefOid", OTHER)
        self.reject(self.pr, "reviewDecision", "CHANGES_REQUESTED", "REVIEW_REQUIRED")
        self.reject(self.pr["reviewThreads"], "nodes", [{"isResolved": False}])
        self.reject(self.pr["reviewThreads"]["pageInfo"], "hasNextPage", True)
        self.reject(self.pr["latestOpinionatedReviews"]["pageInfo"], "hasNextPage", True)
        review = self.pr["latestOpinionatedReviews"]["nodes"][0]
        self.reject(review, "state", "CHANGES_REQUESTED", "DISMISSED", "COMMENTED")
        self.reject(review["commit"], "oid", OTHER)
        self.reject(review["author"], "login", "writer")
        self.reject(review, "authorAssociation", "NONE")
        self.reject(self.comparison, "status", "behind", "diverged")
        self.reject(self.comparison, "files", [], [{"filename": "examples/ai/trace-latest.jq"}],
                    [{"filename": "docs/new.md", "previous_filename": ".github/workflows/ci.yml"}],
                    [{"filename": "MODULE.bazel.lock"}], [{"filename": "src/main.rt"}] * 300)
        self.reject(vars(self), "previous", self.previous + "  test do\n  end\n")
        self.reject(self.comparison["merge_base_commit"], "sha", OTHER)

    def test_candidate_spec_changes(self):
        args = SimpleNamespace(branch=NAME, sha=HEAD, pr=31, apply=True, maintainer_reviewed=False)
        for expected, (git, base, candidate) in zip(("M", "A", "R100"), spec_changes(), strict=True):
            status, *paths = git("diff", "--name-status", "-M100%", base, candidate).split("\t")
            self.assertEqual(status, expected)
            file = {"filename": paths[-1]}
            if status == "R100":
                file["previous_filename"] = paths[0]
            self.comparison["files"] = [file]
            with self.subTest(file=file):
                with self.assertRaisesRegex(ValueError, r"frozen file in candidate: specs/"):
                    branch.cut(args)
        self.assertFalse(self.writes)

    def test_maintainer_attestation_is_explicit_and_narrow(self):
        self.pr.update(reviewDecision=None, latestOpinionatedReviews=connection([]))
        flags = ("--maintainer-reviewed",)
        self.cut("--apply", ok=False)
        self.cut("--apply", *flags, ok=False)
        self.viewer = "writer"
        self.reject(self.repo, "viewerPermission", "READ", "WRITE", flags=flags)
        self.reject(self.pr, "reviewDecision", "REVIEW_REQUIRED", flags=flags)
        self.reject(self.pr["latestOpinionatedReviews"], "nodes", [{"state": "CHANGES_REQUESTED"}], flags=flags)
        self.reject(self.pr["reviewThreads"], "nodes", [{"isResolved": False}], flags=flags)
        self.assertEqual(self.cut(*flags)["review"], "maintainer-attested")
        self.assertFalse(self.writes)

    def test_metadata_is_pinned_to_candidate(self):
        self.reject(vars(self), "source", "", self.source * 2, self.source.replace("1.2.0", "1.2.1"))
        f = self.formula
        self.reject(vars(self), "formula", "", f + f, f.replace("d" * 64, "x" * 64), f.replace("d" * 64, "0" * 64),
                    f.replace("v1.2.0", "v1.2.1"), f.replace('version "1.2.0"', 'version "1.2.1"'))

    def test_required_actions_checks(self):
        for run in self.runs["check_runs"]:
            self.reject(run, "head_sha", OTHER)
            self.reject(run["app"], "id", 1, 15368.0)
            self.reject(run, "status", "in_progress")
            self.reject(run, "conclusion", "failure", "cancelled", "skipped", "neutral", None)
        self.reject(self.runs, "total_count", 101, 2.0)
        self.reject(self.runs["check_runs"][1], "id", 11, 12.0, 0)
        self.reject(self.runs["check_runs"][1], "name", "checks", "unrelated")
        self.runs["check_runs"].append(check("release", 13))
        self.runs["total_count"] = 3
        self.reject(self.runs["check_runs"][2], "conclusion", "failure")
        self.assertEqual(self.cut()["check_ids"], [11, 12, 13])

    def test_only_complete_candidate_runs_from_ci_workflow(self):
        self.reject(self.workflow, "state", "disabled_manually")
        self.reject(self.run, "path", ".github/workflows/other.yml")
        self.reject(self.run, "event", "push", "workflow_dispatch")
        self.reject(self.run, "head_sha", OTHER)
        self.reject(self.run, "head_branch", "another")
        self.reject(self.run, "workflow_id", 123)
        self.reject(self.run, "run_attempt", 2)
        self.reject(self.run["head_repository"], "full_name", "someone/fork")
        self.reject(self.jobs, "total_count", 3)
        core = self.jobs["jobs"][1]
        self.reject(core, "run_id", 202)
        self.reject(core, "id", 56)
        self.reject(core, "steps", core["steps"][:-1])
        self.reject(core["steps"][2], "conclusion", "skipped")
        target = dict(number=31, head=dict(sha=HEAD), base=dict(ref="main", sha=BASE))
        self.run["pull_requests"] = [target]
        self.assertEqual(self.cut()["action"], "preview")
        self.reject(target["base"], "sha", OTHER)

    def test_drift_between_observation_and_creation(self):
        for field, value in [("main", ref(OTHER)), ("tag", ref(OTHER)), ("branch", ref(HEAD))]:
            self.calls.clear()
            self.before_recheck = lambda: self.repo.update({field: value})
            self.cut("--apply", ok=False)
            self.repo[field] = ref(BASE) if field == "main" else None
        self.calls.clear()
        self.before_recheck = lambda: self.runs["check_runs"][0].update(id=541)
        self.cut("--apply", ok=False)
        self.calls.clear()
        self.before_recheck = lambda: self.pr.update(headRefOid=OTHER)
        self.cut("--apply", ok=False)

    def test_policy_and_review_drift_stop_creation(self):
        self.before_recheck = lambda: self.pr["reviewThreads"]["nodes"][0].update(isResolved=False)
        self.cut("--apply", ok=False)
        self.calls.clear()
        self.pr["reviewThreads"]["nodes"][0]["isResolved"] = True
        self.before_recheck = lambda: self.policy.update(enforcement="disabled")
        self.cut("--apply", ok=False)

    def test_unexpected_creation_receipt_never_triggers_repair(self):
        self.created["object"]["sha"] = OTHER
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = branch.main(["cut", NAME, "--sha", HEAD, "--pr", "31", "--apply"])
        self.assertEqual(status, 1)
        self.assertIn("unexpected creation response", err.getvalue())
        self.assertFalse(out.getvalue())
        self.assertEqual(self.writes, [{"ref": REF, "sha": HEAD}])

    def test_transport_failure_stops_without_writing(self):
        with patch.object(branch.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, b"", b"denied")):
            self.cut("--apply", ok=False)


if __name__ == "__main__":
    unittest.main()
