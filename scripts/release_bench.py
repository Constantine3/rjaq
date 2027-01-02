"""Complete the Linux release measurements omitted by scripts/ci.sh bench.

Use this checkout's workloads even when comparing two published binaries.
Run one process at a time. Only a complete set of verified reports is published.
"""

import argparse
import gzip
import hashlib
import importlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import random
import select
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile

import public_data

ai = importlib.import_module("bench-ai")
queries = importlib.import_module("bench-queries")

REPEAT = 5
SEED = 617
CONVERTER = "1.4.3"
TRACES = "37d3afe6bb6c42ada9a075da7f112692c0d824fe228440edc133370be14b369f"
WALL = 120
RSS_GIB, ARENA_GIB = 4, 24
CLI = ("jq", "jaq", "gojq", "qj", "sjq")
PAIR = ("rjaq", "before")
# Floor for the existing drivers. Newly registered query suites run automatically.
MINIMUM = {"general": 6, "equivalent": 14, "defaults": 10, "group-stats": 4, "input-fold": 6,
           "selection": 18, "winners": 15, "indexed-defaults": 10, "slurp-add": 8,
           "nested-input": 6, "event-components": 12, "event-subtrees": 6,
           "summary": 15, "projections": 8, "ai": 35, "large-prompt": 3, "public": 3}
# GitHub repository@release/asset, archive SHA-256, executable SHA-256 if packaged.
PINS = {
    "jq": ("jqlang/jq@jq-1.8.2/jq-linux-amd64",
            "b1c22172dd303f3be49e935aa56aa48a8b7a46e0bc838b4997d3bb451495870f"),
    "jaq": ("01mf02/jaq@v3.2.0/jaq-x86_64-unknown-linux-gnu",
             "6582748a780154f2db96856bf97a075bb38357769d3462c8ab8dfc514cb415e0"),
    "qj": ("6/qj@v0.3.0/qj-x86_64-unknown-linux-gnu.tar.gz",
            "7ffec1b2f77db24e9be83c0ee4f0fd2b63de1d848576b819694a3220fa03c549",
            "e10e5a0aa6d8b8b099bc632423a74e82cc05e10126368a8f1bb315804ae15660"),
    "sjq": ("simdjson/sjq@v0.4.1/sjq-linux-x86_64.tar.gz",
             "60200bcf5fafda15e2a09cff6f9ef920043f4dd2072d87ef802dbbb6ba277f9b",
             "21bd5a9c3a2ce485d67a0c5f15ffe8ba65354ec060f3b9d8b1e7a4c258a4c4f4"),
    "gojq": ("itchyny/gojq@v0.12.21/gojq_v0.12.21_linux_amd64.tar.gz",
              "065ba52401a5fdc1f3e475ba392c55783c5752a4779c0a1e8359fc94a7b53e5f",
              "072f38f0d3bd60972f85e2e464e796210a0fe0626418fcc678a29429c7e70c7e"),
    "duckdb": ("duckdb/duckdb@v2.0.1/duckdb-cli-linux-amd64.tar.gz",
                "b676268be4d39e4e41a904442c9796c9914e645cc085c7505f048f2c992b5eca",
                "47d96c334a04beb3b6b9d6571eb49b97af9f6ab2d4f96d4d8eb9a3f406962117"),
}


def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verify(path, expected):
    if sha(path) != expected:
        raise ValueError(f"SHA-256 mismatch for {path.name}")


