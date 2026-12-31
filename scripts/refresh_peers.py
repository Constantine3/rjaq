"""Survey stable peers and stage verified upgrades in a private cache.

Only the caller can approve a new cohort. No package is executed, no query
is substituted, and the checked-in inventory and its lock are never written.
"""

import gzip
import hashlib
import re
import stat
import subprocess
import tarfile
import zipfile
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from stable_evidence import check_programs, digest, peer_digest, read_json, require

VARIANTS = {"tq-raised": "tq", "duckdb-single": "duckdb", "duckdb-eight": "duckdb"}
LIMIT = 1 << 30
CURL = ["curl", "-q", "--proto", "=https", "--proto-redir", "=https", "--fail", "--silent",
        "--show-error", "--retry", "2", "--max-time", "240"]
FIELDS = """{isDraft isPrerelease tagCommit{oid} tagName url publishedAt
             releaseAssets(first:100){nodes{name downloadUrl size digest}}}"""


def repositories(peers, python_tag):
    # Check Python Polars against its own release channel, even on days when
    # its CLI or Rust package happens to be the repository's latest release.
    requests = []
    for name, tool in peers.items():
        project = tool["project"]
        require(re.fullmatch(r"[\w.-]+/[\w.-]+", project) and re.fullmatch("[a-z][a-z0-9]*", name)
                and tool["source"] == f"https://github.com/{project}", f"{name}: invalid project")
        owner, repo = project.split("/")
        release = f'release(tagName:"{python_tag}")' if name == "polars" else "latestRelease"
        requests.append(f'{name}:repository(owner:"{owner}",name:"{repo}"){{url '
                        'defaultBranchRef{target{oid}} readme:object(expression:"HEAD:README.md"){oid} '
                        f'stable:{release}{FIELDS}}}')
    result = {}
    for start in range(0, len(requests), 6):
        query = "{" + " ".join(requests[start:start + 6]) + "}"
        command = ["gh", "api", "--hostname", "github.com", "graphql", "-f", "query=" + query]
        reply = read_json(subprocess.check_output(command))
        require(not reply.get("errors"), "Incomplete upstream release survey")
        result.update(reply["data"])
    require(set(result) == set(peers), "Unexpected upstream release response")
    return result


def wheels(tool):
    assets = []
    versions = set()
    for package, pinned in zip(("polars-runtime-32", "polars"), tool["assets"], strict=True):
        source = f"https://pypi.org/pypi/{package}/json"
        info = read_json(subprocess.check_output([*CURL, "--max-filesize", "33554432", source]))
        version = info["info"]["version"]
        require(re.fullmatch(r"\d+\.\d+\.\d+", version) and not info["info"]["yanked"],
                f"{package}: no stable wheel")
        versions.add(version)
        expected = pinned["name"].replace(tool["tag"].removeprefix("py-"), version)
        files = [f for f in info["urls"] if f["filename"] == expected and not f["yanked"]]
        require(len(files) == 1 and re.fullmatch(r"https://files\.pythonhosted\.org/packages/[a-f0-9/]+/"
                + re.escape(expected), files[0]["url"]), f"{package}: review wheel name or location")
        row = files[0]
        assets.append(dict(name=expected, url=row["url"], sha256=row["digests"]["sha256"], bytes=row["size"],
                           timestamp=row["upload_time_iso_8601"]))
    require(len(versions) == 1, "Polars package and runtime releases disagree")
    return "py-" + versions.pop(), assets


def next_name(value, old, new):
    if not value:
        return value
    return value.replace(old.removeprefix("v"), new.removeprefix("v"))


