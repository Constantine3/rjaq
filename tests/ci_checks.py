"""Exercise the PR job in an isolated tree with deliberately broken inputs."""

import argparse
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

from filters import check_floating
from planner import check_group_limit, group_limit_cases

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from doc_pairs import anchors, link_targets, sections, visible_text


def check_maintainer_commands():
    # Required commands must remain visible in the maintainer guide.
    def commands(path):
        return {line for section in sections(path) for block in section.examples
                if block[0] == "sh" for line in block[1:]}

    required = ('python3 scripts/release.py verify "$tag"', "python3 scripts/check-dialect.py")
    for name in ("AGENTS.md",):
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
    # The policy and the known gaps must be visible in both reader languages.
    policy, findings = "jq-compatibility-policy", "what-the-audit-found"
    for suffix in ("", ".zh-CN"):
        for name in ("README", "AGENTS", "CONTRIBUTING", "docs/guide", "docs/scripting",
                     "docs/development", "docs/roadmap", "docs/semantics",
                     "docs/releasing", "docs/release-ci"):
            if suffix and name not in ("README", "docs/guide"):
                continue
            path = ROOT / f"{name}{suffix}.md"
            target = ("docs/" if path.parent == ROOT else "") + "compatibility.md#"
            prose = visible_text("".join(item.prose for item in sections(path)))
            links = {url for kind, label, url in link_targets(prose) if not kind and label.strip()}
            if target + policy not in links:
                raise AssertionError(f"{path.name} must link to {target + policy}")
            if name in ("README", "AGENTS") and not any(
                    "100%" in line and "jq" in line for line in prose.splitlines()):
                raise AssertionError(f"{path.name} must state the 100% jq compatibility requirement")
            bugs = target + "upstream-bugs"
            if bugs not in links:
                raise AssertionError(f"{path.name} must link to {bugs}")
            if name == "README" and target + findings not in links:
                raise AssertionError(f"{path.name} must also link to the known differences")


def check_release_runbook():
    # External bookmarks in both guides must still reach the release runbook.
    docs = ROOT / "docs"
    for suffix, fragment in (("", "linux-release-rehearsal"), (".zh-CN", "linux-发布演练")):
        guide = docs / f"guide{suffix}.md"
        runbook = docs / "releasing.md"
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
        ci = docs / "release-ci.md"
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


def check_documents(work, check):
    """Guard the two translations and all local targets without paragraph digests."""
    for name in ("README.md", "README.zh-CN.md", "docs/guide.md", "docs/guide.zh-CN.md",
                 "AGENTS.md", "docs/compatibility.md"):
        page = work / name
        data = page.read_bytes()
        page.unlink()
        check(1, "Documentation inventory mismatch")
        page.write_bytes(data)
    extra = work / "docs/development.zh-CN.md"
    extra.write_text("# Unsupported translation\n")
    check(1, "Documentation inventory mismatch")
    extra.unlink()

    def reject(path, old, new, diagnostic):
        original = path.read_text()
        if old not in original:
            raise AssertionError(f"{path} no longer exercises {old!r}")
        path.write_text(original.replace(old, new, 1))
        check(1, diagnostic)
        path.write_text(original)

    for name, target in (("README.zh-CN.md", "docs/guide"), ("docs/guide.zh-CN.md", "../README")):
        page = work / name
        reject(page, target + ".zh-CN.md", target + ".md", "must link to")
        source = page.read_text()
        example = re.search(r'(?m)^```[^\n]*\n([^\n]+)', source)
        reject(page, example[0], example[0] + " --invalid-example", "commands and examples")
        reject(page, "[English](", "[Other](", "must link to")
    reject(work / "README.zh-CN.md", "#upstream-bugs", "#unknown-section", "broken section link")
    reject(work / "docs/guide.zh-CN.md", "#upstream-bugs", "#jq-compatibility-policy", "Mismatch in docs/guide")
    reject(work / "docs/development.md", "(guide.md", "(deleted.md", "deleted.md")
    reject(work / "THIRD_PARTY_NOTICES.md", "Copyright 2026 Anthropic PBC", "missing", "Rattle attribution")
    template = work / ".github/PULL_REQUEST_TEMPLATE.md"
    reject(template, "Use English only", "Use either language", "English")
    reject(template, "/main/SECURITY.md", "/main/missing.md", "missing.md")
    security = work / "SECURITY.md"
    reject(security, "/security/advisories/new", "/issues/new", "must link")
    for name in ("bug", "feature", "performance", "compatibility"):
        path = work / f".github/ISSUE_TEMPLATE/{name}.yml"
        reject(path, "Use English only", "Skip language rule", "English")
        reject(path, "/main/SECURITY.md", "/main/deleted.md", "SECURITY")
    for name, target in (("feature", "roadmap"), ("compatibility", "compatibility")):
        reject(work / f".github/ISSUE_TEMPLATE/{name}.yml", f"/docs/{target}.md",
               "/docs/missing.md", f"/docs/{target}.md")


def check_portable_doc_paths():
    from doc_pairs import resolve
    for target in ("../outside", "..%2Foutside", "docs/guide.md#missing-section"):
        try:
            resolve("README.md", target, "guide", {}, {"docs/guide.md": {}})
        except ValueError:
            continue
        raise AssertionError(f"accepted bad target {target}")
