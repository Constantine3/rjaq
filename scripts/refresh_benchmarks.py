"""Run on the trusted eight-core benchmark host in a disposable, full main checkout."""

import argparse
import fcntl
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import benchmark_release
import benchmark_snapshot as snapshot
import merge_queue
import refresh_peers
from benchmark_samples import encode, sample
from merge_queue import api
from release import version
from release_ci import ASSET, REPO, git
from stable_evidence import MANIFEST, TOOLS, check_peers, peer_digest, read_json, require, sha

OUT = Path("out/benchmark-refresh")
PLAN = OUT / "plan.json"
BRANCH = "automation/comparison-"


def read(path):
    return read_json(path.read_bytes())


def require_clean():
    require(not git("status", "--porcelain") and git("rev-parse", "HEAD") == git("rev-parse", "origin/main")
            and git("rev-parse", "--is-shallow-repository") == "false",
            "Start with a clean, full checkout of origin/main")


def target(state):
    """The public release takes precedence. A rerun must never replace an already active run."""
    latest = api("releases/latest")
    tag = latest["tag_name"]
    version(tag)
    path = Path("docs") / MANIFEST
    active = read(path) if path.exists() else None
    if not active or active["channel"] != "stable" or active["release"]["tag_name"] != tag:
        main_version = benchmark_release.formula_fields(Path("Formula/rjaq.rb").read_text())["version"]
        if main_version == tag[1:]:
            return dict(tag=tag, channel="stable")
    else:
        benchmark_release.published(latest, tag, active["rjaq"]["sha256"])
        require(git("rev-parse", f"refs/tags/{tag}^{{commit}}") == active["release"]["revision"],
                "The active release tag moved")
    runs = api("actions/workflows/release.yml/runs?status=success&per_page=100")["workflow_runs"]
    for run in runs:
        branch = run["head_branch"] or ""
        if not re.fullmatch(r"release/\d+\.\d+\.\d+", branch) or run["event"] not in ("push", "workflow_dispatch"):
            continue
        proposed = "v" + branch.split("/")[1]
        if tuple(map(int, proposed[1:].split("."))) <= tuple(map(int, tag[1:].split("."))):
            continue
        revision = run["head_sha"]
        if (state / "candidates" / revision / "complete.json").exists():
            continue
        if git("branch", "-r", "--list", f"origin/{branch}").strip() != f"origin/{branch}":
            continue
        if git("rev-parse", f"refs/remotes/origin/{branch}") == revision and not git("tag", "--list", proposed):
            benchmark_release.release_run(run, proposed, revision)
            return dict(tag=proposed, channel="candidate", run=run["id"])
    return None


def branch(tag):
    return BRANCH + version(tag)


def matching_pr(tag):
    pulls = api(f"pulls?base=main&head={merge_queue.OWNER}:{branch(tag)}&state=all")
    require(len(pulls) <= 1, "Repeated refresh PR, inspect its history")
    return pulls[0] if pulls else None


def scan(state, rehearsal):
    require_clean()
    job = target(state) if not rehearsal else dict(tag=api("releases/latest")["tag_name"], channel="stable")
    if job is None:
        print("No pending benchmark refresh")
        return
    if job["channel"] == "stable" and not rehearsal:
        prior = matching_pr(job["tag"])
        if prior:
            print(f"Existing refresh: {prior['html_url']} ({prior['state']})")
            return
        if git("ls-remote", "--heads", merge_queue.REMOTE, branch(job["tag"])):
            print("Existing branch, resume from the local receipt for", job["tag"])
            return
    require(not OUT.exists(), "Use a fresh checkout for the next survey")
    OUT.mkdir(parents=True)
    if job["channel"] == "stable":
        identity = benchmark_release.public(job["tag"], OUT)
        revision = identity["release"]["revision"]
    else:
        run = api(f"actions/runs/{job['run']}")
        identity = benchmark_release.candidate(run, OUT)
        revision = run["head_sha"]
    tools = read(Path("docs") / TOOLS)
    check_peers(Path.cwd(), tools)
    # Path maps are private and keyed by the cohort accepted on main. A failed
    # or rejected proposal cannot displace the last working cache.
    paths = state / f"paths-{peer_digest(tools)}.json"
    tools, programs, survey = refresh_peers.prepare(
        tools, read(paths if paths.exists() else state / "paths.json"), state / "cache")
    changes = [n for n, row in survey["tools"].items() if row["decision"] == "upgrade"]
    plan = dict(job, base=git("rev-parse", "HEAD"), previous=snapshot.baseline(), revision=revision,
                identity=identity, rehearsal=rehearsal, survey=survey, tools=tools)
    (OUT / "private.json").write_bytes(encode(programs))
    PLAN.write_bytes(encode(plan))
    print(job, "upgrades", changes, "review plan", sha(PLAN.read_bytes()))


