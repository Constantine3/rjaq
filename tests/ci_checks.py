"""Exercise the PR job in an isolated tree with deliberately broken inputs."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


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


def check_benchmarks(work, check):
    """Start every mutation from a small, valid release comparison."""
    report = work / "docs/ai-benchmarks.md"
    text = report.read_text()
    version = re.search(r"^\| Workload \| rjaq ([0-9.]+) \|", text, re.M)[1]
    digest = "a" * 64
    text = re.sub(r"^\| `rjaq` \| [^ |]+ \| `[0-9a-f]{64}` \|$",
                  f"| `rjaq` | {version} | `{digest}` |", text, flags=re.M)
    report.write_text(text)
    source = work / "src/main.rt"
    original = source.read_text()
    formula = work / "Formula/rjaq.rb"
    log = work / f"docs/benchmarks/v{version}.jsonl"
    docs = [work / name for name in ("README.md", "README.zh-CN.md")]
    baseline = [doc.read_text() for doc in docs]
    label = f"rjaq {version}"
    link = f"[{label}](docs/benchmarks/v{version}.jsonl)"
    row = dict(program="rjaq", version=label, sha256=digest, samples=[[1, 2]])
    controls = [dict(row, program=role, version="other", sha256="b" * 64)
                for role in ("before", "jq", "jaq")]

    def fixture(kind="current", cli=version, package=version, asset=digest, rows=None):
        for doc, content in zip(docs, baseline):
            doc.write_text(re.sub(r"release-benchmark: (current|historical)", "release-benchmark: " + kind, content))
        source.write_text(re.sub(r'println!\("rjaq [0-9.]+"\)', f'println!("rjaq {cli}")', original))
        formula.write_text(f'  version "{package}"\n  sha256 "{asset}"\n')
        log.write_text("".join(json.dumps(r) + "\n" for r in controls + ([row] if rows is None else rows)))

    ok = "Benchmark charts are up to date"
    newer = "999.0.0"
    fixture("historical", newer, newer, "b" * 64)
    check(0, ok)
    fixture()
    check(0, ok)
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
            doc.write_text(label + "\n" + doc.read_text().replace(link, link.replace(label, "rjaq 7.7.7")))
        check(1, f"{targets[0].name} labels")
    fixture()
    for doc in docs:
        # A matching source label even inside the marked section cannot rescue a stale label.
        doc.write_text(doc.read_text().replace(link, link.replace(label, "rjaq 7.7.7") + f" {label} (source)"))
    check(1, f"as rjaq 7.7.7, stable table reports {label}")
    fixture()
    for doc in docs:
        doc.write_text(doc.read_text().replace(link, f"[{label}](docs/benchmarks/v7.7.7.jsonl)"))
    check(1, "README.md links docs/benchmarks/v7.7.7.jsonl")
    fixture()
    log.unlink()
    check(1, f"Missing sample log docs/benchmarks/v{version}.jsonl")
    fixture(rows=[])
    check(1, f"no measurements for {label}")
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
    fixture()
    docs[1].write_text(docs[1].read_text().replace("release-benchmark: current", "release-benchmark: historical"))
    check(1, "README.md and README.zh-CN.md disagree")
    fixture()
    docs[0].write_text(docs[0].read_text().replace("release-benchmark: current", "no marker"))
    check(1, "README.md needs one marked release summary")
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
    with tempfile.TemporaryDirectory(prefix="rjaq-checks-") as tmp:
        work = Path(tmp)
        for directory in ("src", "scripts", "docs", "Formula"):
            shutil.copytree(ROOT / directory, work / directory, ignore=shutil.ignore_patterns("__pycache__"))
        for stem in ("README", "CONTRIBUTING", "CHANGELOG"):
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
        for stem in ("docs/roadmap", "CONTRIBUTING", "CHANGELOG"):
            translated = work / (stem + ".zh-CN.md")
            translated.write_text(translated.read_text() + "\n999999\n")
            check(1, f"Mismatch in {stem}")
            shutil.copy(ROOT / translated.relative_to(work), translated)
        changelog = work / "CHANGELOG.zh-CN.md"
        original = changelog.read_text()
        changelog.write_text(re.sub(r"/releases/tag/v[\d.]+", "/releases/tag/v999.0.0", original, count=1))
        check(1, "Mismatch in CHANGELOG release headings")
        changelog.write_text(original)
        check_benchmarks(work, check)
        check_compiler_mismatch(work)
        check_differential_failure(work)
        check_planner_failure(work)
        subprocess.run([sys.executable, ROOT / "tests/upgrade_checks.py"], check=True)
    print("Checked release evidence, rejected broken fixtures and replayed differential and planner failures")


if __name__ == "__main__":
    main()