def check_standalone_suites(work):
    """Record the actual --no-build invocations without a compiler or reference programs."""
    expected = [f"tests/{name}.py" for name in (
        "cli", "flags", "agent_cli", "streaming", "jq_compatibility", "spill", "codecs",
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
                if not hosted and commands[0].startswith("ci"):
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
        target = "ai-benchmarks.md#stable-releases"
        return f"[{label}](docs/{target})"

    def fixture(kind="current", cli=version, package=version, asset=digest, rows=None):
        report.write_text(re.sub(r"release-benchmark: (current|historical)", "release-benchmark: " + kind, text))
        for doc in docs:
            doc.write_text(home(doc) + f"{comparison(doc)} 7.00 MiB, 3.00 ms, 4.00 MiB\n\n"
                           "![chart](docs/public-benchmarks.svg)\n")
        source.write_text(re.sub(r'println!\("rjaq [0-9.]+"\)', f'println!("rjaq {cli}")', original))
        formula.write_text(f'  version "{package}"\n  sha256 "{asset}"\n')
        log.write_text("".join(json.dumps(r) + "\n" for r in controls + ([row] if rows is None else rows)))

    check(0, "Benchmark charts are up to date")
    archived = log.read_text()
    log.write_text("".join(line for line in archived.splitlines(True) if json.loads(line)["program"] != "jq"))
    check(1, "Restore the original")
    log.write_text(archived)
    changed = ("scripts/benchmark_charts.py", "docs/public-benchmarks.svg")
    for name in changed:
        path = work / name
        path.write_text(path.read_text().replace("Public agent data", "Changed title"))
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
    chart = work / "docs/budget-benchmarks.svg"
    original_chart = chart.read_text()
    chart.write_text("out of date")
    check(1, "Regenerate docs/budget-benchmarks.svg")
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
    docs[1].write_text(docs[1].read_text().replace("public-benchmarks.svg", "unknown-benchmarks.svg"))
    check(1, "README.zh-CN.md has an invalid chart")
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

def dispatch(tests, steps):
    steps = tuple(steps)
    # ci_checks is this entry point.
    # Full CI runs release_checks after this dispatcher.
    separate = {"ci_checks.py", "release_checks.py"}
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
        for directory in ("src", "scripts", "docs", "Formula", ".github", "examples", "tests", "proofs", "specs"):
            shutil.copytree(ROOT / directory, work / directory, ignore=shutil.ignore_patterns("__pycache__"))
        for path in [*ROOT.glob("*.md"), ROOT / "LICENSE", ROOT / "BUILD.bazel"]:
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
        # Exercise a real over-limit reader page.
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
        check_documents(work, check)
        check_benchmarks(work, check)
        check_standalone_suites(work)
        check_compiler_mismatch(work)

    def replay_failures():
        check_differential_failure(work)
        check_limit_replays(work)
        check_planner_failure(work)

    # Only explicitly named files run. Keep in-process checks in their original order.
    return (
        "merge_queue_checks.py", "dispatch_checks.py",
        check_core_timings, check_portable_doc_paths, check_product,
        "planner_checks.py", "semantics_checks.py", "build_comparison_checks.py", "changelog_loss_checks.py",
        check_floating_answers,
        "jq_compatibility_checks.py",
        "stable_checks.py", "stable_evidence_checks.py", "stable_report_checks.py",
        "latency_trials_checks.py", "benchmark_guard_checks.py", "refresh_peers_checks.py",
        "benchmark_release_checks.py", "benchmark_snapshot_checks.py",
        "changelog_merge_checks.py",
        "benchmark_history_checks.py", "benchmark_sections_checks.py", "doc_lengths_checks.py",
        "contract_checks.py", "semantic_coverage_checks.py", "printed_rules_checks.py",
        "retention_checks.py", "peer_build_checks.py", "verify_checks.py",
        check_inputs, "native_checks.py", "native_loss_checks.py", replay_failures,
        "release_branch_checks.py", "release_ci_checks.py", "release_bench_checks.py",
        "upgrade_checks.py", "bench_ai.py", "bench_queries.py", "survey_checks.py",
        "jsonl_first_result_checks.py", "streaming_paths.py", "upstream/test_log.py",
    )


def tools_changed(event, root=ROOT):
    # contract_delta.py validates the event and first parent in the preceding
    # step. Count both sides of a rename, including deletions out of scripts/.
    if event not in ("pull_request", "push"):
        return True
    return bool(subprocess.check_output([
        "git", "diff", "--name-only", "-z", "--no-renames", "--no-ext-diff", "HEAD^1", "HEAD", "--",
        ".github", ".bazel*", "*.bazel*", "scripts", ":(exclude)scripts/contract-baseline.tsv",
        "tests/*_checks.py", "tests/upgrade*.py", "tests/bench*.py", "tests/discovery.py",
        "tests/streaming_paths.py", "tests/upstream", "tests/native.py", "tests/semantic_*.py",
        "tests/jq_compatibility.py", "tests/jq_source.py",
    ], cwd=root))


def check_product():
    check_maintainer_commands()
    check_jq_policy()
    check_release_runbook()
    subprocess.run([sys.executable, "scripts/readme_demo.py", "--check"], cwd=ROOT, check=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--product", action="store_true", help="check the published examples and policy")
    mode.add_argument("--ci", action="store_true", help="select suites for the checked GitHub event")
    args = parser.parse_args(argv)
    if args.product or (args.ci and not tools_changed(os.environ.get("GITHUB_EVENT_NAME"))):
        check_product()
        print("Checked product documentation and examples. No tooling fixtures requested.")
        return
    verify_gnu_time()
    with tempfile.TemporaryDirectory(prefix="rjaq-checks-") as tmp:
        dispatch(ROOT / "tests", offline_steps(Path(tmp)))
    print("Checked release evidence, rejected broken fixtures and replayed differential and planner failures")
    if args.ci:
        subprocess.run([sys.executable, ROOT / "tests/release_checks.py"], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
