"""Exercise the PR job in an isolated tree with deliberately broken inputs."""

from collections import Counter
import importlib
import json
import os
from pathlib import Path
import re
import runpy
import signal
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch

from doc_review_checks import check_readme_reviews, refresh_fixture
from filters import check_floating
from planner import check_group_limit, group_limit_cases

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from doc_pairs import anchors, link_targets, sections, visible_text


def check_maintainer_commands():
    # Both translations could omit a command or hide it in the same HTML comment.
    def commands(path):
        return {line for section in sections(path) for block in section.examples
                if block[0] == "sh" for line in block[1:]}

    required = ('python3 scripts/release.py verify "$tag"', "python3 scripts/check-dialect.py")
    for name in ("AGENTS.md", "AGENTS.zh-CN.md"):
        visible = commands(ROOT / name)
        for command in required:
            if command not in visible:
                raise AssertionError(f"{name} is missing the required command {command}")

    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "AGENTS.md"
        page.write_text(f"<!--\n```sh\n{required[0]}\n```\n-->\n", encoding="utf-8")
        if commands(page):
            raise AssertionError("An HTML comment cannot supply a required command")


def check_jq_policy():
    # A bilingual refresh alone could remove the policy from both languages.
    for suffix, policy, findings in (("", "jq-compatibility-policy", "what-the-audit-found"),
                                     (".zh-CN", "jq-兼容原则", "核查发现")):
        for name in ("README", "AGENTS", "CONTRIBUTING", "docs/guide", "docs/scripting",
                     "docs/development", "docs/roadmap", "docs/semantics",
                     "docs/releasing", "docs/release-ci"):
            path = ROOT / f"{name}{suffix}.md"
            target = ("docs/" if path.parent == ROOT else "") + f"compatibility{suffix}.md#"
            prose = visible_text("".join(item.prose for item in sections(path)))
            links = {url for kind, label, url in link_targets(prose) if not kind and label.strip()}
            if target + policy not in links:
                raise AssertionError(f"{path.name} must link to {target + policy}")
            if name in ("README", "AGENTS") and not any(
                    "100%" in line and "jq" in line for line in prose.splitlines()):
                raise AssertionError(f"{path.name} must state the 100% jq compatibility requirement")
            bugs = target + ("上游缺陷" if suffix else "upstream-bugs")
            if bugs not in links:
                raise AssertionError(f"{path.name} must link to {bugs}")
            if name == "README" and target + findings not in links:
                raise AssertionError(f"{path.name} must also link to the known differences")


def check_release_runbook():
    # External bookmarks must still lead to the runbook in the reader's language.
    docs = ROOT / "docs"
    for suffix, fragment in (("", "linux-release-rehearsal"), (".zh-CN", "linux-发布演练")):
        guide = docs / f"guide{suffix}.md"
        runbook = docs / f"releasing{suffix}.md"
        items = list(sections(guide))
        entry = anchors(items).get(fragment)
        if entry is None or runbook.name not in {
            target for kind, label, target in link_targets(visible_text(items[entry].prose))
            if not kind and label.strip()
        }:
            raise AssertionError(f"{guide.name}#{fragment} must link to {runbook.name}")

        def shell_blocks(path):
            return [list(block[1:]) for item in sections(path)
                    for block in item.examples if block[0] == "sh"]

        # A syntax check alone cannot detect a deleted or reordered command.
        release = "python3 scripts/release.py"
        verify = f'{release} verify "$tag"'
        brew = "--brew-template /path/to/linuxbrew"
        steps = [verify, f'{release} dry-run "$tag" {brew}']
        blocks = shell_blocks(runbook)
        if (len(blocks) != 4
                or blocks[0] != ["./scripts/setup.sh", "tag=v$(./bazel-bin/rjaq --version | cut -d' ' -f2)",
                                 f'{release} formula "$tag"']
                or blocks[1] != steps
                or blocks[2] != [verify + ' --previous-binary "$BEFORE"',
                                 "python3 -m json.tool out/ci/upgrade.json",
                                 "unzip -p out/ci/verification.zip upgrade.json | cmp - out/ci/upgrade.json"]
                or blocks[3] != [f'{release} installed "$tag" {brew} --previous-binary "$BEFORE"']):
            raise AssertionError(f"{runbook.name} needs all four release examples in order")

        # A historical TAG cannot identify the new candidate. A new verify
        # invalidates the previous release.json until dry-run passes again.
        ci = docs / f"release-ci{suffix}.md"
        local = shell_blocks(ci)[-1:]
        if local != [['tag="v$VERSION"', *steps]]:
            raise AssertionError(f"{ci.name} must verify the candidate before the dry run")
        for lines in blocks + local:
            subprocess.run(["bash", "-n"], input="\n".join(lines) + "\n", text=True, check=True)


def check_floating_answers():
    check_floating("acosh", 1, b"[0.0]", b"[0]")
    check_floating("cos", 0, b"[1]", b"[1.0000000000005]")
    check_floating("acosh", 1, b"[0]", b"[1e-15]")
    for valid, invalid in [
        (b"[0]", b"[false]"), (b"[1]", b"[true]"), (b"[0]", b"[null]"),
        (b"[0]", b'["0"]'), (b"[0]", b"0"), (b"[0]", b"[]"),
        (b"[0]", b"[0,0]"), (b"[0]", b"[[0]]"), (b"[0]", b'{"0":0}'),
        (b"[0]", b"["), (b"[0]", b"[NaN]"), (b"[0]", b"[Infinity]"),
        (b"[0]", b"[1e-13]"), (b"[1]", b"[1.000000000002]"),
    ]:
        for want, got in ((valid, invalid), (invalid, valid)):
            try:
                check_floating("acosh", 1, want, got)
            except AssertionError as error:
                if str(error) != f"'acosh' on 1 expected {want!r}, got {got!r}":
                    raise
            else:
                raise AssertionError(f"accepted {want!r} vs {got!r}")


