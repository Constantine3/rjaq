"""Prepare and verify Linux releases locally. No command publishes or changes tags."""
import argparse
import ast
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import differential
import discovery
import group_response
import stream_scale
import upgrade
from upstream import inventory
from release_ci import check_paper_archive, paper_manifest

FORMULA = Path("Formula/rjaq.rb")
RELEASE_TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")
ASSET = "rjaq-linux-x86_64"
ARCHIVE = "verification.zip"

# Pin the release schedule independently of the rows produced by ci.sh.
GROUP_REPORT = "performance/groups.jsonl"
GROUP_QUERIES = (
    "group_by(.call_id) | length",
    "group_by(.call_id) | map(max_by(.seq) | .tokens) | add",
)
COMPARISONS = {
    "performance/budgets.jsonl": (5, [
        "nested distinct", "output objects", "nested arrays", "pipeline fold",
        "regroup", "response chunks", "shared budget",
    ]),
    "performance/summaries.jsonl": (3, [
        f"{case} {scale}x" for scale in (1, 4, 16)
        for case in ("provider usage", "MCP tools", "MCP counts")
    ]),
    "performance/traces.jsonl": (3, [
        f"{case} {size}" for size in ("128x1", "512x1", "2048x1", "1x1", "1x16", "1x128")
        for case in ("latest trace", "span edges")
    ]),
}
MEASUREMENT_REPORTS = (GROUP_REPORT, *COMPARISONS)
UPGRADE_CASES = (
    "exit-false", "exit-empty", "raw-nul", "sequence", "option-end", "per-file", "stage-failure",
    "in-place-conflict", "dotfile", "explicit-csv", "explicit-json", "recovery", "stream-errors",
    "untagged", "stats-then-error", "unsupported_group_plan", "group_limit_exceeded",
    "group_budget_exceeded", "spill_disabled", "spill_io_error", "invalid_filter", "explain",
)
REPORTS = ("build.txt", "native.txt", "differential.txt", "upstream.jsonl", "upgrade.json", "papers.json",
           "performance/build.txt", "performance/stream.txt", "performance/response.txt",
           *MEASUREMENT_REPORTS)
TAP = "constantine3/rjaq/rjaq"
DOWNLOAD = "https://github.com/Constantine3/rjaq/releases/download"
INSTALLED_STAGES = ("direct", "fresh", "upgrade-before", "upgrade-after")
INSTALLED_CASES = ("raw-nul", "invalid_filter", "recovery", "stage-failure")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def output(*cmd, **kwargs):
    return subprocess.check_output(cmd, text=True, **kwargs).strip()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def version(tag):
    require(RELEASE_TAG.fullmatch(tag), f"invalid release tag {tag}")
    return tag[1:]


def metadata(tag, digest):
    return dict(url=f"{DOWNLOAD}/{tag}/{ASSET}", version=version(tag), sha256=digest)


def formula_fields(text):
    result = {}
    for key in ("url", "version", "sha256"):
        found = re.findall(rf'^  {key} "([^"]+)"', text, re.M)
        require(len(found) == 1, f"expected one formula {key}")
        result[key] = found[0]
    return result


def check_formula(text, tag, digest):
    fields = formula_fields(text)
    for key, expected in metadata(tag, digest).items():
        require(fields[key] == expected, f"formula {key} mismatch, expected {expected}")


def executable(binary, tag, digest):
    require(sha(binary) == digest, f"checksum mismatch for {binary}")
    require(output(binary, "--version") == f"rjaq {version(tag)}", f"binary version mismatch for {tag}")


def update_formula(tag):
    binary = ROOT / "bazel-bin/rjaq"
    digest = sha(binary)
    executable(binary, tag, digest)
    require(sha(binary.with_suffix(".verdict")) == digest, "build does not match its verdict")
    text = FORMULA.read_text()
    old = formula_fields(text)
    for key, value in metadata(tag, digest).items():
        text = text.replace(f'  {key} "{old[key]}"', f'  {key} "{value}"')
    check_formula(text, tag, digest)
    FORMULA.write_text(text)


def check_assets(stage, tag):
    binary = stage / ASSET
    digest = sha(binary)
    check_formula(FORMULA.read_text(), tag, digest)
    require((stage / "SHA256SUMS").read_bytes() == f"{digest}  {ASSET}\n".encode(),
            "invalid SHA256SUMS or asset name")
    executable(binary, tag, digest)
    return digest


def nonnegative(value):
    # Exclude booleans (a subclass of int), NaN and infinities.
    return type(value) in (int, float) and 0 <= value < math.inf


def text_lines(name, data):
    # The four producers write LF records. Accept CRLF explicitly, without
    # interpreting other controls or Unicode separators as record boundaries.
    try:
        text = data.replace(b"\r\n", b"\n").removesuffix(b"\n").decode()
    except UnicodeDecodeError as error:
        raise ValueError(f"{name} invalid UTF-8") from error
    require(not re.search(r"[\r\v\f\x1c-\x1e\x85\u2028\u2029]", text), f"{name} invalid line separator")
    return text.split("\n")


