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


def check_community(work, check):
    for stem in ("CODE_OF_CONDUCT", "SECURITY", ".github/PULL_REQUEST_TEMPLATE"):
        for suffix in (".md", ".zh-CN.md"):
            name = stem + suffix
            (work / name).unlink()
            check(1, name)
            shutil.copy(ROOT / name, work / name)

    for name, old, new in (
        ("CODE_OF_CONDUCT.zh-CN.md", "[English](CODE_OF_CONDUCT.md)", "<!-- [English](CODE_OF_CONDUCT.md) -->"),
        (".github/PULL_REQUEST_TEMPLATE.md", "/blob/main/.github/", "/pull/"),
        (".github/PULL_REQUEST_TEMPLATE.zh-CN.md", "SECURITY.zh-CN.md", "SECURITY.md"),
        ("SECURITY.md", "/security/advisories/new", "/issues/new"),
        ("SECURITY.zh-CN.md", "/security/advisories/new", "/issues/new"),
        (".github/ISSUE_TEMPLATE/config.yml", "/security/advisories/new", "/issues/new"),
        (".github/ISSUE_TEMPLATE/bug.yml", "SECURITY.zh-CN.md", "SECURITY.md"),
    ):
        page = work / name
        original = page.read_text()
        page.write_text(original.replace(old, new))
        check(1, name)
        page.write_text(original)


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

    def fixture(kind="current", cli=version, package=version, asset=digest, rows=None):
        report.write_text(re.sub(r"release-benchmark: (current|historical)", "release-benchmark: " + kind, text))
        for doc, suffix in zip(docs, ("", ".zh-CN")):
            doc.write_text(f"# rjaq\n\n{comparison} 7.00 MiB, 3.00 ms, 4.00 MiB\n\n"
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
        doc.write_text(f"# rjaq\n\n{comparison} 3.00 ms\n")
    check(0, ok)
    for doc in docs:
        doc.write_text(doc.read_text().replace("3.00 ms", "99.00 ms"))
    check(1, "benchmark figures do not match a single")
    # The complete comparison remains verifiable without any homepage charts.
    for doc in docs:
        doc.write_text("# rjaq\n")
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
        for directory in ("src", "scripts", "docs", "Formula", ".github"):
            shutil.copytree(ROOT / directory, work / directory, ignore=shutil.ignore_patterns("__pycache__"))
        for stem in ("README", "CONTRIBUTING", "CHANGELOG", "CODE_OF_CONDUCT", "SECURITY"):
            for suffix in (".md", ".zh-CN.md"):
                shutil.copy(ROOT / (stem + suffix), work)

        def check(code, diagnostic):
            run = subprocess.run(["./scripts/ci.sh", "check"], cwd=work, text=True, capture_output=True)
            log = run.stdout + run.stderr
            if run.returncode != code or diagnostic not in log:
                raise AssertionError(f"expected {code} and {diagnostic!r}, got {run.returncode}\n{log}")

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
        check_community(work, check)
        check_benchmarks(work, check)
        check_standalone_suites(work)
        check_compiler_mismatch(work)
        check_differential_failure(work)
        check_limit_replays(work)
        check_planner_failure(work)
    for suite in ("release_branch_checks", "release_ci_checks", "release_bench_checks",
                  "upgrade_checks", "bench_ai", "bench_queries", "streaming_paths", "upstream/test_log"):
        print(f"Running tests/{suite}.py", flush=True)
        subprocess.run([sys.executable, ROOT / f"tests/{suite}.py"], check=True)
    print("Checked release evidence, rejected broken fixtures and replayed differential and planner failures")


if __name__ == "__main__":
    subprocess.run([sys.executable, ROOT / "tests/merge_queue_checks.py"], check=True)
    main()