def check_inventory(work, check):
    """A completed translation cannot revert to a pending English page."""
    register = work / "scripts/doc-pages.json"
    inventory = json.loads(register.read_text())
    log = check(0, f"Pending translations: {len(inventory['pending'])}")
    for name, issue in inventory["pending"].items():
        en = work / name
        zh = en.with_suffix(".zh-CN.md")
        assert f"{name} (#{issue})" in log
        en.unlink()
        check(1, f"Missing pending original {name}")
        shutil.copy(ROOT / name, en)
        zh.write_text("译文\n")
        check(1, f"move {name} from pending to required")
        zh.unlink()

    for name in (".github/PULL_REQUEST_TEMPLATE.md", "tests/upstream/README.md", "tests/jsonl_order.md"):
        inventory = json.loads(register.read_text())
        en = work / name
        zh = en.with_suffix(".zh-CN.md")
        migrating = name in inventory["pending"]
        base = "https://github.com/Constantine3/rjaq/blob/main/.github/" if name.startswith(".github/") else ""
        if migrating:
            del inventory["pending"][name]
            inventory["required"].append(name)
            register.write_text(json.dumps(inventory))
            en.write_text(f"# Instructions\nEnglish | [简体中文]({base}{zh.name})\n\nRun the checks.\n")
            zh.write_text(f"# 说明\n[English]({base}{en.name}) | 简体中文\n\n运行检查。\n")
        if name == ".github/PULL_REQUEST_TEMPLATE.md":
            for page, other_page in ((en, zh), (zh, en)):
                original = page.read_text()
                page.write_text(original.replace(base, ""))
                check(1, f"must switch to {base}{other_page.name}")
                page.write_text(original)
            other = "docs/new-handbook.md"
            (work / other).write_text("# Handbook\n\nBuild and test locally.\n")
            check(1, "Unclassified pair: docs/new-handbook.md")
            inventory["pending"][other] = 382
            register.write_text(json.dumps(inventory))
            check(1, "Unknown pending translation: docs/new-handbook.md (#382)")
            del inventory["pending"][other]
            register.write_text(json.dumps(inventory))
            (work / other).unlink()
        if name == "tests/upstream/README.md":
            # The legacy #380 slot must not let a completed pair bypass review.
            translation = zh.read_bytes()
            inventory["required"].remove(name)
            inventory["pending"][name] = 380
            register.write_text(json.dumps(inventory))
            zh.unlink()
            check(1, f"Translation required for review: {name}")
            shutil.copy(ROOT / "scripts/doc-pages.json", register)
            zh.write_bytes(translation)
            target = str(zh.relative_to(work))
            development = work / "docs/development.zh-CN.md"
            original = development.read_text()
            assert target in original
            development.write_text(original.replace(target, name))
            check(1, f"must link to {target}")
            development.write_text(original)
        check(0, "Benchmark charts are up to date")

        translation = zh.read_text()
        for hidden in ("<!-- 说明 -->", "[info]: https://example.org", "[info]:\n  <https://example.org>\n  '说明'"):
            zh.write_text(f"# 标题\n[English]({en.name}) | 简体中文\n\n{hidden}\n")
            check(1, f"{zh.relative_to(work)} is an empty documentation placeholder")
        zh.write_text(translation)

        # Remove inbound navigation as well as the surviving page's switch.
        incoming = []
        for doc in (work / "docs").glob("*.md"):
            original = text = doc.read_text()
            for target in (name, str(zh.relative_to(work))):
                text = text.replace(f"](../{target})", "]")
            if text != original:
                incoming.append(doc)
                doc.write_text(text)
        for missing in ((en,), (zh,), (en, zh)):
            for path in (en, zh):
                path.write_text("No language switch.\n")
            for path in missing:
                path.unlink()
            check(1, f"Missing required documentation pair: {name} and {zh.relative_to(work)}")
        for path in (register, en, *incoming):
            shutil.copy(ROOT / path.relative_to(work), path)
        if not migrating:
            zh.write_text(translation)
    for name in ("docs/ai-benchmarks.md", "docs/benchmark-history/grouping-and-spill.md"):
        en = work / name
        zh = en.with_suffix(".zh-CN.md")
        for page in (en, zh):
            page.unlink()
        check(1, f"Missing required documentation pair: {name} and {zh.relative_to(work)}")
        for page in (en, zh):
            shutil.copy(ROOT / page.relative_to(work), page)
    check(0, "Benchmark charts are up to date")


