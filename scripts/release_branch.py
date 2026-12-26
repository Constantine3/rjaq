"""Preview a reviewed release branch, or create its exact ref with cut --apply.

This tool never updates a ref, changes repository rules, approves a PR, tags or
publishes. Install the JSON from 'ruleset' separately before using 'cut'.
"""
import argparse
import fnmatch
import json
import re
import subprocess
import sys

from ci_jobs import verify_jobs
from release_ci import FROZEN, recipe
from release import check_formula, formula_fields

REPO = "Constantine3/rjaq"
NAME = "rjaq release freeze"
APP = 15368
CONTEXTS = ("checks", "core", "release")
NUMBER = r"(?:0|[1-9][0-9]*)"
BRANCH = rf"release/({NUMBER}\.{NUMBER}\.{NUMBER})"
SHA = r"[0-9a-f]{40}"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def ruleset():
    return {
        "name": NAME, "target": "branch", "enforcement": "active", "bypass_actors": [],
        "conditions": {"ref_name": {"include": ["refs/heads/release/*"], "exclude": []}},
        "rules": [
            {"type": "deletion"}, {"type": "non_fast_forward"},
            {"type": "pull_request", "parameters": {
                "dismiss_stale_reviews_on_push": True,
                "required_approving_review_count": 0,
                "require_code_owner_review": False,
                "require_last_push_approval": False,
                "required_review_thread_resolution": True,
            }},
            {"type": "required_status_checks", "parameters": {
                "strict_required_status_checks_policy": True,
                "do_not_enforce_on_create": True,
                "required_status_checks": [{"context": name, "integration_id": APP} for name in CONTEXTS],
            }},
        ],
    }


def gh(endpoint, *, data=None, raw=False):
    cmd = ["gh", "api", "--hostname", "github.com", "--method", "POST" if data else "GET", endpoint]
    if raw:
        cmd += ["-H", "Accept: application/vnd.github.raw+json"]
    p = subprocess.run(cmd + (["--input", "-"] if data else []),
                       input=json.dumps(data).encode() if data else b"", capture_output=True, timeout=60)
    require(p.returncode == 0, f"gh api failed for {endpoint}: {p.stderr.decode(errors='replace').strip()}")
    return p.stdout.decode("utf-8") if raw else json.loads(p.stdout)


def get(path, **kwargs):
    return gh(f"repos/{REPO}/{path}", **kwargs)


def verify():
    entries = get("rulesets?includes_parents=false&per_page=100")
    require(len(entries) < 100, "incomplete ruleset inventory")
    matches = [entry["id"] for entry in entries if entry["name"] == NAME]
    require(len(matches) == 1 and type(matches[0]) is int, f"expected one repository ruleset named {NAME}")
    info = get(f"rulesets/{matches[0]}")
    require(info["source_type"] == "Repository" and info["source"] == REPO and info["id"] == matches[0],
            "expected a repository-owned ruleset")
    expected = ruleset()
    for field in ("name", "target", "enforcement", "conditions", "bypass_actors"):
        require(info.get(field) == expected[field], f"missing or unexpected ruleset {field}")
    rules = {rule["type"]: rule.get("parameters", {}) for rule in info["rules"]}
    require(len(info["rules"]) == len(rules) == len(expected["rules"]), "unexpected or duplicate rules")
    for rule in expected["rules"]:
        params = rules[rule["type"]]
        for key, value in rule.get("parameters", {}).items():
            actual = params[key]
            if key == "required_status_checks":
                require(len(actual) == len(CONTEXTS) and
                        all(type(x["integration_id"]) is int and x["integration_id"] == APP for x in actual)
                        and sorted(x["context"] for x in actual) == sorted(CONTEXTS),
                        "expected checks, core and release from GitHub Actions")
            else:
                require(type(actual) is type(value) and actual == value, f"unexpected ruleset {key}")
    return matches[0]


# Read the refs and the reviewed PR in one GraphQL query. A missing result or
# incomplete connection must never be treated as an empty list of objections.
SNAPSHOT = """
query($branch: String!, $tag: String!, $version: String!, $pr: Int!) {
  viewer { login }
  repository(owner: "Constantine3", name: "rjaq") {
    viewerPermission
    main: ref(qualifiedName: "refs/heads/main") { target { oid } }
    branch: ref(qualifiedName: $branch) { target { oid } }
    tag: ref(qualifiedName: $tag) { target { oid } }
    release(tagName: $version) { tagName }
    pullRequest(number: $pr) {
      number state isDraft baseRefName headRefName headRefOid headRepository { nameWithOwner } mergeCommit { oid }
      author { login }
      reviewDecision
      latestOpinionatedReviews(first: 100) {
        pageInfo { hasNextPage }
        nodes { state author { login } authorAssociation commit { oid } }
      }
      reviewThreads(first: 100) { pageInfo { hasNextPage } nodes { isResolved } }
    }
  }
}
"""


