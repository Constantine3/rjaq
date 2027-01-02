#!/usr/bin/env python3
"""Compare production postconditions in two committed trees using one inventory."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from contract_coverage import inventory_sources, summary as totals
from retention import ERRORS, compare_pr, fetch_history, files, git, retirements
import printed_rules as printed
import semantic_coverage as semantic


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
    with tempfile.TemporaryDirectory() as tmp:
        git("init", "--bare", "--quiet", tmp)
        fetch_history(tmp, sha, "tree:0")
        return git("-C", tmp, "merge-base", "--all", *parents).decode().split()


def event_base(event, payload, sha, head, parents):
    if commit(sha) != head:
        raise ValueError("checkout differs from the event commit")
    if event == "pull_request":
        pr = payload["pull_request"]
        try:
            base, tip = (commit(pr[name]["sha"]) for name in ("base", "head"))
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("missing or invalid event PR base or head") from error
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


def production_delta(before, after, summary=None):
    old = inventory_sources(before)["functions"]
    new = inventory_sources(after)["functions"]
    remaining = {(row["file"], row["function"]) for row in new}
    for retired in retirements(before, after):
        keep = [row for row in old if row["file"] not in retired.modules and
                (row["file"], row["function"]) not in retired.functions - remaining]
        print(f"Retired {retired.name}: {totals(old)} -> {totals(keep)} before comparing retained code")
        old = keep
    compare(totals(old), totals(new), summary)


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


def semantic_snapshot(revision, repo, *, previous=False):
    data = files(revision, repo, paths=semantic.INPUTS + printed.INPUTS)
    if semantic.RULES not in data:
        # Old trees and synthetic histories predate the entire inventory.
        if any(name in data for name in (semantic.REPLAY, semantic.MUTATIONS, "scripts/semantic_coverage.py",
                                         printed.MANIFEST, printed.CHECKER)):
            raise ValueError(f"{revision} missing {semantic.RULES}")
        return None, None
    sources = files(revision, repo)
    rules = semantic.inventory(data, sources, previous=previous)
    if printed.MANIFEST not in data:
        if printed.CHECKER in data or b"PRINTED_CASES" in data[semantic.REPLAY]:
            raise ValueError(f"{revision} missing {printed.MANIFEST}")
        return rules, None
    if printed.CHECKER not in data:
        raise ValueError(f"{revision} missing {printed.CHECKER}")
    return rules, printed.review(data, sources, rules, previous=previous)


JQ_INPUTS = ("tests/jq/cases.jsonl", "tests/jq/gaps.jsonl", "tests/jq/modules.json")


def observation_predecessor(row):
    """Recognize reviewed diagnostic changes and the upstream multi-seed fix.

    For diagnostic changes keep the complete message. In particular a new
    mismatch, a changed message or a regression from jq still fails.
    """
    try:
        name, channel, value = json.loads(row)
    except (ValueError, TypeError):
        return None
    if name == "jq.reduce/17" and channel == "stdout" and value == "0\n1\n":
        # jqlang/jq#3633 restores the source input on the second seed.
        # 1.8.2 still differs, so keep its exact output gap visible.
        return json.dumps([name, channel, "6\n2\n4\n0\n7\n3\n5\n1\n"]).encode()
    if channel != "stderr":
        return None
    if name == "jq.test:2558" and value == {
        "bytes": 20096, "sha256": "98d2199056d67003d6e576e54d4e174f60e83ecffbe56d8e5427a776429b74cd",
    }:
        # The 20KB nested value is recorded by digest, including its header.
        prior = {"bytes": 20077, "sha256": "dec17c9c15a3e916a7f6894ff06857e1d787d8888808c6d1d18835ab2c983fec"}
    elif name == "probe.effect/index" and value == (
        "jq: error (at <stdin>:1): Expected another array element at line 1, column 4\n"
    ):
        # jq 1.8.2 reports line 0 for a first record without LF. The
        # upstream reader now counts that record. Keep both observations.
        prior = "Error: input starting at line 1: expected JSON value at byte 3\n"
    elif name in ("jq.reduce/8", "jq.reduce/13") and value == "jq: error (at <stdin>:1) (not a string): 2\n":
        prior = "Error: 2\n"
    elif name in {
        "base64.test:26", "base64.test:35", "jq.test:1625", "jq.test:1629", "jq.test:1733",
        "jq.test:1851", "jq.test:1855", "jq.test:2315", "jq.test:2403", "jq.test:2435",
        "jq.test:2439", "jq.test:2443", "jq.test:2447", "jq.test:2451", "jq.test:2463",
        "jq.test:2467", "manonig.test:27", "onig.test:18", "onig.test:36", "onig.test:128",
        "probe.issue/848/bound-target", "probe.issue/851/erased", "probe.issue/856/label",
        "probe.issue/856/try", "probe.issue/856/constructed", "probe.issue/857/true",
    } and isinstance(value, str) and value.startswith("jq: error (at <stdin>:1): "):
        prior = "Error: " + value.removeprefix("jq: error (at <stdin>:1): ")
    else:
        return None
    return json.dumps([name, channel, prior], ensure_ascii=False).encode()


# jqlang/jq#3888 fixes break escaping a protected expression. With jq's
# right-first operators the right-hand break exits the label before the
# left error can fire. Keep the pinned 1.8.2 observation and the two
# measured differences. This transition applies only to the old product.
BREAK_CASE = json.dumps([
    "jq.catch/9", "-ec", 'label $o | (try (error("E") + (try break $o catch 9)) catch .),42',
    "10\n", [0, '"E"\n42\n', ""],
]).encode()
OLD_PRODUCT = {b'["jq.catch/8", "stdout", "3\\n"]', b'["probe.product/original", "stdout", "[11,21,12,22]\\n"]'}
UPSTREAM_BREAK = {b'["jq.catch/9", "exit", 4]', b'["jq.catch/9", "stdout", ""]'}


def retain_jq(before, after):
    # A green replay must not be obtained by deleting the case, changing the
    # oracle or adding the new behavior to the recorded differences.
    if not before:
        return  # Trees before the initial audited baseline.
    cases, gaps, modules = JQ_INPUTS
    if not all(k in before and k in after for k in JQ_INPUTS):
        raise ValueError("Missing jq compatibility fixtures")
    if before[modules] != after[modules]:
        raise ValueError("Pinned jq modules changed")
    for name, old, new, error in (
        (cases, before, after, "Lost or changed jq case"),
        (gaps, after, before, "New or changed jq difference"),
    ):
        known = set(new[name].splitlines())
        lost = set(old[name].splitlines()) - known
        if name == gaps:
            lost = {row for row in lost if observation_predecessor(row) not in known}
            if (lost == UPSTREAM_BREAK and BREAK_CASE in before[cases].splitlines()
                    and OLD_PRODUCT <= known - set(after[gaps].splitlines())):
                continue
        if lost:
            raise ValueError(f"{error}: {min(lost)[:120]!r}")


def semantic_delta(base, head, repo=None):
    retain_jq(files(base, repo, paths=JQ_INPUTS), files(head, repo, paths=JQ_INPUTS))
    before, previous_rows = semantic_snapshot(base, repo, previous=True)
    after, current_rows = semantic_snapshot(head, repo)
    if before and after and before.keys() - after.keys():
        for retired in retirements(files(base, repo), files(head, repo)):
            for key in sorted((before.keys() - after.keys()) & retired.rules):
                print(f"Retired semantic rule {key} with {retired.name}", flush=True)
                del before[key]
    change = semantic.compare(before, after)
    rows = printed.compare(previous_rows, current_rows)
    for line in rows:
        print(line, flush=True)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if change and summary:
        with Path(summary).open("a", encoding="utf-8") as out:
            print(f"### Semantic candidates against `{base[:12]}`\n\n{change}. "
                  "See core for the verified count.\n", file=out)
            for line in rows:
                print(f"- {line}", file=out)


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
            event = os.environ["GITHUB_EVENT_NAME"]
            base = event_base(event, payload, os.environ["GITHUB_SHA"], head, parents)
            if event == "pull_request":
                for parent in parents:
                    if git("cat-file", "-t", parent).strip() != b"commit":
                        raise ValueError(f"missing test merge parent {parent}")
        else:
            base = commit(args.base)
            if git("cat-file", "-t", base).strip() != b"commit":
                raise ValueError("base must be a commit")
        print(f"Production contract comparison: {base} -> {head}", flush=True)
        errors = []
        try:
            production_delta(files(base), files(head), os.getenv("GITHUB_STEP_SUMMARY") if args.ci else None)
        except ERRORS as error:
            errors.append(str(error))
        if args.ci and event == "pull_request":
            errors.extend(compare_pr(payload["pull_request"], base, head, semantic=semantic_delta))
        else:
            try:
                semantic_delta(base, head)
            except ERRORS as error:
                errors.append(f"semantic {base} -> {head}: {error}")
        if errors:
            raise ValueError("\n".join(errors))
    except ERRORS as error:
        sys.exit(f"Contract comparison failed: {error}")


if __name__ == "__main__":
    main()