def check_pages(work, check):
    """Exercise the same offline entry point with a moved, nested guide pair."""
    docs = work / "docs"
    moved = docs / "moved"
    moved.mkdir()
    en, zh = moved / "build notes.md", moved / "build notes.zh-CN.md"
    homes = [work / "README.md", work / "README.zh-CN.md"]
    example = """`preamble`

    echo example \\
      continued
    [code]: missing.md

# {title}

{switch}

[Earlier](#previous) [Local](#{slug}-1)
![Image](../rjaq-logo.png)
![Benchmark](../public-benchmarks{locale}.svg)
[![Logo]( ../rjaq-logo.png )]( ../guide{locale}.md )
[Archive](https://github.com/Constantine3/rjaq/blob/a2b17535d960bd75c0a0a2071c7fb536d6c69963/docs/roadmap{locale}.md)

## {heading}

<a id="previous"></a>
`[example](missing.md)`

4. First
5. Second
10. Run
    {title}

- One
- Two

## {heading}

| ID | {title} |
| --- | --- |
| alpha | {heading} |
| beta | {title} |

| Tool | CPU | RSS | {title} |
| --- | --- | --- | --- |
| rjaq | -5.0% | +3.0% | 3 {runs} |
| jq | 12 ms | 13 MiB | 3 {runs} |

```sh
printf true
# true
[example](missing.md)
[ref]: missing.md
```
"""
    en.write_text(example.format(title="Development", heading="Build it!", slug="build-it", locale="", runs="runs",
                                 switch="English | [简体中文](build%20notes.zh-CN.md)"))
    zh.write_text(example.format(title="开发", heading="构建！", slug="构建", locale=".zh-CN", runs="次运行",
                                 switch="[English](build%20notes.md) | 简体中文"))
    register = work / "scripts/doc-pages.json"
    inventory = json.loads(register.read_text())
    check(1, "Unclassified pair: docs/moved/build notes.md")
    inventory["required"].append("docs/moved/build notes.md")
    register.write_text(json.dumps(inventory))
    review = en.with_suffix(".i18n.json")
    check(1, "docs/moved/build notes.i18n.json (docs/moved/build notes.md, "
             "docs/moved/build notes.zh-CN.md): missing review file")
    assert not review.exists()
    refresh_fixture(work, (en.relative_to(work), zh.relative_to(work)))
    reviewed = review.read_bytes()
    for home, target in zip(homes, ("build%20notes.md#build-it-1", "build%20notes.zh-CN.md#%E6%9E%84%E5%BB%BA-1")):
        home.write_text(home.read_text() + f"\n[Build](docs/moved/{target}) [First](docs/moved/{target[:-2]})\n")
    refresh_fixture(work)
    check(0, "Benchmark charts are up to date")

    def reject(path, old, new, diagnostic):
        original = path.read_text()
        assert old in original, old
        path.write_text(original.replace(old, new, 1))
        check(1, diagnostic)
        path.write_text(original)

    main = "https://github.com/Constantine3/rjaq/blob/main/"
    saved = [home.read_text() for home in homes]
    for example, target in [
        ("[Guide][ref]\n\n[ref]: lost.md", "lost.md"),
        ("![Logo][ref]\n\n  [ref]:\n  <lost.png> (logo)", "lost.png"),
        ("[Guide](lost.md 'guide')", "lost.md"),
        ("[Guide](lost.md (guide))", "lost.md"),
    ]:
        for home, original in zip(homes, saved):
            home.write_text(original + f"\n\n{example}\n")
        check(1, f"README.md -> {target}")
    for home, original, suffix in zip(homes, saved, ("", ".zh-CN")):
        home.write_text(original + f"\n\n[Guide][ref] [Guide](docs/guide{suffix}.md 'guide')\n\n"
                        f"[ref]: docs/guide{suffix}.md (guide)\n\n"
                        "See `[ref]: missing.md` for an example.\n")
    refresh_fixture(work)
    check(0, "Benchmark charts are up to date")
    for target in ("SECURITY.md#absent", "docs/absent.md", "SECURITY.md#security-policy"):
        if "SECURITY.md" not in inventory["pending"] and target.startswith("SECURITY.md"):
            continue
        for home, original in zip(homes, saved):
            home.write_text(original + f"\n[Report]({main}{target})\n")
        if target.endswith("#security-policy"):
            refresh_fixture(work)
            check(0, "Benchmark charts are up to date")
        else:
            check(1, f"README.md -> {main}{target}")
    for home, original in zip(homes, saved):
        home.write_text(original)

    # Keep the nested entry working on both the old path and the new one.
    reject(docs / "guide.md", "#### Structured events", "#### New events",
           "docs/guide.md#structured-events must link to development.md#structured-events")
    reject(docs / "guide.zh-CN.md", "development.zh-CN.md#结构化事件", "development.zh-CN.md#测试",
           "Mismatch in docs/guide")
    reject(docs / "development.zh-CN.md", "#### 结构化事件", "#### 其他事件",
           "guide.zh-CN.md -> development.zh-CN.md#结构化事件")
    guide = docs / "guide.md"
    originals = {page: page.read_text() for page in (guide, docs / "guide.zh-CN.md")}
    for page, original in originals.items():
        assert "blob/v0.14.0/docs/guide" in original
        page.write_text(original.replace("blob/v0.14.0/docs/guide", "blob/v0.14.0/docs/scripting"))
    check(1, "is not a checked archive target")
    for page, original in originals.items():
        page.write_text(original)
    for suffix in ("", ".zh-CN"):
        reject(docs / f"benchmark-history/grouping-and-spill{suffix}.md", "#scale-with-the-number-of-groups",
               "#missing-archive-section", "is not a checked archive target")
    reject(docs / "ai-benchmarks.zh-CN.md", "grouping-and-spill.zh-CN.md#溢写到磁盘",
           "grouping-and-spill.zh-CN.md#嵌套分组与输出", "docs/ai-benchmarks.zh-CN.md#溢写到磁盘")
    reject(docs / "release-ci.zh-CN.md", "(releasing.zh-CN.md)", "(missing-release.zh-CN.md)",
           "docs/release-ci.zh-CN.md -> missing-release.zh-CN.md")
    switch = "[简体中文](guide.zh-CN.md)"
    reject(guide, switch, "[简体中文]<!-- note -->(guide.zh-CN.md)", "must switch to docs/guide.zh-CN.md")
    reject(guide, switch, "[简体中文](guide.zh-CN.<!--note-->md)", "docs/guide.md -> guide.zh-CN.")
    for home, switch in zip(homes, ("[简体中文](README.zh-CN.md)", "[English](README.md)")):
        for hidden in (f"<!-- {switch} -->", f"<!--\n{switch}\n-->", "\\" + switch):
            reject(home, switch, hidden, f"{home.name} must switch to")
        original = home.read_text()
        home.write_text(original.replace(switch, "\\\\" + switch, 1))
        refresh_fixture(work)
        check(0, "Benchmark charts are up to date")
        home.write_text(original)
    refresh_fixture(work)
    check(0, "Benchmark charts are up to date")

    for command, path in (("rjaq -cs --max-group-bytes 1048576 \\", homes[1]), ("    echo example \\", zh)):
        for trailing in (" ", "\t"):
            reject(path, command + "\n", command + trailing + "\n", "commands and examples")
    reject(zh, "/docs/roadmap.zh-CN.md", "/docs/roadmap.md", "must link to docs/roadmap.zh-CN.md")
    reject(en, "/docs/roadmap.md", "/docs/roadmap.zh-CN.md", "must link to docs/roadmap.md")
    reject(homes[1], "%E6%9E%84%E5%BB%BA-1", "构建", "Mismatch in README section")
    reject(homes[1], "[安装](#安装) · [性能对比](#性能对比)", "[安装](#性能对比) · [性能对比](#安装)",
           "Mismatch in README section")
    target = "docs/moved/build%20notes.zh-CN.md#%E6%9E%84%E5%BB%BA"
    reject(homes[1], f"[Build]({target}-1) [First]({target})", f"[Build]({target}) [First]({target}-1)",
           "Mismatch in README section")
    reject(homes[0], "build-it-1", "build-it-2", "README.md -> docs/moved/build%20notes.md#build-it-2")
    reject(homes[1], "build%20notes.zh-CN.md#%E6%9E%84%E5%BB%BA-1", "build%20notes.md#build-it-1",
           "README.zh-CN.md -> docs/moved/build%20notes.md#build-it-1")
    reject(zh, "[English](build%20notes.md)", "", "must switch to docs/moved/build notes.md")
    reject(en, "build%20notes.zh-CN.md", "../guide.zh-CN.md", "must switch to docs/moved/build notes.zh-CN.md")
    reject(zh, 'id="previous"', 'id="other"', "build notes.zh-CN.md -> #previous")
    reject(zh, "../rjaq-logo.png", "lost.png", "build notes.zh-CN.md -> lost.png")
    reject(zh, "( ../guide.zh-CN.md )", "( lost.md )", "build notes.zh-CN.md -> lost.md")
    reject(zh, "( ../rjaq-logo.png )", "( lost.png )", "build notes.zh-CN.md -> lost.png")
    reject(zh, "public-benchmarks.zh-CN.svg", "public-benchmarks.svg",
           "build notes.zh-CN.md -> ../public-benchmarks.svg has the wrong image language")
    reject(work / "AGENTS.md", "docs/ai-benchmarks.md#stable-releases", "docs/lost.md", "AGENTS.md -> docs/lost.md")
    reject(work / "CHANGELOG.md", "ai-benchmarks.md#stable-releases", "ai-benchmarks.md#lost",
           "CHANGELOG.md -> docs/ai-benchmarks.md#lost")
    for old, new, diagnostic in [
        ("`preamble`", "`different`", "section 0 inline code"),
        ("## 构建", "### 构建", "heading levels"),
        ("4. First", "6. First", "lists"),
        ("- One", "1. One", "lists"),
        ("- Two", "", "lists"),
        ("| beta | 开发 |", "| beta |", "table"),
        ("-5.0%", "+5.0%", "table"),
        ("12 ms", "12 MiB", "table"),
        ("-5.0% | +3.0%", "+3.0% | -5.0%", "table"),
        ("| alpha | 构建！ |\n| beta | 开发 |", "| beta | 开发 |\n| alpha | 构建！ |", "table"),
        ("printf true", "printf false", "commands and examples"),
        ("# true", "# false", "commands and examples"),
    ]:
        reject(zh, old, new, diagnostic)

    for home in homes:
        shutil.copy(ROOT / home.name, home)
    shutil.copy(ROOT / "README.i18n.json", work)
    moved.rename(docs / "archive")
    check(1, "Missing required documentation pair: docs/moved/build notes.md")
    inventory["required"][-1] = "docs/archive/build notes.md"
    register.write_text(json.dumps(inventory))
    check(0, "Benchmark charts are up to date")
    assert (docs / "archive" / review.name).read_bytes() == reviewed
    (docs / "archive").rename(moved)
    inventory["required"][-1] = "docs/moved/build notes.md"
    register.write_text(json.dumps(inventory))
    for doc in (en, zh):
        doc.write_text(doc.read_text() + "\n[Moved]( ../missing.md )\n")
    check(1, "build notes.md -> ../missing.md")
    zh.unlink()
    check(1, "build notes.md and docs/moved/build notes.zh-CN.md")
    en.unlink()
    shutil.copy(ROOT / "scripts/doc-pages.json", register)
    check(1, "orphaned review file: docs/moved/build notes.i18n.json")
    review.unlink()
    moved.rmdir()
    unknown = docs / "unclassified.md"
    unknown.write_text("# New page")
    check(1, "docs/unclassified.md and docs/unclassified.zh-CN.md")
    unknown.unlink()
    for name in ("guide.md", "guide.zh-CN.md"):
        (docs / name).unlink()
    check(1, "docs/guide.md and docs/guide.zh-CN.md")
    for name in ("guide.md", "guide.zh-CN.md"):
        shutil.copy(ROOT / "docs" / name, docs)


