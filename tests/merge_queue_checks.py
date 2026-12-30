"""Offline queue tests using disposable Git repos and simulated GitHub responses."""
from contextlib import redirect_stdout
from io import StringIO
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ci_jobs
import merge_queue as queue


def connection(*values):
    return dict(nodes=list(values), pageInfo=dict(hasNextPage=False))


def issues(*numbers):
    return connection(*(dict(number=n, repository=dict(nameWithOwner=queue.REPO)) for n in numbers))


class Queue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        # Only the generated repository can be contacted. No user Git identity or hooks.
        env = dict(PATH=os.environ["PATH"], HOME=tmp.name, TMPDIR=tmp.name, LC_ALL="C.UTF-8",
                   GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_TERMINAL_PROMPT="0", GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
                   GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.enterContext(patch.multiple(queue, ROOT=self.repo, REMOTE=str(self.repo)))
        self.real_output = subprocess.check_output
        self.enterContext(patch.object(subprocess, "check_output", self.transport))
        self.viewer = queue.OWNER
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Queue tests")
        self.git("config", "user.email", "queue@example.invalid")
        (self.repo / "scripts").mkdir()
        shutil.copyfile(ROOT / "scripts/check-dialect.py", self.repo / "scripts/check-dialect.py")
        self.base = self.commit("src/main.rt", "#![dialect(Rattle)]\n")
        self.git("update-ref", "refs/heads/main", self.base)
        self.data = dict(defaultBranchRef=dict(name="main", target=dict(oid=self.base)))
        self.responses = {
            "actions/workflows/ci.yml": dict(id=71, state="active"),
            "rules/branches/main": [
                dict(type="pull_request", parameters=dict(allowed_merge_methods=["merge"])),
                dict(type="required_status_checks", parameters=dict(
                    strict_required_status_checks_policy=True,
                    required_status_checks=[dict(context=k, integration_id=15368) for k in ("checks", "core")])),
            ],
        }
        self.writes = []
        self.ancestor = self.commit("first", "draft\n", self.base)
        self.a = self.commit("first", "one\n", self.ancestor)
        self.b = self.commit("second", "two\n", self.base)
        self.members = {11: self.a, 22: self.b}
        self.install(11, self.a, issues(41))
        self.install(22, self.b, issues(41, 42))
        source = dict(full_name=queue.REPO)
        self.push = dict(id=1000, run_attempt=1, workflow_id=71, path=".github/workflows/ci.yml",
                         event="push", head_branch="main", head_sha=self.base, repository=source,
                         head_repository=source.copy(), status="completed", conclusion="success")
        self.runs = dict(total_count=1, workflow_runs=[self.push])
        self.responses[f"actions/workflows/71/runs?event=push&branch=main&head_sha={self.base}&per_page=2"] = self.runs
        jobs = deepcopy(self.responses["actions/runs/1011/jobs?filter=latest&per_page=100"])
        self.push_jobs = jobs["jobs"]
        for i, job in enumerate(self.push_jobs):
            job.update(head_sha=self.base, run_id=1000, id=10000+i)
        self.responses["actions/runs/1000/jobs?filter=latest&per_page=100"] = jobs
        self.branch = queue.branch_name(self.base, self.members)
        self.batch = None

    def git(self, *args):
        return queue.git(self.repo, *args)

    def commit(self, path, content, parent=None):
        self.git("read-tree", parent or "--empty")
        (self.repo / path).parent.mkdir(exist_ok=True, parents=True)
        (self.repo / path).write_text(content)
        self.git("add", "--", path)
        parents = ["-p", parent] if parent else []
        return self.git("commit-tree", self.git("write-tree"), *parents, "-m", path)

    def install(self, number, head, linked):
        self.git("update-ref", f"refs/pull/{number}/head", head)
        batch = number == 90
        source = queue.REPO if batch else "contributor/rjaq"
        branch = self.branch if batch else f"topic-{number}"
        run = 1000 + number
        jobs = []
        contexts = []
        for name in ("checks", "core"):
            workflow = dict(databaseId=run, event="pull_request", workflow=dict(databaseId=71))
            suite = dict(app=dict(databaseId=15368), workflowRun=workflow)
            job_id = run*10 + len(jobs)
            contexts.append(dict(name=name, databaseId=job_id, status="COMPLETED",
                                 conclusion="SUCCESS", checkSuite=suite))
            steps = [dict(name=step, status="completed", conclusion="success")
                     for step in ci_jobs.step_names(ci_jobs.STEPS[name])]
            jobs.append(dict(id=job_id, name=name, head_sha=head, status="completed",
                             run_id=run, run_attempt=1, conclusion="success", steps=steps))
        approval = dict(state="APPROVED", author=dict(login=queue.OWNER), commit=dict(oid=head))
        rollup = dict(state="SUCCESS", contexts=connection(*contexts))
        self.data[f"pr{number}"] = dict(
            number=number, state="OPEN", baseRefName="main", headRefName=branch, headRefOid=head,
            headRepository=dict(nameWithOwner=source), isDraft=False, mergeable="MERGEABLE",
            mergeStateStatus="CLEAN" if batch else "BEHIND", reviewDecision=None,
            author=dict(login=queue.OWNER if batch else "contributor"),
            latestOpinionatedReviews=connection() if batch else connection(approval),
            reviewThreads=connection(dict(isResolved=True)), closingIssuesReferences=linked,
            commits=connection(dict(commit=dict(oid=head, statusCheckRollup=rollup))))
        target = dict(number=number, head=dict(sha=head), base=dict(ref="main", sha=self.base))
        self.responses[f"actions/runs/{run}"] = dict(
            id=run, workflow_id=71, run_attempt=1, path=".github/workflows/ci.yml", event="pull_request", head_sha=head,
            head_branch=branch, head_repository=dict(full_name=source), status="completed",
            conclusion="success", pull_requests=[target] if batch else [])
        self.responses[f"actions/runs/{run}/jobs?filter=latest&per_page=100"] = dict(total_count=2, jobs=jobs)

    def transport(self, argv, **kwargs):
        if argv[0] == "git":
            return self.real_output(argv, **kwargs)
        self.assertEqual(argv[:4], ["gh", "api", "--hostname", "github.com"])
        path = argv[4].removeprefix("repos/" + queue.REPO + "/")
        data = json.loads(kwargs.get("input") or "{}")
        if path == "graphql":
            self.assertIn("viewer {login}", data["query"])
            repo = dict(self.data)
            query = data["query"]
            if "queueRef:" in query:
                self.assertIn(f'queueRef:ref(qualifiedName:"refs/heads/{self.branch}")', query)
                tip = self.git("for-each-ref", "--format=%(objectname)", "refs/heads/" + self.branch)
                repo["queueRef"] = dict(target=dict(oid=tip)) if tip else None
            if "pullRequests(headRefName:" in query:
                self.assertIn(f'pullRequests(headRefName:"{self.branch}", states:[OPEN,CLOSED,MERGED]', query)
                matches = [repo["pr90"]] if "pr90" in repo else []
                repo.setdefault("pullRequests", dict(connection(*matches), totalCount=len(matches)))
            return json.dumps(dict(data=dict(viewer=dict(login=self.viewer), repository=repo)))
        if "--method" in argv:
            data["method"] = argv[argv.index("--method") + 1]
        return json.dumps(self.api(path, **data))

    def api(self, path, **kwargs):
        if path == "pulls":
            self.writes.append((path, kwargs))
            self.assertEqual((kwargs["base"], kwargs["head"]), ("main", self.branch))
            self.batch = self.git("rev-parse", "refs/heads/" + self.branch)
            self.install(90, self.batch, issues(41, 42))
            tree = self.git("rev-parse", self.batch + "^{tree}")
            self.merge = self.git("commit-tree", tree, "-p", self.base, "-p", self.batch, "-m", "Test merge")
            self.git("update-ref", "refs/pull/90/merge", self.merge)
            self.responses["git/commits/" + self.merge] = dict(
                parents=[dict(sha=self.base), dict(sha=self.batch)], tree=dict(sha=tree))
            return dict(number=90, head=dict(sha=self.batch), base=dict(sha=self.base), html_url="local")
        if path == "pulls/90/merge":
            self.writes.append((path, kwargs))
            self.assertEqual(kwargs, dict(method="PUT", sha=self.batch, merge_method="merge"))
            return dict(merged=True, sha=self.merge)
        self.assertNotIn("method", kwargs)
        self.assertIn(path, self.responses)
        return self.responses[path]

    def execute(self, command="stage", *, apply=False):
        head = self.printed if command == "recover" else self.batch
        args = SimpleNamespace(command=command, apply=apply, base=self.base, pr=90, head=head,
                               members=[f"{n}@{h}" for n, h in self.members.items()])
        self.output = StringIO()
        with redirect_stdout(self.output):
            if apply:
                queue.run(args)
            else:
                argv = ["merge_queue.py", command, "--base", self.base, *args.members]
                if command == "land":
                    argv += ["--pr", "90", "--head", self.batch]
                elif command == "recover":
                    argv += ["--head", self.printed]
                with patch.object(sys, "argv", argv):
                    queue.main()

    def reject(self, target, key, *values, command="stage"):
        for value in values:
            with self.subTest(key=key, value=value), patch.dict(target, {key: value}):
                before = list(self.writes)
                with self.assertRaises(ValueError):
                    self.execute(command, apply=True)
                self.assertEqual(before, self.writes)

    def test_both_previews_and_one_merge_retain_exact_heads(self):
        self.execute()
        self.assertEqual(self.git("for-each-ref", "refs/heads/queue"), "")
        self.assertFalse(self.writes)
        self.execute(apply=True)
        body = self.writes[0][1]["body"]
        for text in [self.base, self.a, self.b, "Closes #41", "Closes #42"]:
            self.assertEqual(body.count(text), 1)
        self.execute("land")
        self.assertEqual(len(self.writes), 1)
        self.execute("land", apply=True)
        self.assertEqual([p for p, _ in self.writes], ["pulls", "pulls/90/merge"])
        first = self.git("rev-parse", self.batch + "^1")
        self.assertEqual(self.git("show", "-s", "--format=%P", first), f"{self.base} {self.a}")
        self.assertEqual(self.git("show", "-s", "--format=%P", self.batch), f"{first} {self.b}")
        self.assertEqual(self.git("ls-tree", "-r", "--name-only", self.batch).splitlines(),
                         ["first", "second", "src/main.rt"])

    def lose_response(self, command, recorded):
        api = self.api

        def timeout(path, **kwargs):
            if path != "pulls":
                return api(path, **kwargs)
            if recorded:
                api(path, **kwargs)
                self.responses["pulls/90"] = dict(state="open")
            else:
                self.writes.append((path, kwargs))
            raise TimeoutError("lost create response")

        with patch.object(self, "api", timeout), self.assertRaises(TimeoutError):
            self.execute(command, apply=True)
        self.assertEqual(len(self.writes), 1)
        path, body = self.writes.pop()
        self.assertEqual((path, body["method"]), ("pulls", "POST"))
        return path, body

    def interrupt_stage(self, recorded=False):
        request = self.lose_response("stage", recorded)
        prefix = f"Created {self.branch} at "
        # Recovery always takes the first printed SHA, even if the branch moves later.
        self.printed, = (line[len(prefix):] for line in self.output.getvalue().splitlines()
                         if line.startswith(prefix))
        self.assertEqual(self.printed, self.git("rev-parse", "refs/heads/" + self.branch))
        return request

    def check_stage_retries(self, recorded):
        refs = self.git("show-ref")
        reason = "unselected PR #90" if recorded else "batch ref already exists"
        with self.assertRaisesRegex(ValueError, reason):
            self.execute(apply=True)
        self.assertEqual(self.git("show-ref"), refs)
        os.environ["GIT_COMMITTER_DATE"] = "2026-01-01T00:00:01Z"
        other, _ = queue.compose(self.repo, self.base, self.members)
        self.assertNotEqual(other, self.printed)
        self.assertEqual(self.git("rev-parse", other + "^{tree}"),
                         self.git("rev-parse", self.printed + "^{tree}"))
        with self.assertRaises(subprocess.CalledProcessError) as failed:
            self.execute(apply=True)
        self.assertIn("stale info", failed.exception.output)
        self.assertEqual(self.git("show-ref"), refs)
        self.assertFalse(self.writes)

    def test_recover_missing_pr(self):
        request = self.interrupt_stage()
        self.check_stage_retries(False)
        before = self.git("show-ref")
        with patch.object(queue, "run") as run:
            self.execute("recover")
            run.assert_called_once()
            args, = run.call_args.args
            self.assertEqual((args.head, args.apply), (self.printed, False))
            self.assertFalse(hasattr(args, "pr"))
        self.execute("recover")
        self.assertIn("Preview only", self.output.getvalue())
        self.assertFalse(self.writes)
        self.assertEqual(self.git("show-ref"), before)
        branches = self.git("show-ref", "--heads")
        self.execute("recover", apply=True)
        self.assertEqual(self.writes, [request])
        self.assertEqual(self.git("show-ref", "--heads"), branches)

    def test_recover_pending_pr(self):
        self.interrupt_stage(recorded=True)
        self.check_stage_retries(True)
        self.data["pr90"]["commits"]["nodes"][0]["commit"]["statusCheckRollup"] = dict(state="PENDING")
        refs = self.git("show-ref")
        for apply in (False, True):
            self.execute("recover", apply=apply)
            self.assertIn(f"https://github.com/{queue.REPO}/pull/90 (CI: PENDING)", self.output.getvalue())
            self.assertFalse(self.writes)
            self.assertEqual(self.git("show-ref"), refs)

    def test_recover_pending_pr_during_confirmation(self):
        self.interrupt_stage()
        reads, refs = 0, None

        def intercept(argv, **kwargs):
            nonlocal reads, refs
            if "graphql" in argv:
                reads += 1
                if reads == 2:
                    # Another caller opened the PR after the initial lookup.
                    self.install(90, self.printed, issues(41, 42))
                    self.data["pr90"]["commits"]["nodes"][0]["commit"]["statusCheckRollup"] = dict(state="PENDING")
                    refs = self.git("show-ref")
            return self.transport(argv, **kwargs)

        with patch.object(subprocess, "check_output", intercept):
            self.execute("recover", apply=True)
        self.assertIn("/pull/90 (CI: PENDING)", self.output.getvalue())
        self.assertFalse(self.writes)
        self.assertEqual(self.git("show-ref"), refs)

    def test_recover_after_losing_the_second_response(self):
        request = self.interrupt_stage()
        branches = self.git("show-ref", "--heads")
        self.assertEqual(self.lose_response("recover", True), request)
        self.assertEqual(self.git("show-ref", "--heads"), branches)
        refs = self.git("show-ref")
        self.execute("recover", apply=True)
        self.assertIn("/pull/90 (CI: SUCCESS)", self.output.getvalue())
        self.assertFalse(self.writes)
        self.assertEqual(self.git("show-ref"), refs)

    def test_recovery_rejects_untrusted_history(self):
        self.interrupt_stage(recorded=True)
        refs = self.git("show-ref")
        pr = self.data["pr90"]
        self.reject(pr, "state", "CLOSED", "MERGED", command="recover")
        self.reject(pr, "headRefOid", self.b, command="recover")
        self.reject(pr, "closingIssuesReferences", issues(41), command="recover")
        self.reject(pr["author"], "login", "someone-else", command="recover")
        self.reject(pr["headRepository"], "nameWithOwner", "other/rjaq", command="recover")
        self.reject(pr, "baseRefName", "other", command="recover")
        self.reject(pr, "headRefName", "queue/other", command="recover")
        self.reject(self.data, "pullRequests", dict(connection(pr, pr), totalCount=2),
                    dict(connection(), totalCount=0), command="recover")
        self.assertEqual(self.git("show-ref"), refs)

    def test_recovery_needs_complete_history_before_creating(self):
        self.interrupt_stage()
        refs = self.git("show-ref")
        for history in [dict(connection(), totalCount=1),
                        dict(connection(), totalCount=0, pageInfo=dict(hasNextPage=True)), None]:
            with self.subTest(history=history), patch.dict(self.data, pullRequests=history):
                with self.assertRaises((ValueError, TypeError)):
                    self.execute("recover", apply=True)
                self.assertFalse(self.writes)
                self.assertEqual(self.git("show-ref"), refs)

    def test_recovery_checks_inputs_again(self):
        self.interrupt_stage()
        refs = self.git("show-ref")
        self.reject(self.data["defaultBranchRef"]["target"], "oid", self.a, command="recover")
        self.reject(self.data["pr11"], "headRefOid", self.b, command="recover")
        self.reject(self.responses["actions/runs/1011"], "conclusion", "failure", command="recover")
        tree = self.git("rev-parse", self.printed + "^{tree}")
        wrong = self.git("commit-tree", tree, "-p", self.printed + "^1", "-p", self.a, "-m", "Different parent")
        with self.assertRaisesRegex(ValueError, "parents or tree"):
            queue.compose(self.repo, self.base, self.members, wrong)
        self.assertFalse(self.writes)
        self.assertEqual(self.git("show-ref"), refs)

    def test_recovery_rechecks_after_slow_reads(self):
        request = self.interrupt_stage()
        self.git("update-ref", "refs/pull/33/head", self.ancestor)
        self.responses["pulls/33"] = dict(state="closed")
        ref = "refs/heads/" + self.branch
        moved = self.git("commit-tree", self.printed + "^{tree}", "-p", self.printed, "-m", "Same tree")
        changes = {
            "closed": dict(state="CLOSED"),
            "approval": dict(latestOpinionatedReviews=connection()),
            "thread": dict(reviewThreads=connection(dict(isResolved=False))),
            "links": dict(closingIssuesReferences=issues(44)),
        }

        def intercept(argv, **kwargs):
            nonlocal reads, refs
            # Fail before the simulated POST can install PR refs for a later subtest.
            if "--method" in argv:
                self.assertNotIn(f"repos/{queue.REPO}/pulls", argv, "unexpected PR creation")
            reply = self.transport(argv, **kwargs)
            if point in argv:
                reads += 1
                if reads == 2:
                    if change == "move":
                        self.git("update-ref", ref, moved)
                    elif change == "delete":
                        self.git("update-ref", "-d", ref)
                    elif change == "history":
                        self.data["pullRequests"] = dict(connection(), totalCount=1)
                    else:
                        self.data["pr11"].update(changes[change])
                    refs = self.git("show-ref")
            return reply

        for point in ("ls-remote", f"repos/{queue.REPO}/pulls/33"):
            for change in [*changes, "move", "delete", "history"]:
                with self.subTest(point=point, change=change), patch.dict(self.data), patch.dict(self.data["pr11"]):
                    reads, refs = 0, None
                    try:
                        with patch.object(subprocess, "check_output", intercept), self.assertRaises(ValueError):
                            self.execute("recover", apply=True)
                        self.assertEqual(reads, 2)
                        self.assertEqual(self.git("show-ref"), refs)
                        self.assertFalse(self.writes)
                    finally:
                        self.git("update-ref", ref, self.printed)
        self.execute("recover", apply=True)
        self.assertEqual(self.writes, [request])

    def test_recovery_checks_the_create_response(self):
        request = self.interrupt_stage()
        api = self.api

        def changed(path, **kwargs):
            reply = api(path, **kwargs)
            if path == "pulls":
                reply["head"]["sha"] = self.a
            return reply

        with patch.object(self, "api", changed), self.assertRaisesRegex(ValueError, "unexpected batch refs"):
            self.execute("recover", apply=True)
        self.assertEqual(self.writes, [request])
    def test_in_progress_main_allows_staging_only(self):
        core = self.push_jobs[1]
        running = deepcopy(core["steps"][:-1])
        running[3].update(status="in_progress", conclusion=None)
        for step in running[4:]:
            step.update(status="pending", conclusion=None)
        with patch.dict(self.push, status="in_progress", conclusion=None), \
                patch.dict(core, status="in_progress", conclusion=None, steps=running):
            self.reject(core, "head_sha", self.a)
            self.reject(core, "status", "queued", "completed")
            self.reject(core, "run_attempt", 2)
            self.reject(core, "id", self.push_jobs[0]["id"])
            self.reject(running[0], "conclusion", "failure", "skipped")
            self.reject(running[2], "name", ci_jobs.STEPS["checks"][0])
            self.reject(core, "steps", running[:2] + running[3:], running[::-1])
            self.reject(running[4], "status", "in_progress")
            with patch.dict(core, steps=running[:-1]):
                self.execute()
            self.execute(apply=True)
            self.assertIn("/actions/runs/1000", self.writes[0][1]["body"])
            with self.assertRaisesRegex(ValueError, "main push CI"):
                self.execute("land", apply=True)
            self.assertEqual(len(self.writes), 1)
        self.execute("land", apply=True)
        self.assertEqual(len(self.writes), 2)

    def test_main_failure_after_branch_creation_stops_before_opening_pr(self):
        ref = "refs/heads/" + self.branch
        inspect = queue.other_heads

        def fail_after_push(*args):
            inspect(*args)
            if self.git("for-each-ref", ref):
                self.push.update(status="completed", conclusion="failure")

        with patch.dict(self.push), patch.object(queue, "other_heads", fail_after_push), \
                self.assertRaisesRegex(ValueError, "main push CI"):
            self.execute(apply=True)
        staged = self.git("rev-parse", ref)
        self.assertFalse(self.writes)
        with self.assertRaises((ValueError, subprocess.CalledProcessError)):
            self.execute(apply=True)
        self.assertEqual(self.git("rev-parse", ref), staged)
        self.assertFalse(self.writes)

    def test_push_can_finish_during_staging(self):
        original = queue.other_heads
        self.push.update(status="in_progress", conclusion=None)

        def finish(*args):
            original(*args)
            self.push.update(status="completed", conclusion="success")

        with patch.object(queue, "other_heads", finish):
            self.execute(apply=True)
        self.assertEqual([path for path, _ in self.writes], ["pulls"])

    def test_require_current_main_push_before_writing(self):
        for command in ("stage", "land"):
            if command == "land":
                self.execute(apply=True)
            self.reject(self.runs, "total_count", 0, 2, command=command)
            self.reject(self.runs, "workflow_runs", [], [self.push, self.push], command=command)
            self.reject(self.push, "event", "pull_request", "workflow_dispatch", command=command)
            self.reject(self.push, "head_sha", self.a, command=command)
            self.reject(self.push, "head_branch", "topic", command=command)
            self.reject(self.push, "workflow_id", 72, command=command)
            self.reject(self.push, "path", ".github/workflows/release.yml", command=command)
            self.reject(self.push["head_repository"], "full_name", "another/rjaq", command=command)
            self.reject(self.push, "conclusion", "failure", "cancelled", None, command=command)
            self.reject(self.push, "run_attempt", 0, 2, command=command)
            self.reject(self.push_jobs[1]["steps"][3], "conclusion", "skipped", command=command)

    def test_restarted_main_rechecked_before_merge(self):
        self.execute(apply=True)
        inspect = queue.other_heads

        scans = 0

        def rerun(*args):
            nonlocal scans
            inspect(*args)
            scans += 1
            if scans == 1:
                return
            self.push["run_attempt"] = 2
            for job in self.push_jobs:
                job.update(run_attempt=2, id=job["id"] + 100)

        with patch.object(queue, "other_heads", rerun), self.assertRaisesRegex(ValueError, "changed"):
            self.execute("land", apply=True)
        self.assertEqual(len(self.writes), 1)

    def test_unexpected_queue_actor(self):
        self.viewer = "contributor"
        with self.assertRaisesRegex(ValueError, "owner"):
            self.execute(apply=True)
        self.assertFalse(self.writes)

    def test_canonical_members(self):
        a, b = f"11@{self.a}", f"22@{self.b}"
        for values in [[], [a, a], [a, "22@" + self.a], [a, "11@" + self.b], [b[:-1]], ["0@" + self.a],
                       [f"{i}@{i:040x}" for i in range(1, 10)]]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                queue.members(values)

    def test_frozen_head_and_main(self):
        self.reject(self.data["defaultBranchRef"]["target"], "oid", self.a)
        self.reject(self.data["pr11"], "headRefOid", self.b)
        self.git("update-ref", "refs/pull/11/head", self.b)
        with self.assertRaisesRegex(ValueError, "changed during fetch"):
            self.execute(apply=True)
        self.assertFalse(self.writes)

    def test_member_revised_after_composition(self):
        inspect = queue.other_heads

        def advance(*args):
            inspect(*args)
            self.data["pr11"]["headRefOid"] = self.b

        for command in ("stage", "land"):
            if command == "land":
                self.execute(apply=True)
            with patch.dict(self.data["pr11"]), patch.object(queue, "other_heads", advance):
                with self.assertRaisesRegex(ValueError, "changed"):
                    self.execute(command, apply=True)
            self.assertEqual(len(self.writes), 0 if command == "stage" else 1)

    def test_member_changes_during_last_ci_audit(self):
        self.execute(apply=True)
        api = queue.api
        member = self.data["pr11"]

        def during_jobs(path, **kwargs):
            nonlocal reads
            result = api(path, **kwargs)
            if path.startswith("actions/runs/1011/jobs?"):
                reads += 1
                if reads == 2:  # After the last pre-audit GraphQL snapshot.
                    member.update(change)
            return result

        revision = self.commit("first", "revised\n", self.a)
        for change in (dict(headRefOid=revision), dict(reviewThreads=connection(dict(isResolved=False)))):
            reads = 0
            with self.subTest(change=change), patch.dict(member), patch.object(queue, "api", during_jobs):
                with self.assertRaisesRegex(ValueError, "#11"):
                    self.execute("land", apply=True)
                self.assertEqual([path for path, _ in self.writes], ["pulls"])

    def test_rerun_finishes_during_last_pr_audit(self):
        self.execute(apply=True)
        api = queue.api

        def rerun(path, **kwargs):
            nonlocal reads
            result = api(path, **kwargs)
            if path.startswith(f"actions/runs/{1000 + number}/jobs?"):
                reads += 1
                if reads == 2:
                    # A green retry keeps the workflow run ID but replaces the job.
                    check["databaseId"] += 100
            return result

        for number in (11, 90):
            commit = self.data[f"pr{number}"]["commits"]["nodes"][0]["commit"]
            for check in commit["statusCheckRollup"]["contexts"]["nodes"]:
                reads = 0
                with self.subTest(pr=number, job=check["name"]), patch.dict(check), patch.object(queue, "api", rerun):
                    with self.assertRaisesRegex(ValueError, "changed"):
                        self.execute("land", apply=True)
                    self.assertEqual([path for path, _ in self.writes], ["pulls"])

    def test_main_restart_during_last_ci_audit(self):
        self.execute(apply=True)
        api = queue.api
        reads = 0

        def restart(path, **kwargs):
            nonlocal reads
            result = api(path, **kwargs)
            if path.startswith("actions/runs/1000/jobs?"):
                reads += 1
                if reads == 2:
                    self.push["run_attempt"] += 1
                    for job in self.push_jobs:
                        job.update(run_attempt=2, id=job["id"] + 100)
            return result

        with patch.object(queue, "api", restart), self.assertRaisesRegex(ValueError, "changed"):
            self.execute("land", apply=True)
        self.assertEqual([path for path, _ in self.writes], ["pulls"])

    def test_current_review_and_no_unresolved_discussion(self):
        pr = self.data["pr11"]
        self.reject(pr, "state", "CLOSED")
        self.reject(pr, "isDraft", True)
        self.reject(pr, "reviewDecision", "CHANGES_REQUESTED", "REVIEW_REQUIRED")
        self.reject(pr, "mergeable", "CONFLICTING", "UNKNOWN")
        self.reject(pr, "reviewThreads", connection(dict(isResolved=False)))
        self.reject(pr["reviewThreads"]["pageInfo"], "hasNextPage", True)
        reviews = pr["latestOpinionatedReviews"]
        review = reviews["nodes"][0]
        self.reject(review, "state", "DISMISSED", "CHANGES_REQUESTED")
        self.reject(review["author"], "login", "contributor")
        self.reject(review["commit"], "oid", self.b)
        self.reject(reviews, "nodes", [], [review, dict(state="CHANGES_REQUESTED")])

    def test_checks_belong_to_the_reviewed_commit_and_workflow(self):
        commit = self.data["pr11"]["commits"]["nodes"][0]["commit"]
        self.reject(commit, "oid", self.b)
        jobs = commit["statusCheckRollup"]["contexts"]
        one, two = jobs["nodes"]
        self.reject(jobs, "nodes", [one], [one, one], [one, two, two])
        self.reject(one, "conclusion", "SKIPPED", "FAILURE")
        self.reject(one, "databaseId", None, 0, two["databaseId"])
        self.reject(one["checkSuite"]["app"], "databaseId", 7)
        workflow = one["checkSuite"]["workflowRun"]
        self.reject(workflow, "event", "push")
        self.reject(workflow, "databaseId", 1022)
        self.reject(workflow["workflow"], "databaseId", 72)

    def test_stale_or_skipped_actions(self):
        run = self.responses["actions/runs/1011"]
        self.reject(run, "head_sha", self.b)
        self.reject(run, "head_branch", "other")
        self.reject(run["head_repository"], "full_name", "another/rjaq")
        self.reject(run, "pull_requests", [dict(number=22)])
        jobs = self.responses["actions/runs/1011/jobs?filter=latest&per_page=100"]
        self.reject(jobs, "total_count", 3)
        self.reject(jobs["jobs"][0], "steps", [], [dict(status="completed", conclusion="skipped")])
        self.reject(jobs["jobs"][1], "conclusion", "failure")

    def test_every_step_required_in_order_on_latest_complete_attempt(self):
        jobs = self.responses["actions/runs/1011/jobs?filter=latest&per_page=100"]
        workflow = (ROOT / ".github/workflows/ci.yml").read_text()
        for job in jobs["jobs"]:
            commands = ci_jobs.STEPS[job["name"]]
            for name in commands:
                self.assertIn("      - name: " + name + "\n", workflow)
            self.assertIn("      - uses: " + ci_jobs.CHECKOUT.removeprefix("Run "), workflow)
            for field in ("id", "run_id", "run_attempt"):
                with patch.dict(job, {field: 0}), self.assertRaises(ValueError):
                    ci_jobs.verify_jobs(jobs, self.a, 1011, 1)
            steps = job["steps"]
            for i in range(len(steps)):
                for bad in (steps[:i] + steps[i+1:], steps[:i] + [steps[i]] + steps[i:],
                            steps[:i] + [dict(steps[i], conclusion="skipped")] + steps[i+1:]):
                    with patch.dict(job, steps=bad), self.assertRaises(ValueError):
                        ci_jobs.verify_jobs(jobs, self.a, 1011, 1)
            with patch.dict(job, steps=steps[::-1]), self.assertRaises(ValueError):
                ci_jobs.verify_jobs(jobs, self.a, 1011, 1)
        for commands in [(ci_jobs.EARLIER,), (ci_jobs.EARLIER, ci_jobs.STABLE)]:
            steps = [dict(name=n, status="completed", conclusion="success") for n in ci_jobs.step_names(commands)]
            with patch.dict(jobs["jobs"][1], steps=steps):
                ci_jobs.verify_jobs(jobs, self.a, 1011, 1, behind=True)
                with self.assertRaises(ValueError):
                    ci_jobs.verify_jobs(jobs, self.a, 1011, 1)

    def test_recheck_attempt_rules_and_other_heads_before_writing(self):
        self.execute(apply=True)
        run = self.responses["actions/runs/1090"]
        self.reject(run["pull_requests"][0]["base"], "sha", self.b, command="land")
        jobs = self.responses["actions/runs/1090/jobs?filter=latest&per_page=100"]["jobs"]
        inspect = queue.other_heads
        rules = self.responses["rules/branches/main"][1]["parameters"]
        change = None

        def race(*args):
            inspect(*args)
            if change == "attempt":
                run["run_attempt"] = 2
                for job in jobs:
                    job["run_attempt"] = 2
            elif change == "step":
                jobs[1]["steps"][3]["conclusion"] = "skipped"
            elif change == "rules":
                rules["strict_required_status_checks_policy"] = False
            else:
                self.git("update-ref", "refs/pull/33/head", self.ancestor)
                self.responses["pulls/33"] = dict(state="open")

        for change in ("attempt", "step", "rules", "head"):
            with self.subTest(change=change), patch.dict(run), patch.dict(jobs[0]), patch.dict(jobs[1]), \
                    patch.dict(jobs[1]["steps"][3]), patch.dict(rules), patch.object(queue, "other_heads", race):
                with self.assertRaises(ValueError):
                    self.execute("land", apply=True)
                self.assertEqual(len(self.writes), 1)

    def test_conflicting_members_and_workflows_stop_before_staging(self):
        for path, reason in [("first", "conflict"), (".github/workflows/ci.yml", "workflow")]:
            candidate = self.commit(path, "different\n", self.base)
            with self.assertRaisesRegex(ValueError, reason):
                queue.compose(self.repo, self.base, {11: self.a, 22: candidate})
        self.assertFalse(self.writes)

    def test_only_open_unselected_heads_block(self):
        self.git("update-ref", "refs/pull/33/head", self.ancestor)
        self.responses["pulls/33"] = dict(state="open")
        with self.assertRaisesRegex(ValueError, "unselected PR #33"):
            self.execute(apply=True)
        self.assertFalse(self.writes)
        self.responses["pulls/33"]["state"] = "closed"
        self.execute()

    def test_no_duplicate_stage_or_link_drift(self):
        self.execute(apply=True)
        # A closed batch can leave its source ref behind, even at the same SHA.
        self.responses["pulls/90"] = dict(state="closed")
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.execute(apply=True)
        self.reject(self.data["pr90"], "closingIssuesReferences", issues(41), issues(41, 42, 43), command="land")
        self.reject(self.data["pr11"], "closingIssuesReferences", issues(44), command="land")
        self.assertEqual(len(self.writes), 1)

    def test_wrong_test_merge_is_never_landed(self):
        self.execute(apply=True)
        tree = self.git("rev-parse", self.batch + "^{tree}")
        wrong = self.git("rev-parse", self.a + "^{tree}")
        other = self.git("commit-tree", tree, "-p", self.batch, "-m", "Same tree")
        for base, head, candidate in [(self.a, self.batch, tree), (self.base, self.batch, wrong),
                                      (self.base, other, tree)]:
            merge = self.git("commit-tree", candidate, "-p", base, "-p", head, "-m", "Wrong merge")
            self.git("update-ref", "refs/pull/90/merge", merge)
            refs = self.git("show-ref")
            with self.assertRaisesRegex(SystemExit, "test merge"):
                self.execute("land")
            with self.assertRaisesRegex(ValueError, "test merge"):
                self.execute("land", apply=True)
            self.assertEqual(self.git("show-ref"), refs)
        self.assertEqual(len(self.writes), 1)

    def test_integration_requires_strict_rules_and_exact_history(self):
        self.execute(apply=True)
        rules = self.responses["rules/branches/main"]
        self.reject(self.responses, "rules/branches/main", [], rules + [dict(type="required_linear_history")],
                    command="land")
        self.reject(rules[0]["parameters"], "allowed_merge_methods", ["squash"], command="land")
        self.reject(rules[1]["parameters"], "strict_required_status_checks_policy", False, command="land")
        self.reject(self.data["pr90"], "mergeStateStatus", "BEHIND", command="land")
        self.reject(self.data["pr90"]["author"], "login", "contributor", command="land")
        self.reject(self.data["pr90"], "headRefName", "queue/other", command="land")
        self.reject(self.responses["actions/runs/1090"], "pull_requests", [], command="land")
        extra = self.commit("extra", "unexpected\n", self.batch)
        with self.assertRaisesRegex(ValueError, "history"):
            queue.compose(self.repo, self.base, self.members, extra)
        first = self.git("rev-parse", self.batch + "^1")
        altered = self.git("commit-tree", self.git("rev-parse", extra + "^{tree}"),
                           "-p", first, "-p", self.b, "-m", "Wrong tree")
        with self.assertRaisesRegex(ValueError, "parents or tree"):
            queue.compose(self.repo, self.base, self.members, altered)
        self.assertEqual(len(self.writes), 1)


if __name__ == "__main__":
    unittest.main()
