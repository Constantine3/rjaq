#!/usr/bin/env python3
"""Compare production postconditions in two committed trees using one inventory."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from contract_coverage import inventory_sources


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args])


def commit(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value) or value == "0" * 40:
        raise ValueError("expected a full commit ID")
    return value


def merge_bases(sha, parents):
    # A depth-two checkout contains the trees we measure, but stops at both
    # parents. Fetch only the ancestry of this immutable merge in a separate
    # object store. Never resolve a moving branch or run code from either side.
    if git("rev-parse", "--is-shallow-repository").strip() == b"false":
        return git("merge-base", "--all", *parents).decode().split()
    repository = os.environ["GITHUB_REPOSITORY"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("invalid event repository")
    with tempfile.TemporaryDirectory() as tmp:
        git("init", "--bare", "--quiet", tmp)
        git("-C", tmp, "fetch", "--quiet", "--no-tags", "--no-recurse-submodules",
            "--filter=tree:0", f"https://github.com/{repository}.git", sha)
        return git("-C", tmp, "merge-base", "--all", *parents).decode().split()


def event_base(event, payload, sha, head, parents):
    if commit(sha) != head:
        raise ValueError("checkout differs from the event commit")
    if event == "pull_request":
        pr = payload["pull_request"]
        base, tip = (commit(pr[name]["sha"]) for name in ("base", "head"))
        if len(parents) != 2 or parents[1] != tip:
            raise ValueError("test merge parents differ from the event base and PR head")
        if commit(parents[0]) != base:
            # A behind PR can report its fork point. The event SHA pins both
            # parents. Accept the reported fork point only after proving it.
            number = payload.get("number")
            if (type(number) is not int or number <= 0
                    or os.getenv("GITHUB_REF") != f"refs/pull/{number}/merge"
                    or merge_bases(sha, parents) != [base]):
                raise ValueError("test merge parents differ from the event base and PR head")
            print(f"Verified PR fork point {base}. Comparing against first parent {parents[0]}.")
    elif event == "push":
        if commit(payload["after"]) != sha or parents[:1] != [commit(payload["before"])]:
            raise ValueError("push does not match the checkout and its first parent")
    elif event != "workflow_dispatch":
        raise ValueError(f"unsupported event {event}")
    if not parents:
        raise ValueError("missing first parent for coverage comparison")
    return commit(parents[0])


def production(revision):
    # No checkout or imports from the other revision. Read exact tracked bytes,
    # independent of export attributes, filters and the current working tree.
    sources = {}
    for entry in git("ls-tree", "-rz", "--full-tree", revision, "--", "src").split(b"\0"):
        if not entry or not entry.endswith(b".rt"):
            continue
        info, path = entry.split(b"\t", 1)
        mode, kind, oid = info.split()
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise ValueError(f"expected a regular Rattle file: {path!r}")
        sources[path.decode()] = git("cat-file", "blob", oid.decode())
    return inventory_sources(sources)["production"]


def compare(before, after, summary=None):
    old, size = before["with_ensures"], before["functions"]
    new, count = after["with_ensures"], after["functions"]
    if size <= 0 or count <= 0:
        raise ValueError("cannot compare empty production inventories")
    change = f"{old}/{size} ({old / size:.2%}) -> {new}/{count} ({new / count:.2%})"
    print(f"Production functions with postconditions: {change}", flush=True)
    decreased = new * size < old * count
    if summary:
        with Path(summary).open("a", encoding="utf-8") as out:
            status = "decreased" if decreased else "held or improved"
            print(f"### Production postconditions\n\n{change} — {status}.\n", file=out)
    if decreased:
        raise ValueError("postcondition coverage decreased. Review new functions and lost guarantees.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--ci", action="store_true", help="check the exact GitHub event and checkout")
    mode.add_argument("--base", help="compare a full base commit ID with local HEAD")
    args = parser.parse_args()
    try:
        head = commit(git("rev-parse", "HEAD").decode().strip())
        if args.ci:
            payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
            parents = git("show", "-s", "--format=%P", head).decode().split()
            base = event_base(os.environ["GITHUB_EVENT_NAME"], payload, os.environ["GITHUB_SHA"], head, parents)
        else:
            base = commit(args.base)
            if git("cat-file", "-t", base).strip() != b"commit":
                raise ValueError("base must be a commit")
        print(f"Production contract comparison: {base} -> {head}", flush=True)
        compare(production(base), production(head), os.getenv("GITHUB_STEP_SUMMARY") if args.ci else None)
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Contract comparison failed: {error}")


if __name__ == "__main__":
    main()