def check_standalone_suites(work):
    """Record the actual --no-build invocations without a compiler or reference programs."""
    expected = [f"tests/{name}.py" for name in (
        "cli", "flags", "agent_cli", "streaming", "jq_compatibility", "spill", "repl", "codecs",
        "roundtrip", "integers", "builtins", "semantics", "unicode",
    )]
    tools = work / "standalone tools"
    tools.mkdir()
    for name in ("bash", "dirname"):
        (tools / name).symlink_to(shutil.which(name))
    python = tools / "python3"
    python.write_text(r"""#!/bin/sh
if [ "$#" -ne 2 ] || [ "$2" != ./bazel-bin/rjaq ]; then
    printf 'unexpected python3 arguments: %s\n' "$*" >&2
    exit 2
fi
printf '%s\n' "$1" >> "$CALLS"
if [ "$1" = "$FAIL_SUITE" ]; then
    exit 19
fi
""")
    python.chmod(0o755)
    calls = tools / "calls"

    def record(fail="", status=0):
        calls.write_text("")
        env = dict(os.environ, PATH=str(tools), CALLS=str(calls), FAIL_SUITE=fail)
        run = subprocess.run(["./scripts/test.sh", "--no-build"], cwd=work, env=env,
                             text=True, capture_output=True, timeout=10)
        if run.returncode != status:
            raise AssertionError(f"expected status {status}, got {run.returncode}\n{run.stderr}")
        return calls.read_text().splitlines()

    actual = record()
    if sorted(actual) != sorted(expected):
        raise AssertionError(f"unexpected standalone suites: {actual}")
    middle = len(actual) // 2
    if record(actual[middle], 19) != actual[:middle + 1]:
        raise AssertionError("standalone stage did not stop at the failing suite")


def check_core_timings():
    """Record dispatch without building. Never write to the calling job's summary."""
    stages = [
        ("Setup and proof-checked build", ["setup", "cmp-cli"]),
        ("Native tests and harness verification", ["bazel", "cmp-harness", "--check-native"]),
        ("Standalone CLI tests", ["--no-build"]),
        ("Scale and memory", ["ci_scale.py"]),
        ("Differential tests", ["differential.py"]),
        ("Planner tests", ["planner.py"]),
        ("Forward upgrade", ["ci_forward.py"]),
        ("Same-build upgrade", ["upgrade.py"]),
        ("Pinned upstream verification", ["ci-upstream.py"]),
        ("Semantic rules and CLI replay", ["semantic_coverage.py"]),
        ("Reproducible paper PDFs", ["paper_pdf.py"]),
    ]
    with tempfile.TemporaryDirectory(prefix="core timings ") as tmp:
        root = Path(tmp)
        scripts = root / "scripts"
        scripts.mkdir()
        shutil.copy(ROOT / "scripts/ci.sh", scripts)
        calls = root / "calls"
        summary = root / "step summary.md"
        (root / "bazel-bin").mkdir()
        (root / "bazel-bin/rjaq.verdict").touch()
        for name, key in {
            "scripts/setup.sh": "stage=setup",
            "scripts/test.sh": "stage=$1",
            "bazel": "stage=bazel",
            "cmp": 'case "$1" in *harness*) stage=cmp-harness;; *) stage=cmp-cli;; esac',
            "python3": "stage=${1##*/}",
        }.items():
            tool = root / name
            tool.write_text("#!/bin/sh\n" + key + "\n" + r"""
printf '%s\n' "$stage" >> calls
if [ "$stage" = ci_scale.py ] && [ "$FAIL" = cancel ]; then
    # The fixture runs as a foreground child of the isolated core shell.
    kill -TERM "$PPID"
    exit 0
fi
if [ "$stage" = semantic_coverage.py ]; then
    test "$2" = --core && test "$3" = ./bazel-bin/rjaq || exit 21
    echo "Semantic test summary"
fi
if [ "$stage" = "$FAIL" ]; then
    echo "test failure in $stage" >&2
    exit 19
fi
""")
            tool.chmod(0o755)

        def exercise(hosted, fail="", broken=None):
            calls.write_text("")
            summary.write_text("first entry\n")
            env = dict(HOME=str(root), PATH=f"{root}:{os.environ['PATH']}", FAIL=fail)
            if hosted:
                env["GITHUB_STEP_SUMMARY"] = str(broken if broken else summary)
                for key in ("RJAQ_CI_FORWARD", "RJAQ_CI_SCALE", "RJAQ_CI_UPSTREAM"):
                    env[key] = "1"
            run = subprocess.run(["./scripts/ci.sh", "core"], env=env, cwd=root,
                                 text=True, capture_output=True, timeout=10)
            expected, rows = [], []
            for name, commands in stages:
                if not hosted and (commands[0].startswith("ci") or commands == ["paper_pdf.py"]):
                    continue
                if fail == "cancel" and commands == ["ci_scale.py"]:
                    expected.extend(commands)
                    rows.append((name, "interrupted"))
                    status = -signal.SIGTERM
                    break
                failed = fail in commands
                expected.extend(commands[:commands.index(fail) + 1] if failed else commands)
                status = (1 if fail == "upgrade.py" else 19) if failed else 0
                rows.append((name, f"failed ({status})" if failed else "passed"))
                if failed:
                    break
            if run.returncode != status or calls.read_text().splitlines() != expected:
                raise AssertionError((run, expected, calls.read_text()))
            if fail and fail != "cancel" and f"test failure in {fail}" not in run.stderr:
                raise AssertionError(run.stderr)
            if fail == "ci_scale.py" and "RJAQ_CI_SCALE=1 ./scripts/ci.sh core" not in run.stderr:
                raise AssertionError("missing scale replay")
            if fail == "upgrade.py" and "--case CASE --output NEW_DIR" not in run.stderr:
                raise AssertionError("missing upgrade replay")
            row = r"\| ([^|\n]+) \| ([^|\n]+) \| [0-9]+\.[0-9]{3} s \|$"
            if re.findall("^core " + row, run.stderr, re.M) != rows:
                raise AssertionError(run.stderr)
            report = summary.read_text()
            if hosted and not broken:
                if ("Semantic test summary" in report) != (not fail):
                    raise AssertionError(report)
                if not report.startswith("first entry\n### Core checks\n") or (
                        re.findall("^" + row, report, re.M) != rows):
                    raise AssertionError(report)
            elif report != "first entry\n":
                raise AssertionError("unexpected summary")

        exercise(False)
        exercise(True)
        for _, commands in stages:
            for command in commands:
                exercise(True, command)
        exercise(True, "cancel")
        exercise(True, broken=root)
        fifo = root / "summary.pipe"
        os.mkfifo(fifo)
        exercise(True, "ci_scale.py", broken=fifo)
def check_compiler_mismatch(work):
    """Reject corrupt inputs offline, before building or touching release evidence."""
    tools = work / "bin"
    tools.mkdir()
    for name, command in {
        "uname": "echo Linux x86_64",
        "grep": "exit 0",  # Simulate an AVX2 runner on any host.
        "git": "sed -n 's/^revision=//p' scripts/setup.sh",
        "curl": 'while [ "$1" != "-o" ]; do shift; done\nprintf corrupt > "$2"',
        "bazel": "exit 99",
    }.items():
        tool = tools / name
        tool.write_text("#!/bin/sh\n" + command + "\n")
        tool.chmod(0o755)
    compiler = work / ".rattle/rattle/build/rattle"
    compiler.parent.mkdir(parents=True)
    marker = work / "verified.sha256"
    marker.write_text("unchanged")
    env = dict(os.environ, PATH=f"{tools}:{os.environ['PATH']}", HOME=str(work), CI_REPORTS=str(work),
               RJAQ_PREBUILT="1")
    env.pop("GITHUB_STEP_SUMMARY", None)
    for target in ("compiler.tar.zst", ".rattle/rattle/build/rattle"):
        run = subprocess.run(["./scripts/ci.sh", "core"], cwd=work, env=env, text=True, capture_output=True)
        if run.returncode != 1 or f"{target}: FAILED" not in run.stdout or marker.read_text() != "unchanged":
            raise AssertionError(run)
        if target == "compiler.tar.zst":
            if compiler.exists():
                raise AssertionError("installed an unverified compiler")
            compiler.write_bytes(b"corrupt")
            compiler.chmod(0o755)


