"""Exercise the installed candidate against the pinned jaq integration tests."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import tempfile

import registry
from inventory import REV, expected_suites

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "out" / "upstream"
PACKAGES = ("jaq-core", "jaq-fmts", "jaq-json", "jaq-std")
MANUAL_DIGEST = "1480b39ddebcb941a7df3d10f61b6daa5e16f0d8b59f8eaf21d6b6a6da562b90"
SHELL_DIGEST = "2ad258b9167b0f393d60ae37d04f07399fcf4d9683ba46d97f1facd15b47bc18"

# Review these positions against the complete, digest-pinned corpora above.
# Numbers count manual blocks or NUL-separated shell snippets from one.
RETIRED_MANUAL = {442, 444, 445, 579}  # CBOR and XML
RETIRED_SHELL = {49, 50, 51, 52}  # XML
MANUAL_REPLAY = "8a55fc0ef2cec002405ddd396fbcea884436bc9580a45c408488140a6d37edd9"
SHELL_REPLAY = "b693bad66aa8c6bb4e46c6f704bbdee42aa4c44787678205cf9d37eb7831fb89"


def export(source, work):
    if source is None:
        source = OUT / "jaq.git"
        if not source.exists():
            subprocess.run(["git", "init", "-q", "--bare", source], check=True)
        if subprocess.run(["git", "-C", source, "cat-file", "-e", REV]).returncode:
            subprocess.run(["git", "-C", source, "fetch", "--depth=1",
                            "https://github.com/01mf02/jaq.git", REV], check=True)
    archive = subprocess.check_output(["git", "-C", source, "archive", REV])
    subprocess.run(["tar", "-x", "-C", work], input=archive, check=True)


def prepare(work):
    # Keep the original macros, functions constructing expected jaq_json::Val
    # instances and test bodies. Redirect the common filter invocation only.
    for package in PACKAGES:
        common = work / package / "tests/common"
        shutil.copy(HERE / "bridge.rs", common)
        path = common / "mod.rs"
        source = path.read_text()
        start = source.index("fn yields(")
        end = source.index("pub fn fail(")
        imports = source[:start]
        if imports.startswith("use jaq_json::"):
            imports = imports.replace("use jaq_json::{Error, Val, ValR};", "use jaq_json::Error;")
        path.write_text(imports + "mod bridge;\nuse bridge::yields;\n" + source[end:])

    # Build golden.rs alongside the core tests to use the existing serde_json
    # test dependency. The subprocess runs in jaq/ for its relative fixtures.
    golden = (work / "jaq/tests/golden.rs").read_text()
    (work / "jaq-core/tests/golden.rs").write_text(
        'use std::io;\n#[path = "common/bridge.rs"] mod bridge;\n'
        "use bridge::golden as golden_test;\n" + golden[golden.index("macro_rules! test"):]
    )

    formats = work / "jaq-fmts/tests"
    shutil.copy(HERE / "formats.rs", formats)
    filters = formats / "funs.rs"
    rows = filters.read_text().splitlines(keepends=True)
    removed = ("yields!(fromcbor1,", "yields!(fromcbor2,", "yields!(tocbor,")
    if any(sum(line.startswith(prefix) for line in rows) != 1 for prefix in removed):
        raise RuntimeError("unexpected pinned format filter tests")
    filters.write_text("".join(line for line in rows if not line.startswith(removed)))


def unit_cases(work):
    # Compile the pinned input tables as Rust. The adapters translate private
    # API observations to CLI checks. They are reported as supplemental probes.
    formats = work / "jaq-fmts/tests"
    shutil.copy(HERE / "unit_formats.rs", formats)
    source = (work / "jaq-fmts/src/read/logfmt.rs").read_text()
    (formats / "read_logfmt.inc").write_text(source[source.index("mod tests {"):])
    source = (work / "jaq-fmts/src/write/logfmt.rs").read_text()
    tests = source[source.index("#[test]"):source.rindex("}")]
    (formats / "write_logfmt.inc").write_text(tests)
    source = (work / "jaq-fmts/src/write/yaml.rs").read_text()
    tests = source[source.index("#[test]"):source.index("/// Write a value as YAML document")]
    (formats / "write_yaml.inc").write_text(tests)

    probes = work / "jaq-core/tests"
    shutil.copy(HERE / "unit_probes.rs", probes)
    source = (work / "jaq-core/src/compile.rs").read_text()
    snippets = source[source.index("// no calls to definitions here"):]
    (probes / "tco.inc").write_text("#[test]\nfn tco() {\n" + snippets)
    source = (work / "jaq-std/src/lib.rs").read_text()
    begin = source.index("fn matches_std()")
    body = source[begin:source.index("\n        }", begin)]
    (probes / "float.inc").write_text("#[test]\n" + body.replace("assert_same(", "assert_same!(") + "\n}\n")


def check_corpus(data, digest, name):
    if hashlib.sha256(data).hexdigest() != digest:
        raise RuntimeError(f"{name} differs from the reviewed corpus for pinned jaq + jotdown 0.10.0")
    return data


def retained_examples(data, digest, separator, retired, replay, name):
    blocks = check_corpus(data, digest, name).split(separator)
    kept = separator.join(row for i, row in enumerate(blocks, 1) if i not in retired)
    return check_corpus(kept, replay, name)


def example_shell(directory):
    # shelltest invokes sh by name. Some sh implementations expand backslash
    # escapes in echo, changing the reviewed logfmt input before it reaches jaq.
    (directory / "sh").symlink_to(Path(shutil.which("bash")).resolve())


def make_docs(work, candidate, args):
    # Run before modifying any upstream files. Simple command names avoid
    # interpolating user-supplied paths into Makefile recipes and sed scripts.
    docs = work / "docs"
    tools = work / "doc-tools"
    tools.mkdir()
    example_shell(tools)
    (tools / "jotdown").symlink_to(Path(shutil.which(args.jotdown)).resolve())
    (tools / "jaq").symlink_to(args.reference)
    env = dict(os.environ, PATH=f"{tools}:{os.environ['PATH']}")
    make = ["timeout", "-k", "10", "600", "make", "-j1", "JAQ=jaq", "JOTDOWN=jotdown"]
    print("Building XML documentation with pinned jaq and checking candidate extraction", flush=True)
    subprocess.run([*make, "-B", "snippets.json"], cwd=docs, env=env, check=True)
    for cmd, digest, name in [
        (["--to", "raw", "-f", "jq-tests.jq"], MANUAL_DIGEST, "manual.tests"),
        (["--raw-output0", ".shell // empty"], SHELL_DIGEST, "shell.tests"),
    ]:
        data = subprocess.check_output([candidate, *cmd, "snippets.json"], cwd=docs,
                                       env=env, timeout=60)
        check_corpus(data, digest, name)
        control = subprocess.check_output([args.reference, *cmd, "snippets.json"], cwd=docs,
                                         env=env, timeout=60)
        check_corpus(control, digest, name)
    # The original Makefile checks the command exit statuses. Also check
    # both totals and broken-links.jq's output to detect an empty pipeline.
    result = subprocess.run([*make, "-k", "all"], cwd=docs, env=env, stdin=subprocess.DEVNULL,
                            text=True, stdout=subprocess.PIPE)
    lines = result.stdout.splitlines()
    required = ("579 out of 579 tests passed", "100/100 tests passed", "[]")
    missing = [line for line in required if line not in lines]
    if result.returncode or missing:
        print(result.stdout, end="", flush=True)
        result.check_returncode()
        raise RuntimeError(f"missing Makefile results: {missing}")
    for target in ("MANUAL.xhtml", "jaq.1"):
        if not (docs / target).stat().st_size:
            raise RuntimeError(f"empty generated document: {target}")
    print(f"Generated MANUAL.xhtml and jaq.1, {required[0]}, {required[1]}, no broken links.", flush=True)


def build_reference(work, args):
    reference = args.reference
    if reference is None:
        subprocess.run(["cargo", "build", "--locked", "--bin", "jaq"], cwd=work, check=True)
        reference = Path(os.environ["CARGO_TARGET_DIR"]) / "debug/jaq"
    args.reference = reference.resolve()


def generate_examples(work, args):
    reference = args.reference
    docs = work / "docs"
    files = (docs / "Makefile").read_text().split("FILES=", 1)[1].splitlines()[0].split()
    body = b"".join((docs / f).read_bytes() for f in files)
    html = subprocess.check_output([args.jotdown], input=body)
    header = (docs / "header.html").read_bytes()
    (docs / "body.xhtml").write_bytes(b"<body>\n" + header + html + b"</body>\n")
    snippets = subprocess.check_output([reference.resolve(), "-f", "snippets.jq", "body.xhtml"],
                                       cwd=docs, timeout=60)
    (docs / "snippets.json").write_bytes(snippets)
    if args.manual:
        args.manual_tests = args.examples_dir / "manual.tests"
        data = subprocess.check_output(
            [reference.resolve(), "--to", "raw", "-f", "jq-tests.jq", "snippets.json"],
            cwd=docs, timeout=60)
        args.manual_tests.write_bytes(retained_examples(
            data, MANUAL_DIGEST, b"\n\n", RETIRED_MANUAL, MANUAL_REPLAY, "manual.tests"))
    if args.shell:
        args.shell_tests = args.examples_dir / "shell.tests"
        data = subprocess.check_output(
            [reference.resolve(), "--raw-output0", ".shell // empty", "snippets.json"],
            cwd=docs, timeout=60)
        args.shell_tests.write_bytes(retained_examples(
            data, SHELL_DIGEST, b"\0", RETIRED_SHELL, SHELL_REPLAY, "shell.tests"))


def manual_cases(work, args):
    data = check_corpus(args.manual_tests.read_bytes(), MANUAL_REPLAY, "manual.tests")
    tests = work / "jaq-core/tests"
    (tests / "manual.tests").write_bytes(data)
    source = (work / "jaq/src/tests.rs").read_text()
    parser = source[source.index("/// A single jq unit test."):source.index("fn run_test(")]
    (tests / "manual.rs").write_text(parser + (HERE / "manual.rs").read_text())


def shell_limits():
    limits()
    # The first examples use an unbounded `yes` as input.
    resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))


def shell_cases(work, candidate, args):
    # This digest covers all commands, continuations and expected output.
    # Never run changed or user-provided shell examples without a new review.
    data = check_corpus(args.shell_tests.read_bytes(), SHELL_REPLAY, "shell.tests")
    parser = work / "shelltest"
    subprocess.run(["rustc", work / "docs/shelltest.rs", "-o", parser], check=True)
    # The upstream parser's --highlight mode emits commands and expected lines
    # without running them. Give each shell its own timeout and combined output.
    groups = subprocess.check_output([parser, "--highlight"], input=data).splitlines()
    bindir = work / "bin"
    bindir.mkdir()
    example_shell(bindir)
    (bindir / "jaq").symlink_to(candidate)
    env = {"PATH": f"{bindir}:/usr/bin:/bin", "HOME": str(work), "LC_ALL": "C"}
    rows = []
    for group in groups:
        for _, command, expected in json.loads(group):
            cmd = command["c"].removesuffix("\n").replace("\\\n", "")
            want = expected["c"]
            with tempfile.TemporaryFile() as output:
                cp = subprocess.run(["timeout", "-k", "1", str(args.timeout), "sh", "-c", cmd],
                                    cwd=work, env=env, preexec_fn=shell_limits, stdin=subprocess.DEVNULL,
                                    stdout=output, stderr=subprocess.STDOUT)
                output.seek(0)
                got = output.read().decode(errors="replace")
            # shelltest.rs uses Rust str::lines(), which accepts an unterminated
            # final line and strips CR from CRLF.
            got = got.replace("\r\n", "\n")
            if got and not got.endswith("\n"):
                got += "\n"
            row = dict(test=f"command_{len(rows)+1:03}", command=cmd, expected=want,
                       passed=cp.returncode == 0 and got == want)
            if not row["passed"]:
                row.update(exit=cp.returncode, output=got[:2048])
            rows.append(row)
    return rows


def build(work):
    args = ["cargo", "test", "--locked", "--test", "*", "--no-run", "--message-format=json"]
    for package in PACKAGES:
        args.extend(["-p", package])
    cp = subprocess.run(args, cwd=work, text=True, stdout=subprocess.PIPE)
    executables = {}
    for line in cp.stdout.splitlines():
        item = json.loads(line)
        if item["reason"] == "compiler-message":
            print(item["message"]["rendered"])
        if item.get("executable"):
            path = Path(item["target"]["src_path"]).relative_to(work)
            executables[path] = item["executable"]
    cp.check_returncode()
    expected = {p.relative_to(work) for pkg in PACKAGES for p in (work / pkg / "tests").glob("*.rs")}
    if expected != set(executables):
        raise RuntimeError(f"unexpected Cargo suite inventory: {expected ^ set(executables)}")
    return executables


def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (16 << 20, 16 << 20))


def parse_case_rows(lines, suite, tests=None):
    def unique_fields(pairs):
        row = dict(pairs)
        if len(row) != len(pairs):
            raise ValueError("duplicate field")
        return row

    def invalid_constant(value):
        raise ValueError(f"invalid numeric constant {value}")

    def finite_float(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("non-finite number")
        return value

    rows = []
    for number, line in enumerate(lines, 1):
        label = f"{suite} line {number}"
        try:
            if isinstance(line, bytes):
                line = line.decode("utf-8")
            row = json.loads(line, object_pairs_hook=unique_fields,
                             parse_constant=invalid_constant, parse_float=finite_float)
        except UnicodeDecodeError as error:
            raise ValueError(f"{label}: invalid UTF-8") from error
        except (ValueError, RecursionError) as error:
            raise ValueError(f"{label}: invalid case JSON: {error}") from error
        if not isinstance(row, dict):
            raise ValueError(f"{label}: expected a JSON object")
        if type(row.get("passed")) is not bool:
            raise ValueError(f"{label}: passed must be a JSON boolean")
        if not isinstance(row.get("test"), str) or not row["test"].strip():
            raise ValueError(f"{label}: test must be a nonblank string")
        if tests is not None and row["test"] not in tests:
            raise RuntimeError(f"{label}: test not in libtest inventory")
        rows.append(row)
    return rows


def load_case_log(log, suite, tests=None):
    # Decode one physical line at a time so a later encoding error cannot mask an earlier bad row.
    with log.open("rb") as fh:
        return parse_case_rows(fh, suite, tests)


def listed_tests(output, suite):
    tests = set()
    lines = output.rstrip(b"\n").split(b"\n")
    for number, raw in enumerate(lines, 1):
        label = f"{suite} --list line {number}"
        try:
            line = raw.removesuffix(b"\r").decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError(f"{label}: invalid UTF-8") from error
        if not line:
            continue
        # Real libtest listings end with a count. Stand-ins may omit it.
        noun = "test" if len(tests) == 1 else "tests"
        if number == len(lines) and line == f"{len(tests)} {noun}, 0 benchmarks":
            continue
        name = line.removesuffix(": test")
        if name == line or not name.strip():
            raise ValueError(f"{label}: expected a nonblank test name followed by ': test'")
        if name in tests:
            raise ValueError(f"{label}: duplicate test name")
        tests.add(name)
    if not tests:
        raise ValueError(f"{suite} --list: no tests")
    return tests


def run_suite(work, candidate, timeout, name, executable):
    log = work / "cases.jsonl"
    log.write_text("", encoding="utf-8")
    env = dict(os.environ, RJAQ_BINARY=str(candidate), RJAQ_TIMEOUT=str(timeout), RJAQ_LOG=str(log))
    cwd = work / name.parts[0]
    listed = subprocess.check_output([executable, "--list"], cwd=cwd)
    tests = listed_tests(listed, name)
    cp = subprocess.run([executable, "--test-threads=1"], cwd=cwd, env=env,
                        preexec_fn=limits, stdout=subprocess.PIPE, text=True)
    if cp.returncode:
        print(cp.stdout)
        cp.check_returncode()
    rows = load_case_log(log, name, tests)
    if tests != {r["test"] for r in rows}:
        raise RuntimeError(f"{name}: collected cases differ from libtest inventory")
    return rows


def repl(work, candidate, timeout):
    cmd = ["timeout", "-k", "1", str(timeout), "expect", "jaq/tests/repl.exp", candidate]
    # TERM=dumb disables rustyline's interactive terminal and blocks the
    # upstream script. Keep its history inside the temporary workspace.
    env = dict(os.environ, TERM="xterm", XDG_CACHE_HOME=str(work))
    cp = subprocess.run(cmd, cwd=work, env=env, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, preexec_fn=limits)
    row = dict(test="repl", passed=cp.returncode == 0)
    if not row["passed"]:
        row.update(exit=cp.returncode, stdout=cp.stdout[:2048].decode(errors="replace"))
    return [row]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path, nargs="?", default=ROOT / "bazel-bin/rjaq")
    parser.add_argument("--source", type=Path, help="local jaq git repo containing " + REV)
    parser.add_argument("--report", type=Path, default=OUT / "results.jsonl")
    parser.add_argument("--examples-dir", type=Path, default=OUT, help="directory for generated manual and shell cases")
    parser.add_argument("--timeout", type=int, default=10, help="seconds per invocation")
    parser.add_argument("--units", action="store_true", help="check the filter registry and probe unit and doctest behavior")
    parser.add_argument("--docs", action="store_true", help="build upstream docs with jaq and verify candidate extraction")
    parser.add_argument("--cargo-tests", action="store_true", help="first run unmodified upstream Rust tests separately")
    docs = parser.add_mutually_exclusive_group()
    docs.add_argument("--manual", action="store_true", help="regenerate and run the manual cases")
    docs.add_argument("--manual-tests", type=Path, help="use an existing pinned manual.tests file")
    shell = parser.add_mutually_exclusive_group()
    shell.add_argument("--shell", action="store_true", help="generate and run reviewed shell examples")
    shell.add_argument("--shell-tests", type=Path, help="run a matching pinned shell.tests file")
    parser.add_argument("--reference", type=Path, help="pinned jaq executable for --manual, --shell or --units")
    parser.add_argument("--jotdown", default="jotdown", help="jotdown 0.10.0 for --docs, --manual or --shell")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    for tool in ("cargo", "timeout", "expect"):
        if not shutil.which(tool):
            parser.error("required executable missing: " + tool)

    if args.docs and not shutil.which("make"):
        parser.error("--docs requires GNU make")
    if (args.manual or args.shell or args.docs) and not shutil.which(args.jotdown):
        parser.error("install jotdown 0.10.0 or supply --jotdown")
    os.environ["CARGO_TARGET_DIR"] = str(Path(os.getenv("CARGO_TARGET_DIR", OUT / "target")).resolve())
    OUT.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    if args.manual or args.shell:
        args.examples_dir.mkdir(parents=True, exist_ok=True)
    passed = total = tests = tests_ok = 0
    inventory = {}
    with tempfile.TemporaryDirectory(prefix="rjaq-upstream-") as tmp:
        work = Path(tmp)
        candidate = work / "rjaq"
        shutil.copy(args.program, candidate)
        digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
        print(f"Testing {args.program} (SHA256 {digest})")
        export(args.source, work)
        expected = expected_suites(units=args.units, manual=args.manual or args.manual_tests is not None,
                                   shell=args.shell or args.shell_tests is not None)
        if args.cargo_tests:
            print("Running upstream Cargo control separately from the candidate results", flush=True)
            subprocess.run(["cargo", "test", "--workspace", "--locked"], cwd=work, check=True)
        if args.docs or args.manual or args.shell:
            build_reference(work, args)
        if args.docs:
            make_docs(work, candidate, args)
        if args.units:
            registry.check(candidate, work)
            unit_cases(work)
        if args.manual or args.shell:
            generate_examples(work, args)
        if args.units and args.reference:
            # Use the same reference as the manual generator. These extra
            # cases are tracked separately from upstream integration totals.
            subprocess.run([sys.executable, HERE.parent / "filters.py", candidate,
                            "--reference", args.reference.resolve(), "--source", work],
                           check=True)
        if args.manual_tests:
            manual_cases(work, args)
        prepare(work)
        executables = build(work)
        suites = [*sorted(executables.items()), (Path("jaq/tests/repl.exp"), None)]
        if args.shell_tests:
            suites.append((Path("docs/shelltest.rs"), None))
        with args.report.open("w", encoding="utf-8") as out:
            for name, executable in suites:
                if name.name == "shelltest.rs":
                    rows = shell_cases(work, candidate, args)
                elif executable is None:
                    rows = repl(work, candidate, args.timeout)
                else:
                    rows = run_suite(work, candidate, args.timeout, name, executable)
                if name.name == "manual.rs":
                    name = Path("docs/jq-tests.jq")
                    for i, row in enumerate(rows, 1):
                        row["test"] = f"example_{i:03}"
                if name.name == "golden.rs":
                    name = Path("jaq/tests/golden.rs")
                names = {r["test"] for r in rows}
                inventory[str(name)] = (len(names), len(rows))
                failed = {r["test"] for r in rows if not r["passed"]}
                count = sum(r["passed"] for r in rows)
                print(f"{str(name):32} {count:3}/{len(rows):3} cases   "
                      f"{len(names - failed):3}/{len(names):3} tests", flush=True)
                for i, row in enumerate(rows, 1):
                    record = dict(suite=str(name), case=i, revision=REV, binary_sha256=digest, **row)
                    print(json.dumps(record, ensure_ascii=False, allow_nan=False), file=out)
                out.flush()
                total += len(rows)
                passed += count
                tests += len(names)
                tests_ok += len(names - failed)
    if inventory != expected:
        raise RuntimeError(f"test coverage changed: {expected.items() ^ inventory.items()}")
    print(f"{passed}/{total} cases, {tests_ok}/{tests} tests passed against {REV}")
    print(f"Per-case report: {args.report}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
