"""Resolve a frozen Release CI artifact or a published Linux asset without writing to GitHub."""

import argparse
import io
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from merge_queue import api
from release import check_formula, formula_fields, version
from release_ci import ASSET, PAPERS, REPO, check_paper_archive, git, published
from stable_evidence import digest, read_json, require, sha


def formula(revision, tag):
    text = git("show", f"{revision}:Formula/rjaq.rb")
    checksum = formula_fields(text)["sha256"]
    check_formula(text, tag, checksum)
    require(digest(checksum), "Invalid formula digest")
    return checksum


def identity(tag, revision, checksum, receipt=None):
    base = f"https://github.com/{REPO}"
    url = f"{base}/releases/download/{tag}/{ASSET}" if receipt else f"{base}/tree/{revision}"
    return dict(channel="stable" if receipt else "candidate", release=receipt,
                rjaq=dict(source=base, files={}, version=version(tag), sha256=checksum, url=url,
                          build="release" if receipt else "candidate"))


def public(tag, directory):
    """Resolve the tag and download the public files as an anonymous reader."""
    version(tag)
    latest = api("releases/latest")
    require(latest["tag_name"] == tag, "Superseded or unpublished stable release")
    revision = git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}")
    require(api(f"commits/{tag}")["sha"] == revision, "Remote tag changed")
    git("merge-base", "--is-ancestor", revision, "HEAD")
    checksum = formula(revision, tag)
    require(formula("HEAD", tag) == checksum, "Tag and main disagree on the executable")
    published(latest, tag, checksum)
    receipt = {key: latest[key] for key in ("draft", "prerelease", "tag_name", "published_at")}
    receipt.update(revision=revision, assets=[])
    # Older releases predate the paper. Consult the tag, not a moving checkout.
    papers = PAPERS if git("ls-tree", revision, "--", "paper") else ()
    for name in (ASSET, "SHA256SUMS", "verification.zip", *papers):
        row, = (a for a in latest["assets"] if a["name"] == name)
        url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
        require(row["browser_download_url"] == url and row["state"] == "uploaded", f"Unexpected {name}")
        receipt["assets"].append({key: row[key] for key in ("name", "browser_download_url", "digest")})
        target = directory / name
        subprocess.run(["curl", "-q", "--fail", "--silent", "--show-error", "--location", "--proto", "=https",
                        "--max-time", "300", "--retry", "3", "--output", target, url], check=True)
        raw = target.read_bytes()
        require("sha256:" + sha(raw) == row["digest"], f"Public {name} digest mismatch")
        if name in papers:
            require(raw.startswith(b"%PDF-") and raw.rstrip().endswith(b"%%EOF"), f"Invalid public {name}")
    if papers:
        check_paper_archive(directory / "verification.zip", tag, git("rev-parse", f"{revision}^{{tree}}"),
                            {name: sha((directory / name).read_bytes()) for name in papers})
    require((directory / "SHA256SUMS").read_bytes() == f"{checksum}  {ASSET}\n".encode(),
            "Published checksum list differs from the formula")
    (directory / ASSET).chmod(0o700)
    return identity(tag, revision, checksum, receipt)


def release_run(run, tag, revision):
    require(run["head_repository"]["full_name"] == REPO and run["head_branch"] == "release/" + version(tag)
            and run["head_sha"] == revision and run["event"] in ("push", "workflow_dispatch")
            and run["path"] == ".github/workflows/release.yml" and run["status"] == "completed"
            and run["conclusion"] == "success", "Expected a passing frozen Release CI run")


def candidate(run, directory):
    revision = run["head_sha"]
    tag = "v" + run["head_branch"].removeprefix("release/")
    release_run(run, tag, revision)
    require(git("rev-parse", "refs/remotes/origin/" + run["head_branch"]) == revision
            and not git("tag", "--list", tag), "Stale or already published candidate")
    expected = formula(revision, tag)
    name = f"release-{run['id']}-{run['run_attempt']}"
    listing = api(f"actions/runs/{run['id']}/artifacts?name={name}")
    artifact, = [a for a in listing["artifacts"] if a["name"] == name and not a["expired"]]
    raw = subprocess.check_output(["gh", "api", "--hostname", "github.com",
                                   f"repos/{REPO}/actions/artifacts/{artifact['id']}/zip"])
    require(artifact["digest"] == "sha256:" + sha(raw), "Release CI archive digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        require(all(archive.namelist().count(name) == 1 for name in ("ci.json", ASSET)),
                "Invalid Release CI archive members")
        info = read_json(archive.read("ci.json"))
        binary = archive.read(ASSET)
        require(info["tag"] == tag and info["source"] == revision and info["historical"] is False
                and info["tree"] == git("rev-parse", f"{revision}^{{tree}}")
                and info["files"][ASSET] == sha(binary) == expected, "Unrelated Release CI evidence")
    (directory / ASSET).write_bytes(binary)
    (directory / ASSET).chmod(0o700)
    return identity(tag, revision, expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        print(json.dumps(public(args.tag, Path(scratch)), indent=2))