def verify_gnu_time():
    """Exercise the benchmark command before dispatching any offline suite."""
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        bench = importlib.import_module("bench-queries")
    finally:
        sys.path.pop(0)
    with tempfile.TemporaryDirectory() as tmp:
        rss = Path(tmp) / "rss"
        cmd = bench.time_command(rss, [sys.executable, "-c", "pass"])
        try:
            result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
            if (result.returncode == 0 and not result.stderr
                    and re.fullmatch(rb"[0-9]+\n?", rss.read_bytes())):
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
    print("Install GNU time at /usr/bin/time with support for -o FILE -f %M. "
          "The shell built-in time cannot be used. Retry with python3 tests/ci_checks.py.",
          file=sys.stderr)
    raise SystemExit(2)


# Check the measurement tool before any offline suite starts.
if __name__ == "__main__":
    verify_gnu_time()


def check_differential_failure(work):
    program = work / "mismatch"
    program.write_text("""#!/bin/sh
case "$2" in
    "def ordinary:"*) echo ordinary; exit 0 ;;
    *) echo optimized; echo diagnostic >&2; exit 5 ;;
esac
""")
    program.chmod(0o755)
    output = work / "differential"
    run = subprocess.run([sys.executable, ROOT / "tests/differential.py", program, "--output", output],
                         capture_output=True, text=True)
    if not run.returncode or "projection seed=617 differs" not in run.stderr:
        raise AssertionError(f"expected a differential failure, got {run.returncode}\n{run.stderr}")
    report = json.loads((output / "failure.json").read_text())
    if (report["seed"], report["ordinary_status"], report["optimized_status"]) != (617, 0, 5):
        raise AssertionError(report)
    replay_failure(program, output, report)


def replay_failure(program, output, report):
    data = (output / "input.jsonl").read_bytes()
    if not data:
        raise AssertionError("missing comparison input")
    for mode in ("ordinary", "optimized"):
        replay = subprocess.run([program, *report[mode]], input=data, capture_output=True)
        if (replay.stdout != (output / f"{mode}.stdout").read_bytes()
                or replay.stderr != (output / f"{mode}.stderr").read_bytes()
                or replay.returncode != report[f"{mode}_status"]):
            raise AssertionError(f"could not replay {mode}")


def check_planner_failure(work):
    # Both commands return the same wrong bytes with the correct exit status.
    # Only the independent answer can catch this.
    program = work / "wrong answer"
    program.write_text("#!/bin/sh\necho 315\n")
    program.chmod(0o755)
    output = work / "planner"
    run = subprocess.run([sys.executable, ROOT / "tests/planner.py", program, "--output", output],
                         capture_output=True, text=True)
    if not run.returncode or "path.direct.success.compact differs" not in run.stderr:
        raise AssertionError(f"expected a planner failure, got {run.returncode}\n{run.stderr}")
    report = json.loads((output / "failure.json").read_text())
    if (report["case"] != "path.direct.success.compact" or report["fixture"] != "path.success"
            or report["program"] != str(program) or report["expected_status"] != 0
            or report["ordinary"] != ["-c", "def original: .; original | (.usage.total)"]
            or report["optimized"] != ["-c", ".usage.total"]
            or (output / "input.jsonl").read_bytes() != b'{"usage":{"total":314}}\n'
            or (output / "expected.stdout").read_bytes() != b"314\n"
            or (output / "expected.stderr").read_bytes() != b""):
        raise AssertionError(report)
    replay_failure(report["program"], output, report)


def check_community(work, check):
    for stem in ("CODE_OF_CONDUCT", "SECURITY", ".github/PULL_REQUEST_TEMPLATE"):
        for suffix in (".md", ".zh-CN.md"):
            name = stem + suffix
            (work / name).unlink()
            check(1, name)
            shutil.copy(ROOT / name, work / name)

    notice = "**Use English only for titles, descriptions, comments, reviews, replies, and follow-ups.**"
    for name in (".github/PULL_REQUEST_TEMPLATE.md", ".github/ISSUE_TEMPLATE/bug.yml",
                 ".github/ISSUE_TEMPLATE/compatibility.yml", ".github/ISSUE_TEMPLATE/feature.yml",
                 ".github/ISSUE_TEMPLATE/performance.yml"):
        page = work / name
        original = page.read_text()
        assert original.count(notice) == 1
        for change in (f"<!-- {notice} -->", "**Use English only for titles and descriptions.**",
                       notice + "\n        Answer once in either language.", notice + "\n        可用中文回复。"):
            page.write_text(original.replace(notice, change))
            check(1, f"{name} must ")
        page.write_text(original)

    policy = "[policy in Simplified Chinese](https://github.com/Constantine3/rjaq/blob/main/SECURITY.zh-CN.md)"
    for name, old, new in (
        (".github/ISSUE_TEMPLATE/feature.yml", policy, f"<!-- {policy} -->"),
        ("SECURITY.md", '<a name="安全问题报告"></a>', ""),
        ("CODE_OF_CONDUCT.md", '<a name="rjaq-社区行为准则"></a>', ""),
        (".github/PULL_REQUEST_TEMPLATE.md", "CONTRIBUTING.zh-CN.md", "missing.md"),
        (".github/ISSUE_TEMPLATE/feature.yml", "[policy in Simplified Chinese]", "`[policy in Simplified Chinese]`"),
        ("CODE_OF_CONDUCT.zh-CN.md", "[English](CODE_OF_CONDUCT.md)", "<!-- [English](CODE_OF_CONDUCT.md) -->"),
        (".github/PULL_REQUEST_TEMPLATE.md", "/blob/main/.github/", "/pull/"),
        (".github/PULL_REQUEST_TEMPLATE.zh-CN.md", "SECURITY.zh-CN.md", "SECURITY.md"),
        ("SECURITY.md", "/security/advisories/new", "/issues/new"),
        ("SECURITY.zh-CN.md", "/security/advisories/new", "/issues/new"),
        (".github/ISSUE_TEMPLATE/config.yml", "/security/advisories/new", "/issues/new"),
        (".github/ISSUE_TEMPLATE/config.yml", "Report a security issue privately", "私下报告安全问题"),
        (".github/ISSUE_TEMPLATE/feature.yml", "roadmap.zh-CN.md", "missing.zh-CN.md"),
        (".github/ISSUE_TEMPLATE/feature.yml", "    attributes:", "    comments:"),
        (".github/ISSUE_TEMPLATE/bug.yml", "SECURITY.zh-CN.md", "SECURITY.md"),
    ):
        page = work / name
        original = page.read_text()
        assert old in original, (name, old)
        page.write_text(original.replace(old, new))
        check(1, name)
        page.write_text(original)
    form = work / ".github/ISSUE_TEMPLATE/bug.yml"
    original = form.read_text()
    en = "https://github.com/Constantine3/rjaq/blob/main/SECURITY.md"
    zh = en.replace(".md", ".zh-CN.md")
    swapped = original.replace(en, "PLACEHOLDER").replace(zh, en).replace("PLACEHOLDER", zh)
    english = f"[SECURITY.md]({en})"
    reordered = original.replace(english, "PLACEHOLDER").replace(policy, english).replace("PLACEHOLDER", policy)
    for broken in (swapped, reordered, original.replace(english, f"[]({en})"),
                   original.replace(policy, f"<!-- {policy} -->"),
                   original.replace(policy, f"`{policy}`")):
        form.write_text(broken)
        check(1, "bug.yml must link each language to its own")
    form.write_text(original)

    # Replacing both private links by images preserves pairing but removes the route.
    for name, label in (("SECURITY.md", "Report a vulnerability on GitHub"),
                        ("SECURITY.zh-CN.md", "GitHub 私密报告")):
        page = work / name
        page.write_text(page.read_text().replace(f"[{label}]", f"![{label}]"))
    check(1, "SECURITY.md must link to https://github.com/Constantine3/rjaq/security/advisories/new")
    for name in ("SECURITY.md", "SECURITY.zh-CN.md"):
        shutil.copy(ROOT / name, work / name)


