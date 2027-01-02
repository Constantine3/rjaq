"""Replay a reviewed queue and compare committed Rattle tests and pending notes."""

from contextlib import chdir, contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from types import MappingProxyType

import changelog_loss
import merge_queue as queue
import native_loss

ROOT = Path(__file__).resolve().parents[1]
NOTES = (changelog_loss.PAGE,)
ERRORS = (OSError, ValueError, KeyError, IndexError, TypeError, RecursionError, subprocess.CalledProcessError)


@dataclass(frozen=True)
class Retirement:
    name: str
    modules: frozenset
    functions: frozenset = frozenset()
    tests: frozenset = frozenset()
    rules: frozenset = frozenset()


# A deletion is meaningful only across the transition that removes its
# complete implementation. Never infer a retirement from a falling count.
RETIRED = (
    Retirement("JSON workers", frozenset({
        "src/parallel.rt", "src/parallel/dispatch.rt", "src/parallel/query.rt",
        "src/parallel/tests.rt", "src/parallel/worker.rt", "src/json/ranges.rt",
        "src/json/ranges/tests.rt", "src/planner/records.rt",
        "src/planner/tests/records.rt", "src/planner/tests/worker.rt",
    }), functions=frozenset({("src/output.rt", "impl Printer::worker_safe")}),
        tests=frozenset({
            ("src/tests.rt", "json_range_fallback_matches_serial_output_and_diagnostics"),
            ("src/tests.rt", "json_range_offsets_across_split_escapes_and_utf8"),
            ("src/tests.rt", "json_range_preserves_raw_separators_and_ambiguous_numbers"),
        }), rules=frozenset({"rjaq.parallel"})),
    Retirement("XML", frozenset({"src/cli_formats/xml.rt"}), tests=frozenset({
        ("src/tests.rt", "xml_preserves_attribute_quotes_and_entities"),
        ("src/tests.rt", "xml_escapes_literal_less_than_in_text"),
        ("src/tests.rt", "xml_escapes_bare_ampersands_and_preserves_references"),
        ("src/tests.rt", "xml_escapes_cdata_terminators_in_adjacent_text"),
        ("src/tests.rt", "xml_name_ranges_and_processing_instruction_text"),
        ("src/tests.rt", "xml_processing_instruction_targets_and_doctype_names"),
        ("src/tests.rt", "xml_wide_attributes_keep_order_and_independent_updates"),
        ("src/tests.rt", "xml_special_nodes_reject_unrecognised_fields"),
        ("src/tests.rt", "xml_output_checks_declaration_grammar"),
        ("src/tests.rt", "xml_declarations_are_only_allowed_at_the_start_of_a_file"),
        ("src/tests.rt", "xml_doctypes_are_only_allowed_once_before_the_root"),
        ("src/tests.rt", "xml_output_checks_characters_in_raw_fields"),
        ("src/tests.rt", "xml_special_nodes_preserve_their_delimiters"),
    })),
    Retirement("CBOR", frozenset({
        "src/cli_formats/cbor.rt", "src/cli_formats/cbor/digits.rt", "src/cli_formats/cbor/width.rt",
    }), tests=frozenset({
        ("src/tests.rt", "cbor_requires_single_byte_boolean_and_null"),
        ("src/tests.rt", "cbor_preserves_raw_strings_inside_map_keys"),
    })),
    Retirement("REPL", frozenset({"src/eval/repl.rt"})),
)


def retirements(before, after):
    return [r for r in RETIRED if r.modules <= before.keys() and r.modules.isdisjoint(after)]


def label_retirements(rows, before, after):
    for retirement in retirements(before, after):
        for row in rows:
            if row["after"] is None and (row["path"] in retirement.modules or
                                         (row["path"], row["test"]) in retirement.tests):
                row.update(kind="retired", reason=retirement.name)


def git(*args, repo=None):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=repo)


