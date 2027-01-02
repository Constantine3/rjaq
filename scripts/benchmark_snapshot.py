"""Prepare a reviewed comparison without rewriting previous observations."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

import benchmark_guard
import benchmark_history
import benchmark_latency
from benchmark_samples import encode, write
from benchmark_sections import MAP
from release_ci import git
from stable_evidence import (CLI, MANIFEST, NATIVE, PRE_BETA_SHA, RAW, RUN_LOCK, TOOLS, load_comparison, peer_digest,
                             read_comparison, read_json, require, schedule, sha)

DOCS = Path("docs")
REPORT = "docs/stable-comparison.md"
PAGES = ("README.md", "README.zh-CN.md", REPORT)
INPUTS = (MANIFEST, RAW, TOOLS)
LOCK = Path("scripts/stable-peers.sha256")


def baseline():
    """Find the last stable comparison on the first-parent line, before a candidate replaced it."""
    commits = git("log", "--first-parent", "--format=%H", "--", str(DOCS / MANIFEST)).splitlines()
    for ref in ["HEAD", *(f"{commit}^1" for commit in commits)]:
        row = subprocess.run(["git", "show", f"{ref}:docs/{MANIFEST}"], capture_output=True, check=False)
        if row.returncode == 0 and read_json(row.stdout)["channel"] == "stable":
            return git("rev-parse", ref)
    raise ValueError("No previous stable comparison on main. Review the initial baseline.")


def prior_comparison(root, original):
    """Compare retained observations from the last broad survey. Never republish a subset."""
    manifest = original["stable.json"]
    if sha(manifest) != PRE_BETA_SHA:
        return load_comparison(root)
    header = read_json(manifest)
    raw, inventory = original["stable.jsonl"], original["stable-tools.json"]
    tools = read_json(inventory)
    require((root / DOCS / RUN_LOCK).read_text() == sha(manifest) + "\n"
            and header["raw_sha256"] == sha(raw) and header["tools_sha256"] == sha(inventory)
            and (root / LOCK).read_text() == peer_digest(tools) + "\n", "changed historical comparison")
    # Restrict only the in-memory view and its temporary checkout. Keep the original
    # files in the archive so the complete old schedule can still be reproduced.
    peers = {name: tools[name] for name in CLI[1:] + NATIVE}
    wanted = {(group, name) for group, _, _, _, names in schedule(peers) for name in names}
    rows = (read_json(line) for line in raw.splitlines())
    retained = [row for row in rows if (row["group"], row["tool"]) in wanted]
    with tempfile.TemporaryDirectory() as tmp:
        view = Path(tmp)
        for name in ("Formula/rjaq.rb", "src/main.rt"):
            write(view / name, (root / name).read_bytes())
        write(view / LOCK, (peer_digest(peers) + "\n").encode())
        return read_comparison(view, header, dict(peers, rjaq=header["rjaq"]), retained)


def previous(revision):
    """Use only files from the old tree. Never import code from a historical checkout."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def restore(name):
            raw = subprocess.check_output(["git", "show", f"{revision}:{name}"])
            write(root / name, raw)
            return raw

        original = {Path(name).name: restore(DOCS / name) for name in INPUTS}
        for name in ("Formula/rjaq.rb", "src/main.rt", LOCK, DOCS / RUN_LOCK,
                     benchmark_history.INVENTORY):
            restore(name)
        if git("ls-tree", revision, "--", str(benchmark_latency.ACTIVE)):
            restore(benchmark_latency.ACTIVE)
        else:
            # The first latency study predates the selector. Its two original
            # files still have to match the pinned inventory of that commit.
            write(root / benchmark_latency.ACTIVE, (benchmark_latency.LEGACY + "\n").encode())
        folder = DOCS / benchmark_latency.active_directory(root)
        for name in ("manifest.json", "samples.jsonl"):
            restore(folder / name)
        data = prior_comparison(root, original)
        return data, benchmark_latency.load_latency(data, root), original


def verify(output, before, old_latency):
    """Recompute the report from raw observations, including every mismatch and failure."""
    header = read_json((output / "stable.json").read_bytes())
    require(header["channel"] == "stable", "Candidate measurements cannot be published")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in INPUTS:
            write(root / "docs" / name, (output / Path(name).name).read_bytes())
        for name in ("Formula/rjaq.rb", "src/main.rt"):
            write(root / name, Path(name).read_bytes())
        survey = read_json((output / "survey.json").read_bytes())
        write(root / LOCK, (survey["peer_digest"] + "\n").encode())
        write(root / "docs" / RUN_LOCK, (sha((root / "docs" / MANIFEST).read_bytes()) + "\n").encode())
        after = load_comparison(root)
    meta = read_json((output / "latency/manifest.json").read_bytes())
    require(meta["base"] == header["release"]["revision"], "Latency measurements for a different tag")
    rows = (read_json(line) for line in (output / "latency/samples.jsonl").read_bytes().splitlines())
    current = benchmark_latency.validate(meta, rows, after, benchmark_latency.directory_for(meta))
    return current["directory"], benchmark_guard.assess(before, after, old_latency, current)