def check_limit_replays(work):
    program = work / "group count"
    program.write_text("#!/bin/sh\nprintf '2\\n'\n")
    program.chmod(0o755)
    # planner_checks.py exercises each mismatching command through planner.main.
    success = next(row for row in group_limit_cases("compact", ["-c"]) if row[2][0] == 0)
    check_group_limit(program, work / "success", *success)
    if (work / "success").exists():
        raise AssertionError("successful checks should not create a report")

    output = work / "timed out"
    timeout = subprocess.TimeoutExpired("group count", 30, output=b"partial", stderr=b"waiting")
    with patch("subprocess.run", side_effect=timeout):
        try:
            check_group_limit(program, output, *success)
        except AssertionError:
            pass
        else:
            raise AssertionError("missed a group-limit timeout")
    report = json.loads((output / "failure.json").read_text())
    if (report["direct_status"] is not None or report["direct_error"] != str(timeout)
            or (output / "direct.stdout").read_bytes() != b"partial"
            or (output / "direct.stderr").read_bytes() != b"waiting"):
        raise AssertionError(report)


def check_compatibility(work, check):
    for name in ("docs/compatibility.md", "docs/compatibility.zh-CN.md"):
        (work / name).unlink()
        check(1, "Missing required documentation pair: docs/compatibility.md and docs/compatibility.zh-CN.md")
        shutil.copy(ROOT / name, work / name)

    form = ".github/ISSUE_TEMPLATE/compatibility.yml"
    translated = "[guide in Simplified Chinese](https://github.com/Constantine3/rjaq/blob/main/docs/compatibility.zh-CN.md)"
    for name, old, new, message in (
        (form, translated, f"`{translated}`", form),
        (form, "compatibility.zh-CN.md", "compatibility.md", form),
        (form, translated, f"<!-- {translated} -->", form),
        (form, "[guide in Simplified Chinese]", "[known differences]", form),
        (form, "[known differences]", "[]", form),
        (form, "[known differences]", "[<!-- hidden -->]", form),
        ("docs/compatibility.zh-CN.md", "../tests/upstream/README.zh-CN.md", "../tests/upstream/README.md",
         "must link to tests/upstream/README.zh-CN.md"),
        ("docs/guide.zh-CN.md", "compatibility.zh-CN.md#流式过滤器",
         "compatibility.zh-CN.md#脚本调用选项", "Mismatch in docs/guide"),
        ("README.zh-CN.md", "docs/compatibility.zh-CN.md", "docs/compatibility.md", "must link to docs/compatibility.zh-CN.md"),
    ):
        original = (work / name).read_text()
        assert old in original
        (work / name).write_text(original.replace(old, new, 1))
        check(1, message)
        (work / name).write_text(original)

    page = work / form
    original = page.read_text()
    hidden = original.replace(translated, "known differences")
    page.write_text(hidden.replace("\n  - type: input", f"\n  # {translated}\n  - type: input", 1))
    check(1, form)
    page.write_text(original)