def current(plan, output=None):
    """Recheck all public assets at the write boundary, including a delayed CI completion."""
    require(plan["channel"] == "stable" and not plan["rehearsal"], "No publication from a rehearsal")
    require(plan["base"] == api("commits/main")["sha"], "Main moved, refresh the comparison branch")
    with tempfile.TemporaryDirectory() as tmp:
        receipt = benchmark_release.public(plan["tag"], Path(tmp))
    require(receipt == plan["identity"], "Public release changed")
    if output:
        header = read(output / "stable.json")
        require(receipt == {k: header[k] for k in receipt}, "Release changed while sampling")


def collect(state, approval):
    require_clean()
    plan = read(PLAN)
    require(approval == sha(PLAN.read_bytes()) and git("rev-parse", "HEAD") == plan["base"],
            "Review the current program inventory before running it")
    identity = plan["identity"]
    require(sha((OUT / ASSET).read_bytes()) == identity["rjaq"]["sha256"], "Executable changed")
    before, old_latency, _ = snapshot.previous(plan["previous"])
    cpus = before["cpus"]
    sample(state, OUT, identity, plan["revision"], plan["tools"], read(OUT / "private.json"), plan["survey"], cpus)
    if plan["channel"] == "candidate":
        folder = state / "candidates" / plan["revision"]
        folder.mkdir(parents=True, exist_ok=True)
        for name in ("stable.json", "stable.jsonl", "stable-tools.json", "survey.json",
                     "latency/manifest.json", "latency/samples.jsonl"):
            p = folder / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes((OUT / name).read_bytes())
        (folder / "complete.json").write_bytes(encode(dict(run=plan["run"], digest=snapshot.sample_digest(OUT))))
        print("Candidate observations saved separately", plan["revision"])
        return
    _, assessment = snapshot.verify(OUT, before, old_latency)
    (OUT / "assessment.json").write_bytes(encode(assessment))
    print("Review observations", snapshot.sample_digest(OUT), "flags", assessment["review"])


def render(approval):
    require_clean()
    plan = read(PLAN)
    require(git("rev-parse", "HEAD") == plan["base"] and read(OUT / "stable-tools.json") == plan["tools"]
            and read(OUT / "survey.json") == plan["survey"], "Changed checkout or reviewed tools")
    if not plan["rehearsal"]:
        current(plan, OUT)
    added = snapshot.install(OUT, plan["previous"], approval, rehearsal=plan["rehearsal"])
    (OUT / "added.json").write_bytes(encode(sorted(added)))
    (OUT / "diff.json").write_bytes(encode({name: sha(Path(name).read_bytes()) for name in check_changes()}))
    print("Review the generated pages in both languages, then confirm the observation digest", approval)