def github_asset(name, tool, release):
    tag = release["tagName"]
    pinned, = tool["assets"]
    filename = next_name(pinned["name"], tool["tag"], tag)
    url = f'{tool["source"]}/releases/download/{tag}/{filename}'
    rows = [a for a in release["releaseAssets"]["nodes"] if a["name"] == filename]
    require(len(rows) == 1 and rows[0]["downloadUrl"] == url, f"{name}: review Linux asset selection")
    row = rows[0]
    sha = row["digest"]
    if sha is None:
        # Some old uploads predate publisher digests. Only the original,
        # independently reviewed bytes of these releases may be reused.
        require(name in ("jp", "jj", "dsq") and tag == tool["tag"] and not pinned["published_sha256"],
                f"{name}: missing release asset SHA-256")
    else:
        require(re.fullmatch("sha256:[0-9a-f]{64}", sha), f"{name}: invalid release digest")
        sha = sha[7:]
    return dict(name=filename, url=url, bytes=row["size"], published_sha256=sha,
                sha256=sha or pinned["sha256"], member=next_name(pinned.get("member"), tool["tag"], tag))


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(cache, asset):
    expected, size = asset["sha256"], asset["bytes"]
    require(digest(expected) and type(size) is int and 0 < size <= LIMIT, "Invalid upstream artifact")
    target = cache / expected
    if not target.exists():
        with NamedTemporaryFile(dir=cache) as temp:
            subprocess.run([*CURL, "--location", "--max-filesize", str(size), "--output", temp.name, asset["url"]],
                           check=True)
            source = Path(temp.name)
            require(source.stat().st_size == size and file_hash(source) == expected, "Download digest mismatch")
            target.hardlink_to(source)
    require(target.is_file() and not target.is_symlink() and target.stat().st_size == size
            and file_hash(target) == expected, "Cached artifact differs from upstream")
    return target


def copy_limited(stream, target):
    with target.open("xb") as out:
        while chunk := stream.read(1024 * 1024):
            require(out.tell() + len(chunk) <= LIMIT, "Unexpected unpacked size")
            out.write(chunk)


def unpack(archive, asset, target, member):
    # Never extract arbitrary paths, symlinks, or extra binaries from a package.
    name = asset["name"]
    if not member:
        with archive.open("rb") as source:
            copy_limited(source, target)
    elif name.endswith((".tar.gz", ".tar.xz")):
        with tarfile.open(archive, "r|*") as files:
            found = False
            for item in files:
                if item.name == member:
                    require(item.isfile() and not found, "Invalid or ambiguous tar member")
                    with files.extractfile(item) as source:
                        copy_limited(source, target)
                    found = True
            require(found, "Missing tar member")
    elif name.endswith((".zip", ".whl")):
        with zipfile.ZipFile(archive) as files:
            matches = [item for item in files.infolist() if item.filename == member]
            require(len(matches) == 1 and not stat.S_ISLNK(matches[0].external_attr >> 16), "Invalid zip member")
            with files.open(matches[0]) as source:
                copy_limited(source, target)
    else:
        require(name == member + ".gz", "Unknown compression format")
        with gzip.open(archive, "rb") as source:
            copy_limited(source, target)


def elf_identity(program):
    # Inspect metadata only. Never invoke a downloaded program or a package installer.
    with program.open("rb") as source:
        header = source.read(20)
    require(header.startswith(b"\x7fELF\x02\x01") and header[18:] == b"\x3e\x00", "Expected x86-64 ELF")
    info = subprocess.check_output(["readelf", "-Wln", program], env={"LC_ALL": "C"}, timeout=30)
    result = {}
    if match := re.search(rb"Build ID: ([0-9a-f]+)", info):
        result["build_id"] = match[1].decode()
    if match := re.search(rb"Requesting program interpreter: (/[^\]]+)\]", info):
        result["elf_interpreter_name"] = Path(match[1].decode()).name
    return result


def upgrade(cache, name, tool, paths, release, assets, observed):
    tag = release["tagName"]
    with TemporaryDirectory(dir=cache) as staging:
        dest = Path(staging)
        if name == "polars":
            packages = {}
            for key, item in zip(("runtime_wheel", "polars_wheel"), assets, strict=True):
                packages[key] = download(cache, item)
                paths[key] = str(packages[key])
            for key, package, member in (
                ("program", "runtime_wheel", "_polars_runtime_32/_polars_runtime.abi3.so"),
                ("runtime_init", "runtime_wheel", "_polars_runtime_32/__init__.py"),
                ("polars_init", "polars_wheel", "polars/__init__.py"),
            ):
                item = assets[int(package == "polars_wheel")]
                (dest / member).parent.mkdir(exist_ok=True)
                unpack(packages[package], item, dest / member, member)
                paths[key] = str(dest / member)
            tool["files"] = {key: file_hash(Path(paths[key])) for key in tool["files"]}
        else:
            item, = assets
            unpack(download(cache, item), item, dest / name, item["member"])
            paths["program"] = str(dest / name)
        program = Path(paths["program"])
        identity = elf_identity(program)
        if tool.get("elf_interpreter_name"):
            require(identity.get("elf_interpreter_name") == tool["elf_interpreter_name"],
                    f"{name}: review the new loader")
        program_hash = file_hash(program)
        program.chmod(0o700)
        target = cache / "-".join([name, *(a["sha256"] for a in assets)])
        if not target.exists():
            dest.rename(target)
        require(not target.is_symlink(), "Invalid extraction directory")
        for key, path in paths.items():
            if Path(path).is_relative_to(dest):
                cached = target / Path(path).relative_to(dest)
                require(cached.resolve() == cached, "Unexpected symlink in cached executable path")
                paths[key] = str(cached)
        tool.update(sha256=program_hash, assets=assets, archive_sha256=assets[0]["sha256"],
                    url=assets[0]["url"], tag=tag, build=release["tagCommit"]["oid"], observed_utc=observed,
                    version=tag, release=release["url"], released_utc=release["publishedAt"])
        tool["commit_url"] = tool["source"] + "/commit/" + tool["build"]
        if "asset_listing" in tool:
            tool["asset_listing"] = tool["source"] + "/releases/expanded_assets/" + tag
        # Do not claim to have run a version probe against a newly downloaded executable.
        for key in ("version_output", "build_id", "elf_interpreter_name", "checksum_sha256", "checksum_url", "integrity"):
            tool.pop(key, None)
        tool.update(identity)


