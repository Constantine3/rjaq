"""Run a Linux release rehearsal. This entry point is loaded from protected main."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

MAIN = "refs/remotes/origin/main"
REPO = "Constantine3/rjaq"
ASSET = "rjaq-linux-x86_64"
VERSION = r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}"
FROZEN = (".github/workflows", "scripts", "tests", "proofs", "specs", "examples", ".gitignore", ".gitattributes",
          ".gitmodules", ".bazel*", "BUILD*", "MODULE*", "WORKSPACE*", "*.bzl", "user.bazelrc",
          ".rattle", "out", "bazel-*", ".cargo", "rust-toolchain*")
MEASUREMENTS = Path("out/release-measurements")
ARTIFACTS = (ASSET, "SHA256SUMS", "verification.zip", "release.json")
PAPERS = ("rjaq-paper.pdf", "rjaq-paper.zh-CN.pdf")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], text=True).rstrip("\n")


def target(event, ref, sha, payload, requested):
    """Return the tag, whether this is a historical replay, and the freeze base."""
    require(re.fullmatch("[0-9a-f]{40}", sha) and git("rev-parse", "HEAD") == sha,
            "checkout differs from event SHA")
    if event == "workflow_dispatch" and ref == "refs/heads/main":
        require(re.fullmatch("v" + VERSION, requested), "select a published vX.Y.Z on main")
        require(tuple(map(int, requested[1:].split("."))) >= (0, 17, 0),
                "older tags lack upgrade and installed-stage reports")
        return requested, True, sha
    require(requested == "", "only a manual run on main accepts a tag")
    base = sha
    if event == "pull_request":
        pr = payload["pull_request"]
        require(ref == f"refs/pull/{payload['number']}/merge", "expected the pull request merge ref")
        base, head = pr["base"]["sha"], pr["head"]["sha"]
        require(git("show", "-s", "--format=%P", sha).split() == [base, head],
                "merge parents differ from the pull request")
        require(git("merge-tree", "--write-tree", base, head) == git("rev-parse", sha + "^{tree}"),
                "checkout differs from the actual merge tree")
        ref = "refs/heads/" + pr["base"]["ref"]
    elif event == "push":
        require(not payload["deleted"] and not payload["forced"]
                and payload["after"] == sha and payload["ref"] == ref, "invalid push")
        if payload["created"]:
            require(payload["before"] == "0" * 40, "unexpected branch creation")
        else:
            base = payload["before"]
            require(re.fullmatch("[0-9a-f]{40}", base), "invalid prior revision")
            git("merge-base", "--is-ancestor", base, sha)
    else:
        require(event == "workflow_dispatch", "unsupported event")
    require(re.fullmatch("refs/heads/release/" + VERSION, ref), "expected release/X.Y.Z")
    return "v" + ref.rsplit("/", 1)[1], False, base


def recipe(text):
    # Keep the Homebrew install and test logic pinned. Only release metadata can change.
    return re.sub(r'^  (url|version|sha256) "[^"\n]*"', r'  \1 ""', text, flags=re.M)


def freeze(base, revision, tag):
    # Anchor at the fork point on main, including changes made on the release
    # branch before the current PR. Do not compare two PR-controlled trees.
    trusted = git("merge-base", "--all", MAIN, base)
    require(re.fullmatch("[0-9a-f]{40}", trusted), "ambiguous release base")
    require(git("merge-base", "--all", MAIN, revision) == trusted, "do not merge main into a frozen branch")
    changed = git("diff", "--no-renames", "--name-only", trusted, revision, "--", *FROZEN)
    require(not changed, f"release checks changed since {trusted}\n{changed}")
    require(not git("tag", "--list", tag), "candidate tag already exists")
    require(recipe(git("show", trusted + ":Formula/rjaq.rb")) == recipe(git("show", revision + ":Formula/rjaq.rb")),
            "Homebrew install or test changed during freeze")
    return trusted


def published(data, tag, digest):
    require(data["tag_name"] == tag and data["draft"] is False and data["prerelease"] is False
            and data["published_at"], f"{tag} is not a published stable release")
    require(re.fullmatch("[0-9a-f]{64}", digest), "invalid formula digest")
    sums = hashlib.sha256(f"{digest}  {ASSET}\n".encode()).hexdigest()
    for name, expected in ((ASSET, digest), ("SHA256SUMS", sums)):
        rows = [row for row in data["assets"] if row["name"] == name]
        url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
        require(len(rows) == 1 and rows[0]["browser_download_url"] == url
                and rows[0]["digest"] == "sha256:" + expected, f"{tag} published {name} mismatch")


def metadata(endpoint, token):
    data = subprocess.check_output(["gh", "api", f"repos/{REPO}/releases/{endpoint}"],
                                   env=dict(os.environ, GH_TOKEN=token), timeout=60)
    return json.loads(data)


def installed(release, tag, digest, previous, old_digest):
    stages = []
    for stage in ("direct", "fresh", "upgrade-before", "upgrade-after"):
        before = stage == "upgrade-before"
        version, checksum = (previous, old_digest) if before else (tag, digest)
        cases = ["raw-nul", "invalid_filter", "recovery", "stage-failure"]
        if release.agent_cli(version):
            cases.append("preflight")
        row = dict(stage=stage, tag=version, sha256=checksum, cases=cases)
        # The first tag with installation receipts predates option discovery.
        if tag != "v0.17.0":
            options = release.release_inventory(version, candidate=not before)
            row["inventory"] = release.discovery.evidence(options)
            cases.append("discovery")
        stages.append(row)
    return stages


def check_receipt(data, expected):
    def unique(items):
        require(len(dict(items)) == len(items), "duplicate release.json field")
        return dict(items)
    actual = json.loads(data, object_pairs_hook=unique)
    require(json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True),
            "release.json build, archive, upgrade or installed probes differ")


def check_builds(release, reports, revision, tag, digest, rattle, compiler):
    for name in ("rjaq", "rjaq_test_harness"):
        binary = Path("bazel-bin", name)
        require(release.sha(binary) == release.sha(binary.with_suffix(".verdict")),
                f"{name} changed after proof")
    require(release.sha(Path("bazel-bin/rjaq")) == digest, "tested CLI differs from the staged asset")
    common = [f"rjaq revision {revision}", f"Rattle revision {rattle}", f"rjaq {tag[1:]}",
              f"{digest}  ./bazel-bin/rjaq", f"{compiler}  .rattle/rattle/build/rattle"]
    reference = Path("out/upstream/target/debug/jaq")
    baseline = Path("out/rjaq-0.10.0")
    release.executable(baseline, "v0.10.0", "1028b81393102d1bf1f898051d6f87b562ed7cc03b77ec49756700eb61f3ad64")
    for report, extra in (
        ("build.txt", [release.output(reference, "--version"), f"{release.sha(reference)}  jaq",
                       "CLI tests passed"]),
        ("performance/build.txt", ["rjaq 0.10.0", f"{release.sha(baseline)}  {baseline.name}"]),
    ):
        require((reports / report).read_bytes() == ("\n".join(common + extra) + "\n").encode(),
                f"{report} differs from the tested binaries")


def paper_manifest(tag, tree, papers):
    """The verification archive binds both public filenames to the tested tree."""
    require(isinstance(papers, dict) and set(papers) == set(PAPERS)
            and all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in papers.values())
            and len(set(papers.values())) == len(PAPERS), "invalid papers.json digests")
    return (json.dumps(dict(tag=tag, tree=tree, papers=papers), sort_keys=True) + "\n").encode()


def check_paper_archive(archive, tag, tree, papers):
    expected = paper_manifest(tag, tree, papers)
    with zipfile.ZipFile(archive) as bundle:
        require(bundle.namelist().count("papers.json") == 1
                and bundle.getinfo("papers.json").file_size == len(expected)
                and bundle.read("papers.json") == expected, "PDFs differ from verification.zip")


def paper_receipt(release, stage, tag, tree, published_release):
    # Only replays of tags predating the manuscript have no paper builder.
    if published_release is not None and not hasattr(release, "build_papers"):
        return {}
    papers = release.build_papers(stage, tag, tree, check=True)
    require(set(papers) == set(PAPERS) and all(release.sha(stage / name) == papers[name] for name in PAPERS),
            "wrong release papers")
    if published_release is not None:
        for name in PAPERS:
            rows = [a for a in published_release["assets"] if a["name"] == name]
            require(len(rows) == 1 and rows[0]["digest"] == "sha256:" + papers[name],
                    f"published paper differs from replay for {name}")
    return {"papers": papers}


def collect(release, reports, stage, tag, revision, previous, prior, published_release):
    digest = release.check_assets(stage, tag)
    _, rattle, compiler = release.toolchain_info()
    check_builds(release, reports, revision, tag, digest, rattle, compiler)
    for name in ("build-1", "build-2"):
        require(release.sha(stage / name) == digest, f"{name} differs from the verified asset")
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp, release.ARCHIVE)
        require(release.verification(reports, revision, rattle, compiler, tag, archive) == digest,
                "archive identifies another executable")
        checksum = release.sha(archive)
        require(checksum == release.sha(stage / release.ARCHIVE) == release.sha(reports / release.ARCHIVE),
                "verify, dry-run and rebuilt archives differ")
    expected = dict(tag=tag, source=revision, tree=git("rev-parse", revision + "^{tree}"),
                    rattle=rattle, compiler_sha256=compiler, sha256=digest,
                    verification_sha256=checksum, upgraded_from=previous,
                    installed=installed(release, tag, digest, previous, prior["sha256"]))
    expected.update(paper_receipt(release, stage, tag, expected["tree"], published_release))
    check_receipt((stage / "release.json").read_bytes(), expected)
    require(git("rev-parse", "HEAD") == revision and not git("status", "--porcelain"),
            "checkout changed during rehearsal")
    output = Path("out/release-ci")
    output.mkdir()
    artifacts = ARTIFACTS + (PAPERS if "papers" in expected else ())
    for name in artifacts:
        source = stage / name
        require(source.is_file() and not source.is_symlink(), f"invalid artifact {name}")
        shutil.copy(source, output / name)
    print(json.dumps(expected, indent=2), flush=True)
    return artifacts


def run(*cmd):
    print("+", *cmd, flush=True)
    subprocess.run(cmd, check=True)


def stable_checks(tag):
    if tag != "v0.17.0":
        run("./scripts/test-stable.sh")
        return
    # This published tag has test.sh --stable but predates the download helper.
    # Pin the two controls recorded in its original comparison.
    controls = (
        ("jq", "jqlang/jq/releases/download/jq-1.8.2/jq-linux-amd64",
         "b1c22172dd303f3be49e935aa56aa48a8b7a46e0bc838b4997d3bb451495870f"),
        ("jaq", "01mf02/jaq/releases/download/v3.2.0/jaq-x86_64-unknown-linux-gnu",
         "6582748a780154f2db96856bf97a075bb38357769d3462c8ab8dfc514cb415e0"),
    )
    with tempfile.TemporaryDirectory() as tmp:
        for name, url, digest in controls:
            tool = Path(tmp, name)
            run("curl", "--proto", "=https", "-fsSL", "--retry", "3", "-o", tool, "https://github.com/" + url)
            require(hashlib.sha256(tool.read_bytes()).hexdigest() == digest, f"wrong {name} control")
            tool.chmod(0o755)
        run("./scripts/test.sh", "--stable", Path(tmp, "jq"), Path(tmp, "jaq"))


def check_matrix(release, root, candidate, previous, driver):
    def strict(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate benchmark field")
        return dict(pairs)

    def check_samples(row):
        samples = row.get("samples")
        require(isinstance(samples, list) and len(samples) == 5, "incomplete benchmark samples")
        for sample in samples:
            require(isinstance(sample, list) and len(sample) == 2
                    and all(type(x) in (int, float) for x in sample)
                    and 0 < sample[0] <= 120_000 and 0 < sample[1] <= 4096,
                    "invalid benchmark sample")

    # Check the archived inventory against a floor from the protected controller.
    # A driver can add workloads, but cannot redefine coverage via its manifest.
    minimum = {"general": 6, "equivalent": 14, "defaults": 10, "group-stats": 4, "input-fold": 6,
               "selection": 18, "winners": 15, "indexed-defaults": 10, "slurp-add": 8,
               "nested-input": 6, "event-components": 12, "event-subtrees": 6,
               "summary": 15, "projections": 8, "ai": 35, "large-prompt": 3, "public": 3}
    cli = {"jq", "jaq", "gojq", "qj", "sjq", "zq"}
    native = {"polars", "duckdb", "qsv", "mlr", "jg", "jp", "jj", "jql", "dasel", "fx", "qq", "yq"}
    manifest = root / "manifest.json"
    require(manifest.is_file() and not manifest.is_symlink(), "invalid benchmark manifest")
    data = json.loads(manifest.read_bytes(), object_pairs_hook=strict)
    require(data["programs"]["rjaq"]["binary_sha256"] == candidate
            and data["programs"]["before"]["binary_sha256"] == previous
            and data["driver_sha256"] == release.sha(driver), "benchmark identity mismatch")
    require(type(data["repeat"]) is type(data["warmup"]) is int
            and data["repeat"] == 5 and data["warmup"] == 1 and minimum.keys() <= data["suites"].keys(),
            "incomplete benchmark schedule")
    limits = data.get("limits")
    require(isinstance(limits, dict) and all(type(limits.get(k)) is int and limits[k] == 120
                                             for k in ("pair_seconds", "comparison_seconds")),
            "unexpected benchmark time limits")
    files = {name + suffix for name in data["suites"] for suffix in (".jsonl", "-references.jsonl")}
    require(files == set(data["reports"]) == {p.name for p in root.iterdir() if p != manifest},
            "missing or extra benchmark report")
    for name, digest in data["reports"].items():
        report = root / name
        require(report.is_file() and not report.is_symlink() and release.sha(report) == digest,
                f"changed benchmark report {name}")
    # Count what was actually archived, independently of the driver's counters.
    pair = {"rjaq", "before"}
    peers = set(data["programs"]) - pair
    require(cli | native <= peers, "missing benchmark tool")
    controls = {("defaults", "prompt8.direct", tool) for tool in peers}
    controls.update(("public", "BFCL turns", tool) for tool in cli)
    for suite, counts in data["suites"].items():
        seen = set()
        excluded = 0
        for suffix, programs in ((".jsonl", pair), ("-references.jsonl", peers)):
            for raw in (root / (suite + suffix)).read_bytes().splitlines():
                row = json.loads(raw, object_pairs_hook=strict)
                case, tool = key = row["case"], row["program"]
                require(row["suite"] == suite and isinstance(case, str) and case.strip()
                        and isinstance(tool, str) and key not in seen and tool in programs,
                        f"unexpected or duplicate benchmark row in {suite}")
                seen.add(key)
                if tool in peers:
                    require(row["status"] in ("verified", "excluded"), "invalid comparison outcome")
                    if suite == "group-stats":
                        require(row["status"] == "excluded" and "failed_round" not in row
                                and row.get("reason") == "rjaq-specific group budget and statistics",
                                "invalid group-stats exclusion")
                    elif row["status"] == "excluded":
                        attempt = row.get("failed_round")
                        require(type(attempt) is int and 0 <= attempt <= data["repeat"],
                                "invalid benchmark exclusion round")
                    if row["status"] == "excluded":
                        require(not {"samples", "ms", "peak_MiB"}.intersection(row)
                                and isinstance(row.get("reason"), str) and row["reason"].strip(),
                                "invalid benchmark exclusion")
                        reason = row["reason"]
                        if re.fullmatch(r"exceeded\s+[0-9.]+\s*s", reason.strip()):
                            require(reason == f"exceeded {limits['comparison_seconds']}s",
                                    "benchmark timeout differs from the manifest")
                        excluded += 1
                        continue
                    controls.discard((suite, case, tool))
                else:
                    # Paired reports have no status field and may never skip a build.
                    require(row.get("status", "verified") == "verified", "invalid paired benchmark outcome")
                require("failed_round" not in row and "reason" not in row,
                        "successful benchmark has exclusion fields")
                check_samples(row)
        cases = {case for case, _ in seen}
        require(len(cases) >= minimum.get(suite, 1), f"incomplete benchmark suite {suite}")
        if suite == "nested-input":
            required = {f"rows{rows}.{name}" for rows in (8192, 65536)
                        for name in ("nested", "flat", "conditional")}
            require(required <= cases, "incomplete nested input coverage")
        if suite == "event-components":
            required = {f"events{mib}.{name}" for mib in (8, 64)
                        for name in ("leading", "interior", "negative", "suffix", "whole", "ordinary")}
            require(required <= cases, "incomplete event component coverage")
        if suite == "event-subtrees":
            required = {"fixed", "union", "suffix", "ordinary", "dense", "split"}
            require(required <= cases, "incomplete event subtree coverage")
        if suite == "slurp-add":
            required = {f"rows{rows}.{name}" for rows in (8192, 65536)
                        for name in ("plain", "default", "field", "reduce")}
            require(required <= cases, "incomplete slurped add coverage")
        if suite == "indexed-defaults":
            required = {f"messages{mib}.{name}" for mib in (8, 64)
                        for name in ("direct", "zero", "empty", "piped", "records")}
            require(required <= cases, "incomplete indexed path coverage")
        require(all((case, tool) in seen for case in cases for tool in cli),
                f"missing CLI comparison in {suite}")
        paired = {(case, tool) for case in cases for tool in pair}
        require(paired <= seen and all(type(n) is int for n in counts.values())
                and counts == dict(cases=len(cases), paired=len(paired),
                                   comparisons=len(seen - paired), excluded=excluded),
                f"benchmark counts differ for {suite}")
    require(not controls, f"missing verified tool control: {sorted(controls)}")
    return release.sha(manifest)


def measure(release, tag, old, prior):
    driver = Path(__file__).resolve().with_name("release_bench.py")
    stage = Path("out", tag)
    candidate = release.check_assets(stage, tag)
    require(release.sha(old) == prior["sha256"], "upgrade baseline changed")
    run(sys.executable, driver, "--candidate", stage / ASSET, "--previous", old,
        "--output", MEASUREMENTS)
    return check_matrix(release, MEASUREMENTS, candidate, prior["sha256"], driver)


def historical_verify(command):
    # The oldest published driver hardcodes /usr/bin:/bin for its shell
    # examples. Dash's echo rewrites the logfmt input before the CLI sees it.
    if Path("/usr/bin/sh").samefile("/usr/bin/bash"):
        run(*command)
        return
    require(os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and os.environ.get("GITHUB_REF") == "refs/heads/main"
            and Path("/usr/bin/sh").samefile("/usr/bin/dash") and os.getuid() != 0,
            "the historical shell examples require Bash as sh")

    # Limit the bind mount to this verification process tree. Drop privileges
    # before running any code from the tag and pass only the build environment.
    setup = """
        /usr/bin/mount --bind /usr/bin/bash /usr/bin/dash
        test /usr/bin/sh -ef /usr/bin/bash
        uid=$1 gid=$2
        shift 2
        exec /usr/bin/setpriv --reuid="$uid" --regid="$gid" --init-groups --no-new-privs -- "$@"
    """
    keys = ("HOME", "USER", "PATH", "LANG", "TMPDIR", "LD_LIBRARY_PATH",
            "RUSTUP_HOME", "RUSTUP_TOOLCHAIN", "CARGO_HOME", "CARGO_TARGET_DIR",
            "RJAQ_PREBUILT", "PYTHONDONTWRITEBYTECODE")
    env = [f"{key}={os.environ[key]}" for key in keys if key in os.environ]
    print("Historical verification using Bash as sh in a private mount namespace", flush=True)
    subprocess.run(["/usr/bin/sudo", "-n", "/usr/bin/unshare", "--mount", "--propagation", "private",
                    "/usr/bin/dash", "-ec", setup, "release-shell", str(os.getuid()), str(os.getgid()),
                    "/usr/bin/env", "-i", *env, *command], check=True)


def rehearse(release, template, tag, historical, previous, prior):
    with tempfile.TemporaryDirectory() as tmp:
        old = release.previous_asset(Path(tmp), prior, None)
        release.executable(old, previous, prior["sha256"])
        verify = (sys.executable, "scripts/release.py", "verify", tag, "--previous-binary", old)
        if historical and tag == "v0.17.0":
            historical_verify(verify)
        else:
            run(*verify)
        run(sys.executable, "scripts/release.py", "dry-run", tag, "--previous-binary", old,
            "--brew-template", template)
        if historical:
            run(sys.executable, "scripts/release.py", "check", tag)
        return measure(release, tag, old, prior)


def main(template):
    token = os.environ.pop("GH_TOKEN")
    os.environ.pop("PYTHONOPTIMIZE", None)  # The scale checks use assertions.
    require(os.environ["GITHUB_REPOSITORY"].lower() == REPO.lower(), "unexpected repository")
    require(git("rev-parse", "--is-shallow-repository") == "false" and not git("status", "--porcelain"),
            "expected a clean checkout with full history")
    require((template / "bin/brew").resolve(strict=True).is_relative_to(template.resolve()),
            "brew executable outside the template")
    sha = os.environ["GITHUB_SHA"]
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    tag, historical, base = target(os.environ["GITHUB_EVENT_NAME"], os.environ["GITHUB_REF"], sha,
                                   event, os.environ["RELEASE_TAG"])
    if historical:
        require(os.environ["RELEASE_CONTROLLER"] == sha, "use the dispatch commit for historical runs")
        revision = git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}")
        git("merge-base", "--is-ancestor", revision, sha)
        published_release = metadata(f"tags/{tag}", token)
        require(published_release["tag_name"] == tag, "mismatched published tag")
    else:
        revision = sha
        require(freeze(base, revision, tag) == os.environ["RELEASE_CONTROLLER"], "wrong frozen controller")
    controller = Path(__file__).resolve().parents[1]
    run(sys.executable, controller / "tests/release_ci_checks.py")
    if historical:
        run("git", "checkout", "--detach", revision)
    require(git("rev-parse", "HEAD") == revision, "wrong rehearsal revision")
    print("Rehearsing", tag, revision, "historical" if historical else "candidate", flush=True)
    sys.path.insert(0, str(Path("scripts").resolve()))
    import release

    text = release.FORMULA.read_text()
    digest = release.formula_fields(text)["sha256"]
    release.check_formula(text, tag, digest)
    if historical:
        published(published_release, tag, digest)
    previous, prior = release.previous_release(revision, tag)
    published(metadata(f"tags/{previous}" if historical else "latest", token), previous, prior["sha256"])
    for key in ("CI_REPORTS", "JAQ_SOURCE", "JAQ_REFERENCE", "RJAQ_BASELINE", "RATTLE_HOME"):
        os.environ.pop(key, None)
    os.environ.update(RJAQ_CI_FORWARD="1", RJAQ_CI_UPSTREAM="1", RJAQ_CI_SCALE="1",
                      CARGO_TARGET_DIR=str(Path("out/upstream/target").resolve()))
    reports, stage = Path("out/ci"), Path("out", tag)
    require(not any(path.exists() or path.is_symlink() for path in (reports, stage, MEASUREMENTS, Path("out/release-ci"))),
            "stale release output in checkout")
    run("./scripts/ci.sh", "check")
    run(sys.executable, "tests/ci_checks.py")
    run(sys.executable, "tests/release_checks.py")
    run("./scripts/ci.sh", "core")
    release.executable(Path("bazel-bin/rjaq"), tag, digest)
    stable_checks(tag)
    benchmark = rehearse(release, template, tag, historical, previous, prior)
    artifacts = collect(release, reports, stage, tag, revision, previous, prior,
                        published_release if historical else None)
    output = Path("out/release-ci")
    require(benchmark == check_matrix(release, MEASUREMENTS, digest, prior["sha256"],
                                      controller / "scripts/release_bench.py"), "benchmark manifest changed")
    MEASUREMENTS.rename(output / "benchmarks")
    info = dict(source=revision, tree=git("rev-parse", "HEAD^{tree}"), tag=tag, historical=historical,
                controller=os.environ["RELEASE_CONTROLLER"], benchmarks_sha256=benchmark,
                files={name: release.sha(output / name) for name in artifacts})
    (output / "ci.json").write_text(json.dumps(info, indent=2) + "\n")
    print(json.dumps(info, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brew-template", type=Path, required=True)
    try:
        main(parser.parse_args().brew_template)
    except (KeyError, ValueError, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        raise SystemExit(f"Release CI failed: {error}")