def check_changes():
    allowed = set(read(OUT / "added.json"))
    require(all(re.fullmatch(r"docs/benchmarks/latency-\d{4}-\d{2}-\d{2}-[0-9a-f]{12}/"
                              r"(?:previous/stable(?:-tools)?\.jsonl?|manifest\.json|samples\.jsonl|"
                              r"survey\.json|assessment\.json)", name) for name in allowed),
            "Unexpected archive paths")
    allowed.update((snapshot.paper.INDEX, "scripts/benchmark-history.tsv", "scripts/benchmark-sections.json",
                    "scripts/stable-peers.sha256", "scripts/active-latency.txt"))
    for pair in snapshot.PAIRS:
        allowed.update(pair)
        allowed.add(pair[0][:-3] + ".i18n.json")
    allowed.update("docs/" + name for name in (*snapshot.INPUTS, snapshot.RUN_LOCK))
    tracked = git("diff", "--name-only", "HEAD").splitlines()
    new = git("ls-files", "--others", "--exclude-standard").splitlines()
    for name in tracked + new:
        picture = re.fullmatch(r"docs/(?:benchmark-(?:latency|workloads)|readme-peak-rss|"
                               r"stable-[a-z0-9-]+-benchmarks)(?:\.zh-CN)?\.svg", name)
        require((name in allowed or picture) and Path(name).is_file() and not Path(name).is_symlink(),
                f"Unexpected file in benchmark update: {name}")
    return sorted(set(tracked + new))


def submit(state, approval):
    plan = read(PLAN)
    current(plan, OUT)
    require(git("rev-parse", "HEAD") == plan["base"] and approval == snapshot.sample_digest(OUT),
            "Review the final samples and bilingual diff")
    before, old_latency, _ = snapshot.previous(plan["previous"])
    folder, assessment = snapshot.verify(OUT, before, old_latency)
    require(not assessment["review"], "Resolve benchmark changes before publication")
    for name in (*snapshot.INPUTS, "latency/manifest.json", "latency/samples.jsonl", "survey.json"):
        if name in snapshot.INPUTS:
            target_path = Path("docs") / name
            source = OUT / Path(name).name
        else:
            target_path = Path("docs") / folder / Path(name).name
            source = OUT / name
        require(target_path.read_bytes() == source.read_bytes(), f"Unreviewed samples in {target_path}")
    tag = plan["tag"]
    require(not git("diff", "--cached", "--name-only"), "Unexpected staged changes")
    require(not matching_pr(tag), "A comparison PR already exists")
    require({name: sha(Path(name).read_bytes()) for name in check_changes()} == read(OUT / "diff.json"),
            "Generated files changed during review")
    require(not git("ls-remote", "--heads", merge_queue.REMOTE, branch(tag)), "Refresh branch already exists")
    for pair in snapshot.PAIRS:
        subprocess.run([sys.executable, "scripts/check-readmes.py", "--refresh", *pair], check=True)
    subprocess.run(["./scripts/ci.sh", "check"], check=True)
    files = check_changes()
    require(files, "Empty refresh")
    git("add", "--", *files)
    git("diff", "--cached", "--check")
    subprocess.run([sys.executable, "scripts/check-dialect.py"], check=True)
    git("commit", "-m", f"Refresh verified stable benchmark comparisons for {tag}")
    head = git("rev-parse", "HEAD")
    (state / f"paths-{plan['survey']['peer_digest']}.json").write_bytes((OUT / "private.json").read_bytes())
    record = state / f"submitted-{tag}.json"
    record.write_bytes(encode(dict(head=head, base=plan["base"], tree=git("rev-parse", "HEAD^{tree}"),
                                   tag=tag, identity=plan["identity"], channel="stable", rehearsal=False,
                                   folder=folder)))
    git("push", merge_queue.REMOTE, f"HEAD:refs/heads/{branch(tag)}")
    open_pr(read(record))


def open_pr(plan):
    tag, head, folder = plan["tag"], plan["head"], plan["folder"]
    url = f"https://github.com/{REPO}/blob/{head}/docs"
    body = (f"## Summary\n\nRefresh both README highlights and [comparison pages]({url}/stable-comparison.md) "
            f"from the published {tag} Linux binary. CLI behavior and changelogs are unchanged.\n\n"
            f"## Evidence\n\n[Tool survey]({url}/{folder}/survey.json) · [Latency runs]({url}/{folder}/samples.jsonl) "
            f"· [Measurements and exclusions]({url}/benchmarks/stable.jsonl) · "
            f"[Regressions and previous evidence]({url}/{folder}/assessment.json)\n\n"
            "## Checks\n\n- [x] Dialect, both translations and generated charts checked offline.\n"
            "- [x] Documentation and evidence only. No changelog entry required.\n"
            "Both checks and core must pass on this head before merging.")
    result = api("pulls", title=f"Refresh benchmark figures for {tag}", head=branch(tag), base="main", body=body)
    require(result["head"]["sha"] == head and result["base"]["sha"] == plan["base"],
            "Review PR base and head before merging")
    print(result["html_url"], head)


