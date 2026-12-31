#!/usr/bin/env python3
"""Stage, recover or land a reviewed batch as one ordinary, fully tested pull request."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

import changelog_merge
from ci_jobs import STEPS, step_names, verify_jobs

REPO = "Constantine3/rjaq"
REMOTE = f"https://github.com/{REPO}.git"
OWNER = REPO.split("/")[0]
ACTIONS = 15368
CHECKS = {"checks", "core"}
ROOT = Path(__file__).resolve().parents[1]
FIELDS = """
number state baseRefName headRefOid headRefName isDraft author {login} headRepository {nameWithOwner}
mergeable mergeStateStatus reviewDecision
latestOpinionatedReviews(first:100) {pageInfo {hasNextPage} nodes {state author {login} commit {oid}}}
reviewThreads(first:100) {pageInfo {hasNextPage} nodes {isResolved}}
closingIssuesReferences(first:50) {pageInfo {hasNextPage} nodes {number repository {nameWithOwner}}}
commits(last:1) {nodes {commit {oid statusCheckRollup {state contexts(first:100) {
  pageInfo {hasNextPage} nodes { ... on CheckRun { name databaseId status conclusion checkSuite {
    app {databaseId} workflowRun {databaseId event workflow {databaseId}}
  }}}
}}}}}
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def api(path, **data):
    url = "graphql" if path == "graphql" else f"repos/{REPO}/{path}"
    args = ["gh", "api", "--hostname", "github.com", url]
    if data:
        args.extend(["--method", data.pop("method", "POST"), "--input", "-"])
    raw = subprocess.check_output(args, text=True, input=json.dumps(data) if data else None)
    reply = json.loads(raw)
    if path == "graphql":
        require(not reply.get("errors"), "incomplete GraphQL result")
        require(reply["data"]["viewer"]["login"] == OWNER, "run the queue as the repository owner")
        return reply["data"]["repository"]
    return reply


def sha(value):
    require(re.fullmatch("[0-9a-f]{40}", value), "use full lowercase commit IDs")
    return value


def members(values):
    result = {}
    for value in values:
        number, _, head = value.partition("@")
        require(re.fullmatch("[1-9][0-9]*", number), "use NUMBER@HEAD for each PR")
        require(int(number) not in result and head not in result.values(), "duplicate PR or head")
        result[int(number)] = sha(head)
    require(1 <= len(result) <= 8, "select one to eight distinct PRs")
    return result


def nodes(connection):
    require(connection["pageInfo"]["hasNextPage"] is False, "truncated review or check list")
    return connection["nodes"]


def closing_issues(pr):
    return sorted(i["number"] for i in nodes(pr["closingIssuesReferences"])
                  if i["repository"]["nameWithOwner"] == REPO)


def validate(pr, head, workflow, branch=None):
    label = f"#{pr['number']}"
    require(pr["state"] == "OPEN" and pr["isDraft"] is False and pr["baseRefName"] == "main"
            and pr["headRefOid"] == head, f"{label} changed or closed")
    require(pr["mergeable"] == "MERGEABLE" and pr["reviewDecision"] in (None, "APPROVED"),
            f"{label} has a conflict, pending merge calculation or outstanding review")
    require(all(t["isResolved"] is True for t in nodes(pr["reviewThreads"])), f"{label} has open threads")
    opinions = nodes(pr["latestOpinionatedReviews"])
    require(all(r["state"] != "CHANGES_REQUESTED" for r in opinions), f"{label} needs changes")
    if branch:
        require(pr["headRepository"]["nameWithOwner"] == REPO and pr["headRefName"] == branch
                and pr["author"]["login"] == OWNER and pr["mergeStateStatus"] == "CLEAN",
                f"{label} is not the expected up-to-date integration PR")
    else:
        require(pr["mergeStateStatus"] in ("CLEAN", "BEHIND")
                and any(r["author"]["login"] == OWNER and r["state"] == "APPROVED"
                        and r["commit"]["oid"] == head for r in opinions),
                f"{label} needs a current maintainer approval and passing checks")
    commit, = pr["commits"]["nodes"]
    rollup = commit["commit"]["statusCheckRollup"]
    require(commit["commit"]["oid"] == head and rollup and rollup["state"] == "SUCCESS",
            f"{label} needs a successful check rollup on the specified head")
    jobs = [job for job in nodes(rollup["contexts"]) if job.get("name") in CHECKS]
    require(len(jobs) == len(CHECKS) and {job["name"] for job in jobs} == CHECKS,
            f"{label} needs one checks and one core result")
    runs = set()
    for job in jobs:
        suite = job["checkSuite"]
        run = suite["workflowRun"]
        require(job["status"] == "COMPLETED" and job["conclusion"] == "SUCCESS"
                and suite["app"]["databaseId"] == ACTIONS and run["event"] == "pull_request"
                and run["workflow"]["databaseId"] == workflow, f"{label} invalid CI result")
        runs.add(run["databaseId"])
    require(len(runs) == 1, f"{label} mixed workflow results")
    return runs.pop(), closing_issues(pr)