def check_native(data):
    lines = text_lines("native.txt", data)
    # Bazel prepends these lines to the harness log. A direct run has no header.
    header = ('exec ${PAGER:-/usr/bin/less} "$0" || exit 1', "Executing tests from //:rjaq_test")
    while lines and (lines[0] in header or re.fullmatch("-+", lines[0])):
        lines.pop(0)
    names = set()
    for line in lines[:-1]:
        match = re.fullmatch(r"ok[ \t]+(\S+)", line)
        require(match and match[1].isprintable() and match[1] not in names,
                "native.txt failed, invalid or duplicate test")
        names.add(match[1])
    require(names and lines[-1] == f"{len(names)} passed, 0 failed", "native.txt incomplete or failed summary")


def check_stream(data):
    groups = stream_scale.scenarios()
    expected = {(label, " ".join([*flags, query])) for label, cases in groups.items()
                for flags, query, _ in cases}
    peaks = {}
    for line in text_lines("stream.txt", data):
        match = re.fullmatch(r"([^,]+), ([0-9]+\.[0-9]{2}) MiB peak RSS, (.+)", line)
        require(match, "stream.txt invalid measurement")
        key = (match[1], match[3])
        require(key in expected and key not in peaks, "stream.txt unexpected or duplicate scenario")
        # The producer prints hundredths of a MiB. Compare the growth bound exactly.
        peak = int(match[2].replace(".", ""))
        require(0 < peak < stream_scale.MAX_RSS * 100, "stream.txt invalid peak RSS")
        peaks[key] = peak
    require(peaks.keys() == expected, "stream.txt missing scenario")
    small, large = [peaks[(f"{rows} rows", " ".join([*flags, query]))] for rows in stream_scale.INPUT_ROWS
                    for flags, query, _ in groups[f"{rows} rows"]]
    require(large - small <= stream_scale.MAX_GROWTH * 100, "stream.txt input fold RSS grew too much")
    return len(peaks)


def check_response(data):
    lines = text_lines("response.txt", data)
    prefix = group_response.SUMMARY + " "
    require(len(lines) == 1 and lines[0].startswith(prefix), "response.txt missing or wrong workload")
    # The driver prints the Python dictionary. Require its exact representation
    # so a repeated key or trailing comment cannot hide conflicting evidence.
    raw = lines[0][len(prefix):]
    try:
        stats = ast.literal_eval(raw)
    except (ValueError, SyntaxError, RecursionError):
        raise ValueError("response.txt malformed statistics") from None
    require(repr(stats) == raw and group_response.valid_stats(stats), "response.txt invalid statistics")


def check_samples(row, repeats, median_digits, label):
    size = row.get("bytes")
    samples = row.get("samples")
    rates = row.get("throughput_MiB_s")
    require(type(size) is int and size >= 0, f"{label} missing or invalid bytes")
    require(isinstance(samples, list) and len(samples) == repeats, f"{label} expected {repeats} samples")
    require(isinstance(rates, list) and len(rates) == repeats,
            f"{label} expected {repeats} throughput_MiB_s values")
    for i, (pair, rate) in enumerate(zip(samples, rates), 1):
        require(isinstance(pair, list) and len(pair) == 2, f"{label} invalid sample {i}")
        require(nonnegative(pair[0]) and pair[0] > 0, f"{label} invalid elapsed time in sample {i}")
        require(nonnegative(pair[1]), f"{label} invalid RSS in sample {i}")
        # Both producers divide by each unrounded elapsed time in sample order.
        try:
            expected = round(size * 1000 / (1 << 20) / pair[0], 3)
        except OverflowError as error:
            raise ValueError(f"{label} overflow computing throughput_MiB_s from bytes and sample {i}") from error
        require(nonnegative(rate) and rate == expected,
                f"{label} invalid throughput_MiB_s in sample {i}, expected {expected} from bytes and elapsed time")

    elapsed, rss = zip(*samples)
    ms = round(statistics.median(elapsed), median_digits)
    peak = round(statistics.median(rss), median_digits)
    require(nonnegative(row.get("ms")) and row["ms"] > 0 and row["ms"] == ms,
            f"{label} invalid ms, expected {ms} from samples")
    require(nonnegative(row.get("peak_MiB")) and row["peak_MiB"] == peak,
            f"{label} invalid peak_MiB, expected {peak} from samples")

    stats = row.get("group_stats")
    for key in ("spill_bytes", "merge_passes"):
        require(isinstance(stats, dict) and type(stats.get(key)) is int and stats[key] >= 0,
                f"{label} missing or invalid {key}")


def unique_fields(pairs, message="duplicate field"):
    obj = dict(pairs)
    require(len(obj) == len(pairs), message)
    return obj


def report_rows(name, data, *, diagnose=None):
    # Only LF ends a record. A bare CR is ordinary JSON whitespace.
    for number, raw in enumerate(io.BytesIO(data), 1):
        label = f"{name} line {number}"
        # Record every bare constant, even in ignored metadata. Its temporary
        # None value lets the numeric checks identify the failing measurement.
        constants = []
        try:
            # Passing bytes to json.loads would also accept a BOM or UTF-16/32.
            line = raw.decode("utf-8")
            row = json.loads(line, object_pairs_hook=unique_fields, parse_constant=constants.append)
        except ValueError as error:
            raise ValueError(f"{label} invalid JSON: {error}") from error
        if constants:
            message = f"{label} invalid JSON: non-JSON number"
            if diagnose and isinstance(row, dict):
                diagnose(message, row)
            raise ValueError(message)
        require(isinstance(row, dict), f"{label} expected a JSON object")
        yield label, row