def archive(directory, files):
    """Preserve original bytes. A peer inventory may be identical across releases."""
    known = {item.sha256: name for name, item in benchmark_history.load_inventory().items()}
    additions = {}
    sources = {}
    for path, raw in files.items():
        digest = sha(raw)
        if digest in known:
            require(path.startswith("previous/"), f"Duplicate evidence for {path}")
            sources[path] = known[digest]
            continue
        target = (DOCS / directory / path).as_posix()
        require(not Path(target).exists(), f"Refusing to replace {target}")
        additions[target] = raw
        sources[path] = target
        known[digest] = target
    return additions, sources


def register(directory, additions):
    """Update just the reviewed paths and incoming links. Keep old topic records intact."""
    index = benchmark_history.INVENTORY
    old = MAP.read_text()
    mapping = json.loads(old)
    routes = mapping["incoming"][REPORT]
    next_routes = [f"docs/{directory}/{name}" for name in
                   ("manifest.json", "samples.jsonl", "survey.json", "assessment.json")]
    next_routes += [name for name in routes if name.startswith("#")]
    gap = mapping["unlinked"]
    updated = old.replace(json.dumps(routes), json.dumps(next_routes))
    lines = lambda paths: ",\n".join(f'    "{name}"' for name in paths)
    updated = updated.replace(lines(gap), lines(sorted([*gap, *additions])))
    mapping["incoming"][REPORT] = next_routes
    mapping["unlinked"] = sorted([*gap, *additions])
    require(json.loads(updated) == mapping, "Review the benchmark section map format")
    entries = []
    for name, raw in additions.items():
        write(Path(name), raw)
        entries.append(f"{name}\t{len(raw)}\t{sha(raw)}\n")
    with index.open("a") as out:
        out.writelines(entries)
    MAP.write_text(updated)
    benchmark_latency.ACTIVE.write_text(directory + "\n")


def install(output, revision, approved, *, rehearsal=False):
    before, old_latency, original = previous(revision)
    directory, assessment = verify(output, before, old_latency)
    require(rehearsal or not assessment["review"], f"Manual review needed: {assessment['review']}")
    require(approved == sample_digest(output), "The reviewed observations changed")
    files = {f"previous/{name}": raw for name, raw in original.items()}
    for name in ("manifest.json", "samples.jsonl"):
        files[name] = (output / "latency" / name).read_bytes()
    files["survey.json"] = (output / "survey.json").read_bytes()
    additions, sources = archive(directory, files)
    assessment.update(previous_commit=revision, previous_latency=old_latency["directory"],
                      previous_files={name: sources["previous/" + name] for name in original},
                      observations_sha256=approved)
    additions[f"docs/{directory}/assessment.json"] = encode(assessment)
    register(directory, additions)
    for name in INPUTS:
        (DOCS / name).write_bytes((output / Path(name).name).read_bytes())
    LOCK.write_text(peer_digest(read_json((DOCS / TOOLS).read_bytes())) + "\n")
    (DOCS / RUN_LOCK).write_text(sha((DOCS / MANIFEST).read_bytes()) + "\n")
    subprocess.run([sys.executable, "scripts/benchmark_charts.py"], check=True)
    return set(additions)


def sample_digest(output):
    names = ["stable.json", "stable.jsonl", "stable-tools.json", "survey.json",
             "latency/manifest.json", "latency/samples.jsonl"]
    return sha(encode({name: sha((output / name).read_bytes()) for name in names}))


def retire(tag, *, preflight=False):
    """Drop only generated active views when a version changes. The old commit is the baseline."""
    from stable_report import comparison

    manifest = DOCS / MANIFEST
    if not manifest.exists():
        return
    data = read_json(manifest.read_bytes())
    if "v" + data["rjaq"]["version"] == tag:
        return
    generated = [DOCS / name for name in (MANIFEST, RAW, RUN_LOCK)]
    generated += list(DOCS.glob("stable-*-benchmarks*.svg"))
    from stable_report import comparison_files

    outputs = dict(comparison_files(None))
    for path in [*generated, *outputs]:
        if path in outputs and outputs[path] is None and not path.exists() and not path.is_symlink():
            continue
        require(not path.is_symlink() and
                path.read_bytes() == subprocess.check_output(["git", "show", f"HEAD:{path}"]),
                f"Review local changes in {path} before preparing a candidate")
    if preflight:
        return
    for path in generated:
        path.unlink()
    comparison(None, write=True)