def nodes(connection):
    require(connection["pageInfo"]["hasNextPage"] is False, "incomplete PR review data")
    return connection["nodes"]


def snapshot(ref, tag, args):
    request = {"query": SNAPSHOT, "variables": {
        "branch": ref, "tag": f"refs/tags/{tag}", "version": tag, "pr": args.pr,
    }}
    response = gh("graphql", data=request)
    require(not response.get("errors"), "GitHub could not verify the candidate")
    data = response["data"]
    repo = data["repository"]
    require(repo["tag"] is None and repo["release"] is None, f"{tag} already exists")
    main = repo["main"]["target"]["oid"]
    require(re.fullmatch(SHA, main), "invalid main revision")
    existing = repo["branch"]
    require(existing is None or existing["target"]["oid"] == args.sha,
            f"{ref} points elsewhere, refusing to move it")
    pr = repo["pullRequest"]
    require(pr["number"] == args.pr and pr["baseRefName"] == "main" and pr["isDraft"] is False,
            "expected a non-draft candidate PR targeting main")
    head = pr["headRefOid"]
    require(re.fullmatch(SHA, head), "invalid PR head")
    if pr["state"] == "MERGED":
        require(args.sha == main == pr["mergeCommit"]["oid"], "expected the reviewed merge at the main tip")
    else:
        require(pr["state"] == "OPEN" and head == args.sha and head != main,
                "expected the exact open candidate PR head ahead of main")
    require(all(thread["isResolved"] is True for thread in nodes(pr["reviewThreads"])),
            "unresolved review thread")
    opinions = nodes(pr["latestOpinionatedReviews"])
    require(pr["reviewDecision"] in (None, "APPROVED") and
            all(r["state"] != "CHANGES_REQUESTED" for r in opinions), "outstanding review decision")
    author = pr["author"]["login"]
    if args.maintainer_reviewed:
        require(repo["viewerPermission"] in ("MAINTAIN", "ADMIN") and data["viewer"]["login"] == author,
                "manual review attestation is only for the maintainer's own PR")
    else:
        require(any(r["state"] == "APPROVED" and r["commit"]["oid"] == head and
                    r["author"]["login"] != author and r["authorAssociation"] in ("OWNER", "MEMBER", "COLLABORATOR")
                    for r in opinions), "expected a maintainer approval on the current PR head")
    source = (REPO, "main") if args.sha == main else (pr["headRepository"]["nameWithOwner"], pr["headRefName"])
    return main, head, existing is not None, source


def metadata(sha, tag):
    source = get(f"contents/src/main.rt?ref={sha}", raw=True)
    versions = re.findall(r'^\s*println!\("rjaq ([^"]+)"\);\s*$', source, re.M)
    require(versions == [tag[1:]], "candidate CLI version mismatch")
    formula = get(f"contents/Formula/rjaq.rb?ref={sha}", raw=True)
    digest = formula_fields(formula)["sha256"]
    require(re.fullmatch("[0-9a-f]{64}", digest) and digest != "0" * 64, "invalid candidate asset digest")
    check_formula(formula, tag, digest)
    return digest