def version(tag):
    match = re.fullmatch(r"((?:[a-z]+-)?v?)(\d+\.\d+\.\d+)", tag)
    require(match, "Review nonstandard release tag")
    return match[1], tuple(map(int, match[2].split(".")))


def prepare(tools, paths, cache):
    """Return candidate tools, private path mapping and a path-free public survey."""
    peers = {k: v for k, v in tools.items() if k not in VARIANTS}
    require(set(paths) == set(peers) | {"rjaq"}, "Unexpected private peer inventory")
    check_programs(peers, {k: paths[k] for k in peers})
    tools, paths = deepcopy(tools), deepcopy(paths)
    cache = Path(cache).resolve()
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    observed = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    python_tag, packages = wheels(peers["polars"])
    projects = repositories(peers, python_tag)
    survey = {}
    for name, pinned in peers.items():
        repo = projects[name]
        require(repo and repo["url"] == pinned["source"] and repo.get("stable"), f"{name}: missing stable release")
        release = repo["stable"]
        tag = release["tagName"]
        require(repo.get("defaultBranchRef") and repo.get("readme")
                and re.fullmatch("[0-9a-f]{40}", repo["readme"]["oid"])
                and re.fullmatch("[0-9a-f]{40}", repo["defaultBranchRef"]["target"]["oid"]),
                f"{name}: review upstream documentation")
        old, latest = version(pinned["tag"]), version(tag)
        require(old[0] == latest[0] and latest[1] >= old[1]
                and not release["isDraft"] and not release["isPrerelease"]
                and release["url"] == f'{pinned["source"]}/releases/tag/{tag}'
                and release["tagCommit"] and re.fullmatch("[0-9a-f]{40}", release["tagCommit"]["oid"])
                and release["publishedAt"] >= pinned["released_utc"], f"{name}: review release identity")
        if name == "polars":
            require(tag == python_tag, "Polars release does not match PyPI")
            assets = packages
        else:
            assets = [github_asset(name, pinned, release)]
        current = tools[name]
        changed = tag != pinned["tag"]
        if changed:
            upgrade(cache, name, current, paths[name], release, assets, observed)
        else:
            require(release["tagCommit"]["oid"] == pinned["build"]
                    and release["publishedAt"] == pinned["released_utc"]
                    and all(a[k] == b[k] for a, b in zip(assets, pinned["assets"], strict=True)
                            for k in ("name", "url", "bytes", "sha256")), f"{name}: stable artifact changed in place")
        survey[name] = dict(source=current["source"], release=current["release"], tag=tag, build=current["build"],
                            readme=repo["url"] + "/blob/" + repo["defaultBranchRef"]["target"]["oid"] + "/README.md",
                            readme_blob=repo["readme"]["oid"], url=current["url"], sha256=current["sha256"],
                            archive_sha256=current["archive_sha256"], previous_tag=pinned["tag"],
                            decision="upgrade" if changed else "retain")
    for key, base in VARIANTS.items():
        require({k: v for k, v in tools[key].items() if k != "queries"} ==
                {k: v for k, v in peers[base].items() if k != "queries"}, f"{key}: unexpected alias identity")
        tools[key] = dict(tools[base], queries=tools[key]["queries"])
    check_programs({k: tools[k] for k in peers}, {k: paths[k] for k in peers})
    return tools, paths, dict(observed_utc=observed, tools=survey, variants=VARIANTS.copy(),
                              peer_digest=peer_digest(tools))