def check_benchmarks(work, check):
    """Exercise the real archive and preserve the original release validator fixtures."""
    report = work / "docs/ai-benchmarks.md"
    text = report.read_text()
    version = re.search(r"^\| Workload \| rjaq ([0-9.]+) \|", text, re.M)[1]
    digest = "a" * 64
    text = re.sub(r"^\| `rjaq` \| [^ |]+ \| `[0-9a-f]{64}` \|$",
                  f"| `rjaq` | {version} | `{digest}` |", text, flags=re.M)
    source = work / "src/main.rt"
    original = source.read_text()
    formula = work / "Formula/rjaq.rb"
    log = work / f"docs/benchmarks/v{version}.jsonl"
    label = f"rjaq {version}"
    link = f"[{label}](benchmarks/v{version}.jsonl)"
    docs = [work / name for name in ("README.md", "README.zh-CN.md")]
    row = dict(program="rjaq", version=label, sha256=digest, bytes=7 * 2**20,
               samples=[[5, 2], [1, 6], [3, 4]])
    controls = [dict(row, program=role, version="other", sha256="b" * 64)
                for role in ("before", "jq", "jaq")]

    def home(doc):
        switch = "[English](README.md) | 简体中文" if doc == docs[1] else "English | [简体中文](README.zh-CN.md)"
        return f"# rjaq\n\n{switch}\n\n"

    def comparison(doc):
        target = "ai-benchmarks.zh-CN.md#历史稳定版" if doc == docs[1] else "ai-benchmarks.md#stable-releases"
        return f"[{label}](docs/{target})"

    def fixture(kind="current", cli=version, package=version, asset=digest, rows=None):
        report.write_text(re.sub(r"release-benchmark: (current|historical)", "release-benchmark: " + kind, text))
        for doc, suffix in zip(docs, ("", ".zh-CN")):
            doc.write_text(home(doc) + f"{comparison(doc)} 7.00 MiB, 3.00 ms, 4.00 MiB\n\n"
                           f"![chart](docs/public-benchmarks{suffix}.svg)\n")
        source.write_text(re.sub(r'println!\("rjaq [0-9.]+"\)', f'println!("rjaq {cli}")', original))
        formula.write_text(f'  version "{package}"\n  sha256 "{asset}"\n')
        log.write_text("".join(json.dumps(r) + "\n" for r in controls + ([row] if rows is None else rows)))

    check(0, "Benchmark charts are up to date")
    archived = log.read_text()
    log.write_text("".join(line for line in archived.splitlines(True) if json.loads(line)["program"] != "jq"))
    check(1, "Restore the original")
    log.write_text(archived)
    changed = ("scripts/benchmark_charts.py", "docs/public-benchmarks.zh-CN.svg")
    for name in changed:
        path = work / name
        path.write_text(path.read_text().replace("公开智能体数据性能对比", "改过的标题"))
    check(1, "historical record and gallery")
    for name in changed:
        shutil.copy(ROOT / name, work / name)
    # This row isn't charted. Re-rendering all SVGs cannot vouch for its numbers.
    report.write_text(report.read_text().replace("30.12 / 2.32", "90.12 / 2.32", 1))
    check(1, "differs from docs/benchmarks/")
    shutil.copy(ROOT / "docs/ai-benchmarks.md", report)
    suite = "| `public` | 24 | 12 | 5 |"
    assert suite in report.read_text()
    report.write_text(report.read_text().replace(suite, suite.replace("12", "11")))
    check(1, "changed the archived suites")
    shutil.copy(ROOT / "docs/ai-benchmarks.md", report)
    localized = report.with_suffix(".zh-CN.md")
    original_zh = localized.read_text()
    for old, new, diagnostic in [
        ("30.12 / 2.32", "90.12 / 2.32", "differs from docs/ai-benchmarks.md"),
        ("读取消息数和最终 token 数", "读取角色", "changed the historical workloads"),
        ("![公开数据集](public-benchmarks.zh-CN.svg)", "<!-- ![公开数据集](public-benchmarks.zh-CN.svg) -->",
         "must link public-benchmarks.zh-CN.svg"),
        ("![公开数据集](public-benchmarks.zh-CN.svg)", "`![公开数据集](public-benchmarks.zh-CN.svg)`",
         "must link public-benchmarks.zh-CN.svg"),
        ("public-benchmarks.zh-CN.svg", "public-benchmarks.svg", "must link public-benchmarks.zh-CN.svg"),
        ("[完整对比](stable-comparison.zh-CN.md)", "完整对比", "must link the full comparison"),
        ("### 测量记录", "### 测量记录\n<!-- release-benchmark: historical -->", "single marker"),
    ]:
        assert old in original_zh
        localized.write_text(original_zh.replace(old, new, 1))
        check(1, diagnostic)
    localized.write_text(original_zh)
    originals = [page.read_text() for page in docs]
    for page, prior, heading in zip(docs, originals, ("## Benchmarks", "## 性能对比")):
        page.write_text(prior.replace(heading + "\n\n", heading + "\n\n999.25 ms\n\n"))
    check(1, "Regenerate README.md")
    for page, prior in zip(docs, originals):
        page.write_text(prior)

    def valid_legacy():
        # These artificial rows still pass the original format and chart checks.
        # They may no longer replace the published archive in a complete checkout.
        previous = Path.cwd()
        try:
            os.chdir(work)
            legacy = runpy.run_path("scripts/check-readmes.py")
            legacy["check_charts"](*legacy["check_release"]())
        finally:
            os.chdir(previous)
        check(1, "Restore the original")

    newer = "999.0.0"
    fixture("historical", newer, newer, "b" * 64)
    valid_legacy()
    fixture()
    valid_legacy()
    # A text-only highlight is checked against the samples too.
    for doc in docs:
        doc.write_text(home(doc) + f"{comparison(doc)} 3.00 ms\n")
    valid_legacy()
    for doc in docs:
        doc.write_text(doc.read_text().replace("3.00 ms", "99.00 ms"))
    check(1, "benchmark figures do not match a single")
    # The complete comparison remains verifiable without any homepage charts.
    for doc, prose in zip(docs, ("A command-line query tool.", "命令行查询工具。")):
        doc.write_text(home(doc) + prose + "\n")
    valid_legacy()
    chart = work / "docs/budget-benchmarks.zh-CN.svg"
    original_chart = chart.read_text()
    chart.write_text("out of date")
    check(1, "Regenerate docs/budget-benchmarks.zh-CN.svg")
    chart.write_text(original_chart)
    report.write_text(text.replace("(budget-benchmarks.svg)", "(removed.svg)"))
    check(1, "must link budget-benchmarks.svg")
    for package in (version, newer):
        fixture(cli=newer, package=package)
        check(1, f"Current table reports {label}, src/main.rt reports")
    fixture(package=newer)
    check(1, "Formula/rjaq.rb version differs")
    fixture(asset="b" * 64)
    check(1, "Formula/rjaq.rb SHA-256 differs")
    for targets in ([docs[0]], [docs[1]], docs):
        fixture()
        for doc in targets:
            doc.write_text(doc.read_text().replace(comparison(doc), comparison(doc).replace(label, "rjaq 7.7.7")))
        check(1, f"{targets[0].name} must link the benchmark to the {label} comparison")
    fixture()
    docs[1].write_text(docs[1].read_text().replace(".zh-CN.svg", ".svg"))
    check(1, "README.zh-CN.md has an invalid localized chart")
    fixture(rows=[row, dict(row, samples=[[9, 1]])])
    for doc in docs:
        doc.write_text(doc.read_text().replace("3.00 ms", "9.00 ms"))
    check(1, "benchmark figures do not match a single")
    for bad in (link.replace(label, "rjaq 7.7.7"), link.replace(f"v{version}", "v7.7.7")):
        fixture()
        # A matching source label cannot rescue a stale release label or link.
        report.write_text(text.replace(link, bad + f" {label} (source)"))
        check(1, f"must link {link} in 'Measurement log'")
    fixture()
    log.unlink()
    check(1, f"Missing sample log docs/benchmarks/v{version}.jsonl")
    fixture(rows=[])
    check(1, f"no measurements for {label}")
    fixture(rows=[dict(row, bytes="7")])
    check(1, f"invalid input size for {label}")
    fixture(rows=[dict(row, samples=[])])
    check(1, f"missing samples for {label}")
    for invalid in (None, [1], [True, 2], [0, 2], [1, -1], [1, "2"]):
        fixture(rows=[dict(row, samples=[[1, 2], invalid])])
        check(1, f"invalid sample 2 for {label}")
    fixture(rows=[row, dict(row, version="rjaq 7.7.7")])
    check(1, f"reports rjaq 7.7.7, expected {label}")
    for kind in ("current", "historical"):
        fixture(kind, rows=[row, dict(row, sha256="b" * 64)])
        check(1, f"SHA-256 differs from the {label} release asset")
    for replacement in ("", "<!-- release-benchmark: current -->\n" * 2):
        fixture()
        report.write_text(report.read_text().replace("<!-- release-benchmark: current -->\n", replacement))
        check(1, "needs one marked release log")
    fixture("historical", newer, newer, "b" * 64)
    for doc in docs:
        doc.write_text(doc.read_text() + f"\n### Source\n\n{label} (source)\n")
    valid_legacy()
    # A source build can share the release version and have its own binary.
    source_table = ("\n## Source build\n\n| Role | Version | Executable SHA-256 |\n|---|---|---|\n"
                    f"| `rjaq` | {version} | `{'b' * 64}` |\n")
    report.write_text(text + source_table)
    valid_legacy()
    report.write_text(text.replace(digest, "missing") + source_table.replace("b" * 64, digest))
    check(1, f"needs one release asset digest for {label}")
def check_portable_doc_paths():
    import doc_pairs as docs
    import json
    import tempfile
    from pathlib import Path, PureWindowsPath, PurePosixPath
    from unittest.mock import patch

    en = "docs/nested/guide.md"
    zh = "docs/nested/guide.zh-CN.md"
    files = ["guide.md", "guide.zh-CN.md"]

    def expect_error(action, message):
        try:
            action()
        except ValueError as exc:
            assert message in str(exc), str(exc)
        else:
            raise AssertionError(f"Expected {message}")

    with tempfile.TemporaryDirectory() as tmp:
        inventory = Path(tmp) / "inventory.json"
        inventory.write_text(
            json.dumps({"required": [en], "pending": {}}),
            encoding="utf-8",
        )

        for style in (PureWindowsPath, PurePosixPath):
            root = str(style("docs/nested"))

            def discover(names):
                with patch.object(docs, "INVENTORY", inventory), \
                     patch.object(docs, "Path", style), \
                     patch.object(docs, "sections", return_value=()), \
                     patch.object(docs.os, "walk",
                                  return_value=[(root, [], names)]):
                    return docs.discover(False)

            pages, pairs = discover(files)
            assert set(pages) == {en, zh}
            assert pairs[en] == zh
            assert pairs[zh] == en

            expect_error(
                lambda: discover(["guide.md"]),
                "Missing required documentation pair",
            )
            expect_error(
                lambda: discover(files + ["extra.md", "extra.zh-CN.md"]),
                "Unclassified pair",
            )

            images = {
                "docs/nested/chart.png",
                "docs/nested/chart.zh-CN.png",
            }

            class ImagePath(style):
                def exists(self):
                    return self.as_posix() in images

                def resolve(self):
                    return style("/checkout") / self

                @classmethod
                def cwd(cls):
                    return style("/checkout")

            with patch.object(docs, "Path", ImagePath):
                expected = "docs/nested/chart.png"
                assert docs.resolve(
                    en, "chart.png", "chart", pairs, {}
                )[0] == expected
                assert docs.resolve(
                    zh, "chart.zh-CN.png", "chart", pairs, {}
                )[0] == expected

    print("Portable documentation path checks passed")