def fetch_history(repo, sha, objects):
    # The checked-out SHA pins the entire graph, including all reviewed heads.
    repository = os.environ["GITHUB_REPOSITORY"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("invalid event repository")
    git("remote", "add", "origin", f"https://github.com/{repository}.git", repo=repo)
    git("fetch", "--quiet", "--no-tags", "--no-recurse-submodules",
        f"--filter={objects}", "origin", sha, repo=repo)


def files(revision, repo=None, *, notes=False, paths=None):
    # Read the raw blobs independent of export attributes or local edits.
    rattle = not notes and paths is None
    if paths is None:
        paths = NOTES if notes else ("src",)
    tree = git("ls-tree", "-rz", "--full-tree", revision, "--", *paths, repo=repo)
    data = {}
    for entry in tree.split(b"\0"):
        if not entry:
            continue
        info, path = entry.split(b"\t", 1)
        if rattle and not path.endswith(b".rt"):
            continue
        mode, kind, oid = info.split()
        if mode not in (b"100644", b"100755") or kind != b"blob":
            label = "Rattle" if rattle else "changelog" if notes else "semantic"
            raise ValueError(f"expected a regular {label} file: {path!r}")
        data[path.decode()] = git("cat-file", "blob", oid.decode(), repo=repo)
    return MappingProxyType(data)


def manifest(pr, base):
    # Match the table written by merge_queue.description. The branch key
    # binds the ordered PR numbers and commit IDs to this exact base.
    branch = pr["head"].get("ref")
    if not isinstance(branch, str) or not branch:
        raise ValueError("missing PR head ref")
    if not branch.startswith("queue/"):
        return {}, {}
    body = pr.get("body")
    if not isinstance(body, str):
        raise ValueError("missing queue description")
    body = body.replace("\r\n", "\n")
    header = "| PR | Reviewed head | Combined tree so far | Checks |\n|---|---|---|---|\n"
    if body.count(header) != 1 or f"\nTest these approved PRs together against {base}.\n" not in body:
        raise ValueError("missing queue table or inconsistent base")
    rows = body.split(header)[1].split("\n\n", 1)[0].splitlines()
    members, trees = [], {}
    for line in rows:
        match = re.fullmatch(r"\| #([1-9][0-9]*) \| ([a-f0-9]{40}) \| ([a-f0-9]{40}) \| [^|]+ \|", line)
        if not match:
            raise ValueError(f"invalid queue member: {line!r}")
        number, head, tree = match.groups()
        members.append(f"{number}@{head}")
        trees[int(number)] = tree
    selection = queue.members(members)
    if branch != queue.branch_name(base, selection):
        raise ValueError("queue branch differs from the ordered members")
    return selection, trees


def merge_step(repo, current, head, *, paired=False):
    # Standalone merges always have to be clean. When the queue provides
    # paired changelog reconstruction, only replay it on integration steps.
    if hasattr(queue, "merge_step"):
        return queue.merge_step(repo, current, head, paired=paired)
    return queue.sha(queue.git(repo, "merge-tree", "--write-tree", current, head))


def replay(repo, base, sha, staged, selection, recorded):
    # Validate every step before issuing a retention report. Reachability
    # alone would accept a different commit with an identical tree.
    first_parents = {}
    current = staged
    for number, head in reversed(selection.items()):
        try:
            parents = queue.git(repo, "show", "-s", "--format=%P %T", current).split()
            if len(parents) != 3 or parents[1] != head or parents[2] != recorded[number]:
                raise ValueError("integration parents or recorded tree differ")
        except (ValueError, subprocess.CalledProcessError) as error:
            raise ValueError(f"queue member #{number}: {error}") from error
        current = parents[0]
        first_parents[number] = current
    if current != base:
        raise ValueError(f"queue member #{next(iter(selection))}: first parent differs from the base")

    standalone = {}
    for number, head in selection.items():
        try:
            standalone[number] = merge_step(repo, base, head)
            tree = merge_step(repo, first_parents[number], head, paired=True)
            if tree != recorded[number]:
                raise ValueError("recomputed tree differs")
        except (ValueError, subprocess.CalledProcessError) as error:
            raise ValueError(f"queue member #{number}: {error}") from error
    if queue.git(repo, "rev-parse", f"{sha}^{{tree}}") != tree:
        raise ValueError("checkout tree differs from the final queue tree")
    return standalone


@contextmanager
def comparisons(pr, base, sha):
    selection, recorded = manifest(pr, base)
    revisions = [("PR", base)]
    if not selection:
        yield None, revisions
        return

    # Isolate merge-tree writes. A full offline copy supplies objects directly.
    # For depth two fetch the pinned ancestry and trees, then reuse checkout
    # blobs and let the promisor supply only other blobs the merges require.
    with tempfile.TemporaryDirectory() as tmp:
        git("init", "--quiet", "--bare", tmp)
        if git("rev-parse", "--is-shallow-repository").strip() == b"true":
            fetch_history(tmp, sha, "blob:none")
        objects = git("rev-parse", "--path-format=absolute", "--git-path", "objects")
        Path(tmp, "objects/info/alternates").write_bytes(objects)
        trees = replay(tmp, base, sha, pr["head"]["sha"], selection, recorded)
        revisions.extend((f"queue member #{number}", tree) for number, tree in trees.items())
        yield tmp, revisions


def compare_pr(pr, base, sha, *, semantic=None):
    errors = []
    with comparisons(pr, base, sha) as (repo, revisions):
        # Standalone queue trees exist only inside this verified replay.
        if semantic is not None:
            for label, before in revisions:
                try:
                    semantic(before, sha, repo)
                except ERRORS as error:
                    errors.append(f"{label} semantic {before} -> {sha}: {error}")
        for name, compare in (("native", native_loss.compare), ("changelog", changelog_loss.compare)):
            notes = name == "changelog"
            try:
                after = files(sha, repo, notes=notes)
            except ERRORS as error:
                errors.append(f"{name} {sha}: {error}")
                continue
            for label, before in revisions:
                context = f"{label} {name} {before} -> {sha}"
                print(context, flush=True)
                try:
                    snapshot = files(before, repo, notes=notes)
                    # Validate links against the trusted documentation tree.
                    with chdir(ROOT):
                        rows = compare(snapshot, after)
                    if not notes:
                        label_retirements(rows, snapshot, after)
                    for row in rows:
                        print(f"{label} {name} {row['kind']} {json.dumps(row, ensure_ascii=False)}")
                    if not notes and any(row["kind"] == "loss" for row in rows):
                        errors.append(f"{context}: native tests or checks removed")
                except ERRORS as error:
                    errors.append(f"{context}: {error}")
    return errors
