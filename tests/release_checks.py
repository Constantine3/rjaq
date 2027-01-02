"""Exercise the release guards without a compiler, Homebrew or network."""
from copy import deepcopy
from dataclasses import asdict
from functools import lru_cache
import io
import json
import math
import os
from pathlib import Path
import random
import re
import select
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import release
import ci_forward
import ci_scale
from build_comparison_checks import sample as log_sample
import long_logs
import discovery
import nested_input
import replay_input_rss
import stream_scale
import upgrade
from upstream import inventory


# Independent fixtures for sorted long names joined by LF without a trailing LF.
# Keep the published inventory separate from the current source CLI.
OPTIONS = dict(count=43, sha256="068fafad87b73a1287ee5d854daaba432e36cab27423dd26d78608cea374c71a")
ROW_LIMIT_OPTIONS = dict(count=44, sha256="9e596a9531ed94ec80d63f388fa1870210d1833e3396292bc7216c63db035b56")
SOURCE_OPTIONS = dict(count=50, sha256="966c09627d875cf44294ad2e2e58f08a56f9ed06acf445bb03ba544cd8e1ca19")


def check_download_example(path, heading, tag):
    """Check the published recipe as text. Never run commands from a guide."""
    def require(ok, fact):
        release.require(ok, f"{path}: direct download {fact}")

    # A shell output comment such as "# rjaq 1.2.3" is not a Markdown heading.
    sections = []
    depth, fence, commented = 0, "", False
    raw_html = ""
    # Only LF and CRLF end command lines. Python's splitlines and unrestricted
    # strip would also accept separators that the shell reads as data.
    text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if not fence and not commented:
            # In raw HTML blocks even a fenced recipe is literal text.
            if not raw_html and (opening := re.match(r" {0,3}<(pre|script|style|textarea)(?=[ \t>]|$)", line, re.I)):
                raw_html = opening[1].lower()
            if raw_html:
                if f"</{raw_html}>" in line.lower():
                    raw_html = ""
                continue
            # A second visible recipe can use a Setext heading. These
            # guides require a single hash-prefixed heading for the recipe.
            if index + 1 < len(lines) and re.fullmatch(r" {0,3}" + re.escape(heading) + r"[ \t]*", line):
                require(not re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", lines[index + 1]),
                        "needs one section with a hash-prefixed heading, found an underlined title")
        if not fence and (commented or "<!--" in line):
            require(not depth, "instructions must be visible outside HTML comments")
            if "-->" in line or "<!--" in line:
                commented = line.rfind("<!--") > line.rfind("-->")
            continue
        if marker := re.fullmatch(r" {0,3}(`{3,}|~{3,})(.*)", line):
            run, suffix = marker.groups()
            if fence:
                if run.startswith(fence) and not suffix.strip(" \t"):
                    fence = ""
            elif run[0] == "~" or "`" not in suffix:
                fence = run
        if not fence and (title := re.fullmatch(r" {0,3}(#{1,6})(?:[ \t]+(.*))?", line)):
            # A separated run of closing hashes is decoration in an ATX heading.
            name = re.sub(r"[ \t]+#+[ \t]*$", "", title[2] or "").rstrip(" \t")
            if name == heading:
                depth = len(title[1])
                sections.append([])
            elif len(title[1]) <= depth:
                depth = 0
        elif depth:
            sections[-1].append(line)
    require(len(sections) == 1, "needs one section")
    section = sections[0]
    fences = [i for i, line in enumerate(section) if line.lstrip(" \t").startswith(("```", "~~~"))]
    require([section[i] for i in fences] == ["```sh", "```"], "needs one shell example")
    start, end = fences
    version = release.version(tag)
    link = f"[rjaq {version}]({release.DOWNLOAD.removesuffix('/download')}/tag/{tag})"
    prose = "\n".join(section[:start] + section[end + 1:])
    # Four spaces or a tab at the start of a paragraph make an indented code block.
    first = next((line for line in section[:start] if line.strip(" \t")), "")
    require(re.match(r" {0,3}" + re.escape(link), first) and prose.count("/releases/") == 1,
            f"release link must be {link}")

    # Check the complete chain in order, including the status guards. A correct
    # filename in a comment or an unused assignment cannot validate a command.
    recipe = [
        ("URL", f"url={release.DOWNLOAD}/{tag}"),
        ("binary download", f'curl -fLO "$url/{release.ASSET}" &&'),
        ("checksum download", 'curl -fLO "$url/SHA256SUMS" &&'),
        ("checksum verification", "sha256sum -c SHA256SUMS &&"),
        ("installed binary", f'install -Dm755 {release.ASSET} "$HOME/.local/bin/rjaq" &&'),
        ("PATH", 'export PATH="$HOME/.local/bin:$PATH" &&'),
        ("version command", "rjaq --version"),
        ("version output", f"# rjaq {version}"),
    ]
    lines = [line.strip(" \t") for line in section[start + 1:end] if line.strip(" \t")]
    for i, (fact, expected) in enumerate(recipe):
        require(i < len(lines) and lines[i] == expected, f"{fact} must be {expected}")
    require(len(lines) == len(recipe), "has extra commands or output")


def upstream_rows(digest):
    # Test names are local to a suite. Some tests have multiple invocations.
    return [dict(suite=suite, case=i, test=f"test_{min(i, tests)}",
                 revision=inventory.REV, binary_sha256=digest, passed=True)
            for suite, (tests, cases) in inventory.RELEASE.items()
            for i in range(1, cases + 1)]


def performance_rows():
    """Small stand-ins for the four ci.sh outputs, independent of the validator."""
    def row(repeats=3, *, spill=False, **identity):
        # The two medians come from different samples. The group time and
        # comparison RSS round ties to even. Rates use the full 5.0625 ms.
        samples = [[20, 3.1875], [5.0625, 4], [10.125, 2], [8, 1], [25, 5]]
        ms, peak = (10.12, 3.19) if "groups" in identity else (10.125, 3.188)
        return dict(identity, bytes=1 << 20, samples=samples[:repeats], ms=ms, peak_MiB=peak,
                    throughput_MiB_s=[50, 197.531, 98.765, 125, 40][:repeats],
                    group_stats=dict(limit_bytes=identity.get("max_group_bytes", 1 << 20), peak_bytes=0,
                                     spill_bytes=100 if spill else 0, merge_passes=2 if spill else 0))

    def comparisons(cases, repeats=3, *, spill=False):
        return [row(repeats, spill=spill, case=case, program=program, version=version) for case in cases
                for program, version in [("rjaq", "rjaq 1.2.3"), ("before", "rjaq 0.10.0")]]

    return {
        "groups": [row(groups=groups, query=query, max_group_bytes=4 << 20)
                   for groups in (200_000, 1_000_000)
                   for query in ("group_by(.call_id) | length",
                                 "group_by(.call_id) | map(max_by(.seq) | .tokens) | add")],
        "budgets": comparisons(["nested distinct", "output objects", "nested arrays", "pipeline fold",
                                "regroup", "response chunks", "shared budget"], 5, spill=True),
        "summaries": comparisons(f"{case} {scale}x" for case in ("provider usage", "MCP tools", "MCP counts")
                                 for scale in (1, 4, 16)),
        "traces": comparisons(f"{case} {traces}x{width}" for case in ("latest trace", "span edges")
                              for traces, width in [(128, 1), (512, 1), (2048, 1), (1, 1), (1, 16), (1, 128)]),
    }


def jsonl(rows):
    return "".join(json.dumps(row) + "\n" for row in rows).encode()


def scale_text_fixtures():
    stream = [f"{label}, 2.50 MiB peak RSS, {' '.join([*flags, query])}\n"
              for label, cases in stream_scale.scenarios().items() for flags, query, _ in cases]
    response = dict(file="<stdin>", plan="aggregate", input_rows=49152, group_count=1, output_rows=1,
                    limit_bytes=1048576, peak_bytes=1000000, spill_bytes=1600000000,
                    merge_write_bytes=960000000, encoded_rows=49152, payload_buffers=150000,
                    peak_group_rows=0, merge_passes=4, peak_merge_bytes=73500, peak_accumulator_bytes=524288,
                    peak_pipeline_bytes=0, peak_output_bytes=32768, output_bytes=402653185, materialized=False)
    prefix = "384 MiB response matched under a 320 MiB address space limit "
    return stream, prefix, response


def formula_text(fields):
    body = "".join(f'  {key} "{value}"\n' for key, value in fields.items())
    return "class Rjaq < Formula\n" + body + "end\n"