def check_upstream(data, digest):
    # Case numbers restart at one in each suite. One test can own several cases.
    missing = {suite: set(range(1, count + 1)) for suite, (_, count) in inventory.RELEASE.items()}
    tests = {suite: set() for suite in inventory.RELEASE}
    for label, row in report_rows("upstream.jsonl", data):
        suite = row.get("suite")
        require(isinstance(suite, str) and suite, f"{label} missing or invalid suite")
        require(suite in missing, f"{label} unexpected suite {suite!r}")
        label = f"{label} {suite}"
        case = row.get("case")
        count = inventory.RELEASE[suite][1]
        require(type(case) is int and 1 <= case <= count, f"{label} invalid case {case!r}, expected 1..{count}")
        require(case in missing[suite], f"{label} duplicate case {case}")
        missing[suite].remove(case)
        test = row.get("test")
        require(isinstance(test, str) and test.strip(), f"{label} missing or invalid test")
        require(row.get("revision") == inventory.REV, f"{label} expected revision {inventory.REV}")
        require(row.get("binary_sha256") == digest, f"{label} binary_sha256 mismatch")
        require(row.get("passed") is True, f"{label} expected passed=true")
        tests[suite].add(test)

    for suite, (expected, _) in inventory.RELEASE.items():
        require(tests[suite], f"upstream.jsonl missing suite {suite}")
        if missing[suite]:
            raise ValueError(f"upstream.jsonl {suite} missing case {min(missing[suite])}")
        require(len(tests[suite]) == expected,
                f"upstream.jsonl {suite} expected {expected} distinct tests, got {len(tests[suite])}")


def check_group_limits(name, stats, label):
    limit = 4_194_304 if name == GROUP_REPORT else 1_048_576
    require(type(stats.get("limit_bytes")) is int and stats["limit_bytes"] == limit,
            f"{label} missing or invalid limit_bytes, expected {limit}")
    require(type(stats.get("peak_bytes")) is int and 0 <= stats["peak_bytes"] <= limit,
            f"{label} missing or invalid peak_bytes, expected 0..{limit}")
    if name == "performance/budgets.jsonl":
        for key in ("spill_bytes", "merge_passes"):
            require(stats[key] > 0, f"{label} expected positive {key}")


def check_measurements(name, data, candidate):
    if name == GROUP_REPORT:
        fields = ("groups", "query", "max_group_bytes")
        expected = {(n, query, 4_194_304) for n in (200_000, 1_000_000) for query in GROUP_QUERIES}
        repeats = 3
        median_digits = 2  # tests/group_scale.py
    else:
        require(name in COMPARISONS, f"unexpected benchmark report {name}")
        fields = ("case", "program", "version")
        repeats, cases = COMPARISONS[name]
        median_digits = 3  # scripts/bench-ai.py
        versions = {"rjaq": candidate, "before": "rjaq 0.10.0"}
        expected = {(case, program, value) for case in cases for program, value in versions.items()}

    def identify(row):
        key = tuple(row.get(field) for field in fields)
        return key, all(type(v) in (str, int) for v in key) and key in expected

    def check_row(row, label):
        check_samples(row, repeats, median_digits, label)
        check_group_limits(name, row["group_stats"], label)

    def diagnose(label, row):
        key, valid = identify(row)
        if valid:
            check_row(row, f"{label} {key}")

    seen = set()
    for label, row in report_rows(name, data, diagnose=diagnose):
        key, valid = identify(row)
        require(valid, f"{name} unexpected measurement {key}")
        require(key not in seen, f"{name} duplicate measurement {key}")
        seen.add(key)
        check_row(row, f"{label} {key}")
    missing = expected - seen
    require(not missing, f"{name} missing measurements {sorted(missing)}")


def version_parts(tag):
    return tuple(map(int, version(tag).split(".")))


def previous_release(revision, tag):
    def parents(commit):
        return output("git", "rev-list", "--parents", "-n1", commit).split()[1:]

    candidate = version(tag)
    require(output("git", "rev-parse", "--is-shallow-repository") == "false",
            "upgrade verification requires a full clone with release tags")

    # A candidate may span multiple commits and merge main as a second
    # parent. Stop each path at the first formula for a different version.
    direct = parents(revision)
    pending = direct.copy()
    seen = set()
    formulas = []
    while pending:
        commit = pending.pop()
        if commit in seen:
            continue
        seen.add(commit)
        fields = formula_fields(output("git", "show", f"{commit}:{FORMULA}"))
        if fields["version"] == candidate:
            pending.extend(parents(commit))
        else:
            formulas.append(fields)
    require(formulas, "no earlier release formula in candidate history")
    wanted = max(("v" + fields["version"] for fields in formulas), key=version_parts)

    # A full clone can lack the latest tag. Check every parent and ignore
    # display settings, prereleases and tags outside the candidate history.
    tags = output("git", "for-each-ref", "--format=%(refname:strip=2)",
                  *(f"--merged={commit}" for commit in direct), "refs/tags/v[0-9]*")
    previous = max((name for name in tags.splitlines() if RELEASE_TAG.fullmatch(name)),
                   key=version_parts, default="none")
    require(previous == wanted,
            f"previous formula expects {wanted}, latest reachable release tag is {previous}. "
            "Check the release history and run git fetch --tags origin")
    require(version_parts(previous) < version_parts(tag), "expected an upgrade from the previous release")
    formula = output("git", "show", f"refs/tags/{previous}:{FORMULA}")
    prior = formula_fields(formula)
    require(all(fields == prior for fields in formulas if "v" + fields["version"] == previous),
            f"previous formula differs from the release tagged {previous}")
    require(re.fullmatch(r"[0-9a-f]{64}", prior["sha256"]), "invalid previous formula checksum")
    check_formula(formula, previous, prior["sha256"])
    return previous, prior