def acquire(cache, name, pin):
    source, archive, *_ = pin
    target = cache / pin[-1] / name
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        url = "https://github.com/" + source.replace("@", "/releases/download/")
        with tempfile.TemporaryDirectory(dir=target.parent) as work:
            package, binary = Path(work) / "download", Path(work) / name
            subprocess.run(["curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                            "--max-time", "240", "--retry", "3", "-o", package, url], check=True)
            verify(package, archive)
            # Select one regular member. Never extract archive paths into the cache.
            with binary.open("wb") as out:
                if source.endswith(".tar.gz"):
                    member = name
                    with tarfile.open(package, "r:gz") as files:
                        item, = (r for r in files if r.isfile() and Path(r.name).name == member)
                        with files.extractfile(item) as data:
                            shutil.copyfileobj(data, out)
                elif source.endswith(".zip"):
                    with zipfile.ZipFile(package) as files, files.open(name) as data:
                        shutil.copyfileobj(data, out)
                else:
                    opener = gzip.open if source.endswith(".gz") else open
                    with opener(package, "rb") as data:
                        shutil.copyfileobj(data, out)
            verify(binary, pin[-1])
            binary.chmod(0o700)
            binary.replace(target)
    verify(target, pin[-1])
    if not os.access(target, os.X_OK):
        raise ValueError(f"not executable: {name}")
    return target


def cases_for(suite, root, public):
    if suite in queries.SUITES:
        cases = queries.SUITES[suite](root)
    else:
        if suite == "public":
            rows = public_data.fixtures(public, root, False, ai.compact)
        elif suite == "large-prompt":
            rows = ai.large_prompt(root)
        else:
            rows = ai.fixtures(root)
        cases = {}
        for name, path, args, answer in rows:
            if name in cases:
                raise ValueError(f"{suite}: duplicate {name}")
            cases[name] = queries.Case(path, ["-c", *args], answer)
    if suite == "defaults" and ("prompt8.direct" not in cases
                                 or cases["prompt8.direct"].args != ["-c", ".usage.total_tokens"]):
        raise ValueError("missing or changed direct field control")
    if suite == "public" and set(cases) != {"SWE messages", "SWE outcomes", "BFCL turns"}:
        raise ValueError("unexpected public fixtures")
    if suite == "large-prompt" and (set(cases) != {"large field", "large path", "large length"}
                                     or any(c.source.stat().st_size < 1 << 30 for c in cases.values())):
        raise ValueError("unexpected large prompt fixtures")
    if len(cases) < MINIMUM.get(suite, 1):
        raise ValueError(f"{suite}: incomplete workload inventory")
    if suite in ("indexed-defaults", "slurp-add", "nested-input", "event-components", "event-subtrees"):
        if suite == "indexed-defaults":
            required = {f"messages{mib}.{name}" for mib in (8, 64)
                        for name in ("direct", "zero", "empty", "piped", "records")}
        elif suite == "event-subtrees":
            required = {"fixed", "union", "suffix", "ordinary", "dense", "split"}
        elif suite == "event-components":
            required = {f"events{mib}.{name}" for mib in (8, 64)
                        for name in ("leading", "interior", "negative", "suffix", "whole", "ordinary")}
        else:
            names = (("nested", "flat", "conditional") if suite == "nested-input"
                     else ("plain", "default", "field", "reduce"))
            required = {f"rows{rows}.{name}" for rows in (8192, 65536) for name in names}
        if not required <= cases.keys():
            raise ValueError(f"{suite}: incomplete case coverage")
        if len({(cases[k].source, tuple(cases[k].args)) for k in required}) != len(required):
            raise ValueError(f"{suite}: duplicate measurement")
    return cases


# Native controls read the same file-backed stdin. No external conversion,
# aggregation or sorting is hidden in these measurements.
def native(suite, name, query):
    if query == ".usage.total_tokens":
        limit = 1100000000 if suite == "large-prompt" else 70000000
        sql = ("SELECT usage.total_tokens FROM read_ndjson('/dev/stdin', "
               "columns={usage:'STRUCT(total_tokens BIGINT)'}, "
               f"maximum_object_size={limit})")
    elif suite == "public":
        if name == "SWE outcomes":
            sql = ("SELECT to_json(list(struct_pack(model:=model,attempts:=attempts,solved:=solved) ORDER BY model)) "
                   "FROM (SELECT model,count(*) AS attempts,count(*) FILTER (WHERE resolved) AS solved "
                   "FROM read_ndjson('/dev/stdin',columns={model:'VARCHAR',resolved:'BOOLEAN'}) GROUP BY model)")
        else:
            key = "messages" if name == "SWE messages" else "question"
            sql = f"SELECT SUM(json_array_length({key})) FROM read_ndjson('/dev/stdin',columns={{{key}:'JSON'}})"
    else:
        return {}
    return {"duckdb": ["-batch", "-noheader", "-list", ":memory:", "-c",
                       "SET threads=2; SET memory_limit='2GB'; " + sql]}


def wait_bounded(child, timeout):
    """Watch GNU time's direct child. Several native engines reserve large virtual arenas."""
    wrapper = Path(f"/proc/{child.pid}/task/{child.pid}/children")
    deadline = time.monotonic() + timeout
    fd = os.pidfd_open(child.pid)
    try:
        while not select.select([fd], [], [], .05)[0]:
            if time.monotonic() >= deadline:
                raise ValueError(f"exceeded {timeout}s")
            try:
                pid = wrapper.read_text().split()[0]
                pages = int(Path(f"/proc/{pid}/statm").read_text().split()[1])
            except (FileNotFoundError, ProcessLookupError, IndexError):
                continue  # The command has just started or exited.
            if pages * os.sysconf("SC_PAGE_SIZE") > RSS_GIB << 30:
                raise ValueError(f"exceeded {RSS_GIB} GiB RSS")
        child.wait()
    finally:
        os.close(fd)


def unique_fields(fields):
    result = dict(fields)
    if len(result) != len(fields):
        raise ValueError("duplicate JSON field")
    return result


def measure(command, case, root, *, previous=False, timeout=WALL):
    cost, output, diagnostic = (root / name for name in ("rss", "stdout", "stderr"))
    cost.unlink(missing_ok=True)
    labels = case.labels or {}
    pipe = labels.get("capture") == "pipe"
    address = RSS_GIB if pipe or case.source.stat().st_size >= 1 << 30 else ARENA_GIB
    cmd = ["prlimit", "--core=0", f"--as={address << 30}", f"--fsize={64 << 20}", "--",
           "/usr/bin/time", "-q", "-o", cost, "-f", "%M", "--", *command]
    env = dict(HOME=str(root), TMPDIR=str(root), PATH="/usr/bin:/bin", TZ="UTC", LC_ALL="C.UTF-8",
               USER="bench")
    with case.source.open("rb") as source, output.open("wb") as out, diagnostic.open("wb") as err:
        start = time.perf_counter_ns()
        with subprocess.Popen(cmd, stdin=source, stdout=subprocess.PIPE if pipe else out, stderr=err,
                              cwd=root, env=env, start_new_session=True) as child:
            try:
                if pipe:
                    stdout, _ = child.communicate(timeout=timeout)
                else:
                    wait_bounded(child, timeout)
            except (ValueError, subprocess.TimeoutExpired) as error:
                os.killpg(child.pid, signal.SIGKILL)
                child.communicate()
                if isinstance(error, subprocess.TimeoutExpired):
                    raise ValueError(f"exceeded {timeout}s") from None
                raise
        # A process can finish after the deadline but before the next RSS poll.
        elapsed = time.perf_counter_ns() - start
        if elapsed > timeout * 1_000_000_000:
            raise ValueError(f"exceeded {timeout}s")
        ms = elapsed / 1e6
    stderr = diagnostic.read_bytes()
    if child.returncode or (stderr and not labels.get("stats")):
        raise ValueError(f"exit {child.returncode}, stderr={stderr[:240]!r}")
    if labels.get("stats"):
        stats = json.loads(stderr.decode(), object_pairs_hook=unique_fields)
        queries.check_stats(json.dumps(stats, allow_nan=False), case, previous)
    actual = stdout if pipe else output.read_bytes()
    if actual != case.expected:
        raise ValueError(f"stdout mismatch, SHA-256 {queries.digest(actual)}, prefix={actual[:120]!r}")
    mib = int(cost.read_text()) / 1024
    if not (0 < ms < math.inf and 0 < mib <= RSS_GIB * 1024):
        raise ValueError(f"invalid sample {ms}, {mib}")
    return [ms, mib]


def paired(suite, cases, common, programs, identities, root, report):
    jobs = {}
    for name, case in cases.items():
        for role in PAIR:
            jobs[name, role] = dict(common[name], program=role, **identities[role],
                                    argv=[str(programs[role]), *case.args], seed=SEED, positions=[],
                                    **(case.labels or {}))
    rng = random.Random(SEED)
    samples = {key: [] for key in jobs}
    for iteration in range(REPEAT + 1):
        order = list(jobs)
        rng.shuffle(order)
        for pos, key in enumerate(order):
            name, role = key
            jobs[key]["positions"].append(pos)
            try:
                legacy = role == "before" and identities[role]["version"] == "rjaq 0.16.0"
                sample = measure(jobs[key]["argv"], cases[name], root, previous=legacy)
            except ValueError as error:
                raise ValueError(f"{suite}/{name}/{role} round {iteration}: {error}") from error
            if iteration:
                samples[key].append(sample)
    rows = queries.summarize(jobs, samples, REPEAT)
    digest = write_rows(report, rows.values())
    queries.check_report(report, jobs, REPEAT)
    return len(rows), digest


def required_control(tool, suite, name):
    # All pinned engines must handle a known positive input under the same limits.
    return ((suite, name) == ("defaults", "prompt8.direct")
            or (tool in CLI and (suite, name) == ("public", "BFCL turns")))


def comparison(tool, flags, info, case, programs, root):
    kind = "same-cli" if tool in CLI else "native"
    row = dict(info, program=tool, kind=kind, args=flags, expected_sha256=queries.digest(case.expected))
    if info["suite"] == "group-stats":
        return dict(row, status="excluded", reason="rjaq-specific group budget and statistics")
    prefix = [programs[tool]]
    samples = []
    for iteration in range(REPEAT + 1):
        try:
            pair = measure([*prefix, *flags], case, root)
        except ValueError as error:
            if required_control(tool, info["suite"], info["case"]):
                raise ValueError(f"{tool} required control: {error}") from error
            return dict(row, status="excluded", failed_round=iteration, reason=str(error))
        if iteration:
            samples.append(pair)
    ms, mib = queries.medians(row, samples, REPEAT)
    return dict(row, status="verified", samples=samples, ms=round(ms, 3), peak_MiB=round(mib, 3))


def write_rows(path, rows):
    raw = b"".join((json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n").encode() for row in rows)
    if not raw:
        raise ValueError(f"{path.name}: empty report")
    with path.open("xb") as out:
        out.write(raw)
    return queries.digest(raw)


def reference_plan(suite, cases):
    for name, case in cases.items():
        commands = dict.fromkeys(CLI, case.args)
        commands.update(native(suite, name, case.args[-1]))
        if (suite, name) == ("defaults", "prompt8.direct") and set(commands) != set(PINS):
            raise ValueError("incomplete direct field controls")
        for tool, args in commands.items():
            yield name, tool, args


def check_references(path, suite, cases, common):
    """Rebuild the expected inventory from the cases, before sealing the files."""
    expected = {(name, tool): flags for name, tool, flags in reference_plan(suite, cases)}
    excluded = 0
    for line in path.read_bytes().splitlines():
        row = json.loads(line, object_pairs_hook=unique_fields)
        name, tool = key = row["case"], row["program"]
        if key not in expected:
            raise ValueError(f"{suite}: duplicate or unexpected reference {key}")
        answer = cases[name].expected
        kind = "same-cli" if tool in CLI else "native"
        correct = dict(common[name], program=tool, kind=kind, args=expected.pop(key),
                       expected_sha256=queries.digest(answer), status=row["status"])
        if row["status"] == "verified" and suite != "group-stats":
            samples = row["samples"]
            ms, mib = queries.medians(correct, samples, REPEAT)
            if any(min(pair) <= 0 or pair[1] > RSS_GIB * 1024 for pair in samples):
                raise ValueError(f"{key}: invalid reference sample")
            correct.update(samples=samples, ms=round(ms, 3), peak_MiB=round(mib, 3))
        elif row["status"] == "excluded":
            excluded += 1
            if suite == "group-stats":
                correct["reason"] = "rjaq-specific group budget and statistics"
            else:
                if required_control(tool, suite, name):
                    raise ValueError(f"{tool} required control failed")
                attempt, reason = row.get("failed_round"), row.get("reason")
                if (type(attempt) is not int or not 0 <= attempt <= REPEAT
                        or not isinstance(reason, str) or not reason.strip()):
                    raise ValueError(f"{key}: incomplete exclusion")
                correct.update(reason=reason, failed_round=attempt)
        else:
            raise ValueError(f"{key}: unknown or incompatible result")
        if (row != correct or any(type(row[k]) is not type(v) for k, v in correct.items())):
            raise ValueError(f"{key}: inconsistent reference evidence")
    if expected:
        raise ValueError(f"{suite}: missing references {sorted(expected)}")
    return excluded


def run_suite(suite, root, public, programs, identities, stage):
    cases = cases_for(suite, root, public)
    inputs = {path: sha(path) for path in {c.source for c in cases.values()}}
    common = {name: dict(suite=suite, case=name, bytes=case.source.stat().st_size,
                         input_sha256=inputs[case.source], output_sha256=queries.digest(case.expected))
              for name, case in cases.items()}
    for name in ("SWE messages", "SWE outcomes"):
        if suite == "public" and name in common and common[name]["input_sha256"] != TRACES:
            raise ValueError(f"{name}: unexpected projected public data")
    name_pair, name_refs = f"{suite}.jsonl", f"{suite}-references.jsonl"
    count, paired_sha = paired(suite, cases, common, programs, identities, root, stage / name_pair)
    if count != len(cases) * len(PAIR):
        raise ValueError(f"{suite}: incomplete paired samples")
    controls = [comparison(tool, args, common[name], cases[name], programs, root)
                for name, tool, args in reference_plan(suite, cases)]
    reference_sha = write_rows(stage / name_refs, controls)
    verify(stage / name_refs, reference_sha)
    excluded = check_references(stage / name_refs, suite, cases, common)
    for path, digest in inputs.items():
        verify(path, digest)
    counts = dict(cases=len(cases), paired=count, comparisons=len(controls),
                  excluded=excluded)
    return counts, {name_pair: paired_sha, name_refs: reference_sha}


def prepare(candidate, previous, cache):
    programs = {"rjaq": candidate, "before": previous}
    identities = {key: queries.identify(str(binary)) for key, binary in programs.items()}
    if identities["rjaq"]["binary_sha256"] == identities["before"]["binary_sha256"]:
        raise ValueError("candidate and previous binaries must differ")
    if any(not row["version"].startswith("rjaq ") for row in identities.values()):
        raise ValueError("expected rjaq candidate and previous executables")
    if importlib.metadata.version("duckdb") != CONVERTER:
        raise ValueError(f"expected duckdb=={CONVERTER}")
    for name, pin in PINS.items():
        programs[name] = acquire(cache, name, pin)
        identities[name] = dict(source=pin[0], archive_sha256=pin[1], binary_sha256=pin[-1])
    return programs, identities


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="New directory for the complete report")
    args = parser.parse_args(argv)
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError(f"Expected a new report directory: {args.output}")
    suites = [*queries.SUITES, "ai", "large-prompt", "public"]
    if not set(MINIMUM).issubset(suites) or len(set(suites)) != len(suites):
        raise ValueError("missing or duplicate benchmark suite")
    cache = Path(os.environ.get("RJAQ_BENCH_CACHE", Path.home() / ".cache/rjaq/release-bench")).resolve()
    public = Path(os.environ.get("RJAQ_PUBLIC_DIR", cache / "public")).resolve()
    programs, identities = prepare(args.candidate.resolve(strict=True), args.previous.resolve(strict=True), cache)
    # Fetch and verify both immutable sources before starting long measurements.
    for asset in (public_data.SWE, public_data.BFCL):
        public_data.checked(public, asset, True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        stage = Path(tmp) / "verified"
        stage.mkdir()
        counts, files = {}, {}
        for suite in suites:
            print("Benchmarking", suite, flush=True)
            with tempfile.TemporaryDirectory(prefix="release-bench-") as work:
                counts[suite], digests = run_suite(suite, Path(work), public, programs, identities, stage)
            files.update(digests)
            print(suite, counts[suite], flush=True)
        for key, binary in programs.items():
            verify(binary, identities[key]["binary_sha256"])
        if set(files) != {f.name for f in stage.iterdir()} or len(files) != 2 * len(suites):
            raise ValueError("incomplete or unexpected benchmark files")
        for name, digest in files.items():
            verify(stage / name, digest)
        metadata = dict(programs=identities, warmup=1, repeat=REPEAT, suites=counts, reports=files,
                        public=[public_data.SWE, public_data.BFCL], cpus=sorted(os.sched_getaffinity(0)),
                        converter=CONVERTER, driver_sha256=sha(Path(__file__)),
                        limits=dict(pair_seconds=WALL, comparison_seconds=WALL, rss_gib=RSS_GIB,
                                    address_gib=ARENA_GIB, pipe_or_gib_input_address_gib=RSS_GIB),
                        drivers={Path(m.__file__).name: sha(Path(m.__file__)) for m in (ai, queries, public_data)},
                        native_scope={"wide": "every direct .usage.total_tokens query",
                                      "public": "direct aggregation only. dasel and jp need framing. "
                                                "jj and jql need external aggregation. jg only counts."})
        manifest = stage / "manifest.json"
        verify(manifest, write_rows(manifest, [metadata]))
        stage.rename(args.output)


if __name__ == "__main__":
    main()