class ReleaseChecks(unittest.TestCase):
    def test_license_files(self):
        def git(repo, *args):
            return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()

        def tree(repo, names):
            repo.mkdir(exist_ok=True)
            git(repo, "init", "-q")
            for name in names:
                path = repo / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(name.encode())
            git(repo, "add", "--", *names)
            return git(repo, "write-tree")

        with tempfile.TemporaryDirectory() as tmp, patch.object(release, "ROOT", Path(tmp)):
            root = release.ROOT
            upstream = root / ".rattle"
            project = ("LICENSE", "THIRD_PARTY_NOTICES.md",
                       "docs/licenses/jaq-MIT.txt")
            library = "rattle/library/core/src/third_party/unicode/LICENSE"
            other = "rattle/library/third_party/wide/LICENSE-APACHE.txt"
            notices = ("LICENSE", "NOTICE", "rattle/LICENSE", "rattle/NOTICE", library, other)
            revision = tree(root, project)
            toolchain = tree(upstream, (*notices, "rattle/library/code.rt", "bootstrap/LICENSE"))
            (root / "LICENSE").write_bytes(b"edited")
            (root / "THIRD_PARTY_NOTICES.md").write_bytes(b"working copy")
            (upstream / library).with_name("NOTICE").write_bytes(b"untracked")
            (upstream / other).unlink()
            (upstream / other).symlink_to(root / "LICENSE")
            git(upstream, "add", "--", other)
            self.assertEqual(release.license_files(revision, toolchain), {
                **{"licenses/" + name: name.encode() for name in project},
                **{"licenses/rattle/" + name: name.encode() for name in notices},
            })
            with self.assertRaisesRegex(ValueError, "regular license file"):
                release.license_files(revision, git(upstream, "write-tree"))
            for name in ("LICENSE", "THIRD_PARTY_NOTICES.md", "docs/licenses/jaq-MIT.txt"):
                git(root, "update-index", "--force-remove", "--", name)
                with self.subTest(missing=name), self.assertRaisesRegex(ValueError, "missing license file"):
                    release.license_files(git(root, "write-tree"), toolchain)
                git(root, "read-tree", revision)

    def test_upstream_profiles(self):
        # Pin the published totals without copying the per-suite inventory.
        for options, totals in [
            ({}, (11, 370, 652)),
            (dict(units=True), (13, 393, 785)),
            (dict(manual=True), (12, 945, 1227)),
            (dict(shell=True), (12, 466, 748)),
        ]:
            with self.subTest(options=options):
                suites = inventory.expected_suites(**options)
                tests, cases = zip(*suites.values())
                self.assertEqual((len(suites), sum(tests), sum(cases)), totals)

    def test_repository_versions(self):
        self.check_repository_versions(ROOT)

    def check_repository_versions(self, root):
        formula = (root / release.FORMULA).read_text()
        fields = release.formula_fields(formula)
        tag = "v" + fields["version"]
        release.check_formula(formula, tag, fields["sha256"])
        self.assertRegex(fields["sha256"], r"^[a-f0-9]{64}$")
        source = (root / "src/main.rt").read_text()
        self.assertEqual(re.findall(r'^\s*println!\("rjaq ([0-9.]+)"\);', source, re.M),
                         [fields["version"]], "src/main.rt must match the formula version")
        for name, heading in [("guide.md", "Direct download"), ("guide.zh-CN.md", "直接下载")]:
            check_download_example(root / "docs" / name, heading, tag)

    def test_download_guide_drift(self):
        current = release.formula_fields((ROOT / release.FORMULA).read_text())["version"]
        later = "999.1.2"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            guides = [Path("docs/guide.md"), Path("docs/guide.zh-CN.md")]
            for path in [release.FORMULA, Path("src/main.rt"), *guides]:
                (root / path).parent.mkdir(exist_ok=True)
                (root / path).write_text((ROOT / path).read_text().replace(current, later))
            self.check_repository_versions(root)
            originals = {path: (root / path).read_text() for path in guides}
            stale = f"[Linux x86-64]({release.DOWNLOAD}/v{current}/{release.ASSET})"
            for path, text in originals.items():
                spaced = text.replace("\n  sha256sum", "\n\tsha256sum")
                history = f"\n## History\n{stale}\n"
                (root / path).write_bytes((spaced + history).replace("\n", "\r\n").encode())
            self.check_repository_versions(root)

            for targets in (guides[:1], guides[1:], guides):
                for markup in ("---", "===", "<pre>", '  <PRE class="example">'):
                    with self.subTest(targets=targets, markup=markup):
                        for path, text in originals.items():
                            if path in targets:
                                title = "Direct download" if path == guides[0] else "直接下载"
                                heading = "### " + title
                                start = text.index(heading)
                                end = text.index("\n##", start)
                                recipe = text[start:end]
                                if "<" in markup:
                                    recipe = f"{markup}\n{recipe}\n</pre>\n"
                                else:
                                    stale_copy = recipe.replace(heading, title + "\n" + markup, 1)
                                    recipe = stale_copy.replace(later, current) + "\n" + recipe
                                text = text[:start] + recipe + text[end:]
                            (root / path).write_text(text)
                        with self.assertRaisesRegex(ValueError, rf"{targets[0]}: direct download needs one section"):
                            self.check_repository_versions(root)
                for original, wrong, fact in [
                    (f"[rjaq {later}]", f"[rjaq {current}]", "release link"),
                    (f"[rjaq {later}]", f"    [rjaq {later}]", "release link"),
                    (f"[rjaq {later}]", f"\t[rjaq {later}]", "release link"),
                    (f"/tag/v{later}", f"/tag/v{current}", "release link"),
                    (f"/download/v{later}", f"/download/v{current}", "URL"),
                    (f"$url/{release.ASSET}", "$url/other", "binary download"),
                    ("$url/SHA256SUMS", "$url/SHA256SUM", "checksum download"),
                    ("sha256sum -c SHA256SUMS", "sha256sum -c other", "checksum verification"),
                    ("SHA256SUMS &&", "SHA256SUMS ||", "checksum verification"),
                    ("\n  sha256sum", "\n\u00a0 sha256sum", "checksum verification"),
                    ("\n  sha256sum", "\u2028  sha256sum", "checksum download"),
                    ("\n  sha256sum", "\r  sha256sum", "checksum download"),
                    ("```sh\nurl=", f"{stale}\n```sh\nurl=", "release link"),
                    (f"install -Dm755 {release.ASSET}", "install -Dm755 other", "installed binary"),
                    (f"# rjaq {later}", f"# rjaq {current}", "version output"),
                    (f"# rjaq {later}", "", "version output"),
                    ("url=https:", "url=https:\nurl=https:", "URL"),
                    ("```sh\nurl=", "```text\nurl=", "one shell example"),
                    ("```sh\nurl=", "```sh\n```\n```sh\nurl=", "one shell example"),
                ]:
                    with self.subTest(targets=targets, fact=fact, original=original):
                        for path, text in originals.items():
                            if path in targets:
                                text = text.replace(original, wrong, 1)
                            (root / path).write_text(text)
                        with self.assertRaisesRegex(ValueError, rf"{targets[0]}: direct download .*{fact}"):
                            self.check_repository_versions(root)

            for path, text in originals.items():
                (root / path).write_text(text)
            for path, text in originals.items():
                hidden = text.replace("```sh\nurl=", "<!--\n```sh\nurl=", 1)
                end = f"# rjaq {later}\n```"
                (root / path).write_text(hidden.replace(end, end + "\n-->", 1))
                with self.assertRaisesRegex(ValueError, rf"{path}: direct download .*visible"):
                    self.check_repository_versions(root)
                heading = "### Direct download" if path == guides[0] else "### 直接下载"
                start = text.index(heading)
                stop = text.index("\n##", start)
                copy = text[start:stop].replace(later, current)
                duplicate = text[:stop] + "\n" + copy.replace(heading, heading + " ###", 1) + text[stop:]
                for ambiguous in ("", text + "\n" + text, duplicate):
                    (root / path).write_text(ambiguous)
                    with self.assertRaisesRegex(ValueError, rf"{path}: direct download needs one section"):
                        self.check_repository_versions(root)
                visible = text.replace(heading, "   " + heading + "\t## ", 1)
                (root / path).write_text(visible.replace(f"[rjaq {later}]", f"   [rjaq {later}]", 1))
                self.check_repository_versions(root)
                (root / path).write_text(text)

    def test_download_section_visibility(self):
        tag = "v" + release.formula_fields((ROOT / release.FORMULA).read_text())["version"]
        with tempfile.TemporaryDirectory() as tmp:
            for name, title in [("guide.md", "Direct download"), ("guide.zh-CN.md", "直接下载")]:
                path = Path(tmp) / name
                text = (ROOT / "docs" / name).read_text()
                heading = f"### {title}"
                start = text.index(heading)
                end = text.index("\n##", start)
                sample = f"<pre>\n{heading}\n{title}\n===\n</pre>\n\n"
                path.write_text(text[:start] + sample + text[start:])
                check_download_example(path, title, tag)
                for opening, body, closing in [("~~~", "", "~~~"), ("   ~~~~md", "```\n", "  ~~~~~\t"),
                                               (" ````md", "```\n", "   ````")]:
                    with self.subTest(guide=name, opening=opening):
                        path.write_text(text[:start] + opening + "\n" + text[start:])
                        with self.assertRaisesRegex(ValueError, "needs one section"):
                            check_download_example(path, title, tag)
                    with self.subTest(guide=name, sample=opening):
                        sample = f"{opening}\n{body}{heading}\n{title}\n---\n<pre>\n{closing}\n"
                        path.write_text(text[:start] + sample + text[start:])
                        check_download_example(path, title, tag)
                for depth in (1, 2, 4, 5, 6):
                    with self.subTest(guide=name, depth=depth):
                        copy = text[start:end].replace(heading, "#" * depth + " " + title, 1)
                        path.write_text(text[:end] + "\n" + copy.replace(tag, "v0.0.0") + text[end:])
                        with self.assertRaisesRegex(ValueError, "needs one section"):
                            check_download_example(path, title, tag)

    def test_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            binary = stage / release.ASSET
            binary.write_text("#!/bin/sh\necho rjaq 1.2.3\n")
            binary.chmod(0o755)
            tag = "v1.2.3"
            digest = release.sha(binary)
            manifest = stage / "SHA256SUMS"
            manifest.write_text(f"{digest}  {release.ASSET}\n")
            template = (ROOT / release.FORMULA).read_text()
            original = release.FORMULA
            self.addCleanup(setattr, release, "FORMULA", original)
            release.FORMULA = stage / "formula.rb"
            for key, old in release.formula_fields(template).items():
                new = release.metadata(tag, digest)[key]
                template = template.replace(f'  {key} "{old}"', f'  {key} "{new}"')
            release.FORMULA.write_text(template)
            self.assertEqual(release.check_assets(stage, tag), digest)
            for key, original_value in release.metadata(tag, digest).items():
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, f"formula {key} mismatch"):
                    release.check_formula(template.replace(f'  {key} "{original_value}"', f'  {key} "wrong"'),
                                          tag, digest)
            with self.assertRaisesRegex(ValueError, "binary version"):
                release.executable(binary, "v1.2.4", digest)
            manifest.write_text(f"{digest}  other-name\n")
            with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
                release.check_assets(stage, tag)
            binary.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "sha256 mismatch"):
                release.check_assets(stage, tag)

    def test_previous_release_uses_the_last_distinct_formula(self):
        # A full clone can lack the latest tag. Use real Git history, including
        # an annotated release on a merged branch and a multi-commit candidate.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def git(*args):
                return subprocess.check_output(["git", "-C", root, *args], text=True).strip()

            def commit(tag, digit):
                fields = release.metadata(tag, digit * 64)
                path = root / release.FORMULA
                path.parent.mkdir(exist_ok=True)
                path.write_text(formula_text(fields))
                git("add", "--", release.FORMULA)
                git("commit", "-qm", tag)
                return fields

            git("init", "-q", "-b", "main")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.invalid")
            git("config", "commit.gpgSign", "false")
            git("config", "tag.gpgSign", "false")
            git("config", "column.tag", "always")
            commit("v1.0.0", "a")
            git("tag", "v1.0.0")
            git("checkout", "-qb", "feature")
            prior = commit("v1.1.0", "b")
            stable = git("rev-parse", "HEAD")
            git("checkout", "-q", "main")
            git("merge", "-q", "--no-ff", "-m", "release", "feature")
            commit("v1.2.0", "c")
            first = git("rev-parse", "HEAD")
            commit("v1.2.0", "d")
            git("commit", "-qm", "notes", "--allow-empty")
            # A candidate started on an older release can include the new
            # stable version only through the other parent of a merge.
            git("checkout", "-qb", "candidate", "feature^")
            commit("v1.2.0", "d")
            git("merge", "-q", "-s", "ours", "-m", "sync", "main~3")
            git("commit", "-qm", "notes", "--allow-empty")
            revisions = (first, "main", "HEAD^", "HEAD")
            output = release.output
            with patch.object(release, "output", lambda *cmd: output(*cmd, cwd=root)):
                for revision in revisions:
                    with self.subTest(revision=revision), self.assertRaisesRegex(ValueError, "v1.1.0"):
                        release.previous_release(revision, "v1.2.0")
                with self.assertRaisesRegex(ValueError, "no earlier release formula"):
                    release.previous_release("feature", "v1.0.0")
                git("tag", "-d", "v1.0.0")
                with self.assertRaisesRegex(ValueError, "v1.1.0"):
                    release.previous_release("HEAD", "v1.2.0")
                git("tag", "v1.0.0", "feature^")
                git("tag", "v1.2.0-rc1", first)
                git("tag", "v1.1.0", "HEAD")
                with self.assertRaisesRegex(ValueError, "v1.1.0"):
                    release.previous_release(first, "v1.2.0")
                git("tag", "-d", "v1.1.0")
                git("tag", "-a", "v1.1.0", "-m", "stable", stable)
                for revision in revisions:
                    self.assertEqual(release.previous_release(revision, "v1.2.0"), ("v1.1.0", prior))
                with self.assertRaisesRegex(ValueError, "expected an upgrade"):
                    release.previous_release(first, "v1.0.0")
                # An untagged change to a published asset must not replace its identity.
                git("checkout", "-q", "feature")
                commit("v1.1.0", "e")
                commit("v1.2.0", "f")
                with self.assertRaisesRegex(ValueError, "formula.*v1.1.0"):
                    release.previous_release("HEAD", "v1.2.0")

            shallow = root / "shallow"
            git("clone", "-q", "--depth=1", "--no-checkout", root.as_uri(), shallow)
            with patch.object(release, "output", lambda *cmd: output(*cmd, cwd=shallow)):
                with self.assertRaisesRegex(ValueError, "full clone"):
                    release.previous_release("HEAD", "v1.2.0")

    def test_previous_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local = root / "local"
            local.write_bytes(b"release")
            prior = release.metadata("v1.2.2", release.sha(local))
            with patch("subprocess.run") as run:
                saved = release.previous_asset(root, prior, local)
                self.assertEqual(saved.read_bytes(), local.read_bytes())
                self.assertFalse(local.stat().st_mode & 0o111)
                local.write_bytes(b"same version, different executable")
                with self.assertRaisesRegex(ValueError, "previous release checksum"):
                    release.previous_asset(root, prior, local)
                run.assert_not_called()

    def test_release_inventories(self):
        # A future source addition must not change either side of a published upgrade.
        future = sorted([*discovery.BASE_OPTIONS, "--max-row-bytes", "--z-next"])
        with patch.object(discovery, "OPTIONS", future):
            for tag, expected in [("v0.17.0", None), ("v0.18.0", OPTIONS), ("v0.19.0", ROW_LIMIT_OPTIONS)]:
                for candidate in (False, True):
                    with self.subTest(tag=tag, candidate=candidate):
                        names = release.release_inventory(tag, candidate=candidate)
                        self.assertEqual(discovery.evidence(names), expected)
            previous = release.release_inventory("v0.19.1", candidate=False)
            self.assertEqual(discovery.evidence(previous), ROW_LIMIT_OPTIONS)
            self.assertEqual(release.release_inventory("v0.20.0", candidate=True), future)

    def test_upgrade_profiles(self):
        for previous, candidate, agent, discovery in [
            ("v0.16.0", "v0.17.0", "after", None),
            ("v0.17.0", "v1.2.3", "both", "after"),
            ("v1.2.2", "v1.2.3", "both", "both"),
        ]:
            with self.subTest(previous=previous), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                old = root / "baseline"
                old.write_bytes(b"verified baseline")
                baseline = (previous, release.metadata(previous, release.sha(old)))

                def run(argv, *, check):
                    self.assertTrue(check)
                    self.assertEqual(argv[argv.index("--agent-cli") + 1], agent)
                    if discovery is None:
                        self.assertNotIn("--discovery", argv)
                    else:
                        self.assertEqual(argv[argv.index("--discovery") + 1], discovery)
                    raise subprocess.CalledProcessError(1, argv)

                with patch("subprocess.run", side_effect=run), self.assertRaises(subprocess.CalledProcessError):
                    release.compare_upgrade(root, "abc", candidate, baseline, old)
                self.assertFalse((root / "upgrade.json").exists())

    def test_failed_verification_clears_prior_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = root / "out/v1.2.3/release.json"
            receipt.parent.mkdir(parents=True)
            receipt.write_text("previous success")
            with patch.object(release, "ROOT", root), patch("os.chdir"), \
                    patch.object(release, "output", side_effect=["", "abc"]), \
                    patch.object(release, "verify", side_effect=ValueError("failed discovery")), \
                    patch.object(sys, "argv", ["release.py", "verify", "v1.2.3"]):
                with self.assertRaisesRegex(ValueError, "failed discovery"):
                    release.main()
            self.assertFalse(receipt.exists())

    def test_invalid_predecessor_stops_before_ci(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "verified.sha256"
            archive = root / release.ARCHIVE
            comparison = root / "upgrade.json"
            old = formula_text(release.metadata("v0.15.1", "a" * 64))
            newer = formula_text(release.metadata("v0.17.0", "b" * 64))
            for replies, reason in [
                (["true"], "full clone"),
                (["false", "abc parent", old, "v0.15.0"], "previous formula expects v0.15.1"),
                (["false", "abc parent", old, "v0.16.0"], "previous formula expects v0.15.1"),
                (["false", "abc parent", newer, "v0.17.0"], "expected an upgrade"),
                (["false", "abc parent", old, "v0.15.1", "bad formula"], "expected one formula url"),
            ]:
                with self.subTest(reason=reason):
                    for path in (marker, archive, comparison):
                        path.write_bytes(b"previous success")
                    with patch.object(release, "output", side_effect=replies), patch("subprocess.run") as run:
                        with self.assertRaisesRegex(ValueError, reason):
                            release.verify(root, "abc", "v0.16.0")
                        run.assert_not_called()
                    self.assertEqual(marker.read_bytes(), b"")
                    self.assertFalse(archive.exists())
                    self.assertFalse(comparison.exists())

    @patch.object(release, "previous_release", return_value=("v1.2.2", {}))
    def test_failed_rerun(self, previous):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "verified.sha256"
            archive = root / release.ARCHIVE
            for failed_step in ("verify", "bench"):
                marker.write_text("previous success")
                archive.write_bytes(b"previous archive")
                failure = subprocess.CalledProcessError(1, failed_step)
                results = [failure] if failed_step == "verify" else [None, failure]
                with patch("subprocess.run", side_effect=results) as run:
                    with self.assertRaises(subprocess.CalledProcessError):
                        release.verify(root, "abc", "v1.2.3")
                previous.assert_called_with("abc", "v1.2.3")
                self.assertEqual(run.call_args.args[0][-1], failed_step)
                self.assertEqual(marker.read_bytes(), b"")
                self.assertFalse(archive.exists())


class ForwardChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.candidate = self.root / "bazel-bin/rjaq"
        self.candidate.parent.mkdir()
        self.candidate.write_bytes(b"source")
        self.candidate.with_suffix(".verdict").write_bytes(b"source")
        self.control = self.root / "control"
        self.control.write_bytes(b"release")
        self.before = release.metadata("v0.17.0", release.sha(self.control))
        self.after = dict(version="0.17.0", sha256=release.sha(self.candidate))
        rows = [dict(id=c.name, outcome="pass", changed=[], before_errors=[], after_errors=[],
                     timed_out=[False, False]) for c in upgrade.cases()]
        for row in rows:
            if row["id"] in ("per-file", "stats-then-error"):
                row.update(outcome="transition", changed=["stdout"])
        rows.append(dict(rows[0], id="discovery", outcome="addition", changed=["inventory"],
                         inventories=[None, SOURCE_OPTIONS]))
        self.report = dict(schema=3, cases=rows, after=dict(self.after, agent_cli=True, discovery=True),
                           before=dict(version="0.17.0", sha256=self.before["sha256"], agent_cli=True, discovery=False))
        self.outputs = set()

    def run_stage(self, download=b"release", *, fail=False):
        def run(args, *, check):
            self.assertTrue(check)
            if args[0] == "curl":
                self.assertEqual(args[-1], "https://github.com/Constantine3/rjaq/releases/download/v0.17.0/rjaq-linux-x86_64")
                if download is not None:
                    args[args.index("-o") + 1].write_bytes(download)
                return
            self.assertEqual(download, b"release", "executed an unverified control")
            out = args[-1]
            self.assertFalse(out.exists())
            self.assertNotIn(out, self.outputs)
            self.outputs.add(out)
            self.assertEqual(args, [sys.executable, self.root / "tests/upgrade.py",
                                   "--before", out.parent / "previous", "--after", self.candidate,
                                   "--agent-cli", "both", "--discovery", "after", "--jq-slurp", "after",
                                   "--output", out])
            out.mkdir()
            if self.report is not None:
                (out / "report.json").write_text(json.dumps(self.report))
            if fail:
                raise subprocess.CalledProcessError(1, args)

        with patch.object(release, "ROOT", self.root), patch.object(ci_forward, "BASELINE", self.before), \
                patch.object(upgrade, "identity", return_value=self.after), patch("subprocess.run", side_effect=run), \
                patch("builtins.print"):
            ci_forward.main()

    def test_forward(self):
        self.assertEqual(ci_forward.BASELINE, release.metadata("v0.17.0",
                         "779e0872f6c762d834eb7c6bdd1e5dddeeb14a15b0d780055ce0d12229fed335"))
        self.run_stage()
        self.run_stage()
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_stage(fail=True)
        for bad in (None, b"damaged"):
            with self.assertRaises((OSError, ValueError)):
                self.run_stage(bad)
        self.candidate.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "verdict"):
            self.run_stage()

    def test_forward_requires_jobs_inventory(self):
        options = [name for name in discovery.OPTIONS if name != "--jobs"]
        self.report["cases"][-1]["inventories"][1] = discovery.evidence(options)
        with self.assertRaisesRegex(ValueError, "expected discovery"):
            self.run_stage()

    def test_forward_requires_both_slurp_transitions(self):
        for row in self.report["cases"]:
            if row["id"] in ("per-file", "stats-then-error"):
                with self.subTest(case=row["id"]), patch.dict(row, outcome="pass", changed=[]):
                    with self.assertRaisesRegex(ValueError, row["id"]):
                        self.run_stage()

    def test_core_forward_dispatch(self):
        scripts = self.root / "scripts"
        scripts.mkdir()
        (scripts / "ci.sh").write_bytes((ROOT / "scripts/ci.sh").read_bytes())
        for tool in (scripts / "setup.sh", scripts / "test.sh", self.root / "bazel"):
            tool.write_text("#!/bin/sh\nexit 0\n")
            tool.chmod(0o755)
        for name in ("rjaq_test_harness", "rjaq_test_harness.verdict"):
            (self.candidate.parent / name).write_bytes(b"harness")
        tests = self.root / "tests"
        tests.mkdir()
        for stage in ("differential", "planner", "upgrade"):
            (tests / f"{stage}.py").write_text(f"print('{stage}')\n")
        (scripts / "semantic_coverage.py").write_text("print('semantic')\n")
        (scripts / "ci_forward.py").write_text(
            "import os\nprint('forward')\nraise SystemExit(int(os.environ['FORWARD_STATUS']))\n")
        env = dict(os.environ, HOME=str(self.root), PATH=f"{self.root}:{os.environ['PATH']}")
        # Exercise this dispatcher in isolation, even during a complete release run.
        for key in ("RJAQ_CI_UPSTREAM", "RJAQ_CI_FORWARD", "RJAQ_CI_SCALE", "GITHUB_STEP_SUMMARY"):
            env.pop(key, None)
        for enabled, status, expected in [(False, 0, ["upgrade", "semantic"]), (True, 0, ["forward", "upgrade", "semantic"]),
                                          (True, 19, ["forward"])]:
            with self.subTest(enabled=enabled, status=status):
                if enabled:
                    env["RJAQ_CI_FORWARD"] = "1"
                p = subprocess.run(["bash", "./scripts/ci.sh", "core"], cwd=self.root,
                                   env=dict(env, FORWARD_STATUS=str(status)), capture_output=True, text=True, timeout=10)
                self.assertEqual(p.returncode, status, p.stderr)
                stages = [line for line in p.stdout.splitlines() if not line.startswith("::")]
                self.assertEqual(stages, ["differential", "planner", *expected])

    def test_incomplete_evidence(self):
        good = self.report
        rows = good["cases"]
        for report in [
            None, dict(good, schema=2), dict(good, before=good["after"]),
            dict(good, after=dict(good["after"], sha256="0" * 64)),
            dict(good, cases=rows[:-1]), dict(good, cases=[rows[1], *rows[1:]]),
            dict(good, cases=[dict(rows[0], outcome="fail"), *rows[1:]]),
            dict(good, cases=[*rows[:-1], dict(rows[-1], inventories=[OPTIONS, SOURCE_OPTIONS])]),
            dict(good, cases=[*rows[:-1], dict(rows[-1], inventories=[None, OPTIONS])]),
            dict(good, cases=[*rows[:-1], dict(rows[-1], inventories=[None, dict(SOURCE_OPTIONS, sha256="0" * 64)])]),
            dict(good, cases=[*rows[:-1], dict(rows[-1], inventories=[None, dict(SOURCE_OPTIONS, count=42)])]),
        ]:
            self.report = report
            with self.assertRaises((OSError, ValueError)):
                self.run_stage()


class InstalledChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="private install ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.prefix = self.root / "prefix"
        self.program = self.prefix / "bin/rjaq"
        self.program.parent.mkdir(parents=True)
        self.tool = self.prefix / "Cellar/rjaq"
        self.tool.parent.mkdir()
        self.program.symlink_to(self.tool)

    def build(self, version="0.17.0", replace=None, listing=None):
        source = r"""
import sys
from pathlib import Path
if '--version' in sys.argv:
    print('rjaq VERSION')
elif sys.argv[1:] == ['--capabilities']:
    listing = LISTING
    if listing is None:
        print('Error: unknown option: capabilities', file=sys.stderr)
        sys.exit(2)
    sys.stdout.buffer.write(listing)
elif '--check' in sys.argv:
    assert sys.argv[1:] == ['--check', '-n', 'true']
elif '--raw-output0' in sys.argv:
    sys.stdout.buffer.write(b'a\0b\0')
elif '--seq' in sys.argv:
    sys.stdout.buffer.write(b'\x1e2\n')
    print('{"kind":"diagnostic","file":"<stdin>","category":"input","message":"error","status":0,'
          '"recoverable":true,"line":1,"column":5,"path":[1],"code":"invalid_input"}', file=sys.stderr)
elif '--json-errors' in sys.argv:
    print('{"kind":"diagnostic","category":"compile","message":"error","status":3,'
          '"byte":2,"code":"invalid_filter"}', file=sys.stderr)
    sys.exit(3)
else:
    assert Path('keep.json').read_bytes() == b'9\n'
    print('Error: input starting at line 2: expected JSON value at byte 3', file=sys.stderr)
    sys.exit(5)
"""
        if replace:
            self.assertIn(replace[0], source)
            source = source.replace(*replace)
        source = source.replace("VERSION", version).replace("LISTING", repr(listing))
        self.tool.write_text(f"#!{sys.executable}\n" + source)
        self.tool.chmod(0o755)
        return release.sha(self.tool)

    def test_forward_pairings(self):
        self.build()
        old = self.tool.rename(self.root / "old")
        self.build(listing=jsonl([dict(schema=1, options=discovery.OPTIONS)]))
        new = self.program
        for i, (before, after) in enumerate([(old, new), (new, old), (old, old), (new, new)]):
            result = subprocess.run([sys.executable, ROOT / "tests/upgrade.py", "--before", before,
                                     "--after", after, *ci_forward.PROFILE, "--case", "discovery",
                                     "--output", self.root / str(i)], capture_output=True)
            self.assertEqual(result.returncode, 0 if i == 0 else 1, result)

    def test_private_prefix(self):
        host = self.root / "rjaq"
        host.write_text("#!/bin/sh\nexit 9\n")
        host.chmod(0o755)
        with patch.dict(os.environ, PATH=str(self.root)):
            for tag, stage in [("v0.16.0", "upgrade-before"), ("v0.17.0", "upgrade-after")]:
                digest = self.build(tag[1:])
                result = release.installed_probe(self.prefix, stage, tag, digest)
                self.assertEqual(result["cases"][:4], ["raw-nul", "invalid_filter", "recovery", "stage-failure"])
                self.assertEqual("preflight" in result["cases"], tag == "v0.17.0")
                self.assertEqual(result["sha256"], digest)
                self.assertIsNone(result["inventory"])
                self.assertEqual(result["cases"][-1], "discovery")
                self.assertNotIn(str(self.root), json.dumps(result))
        with self.assertRaisesRegex(ValueError, "fresh identity.*checksum"):
            release.installed_probe(self.prefix, "fresh", tag, "0" * 64)
        self.program.unlink()
        self.program.symlink_to(host)
        with self.assertRaisesRegex(ValueError, "direct identity.*outside"):
            release.installed_probe(self.prefix, "direct", tag, release.sha(host))

    @patch.object(discovery, "OPTIONS", discovery.BASE_OPTIONS.copy())
    def test_installed_discovery(self):
        data = jsonl([dict(schema=1, options=discovery.OPTIONS, future="private")])
        for stage, version in [("direct", "1.2.3"), ("fresh", "1.2.3"),
                               ("upgrade-before", "0.18.0"), ("upgrade-after", "1.2.3")]:
            with self.subTest(stage=stage):
                digest = self.build(version, listing=data)
                result = release.installed_probe(self.prefix, stage, "v" + version, digest)
                self.assertEqual(result, dict(stage=stage, tag="v" + version, sha256=digest, inventory=OPTIONS,
                                             cases=["raw-nul", "invalid_filter", "recovery", "stage-failure",
                                                    "preflight", "discovery"]))
                # Same version, matching digest, different discovery behavior.
                bad = self.build(version, listing=data.replace(b'"--ascii-output", ', b""))
                with self.assertRaisesRegex(ValueError, stage + " discovery: missing"):
                    release.installed_probe(self.prefix, stage, "v" + version, bad)
        for listing, reason in [(None, "status"), (b"private\xff\n", "json"),
                                (data.replace(b'"schema": 1', b'"schema": true'), "schema"),
                                (data.replace(b'"--version"', b'"--version", "--z-private"'), "unexpected inventory")]:
            digest = self.build("1.2.3", listing=listing)
            with self.assertRaisesRegex(ValueError, "fresh discovery: " + reason) as caught:
                release.installed_probe(self.prefix, "fresh", "v1.2.3", digest)
            self.assertNotIn("private", str(caught.exception))
        digest = self.build("0.17.0", listing=data)
        with self.assertRaisesRegex(ValueError, "upgrade-before discovery: status"):
            release.installed_probe(self.prefix, "upgrade-before", "v0.17.0", digest)
        self.tool.unlink()
        with self.assertRaisesRegex(ValueError, "^direct identity: cannot inspect executable$"):
            release.installed_probe(self.prefix, "direct", "v1.2.3", digest)

    def test_installed_additive_upgrade(self):
        expanded = discovery.BASE_OPTIONS + ["--z-next"]
        with patch.object(discovery, "OPTIONS", expanded):
            for stage in ("upgrade-before", "upgrade-after", "fresh", "direct"):
                prior = stage == "upgrade-before"
                version = "0.18.0" if prior else "1.2.3"
                expected = discovery.BASE_OPTIONS if prior else expanded
                for names in (discovery.BASE_OPTIONS, expanded):
                    with self.subTest(stage=stage, count=len(names)):
                        digest = self.build(version, listing=jsonl([dict(schema=1, options=names)]))
                        if names != expected:
                            with self.assertRaisesRegex(ValueError, stage + " discovery: unexpected inventory"):
                                release.installed_probe(self.prefix, stage, "v" + version, digest)
                        else:
                            record = release.installed_probe(self.prefix, stage, "v" + version, digest)
                            self.assertEqual(record["inventory"]["count"], 43 if prior else 44)

    def test_installed_row_limit_baseline(self):
        for extra in ("--max-row-bytes", "--z-next", None):
            with self.subTest(extra=extra):
                names = sorted([*discovery.BASE_OPTIONS, extra]) if extra else discovery.BASE_OPTIONS
                digest = self.build("0.19.0", listing=jsonl([dict(schema=1, options=names)]))
                args = self.prefix, "upgrade-before", "v0.19.0", digest
                if extra == "--max-row-bytes":
                    self.assertEqual(release.installed_probe(*args)["inventory"], ROW_LIMIT_OPTIONS)
                else:
                    with self.assertRaisesRegex(ValueError, "upgrade-before discovery: unexpected inventory"):
                        release.installed_probe(*args)

    def test_stage_failure_permissions(self):
        changed = "Path('keep.json').chmod(0o600)\n    sys.exit(5)"
        digest = self.build(replace=("sys.exit(5)", changed))
        for stage in ("direct", "fresh", "upgrade-before", "upgrade-after"):
            with self.subTest(stage=stage):
                with self.assertRaisesRegex(ValueError, f"^{stage} stage-failure: modes$"):
                    release.installed_probe(self.prefix, stage, "v0.17.0", digest)

    def test_probe_failures(self):
        for old, new, message in [
            (r"a\0b\0", r"a\nb\n", "raw-nul: stdout"),
            ("invalid_filter", "unknown", r"invalid_filter: stderr\[1\].code"),
            ('"recoverable":true', '"recoverable":1', r"recovery: stderr\[1\].recoverable"),
            ("sys.exit(5)", "Path('keep.json').unlink()\n    sys.exit(5)", "stage-failure: files"),
            ("assert sys.argv", "print('noise')\n    assert sys.argv", "preflight: stdout"),
        ]:
            with self.subTest(old=old):
                digest = self.build(replace=(old, new))
                with self.assertRaisesRegex(ValueError, "upgrade-after " + message):
                    release.installed_probe(self.prefix, "upgrade-after", "v0.17.0", digest)

    def test_installation_replay_receipt_and_archive(self):
        stage = self.root / "out/v1.2.3"
        stage.mkdir(parents=True)
        receipt, archive = stage / "release.json", stage / release.ARCHIVE
        receipt.write_bytes(b"existing receipt")
        archive.write_bytes(b"sealed archive")
        brew = self.prefix / "bin/brew"
        brew.touch()
        argv = ["release.py", "installed", "v1.2.3", "--brew-template", str(self.prefix)]

        def replay(args, path, revision):
            release.installed_probe(self.prefix, "upgrade-after", args.tag, release.sha(self.tool))

        with patch.object(release, "ROOT", self.root), patch("os.chdir"), \
                patch.object(release, "output", return_value=""), patch.object(sys, "argv", argv), \
                patch.object(release, "replay_installed", side_effect=replay):
            self.build("1.2.3", listing=jsonl([dict(schema=1, options=discovery.OPTIONS)]))
            release.main()
            self.assertEqual(receipt.read_bytes(), b"existing receipt")
            self.assertEqual(archive.read_bytes(), b"sealed archive")
            self.build("1.2.3", listing=b"private payload\n")
            with self.assertRaisesRegex(ValueError, "^upgrade-after discovery: json$"):
                release.main()
            self.assertFalse(receipt.exists())
            self.assertEqual(archive.read_bytes(), b"sealed archive")

    def test_failed_rehearsal_clears_receipt(self):
        stage = self.root / "stage"
        stage.mkdir()
        receipt = stage / "release.json"
        receipt.write_text("old receipt")
        archive = stage / release.ARCHIVE
        archive.write_bytes(b"sealed archive")
        digest = self.build(replace=(r"a\0b\0", "wrong"))
        args = SimpleNamespace(tag="v0.17.0", verification=stage, previous_binary=self.tool, brew_template=None)
        compiler = (self.root, "def", "b" * 64)
        prior = release.metadata("v0.16.0", digest)

        def copy(work, revision, rattle, dest):
            dest.write_bytes(self.tool.read_bytes())
            dest.chmod(0o755)

        # Keep the real direct installation and probes. No build or brew required.
        run = subprocess.run

        def commands(argv, **kwargs):
            if argv[0] in ("./scripts/ci.sh", "python3"):
                return
            return run(argv, **kwargs)

        with patch.object(release, "toolchain_info", return_value=compiler), \
                patch.object(release, "previous_release", return_value=("v0.16.0", prior)), \
                patch.object(release, "verification", return_value=digest), \
                patch.object(release, "check_formula"), patch.object(release, "clean_build", side_effect=copy), \
                patch("subprocess.run", side_effect=commands):
            with self.assertRaisesRegex(ValueError, "direct raw-nul: stdout"):
                release.dry_run(args, stage, "abc")
        self.assertFalse(receipt.exists())
        self.assertEqual(archive.read_bytes(), b"sealed archive")


class UpstreamJobChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="upstream job ")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        (self.work / "bazel-bin").mkdir()
        (self.work / "scripts").mkdir()
        program = self.work / "bazel-bin/rjaq"
        program.write_text("""#!/bin/sh
set -eu
test "$1" = --run-tests
test "$(cat "$2")" = current
cat replay
printf '%s' "$SUMMARY"
if [ "$FAIL" = manual ]; then exit 23; fi
""")
        program.chmod(0o755)
        program.with_suffix(".verdict").write_bytes(program.read_bytes())
        self.rows = upstream_rows(release.sha(program))
        self.filters = []
        for row in self.rows:
            if row["suite"] == "docs/jq-tests.jq":
                # A legitimate repeat, significant whitespace and a Unicode
                # line separator inside a single physical output line.
                n = row["case"]
                query = ' \t"雪\u2028山"  ' if n in (1, 3) else f". + {n}"
                row["filter"] = query
                self.filters.append(query)
        driver = self.work / "scripts/test-upstream.sh"
        driver.write_text("""#!/bin/sh
set -eu
test "$1" = bazel-bin/rjaq
shift
test "$1 $2 $3 $4 $5" = "--docs --manual --shell --units --cargo-tests"
test "$6" = --report
test "$8" = --examples-dir
if [ "$FAIL" = driver ]; then exit 19; fi
if [ "$FAIL" != report ]; then cp rows "$7"; fi
if [ "$FAIL" != examples ]; then echo current > "$9/manual.tests"; fi
""")
        driver.chmod(0o755)

    def run_job(self, rows, fail="", summary="575 out of 575 tests passed\n", filters=None):
        (self.work / "rows").write_bytes(jsonl(rows))
        entries = self.filters if filters is None else filters
        (self.work / "replay").write_text("".join(f"Testing {query}\n" for query in entries))
        return subprocess.run([sys.executable, ROOT / "scripts/ci-upstream.py"],
                              cwd=self.work, env=dict(os.environ, FAIL=fail, SUMMARY=summary),
                              capture_output=True, text=True, timeout=10)

    def test_fresh_report_and_manual(self):
        # The verified case numbers determine replay order, even for a shuffled report.
        p = self.run_job(list(reversed(self.rows)))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.count("Testing "), len(self.filters))
        self.assertTrue(p.stdout.endswith("575 out of 575 tests passed\n"))
        stale = self.work / "out/upstream"
        stale.mkdir(parents=True)
        (stale / "results.jsonl").write_bytes(jsonl(self.rows))
        (stale / "manual.tests").write_text("current\n")
        for fail in ("driver", "report", "examples", "manual"):
            with self.subTest(fail=fail):
                p = self.run_job(self.rows, fail)
                self.assertNotEqual(p.returncode, 0)
                self.assertEqual("Testing " in p.stdout, fail == "manual")

    def test_retired_examples_pin_original_and_replay(self):
        from hashlib import sha256
        with patch.object(sys, "path", [str(ROOT / "tests/upstream"), *sys.path]):
            from upstream.run import retained_examples

        for sep in (b"\n\n", b"\0"):
            raw = sep.join([b"keep", b"retired", b"keep", b""])
            kept = sep.join([b"keep", b"keep", b""])

            def select(source, retired):
                return retained_examples(source, sha256(raw).hexdigest(), sep, retired,
                                         sha256(kept).hexdigest(), "examples")

            self.assertEqual(select(raw, {2}), kept)
            with self.assertRaisesRegex(RuntimeError, "differs"):
                select(raw.replace(b"retired", b"other"), {2})
            with self.assertRaisesRegex(RuntimeError, "differs"):
                select(raw, {2, 3})

    def test_example_shell_preserves_logfmt_escapes(self):
        with patch.object(sys, "path", [str(ROOT / "tests/upstream"), *sys.path]):
            from upstream.run import example_shell
        # Emulate a host whose sh expands escape sequences in echo.
        host = self.work / "sh"
        host.write_text('#!/bin/bash\nexec /bin/bash -O xpg_echo "$@"\n')
        host.chmod(0o755)
        private = self.work / "scripts"
        command = ["sh", "-c", r"""echo 'foo="line\nbreak"'"""]
        env = dict(os.environ, PATH=f"{private}:{self.work}:{os.environ['PATH']}")
        self.assertEqual(subprocess.check_output(command, env=env), b'foo="line\nbreak"\n')
        example_shell(private)
        self.assertEqual(subprocess.check_output(command, env=env), b'foo="line\\nbreak"\n')

    def test_raw_case_log_rejects_lossy_rows_before_aggregation(self):
        with patch.object(sys, "path", [str(ROOT / "tests/upstream"), *sys.path]):
            from upstream.run import run_suite

        suite = Path("jaq/tests/raw.rs")
        (self.work / suite.parts[0]).mkdir(exist_ok=True)
        producer = self.work / "raw producer"
        producer.write_text(f"""#!{sys.executable}
import os
from pathlib import Path
import sys
if sys.argv[1:] == ["--list"]:
    print(os.environ.get("CASE_LIST", "same: test"))
    raise SystemExit(0)
Path(os.environ["RJAQ_LOG"]).write_bytes(Path(os.environ["CASE_LOG"]).read_bytes())
print(os.environ.get("CASE_OUTPUT", ""), end="")
raise SystemExit(int(os.environ.get("CASE_STATUS", "0")))
""")
        producer.chmod(0o755)
        source = self.work / "raw cases.jsonl"
        candidate = self.work / "candidate"
        candidate.write_text("stand-in")

        def run(data, name=suite, **env):
            source.write_bytes(data)
            with patch.dict(os.environ, {"CASE_LOG": str(source), **env}, clear=False):
                return run_suite(self.work, candidate, 1, name, producer)

        detail = {"message": "quoted \\\"text\\\" and Unicode 雪", "nested": {"ok": True}}
        rows = run((json.dumps({"test": "same", "passed": False, "detail": detail},
                               ensure_ascii=False) + "\n" +
                    json.dumps({"test": "same", "passed": True}) + "\n").encode())
        self.assertEqual([row["passed"] for row in rows], [False, True])
        self.assertEqual(rows[0]["detail"], detail)

        prefix = b'{"test":"same","passed":true}\n'
        invalid = [
            (b'{"test":"same","passed":false,"passed":true}\n', "duplicate field"),
            (b'{"test":"same","passed":true,"passed":false}\n', "duplicate field"),
            (b'{"test":"same","passed":true,"detail":{"x":1,"\\u0078":2}}\n',
             "duplicate field"),
            *[(f'{{"test":"same","passed":{value}}}\n'.encode(), "JSON boolean")
              for value in (0, 1, 2)],
            *[(f'{{"test":"same","passed":true,"detail":{value}}}\n'.encode(),
               "invalid numeric constant") for value in ("NaN", "Infinity", "-Infinity")],
        ]
        for row, reason in invalid:
            with self.subTest(row=row):
                with self.assertRaisesRegex(ValueError, rf"jaq/tests/raw.rs line 2.*{reason}"):
                    run(prefix + row)

        for number in ("1e999", "-1e999", "1.7976931348623159e308", "-1.7976931348623159e308"):
            with self.subTest(number=number), self.assertRaisesRegex(ValueError, "raw.rs line 2.*non-finite"):
                run(prefix + b'{"test":"same","passed":true,"detail":[{"n":' + number.encode() + b'}]}')

        # The driver renames manual examples after run_suite. Validate the original IDs first.
        manual = Path("jaq/tests/manual.rs")
        examples = prefix.replace(b"same", b"examples")
        self.assertEqual(len(run(examples * 2, manual, CASE_LIST="examples: test")), 2)
        with self.assertRaisesRegex(ValueError, "manual.rs line 2: test"):
            run(examples + b'{"test":"","passed":true}', manual, CASE_LIST="examples: test")
        for listing in (": test", "examples: test\nexamples: test"):
            with self.subTest(listing=listing), self.assertRaisesRegex(ValueError, "manual.rs --list"):
                run(examples, manual, CASE_LIST=listing)

        output = io.StringIO()
        with self.assertRaises(subprocess.CalledProcessError), \
                patch.dict(os.environ, {"CASE_LOG": str(source), "CASE_STATUS": "23",
                                        "CASE_OUTPUT": "producer diagnostic\n"}, clear=False), \
                patch("sys.stdout", output):
            source.write_bytes(prefix)
            run_suite(self.work, candidate, 1, suite, producer)
        self.assertEqual(output.getvalue(), "producer diagnostic\n\n")

    def test_manual_replay_counts(self):
        good = "575 out of 575 tests passed\n"
        short = "1 out of 1 tests passed\n"
        for summary in ("", "0 out of 0 tests passed\n", short, "574 out of 575 tests passed\n",
                        "575 out of 576 tests passed\n", short + good, good + good, good + "more\n"):
            with self.subTest(summary=summary):
                p = self.run_job(self.rows, summary=summary)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn("manual replay summary", p.stderr)
                self.assertTrue(p.stdout.endswith(f"Testing {self.filters[-1]}\n" + summary))

    def test_manual_replay_entries(self):
        first, second, *tail = self.filters
        for name, entries, position in [
            ("missing", [], 1),
            ("short", self.filters[:-1], 575),
            ("extra", self.filters + [first], 576),
            ("swapped", [second, first, *tail], 1),
            ("duplicate", [first, first, *tail], 2),
            ("last", [*self.filters[:-1], first], 575),
            ("spacing", [first.rstrip(), second, *tail], 1),
            ("line break", [first.replace("\u2028", "\n"), second, *tail], 1),
        ]:
            with self.subTest(name=name):
                p = self.run_job(self.rows, filters=entries)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(f"manual replay case {position}:", p.stderr)
                self.assertTrue(p.stdout.endswith("575 out of 575 tests passed\n"))

    def test_bad_evidence(self):
        manual = next(r for r in self.rows if r["suite"] == "docs/jq-tests.jq")
        for invalid in (None, 3, " \t", "one\ntwo", "one\rtwo"):
            with self.subTest(invalid=invalid), patch.dict(manual, filter=invalid):
                p = self.run_job(self.rows)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn("invalid manual filter for case 1", p.stderr)
        for rows, reason in [(self.rows[:-1], "missing case"),
                             (upstream_rows("0" * 64), "binary_sha256 mismatch")]:
            with self.subTest(reason=reason):
                p = self.run_job(rows)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(reason, p.stderr)
                self.assertNotIn("Testing ", p.stdout)
        (self.work / "bazel-bin/rjaq.verdict").write_bytes(b"wrong build")
        p = self.run_job(self.rows)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("differs from its verdict", p.stderr)

    def test_core_propagates_upstream_failure_only_when_enabled(self):
        # Stand in for the build and earlier suites. Run the real core dispatcher.
        scripts = self.work / "scripts"
        (scripts / "ci.sh").write_bytes((ROOT / "scripts/ci.sh").read_bytes())
        for path in (scripts / "setup.sh", scripts / "test.sh", self.work / "bazel"):
            path.write_text("#!/bin/sh\nexit 0\n")
            path.chmod(0o755)
        for name in ("rjaq_test_harness", "rjaq_test_harness.verdict"):
            (self.work / "bazel-bin" / name).write_bytes(b"harness")
        (self.work / "tests").mkdir()
        for suite in ("differential", "planner", "upgrade"):
            (self.work / "tests" / f"{suite}.py").write_text(f"print('{suite}')\n")
        (scripts / "semantic_coverage.py").write_text("print('semantic')\n")
        (scripts / "ci-upstream.py").write_text("print('upstream')\nraise SystemExit(19)\n")
        env = dict(os.environ, HOME=str(self.work), PATH=f"{self.work}:{os.environ['PATH']}")
        # Exercise this dispatcher in isolation, even during a complete release run.
        for key in ("RJAQ_CI_UPSTREAM", "RJAQ_CI_FORWARD", "RJAQ_CI_SCALE", "GITHUB_STEP_SUMMARY"):
            env.pop(key, None)
        for enabled in (False, True):
            if enabled:
                env["RJAQ_CI_UPSTREAM"] = "1"
            p = subprocess.run(["bash", "./scripts/ci.sh", "core"], cwd=self.work, env=env,
                               capture_output=True, text=True, timeout=10)
            self.assertEqual(p.returncode, 19 if enabled else 0, p.stderr)
            self.assertIn("differential\nplanner\nupgrade\n", p.stdout)
            self.assertEqual(p.stdout.endswith("upstream\n"), enabled)
            self.assertEqual("semantic\n" in p.stdout, not enabled)