def dispatch(tests, steps):
    steps = tuple(steps)
    # ci_checks is this entry point. doc_review_checks is imported above.
    # CI runs release_checks in its own step.
    separate = {"ci_checks.py", "doc_review_checks.py", "release_checks.py"}
    inventory = {path.name for path in tests.glob("*_checks.py") if path.is_file()}
    counts = Counter(step for step in steps if isinstance(step, str))
    for name in counts:
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or name != path.as_posix():
            raise SystemExit(f"expected a relative suite name without aliases: {name}")
    problems = []
    for reason, names in (
        ("unregistered", inventory - separate - counts.keys()),
        ("missing", [name for name in counts if not (tests / name).is_file()]),
        ("duplicate", [name for name in counts if counts[name] > 1]),
        ("excluded", separate & counts.keys()),
    ):
        if names:
            problems.append(f"{reason} suites: {', '.join(sorted(names))}")
    if problems:
        raise SystemExit("\n".join(problems))

    for step in steps:
        if isinstance(step, str):
            print(f"Running tests/{step}", flush=True)
            subprocess.run([sys.executable, tests / step], check=True)
        else:
            step()


def offline_steps(work):
    def check_inputs():
        for directory in ("src", "scripts", "docs", "Formula", ".github", "examples", "tests", "proofs", "specs", "paper"):
            shutil.copytree(ROOT / directory, work / directory, ignore=shutil.ignore_patterns("__pycache__"))
        for path in [*ROOT.glob("*.md"), *ROOT.glob("*.i18n.json"), ROOT / "LICENSE", ROOT / "BUILD.bazel"]:
            shutil.copy(path, work)

        def check(code, diagnostic):
            run = subprocess.run(["./scripts/ci.sh", "check"], cwd=work, text=True, capture_output=True)
            log = run.stdout + run.stderr
            if run.returncode != code or diagnostic not in log:
                raise AssertionError(f"expected {code} and {diagnostic!r}, got {run.returncode}\n{log}")
            return log

        log = check(0, "Benchmark charts are up to date")
        if "Rattle production contracts" not in log:
            raise AssertionError("ci.sh check skipped the contract inventory")
        if "Semantic candidates" not in log or "Verified semantic" in log:
            raise AssertionError("check must report candidates only")
        if log.count("Printed candidates for ") != 4 or "Verified printed" in log:
            raise AssertionError("check must report four separate printed candidate counts")
        if "Paper evidence, tables and figures match" not in log:
            raise AssertionError("ci.sh check skipped paper validation")
        rules = work / "scripts/semantic-rules.json"
        rules.unlink()
        check(1, "semantic-rules.json")
        shutil.copy(ROOT / "scripts/semantic-rules.json", rules)
        cursor = work / "src/cursor.rt"
        original = cursor.read_text(encoding="utf-8")
        # A tautology leaves the source totals and the clause name unchanged.
        cursor.write_text(original.replace("result ≤ end", "result ≤ result", 1), encoding="utf-8")
        check(1, "Rattle contract mismatch")
        cursor.write_text(original, encoding="utf-8")
        if "Documentation length by locale" not in log:
            raise AssertionError("ci.sh check skipped the length report")
        register = work / "scripts/doc-pages.json"
        inventory = json.loads(register.read_text())
        # Exercise a real over-limit pair without invalidating its translation records.
        limits = inventory["line_limits"]
        size = sum(bool(line.strip()) for line in (work / "README.md").read_bytes().decode("utf-8").split("\n"))
        limits["README.md"] = size - 1
        register.write_text(json.dumps(inventory))
        check(1, f"README.md (en) has {size} nonblank lines (limit {size - 1}, 1 over)")
        limits["README.md"] = False
        register.write_text(json.dumps(inventory))
        check(1, "README.md needs a positive integer")
        shutil.copy(ROOT / "scripts/doc-pages.json", register)
        main = work / "src/main.rt"
        source = main.read_text()
        main.write_text(source.replace("#![dialect(Rattle)]", "// missing dialect"))
        check(1, "src/main.rt must declare")
        main.write_text(source)
        for stem in ("README", "docs/roadmap", "CONTRIBUTING", "CHANGELOG", "docs/release-ci"):
            translated = work / (stem + ".zh-CN.md")
            translated.write_text(translated.read_text() + "\n999999\n")
            check(1, f"Mismatch in {stem}")
            shutil.copy(ROOT / translated.relative_to(work), translated)
        for name in ("THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.zh-CN.md"):
            (work / name).unlink()
            check(1, name)
            shutil.copy(ROOT / name, work / name)
        notices = work / "THIRD_PARTY_NOTICES.zh-CN.md"
        original = notices.read_text()
        notices.write_text(original.replace("Anthropic PBC", "Example", 1))
        check(1, "Rattle attribution")
        quote = "> This product includes software developed at Anthropic PBC."
        notices.write_text(original.replace(quote, f" > <!--\n{quote}\n > -->"))
        check(1, "Rattle attribution")
        notices.write_text(original.replace(quote, "") + f"\n{quote}\n")
        check(1, "Rattle attribution")
        notices.write_text(original.replace("(THIRD_PARTY_NOTICES.md)", "(THIRD_PARTY_NOTICES.zh-CN.md)"))
        check(1, "must switch to THIRD_PARTY_NOTICES.md")
        notices.write_text(original)
        home = work / "README.zh-CN.md"
        original = home.read_text()
        home.write_text(original.replace("THIRD_PARTY_NOTICES.zh-CN.md", "THIRD_PARTY_NOTICES.md"))
        check(1, "must link to THIRD_PARTY_NOTICES.zh-CN.md")
        home.write_text(original)
        changelog = work / "CHANGELOG.zh-CN.md"
        original = changelog.read_text()
        changelog.write_text(re.sub(r"/releases/tag/v[\d.]+", "/releases/tag/v999.0.0", original, count=1))
        check(1, "Mismatch in CHANGELOG release headings")
        changelog.write_text(original)
        check_inventory(work, check)
        check_community(work, check)
        check_readme_reviews(work, check)
        check_pages(work, check)
        check_compatibility(work, check)
        check_benchmarks(work, check)
        check_standalone_suites(work)
        check_compiler_mismatch(work)

    def replay_failures():
        check_differential_failure(work)
        check_limit_replays(work)
        check_planner_failure(work)

    def check_demo():
        subprocess.run([sys.executable, "scripts/readme_demo.py", "--check"], cwd=ROOT, check=True)

    # Only explicitly named files run. Keep in-process checks in their original order.
    return (
        "merge_queue_checks.py", "dispatch_checks.py",
        check_core_timings, check_portable_doc_paths, check_maintainer_commands, check_jq_policy, check_release_runbook,
        "planner_checks.py", "semantics_checks.py", "build_comparison_checks.py", "changelog_loss_checks.py",
        check_floating_answers,
        "jq_compatibility_checks.py",
        "stable_checks.py", "stable_evidence_checks.py", "stable_report_checks.py",
        "latency_trials_checks.py", "benchmark_guard_checks.py", "refresh_peers_checks.py",
        "benchmark_release_checks.py", "benchmark_snapshot_checks.py", "paper_checks.py",
        "changelog_merge_checks.py",
        "benchmark_history_checks.py", "benchmark_sections_checks.py", "doc_lengths_checks.py",
        "contract_checks.py", "semantic_coverage_checks.py", "printed_rules_checks.py",
        "retention_checks.py", "peer_build_checks.py", "verify_checks.py",
        check_inputs, "native_checks.py", "native_loss_checks.py", replay_failures, check_demo,
        "release_branch_checks.py", "release_ci_checks.py", "release_bench_checks.py",
        "upgrade_checks.py", "bench_ai.py", "bench_queries.py", "survey_checks.py",
        "jsonl_first_result_checks.py", "streaming_paths.py", "upstream/test_log.py",
    )


def main():
    with tempfile.TemporaryDirectory(prefix="rjaq-checks-") as tmp:
        dispatch(ROOT / "tests", offline_steps(Path(tmp)))
    print("Checked release evidence, rejected broken fixtures and replayed differential and planner failures")


if __name__ == "__main__":
    main()