def previous_asset(work, prior, local):
    binary = work / "previous"
    if local is None:
        subprocess.run(["curl", "-fL", "--retry", "3", "-o", binary, prior["url"]], check=True)
    else:
        shutil.copyfile(local, binary)
    require(sha(binary) == prior["sha256"], "previous release checksum mismatch")
    binary.chmod(0o755)
    return binary


def agent_cli(tag):
    # Release profiles are pinned independently of the program under test.
    return version_parts(tag) >= (0, 17, 0)


def release_inventory(tag, *, candidate):
    # Keep published inventories stable when the source CLI grows. Add a
    # tag boundary here when a larger inventory ships.
    version = version_parts(tag)
    if version <= (0, 17, 0):
        return None
    if version < (0, 19, 0):
        return discovery.BASE_OPTIONS
    if version == (0, 19, 0) or not candidate:
        return sorted([*discovery.BASE_OPTIONS, "--max-row-bytes"])
    return discovery.OPTIONS


def source_tree(revision):
    return output("git", "rev-parse", f"{revision}^{{tree}}")


def compare_upgrade(reports, revision, tag, baseline, local):
    previous, prior = baseline
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        old = previous_asset(work, prior, local)
        args = [sys.executable, "tests/upgrade.py", "--before", old, "--after", ROOT / "bazel-bin/rjaq",
                "--output", work / "results"]
        if agent_cli(tag):
            args.extend(["--agent-cli", "both" if agent_cli(previous) else "after"])
        if release_inventory(tag, candidate=True) is not None:
            previous_names = release_inventory(previous, candidate=False)
            args.extend(["--discovery", "both" if previous_names is not None else "after"])
        if (previous, tag) == ("v0.14.0", "v0.15.0"):
            args.append("--allow-known")
        subprocess.run(args, check=True)
        report = json.loads((work / "results/report.json").read_bytes())
        report.update(revision=revision, tree=source_tree(revision))
        (reports / "upgrade.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")


def check_upgrade_report(data, identity, old_inventory, new_inventory, changes):
    def unique(pairs):
        return unique_fields(pairs, "upgrade.json duplicate field")

    # json.loads on bytes also accepts a BOM and detects UTF-16/32.
    try:
        text = data if isinstance(data, str) else data.decode("utf-8")
        report = json.loads(text, object_pairs_hook=unique)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("upgrade.json expected UTF-8 JSON without a BOM") from error
    require(isinstance(report, dict), "upgrade.json expected an object")
    rows = report.pop("cases", None)
    cases = UPGRADE_CASES
    if new_inventory is not None:
        identity = dict(identity, schema=3,
                        before=dict(identity["before"], discovery=old_inventory is not None),
                        after=dict(identity["after"], discovery=True))
        cases += ("discovery",)
    # Compare JSON types as well as values. Reject extra fields such as local paths.
    require(json.dumps(report, sort_keys=True) == json.dumps(identity, sort_keys=True),
            "upgrade.json build, tree or schema mismatch")
    require(isinstance(rows, list) and len(rows) == len(cases), "upgrade.json wrong case count")
    if old_inventory != new_inventory:
        require(set(old_inventory or ()).issubset(new_inventory or ()), "upgrade.json removed option")
        changes = dict(changes, discovery=("addition", ["inventory"]))
    for name, row in zip(cases, rows):
        outcome, changed = changes.get(name, ("pass", []))
        expected = dict(id=name, outcome=outcome, changed=changed, before_errors=[], after_errors=[],
                        timed_out=[False, False])
        if name == "discovery":
            expected["inventories"] = [discovery.evidence(old_inventory), discovery.evidence(new_inventory)]
        require(json.dumps(row, sort_keys=True) == json.dumps(expected, sort_keys=True),
                f"upgrade.json expected {name} with outcome {outcome}")


def check_upgrade(data, revision, tag, digest):
    previous, prior = previous_release(revision, tag)
    identity = dict(schema=2, revision=revision, tree=source_tree(revision),
                    before=dict(version=version(previous), sha256=prior["sha256"], agent_cli=agent_cli(previous)),
                    after=dict(version=version(tag), sha256=digest, agent_cli=agent_cli(tag)))
    changes = {}
    if (previous, tag) == ("v0.14.0", "v0.15.0"):
        changes["dotfile"] = ("transition", ["files"])
        changes["in-place-conflict"] = ("transition", ["status", "stderr", "files"])
    if agent_cli(tag) and not agent_cli(previous):
        changes["explain"] = ("addition", ["status", "stdout", "stderr"])
    check_upgrade_report(data, identity, release_inventory(previous, candidate=False),
                         release_inventory(tag, candidate=True), changes)