def check_ids(pr):
    # A rerun can replace one check without changing the workflow run ID.
    commit, = pr["commits"]["nodes"]
    jobs = nodes(commit["commit"]["statusCheckRollup"]["contexts"])
    return {job["name"]: job.get("databaseId") for job in jobs if job.get("name") in CHECKS}


def check_workflow(pr, run_id, workflow, base):
    run = api(f"actions/runs/{run_id}")
    number = pr["number"]
    require(run["id"] == run_id and run["workflow_id"] == workflow and run["path"] == ".github/workflows/ci.yml"
            and run["event"] == "pull_request" and run["head_sha"] == pr["headRefOid"]
            and run["head_branch"] == pr["headRefName"]
            and run["head_repository"]["full_name"] == pr["headRepository"]["nameWithOwner"]
            and run["status"] == "completed" and run["conclusion"] == "success",
            f"#{number} workflow is stale or unrelated")
    # GitHub omits pull_requests for fork runs. Match the fork and branch above too.
    if run["pull_requests"] or pr["headRepository"]["nameWithOwner"] == REPO:
        require(any(p["number"] == number and p["head"]["sha"] == pr["headRefOid"]
                    and p["base"]["ref"] == "main" and (not base or p["base"]["sha"] == base)
                    for p in run["pull_requests"]),
                f"#{number} unexpected workflow target")
    jobs = api(f"actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    ids = verify_jobs(jobs, pr["headRefOid"], run_id, run["run_attempt"], behind=pr["mergeStateStatus"] == "BEHIND")
    require(check_ids(pr) == ids, f"#{number} check jobs changed during CI audit")
    return run["run_attempt"], ids


def check_main_push(base, workflow, *, staging):
    """Overlap testing with the previous push, but finish both before landing."""
    runs = api(f"actions/workflows/{workflow}/runs?event=push&branch=main&head_sha={base}&per_page=2")
    require(runs["total_count"] == len(runs["workflow_runs"]) == 1, "missing or ambiguous main push CI")
    run, = runs["workflow_runs"]
    run_id, attempt = run["id"], run["run_attempt"]
    require(type(run_id) is int and run_id > 0 and type(attempt) is int and attempt > 0
            and run["repository"]["full_name"] == run["head_repository"]["full_name"] == REPO
            and run["workflow_id"] == workflow and run["path"] == ".github/workflows/ci.yml"
            and run["event"] == "push" and run["head_branch"] == "main" and run["head_sha"] == base,
            "main push CI does not match the base")
    active = staging and run["status"] == "in_progress" and run["conclusion"] is None
    require(active or (run["status"] == "completed" and run["conclusion"] == "success"),
            f"main push CI {run_id} must pass before landing")
    jobs = api(f"actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    if not active:
        return run_id, attempt, verify_jobs(jobs, base, run_id, attempt)

    # Running jobs do not have a final step list yet. This path can only stage.
    require(jobs["total_count"] == len(jobs["jobs"]) == len(CHECKS)
            and {j["name"] for j in jobs["jobs"]} == CHECKS, "wait for both main jobs")
    ids = {}
    for job in jobs["jobs"]:
        require(job["head_sha"] == base and job["run_id"] == run_id and job["run_attempt"] == attempt
                and type(job["id"]) is int and job["id"] > 0 and job["id"] not in ids.values()
                and (job["status"], job["conclusion"]) in (("in_progress", None), ("completed", "success"))
                and job["steps"] and all((s["status"], s["conclusion"]) in
                                         (("pending", None), ("in_progress", None), ("completed", "success"))
                                         for s in job["steps"]),
                f"check the current main push job {job['name']}")
        # Setup may precede registration of the post-checkout and final cleanup steps.
        expected = step_names(STEPS[job["name"]])
        names = tuple(s["name"] for s in job["steps"])
        if job["status"] == "completed":
            require(names == expected and all(s["status"] == "completed" for s in job["steps"]),
                    "incomplete main job")
        else:
            require(names in (expected, expected[:-1], expected[:-2]), "unexpected main job steps")
            phases = [s["status"] for s in job["steps"]]
            order = ("completed", "in_progress", "pending")
            require(phases.count("in_progress") <= 1 and phases == sorted(phases, key=order.index),
                    "unexpected main job progress")
        ids[job["name"]] = job["id"]
    return run_id, attempt, ids


def pull_state(base, selection, batch, workflow, queue=None):
    expected = dict(selection)
    if batch:
        number, head, branch = batch
        require(number not in selection, "batch cannot contain itself")
        expected[number] = sha(head)
    query = 'query { viewer {login} repository(owner:"Constantine3", name:"rjaq") { defaultBranchRef { name target {oid} } '
    query += " ".join(f"pr{n}:pullRequest(number:{n}) {{ {FIELDS} }}" for n in expected)
    if queue:
        # Read all PR states alongside the member reviews. A closed PR also blocks creation.
        branch, staged = queue
        query += f' queueRef:ref(qualifiedName:"refs/heads/{branch}") {{ target {{oid}} }}'
        query += f' pullRequests(headRefName:"{branch}", states:[OPEN,CLOSED,MERGED], first:2) '
        query += '{ totalCount pageInfo {hasNextPage} nodes { ' + FIELDS + ' } }'
    data = api("graphql", query=query + " } }")
    if queue:
        tip = data["queueRef"]
        require(tip and tip["target"]["oid"] == staged, "missing or changed queue branch")
    ref = data["defaultBranchRef"]
    require(ref["name"] == "main" and ref["target"]["oid"] == base, "main moved, stage a new batch")
    observed = {}
    for n, head in expected.items():
        pr = data[f"pr{n}"]
        require(pr and pr["number"] == n, f"missing PR #{n}")
        observed[n] = validate(pr, head, workflow, None if n in selection else branch)
    if batch:
        closing = {i for n in selection for i in observed[n][1]}
        require(set(observed[number][1]) == closing, "integration PR closing issues changed")
    return data, observed


def state(base, selection, batch=None, *, before_write=False, queue=None, check_history=None):
    workflow = api("actions/workflows/ci.yml")
    require(workflow["state"] == "active", "ci.yml is not active")
    data, observed = pull_state(base, selection, batch, workflow["id"], queue)
    latest = data
    with ThreadPoolExecutor(max_workers=4) as pool:
        audits = {n: pool.submit(check_workflow, data[f"pr{n}"], observed[n][0], workflow["id"],
                                None if n in selection else base)
                  for n in observed}
        push = pool.submit(check_main_push, base, workflow["id"], staging=batch is None)
        ready = {n: observed[n] + (audit.result(),) for n, audit in audits.items()}
        verified_push = push.result()
        if before_write:
            # Inspect Git refs and ancestor PRs before the final member and history read.
            if check_history and check_history(data["pullRequests"]):
                return ready, verified_push, data["pullRequests"]
            # A member can change or the base CI can restart during the Actions requests.
            final_push = pool.submit(check_main_push, base, workflow["id"], staging=batch is None)
            latest, current = pull_state(base, selection, batch, workflow["id"], queue)
            require(not queue or latest["pullRequests"] == data["pullRequests"],
                    "queue PR history changed during recovery")
            require(current == observed and final_push.result() == verified_push
                    and all(check_ids(latest[f"pr{n}"]) == check_ids(data[f"pr{n}"]) for n in observed)
                    and all(latest[f"pr{n}"][key] == data[f"pr{n}"][key] for n in observed
                            for key in ("headRepository", "headRefName", "mergeStateStatus")),
                    "main push, PR source, run or closing issues changed during CI audit")
    return ready, verified_push, latest["pullRequests"] if queue else None


def strict_main(rules):
    require(all(r["type"] != "required_linear_history" for r in rules), "linear history forbids batches")
    for rule in rules:
        if rule["type"] == "pull_request":
            require("merge" in rule["parameters"].get("allowed_merge_methods", ["merge"]),
                    "merge commits must be enabled")
    checks = {c["context"] for rule in rules if rule["type"] == "required_status_checks"
              and rule["parameters"]["strict_required_status_checks_policy"] is True
              for c in rule["parameters"]["required_status_checks"] if c.get("integration_id") == ACTIONS}
    require(CHECKS <= checks and any(r["type"] == "pull_request" for r in rules),
            "main must require a PR and up-to-date checks and core from GitHub Actions")


def git(folder, *args):
    return subprocess.check_output(["git", *args], cwd=folder, text=True).strip()


def check_source(repo, tree):
    # Check the exact merged sources with the trusted checkout's dialect guard.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive = root / "source.tar"
        git(repo, "archive", "-o", archive, tree, "--", "src")
        with tarfile.open(archive) as tar:
            require(all(f.isfile() or f.isdir() for f in tar), "unexpected source link")
            tar.extractall(root, filter="data")
        (root / "scripts").mkdir()
        shutil.copyfile(ROOT / "scripts/check-dialect.py", root / "scripts/check-dialect.py")
        subprocess.run([sys.executable, "-I", "scripts/check-dialect.py"], cwd=root, check=True)


def git_bytes(repo, *args, data=None):
    return subprocess.check_output(["git", *args], cwd=repo, input=data)


def paired_tree(repo, current, head, conflict, number):
    tree, *paths = conflict.removesuffix("\0").split("\0")
    names = (*changelog_merge.PAGES, changelog_merge.REVIEW)
    require(sorted(paths) == sorted(names), f"expected only the three paired changelog conflicts, got {paths!r}")
    bases = git(repo, "merge-base", "--all", current, head).splitlines()
    require(len(bases) == 1, "expected exactly one merge base for paired changelogs")

    def snapshot(commit):
        files = {}
        for row in git(repo, "ls-tree", commit, "--", *names).splitlines():
            mode, kind, oid, name = row.split()
            require(kind == "blob" and mode in ("100644", "100755"), f"{name} must be a regular file")
            files[name] = mode, git_bytes(repo, "cat-file", "blob", sha(oid))
        return files

    # Read only Git blobs. Link checks and the resolver use the trusted checkout.
    base, left, right = map(snapshot, (bases[0], current, head))
    with chdir(ROOT):
        files, diff = changelog_merge.propose([base], left, right)

    # Retain Git's clean merges, including subtrees and arbitrary path bytes.
    # Rebuild only the root tree, without an index, checkout or content filters.
    entries = {}
    for row in git_bytes(repo, "ls-tree", "-z", sha(tree)).removesuffix(b"\0").split(b"\0"):
        meta, name = row.split(b"\t", 1)
        entries[name] = meta
    blobs = {}
    for name in names:
        mode, data = files[name]
        prefix = f"{mode} blob ".encode()
        require(entries.get(name.encode(), b"").startswith(prefix), f"unexpected conflicted entry for {name}")
        oid = sha(git_bytes(repo, "hash-object", "-w", "--stdin", data=data).decode().strip())
        entries[name.encode()] = prefix + oid.encode()
        blobs[name] = oid
    root = b"".join(meta + b"\t" + name + b"\0" for name, meta in entries.items())
    candidate = sha(git_bytes(repo, "mktree", "-z", data=root).decode().strip())
    if number is not None:
        print(f"#{number} paired changelogs against {bases[0]}")
        print(diff, end="")
        for name, oid in blobs.items():
            print(f"{oid} {name}")
        print(f"#{number} candidate tree {candidate}")
    return candidate


def merge_step(repo, current, head, *, paired=False, preview=None):
    """Rebuild a single tree. Pass a PR number as preview to show a proposal."""
    flags = ("--name-only", "-z", "--no-messages") if paired else ()
    try:
        return sha(git(repo, "merge-tree", "--write-tree", *flags, current, head).removesuffix("\0"))
    except subprocess.CalledProcessError as exc:
        if not paired or exc.returncode != 1:
            raise ValueError(f"merge conflict\n{exc.output}") from exc
        return paired_tree(repo, current, head, exc.output, preview)


def compose(repo, base, selection, staged=None, *, paired=False):
    if paired:
        # A successful merge after another member can hide a conflict with main.
        # Check every head independently before making even the first proposal.
        for number, head in selection.items():
            try:
                merge_step(repo, base, head)
            except ValueError as exc:
                raise ValueError(f"#{number} conflicts with main, update that PR first") from exc
    current = base
    merges = []
    if staged:
        merges = git(repo, "rev-list", "--first-parent", "--reverse", f"{base}..{staged}").split()
        require(len(merges) == len(selection), "unexpected integration history")
    results = {}
    for index, (number, head) in enumerate(selection.items()):
        try:
            tree = merge_step(repo, current, head, paired=paired, preview=number)
        except ValueError as exc:
            raise ValueError(f"#{number} {exc}") from exc
        require(tree != git(repo, "rev-parse", f"{current}^{{tree}}"), f"#{number} made no change")
        require(not git(repo, "diff", "--name-only", current, tree, "--", ".github/workflows"),
                "review and land workflow changes separately")
        git(repo, "diff", "--check", current, tree)
        check_source(repo, tree)
        if staged:
            commit = merges[index]
            require(git(repo, "show", "-s", "--format=%P %T", commit) == f"{current} {head} {tree}",
                    f"#{number} integration parents or tree differ")
        else:
            commit = git(repo, "commit-tree", tree, "-p", current, "-p", head,
                         "-m", f"Merge #{number} into the reviewed batch")
        results[number] = tree
        current = commit
    return current, results


def paired_confirmation(base, selection, trees):
    # Temporary merge commits carry timestamps. Review their trees and inputs instead.
    manifest = [base, list(selection.items()), [trees[n] for n in selection]]
    return hashlib.sha256(json.dumps(manifest).encode()).hexdigest()


def branch_name(base, selection):
    manifest = [base, *selection.items()]
    key = hashlib.sha256(json.dumps(manifest).encode()).hexdigest()[:20]
    return f"queue/{key}"


def description(base, selection, trees, results, push):
    lines = ["## Summary", "", "Test these approved PRs together against " + base + ".",
             "Use a merge commit to retain the reviewed heads. If a head or main moves, rebuild the batch.",
             "", "## Evidence", "",
             f"[Main push CI](https://github.com/{REPO}/actions/runs/{push[0]}) at staging, attempt {push[1]}.",
             "Both the main push and this combination must pass before landing.", "",
             "| PR | Reviewed head | Combined tree so far | Checks |",
             "|---|---|---|---|"]
    for n, head in selection.items():
        run = results[n][0]
        lines.append(f"| #{n} | {head} | {trees[n]} | [CI](https://github.com/{REPO}/actions/runs/{run}) |")
    issues = sorted({i for result in results.values() for i in result[1]})
    lines.extend(["", *[f"Closes #{i}" for i in issues], "", "## Checks", "",
                  "- [x] Verified each member's approval, discussion status and required jobs.",
                  "- [x] Ran the native dialect check on every combined source tree.",
                  "- [ ] Confirm the combined checks and core results before merging.",
                  "", "The individual PRs document their language reviews, tests and changelog decisions.",
                  "This batch introduces no additional code changes."])
    return "\n".join(lines)


def fetch(repo, base, selection, batch, recovery=None):
    git(repo, "init", "-q", "--bare")
    for field in ("user.name", "user.email"):
        git(repo, "config", field, git(ROOT, "config", "--get", field))
    refs = {**{f"pull/{n}/head": h for n, h in selection.items()}, "heads/main": base}
    if recovery:
        branch, head = recovery
        refs[f"heads/{branch}"] = head
    if batch:
        refs[f"pull/{batch[0]}/head"] = batch[1]
    refspecs = [f"refs/{k}:refs/queue/{k}" for k in refs]
    if batch:
        refspecs.append(f"refs/pull/{batch[0]}/merge:refs/queue/test-merge")
    git(repo, "fetch", "--no-tags", "--quiet", REMOTE, *refspecs)
    for key, expected in refs.items():
        require(git(repo, "rev-parse", f"refs/queue/{key}") == expected, f"{key} changed during fetch")


def other_heads(repo, base, selection, staged, batch, queue=None):
    # A merge can indirectly close another open PR if its entire head is reachable.
    paths = ["refs/pull/*/head"]
    if queue:
        paths.extend(["refs/heads/main", "refs/heads/" + queue])
    listing = git(repo, "ls-remote", "--refs", REMOTE, *paths)
    refs = {ref: oid for oid, ref in map(str.split, listing.splitlines())}
    if queue:
        require(refs.pop("refs/heads/main") == base and refs.pop("refs/heads/" + queue) == staged
                and all(refs[f"refs/pull/{n}/head"] == h for n, h in selection.items()),
                "main, queue or member changed during recovery")
        # Do not create a second PR if the Git refs and API disagree.
        expected = {f"refs/pull/{batch[0]}/head"} if batch else set()
        require({ref for ref, oid in refs.items() if oid == staged} == expected,
                "queue PR refs disagree with the API")
    new = set(git(repo, "rev-list", f"{base}..{staged}").split())
    for ref, oid in refs.items():
        number = int(ref.split("/")[2])
        if oid in new and number not in selection and (not batch or number != batch[0]):
            # refs/pull also includes closed PRs.
            require(api(f"pulls/{number}")["state"] == "closed",
                    f"batch would also merge unselected PR #{number}")


def find_staged_pr(repo, base, selection, branch, head, ready, result):
    matches = nodes(result)
    require(isinstance(matches, list) and type(result["totalCount"]) is int
            and len(matches) == result["totalCount"] <= 1,
            "ambiguous or incomplete queue PR history")
    if not matches:
        other_heads(repo, base, selection, head, None, branch)
        return False
    pr, = matches
    number = pr["number"]
    require(type(number) is int and number > 0 and number not in selection and pr["state"] == "OPEN"
            and pr["author"]["login"] == OWNER and pr["headRepository"]["nameWithOwner"] == REPO
            and pr["baseRefName"] == "main" and pr["headRefName"] == branch and pr["headRefOid"] == head,
            "queue PR is closed, merged or has a different source or target")
    require(set(closing_issues(pr)) == {i for n in selection for i in ready[n][1]},
            "integration PR closing issues changed")
    other_heads(repo, base, selection, head, (number, head, branch), branch)
    # Discovery is not landing. An exact PR may still be waiting for CI.
    tip, = pr["commits"]["nodes"]
    require(tip["commit"]["oid"] == head, "queue PR head changed")
    rollup = tip["commit"]["statusCheckRollup"]
    status = "not reported" if rollup is None else rollup["state"]
    print(f"https://github.com/{REPO}/pull/{number} (CI: {status})")
    return True


def land(base, batch, tree):
    number, head, _ = batch
    reply = api(f"pulls/{number}/merge", method="PUT", sha=head, merge_method="merge")
    require(reply.get("merged") is True, "GitHub did not merge the batch")
    commit = sha(reply["sha"])
    print(f"Merged #{number} as {commit}", flush=True)
    record = api(f"git/commits/{commit}")
    require([p["sha"] for p in record["parents"]] == [base, head] and record["tree"]["sha"] == tree,
            f"stop and inspect merged commit {commit}, unexpected parents or tree")


def run(args):
    preview = getattr(args, "preview_paired", False)
    confirmation = getattr(args, "confirm_paired", None)
    require(not (preview and args.apply), "--preview-paired cannot write")
    require(confirmation is None or args.apply, "use --confirm-paired with --apply")
    paired = preview or confirmation is not None
    base = sha(args.base)
    selection = members(args.members)
    branch = branch_name(base, selection)
    recovery = (branch, sha(args.head)) if args.command == "recover" else None
    batch = None
    if args.command == "land":
        require(args.pr > 0, "invalid batch PR")
        batch = (args.pr, sha(args.head), branch)
    strict_main(api("rules/branches/main"))
    ready, push, history = state(base, selection, batch, queue=recovery)
    print(f"Main push CI https://github.com/{REPO}/actions/runs/{push[0]} (attempt {push[1]})")
    with tempfile.TemporaryDirectory(prefix="rjaq-queue-") as tmp:
        fetch(tmp, base, selection, batch, recovery)
        staged = args.head if recovery or batch else None
        head, trees = compose(tmp, base, selection, staged, paired=paired)
        for n, tree in trees.items():
            print(f"#{n} {selection[n]} -> {tree}")
        final_tree = trees[next(reversed(trees))]
        if batch:
            require(git(tmp, "show", "-s", "--format=%P %T", "refs/queue/test-merge")
                    == f"{base} {head} {final_tree}", "GitHub test merge differs from the reviewed batch")

        if paired:
            digest = paired_confirmation(base, selection, trees)
            if args.apply:
                require(confirmation == digest, "paired confirmation differs, review a fresh preview")
            else:
                print(f"Paired confirmation for {base} {digest}")

        def check_history(result):
            return find_staged_pr(tmp, base, selection, branch, head, ready, result)

        if not recovery:
            other_heads(tmp, base, selection, head, batch)
        elif check_history(history):
            return
        if not args.apply:
            print("Preview only. No branch, PR or merge was written.")
            return

        def confirm():
            if not recovery:
                other_heads(tmp, base, selection, head, batch)
            strict_main(api("rules/branches/main"))
            current, ci, recent = state(base, selection, batch, before_write=True, queue=recovery,
                                        check_history=check_history if recovery else None)
            require((current, ci) == (ready, push), "main push, reviews, checks or closing issues changed")
            return bool(recovery and recent["nodes"])

        if batch:
            confirm()
            land(base, batch, final_tree)
            return
        if args.command == "stage":
            ref = "refs/heads/" + branch
            # An empty expected value is a create-only lease. Never replace an existing batch.
            confirm()
            status = git(tmp, "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
                         "push", "--porcelain", f"--force-with-lease={ref}:", REMOTE, f"{head}:{ref}")
            require(any(line.startswith("*\t") for line in status.splitlines()), "batch ref already exists")
            print(f"Created {branch} at {head}", flush=True)
        if confirm():
            return
        title = "Merge reviewed PRs " + ", ".join(f"#{n}" for n in selection)
        pr = api("pulls", base="main", head=branch, title=title,
                 body=description(base, selection, trees, ready, push))
        require(pr["head"]["sha"] == head and pr["base"]["sha"] == base, "unexpected batch refs")
        print(pr["html_url"])
        print(f"After reviewing the combined PR, preview with\npython3 scripts/merge_queue.py land "
              f"--pr {pr['number']} --head {head} --base {base} " + " ".join(args.members)
              + (" --preview-paired" if paired else ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for mode in ("stage", "recover", "land"):
        cmd = commands.add_parser(mode, allow_abbrev=False)
        cmd.add_argument("--base", required=True, help="exact current main SHA")
        cmd.add_argument("members", nargs="+", metavar="NUMBER@HEAD", help="ordered, approved PR heads")
        cmd.add_argument("--apply", action="store_true", help="perform the reviewed operation")
        pairing = cmd.add_mutually_exclusive_group()
        pairing.add_argument("--preview-paired", action="store_true", help="preview paired changelog conflicts")
        pairing.add_argument("--confirm-paired", metavar="SHA256", help="apply the reviewed paired trees with --apply")
        if mode == "land":
            cmd.add_argument("--pr", type=int, required=True, help="integration PR number")
        if mode in ("recover", "land"):
            cmd.add_argument("--head", required=True, help="exact staged queue SHA")
    try:
        run(parser.parse_args())
    except (ValueError, TypeError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Queue stopped: {exc}") from exc


if __name__ == "__main__":
    main()