class ReportChecks(unittest.TestCase):
    def setUp(self):
        # The ordinary fixtures model two equal inventories even if the CLI grows.
        current = patch.object(discovery, "OPTIONS", discovery.BASE_OPTIONS.copy())
        current.start()
        self.addCleanup(current.stop)
        self.notices = {"licenses/" + name: (ROOT / name).read_bytes() for name in (
            "LICENSE", "THIRD_PARTY_NOTICES.md", "docs/licenses/jaq-MIT.txt")}
        self.notices["licenses/rattle/NOTICE"] = b"test notice\n"
        licenses = patch.object(release, "license_files", return_value=self.notices)
        licenses.start()
        self.addCleanup(licenses.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = self.root / release.ARCHIVE
        self.marker = self.root / "verified.sha256"
        self.digest, self.compiler = "a" * 64, "b" * 64
        build = (f"rjaq revision abc\nRattle revision def\nrjaq 1.2.3\n{self.digest}  ./bazel-bin/rjaq\n"
                 f"{self.compiler}  .rattle/rattle/build/rattle\n")
        (self.root / "performance").mkdir()
        (self.root / "build.txt").write_text(build + "CLI tests passed\n")
        (self.root / "performance/build.txt").write_text(build + "rjaq 0.10.0\n")
        self.prior = release.metadata("v0.18.0", "c" * 64)
        for key, result in [("previous_release", ("v0.18.0", self.prior)), ("source_tree", "tree")]:
            mock = patch.object(release, key, return_value=result)
            mock.start()
            self.addCleanup(mock.stop)
        self.upgrade = self.root / "upgrade.json"
        self.comparison = dict(
            schema=3, revision="abc", tree="tree",
            before=dict(version="0.18.0", sha256=self.prior["sha256"], agent_cli=True, discovery=True),
            after=dict(version="1.2.3", sha256=self.digest, agent_cli=True, discovery=True),
            cases=[dict(id=c.name, outcome="pass", changed=[], before_errors=[], after_errors=[],
                        timed_out=[False, False]) for c in upgrade.cases()])
        for row in self.comparison["cases"]:
            if row["id"] in ("per-file", "stats-then-error"):
                row.update(outcome="transition", changed=["stdout"])
        self.comparison["cases"].append(dict(id="discovery", outcome="pass", changed=[], before_errors=[],
                                             after_errors=[], timed_out=[False, False], inventories=[OPTIONS, OPTIONS]))
        self.upgrade.write_text(json.dumps(self.comparison))
        self.upstream = upstream_rows(self.digest)
        self.report = self.root / "upstream.jsonl"
        self.report.write_bytes(jsonl(random.Random(55).sample(self.upstream, len(self.upstream))))
        (self.root / "native.txt").write_text(
            'Executing tests from //:rjaq_test\n' + "-" * 77 + "\n"
            "ok      rjaq::one\nok      rjaq::two\n2 passed, 0 failed\n")
        (self.root / "differential.txt").write_text(
            "67 differential cases matched stdout, stderr and status (seeds (617, 701, 20261220) and fixed cases)\n")
        self.stream, self.prefix, self.response = scale_text_fixtures()
        self.assertEqual(len(self.stream), 16)
        (self.root / "performance/stream.txt").write_text("".join(reversed(self.stream)))
        (self.root / "performance/response.txt").write_text(self.prefix + repr(self.response) + "\n")
        (self.root / "private.log").write_text("local log")
        self.rows = performance_rows()
        rng = random.Random(26)
        for suite, rows in self.rows.items():
            rng.shuffle(rows)
            (self.root / f"performance/{suite}.jsonl").write_bytes(jsonl(rows))

    def verify(self, revision="abc", *, fresh=False, reports=None):
        return release.verification(reports or self.root, revision, "def", self.compiler, "v1.2.3",
                                    self.archive, fresh=fresh)

    def test_verification(self):
        self.assertEqual(len({r["suite"] for r in self.upstream}), 15)
        self.assertEqual(len({(r["suite"], r["test"]) for r in self.upstream}), 1064)
        self.assertEqual(len({(r["suite"], r["case"]) for r in self.upstream}), 1456)
        self.assertEqual({name: len(rows) for name, rows in self.rows.items()},
                         dict(budgets=14, summaries=18, traces=24, groups=4))
        self.assertEqual(sum(len(row["samples"]) for rows in self.rows.values() for row in rows), 208)
        self.assertEqual(self.verify(fresh=True), self.digest)
        with zipfile.ZipFile(self.archive) as bundle:
            self.assertEqual(set(bundle.namelist()), {*release.REPORTS, *self.notices, "verified.sha256"})
            self.assertIsNone(bundle.testzip())
            for name in ("native.txt", "differential.txt", "performance/stream.txt", "performance/response.txt"):
                self.assertEqual(bundle.read(name), (self.root / name).read_bytes())
        checksum = release.sha(self.archive)
        self.assertEqual(self.verify(), self.digest)
        self.assertEqual(release.sha(self.archive), checksum)
        with self.assertRaisesRegex(ValueError, "revision"):
            self.verify("other")
        (self.root / "performance/traces.jsonl").write_bytes(jsonl(self.rows["traces"][1:]))
        with self.assertRaisesRegex(ValueError, "incomplete verification results"):
            self.verify()

    def test_verified_bundle_contains_only_registered_reports(self):
        self.verify(fresh=True)
        with zipfile.ZipFile(self.archive) as bundle:
            self.assertTrue(set(release.REPORTS) <= set(bundle.namelist()))
            self.assertEqual({name for name in bundle.namelist() if name.endswith(".json")},
                             {name for name in release.REPORTS if name.endswith(".json")})

    def reject_text(self, name, variants):
        path = self.root / name
        original = path.read_bytes()
        for i, data in enumerate(variants):
            with self.subTest(name=name, variant=i):
                raw = data.encode("utf-8") if isinstance(data, str) else data
                path.write_bytes(raw)
                # Match the damaged bytes so the manifest cannot mask a missed validation.
                manifest = release.checksums({n: (self.root / n).read_bytes() for n in release.REPORTS})
                for marker in (manifest, manifest + release.checksums(self.notices)):
                    self.marker.write_bytes(marker)
                    with self.assertRaisesRegex(ValueError, path.name):
                        self.verify()
                    self.assertFalse(self.archive.exists())
                    self.assertEqual(path.read_bytes(), raw)
                self.archive.write_bytes(b"obsolete archive")
                with self.assertRaisesRegex(ValueError, path.name):
                    self.verify(fresh=True)
                self.assertEqual(self.marker.read_bytes(), b"")
                self.assertFalse(self.archive.exists())
                self.assertEqual(path.read_bytes(), raw)
        path.write_bytes(original)

    def test_text_report_framing(self):
        for name in ("native.txt", "differential.txt", "performance/stream.txt", "performance/response.txt"):
            path = self.root / name
            text = path.read_text()
            # Match the damaged bytes on both repack paths as well as a fresh seal.
            self.reject_text(name, [text.replace("\n", sep) for sep in
                                    ("\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029")])
            path.write_bytes(text.replace("\n", "\r\n").encode())
        self.assertEqual(release.check_stream((self.root / "performance/stream.txt").read_bytes()), len(self.stream))
        self.verify(fresh=True)
        self.verify()

    def test_native_and_differential_reports(self):
        native = (self.root / "native.txt").read_text()
        self.reject_text("native.txt", [
            "0 passed, 0 failed\n", "267 passed, 1 failed\n", "ok      one\n",
            native.replace("two", "one"), native.replace("ok      rjaq::one\n", ""),
            native.replace("rjaq::one", "\x00"), native.replace("two", "tw\x7fo"),
            native.replace("2 passed", "1 passed"), native.replace("0 failed", "1 failed"),
            native + "2 passed, 0 failed\n", "FAILED rjaq::bad\n" + native,
            native + "interrupted\n",
        ])
        diff = (self.root / "differential.txt").read_text()
        self.reject_text("differential.txt", [
            "passed\n", diff.replace("67", "66"), diff.replace("617", "618"),
            diff + diff, diff + "failed\n", diff[:45],
        ])

    def test_stream_and_response_reports(self):
        rows = self.stream
        stream = "".join(rows)
        self.reject_text("performance/stream.txt", [
            "".join(rows[1:]), rows[1] + "".join(rows[1:]), stream + rows[0],
            stream.replace("1024 MiB", "1 MiB"), stream.replace("8192 rows", "8191 rows"),
            stream.replace("65536 rows, 2.50", "65536 rows, 4.51"), stream[:-9],
            *[stream.replace("2.50", bad, 1) for bad in ("NaN", "inf", "-1.00", "0.00", "8.00")],
        ])
        line = self.prefix + repr(self.response) + "\n"
        self.reject_text("performance/response.txt", [
            "   \n", line + line, line[:-6], line + "failed\n", line.replace("384 MiB", "1 MiB"),
            line.replace("320 MiB", "512 MiB"), line.replace("{", "{'output_bytes': 1, "),
            *[self.prefix + repr(dict(self.response, **change)) + "\n" for change in [
                dict(output_bytes=402653184), dict(limit_bytes=2097152), dict(input_rows=1),
                dict(output_rows=True), dict(peak_bytes=1048577), dict(peak_accumulator_bytes=0),
                dict(materialized=0), dict(merge_passes=1), dict(spill_bytes=0), dict(group_count=2),
                dict(merge_write_bytes=0), dict(peak_merge_bytes=0),
                dict(peak_merge_bytes=0, peak_bytes=self.response["limit_bytes"] - 4),
                dict(merge_write_bytes=self.response["spill_bytes"] + 1),
                dict(peak_group_rows=self.response["input_rows"] + 1),
                *[{key: self.response["peak_bytes"] + 1} for key in (
                    "peak_merge_bytes", "peak_accumulator_bytes", "peak_pipeline_bytes", "peak_output_bytes")],
            ]],
        ])

    def test_response_payload_reads_and_merge_depth(self):
        name = "performance/response.txt"
        rows = self.response["encoded_rows"]
        # Keep the unmodified scale sample alongside the synthetic reports.
        measured = dict(peak_bytes=1045327, spill_bytes=1786958437, merge_write_bytes=980177508,
                        payload_buffers=168366, peak_merge_bytes=73744)

        def report(**change):
            return self.prefix + repr(dict(self.response, **change)) + "\n"

        # Runs of 96, 12 and 4 rows give 512, 4096 and 12288 runs with
        # uniform path lengths. With one row per run, 8**5 rows travel
        # six levels and the remaining 4 * 8**4 travel five. Give each
        # synthetic row some framing space in both spill counters.
        controls = []
        for depth in (3, 4, 5, 6):
            reads = depth * rows if depth < 6 else 5 * rows + 8**5
            controls.append(dict(merge_passes=depth, payload_buffers=reads,
                                 merge_write_bytes=(reads - rows) * 8224,
                                 spill_bytes=reads * 8224 + self.response["output_bytes"]))

        self.reject_text(name, [
            report(payload_buffers=0), report(payload_buffers=rows),
            report(payload_buffers=138566), report(payload_buffers=3 * rows - 63 * 127 - 1),
            report(payload_buffers=4 * rows), report(merge_passes=6),
            report(**dict(measured, merge_passes=6)),
            report(**dict(measured, payload_buffers=168803)),
            report(**dict(measured, merge_write_bytes=(measured["payload_buffers"] - rows) * 8192 - 1)),
            report(**dict(measured, spill_bytes=measured["merge_write_bytes"] + rows * 8192 - 1)),
            report(merge_passes=2), report(merge_passes=7), report(merge_passes=rows + 1),
            # Three passes cannot account for the original 150,000 reads.
            report(merge_passes=3), report(**dict(controls[0], payload_buffers=3 * rows + 1)),
        ])
        for text in (report(), report(**measured), *(report(**control) for control in controls)):
            with self.subTest(text=text):
                (self.root / name).write_text(text)
                self.assertEqual(self.verify(fresh=True), self.digest)
                self.assertEqual(self.verify(), self.digest)
                extracted = self.root / "extracted"
                with zipfile.ZipFile(self.archive) as bundle:
                    bundle.extractall(extracted)
                self.assertEqual(self.verify(reports=extracted), self.digest)

    def test_direct_merge_io_near_limit(self):
        for spare in (0, 3):
            stats = dict(self.response, peak_bytes=self.response["limit_bytes"] - spare, peak_merge_bytes=0)
            (self.root / "performance/response.txt").write_text(self.prefix + repr(stats) + "\n")
            self.verify(fresh=True)
            self.verify()

    def test_larger_native_inventory_and_independent_peaks(self):
        rows = [f"ok      rjaq::test_{i}\n" for i in range(269)]
        (self.root / "native.txt").write_text("".join(rows) + "269 passed, 0 failed\n")
        # Valid even though the sum of the separate peaks exceeds the budget.
        stats = dict(self.response, peak_output_bytes=self.response["peak_bytes"],
                     peak_group_rows=self.response["input_rows"])
        (self.root / "performance/response.txt").write_text(self.prefix + repr(stats) + "\n")
        self.verify(fresh=True)
        original = self.archive.read_bytes()
        self.verify()
        self.assertEqual(self.archive.read_bytes(), original)

    def test_manifest_and_extracted_repack(self):
        self.verify(fresh=True)
        extracted = self.root / "extracted"
        with zipfile.ZipFile(self.archive) as bundle:
            bundle.extractall(extracted)
        for folder in (self.root, extracted):
            subprocess.run(["sha256sum", "-c", "--quiet", "verified.sha256"], cwd=folder, check=True)
        manifest = (extracted / "verified.sha256").read_text()
        for name, data in self.notices.items():
            self.assertIn(f"  {name}\n", manifest)
            self.assertEqual((extracted / name).read_bytes(), data)
        self.assertTrue((extracted / "licenses/THIRD_PARTY_NOTICES.md").is_file())
        checksum = release.sha(self.archive)
        self.verify(reports=extracted)
        self.assertEqual(release.sha(self.archive), checksum)
        self.notices["licenses/LICENSE"] = b"changed\n"
        with self.assertRaisesRegex(ValueError, "incomplete verification results"):
            self.verify(reports=extracted)

    def test_damaged_extracted_licenses(self):
        self.verify(fresh=True)
        local = self.marker.read_bytes()
        extracted = self.root / "extracted"
        with zipfile.ZipFile(self.archive) as bundle:
            bundle.extractall(extracted)
        self.archive = extracted / "repacked.zip"
        marker = extracted / "verified.sha256"
        full = marker.read_bytes()
        for name, data in self.notices.items():
            path = extracted / name
            for damage in ("missing", "altered", "symlink"):
                with self.subTest(name=name, damage=damage):
                    path.unlink(missing_ok=True)
                    self.archive.unlink(missing_ok=True)
                    if damage == "altered":
                        path.write_bytes(data + b"changed")
                    if damage == "symlink":
                        copy = extracted / "same-bytes"
                        copy.write_bytes(data)
                        path.symlink_to(copy)
                    with self.assertRaisesRegex(ValueError, name):
                        self.verify(reports=extracted)
                    self.assertFalse(self.archive.exists())
            path.unlink(missing_ok=True)
            path.write_bytes(data)
        directory = extracted / "licenses"
        directory.rename(extracted / "saved")
        with self.assertRaisesRegex(ValueError, "license file"):
            self.verify(reports=extracted)
        directory.symlink_to(extracted / "saved", target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.verify(reports=extracted)
        directory.unlink()
        (extracted / "saved").rename(directory)
        page = directory / "THIRD_PARTY_NOTICES.md"
        page.write_bytes(b"changed")
        for seal in (local, full.replace(release.sha(ROOT / page.name).encode(), release.sha(page).encode())):
            marker.write_bytes(seal)
            with self.assertRaises(ValueError):
                self.verify(reports=extracted)
            self.assertFalse(self.archive.exists())

    def test_upgrade_report_encoding(self):
        text = self.upgrade.read_text(encoding="utf-8")
        invalid = [text.encode("utf-8-sig"), text.encode()[:-1] + b"\xff}"]
        for codec in ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"):
            invalid.extend([text.encode(codec), ("\ufeff" + text).encode(codec)])
        self.reject_text("upgrade.json", invalid)

        for data in (text.encode(), b" \t\r\n" + text.encode() + b"\n"):
            self.upgrade.write_bytes(data)
            for fresh in (True, False):
                with self.subTest(fresh=fresh, final_lf=data.endswith(b"\n")):
                    self.assertEqual(self.verify(fresh=fresh), self.digest)
                    self.assertEqual(self.upgrade.read_bytes(), data)
                    with zipfile.ZipFile(self.archive) as bundle:
                        self.assertEqual(bundle.read("upgrade.json"), data)

    def test_upgrade_inventory_and_results(self):
        self.verify(fresh=True)
        report = self.comparison
        first, *rest = report["cases"]
        for changes in [
            dict(cases=rest), dict(cases=[rest[0], *rest]), dict(cases=[*rest, first]),
            dict(revision="stale"), dict(tree="different"), dict(schema=1), dict(path="/private"),
            dict(before=dict(report["before"], sha256=self.digest)),
            dict(after=dict(report["after"], sha256=self.prior["sha256"])),
            dict(after=dict(report["after"], version="1.2.2")),
            dict(before=dict(report["before"], agent_cli=1)),
            *(dict(cases=[dict(first, **change), *rest]) for change in [
                dict(outcome="fail"), dict(outcome="transition"), dict(outcome="addition"),
                dict(changed=["files"]), dict(timed_out=[0, False]), dict(timed_out=[False, True]),
                dict(before_errors=["stderr"]), dict(after_errors=["status"]),
            ]),
        ]:
            with self.subTest(fields=list(changes)):
                self.upgrade.write_text(json.dumps(dict(report, **changes)))
                with self.assertRaisesRegex(ValueError, "upgrade.json"):
                    self.verify(fresh=True)
                self.assertFalse(self.archive.exists())
                self.assertEqual(self.marker.read_bytes(), b"")
        self.upgrade.write_text('{"tree":"/private",' + json.dumps(report)[1:])
        with self.assertRaisesRegex(ValueError, "upgrade.json duplicate field"):
            self.verify(fresh=True)
        self.upgrade.unlink()
        with self.assertRaisesRegex(FileNotFoundError, "upgrade.json"):
            self.verify(fresh=True)

    def test_upgrade_addition_and_transitions(self):
        for old, new, changes in [
            ("0.16.0", "0.17.0", {"explain": ("addition", ["status", "stdout", "stderr"])}),
            ("0.14.0", "0.15.0", {"dotfile": ("transition", ["files"]),
                                  "in-place-conflict": ("transition", ["status", "stderr", "files"])}),
        ]:
            with self.subTest(old=old):
                release.previous_release.return_value = ("v" + old, release.metadata("v" + old, self.prior["sha256"]))
                report = json.loads(self.upgrade.read_bytes())
                report["schema"] = 2
                report["cases"].pop()
                for row in report["cases"]:
                    if row["id"] in ("per-file", "stats-then-error"):
                        row.update(outcome="pass", changed=[])
                del report["before"]["discovery"], report["after"]["discovery"]
                report["before"].update(version=old, agent_cli=False)
                report["after"].update(version=new, agent_cli=new == "0.17.0")
                def check():
                    release.check_upgrade(json.dumps(report), "abc", "v" + new, self.digest)
                with self.assertRaisesRegex(ValueError, "upgrade.json"):
                    check()
                for row in report["cases"]:
                    if row["id"] in changes:
                        row["outcome"], row["changed"] = changes[row["id"]]
                check()
                release.check_upgrade(json.dumps(report).encode(), "abc", "v" + new, self.digest)
                next(r for r in report["cases"] if r["id"] in changes)["changed"] = []
                with self.assertRaisesRegex(ValueError, "upgrade.json"):
                    check()

    def test_first_discovery_inventory(self):
        release.previous_release.return_value = ("v0.17.0", release.metadata("v0.17.0", self.prior["sha256"]))
        report = self.comparison
        report["before"].update(version="0.17.0", discovery=False)
        row = report["cases"][-1]
        row.update(outcome="addition", changed=["inventory"], inventories=[None, OPTIONS])
        self.upgrade.write_text(json.dumps(report))
        self.assertEqual(self.verify(fresh=True), self.digest)
        self.assertEqual(self.verify(), self.digest)
        for change in [dict(outcome="pass"), dict(changed=[]), dict(inventories=[OPTIONS, OPTIONS]),
                       dict(inventories=[None, None])]:
            self.upgrade.write_text(json.dumps(dict(report, cases=[*report["cases"][:-1], dict(row, **change)])))
            with self.assertRaisesRegex(ValueError, "upgrade.json expected discovery"):
                self.verify(fresh=True)

    def test_additive_discovery_inventory(self):
        expanded = discovery.BASE_OPTIONS + ["--z-next"]
        candidate = dict(count=44, sha256="5aa325a0a98e3ba53d89d4ea5b22accbcfe443583f7ec035b1ea864354fae415")
        row = self.comparison["cases"][-1]
        with patch.object(discovery, "OPTIONS", expanded):
            # Stale equal inventories cannot pass for a larger candidate.
            with self.assertRaisesRegex(ValueError, "upgrade.json expected discovery"):
                self.verify(fresh=True)
            row.update(outcome="addition", changed=["inventory"], inventories=[OPTIONS, candidate])
            self.upgrade.write_text(json.dumps(self.comparison))
            self.verify(fresh=True)
            self.verify()
            for inventories in ([candidate, candidate], [candidate, OPTIONS], [OPTIONS, OPTIONS]):
                row.update(inventories=inventories)
                self.upgrade.write_text(json.dumps(self.comparison))
                with self.assertRaisesRegex(ValueError, "upgrade.json expected discovery"):
                    self.verify(fresh=True)
        with patch.object(discovery, "OPTIONS", discovery.BASE_OPTIONS[:-1]):
            with self.assertRaisesRegex(ValueError, "removed option"):
                self.verify(fresh=True)

    def test_discovery_evidence_on_seal_and_repack(self):
        report = self.comparison
        *others, row = report["cases"]
        renamed = dict(OPTIONS, sha256="d" * 64)
        for mutation in [
            dict(cases=others), dict(cases=[*others, row, row]), dict(cases=[*others[:-1], row, row]),
            dict(cases=[row, *others]), dict(schema=2),
            dict(before=dict(report["before"], discovery=1)), dict(after=dict(report["after"], discovery=False)),
            dict(revision="stale"), dict(tree="old"), dict(after=dict(report["after"], sha256=self.prior["sha256"])),
            *(dict(cases=[*others, dict(row, **change)]) for change in [
                dict(id="capabilities"), dict(outcome="addition"), dict(path="/private"),
                dict(timed_out=[0, False]), dict(after_errors=["missing"]), dict(inventories=[OPTIONS]),
                dict(inventories=[None, OPTIONS]), dict(inventories=[OPTIONS, dict(OPTIONS, count=43.0)]),
                dict(inventories=[renamed, renamed]), dict(inventories=[OPTIONS, dict(OPTIONS, names=[])]),
            ]),
        ]:
            with self.subTest(mutation=mutation):
                self.upgrade.write_text(json.dumps(dict(report, **mutation)))
                with self.assertRaisesRegex(ValueError, "upgrade.json"):
                    self.verify(fresh=True)
                self.assertEqual(self.marker.read_bytes(), b"")
                self.assertFalse(self.archive.exists())
                # Even a manifest recomputed for the altered report must fail.
                self.marker.write_bytes(release.checksums({n: (self.root / n).read_bytes() for n in release.REPORTS}))
                with self.assertRaisesRegex(ValueError, "upgrade.json"):
                    self.verify()
                self.assertFalse(self.archive.exists())

    def test_upgrade_repack_and_failed_rerun(self):
        self.verify(fresh=True)
        digest = release.sha(self.upgrade)
        self.upgrade.write_text(json.dumps(dict(self.comparison, tree="stale")))
        with self.assertRaisesRegex(ValueError, "incomplete verification"):
            self.verify()
        self.marker.write_text(self.marker.read_text().replace(digest, release.sha(self.upgrade)))
        with self.assertRaisesRegex(ValueError, "upgrade.json"):
            self.verify()
        self.upgrade.write_text(json.dumps(self.comparison))
        self.verify(fresh=True)
        with patch("subprocess.run"), patch.object(release, "compare_upgrade", side_effect=ValueError("failed replay")):
            with self.assertRaisesRegex(ValueError, "failed replay"):
                release.verify(self.root, "abc", "v1.2.3")
        self.assertFalse(self.upgrade.exists())
        self.assertEqual(self.marker.read_bytes(), b"")
        self.assertFalse(self.archive.exists())

    def test_mismatched_reports(self):
        bench = self.root / "performance/build.txt"
        build = bench.read_text()
        bench.write_text(build.replace(self.digest, "c" * 64))
        with self.assertRaisesRegex(ValueError, "different build"):
            self.verify(fresh=True)

    def reject_upstream(self, data, reason):
        self.report.write_bytes(data)
        with self.assertRaisesRegex(ValueError, reason) as caught:
            self.verify(fresh=True)
        self.assertIn("upstream.jsonl", str(caught.exception))
        self.assertEqual(self.marker.read_bytes(), b"")
        self.assertFalse(self.archive.exists())

    def test_jsonl_physical_lines(self):
        separators = "\u0085\u2028\u2029"
        first = ('{"text":"' + separators + '",\r"ok":true}').encode()
        self.assertEqual(list(release.report_rows("demo", first + b'\r\n{"id":2}')),
                         [("demo line 1", {"text": separators, "ok": True}), ("demo line 2", {"id": 2})])
        with self.assertRaisesRegex(ValueError, "demo line 2 invalid JSON"):
            list(release.report_rows("demo", first + b"\n" + b'{"bad":"\xff"}'))
        for name in ("upstream.jsonl", *release.MEASUREMENT_REPORTS):
            path = self.root / name
            data = path.read_bytes().removesuffix(b"\n").replace(b"\n", b"\r\n")
            path.write_bytes(data.replace(b"{", b"{\r", 1))
        self.assertEqual(self.verify(fresh=True), self.digest)
        self.assertEqual(self.verify(), self.digest)

    def test_invalid_jsonl_framing(self):
        for name in ("upstream.jsonl", *release.MEASUREMENT_REPORTS):
            path = self.root / name
            original = path.read_bytes()
            first, remaining = original.split(b"\n", 1)
            second, rest = remaining.split(b"\n", 1)
            for defect, tail in [
                ("BOM", b"\xef\xbb\xbf" + remaining),
                ("bad UTF-8", b"\xff" + remaining),
                ("blank", b" \r\n" + remaining),
                ("empty", b"\n" + remaining),
                ("UTF-16LE", second.decode().encode("utf-16le") + b"\n" + rest),
                ("UTF-32BE", second.decode().encode("utf-32be") + b"\n" + rest),
                ("lone CR", remaining.replace(b"\n", b"\r", 1)),
            ]:
                path.write_bytes(first + b"\r\n" + tail)
                manifest = release.checksums({key: (self.root / key).read_bytes() for key in release.REPORTS})
                receipts = [("fresh", None), ("local", manifest),
                            ("extracted", manifest + release.checksums(self.notices))]
                for mode, receipt in receipts:
                    with self.subTest(report=name, defect=defect, mode=mode):
                        if receipt is not None:
                            self.marker.write_bytes(receipt)
                        with self.assertRaisesRegex(ValueError, "line 2 invalid JSON") as caught:
                            self.verify(fresh=receipt is None)
                        self.assertIn(name, str(caught.exception))
                        self.assertEqual(self.marker.read_bytes(), receipt or b"")
                        self.assertFalse(self.archive.exists())
            path.write_bytes(original)

    def test_duplicate_report_fields(self):
        control = b'{"a":"same","nested":{"a":"same","b":"same"}}\n'
        self.assertEqual(list(release.report_rows("test.jsonl", control)),
                         [("test.jsonl line 1", json.loads(control))])
        reports = [(self.report, "passed", True, False)]
        for suite, rows in self.rows.items():
            path = self.root / f"performance/{suite}.jsonl"
            reports.extend([(path, "ms", rows[1]["ms"], -3),
                            (path, "spill_bytes", rows[1]["group_stats"]["spill_bytes"], -1)])
        for path, field, valid, invalid in reports:
            original = path.read_bytes()
            lines = original.splitlines(keepends=True)
            key = json.dumps(field) + ": "
            good, bad = [(key + json.dumps(value)).encode() for value in (valid, invalid)]
            self.assertIn(good, lines[1])
            for pair in ((bad, good), (good, bad), (good, good)):
                with self.subTest(report=path.name, field=field, pair=pair):
                    row = lines[1].replace(good, b", ".join(pair), 1)
                    path.write_bytes(b"".join([lines[0], row, *lines[2:]]))
                    with self.assertRaisesRegex(ValueError, "line 2.*duplicate field") as caught:
                        self.verify(fresh=True)
                    self.assertIn(str(path.relative_to(self.root)), str(caught.exception))
                    self.assertNotIn(row.decode().strip(), str(caught.exception))
                    self.assertEqual(self.marker.read_bytes(), b"")
                    self.assertFalse(self.archive.exists())
            path.write_bytes(original)

    def test_duplicate_report_fields_on_repack(self):
        self.verify(fresh=True)
        self.archive = self.root / "repacked.zip"
        for path, field in [(self.report, b'"passed": true'),
                            (self.root / "performance/groups.jsonl", b'"spill_bytes": 0')]:
            with self.subTest(report=path.name):
                original, manifest = path.read_bytes(), self.marker.read_text()
                digest = release.sha(path)
                path.write_bytes(original.replace(field, field + b", " + field, 1))
                self.marker.write_text(manifest.replace(digest, release.sha(path)))
                with self.assertRaisesRegex(ValueError, "line 1.*duplicate field"):
                    self.verify()
                self.assertFalse(self.archive.exists())
                path.write_bytes(original)
                self.marker.write_text(manifest)

    def test_upstream_inventory(self):
        self.verify(fresh=True)
        self.reject_upstream(jsonl([dict(binary_sha256=self.digest, passed=True)]), "line 1.*suite")
        self.reject_upstream(b"", "empty")
        self.reject_upstream(jsonl(self.upstream[:1]) + b"{\n", "line 2.*invalid JSON")
        self.reject_upstream(jsonl([None]), "line 1.*object")
        last = self.upstream[-1]
        self.reject_upstream(jsonl(self.upstream[:-1]), f"{last['suite']}.*missing case {last['case']}")
        subset = [r for r in self.upstream if r["suite"] in inventory.INTEGRATION]
        self.reject_upstream(jsonl(subset), "missing suite")
        first, second, *rest = self.upstream
        self.reject_upstream(jsonl([second, second, *rest]), "line 2.*duplicate case 2")
        self.reject_upstream(jsonl([dict(first, test=second["test"]), second, *rest]),
                             f"{first['suite']}.*expected .* distinct tests")

    def test_upstream_fields(self):
        first, *rest = self.upstream
        tail = jsonl(rest)
        for field, invalid in [
            ("suite", ["unknown", []]),
            ("case", [0, inventory.RELEASE[first["suite"]][1] + 1, True, 1.0, "1"]),
            ("test", ["", "  ", 1]),
            ("revision", ["0" * 40]),
            ("binary_sha256", ["c" * 64]),
            ("passed", [False, "false", 1]),
        ]:
            for value in [None, *invalid]:
                with self.subTest(field=field, value=value):
                    row = first.copy()
                    if value is None:
                        del row[field]
                    else:
                        row[field] = value
                    self.reject_upstream(jsonl([row]) + tail, f"line 1.*{field}")

    def test_report_constants(self):
        control = b'{"values": [1.25e2, -3E-1]}\n'
        self.assertEqual(list(release.report_rows("test.jsonl", control)),
                         [("test.jsonl line 1", {"values": [125, -0.3]})])
        with self.assertRaisesRegex(ValueError, "test.jsonl line 2 invalid JSON"):
            list(release.report_rows("test.jsonl", control + b'{"metadata": [[{"value": -Infinity}]]}\n'))
        for name in ("upstream.jsonl", *release.MEASUREMENT_REPORTS):
            path = self.root / name
            original = path.read_bytes()
            first, second, rest = original.split(b"\n", 2)
            row = dict(json.loads(second), extra="private contents")
            for token in ("NaN", "Infinity", "-Infinity"):
                with self.subTest(report=name, token=token):
                    if path == self.report:
                        row["error"] = token
                    else:
                        row["group_stats"]["input_rows"] = token
                    quoted = first + b"\n" + jsonl([row]) + rest
                    path.write_bytes(quoted)
                    self.assertEqual(self.verify(fresh=True), self.digest)
                    self.archive.unlink()
                    digest = release.sha(path)
                    path.write_bytes(quoted.replace(json.dumps(token).encode(), token.encode(), 1))
                    # A matching manifest must not bypass parsing on repack.
                    self.marker.write_text(self.marker.read_text().replace(digest, release.sha(path)))
                    for fresh in (False, True):
                        with self.assertRaisesRegex(ValueError, f"{name} line 2 invalid JSON") as caught:
                            self.verify(fresh=fresh)
                        self.assertNotIn("private contents", str(caught.exception))
                        self.assertFalse(self.archive.exists())
                    self.assertEqual(self.marker.read_bytes(), b"")
                    path.write_bytes(original)

    def test_upstream_repack(self):
        self.verify(fresh=True)
        self.archive = self.root / "repacked.zip"
        digest = release.sha(self.report)
        self.report.write_bytes(jsonl(self.upstream[:-1]))
        with self.assertRaisesRegex(ValueError, "incomplete verification results"):
            self.verify()
        # A matching manifest alone cannot certify an incomplete run.
        self.marker.write_text(self.marker.read_text().replace(digest, release.sha(self.report)))
        with self.assertRaisesRegex(ValueError, "upstream.jsonl.*missing case"):
            self.verify()
        self.assertFalse(self.archive.exists())

    def reject(self, suite, rows, reason, identity):
        name = f"performance/{suite}.jsonl"
        path = self.root / name
        path.write_bytes(jsonl(rows))
        try:
            with self.assertRaisesRegex(ValueError, reason) as caught:
                self.verify(fresh=True)
            self.assertIn(name, str(caught.exception))
            self.assertIn(identity, str(caught.exception))
            self.assertEqual(self.marker.read_bytes(), b"")
            self.assertFalse(self.archive.exists())
        finally:
            path.write_bytes(jsonl(self.rows[suite]))

    def test_missing_workloads(self):
        # Start with a real success marker and archive, then lose a complete pair.
        self.verify(fresh=True)
        budgets = self.rows["budgets"]
        self.reject("budgets", [r for r in budgets if r["case"] != "regroup"], "missing", "regroup")
        traces = self.rows["traces"]
        self.reject("traces", traces[1:], "missing", traces[0]["case"])
        groups = self.rows["groups"]
        self.reject("groups", [r for r in groups if r["query"].endswith("length")], "missing", "max_by(.seq)")

    def test_duplicate_and_unexpected_workloads(self):
        for suite, rows in self.rows.items():
            key = "query" if suite == "groups" else "case"
            with self.subTest(suite=suite):
                self.reject(suite, rows + [rows[0]], "duplicate", rows[0][key])
                changed = [dict(r, **{key: "dummy"}) if r[key] == rows[0][key] else r for r in rows]
                self.reject(suite, changed, "unexpected", "dummy")
        for suite, field, value in [("groups", "max_group_bytes", 1024), ("groups", "groups", 42),
                                    ("groups", "query", []), ("summaries", "version", "rjaq 0.0.1"),
                                    ("budgets", "program", "unknown")]:
            with self.subTest(field=field):
                first, *rest = self.rows[suite]
                self.reject(suite, [dict(first, **{field: value}), *rest], "unexpected", str(value))

    def test_malformed_rows(self):
        for line in [b"{", b"null", b"[]"]:
            with self.subTest(line=line):
                path = self.root / "performance/groups.jsonl"
                path.write_bytes(jsonl(self.rows["groups"][:1]) + line + b"\n")
                with self.assertRaisesRegex(ValueError, "performance/groups.jsonl line 2"):
                    self.verify(fresh=True)

    def test_measurement_consistency(self):
        self.assertEqual(self.verify(fresh=True), self.digest)
        for suite, rows in self.rows.items():
            first, *rest = rows
            identity = first["query" if suite == "groups" else "case"]
            for field in ("bytes", "ms", "peak_MiB", "samples", "throughput_MiB_s"):
                with self.subTest(suite=suite, missing=field):
                    changed = first.copy()
                    del changed[field]
                    self.reject(suite, [changed, *rest], field, identity)

            # Changing the slow sample's time leaves both medians intact.
            (elapsed, rss), *tail = first["samples"]
            for change, reason in [
                (dict(ms=99999), "invalid ms"),
                (dict(peak_MiB=first["peak_MiB"] + 0.0001), "peak_MiB"),
                (dict(bytes=2 << 20), "throughput_MiB_s.*bytes"),
                (dict(throughput_MiB_s=[51, *first["throughput_MiB_s"][1:]]), "throughput_MiB_s"),
                (dict(throughput_MiB_s=first["throughput_MiB_s"][::-1]), "throughput_MiB_s"),
                (dict(samples=[[elapsed + 1, rss], *tail]), "throughput_MiB_s"),
                (dict(samples=[[elapsed, rss + 1], *tail]), "peak_MiB"),
            ]:
                with self.subTest(suite=suite, change=change):
                    self.reject(suite, [dict(first, **change), *rest], reason, identity)

    def test_zero_rates_and_numeric_types(self):
        # One byte over two milliseconds rounds to zero MiB/s. Make booleans
        # equal to the expected numbers so equality alone cannot pass this test.
        rows = self.rows["groups"]
        rows[0].update(bytes=1, samples=[[1, 0], [2, 0], [1, 0]], ms=1, peak_MiB=0,
                       throughput_MiB_s=[0.001, 0, 0.001])
        rows[1].update(bytes=0, throughput_MiB_s=[0, 0, 0])
        (self.root / "performance/groups.jsonl").write_bytes(jsonl(rows))
        self.assertEqual(self.verify(fresh=True), self.digest)
        first, *rest = rows
        for field, value in [
            ("bytes", True), ("bytes", 1.0), ("bytes", -1),
            ("ms", True), ("peak_MiB", False), ("throughput_MiB_s", [0.001, False, 0.001]),
        ]:
            with self.subTest(field=field, value=value):
                self.reject("groups", [dict(first, **{field: value}), *rest], field, first["query"])

    def test_group_limits(self):
        for suite, rows in self.rows.items():
            name = f"performance/{suite}.jsonl"
            # Old controls have no newer counters. Both endpoints are valid.
            for row in rows:
                stats = row["group_stats"]
                stats["peak_bytes"] = stats["limit_bytes"]
            release.check_measurements(name, jsonl(rows), "rjaq 1.2.3")
            for i, row in enumerate(rows):
                stats = row["group_stats"]
                limit = stats["limit_bytes"]
                bad = [("limit_bytes", 2 * limit), ("peak_bytes", limit + 1)]
                for field in ("limit_bytes", "peak_bytes"):
                    bad.extend((field, value) for value in (math.nan, math.inf, -math.inf))
                if suite == "budgets":
                    bad.extend([("spill_bytes", 0), ("merge_passes", 0)])
                for field, value in bad:
                    with self.subTest(suite=suite, line=i + 1, field=field, value=value):
                        changed = dict(row, group_stats={**stats, field: value})
                        data = jsonl([*rows[:i], changed, *rows[i+1:]])
                        with self.assertRaisesRegex(ValueError, field) as caught:
                            release.check_measurements(name, data, "rjaq 1.2.3")
                        message = str(caught.exception)
                        self.assertIn(f"{name} line {i + 1} ", message)
                        if not math.isfinite(value):
                            self.assertIn("invalid JSON", message)
                        self.assertIn(row.get("query") or row["case"], message)
                        if "program" in row:
                            self.assertIn(row["program"], message)

    def test_invalid_group_limits(self):
        first, *rest = self.rows["traces"]
        for field in ("limit_bytes", "peak_bytes"):
            for value in (None, False, -1, 0.0, float(1 << 20)):
                with self.subTest(field=field, value=value):
                    stats = first["group_stats"].copy()
                    if value is None:
                        del stats[field]
                    else:
                        stats[field] = value
                    self.reject("traces", [dict(first, group_stats=stats), *rest], field, first["case"])

    def test_budget_spill_repack(self):
        self.verify(fresh=True)
        self.archive = self.root / "repacked.zip"
        path = self.root / "performance/budgets.jsonl"
        digest = release.sha(path)
        first, *rest = self.rows["budgets"]
        stats = dict(first["group_stats"], merge_passes=0)
        path.write_bytes(jsonl([dict(first, group_stats=stats), *rest]))
        self.marker.write_text(self.marker.read_text().replace(digest, release.sha(path)))
        with self.assertRaisesRegex(ValueError, "performance/budgets.jsonl.*merge_passes"):
            self.verify()
        self.assertFalse(self.archive.exists())

    def test_measurement_repack(self):
        self.verify(fresh=True)
        self.archive = self.root / "repacked.zip"
        path = self.root / "performance/groups.jsonl"
        digest = release.sha(path)
        first, *rest = self.rows["groups"]
        path.write_bytes(jsonl([dict(first, ms=10.125), *rest]))
        self.marker.write_text(self.marker.read_text().replace(digest, release.sha(path)))
        with self.assertRaisesRegex(ValueError, "performance/groups.jsonl.*invalid ms"):
            self.verify()
        self.assertFalse(self.archive.exists())

    def test_invalid_measurements(self):
        first, *rest = self.rows["summaries"]
        rates = first["throughput_MiB_s"]
        identity = (first["case"], first["program"], first["version"])
        for change, reason in [
            (dict(bytes=10 ** 400), "overflow.*bytes"),
            (dict(samples=[[1, 0]] * 2, throughput_MiB_s=[0] * 2), "expected 3 samples"),
            (dict(samples=[[1, 0]] * 4, throughput_MiB_s=[0] * 4), "expected 3 samples"),
            (dict(throughput_MiB_s=[1]), "throughput"),
            (dict(samples=None), "samples"),
            (dict(samples=[[1]] * 3), "sample"),
            (dict(samples=[["1", 2]] * 3), "elapsed"),
            (dict(samples=[[True, 2]] * 3), "elapsed"),
            (dict(samples=[[0, 1]] * 3), "elapsed"),
            (dict(samples=[[float("nan"), 1]] * 3), "line 1.*invalid elapsed time in sample 1"),
            (dict(samples=[[1, -1]] * 3), "RSS"),
            (dict(samples=[[1, False]] * 3), "RSS"),
            (dict(samples=[[1, float("inf")]] * 3), "line 1.*invalid RSS in sample 1"),
            (dict(throughput_MiB_s=[*rates[:-1], -1]), "throughput"),
            (dict(throughput_MiB_s=[*rates[:-1], float("nan")]), "line 1.*invalid throughput_MiB_s in sample 3"),
            (dict(throughput_MiB_s=[*rates[:-1], True]), "throughput"),
            (dict(group_stats=dict(spill_bytes=0)), "merge_passes"),
            (dict(group_stats=dict(spill_bytes=-1, merge_passes=0)), "spill_bytes"),
            (dict(group_stats=dict(spill_bytes=0, merge_passes=False)), "merge_passes"),
            (dict(ms=float("inf")), "line 1.*invalid ms"),
            (dict(peak_MiB=-1), "peak_MiB"),
        ]:
            with self.subTest(change=change):
                self.reject("summaries", [dict(first, **change), *rest], reason, str(identity))

    def stage_check(self, tag="v1.2.3", previous="v1.2.2", *, prior_digest=None,
                    digest=None, source="abc", tree="tree"):
        digest = digest or self.digest
        prior_digest = prior_digest or self.prior["sha256"]
        stage = self.root / "out" / tag
        stage.mkdir(parents=True, exist_ok=True)
        archive = stage / release.ARCHIVE
        if not archive.exists():
            self.verify(fresh=True)
            archive.write_bytes(self.archive.read_bytes())
        receipt = dict(
            tag=tag, source=source, tree=tree, rattle="def", compiler_sha256=self.compiler,
            sha256=digest, verification_sha256=release.sha(archive), upgraded_from=previous,
            installed=release.expected_installed(tag, digest, previous, prior_digest),
        )
        return stage, archive, receipt

    def run_local_check(self, stage, tag, receipt, *, digest=None, previous=None,
                        replies=None, raw=None):
        digest = digest or self.digest
        path = stage / "release.json"
        payload = raw if raw is not None else json.dumps(receipt).encode("utf-8")
        path.write_bytes(payload)
        archive = stage / release.ARCHIVE
        before_archive = archive.read_bytes()
        replies = list(replies or ["", "merge", "merge", "tree"])
        prior = previous or ("v1.2.2", self.prior)
        with patch.object(release, "ROOT", self.root), patch("os.chdir"), \
                patch.object(sys, "argv", ["release.py", "check", tag]), \
                patch.object(release, "check_assets", return_value=digest), \
                patch.object(release, "previous_release", return_value=prior), \
                patch.object(release, "output", side_effect=replies), \
                patch("builtins.print"):
            try:
                release.main()
            finally:
                self.assertEqual(path.read_bytes(), payload)
                self.assertEqual(archive.read_bytes(), before_archive)

    def test_local_release_check_profiles_and_guards(self):
        # Accept an unchanged inventory and a merge commit with a different SHA
        # but the exact tested tree.
        stage, _, receipt = self.stage_check()
        self.run_local_check(stage, "v1.2.3", receipt)

        # Preserve existing tag, tree, archive and staged executable checks.
        with self.assertRaisesRegex(ValueError, "tag or tree mismatch"):
            self.run_local_check(stage, "v1.2.3", receipt, replies=["", "merge", "other", "tree"])
        with self.assertRaisesRegex(ValueError, "tag or tree mismatch"):
            self.run_local_check(stage, "v1.2.3", dict(receipt, tree="other"))
        with self.assertRaisesRegex(ValueError, "verification archive mismatch"):
            self.run_local_check(stage, "v1.2.3", dict(receipt, verification_sha256="0" * 64))
        for bad in (dict(receipt, sha256="0" * 64), dict(receipt, tag="v1.2.4")):
            with self.assertRaisesRegex(ValueError, "staged assets differ"):
                self.run_local_check(stage, "v1.2.3", bad)
        with patch.object(release, "ROOT", self.root), patch("os.chdir"), \
                patch.object(sys, "argv", ["release.py", "check", "v1.2.3"]), \
                patch.object(release, "check_assets", side_effect=ValueError("binary version mismatch")), \
                patch.object(release, "output", side_effect=["", "merge"]):
            with self.assertRaisesRegex(ValueError, "binary version mismatch"):
                release.main()

        # Accept a valid 43->44 additive upgrade and reject candidate counts on
        # upgrade-before or stale 43-option inventories on the candidate stages.
        old, new = "v0.18.0", "v0.19.0"
        prior = (old, release.metadata(old, self.prior["sha256"]))
        stage_add, _, additive = self.stage_check(tag=new, previous=old)
        self.assertEqual(additive["installed"][2]["inventory"], OPTIONS)
        self.assertEqual(additive["installed"][3]["inventory"], ROW_LIMIT_OPTIONS)
        self.run_local_check(stage_add, new, additive, previous=prior)

        wrong_prior = deepcopy(additive)
        wrong_prior["installed"][2]["inventory"] = ROW_LIMIT_OPTIONS
        with self.assertRaisesRegex(ValueError, "upgrade-before.*inventory"):
            self.run_local_check(stage_add, new, wrong_prior, previous=prior)

        for index, name in ((0, "direct"), (1, "fresh"), (3, "upgrade-after")):
            stale = deepcopy(additive)
            stale["installed"][index]["inventory"] = OPTIONS
            with self.subTest(stale=name), self.assertRaisesRegex(ValueError, f"{name}.*inventory"):
                self.run_local_check(stage_add, new, stale, previous=prior)

        # Accept supported legacy profiles (pre-agent, pre-discovery, transition).
        for old_tag, new_tag, old_preflight, new_preflight, old_inv, new_inv in [
            ("v0.15.0", "v0.16.0", False, False, None, None),
            ("v0.16.0", "v0.17.0", False, True, None, None),
            ("v0.17.0", "v0.18.0", True, True, None, OPTIONS),
        ]:
            with self.subTest(old_tag=old_tag, new_tag=new_tag):
                old_meta = release.metadata(old_tag, self.prior["sha256"])
                legacy_stage, _, legacy = self.stage_check(tag=new_tag, previous=old_tag)
                self.assertEqual("preflight" in legacy["installed"][2]["cases"], old_preflight)
                self.assertEqual("preflight" in legacy["installed"][3]["cases"], new_preflight)
                self.assertEqual(legacy["installed"][2]["inventory"], old_inv)
                self.assertEqual(legacy["installed"][3]["inventory"], new_inv)
                self.run_local_check(legacy_stage, new_tag, legacy, previous=(old_tag, old_meta))
                if old_inv is None:
                    bad_legacy = deepcopy(legacy)
                    bad_legacy["installed"][2]["inventory"] = OPTIONS
                    with self.assertRaisesRegex(ValueError, "upgrade-before.*inventory"):
                        self.run_local_check(legacy_stage, new_tag, bad_legacy, previous=(old_tag, old_meta))

    def test_local_release_check_rejects_invalid_installed_receipts(self):
        stage, _, valid = self.stage_check()
        stages = valid["installed"]

        # Reject missing, wrong or mistyped upgraded_from.
        missing_prev = valid.copy()
        del missing_prev["upgraded_from"]
        for bad in (missing_prev, dict(valid, upgraded_from="v1.2.1"),
                    dict(valid, upgraded_from=None), dict(valid, upgraded_from=123),
                    dict(valid, upgraded_from=True)):
            with self.subTest(upgraded_from=bad.get("upgraded_from")), \
                    self.assertRaisesRegex(ValueError, "upgraded_from"):
                self.run_local_check(stage, "v1.2.3", bad)

        # Reject missing or mistyped installed field.
        missing_installed = valid.copy()
        del missing_installed["installed"]
        for bad in (missing_installed, dict(valid, installed=None), dict(valid, installed={}),
                    dict(valid, installed="direct"), dict(valid, installed=4), dict(valid, installed=True)):
            with self.subTest(installed=type(bad.get("installed")).__name__), \
                    self.assertRaisesRegex(ValueError, "installed"):
                self.run_local_check(stage, "v1.2.3", bad)

        # Reject missing stages.
        for i, row in enumerate(stages):
            with self.subTest(missing_stage=row["stage"]), \
                    self.assertRaisesRegex(ValueError, f"missing stage {row['stage']}"):
                self.run_local_check(stage, "v1.2.3", dict(valid, installed=stages[:i] + stages[i + 1:]))

        # Reject extra stage, reordered stages and duplicate stages.
        extra = dict(stages[0], stage="extra")
        with self.assertRaisesRegex(ValueError, "installed"):
            self.run_local_check(stage, "v1.2.3", dict(valid, installed=[*stages, extra]))
        for reordered, expected_name in [
            ([stages[1], stages[0], stages[2], stages[3]], "direct"),
            ([stages[0], stages[1], stages[3], stages[2]], "upgrade-before"),
            (list(reversed(stages)), "direct"),
        ]:
            with self.subTest(reordered=[r["stage"] for r in reordered]), \
                    self.assertRaisesRegex(ValueError, f"order.*{expected_name}"):
                self.run_local_check(stage, "v1.2.3", dict(valid, installed=reordered))
        for duplicated in ([stages[0], stages[0], stages[2], stages[3]],
                           [stages[0]] * 4, [*stages, stages[0]]):
            with self.subTest(duplicated=len(duplicated)), \
                    self.assertRaisesRegex(ValueError, "duplicate.*direct"):
                self.run_local_check(stage, "v1.2.3", dict(valid, installed=duplicated))

        # Reject wrong previous/candidate identity, cases, inventories, extra fields and JSON types.
        cases = [
            (2, dict(tag="v1.2.3"), "upgrade-before.*tag"),
            (2, dict(sha256=self.digest), "upgrade-before.*sha256"),
            (3, dict(tag="v1.2.2"), "upgrade-after.*tag"),
            (3, dict(sha256=self.prior["sha256"]), "upgrade-after.*sha256"),
            (0, dict(cases=stages[0]["cases"][:-1]), "direct.*cases"),
            (1, dict(cases=list(reversed(stages[1]["cases"]))), "fresh.*cases"),
            (0, dict(cases="raw-nul"), "direct.*cases"),
            (0, dict(inventory=None), "direct.*inventory"),
            (1, dict(inventory=dict(SOURCE_OPTIONS, count=42)), "fresh.*inventory"),
            (2, dict(inventory=dict(ROW_LIMIT_OPTIONS, sha256="0" * 64)), "upgrade-before.*inventory"),
            (3, dict(inventory=dict(SOURCE_OPTIONS, count=True)), "upgrade-after.*inventory"),
            (3, dict(inventory=dict(SOURCE_OPTIONS, count=float(SOURCE_OPTIONS["count"]))), "upgrade-after.*inventory"),
            (3, dict(inventory=dict(SOURCE_OPTIONS, count=str(SOURCE_OPTIONS["count"]))), "upgrade-after.*inventory"),
            (3, dict(inventory=dict(SOURCE_OPTIONS, extra=1)), "upgrade-after.*inventory"),
            (0, dict(extra=1), "direct.*unexpected"),
        ]
        for index, change, pattern in cases:
            mutated = deepcopy(valid)
            mutated["installed"][index].update(change)
            with self.subTest(index=index, change=change), self.assertRaisesRegex(ValueError, pattern):
                self.run_local_check(stage, "v1.2.3", mutated)

        for field in ("tag", "sha256", "cases", "inventory"):
            mutated = deepcopy(valid)
            del mutated["installed"][0][field]
            with self.subTest(missing_field=field), \
                    self.assertRaisesRegex(ValueError, f"direct.*missing {field}"):
                self.run_local_check(stage, "v1.2.3", mutated)

        for bad_row in (None, "direct", [], dict(stages[0], stage=123), dict(stages[0], stage=True)):
            mutated = deepcopy(valid)
            mutated["installed"][0] = bad_row
            with self.subTest(bad_row=bad_row), self.assertRaisesRegex(ValueError, "installed.*direct"):
                self.run_local_check(stage, "v1.2.3", mutated)

        # Reject malformed JSON, duplicate keys, NaN, UTF-8 BOM and non-object JSON.
        valid_text = json.dumps(valid)
        nonfinite = deepcopy(valid)
        nonfinite["installed"][0]["inventory"]["count"] = math.nan
        for label, raw in [
            ("bom", valid_text.encode("utf-8-sig")),
            ("duplicate-key", ('{"tag": "v1.2.3", ' + valid_text[1:]).encode("utf-8")),
            ("duplicate-stage-field", valid_text.replace(
                '"stage": "direct"', '"stage": "direct", "stage": "direct"', 1).encode("utf-8")),
            ("nan", json.dumps(nonfinite).encode("utf-8")),
            ("array", b"[]"),
            ("null", b"null"),
        ]:
            with self.subTest(raw=label), self.assertRaisesRegex(ValueError, r"release\.json"):
                self.run_local_check(stage, "v1.2.3", valid, raw=raw)


class InputFoldChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "counter"
        self.output = io.StringIO()
        # Stand in for large input files and GNU time, not the gate or reporter.
        for mock in (patch.object(stream_scale, "write_counters", lambda path, rows: path.write_text(str(rows))),
                     patch("sys.stdout", self.output)):
            mock.start()
            self.addCleanup(mock.stop)

    def timer(self, peaks, *, polls=1, **changes):
        raw = iter(peaks)

        def run(cmd, *, stdin, timeout, preexec_fn, **kwargs):
            self.assertEqual(cmd[:5], ["/usr/bin/time", "-q", "-f", "%M", "-o"])
            self.assertEqual(cmd[7:], ["-c", "-n", "reduce inputs as $r (0; . + ($r.n // 0))"])
            self.assertEqual((timeout, preexec_fn), (120, stream_scale.limits))
            if kwargs["observe"]:
                for _ in range(polls):
                    kwargs["observe"](1234)
            peak = next(raw)
            if peak is not None:
                cmd[5].write_bytes(peak)
            result = dict(returncode=0, stdout=stdin.read() + b"\n", stderr=b"")
            return SimpleNamespace(**dict(result, **changes))
        return run

    def test_nested_growth_is_checked_per_filter(self):
        def check(peaks):
            with patch("sys.argv", ["nested_input.py", "rjaq"]), patch("sys.stderr", io.StringIO()), \
                    patch.object(stream_scale, "INPUT_ROWS", (1, 2)), \
                    patch.object(stream_scale, "measure", side_effect=[(p, None) for p in peaks]) as measure:
                nested_input.main()
                self.assertEqual(measure.call_count, 6)

        small = [3000, 4950, 4100]
        large = [peak + 2048 for peak in small]
        check(small + large)
        for index, name in enumerate(("nested", "flat", "conditional")):
            peaks = large.copy()
            peaks[index] += 1
            with self.subTest(name=name):
                with self.assertRaises(SystemExit) as failure:
                    check(small + peaks)
                self.assertIn(f"rows2.{name},", str(failure.exception))
                self.assertIn(f"from {small[index]} to {peaks[index]} KiB", str(failure.exception))
                self.assertIn("growth +2049 KiB, limit 2048 KiB", str(failure.exception))

    def test_nested_observations_stay_with_the_failing_filter(self):
        for last in (4764, 4708, None):
            with self.subTest(last=last):
                calls = []
                err = io.StringIO()

                def measure(program, source, flags, query, expected, *, observe):
                    calls.append((query, int(expected)))
                    observe(len(calls))
                    if len(calls) == 5 and last is None:
                        raise KeyboardInterrupt
                    return [2712, 2660, 2912, 2712, last, 2912][len(calls) - 1], None

                def sample(pid, program):
                    if pid == 5:
                        return None
                    return dict(Rss=5000 + pid, Anonymous=604, AnonHugePages=0)

                with patch("sys.argv", ["nested_input.py", "/private/rjaq"]), \
                        patch("sys.stderr", err), patch.object(stream_scale, "INPUT_ROWS", (1, 2)), \
                        patch.object(stream_scale, "page_sample", sample), \
                        patch.object(stream_scale, "measure", measure):
                    if last == 4708:
                        nested_input.main()
                        self.assertEqual((len(calls), err.getvalue()), (6, ""))
                        continue
                    if last is None:
                        with self.assertRaises(KeyboardInterrupt):
                            nested_input.main()
                    else:
                        with self.assertRaisesRegex(SystemExit, r"rows2\.flat, .*growth \+2104 KiB"):
                            nested_input.main()
                self.assertEqual(len(calls), 5)
                self.assertEqual(calls[1][0], calls[4][0])
                self.assertEqual([n for _, n in calls], [1, 1, 1, 2, 2])
                value = "unavailable" if last is None else "4764 KiB"
                self.assertEqual(err.getvalue().splitlines(), [
                    "1 rows: observations=1, Rss=5002 KiB, Anonymous=604 KiB, AnonHugePages=0 KiB, GNU time=2660 KiB",
                    f"2 rows: observations=0, smaps_rollup unavailable, GNU time={value}",
                ])

    def test_exact_limits_and_signed_growth(self):
        for small, large, reason in [(2048, 4096, ""), (2048, 4097, "grew by more"),
                                     (8191, 2048, ""), (8192, 6144, "reached 8 MiB"),
                                     (6144, 8192, "reached 8 MiB")]:
            with self.subTest(small=small, large=large):
                run = self.timer([f"{small}\n".encode(), f"{large}\n".encode()])
                with patch.object(stream_scale, "timed_run", run):
                    peaks, delta, error = stream_scale.input_pair("rjaq", self.source)
                self.assertEqual((peaks, delta), ({8192: small, 65536: large}, large - small))
                if reason:
                    self.assertIn(reason, error)
                    self.assertIn(f"growth {large - small:+d} KiB", error)
                else:
                    self.assertEqual(error, "")

    def test_required_path_keeps_report_and_rejects_one_extra_kib(self):
        peak = dict(Rss=9000, Anonymous=3200, AnonHugePages=2048)
        later = dict(Rss=8000, Anonymous=4100, AnonHugePages=0)
        timer = self.timer([b"2048\n", b"4097\n"], polls=3)
        samples = [None, peak, later, None, None, None]
        with patch("sys.argv", ["stream_scale.py", "rjaq"]), \
                patch.object(stream_scale, "timed_run", side_effect=timer) as run, \
                patch.object(stream_scale, "page_sample", side_effect=samples) as observe, \
                self.assertRaises(stream_scale.MeasurementError) as failure:
            stream_scale.main()
        self.assertEqual(run.call_count, 2)
        self.assertEqual(observe.call_count, 6)
        self.assertEqual(str(failure.exception).splitlines()[1:], [
            "8192 rows: observations=2, Rss=9000 KiB, Anonymous=3200 KiB, AnonHugePages=2048 KiB",
            "65536 rows: observations=0, smaps_rollup unavailable",
        ])
        for detail in ("input sum grew by more than 2 MiB RSS", "reduce inputs", "8192 rows: 2048 KiB",
                       "65536 rows: 4097 KiB", "growth +2049 KiB", "limit 2048 KiB"):
            self.assertIn(detail, str(failure.exception))
        # Both 4096 and 4097 round to 4.00 MiB. The raw check must decide.
        lines, _, _ = scale_text_fixtures()
        lines[:2] = self.output.getvalue().splitlines(keepends=True)
        self.assertIn("4.00 MiB peak RSS", lines[1])
        self.assertEqual(release.check_stream("".join(lines).encode()), 16)

    def test_observations_never_decide_the_pair(self):
        snapshot = dict(Rss=9000, Anonymous=2600, AnonHugePages=2048)
        for peaks, changes in [
            ([b"2048", b"4096"], {}), ([b"2048", b"4097"], {}),
            ([b"8192", b"6144"], {}), ([b"8191", b"2048"], {}),
            ([b"2048", b"bad"], {}), ([b"2048", b"4096"], dict(stdout=b"wrong")),
            ([b"2048", b"4096"], dict(returncode=5)),
        ]:
            with self.subTest(peaks=peaks, changes=changes):
                results = []
                for pages in (None, stream_scale.InputPages("rjaq")):
                    with patch.object(stream_scale, "page_sample", side_effect=[None, snapshot]), \
                            patch.object(stream_scale, "timed_run", side_effect=self.timer(peaks, **changes)) as run, \
                            patch("sys.stdout", io.StringIO()) as output:
                        pair = stream_scale.input_pair("rjaq", self.source, observe=pages, verbose=True)
                        self.assertEqual(run.call_count, 2)
                        results.append((pair, output.getvalue()))
                self.assertEqual(results[0], results[1])

    def test_bare_program_uses_path_for_observation_only(self):
        executable = self.source.with_name("fold-probe")
        executable.touch(mode=0o700)
        with patch.dict(os.environ, PATH=str(executable.parent)):
            pages = stream_scale.InputPages(executable.name)
            self.assertEqual(stream_scale.InputPages("./fold-probe").program, "./fold-probe")
            self.assertEqual(stream_scale.InputPages(executable).program, executable)
            self.assertIsNone(stream_scale.InputPages("absent").program)
        with patch.object(stream_scale, "page_sample", return_value=None) as observe, \
                patch.object(stream_scale, "timed_run", side_effect=self.timer([b"2100", b"2200"])) as run:
            stream_scale.input_pair(executable.name, self.source, observe=pages)
        self.assertEqual([call.args[1] for call in observe.call_args_list], [str(executable)] * 2)
        self.assertEqual([call.args[0][6] for call in run.call_args_list], [executable.name] * 2)

    def test_pages_require_a_live_matching_child_and_complete_rollup(self):
        sample = "Rss: 5000 kB\nAnonymous: 2500 kB\nAnonHugePages: 2048 kB\n"
        for reads, matches in [
            ([""], []), (["1 2"], []), (["1"], [False]),
            (["1", FileNotFoundError()], [True]), (["1", PermissionError()], [True]),
            (["1", sample, "2"], [True]), (["1", sample, "1"], [True, False]),
            (["1", "Rss: 1 kB\n", "1"], [True, True]),
            (["1", sample + sample, "1"], [True, True]),
            (["1", sample.replace("kB", "B"), "1"], [True, True]),
        ]:
            with self.subTest(reads=reads), patch.object(Path, "read_text", side_effect=reads), \
                    patch.object(Path, "samefile", side_effect=matches):
                self.assertIsNone(stream_scale.page_sample(1234, "rjaq"))
        with patch.object(Path, "read_text", side_effect=["1", sample, "1"]), \
                patch.object(Path, "samefile", return_value=True):
            self.assertEqual(stream_scale.page_sample(1234, "rjaq"),
                             dict(Rss=5000, Anonymous=2500, AnonHugePages=2048))

    def test_missing_or_bad_peak_and_incorrect_program(self):
        for bad in (None, b"", b"0\n", b"-1", b"2.5", b"2100\n2200\n", b"1_024", b"\xff"):
            with self.subTest(bad=bad):
                run = self.timer([b"2176\n", bad])
                with patch.object(stream_scale, "timed_run", run):
                    _, delta, error = stream_scale.input_pair("rjaq", self.source)
                self.assertIsNone(delta)
                self.assertIn("65536 rows: invalid peak RSS", error)
        for change in [dict(stdout=b"private"), dict(stderr=b"private"), dict(returncode=2)]:
            run = self.timer([b"2176\n", b"2176\n"], **change)
            with patch.object(stream_scale, "timed_run", run):
                _, _, error = stream_scale.input_pair("/private/rjaq", self.source)
            self.assertIn("incorrect program result", error)
            self.assertNotIn("private", error)

    def test_scale_cli_reports_measurement_failure_without_paths(self):
        result = subprocess.run(
            [sys.executable, ROOT / "tests/stream_scale.py", "/usr/bin/false", "--mib", "1"],
            env={**os.environ, "TMPDIR": str(self.source.parent)},
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 1)
        for detail in ("status 1", "reduce inputs", "limit 2048 KiB", "each peak < 8192 KiB"):
            self.assertIn(detail, result.stderr)
        for rows in (8192, 65536):
            self.assertRegex(result.stderr, rf"{rows} rows: \d+ KiB")
            self.assertRegex(result.stderr, rf"{rows} rows: observations=\d+,")
        self.assertRegex(result.stderr, r"growth [+-]\d+ KiB")
        for private in ("Traceback", str(ROOT), str(self.source.parent), "rjaq-scale-"):
            self.assertNotIn(private, result.stderr)

    def test_real_timer_keeps_peak_on_failure(self):
        self.source.touch()
        peak, error = stream_scale.measure(sys.executable, self.source, [], "raise SystemExit(5)", b"")
        self.assertIn("status 5", error)
        self.assertGreater(peak, 0)
        self.assertEqual(self.source.with_suffix(".peak").read_bytes(), f"{peak}\n".encode())

    def test_timeout_stops_child_with_and_without_page_sampling(self):
        self.source.touch()
        markers = []
        for pages in (False, True):
            marker = self.source.with_name(f"late-{pages}")
            markers.append(marker)
            code = f"import time; time.sleep(0.6); open({str(marker)!r}, 'w').close()"
            observe = (lambda pid: stream_scale.page_sample(pid, sys.executable)) if pages else None
            with patch.object(stream_scale, "TIMEOUT", 0.25):
                result = stream_scale.measure(sys.executable, self.source, [], code, b"", observe=observe)
            self.assertEqual(result, (None, "timed out"))
        time.sleep(0.7)
        self.assertFalse(any(marker.exists() for marker in markers))

    def test_interruption_reports_only_completed_timers_and_never_restarts(self):
        sample = dict(Rss=5001, Anonymous=2480, AnonHugePages=2048)
        for failure, stop in ((KeyboardInterrupt, 1), (KeyboardInterrupt, 2), (RuntimeError, 2)):
            with self.subTest(failure=failure, stop=stop):
                pages = stream_scale.InputPages("rjaq")
                timer = self.timer([b"2637", b"3012"])
                launches = []

                def interrupt(cmd, **kwargs):
                    launches.append(cmd)
                    result = timer(cmd, **kwargs)
                    if len(launches) == stop:
                        raise failure()
                    return result

                with patch.object(stream_scale, "page_sample", return_value=sample), \
                        patch.object(stream_scale, "timed_run", side_effect=interrupt), \
                        patch("sys.stderr", io.StringIO()) as err, self.assertRaises(failure):
                    stream_scale.input_pair("rjaq", self.source, observe=pages)
                self.assertEqual(len(launches), stop)
                lines = err.getvalue().splitlines()
                self.assertEqual(len(lines), 2)
                self.assertIn("8192 rows: observations=1", lines[0])
                self.assertIn("GNU time=" + ("2637 KiB" if stop == 2 else "unavailable"), lines[0])
                self.assertIn(f"65536 rows: observations={stop - 1}", lines[1])
                self.assertIn("GNU time=unavailable", lines[1])

    def test_closed_stderr_does_not_replace_interrupt(self):
        pages = stream_scale.InputPages("rjaq")
        with patch.object(stream_scale, "timed_run", side_effect=KeyboardInterrupt) as run, \
                patch("sys.stderr", io.StringIO()) as err, self.assertRaises(KeyboardInterrupt):
            err.close()
            stream_scale.input_pair("rjaq", self.source, observe=pages)
        self.assertEqual(run.call_count, 1)

    def test_interrupted_observer_stops_the_timed_child(self):
        self.source.touch()
        late = self.source.with_name("late")
        for error in (RuntimeError, KeyboardInterrupt):
            started = self.source.with_name(error.__name__)
            code = (f"import time; open({str(started)!r}, 'w').close(); "
                    f"time.sleep(0.6); open({str(late)!r}, 'w').close()")

            def interrupt(pid):
                if started.exists():
                    raise error()

            with self.subTest(error=error), patch.object(stream_scale, "TIMEOUT", 5), self.assertRaises(error):
                stream_scale.measure(sys.executable, self.source, [], code, b"", observe=interrupt)
        time.sleep(0.7)
        self.assertFalse(late.exists())

    def test_timeout_after_timer_exits_with_pipes_still_open(self):
        self.source.touch()
        late = self.source.with_name("late")
        code = ("import os, time; os.fork() and os._exit(0); "
                f"time.sleep(0.6); open({str(late)!r}, 'w').close()")
        launch = subprocess.Popen
        timers = []

        def start(*args, **kwargs):
            timers.append(launch(*args, **kwargs))
            return timers[-1]

        def reap(pid):
            # Give the interpreter time to start even on a busy runner. Only
            # exercise the expired deadline after GNU time has exited.
            timers[0].wait(timeout=5)

        with patch.object(subprocess, "Popen", start), patch.object(stream_scale, "TIMEOUT", 0):
            result = stream_scale.measure(sys.executable, self.source, [], code, b"", observe=reap)
        self.assertEqual((len(timers), timers[0].returncode, result), (1, 0, (None, "timed out")))
        time.sleep(0.7)
        self.assertFalse(late.exists())

    def test_file_errors_do_not_disclose_paths(self):
        for obj, action, expected in [(stream_scale, "write_counters", "could not write counter input"),
                                      (Path, "unlink", "could not run measurement")]:
            with patch.object(obj, action, side_effect=OSError("/private/payload")):
                _, growth, error = stream_scale.input_pair("rjaq", self.source)
            self.assertIsNone(growth)
            self.assertIn(expected, error)
            self.assertNotIn("private", error)
            self.assertNotIn(str(self.source.parent), error)

    def test_replay_preserves_failure_and_launch_order(self):
        program = Path(__file__).resolve()
        peaks = [b"2100", b"4200", b"2300", b"2400"]
        with patch("sys.argv", ["replay_input_rss.py", str(program), "--pairs", "2"]), \
                patch.object(stream_scale, "timed_run", side_effect=self.timer(peaks)) as run, \
                self.assertRaises(SystemExit) as failure:
            replay_input_rss.main()
        self.assertEqual((failure.exception.code, run.call_count), (1, 4))
        first, second = map(json.loads, self.output.getvalue().splitlines())
        self.assertNotIn(str(program), self.output.getvalue())
        self.assertEqual(first["sha256"], release.sha(program))
        self.assertIn("growth +2100 KiB", first["error"])
        self.assertIsNone(second["error"])
        self.assertEqual(second["growth_kib"], -100)
        self.assertEqual(second["samples"], [dict(rows=65536, peak_kib=2300), dict(rows=8192, peak_kib=2400)])

    def test_page_snapshot_is_optional_and_separate_from_the_peak(self):
        run = self.timer([b"2600", b"2604"])
        snapshot = dict(Rss=9000, Anonymous=2600, AnonHugePages=2048)
        with patch("sys.argv", ["replay_input_rss.py", __file__, "--pairs", "1", "--pages"]), \
                patch.object(stream_scale, "timed_run", run), \
                patch.object(stream_scale, "page_sample", side_effect=[None, snapshot]):
            replay_input_rss.main()
        row = json.loads(self.output.getvalue())
        self.assertEqual(row["growth_kib"], 4)
        self.assertEqual([s["smaps_kib"] for s in row["samples"]], [None, snapshot])
        self.assertIsNone(row["error"])


def peak_fixtures():
    import hashlib
    slots = {
        '8192 rows': 8192 * 1042,
        '65536 rows': 65536 * 1042,
        '1024 MiB string': (1 << 30) + len(b'{"prompt":"","usage":{"total_tokens":314}}\n'),
        '1024 MiB sibling': (1 << 30) + len(b'{"ok":true,"usage":{"blob":"","total":314}}\n'),
        '1024 MiB sequence': (1 << 30) + len(b'\x1e{"prompt":""}\n\x1e314\n'),
        '16384 rows': (4096 + len(b'{"id":1,"payload":""},')) * 16384 + 2,
    }
    slots['1024 MiB recovery'] = slots['1024 MiB sequence']
    stream = [[name, [*flags, query], slots[name], hashlib.sha256(expected).hexdigest(), 2560]
              for name, cases in stream_scale.scenarios().items() for flags, query, expected in cases]
    nested = []
    for rows in (8192, 65536):
        for label, term in (('nested', '$r.usage.total_tokens // 0'), ('flat', '$r.total_tokens // 0'),
                            ('conditional', 'if $r.usage.total_tokens then $r.usage.total_tokens else 0 end')):
            nested.append([f'rows{rows}.{label}', ['-n', f'reduce inputs as $r (0; . + ({term}))'],
                           rows * 1080, hashlib.sha256(f'{rows}\n'.encode()).hexdigest(), 2560])
    return stream, nested


def log_fixture(sha):
    rows = []
    for c in log_cases():
        n = 3 if c.name.startswith(("csv-", "tsv-")) and not c.name.endswith(("-value", "-full")) else 1
        samples = [dict(turn=i, **log_sample(Path("new"), None, c, c.name == "many-deny")) for i in range(n)]
        rows.append(long_logs.record(dict(sha256=sha, spec=asdict(c)), samples))
    return dict(schema="long-logs-1", sha256=sha, case=None, rows=rows)


@lru_cache(maxsize=1)
def log_cases():
    return long_logs.inventory(None)


class LongLogChecks(unittest.TestCase):
    def test_inventory_and_raw_boundaries(self):
        sha = "a" * 64
        valid = log_fixture(sha)
        self.assertEqual(len(valid["rows"]), 61)
        self.assertEqual(sum(len(r["samples"]) for r in valid["rows"]), 109)
        with patch.object(long_logs, "inventory", return_value=log_cases()):
            def mutate(name, change, ok=False):
                report = deepcopy(valid)
                rows = report["rows"]
                index = next(i for i, r in enumerate(rows) if r["spec"]["name"] == name)
                change(rows, index)
                item = rows[index]
                rows[index] = long_logs.record(dict(sha256=sha, spec=item["spec"]), item["samples"])
                if ok:
                    long_logs.validate(report, sha)
                else:
                    with self.assertRaisesRegex(ValueError, "--case " + name):
                        long_logs.validate(report, sha)

            long_logs.validate(valid, sha)
            for kind in ("missing", "json-8388608-event", "tsv-65536-skip-before", "many-allow"):
                mutate(kind, lambda rows, i: rows.pop(i))
                mutate(kind, lambda rows, i: rows.__setitem__(i, rows[i + 1]))
                mutate(kind, lambda rows, i: rows[i]["spec"]["args"].pop())
                mutate(kind, lambda rows, i: rows[i]["samples"].pop())
                mutate(kind, lambda rows, i: rows[i]["samples"][0]["output"].update(rows=0))
                for field, value in (("exit", False), ("peak_kib", 8192), ("peak_kib", 1.0),
                                     ("wall_ns", 0), ("blocks_in", True), ("turn", 1)):
                    mutate(kind, lambda rows, i: rows[i]["samples"][0].update({field: value}))

            def inflate(rows, i):
                for reading in rows[i]["samples"][:2]:
                    reading["peak_kib"] += delta

            for delta in (1024, 1025):
                mutate("csv-2097152-skip-after", inflate, delta == 1024)
            mutate("json-67108864-full", lambda rows, i: rows[i]["samples"][0].update(peak_kib=100000), True)
            mutate("two-allow", lambda rows, i: rows[i]["samples"][0]["diagnostic"].update(
                spill_bytes=1000, merge_passes=1, peak_merge_bytes=128))
            mutate("many-allow", lambda rows, i: rows[i]["samples"][0]["diagnostic"].update(spill_bytes=865203))
            mutate("many-deny", lambda rows, i: rows[i]["samples"][0]["diagnostic"].update(code="unexpected"))
            for changed in (dict(valid, sha256="b" * 64), dict(valid, case="missing"),
                            dict(valid, rows=valid["rows"] + valid["rows"][:1])):
                with self.assertRaises(ValueError):
                    long_logs.validate(changed, sha)

    def test_focused_replay_and_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            program, output = Path(tmp) / "cli", Path(tmp) / "report"
            program.write_text("fixture")
            args = ["run", str(program), "--output", str(output), "--sha256", release.sha(program)]
            key = "tsv-2097152-skip-before-length"
            self.assertEqual([c.name for c in long_logs.inventory(key)], ["tsv-65536-skip-before-length", key])
            name = "missing"

            with patch.object(long_logs.paired, "measure") as measure, patch("sys.stderr", io.StringIO()):
                with self.assertRaises(SystemExit):
                    long_logs.main(args[:-1] + ["a" * 64, "--case", name])
                measure.assert_not_called()

                def replacement(*argv):
                    result = log_sample(*argv)
                    replacement = program.with_suffix(".new")
                    replacement.write_bytes(program.read_bytes())
                    replacement.replace(program)
                    return result

                measure.side_effect = replacement
                with self.assertRaises(SystemExit):
                    long_logs.main(args + ["--case", name])
                self.assertIn("CLI changed during sampling", sys.stderr.getvalue())
                measure.side_effect = KeyboardInterrupt
                with self.assertRaises(SystemExit):
                    long_logs.main(args + ["--case", name])
                self.assertFalse(output.exists())
                self.assertIn("missing: interrupted", sys.stderr.getvalue())

            with patch.object(long_logs.paired, "measure", side_effect=log_sample), patch("sys.stdout", io.StringIO()):
                long_logs.main(args + ["--case", name])
                long_logs.main(["read", str(output), *args[-2:], "--case", name])
                report = json.loads(output.read_bytes())
                self.assertEqual([r["spec"]["name"] for r in report["rows"]], [name])
                self.assertNotIn(tmp, output.read_text())
                with self.assertRaises(ValueError):
                    long_logs.validate(report, release.sha(program))
                with self.assertRaises(ValueError):
                    long_logs.validate(dict(report, sha256="c" * 64), "c" * 64, name)

    def test_cancel_long_log_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            program, started, report = root / "cli", root / "started", root / "report"
            program.write_text('#!/bin/sh\necho "$$" > "$(dirname "$0")/started"\nexec sleep 30\n')
            program.chmod(0o700)
            args = [sys.executable, ROOT / "scripts/long_logs.py", "run", program, "--sha256",
                    release.sha(program), "--case", "missing", "--output", report]
            with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                  env=dict(os.environ, TMPDIR=tmp)) as proc:
                try:
                    deadline = time.monotonic() + 10
                    while proc.poll() is None and time.monotonic() < deadline:
                        if started.exists() and started.read_text().strip():
                            break
                        time.sleep(.02)
                    self.assertTrue(started.exists())
                    # The CLI runs below GNU time. Bind to this process before
                    # cancellation, while it is still running and owns its PID.
                    cli_fd = os.pidfd_open(int(started.read_text()))
                    self.addCleanup(os.close, cli_fd)
                    self.assertFalse(select.select([cli_fd], [], [], 0)[0], "CLI exited before cancellation")
                    proc.terminate()
                    out, error = proc.communicate(timeout=5)
                    self.assertNotEqual(proc.returncode, 0)
                    self.assertFalse(out)
                    self.assertIn("--case missing", error)
                finally:
                    if proc.poll() is None:
                        proc.kill()
            # The wrapper can exit first. Require the CLI itself to exit well
            # before its 30-second sleep ends, whether or not it has been reaped.
            self.assertTrue(select.select([cli_fd], [], [], 5)[0], "long-log CLI survived cancellation")
            self.assertEqual(set(root.iterdir()), {program, started})

    def test_unrounded_receipts(self):
        sha = "a" * 64
        for suite, rows in zip(("stream", "nested"), peak_fixtures()):
            receipt = dict(rows=rows, sha256=sha)
            ci_scale.check_peaks(receipt, suite, sha)
            for indices in ([(0, 1)] if suite == "stream" else [(0, 3), (1, 4), (2, 5)]):
                low, high = indices
                for small, large, ok in ((2048, 4096, True), (2048, 4097, False), (2660, 4764, False),
                                         (6143, 8191, True), (6144, 8192, False), (2048, True, False)):
                    changed = deepcopy(receipt)
                    changed["rows"][low][-1], changed["rows"][high][-1] = small, large
                    if ok:
                        ci_scale.check_peaks(changed, suite, sha)
                    else:
                        with self.assertRaises(ValueError):
                            ci_scale.check_peaks(changed, suite, sha)
            for bad in ([], rows[:-1], [rows[0]] * len(rows), rows[::-1]):
                with self.assertRaises(ValueError):
                    ci_scale.check_peaks(dict(receipt, rows=bad), suite, sha)

    def test_raw_file_is_optional(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(stream_scale, "ARRAY_ROWS", 3), \
                patch.object(stream_scale, "write_counters", lambda path, n: path.touch()), \
                patch.object(stream_scale, "measure", return_value=(2560, None)):
            program = Path(tmp) / "cli"
            program.write_text("test stub")
            for suite, flags, size in ((stream_scale, ["--mib", "1"], 16), (nested_input, [], 6)):
                raw = Path(tmp) / suite.__name__
                args = [suite.__name__, str(program), *flags]
                if suite is nested_input:
                    switch = patch.object(stream_scale, "INPUT_ROWS", (1, 2))
                    switch.start()
                    self.addCleanup(switch.stop)
                with patch("sys.argv", args), patch("sys.stdout", io.StringIO()) as legacy:
                    suite.main()
                self.assertFalse(raw.exists())
                with patch("sys.argv", [*args, "--raw-peaks", str(raw)]), patch("sys.stdout", io.StringIO()) as now:
                    suite.main()
                self.assertEqual(legacy.getvalue(), now.getvalue())
                receipts = json.loads(raw.read_bytes())
                self.assertEqual(receipts["sha256"], release.sha(program))
                self.assertEqual([r[-1] for r in receipts["rows"]], [2560] * size)


class ScaleJobChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="scale job ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("scripts", "tests", "bazel-bin", "scratch"):
            (self.root / name).mkdir()
        for name in ("ci.sh", "ci_scale.py", "run-scale.sh"):
            path = Path("scripts") / name
            (self.root / path).write_bytes((ROOT / path).read_bytes())
        for name in ("scripts/setup.sh", "scripts/test.sh", "bazel"):
            self.tool(name, "exit 0")
        self.tool("bazel-bin/rjaq", "echo rjaq 1.2.3")
        for name in ("rjaq", "rjaq_test_harness"):
            path = self.root / "bazel-bin" / name
            if not path.exists():
                path.touch()
            path.with_suffix(".verdict").write_bytes(path.read_bytes())
        for name in ("differential", "planner", "upgrade"):
            (self.root / f"tests/{name}.py").write_text(f"print('{name}')\n")
        (self.root / "scripts/semantic_coverage.py").write_text("print('semantic')\n")
        self.tool("control", "echo control >> calls\necho rjaq 0.10.0")
        # Only replace the pinned digest in this isolated copy. Use real sha256sum.
        script = self.root / "scripts/run-scale.sh"
        pin = "1028b81393102d1bf1f898051d6f87b562ed7cc03b77ec49756700eb61f3ad64"
        self.assertEqual(script.read_text().count(pin), 1)
        script.write_text(script.read_text().replace(pin, release.sha(self.root / "control")))
        for name in ("tests/stream_scale.py", "tests/nested_input.py", "tests/group_response.py", "scripts/long_logs.py",
                     "tests/group_scale.py", "scripts/bench-ai.py"):
            (self.root / name).write_text(r"""
import os, sys
from pathlib import Path
stage = Path(sys.argv[0]).stem
if stage == "bench-ai":
    stage = next(name for flag, name in [("--budget-suite", "budgets"), ("--summary-scale", "summaries"),
                                         ("--trace-scale", "traces")] if flag in sys.argv)
    assert sys.argv[-2:] == ["--repeat", "5" if stage == "budgets" else "3"]
    assert sys.argv[1:5] == ["--rjaq", "bazel-bin/rjaq", "--before", str(Path("control").resolve())]
elif stage == "long_logs":
    import hashlib
    program = Path("bazel-bin/rjaq")
    assert sys.argv[1:6] == ["run", str(program), "--sha256", hashlib.sha256(program.read_bytes()).hexdigest(), "--output"]
    assert len(sys.argv) == 7
else:
    assert sys.argv[1] == "bazel-bin/rjaq"
with open("calls", "a") as out:
    print(stage, file=out)
fail = os.environ["FAIL"]
if stage in ("stream_scale", "nested_input"):
    if fail == "bench":
        assert len(sys.argv) == 2
    else:
        assert sys.argv[2] == "--raw-peaks" and len(sys.argv) == 4
        Path(sys.argv[3]).write_bytes(Path(stage + ".raw").read_bytes())
if stage == "long_logs":
    verdict = program.with_suffix(".verdict")
    if fail == "interrupted":
        sys.exit(130)
    if fail in ("swap-both", "swap-verdict", "restore"):
        verdict.write_text("changed")
        if fail == "swap-both":
            program.write_bytes(verdict.read_bytes())
        if fail == "restore":
            verdict.write_bytes(program.read_bytes())
    Path(sys.argv[6]).write_bytes(Path("long-logs").read_bytes())
elif stage == "stream_scale":
    print(Path("stream").read_text(), end="")
elif stage == "nested_input":
    if os.environ["FAIL"] == "nested":
        sys.exit(18)
    if fail != "silent":
        print(Path("nested").read_text(), end="")
elif stage == "group_response":
    if os.environ["FAIL"] == "driver":
        sys.exit(19)
    print(Path("response").read_text(), end="")
else:
    if stage == "traces" and os.environ["FAIL"] == "missing":
        (Path(os.environ["TMPDIR"]) / "budgets.jsonl").unlink()
    print(Path("groups" if stage == "group_scale" else stage).read_text(), end="")
""")

    def tool(self, name, code):
        path = self.root / name
        path.write_text("#!/bin/sh\n" + code + "\n")
        path.chmod(0o755)

    def run_core(self, enabled=True, fail=""):
        streams, prefix, stats = scale_text_fixtures()
        digest = release.sha(self.root / "bazel-bin/rjaq")
        raw, nested = peak_fixtures()
        (self.root / "nested").write_text("".join(
            f"{label}, 2.50 MiB peak RSS, {' '.join(args)}\n" for label, args, *_ in nested))
        if fail == "same-count":
            nested[4] = nested[3]
        elif fail == "inflated":
            nested[1][-1], nested[4][-1] = 2048, 4097
        for name, data in (("stream_scale", raw), ("nested_input", nested)):
            text = json.dumps(dict(sha256=digest, rows=data))
            (self.root / (name + ".raw")).write_text(" " if fail == "blank" and name == "nested_input" else text)
        report = log_fixture(digest)
        if fail == "wrong-scope":
            report["case"] = "missing"
        elif fail == "empty-report":
            report["rows"] = []
        elif fail == "inflated-group":
            report["rows"][-2]["samples"][0]["diagnostic"]["spill_bytes"] += 900000
        (self.root / "long-logs").write_text(json.dumps(report))
        if fail == "small":
            streams = [line.replace("1024 MiB", "1 MiB") for line in streams]
        if fail == "query":
            streams[0] = streams[0].replace("$r.n", "$r.wrong")
        separators = {"fs": "\x1c", "vt": "\v", "unicode": "\u2028", "crlf": "\r\n"}
        (self.root / "stream").write_text("".join(streams).replace("\n", separators.get(fail, "\n")))
        (self.root / "response").write_text(prefix + ("{" if fail == "truncated" else repr(stats)) + "\n")
        rows = performance_rows()
        if fail == "sample":
            rows["traces"][0]["samples"].pop()
        for name, data in rows.items():
            (self.root / name).write_bytes(jsonl(data))
        scratch = self.root / "scratch"
        env = dict(os.environ, HOME=str(self.root), PATH=f"{self.root}:{os.environ['PATH']}",
                   # Import the validators from the checkout. Run only the drivers as stubs.
                   TMPDIR=str(scratch), PYTHONSAFEPATH="1", PYTHONPATH=str(ROOT / "scripts"), FAIL=fail,
                   RJAQ_BASELINE=str(self.root / "control"))
        for key in ("RJAQ_CI_SCALE", "RJAQ_CI_FORWARD", "RJAQ_CI_UPSTREAM", "GITHUB_STEP_SUMMARY"):
            env.pop(key, None)
        if enabled:
            env["RJAQ_CI_SCALE"] = "1"
        calls = self.root / "calls"
        calls.write_text("")
        p = subprocess.run(["bash", "scripts/ci.sh", "core"], cwd=self.root, env=env,
                           capture_output=True, text=True, timeout=15)
        self.assertEqual(list(scratch.iterdir()), [])
        self.assertFalse(list(self.root.rglob("verified.sha256")))
        self.assertFalse(list(self.root.rglob("verification.zip")))
        return p, calls.read_text().splitlines()

    def test_scale_dispatch(self):
        p, calls = self.run_core(enabled=False)
        self.assertEqual((p.returncode, calls), (0, []), p.stderr)
        p, calls = self.run_core()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(calls, ["control", "stream_scale", "nested_input", "group_response", "group_scale",
                                 "budgets", "summaries", "traces", "long_logs"])
        self.assertIn("Verified 61 long-log cases and 109 samples", p.stdout)
        lines = p.stdout.splitlines()
        report, = [json.loads(s.removeprefix("Long-log header ")) for s in lines if s.startswith("Long-log header ")]
        report["rows"] = [json.loads(s.removeprefix("Long-log row ")) for s in lines if s.startswith("Long-log row ")]
        self.assertEqual(len(report["rows"]), 61)
        self.assertNotIn(str(self.root), json.dumps(report))
        long_logs.validate(report, release.sha(self.root / "bazel-bin/rjaq"))
        self.assertIn("Verified 16 stream scenarios, one response, 60 records and 208 samples", p.stdout)

    def test_scale_identity_and_fresh_results(self):
        for failure, reason in (("blank", "nested_input.py"), ("same-count", "nested peak report inventory"),
                                ("silent", "nested.txt differs"), ("inflated", "from 2048 to 4097"),
                                ("empty-report", "--case missing"),
                                ("wrong-scope", "scope"), ("inflated-group", "many-allow")):
            with self.subTest(failure=failure):
                p, _ = self.run_core(fail=failure)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(reason, p.stderr)
                self.assertNotIn("Verified ", p.stdout)
        p, _ = self.run_core(fail="interrupted")
        self.assertEqual(p.returncode, 130)
        self.assertNotIn("differential", p.stdout)
        program = self.root / "bazel-bin/rjaq"
        verdict = program.with_suffix(".verdict")
        original = program.read_bytes()
        for failure in ("swap-verdict", "swap-both", "restore"):
            p, _ = self.run_core(fail=failure)
            self.assertNotEqual(p.returncode, 0)
            self.assertNotIn("Verified ", p.stdout)
            for path in (program, verdict):
                path.write_bytes(original)
        # Both files still match after the swap, but differ from the setup pin.
        self.tool("scripts/test.sh", 'echo changed >> bazel-bin/rjaq\ncp bazel-bin/rjaq bazel-bin/rjaq.verdict')
        p, calls = self.run_core()
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("digest mismatch", p.stderr)
        self.assertEqual(calls, [])

    def test_bench_invocation_is_unchanged(self):
        self.run_core(enabled=False)
        reports = self.root / "bench"
        reports.mkdir()
        env = dict(os.environ, RJAQ_CI_SCALE="1", RJAQ_BASELINE=str(self.root / "control"), FAIL="bench")
        subprocess.run(["bash", "scripts/run-scale.sh", "bazel-bin/rjaq", "bench", "control"],
                       cwd=self.root, env=env, capture_output=True, check=True)
        self.assertEqual({p.name for p in reports.iterdir()},
                         {"build.txt", "stream.txt", "response.txt", "groups.jsonl",
                          "budgets.jsonl", "summaries.jsonl", "traces.jsonl"})

    def test_scale_stream_framing(self):
        p, _ = self.run_core(fail="crlf")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Verified 16 stream scenarios, one response, 60 records and 208 samples", p.stdout)
        for separator in ("fs", "vt", "unicode"):
            with self.subTest(separator=separator):
                p, _ = self.run_core(fail=separator)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn("stream.txt invalid line separator", p.stderr)
                self.assertNotIn("Verified ", p.stdout)

    def test_scale_failures(self):
        p, calls = self.run_core(fail="nested")
        self.assertEqual((p.returncode, calls), (18, ["control", "stream_scale", "nested_input"]))
        self.assertNotIn("differential", p.stdout)
        p, calls = self.run_core(fail="driver")
        self.assertEqual((p.returncode, calls), (19, ["control", "stream_scale", "nested_input", "group_response"]))
        self.assertNotIn("differential", p.stdout)
        for fail, reason in (("missing", "budgets.jsonl"), ("sample", "expected 3 samples"),
                             ("small", "stream.txt"), ("query", "stream.txt"), ("truncated", "response.txt")):
            p, _ = self.run_core(fail=fail)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(reason, p.stderr)
        self.tool("control", "echo damaged >> calls")
        p, calls = self.run_core()
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