def check_reports(files, revision, toolchain, compiler_digest, tag):
    for name in REPORTS:
        require(files.get(name), f"empty or missing verification report {name}")
    lines = files["build.txt"].decode().splitlines()
    expected = [f"rjaq revision {revision}", f"Rattle revision {toolchain}", f"rjaq {version(tag)}"]
    require(lines[:3] == expected and len(lines) >= 5, "verification revision or version mismatch")
    require(re.fullmatch(r"[0-9a-f]{64}  [.]/bazel-bin/rjaq", lines[3]), "invalid binary digest")
    require(lines[4] == f"{compiler_digest}  .rattle/rattle/build/rattle", "compiler checksum mismatch")
    require(files["performance/build.txt"].decode().splitlines()[:5] == lines[:5],
            "benchmarks used a different build")
    digest = lines[3].split()[0]
    check_native(files["native.txt"])
    count = sum(1 for seed in differential.SEEDS for _ in differential.cases(seed))
    count += sum(1 for _ in differential.field_defaults())
    summary = f"{count} differential cases matched stdout, stderr and status (seeds {differential.SEEDS} and fixed cases)"
    require(text_lines("differential.txt", files["differential.txt"]) == [summary], "differential.txt incorrect inventory")
    check_stream(files["performance/stream.txt"])
    check_response(files["performance/response.txt"])
    check_upgrade(files["upgrade.json"], revision, tag, digest)
    papers = json.loads(files["papers.json"], object_pairs_hook=unique_fields)
    require(isinstance(papers, dict) and
            files["papers.json"] == paper_manifest(tag, source_tree(revision), papers.get("papers")),
            "papers.json tag or tree mismatch")
    check_upstream(files["upstream.jsonl"], digest)
    for name in MEASUREMENT_REPORTS:
        check_measurements(name, files[name], lines[2])
    return digest


def invalidate_verification(reports, archive):
    (reports / "verified.sha256").write_bytes(b"")
    archive.unlink(missing_ok=True)


def license_files(revision, toolchain):
    # Read regular blobs from the same Git trees as the verified build.
    # Neither working tree edits nor symlinks are a source of release data.
    files = {}
    for repo, ref, prefix, required in (
        (ROOT, revision, "licenses/", ("LICENSE", "THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.zh-CN.md",
                                      "docs/licenses/jaq-MIT.txt")),
        (ROOT / ".rattle", toolchain, "licenses/rattle/", ("LICENSE", "NOTICE", "rattle/LICENSE", "rattle/NOTICE")),
    ):
        git = ["git", "--no-replace-objects", "-C", repo]
        library = ["rattle/library"] if repo != ROOT else []
        entries = subprocess.check_output([*git, "ls-tree", "-rz", ref, "--", *required, *library], text=True)
        for entry in entries.split("\0")[:-1]:
            metadata, name = entry.split("\t", 1)
            if name not in required and not re.fullmatch(
                r"rattle/library/(?:[\w-]+/)+(?:(?:UN)?LICENSE(?:[-._][\w.-]+)?|NOTICE|COPYING|COPYRIGHT|AUTHORS)",
                name,
            ):
                continue
            mode, kind, oid = metadata.split()
            require(mode in ("100644", "100755") and kind == "blob", f"expected regular license file {name}")
            data = subprocess.check_output([*git, "cat-file", "blob", oid])
            require(data.strip(), f"empty license file {name}")
            files[prefix + name] = data
        for name in required:
            require(prefix + name in files, f"missing license file {prefix}{name}")
    require(any(name.startswith("licenses/rattle/rattle/library/") for name in files),
            "missing Rattle library licenses")
    return files


def checksums(files):
    return "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                   for name, data in files.items()).encode()


def check_license_copies(reports, notices):
    # An extracted archive must stand on its own. Do not silently restore
    # damaged files from Git, or follow links outside the extracted tree.
    for name, expected in notices.items():
        path = reports
        for part in Path(name).parts:
            path = path / part
            require(not path.is_symlink(), f"symlink in license path {name}")
        require(path.is_file() and path.read_bytes() == expected, f"missing or altered license file {name}")


def verification(reports, revision, toolchain, compiler_digest, tag, archive, *, fresh=False):
    # Package only the files checked here. Keep local logs and failure inputs private.
    if fresh:
        invalidate_verification(reports, archive)
    files = {name: (reports / name).read_bytes() for name in REPORTS}
    manifest = checksums(files)
    notices = license_files(revision, toolchain)
    # Local reports contain just the measurements. An extracted release
    # includes the license texts as well. Both manifests work with sha256sum.
    full_manifest = manifest + checksums(notices)
    marker = reports / "verified.sha256"
    extracted = False
    if not fresh:
        recorded = marker.read_bytes()
        require(recorded in (manifest, full_manifest), "missing or incomplete verification results")
        directory = reports / "licenses"
        extracted = recorded == full_manifest or directory.is_symlink() or directory.exists()
    digest = check_reports(files, revision, toolchain, compiler_digest, tag)
    if extracted:
        check_license_copies(reports, notices)
    files.update(notices)
    files[marker.name] = full_manifest
    with zipfile.ZipFile(archive, "w") as bundle:
        for name, data in files.items():
            # Use fixed timestamps so repacking the same reports gives the same bytes.
            bundle.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    if fresh:
        marker.write_bytes(manifest)
    return digest