def checks(sha, main, source, pr):
    data = get(f"commits/{sha}/check-runs?filter=latest&per_page=100")
    runs = data["check_runs"]
    require(type(data["total_count"]) is int and data["total_count"] == len(runs),
            "incomplete check run inventory")
    ids, required = [], {}
    for name in CONTEXTS:
        matching = [r for r in runs if r["name"] == name]
        # The release workflow may only run after a release branch exists.
        if name == "release" and not matching:
            continue
        require(len(matching) == 1, f"missing or ambiguous check {name}")
        run = matching[0]
        require(run["head_sha"] == sha and type(run["app"]["id"]) is int and run["app"]["id"] == APP and
                run["status"] == "completed" and run["conclusion"] == "success",
                f"{name} is not a successful GitHub Actions check on {sha}")
        require(type(run["id"]) is int and run["id"] > 0 and run["id"] not in ids, "invalid check run ID")
        ids.append(run["id"])
        if name != "release":
            required[name] = run["id"]
    # The check names alone do not prove that ci.yml ran all required steps.
    workflow = get("actions/workflows/ci.yml")
    run_id = get(f"actions/jobs/{required['checks']}")["run_id"]
    require(type(run_id) is int and run_id > 0, "invalid workflow run ID")
    result = get(f"actions/runs/{run_id}")
    event = "push" if sha == main else "pull_request"
    require(workflow["state"] == "active" and result["workflow_id"] == workflow["id"]
            and result["id"] == run_id and result["path"] == ".github/workflows/ci.yml"
            and result["event"] == event and result["head_sha"] == sha
            and (result["head_repository"]["full_name"], result["head_branch"]) == source
            and result["status"] == "completed" and result["conclusion"] == "success",
            "unexpected candidate workflow")
    # GitHub may omit the PR list on runs from forks.
    if event == "pull_request" and (source[0] == REPO or result["pull_requests"]):
        require(any(p["number"] == pr and p["head"]["sha"] == sha and p["base"]["sha"] == main
                    and p["base"]["ref"] == "main" for p in result["pull_requests"]),
                "workflow tested a different target")
    jobs = get(f"actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    require(verify_jobs(jobs, sha, run_id, result["run_attempt"]) == required,
            "check IDs differ from the full workflow")
    return ids


def cut(args):
    match = re.fullmatch(BRANCH, args.branch)
    require(match, "expected release/X.Y.Z with canonical decimal components")
    require(re.fullmatch(SHA, args.sha) and args.sha != "0" * 40 and args.pr > 0,
            "expected a full lowercase commit SHA and positive PR")
    ref, tag = "refs/heads/" + args.branch, "v" + match[1]
    policy = verify()
    original = snapshot(ref, tag, args)
    main, head, exists, source = original
    if args.sha != main:
        comparison = get(f"compare/{main}...{head}?per_page=1")
        require(comparison["status"] == "ahead" and comparison["merge_base_commit"]["sha"] == main,
                "candidate must contain the current main revision")
        # The compare endpoint returns at most 300 files on its first page.
        files = comparison["files"]
        require(0 < len(files) < 300, "expected a small, complete release diff")
        for file in files:
            for path in {file["filename"], file.get("previous_filename", file["filename"])}:
                require(not any(fnmatch.fnmatchcase(path, pattern) or path.startswith(pattern + "/")
                                for pattern in FROZEN), f"frozen file in candidate: {path}")
        recipes = [recipe(get(f"contents/Formula/rjaq.rb?ref={ref}", raw=True)) for ref in (main, head)]
        require(recipes[0] == recipes[1], "unexpected changes to formula logic")
    digest = metadata(args.sha, tag)
    passed = checks(args.sha, main, source, args.pr)
    result = dict(action="existing" if exists else "preview", ref=ref, sha=args.sha, pr=args.pr,
                  main=main, head=head, formula_sha256=digest, ruleset_id=policy, check_ids=passed,
                  review="maintainer-attested" if args.maintainer_reviewed else "approved")
    if args.apply and not exists:
        require(verify() == policy and checks(args.sha, main, source, args.pr) == passed and snapshot(ref, tag, args) == original,
                "candidate changed, run a fresh preview")
        # The only mutation. POST creates but cannot update an existing ref.
        actual = gh(f"repos/{REPO}/git/refs", data={"ref": ref, "sha": args.sha})
        require(actual["ref"] == ref and actual["object"]["sha"] == args.sha,
                "unexpected creation response, inspect the remote ref before retrying")
        result["action"] = "created"
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ruleset", help="print the expected ruleset JSON without contacting GitHub")
    sub.add_parser("verify", help="inspect the active repository ruleset")
    p = sub.add_parser("cut", allow_abbrev=False, help="preview a candidate, or create its branch with --apply")
    p.add_argument("branch", metavar="release/X.Y.Z")
    p.add_argument("--sha", required=True)
    p.add_argument("--pr", type=int, required=True)
    p.add_argument("--maintainer-reviewed", action="store_true",
                   help="attest to manual review of your own PR as repository maintainer")
    p.add_argument("--apply", action="store_true", help="create the exact new ref after rechecking all gates")
    args = parser.parse_args(argv)
    try:
        if args.command == "ruleset":
            result = ruleset()
        elif args.command == "verify":
            result = dict(name=NAME, ruleset_id=verify())
        else:
            result = cut(args)
        print(json.dumps(result, indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as e:
        print(f"release branch check failed: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