def resume(state, tag):
    """Recover a pushed branch or synchronize it without rewriting a reviewed commit."""
    version(tag)
    require_clean()
    path = state / f"submitted-{tag}.json"
    record = read(path)
    pr = matching_pr(tag)
    require(record["tag"] == tag and (not pr or
            (pr["state"] == "open" and pr["head"]["sha"] == record["head"])), "Refresh PR changed")
    base = git("rev-parse", "HEAD")
    current(dict(record, base=base))
    git("fetch", merge_queue.REMOTE, f"refs/heads/{branch(tag)}")
    require(git("rev-parse", "FETCH_HEAD") == record["head"]
            and git("rev-parse", "FETCH_HEAD^{tree}") == record["tree"], "Unrecognized branch head")
    if record["base"] != base:
        git("merge-base", "--is-ancestor", record["base"], base)
        patch = git("diff", "--binary", record["base"], record["head"])
        git("switch", "--detach", record["head"])
        git("merge", "--no-ff", "--no-commit", base)
        require(patch and git("diff", "--cached", "--binary", base) == patch,
                "Main changed the comparison, review the conflict")
        subprocess.run(["./scripts/ci.sh", "check"], check=True)
        subprocess.run([sys.executable, "scripts/check-dialect.py"], check=True)
        git("commit", "-m", f"Merge main into the reviewed {tag} benchmark refresh")
        require(git("diff", "--binary", base, "HEAD") == patch, "Unexpected benchmark changes")
        record.update(base=base, head=git("rev-parse", "HEAD"), tree=git("rev-parse", "HEAD^{tree}"))
        git("push", merge_queue.REMOTE, f"HEAD:refs/heads/{branch(tag)}")
        path.write_bytes(encode(record))
    if not pr:
        open_pr(record)
    else:
        print(pr["html_url"], record["head"])


def land(state, tag):
    """Only a locally recorded, untouched refresh may enter the normal protected merge path."""
    version(tag)
    record = read(state / f"submitted-{tag}.json")
    pr = matching_pr(tag)
    require(pr and pr["state"] == "open" and pr["head"]["sha"] == record["head"]
            and pr["base"]["sha"] == record["base"] and record["tag"] == tag, "Refresh PR changed")
    batch = (pr["number"], record["head"], branch(tag))
    merge_queue.strict_main(api("rules/branches/main"))
    current(record)
    git("fetch", merge_queue.REMOTE, f"refs/pull/{pr['number']}/merge")
    require(git("show", "-s", "--format=%P %T", "FETCH_HEAD") ==
            f"{record['base']} {record['head']} {record['tree']}", "Unexpected integration tree")
    merge_queue.state(record["base"], {}, batch, before_write=True)
    merge_queue.land(record["base"], batch, record["tree"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["scan", "measure", "render", "submit", "resume", "land"])
    parser.add_argument("--state", type=Path, required=True, help="private local fixtures, tool paths and receipts")
    parser.add_argument("--reviewed", help="reviewed plan or observation digest")
    parser.add_argument("--rehearse", action="store_true", help="scan the current stable release without publication")
    parser.add_argument("--tag", help="published tag to resume or land")
    args = parser.parse_args()
    state = args.state.resolve(strict=True)
    require(not state.is_relative_to(Path.cwd()) and state.is_dir(), "Keep private paths outside the checkout")
    require(not args.rehearse or args.action == "scan", "Choose rehearsal mode during scan")
    os.umask(0o077)
    with (state / "refresh.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "scan":
            scan(state, args.rehearse)
        elif args.action == "measure":
            collect(state, args.reviewed)
        elif args.action == "render":
            render(args.reviewed)
        elif args.action == "submit":
            submit(state, args.reviewed)
        else:
            require(args.tag, "Specify the release tag")
            (resume if args.action == "resume" else land)(state, args.tag)


if __name__ == "__main__":
    main()