def clean_build(root, revision, rattle, dest):
    # Both the source tree and the Bazel action cache are new for each build.
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        source = work / "source"
        source.mkdir()
        archive = work / "source.tar"
        subprocess.run(["git", "archive", "-o", archive, revision], check=True)
        subprocess.run(["tar", "-xf", archive, "-C", source], check=True)
        (source / ".rattle").symlink_to(rattle)
        subprocess.run(["bazel", "--batch", "--nosystem_rc", "--nohome_rc",
                        f"--output_base={work}/build", "build", "//:rjaq"], cwd=source, check=True)
        binary = source / "bazel-bin/rjaq"
        require(sha(binary) == sha(binary.with_suffix(".verdict")), "clean build failed verdict check")
        shutil.copyfile(binary, dest)
        dest.chmod(0o755)
    print(f"{dest.name} {sha(dest)}", flush=True)


def installed_cases(tag):
    cases = list(INSTALLED_CASES)
    if agent_cli(tag):
        cases.append("preflight")
    cases.append("discovery")
    return cases


def expected_installed(tag, digest, previous, old_digest):
    stages = []
    for stage in INSTALLED_STAGES:
        before = stage == "upgrade-before"
        stage_tag, checksum = (previous, old_digest) if before else (tag, digest)
        options = release_inventory(stage_tag, candidate=not before)
        stages.append(dict(stage=stage, tag=stage_tag, sha256=checksum,
                           cases=installed_cases(stage_tag),
                           inventory=discovery.evidence(options)))
    return stages


def load_receipt(path):
    def unique(pairs):
        return unique_fields(pairs, "release.json duplicate field")

    def bad_constant(token):
        raise ValueError(f"release.json invalid JSON: {token}")

    try:
        text = path.read_bytes().decode("utf-8")
        receipt = json.loads(text, object_pairs_hook=unique, parse_constant=bad_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"release.json invalid JSON: {error}") from error
    require(isinstance(receipt, dict), "release.json expected an object")
    return receipt


def check_installed(stages, tag, digest, previous, old_digest):
    expected = expected_installed(tag, digest, previous, old_digest)
    require(isinstance(stages, list), "release.json installed must be a list")
    seen = set()
    for index, row in enumerate(stages):
        label = expected[index]["stage"] if index < len(expected) else str(index)
        require(isinstance(row, dict), f"release.json installed stage {label} must be an object")
        name = row.get("stage")
        require(isinstance(name, str), f"release.json installed stage {label} missing or invalid stage")
        require(name not in seen, f"release.json duplicate installed stage {name}")
        seen.add(name)
    missing = [want["stage"] for want in expected if want["stage"] not in seen]
    if missing:
        raise ValueError(f"release.json installed missing stage {missing[0]}")
    require(len(stages) == len(expected), "release.json installed stage count mismatch")
    for actual, want in zip(stages, expected):
        name = want["stage"]
        require(actual["stage"] == name,
                f"release.json installed stage order mismatch, expected {name}")
        for field in ("tag", "sha256", "cases", "inventory"):
            require(field in actual, f"release.json installed stage {name} missing {field}")
        require(set(actual) == set(want),
                f"release.json installed stage {name} unexpected fields")
        for field in ("tag", "sha256", "cases", "inventory"):
            require(json.dumps(actual[field], sort_keys=True, allow_nan=False)
                    == json.dumps(want[field], sort_keys=True),
                    f"release.json installed stage {name} {field} mismatch")


def build_papers(stage, tag, tree, *, check=False):
    from paper_pdf import build

    papers = build(stage, tag, tree, check=check, offline=check)
    check_paper_archive(stage / ARCHIVE, tag, tree, papers)
    return papers


def check_release(stage, revision, tag):
    # A merge commit may have a different ID but must contain the exact tree tested.
    receipt = load_receipt(stage / "release.json")
    digest = check_assets(stage, tag)
    require(receipt.get("tag") == tag and receipt.get("sha256") == digest,
            "staged assets differ from the dry run")
    require(receipt.get("verification_sha256") == sha(stage / ARCHIVE), "verification archive mismatch")
    require(output("git", "rev-parse", f"refs/tags/{tag}^{{commit}}") == revision and
            receipt.get("tree") == output("git", "rev-parse", "HEAD^{tree}"), "tag or tree mismatch")
    previous, prior = previous_release(revision, tag)
    require(receipt.get("upgraded_from") == previous,
            f"release.json upgraded_from mismatch, expected {previous}")
    check_installed(receipt.get("installed"), tag, digest, previous, prior["sha256"])
    require(receipt.get("papers") == build_papers(stage, tag, receipt["tree"], check=True),
            "release.json paper digests differ from the rebuilt PDFs")


