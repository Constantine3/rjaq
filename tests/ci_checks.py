"""Exercise the PR job in an isolated tree with deliberately broken inputs."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch

from filters import check_floating
from planner import check_group_limit, group_limit_cases

ROOT = Path(__file__).resolve().parents[1]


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
        guide = work / "docs/guide.zh-CN.md"
        migrating = name in inventory["pending"]
        if migrating:
            del inventory["pending"][name]
            inventory["required"].append(name)
            register.write_text(json.dumps(inventory))
            base = "https://github.com/Constantine3/rjaq/blob/main/.github/" if name.startswith(".github/") else ""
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
                check(1, f"must link to {zh.relative_to(work)}")
                guide.write_text(guide.read_text().replace(name, str(zh.relative_to(work))))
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
    for home, target in zip(homes, ("build%20notes.md#build-it-1", "build%20notes.zh-CN.md#%E6%9E%84%E5%BB%BA-1")):
        home.write_text(home.read_text() + f"\n[Build](docs/moved/{target}) [First](docs/moved/{target[:-2]})\n")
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
    check(0, "Benchmark charts are up to date")
    for target in ("SECURITY.md#absent", "docs/absent.md", "SECURITY.md#security-policy"):
        if "SECURITY.md" not in inventory["pending"] and target.startswith("SECURITY.md"):
            continue
        for home, original in zip(homes, saved):
            home.write_text(original + f"\n[Report]({main}{target})\n")
        if target.endswith("#security-policy"):
            check(0, "Benchmark charts are up to date")
        else:
            check(1, f"README.md -> {main}{target}")
    for home, original in zip(homes, saved):
        home.write_text(original)

    guide = docs / "guide.md"
    originals = {page: page.read_text() for page in (guide, docs / "guide.zh-CN.md")}
    for page, original in originals.items():
        assert "blob/v0.14.0/docs/guide" in original
        page.write_text(original.replace("blob/v0.14.0/docs/guide", "blob/v0.14.0/docs/scripting"))
    check(1, "is not a checked archive target")
    for page, original in originals.items():
        page.write_text(original)
    reject(docs / "ai-benchmarks.md", "#scale-with-the-number-of-groups", "#missing-archive-section",
           "is not a checked archive target")
    switch = "[简体中文](guide.zh-CN.md)"
    reject(guide, switch, "[简体中文]<!-- note -->(guide.zh-CN.md)", "must switch to docs/guide.zh-CN.md")
    reject(guide, switch, "[简体中文](guide.zh-CN.<!--note-->md)", "docs/guide.md -> guide.zh-CN.")
    for home, switch in zip(homes, ("[简体中文](README.zh-CN.md)", "[English](README.md)")):
        for hidden in (f"<!-- {switch} -->", f"<!--\n{switch}\n-->", "\\" + switch):
            reject(home, switch, hidden, f"{home.name} must switch to")
        original = home.read_text()
        home.write_text(original.replace(switch, "\\\\" + switch, 1))
        check(0, "Benchmark charts are up to date")
        home.write_text(original)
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
    moved.rename(docs / "archive")
    check(1, "Missing required documentation pair: docs/moved/build notes.md")
    inventory["required"][-1] = "docs/archive/build notes.md"
    register.write_text(json.dumps(inventory))
    check(0, "Benchmark charts are up to date")
    (docs / "archive").rename(moved)
    inventory["required"][-1] = "docs/moved/build notes.md"
    register.write_text(json.dumps(inventory))
    for doc in (en, zh):
        doc.write_text(doc.read_text() + "\n[Moved]( ../missing.md )\n")
    check(1, "build notes.md -> ../missing.md")
    zh.unlink()
    check(1, "build notes.md and docs/moved/build notes.zh-CN.md")
    en.unlink()
    moved.rmdir()
    shutil.copy(ROOT / "scripts/doc-pages.json", register)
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
        "cli", "flags", "agent_cli", "streaming", "spill", "repl", "codecs",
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
    for target in ("compiler.tar.zst", ".rattle/rattle/build/rattle"):
        run = subprocess.run(["./scripts/ci.sh", "core"], cwd=work, env=env, text=True, capture_output=True)
        if run.returncode != 1 or f"{target}: FAILED" not in run.stdout or marker.read_text() != "unchanged":
            raise AssertionError(run)
        if target == "compiler.tar.zst":
            if compiler.exists():
                raise AssertionError("installed an unverified compiler")
            compiler.write_bytes(b"corrupt")
            compiler.chmod(0o755)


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


def replay_failure(program, output, report, modes=("ordinary", "optimized")):
    data = (output / "input.jsonl").read_bytes()
    if not data:
        raise AssertionError("missing comparison input")
    for mode in modes:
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


def check_limit_replays(work):
    program = work / "group count"
    program.write_text("#!/bin/sh\nprintf '2\\n'\n")
    program.chmod(0o755)
    compact = list(group_limit_cases("compact", ["-c"]))
    structured = list(group_limit_cases("json", ["--json-errors", "-ce"]))
    if len(compact) != 12 or len(structured) != 12:
        raise AssertionError("missing direct group-limit checks")
    check_group_limit(program, work / "success", *compact[0])
    if (work / "success").exists():
        raise AssertionError("successful checks should not create a report")

    program.write_text("#!/bin/sh\nprintf '99\\n'\nprintf 'unexpected\\n' >&2\nexit 9\n")
    for cases in (compact, structured):
        for option in ("--max-group-bytes", "--max-groups"):
            case, data, expected = next(row for row in cases if option in row[0]["direct"])
            output = work / "limit replays" / case["case"]
            try:
                check_group_limit(program, output, case, data, expected)
            except AssertionError as error:
                if str(output) not in str(error):
                    raise
            else:
                raise AssertionError("missed a group-limit mismatch")
            report = json.loads((output / "failure.json").read_text())
            if ("ordinary" in report or "optimized" in report or report["direct"] != case["direct"]
                    or report["program"] != str(program) or (output / "input.jsonl").read_bytes() != data
                    or (report["expected_status"], (output / "expected.stdout").read_bytes(),
                        (output / "expected.stderr").read_bytes()) != expected):
                raise AssertionError(report)
            replay_failure(report["program"], output, report, ("direct",))

    output = work / "timed out"
    timeout = subprocess.TimeoutExpired("group count", 30, output=b"partial", stderr=b"waiting")
    with patch("subprocess.run", side_effect=timeout):
        try:
            check_group_limit(program, output, *compact[1])
        except AssertionError:
            pass
        else:
            raise AssertionError("missed a group-limit timeout")
    report = json.loads((output / "failure.json").read_text())
    if (report["direct_status"] is not None or report["direct_error"] != str(timeout)
            or (output / "direct.stdout").read_bytes() != b"partial"
            or (output / "direct.stderr").read_bytes() != b"waiting"):
        raise AssertionError(report)


def check_benchmarks(work, check):
    """Start every mutation from a small, valid release comparison."""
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
    comparison = f"[{label}](docs/ai-benchmarks.md#stable-releases)"
    docs = [work / name for name in ("README.md", "README.zh-CN.md")]
    row = dict(program="rjaq", version=label, sha256=digest, bytes=7 * 2**20,
               samples=[[5, 2], [1, 6], [3, 4]])
    controls = [dict(row, program=role, version="other", sha256="b" * 64)
                for role in ("before", "jq", "jaq")]

    def home(doc):
        switch = "[English](README.md) | 简体中文" if doc == docs[1] else "English | [简体中文](README.zh-CN.md)"
        return f"# rjaq\n\n{switch}\n\n"

    def fixture(kind="current", cli=version, package=version, asset=digest, rows=None):
        report.write_text(re.sub(r"release-benchmark: (current|historical)", "release-benchmark: " + kind, text))
        for doc, suffix in zip(docs, ("", ".zh-CN")):
            doc.write_text(home(doc) + f"{comparison} 7.00 MiB, 3.00 ms, 4.00 MiB\n\n"
                           f"![chart](docs/public-benchmarks{suffix}.svg)\n")
        source.write_text(re.sub(r'println!\("rjaq [0-9.]+"\)', f'println!("rjaq {cli}")', original))
        formula.write_text(f'  version "{package}"\n  sha256 "{asset}"\n')
        log.write_text("".join(json.dumps(r) + "\n" for r in controls + ([row] if rows is None else rows)))

    ok = "Benchmark charts are up to date"
    newer = "999.0.0"
    fixture("historical", newer, newer, "b" * 64)
    check(0, ok)
    fixture()
    check(0, ok)
    # A text-only highlight is checked against the samples too.
    for doc in docs:
        doc.write_text(home(doc) + f"{comparison} 3.00 ms\n")
    check(0, ok)
    for doc in docs:
        doc.write_text(doc.read_text().replace("3.00 ms", "99.00 ms"))
    check(1, "benchmark figures do not match a single")
    # The complete comparison remains verifiable without any homepage charts.
    for doc, prose in zip(docs, ("A command-line query tool.", "命令行查询工具。")):
        doc.write_text(home(doc) + prose + "\n")
    check(0, ok)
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
            doc.write_text(doc.read_text().replace(comparison, comparison.replace(label, "rjaq 7.7.7")))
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
    check(0, ok)
    # A source build can share the release version and have its own binary.
    source_table = ("\n## Source build\n\n| Role | Version | Executable SHA-256 |\n|---|---|---|\n"
                    f"| `rjaq` | {version} | `{'b' * 64}` |\n")
    report.write_text(text + source_table)
    check(0, ok)
    report.write_text(text.replace(digest, "missing") + source_table.replace("b" * 64, digest))
    check(1, f"needs one release asset digest for {label}")


def main():
    subprocess.run([sys.executable, ROOT / "tests/planner_checks.py"], check=True)
    check_floating_answers()
    subprocess.run([sys.executable, ROOT / "tests/stable_checks.py"], check=True)
    with tempfile.TemporaryDirectory(prefix="rjaq-checks-") as tmp:
        work = Path(tmp)
        for directory in ("src", "scripts", "docs", "Formula", ".github", "examples", "tests", "proofs"):
            shutil.copytree(ROOT / directory, work / directory, ignore=shutil.ignore_patterns("__pycache__"))
        for path in [*ROOT.glob("*.md"), ROOT / "LICENSE", ROOT / "BUILD.bazel"]:
            shutil.copy(path, work)

        def check(code, diagnostic):
            run = subprocess.run(["./scripts/ci.sh", "check"], cwd=work, text=True, capture_output=True)
            log = run.stdout + run.stderr
            if run.returncode != code or diagnostic not in log:
                raise AssertionError(f"expected {code} and {diagnostic!r}, got {run.returncode}\n{log}")
            return log

        check(0, "Benchmark charts are up to date")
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
        changelog = work / "CHANGELOG.zh-CN.md"
        original = changelog.read_text()
        changelog.write_text(re.sub(r"/releases/tag/v[\d.]+", "/releases/tag/v999.0.0", original, count=1))
        check(1, "Mismatch in CHANGELOG release headings")
        changelog.write_text(original)
        check_inventory(work, check)
        check_pages(work, check)
        check_benchmarks(work, check)
        check_standalone_suites(work)
        check_compiler_mismatch(work)
        check_differential_failure(work)
        check_limit_replays(work)
        check_planner_failure(work)
    subprocess.run([sys.executable, "scripts/readme_demo.py", "--check"], cwd=ROOT, check=True)
    for suite in ("release_branch_checks", "release_ci_checks", "release_bench_checks",
                  "upgrade_checks", "bench_ai", "bench_queries", "streaming_paths", "upstream/test_log"):
        print(f"Running tests/{suite}.py", flush=True)
        subprocess.run([sys.executable, ROOT / f"tests/{suite}.py"], check=True)
    print("Checked release evidence, rejected broken fixtures and replayed differential and planner failures")


if __name__ == "__main__":
    subprocess.run([sys.executable, ROOT / "tests/merge_queue_checks.py"], check=True)
    main()