def installed_probe(prefix, stage, tag, digest):
    try:
        binary = (prefix / "bin/rjaq").resolve(strict=True)
        require(prefix.resolve() in binary.parents, "executable outside install prefix")
        require(sha(binary) == digest, "checksum mismatch")
        identity = upgrade.identity(binary, 5)
        require(identity == dict(version=version(tag), sha256=digest), "installed build mismatch")
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        raise ValueError(f"{stage} identity: cannot inspect executable") from None
    except ValueError as error:
        raise ValueError(f"{stage} identity: {error}") from error
    fixtures = {case.name: case for case in upgrade.cases()}
    names = installed_cases(tag)
    agent = agent_cli(tag)
    if agent:
        fixtures["preflight"] = upgrade.Case("preflight", ["--check", "-n", "true"], b"", upgrade.Result(0))
    for name in names[:-1]:
        case = fixtures[name]
        try:
            result = upgrade.execute(binary, case, 5)
        except OSError:
            raise ValueError(f"{stage} {name}: invocation failed") from None
        require(result.status is not None, f"{stage} {name}: timed out")
        errors = upgrade.differences(result, case.answer(version(tag), agent), agent)
        require(not errors, f"{stage} {name}: {', '.join(errors)}")
    expected = release_inventory(tag, candidate=stage != "upgrade-before")
    try:
        result, options, errors = upgrade.probe_discovery(binary, expected is not None, 5)
    except OSError:
        raise ValueError(f"{stage} discovery: invocation failed") from None
    require(result.status is not None, f"{stage} discovery: timed out")
    require(not errors, f"{stage} discovery: {', '.join(errors)}")
    require(options == expected, f"{stage} discovery: unexpected inventory")
    print(f"{stage} {tag} {digest} passed {', '.join(names)}", flush=True)
    return dict(stage=stage, tag=tag, sha256=digest, cases=names, inventory=discovery.evidence(options))


def brew_check(root, template, revision, candidate, previous=None):
    """Run one path in a private copy of a Linux Homebrew installation."""
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        prefix = work / "prefix"
        shutil.copytree(template, prefix, symlinks=True, ignore=shutil.ignore_patterns("rjaq", "homebrew-rjaq"))
        brew = prefix / "bin/brew"
        env = {k: v for k, v in os.environ.items() if not k.startswith("HOMEBREW_")}
        (work / "tmp").mkdir()
        (work / "home").mkdir()
        env.update(HOME=str(work / "home"), XDG_CONFIG_HOME=str(work / "config"),
                   TMPDIR=str(work / "tmp"), PATH=f"{prefix}/bin:{env['PATH']}",
                   HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_ANALYTICS="1",
                   HOMEBREW_NO_INSTALL_CLEANUP="1", HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK="1",
                   HOMEBREW_NO_ENV_HINTS="1", HOMEBREW_CACHE=str(work / "cache"),
                   HOMEBREW_LOGS=str(work / "logs"), HOMEBREW_TEMP=str(work / "tmp"))
        repo = prefix / "Homebrew"
        if (repo / "Library/Taps/homebrew/homebrew-core").is_dir():
            env["HOMEBREW_NO_INSTALL_FROM_API"] = "1"
        require(output(brew, "--prefix", env=env) == str(prefix), "unexpected brew prefix")
        require(output(brew, "--repository", env=env) == str(repo), "unexpected brew repository")
        tap = repo / "Library/Taps/constantine3/homebrew-rjaq"
        subprocess.run(["git", "clone", "-q", "--no-hardlinks", "--no-checkout", ROOT, tap], check=True)

        subprocess.run(["git", "-C", tap, "remote", "set-url", "origin",
                        "https://github.com/Constantine3/rjaq.git"], check=True)
        if (repo / "Library/Homebrew/cmd/trust.rb").exists():
            subprocess.run([brew, "trust", "--formula", TAP], env=env, check=True, cwd=work)

        def install(stage, action, ref, release):
            tag, binary = release
            subprocess.run(["git", "-C", tap, "checkout", "-q", "--detach", ref], check=True)
            digest = sha(binary)
            check_formula((tap / FORMULA).read_text(), tag, digest)
            # Populate the exact cache key for the published URL. The formula
            # and Homebrew's checksum verification stay unchanged.
            cache = Path(output(brew, "--cache", "--build-from-source", TAP, env=env))
            require((work / "cache") in cache.resolve().parents, "unexpected brew download location")
            cache.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(binary, cache)
            subprocess.run([brew, action, TAP], env=env, check=True, cwd=work)
            summary = installed_probe(prefix, stage, tag, digest)
            subprocess.run([brew, "test", TAP], env=env, check=True, cwd=work)
            return summary

        if previous:
            return [install("upgrade-before", "install", previous[0], previous),
                    install("upgrade-after", "upgrade", revision, candidate)]
        return [install("fresh", "install", revision, candidate)]


def installed_checks(work, template, revision, candidate, previous):
    tag, asset = candidate
    prefix = work / "direct"
    installed = prefix / "bin/rjaq"
    subprocess.run(["install", "-Dm755", asset, installed], check=True)
    stages = [installed_probe(prefix, "direct", tag, sha(asset))]
    subprocess.run([sys.executable, "tests/agent_cli.py", installed], check=True)
    stages.extend(brew_check(work, template, revision, candidate))
    stages.extend(brew_check(work, template, revision, candidate, previous))
    return stages


def toolchain_info():
    rattle = (ROOT / ".rattle").resolve(strict=True)
    toolchain = output("git", "-C", rattle, "rev-parse", "HEAD")
    require(f"revision={toolchain}" in Path("scripts/setup.sh").read_text().splitlines(),
            "Rattle revision differs from scripts/setup.sh")
    require(not output("git", "-C", rattle, "status", "--porcelain", "-uno"), "modified Rattle checkout")
    return rattle, toolchain, sha(rattle / "rattle/build/rattle")


def verify(reports, revision, tag, previous_binary=None):
    reports.mkdir(parents=True, exist_ok=True)
    archive = reports / ARCHIVE
    invalidate_verification(reports, archive)
    (reports / "upgrade.json").unlink(missing_ok=True)
    baseline = previous_release(revision, tag)
    env = dict(os.environ, CI_REPORTS=str(reports.resolve()))
    for job in ("verify", "bench"):
        subprocess.run(["./scripts/ci.sh", job], env=env, check=True)
    compare_upgrade(reports, revision, tag, baseline, previous_binary)
    from paper_pdf import build

    tree = source_tree(revision)
    papers = build(reports, tag, tree)
    (reports / "papers.json").write_bytes(paper_manifest(tag, tree, papers))
    require(output("git", "rev-parse", "HEAD") == revision and not output("git", "status", "--porcelain"),
            "checkout changed during verification")
    _, toolchain, compiler_digest = toolchain_info()
    digest = verification(reports, revision, toolchain, compiler_digest, tag, archive, fresh=True)
    print(f"Verified {revision} ({digest}). Reports in {archive}")


def dry_run(args, stage, revision):
    receipt = stage / "release.json"
    receipt.unlink(missing_ok=True)
    rattle, toolchain, compiler_digest = toolchain_info()
    subprocess.run(["./scripts/ci.sh", "check"], check=True)
    subprocess.run(["python3", "tests/release_checks.py"], check=True)
    previous, prior = previous_release(revision, args.tag)
    stage.mkdir(parents=True, exist_ok=True)
    archive = stage / ARCHIVE
    digest = verification(args.verification, revision, toolchain, compiler_digest, args.tag, archive)
    report_digest = sha(archive)
    check_formula(FORMULA.read_text(), args.tag, digest)
    with tempfile.TemporaryDirectory(prefix="rjaq-release-") as tmp:
        work = Path(tmp)
        old = previous_asset(work, prior, args.previous_binary)
        builds = [stage / "build-1", stage / "build-2"]
        for binary in builds:
            clean_build(work, revision, rattle, binary)
        require(builds[0].read_bytes() == builds[1].read_bytes(), "clean builds differ, inspect build-1 and build-2")
        require(sha(builds[0]) == digest, "clean builds differ from verified binary")
        shutil.copy(builds[0], stage / ASSET)
        (stage / "SHA256SUMS").write_text(f"{digest}  {ASSET}\n")
        check_assets(stage, args.tag)
        stages = installed_checks(work, args.brew_template, revision, (args.tag, stage / ASSET), (previous, old))
        tree = output("git", "rev-parse", "HEAD^{tree}")
        papers = build_papers(stage, args.tag, tree)
        require(output("git", "rev-parse", "HEAD") == revision, "HEAD changed during dry run")
        require(not output("git", "status", "--porcelain"), "worktree changed during dry run")
        require(sha(rattle / "rattle/build/rattle") == compiler_digest, "compiler changed during dry run")
        require(sha(archive) == report_digest, "verification archive changed during dry run")
        record = dict(tag=args.tag, source=revision, tree=tree, papers=papers,
                      rattle=toolchain, compiler_sha256=compiler_digest, sha256=digest,
                      verification_sha256=report_digest, upgraded_from=previous, installed=stages)
        receipt.write_text(json.dumps(record, indent=2) + "\n")
    print(f"Dry run passed for {args.tag}. Artifacts and build record are in {stage}")


def replay_installed(args, stage, revision):
    # A successful replay cannot certify a dry run or replace its sealed archive.
    check_assets(stage, args.tag)
    previous, prior = previous_release(revision, args.tag)
    with tempfile.TemporaryDirectory(prefix="rj-") as tmp:
        work = Path(tmp)
        old = previous_asset(work, prior, args.previous_binary)
        installed_checks(work, args.brew_template, revision, (args.tag, stage / ASSET), (previous, old))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["formula", "verify", "dry-run", "installed", "check"])
    parser.add_argument("tag")
    parser.add_argument("--verification", type=Path, default=Path(os.getenv("CI_REPORTS") or "out/ci"))
    parser.add_argument("--brew-template", type=Path, help="Linux Homebrew prefix with its dependencies")
    parser.add_argument("--previous-binary", type=Path, help="use a local copy of the previous release")
    args = parser.parse_args()
    os.chdir(ROOT)
    version(args.tag)
    if args.action == "formula":
        from benchmark_snapshot import retire
        retire(args.tag, preflight=True)
        update_formula(args.tag)
        retire(args.tag)
        return
    require(not output("git", "status", "--porcelain"), "commit changes before verifying a release")
    revision = output("git", "rev-parse", "HEAD")
    stage = ROOT / "out" / args.tag
    if args.action == "verify":
        (stage / "release.json").unlink(missing_ok=True)
        verify(args.verification, revision, args.tag, args.previous_binary)
    elif args.action in ("dry-run", "installed"):
        try:
            require(args.brew_template and (args.brew_template / "bin/brew").is_file(), "set --brew-template")
            if args.action == "dry-run":
                dry_run(args, stage, revision)
            else:
                replay_installed(args, stage, revision)
        except (OSError, ValueError, subprocess.SubprocessError):
            (stage / "release.json").unlink(missing_ok=True)
            raise
    else:
        check_release(stage, revision, args.tag)
        print(f"{args.tag} at {revision} matches the tested tree and staged downloads")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        raise SystemExit(f"Release check failed: {exc}")
