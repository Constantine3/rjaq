"""Run only the reviewed comparison cohort on Linux. No download, build or publication."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import shutil
import signal
import subprocess
import tempfile
import time
import zipfile

from release_bench import wait_bounded
from stable_evidence import (LOADER_SUFFIX, MANIFEST, MAX_KIB, RAW, RUNS, SEED, TOOLS, WALL_NS, WORKLOADS,
                             check_inventory, check_programs,
                             read_comparison, read_json, record, require, schedule, sha, summarize, task)

ROOT = Path(__file__).resolve().parents[1]


def file_sha(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def prepared(directory):
    """Regenerate both synthetic controls only in the temporary run directory."""
    with (directory / "events.jsonl").open("xb") as out:
        for i in range(40000):
            status = 503 if i % 13 == 0 else (404 if i % 7 == 0 else 200)
            row = dict(id=i, model=("a10", "b20", "c30", "d40")[i % 4], status=status,
                       message=f"test-utf8 数据 {i}\\" + "x" * 240, usage=dict(total_tokens=i * 37 % 4093, cost=i % 23))
            out.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
    with (directory / "wide64.json").open("xb") as out:
        out.write(b'{"usage":{"total_tokens":314},"tail":"')
        for _ in range(1024):
            out.write(b"w" * 65536)
        out.write(b'"}\n')


def inputs(directory):
    for source in {case["source"]: case for case in WORKLOADS.values()}.values():
        path = directory / source["source"]
        require(path.stat().st_size == source["bytes"] and file_sha(path) == source["sha256"],
                f"unexpected input {path.name}")
        with path.open("rb") as data:
            require(sum(1 for _ in data) == source["records"], f"record count for {path.name}")


def public_inputs(directory, work):
    """Also accept the persistent tool.parquet and bfcl.jsonl cache from bench-ai.py."""
    traces = directory / "traces.jsonl"
    if traces.exists():
        (work / traces.name).symlink_to(traces.resolve(strict=True))
    else:
        import public_data

        def compact(value):
            return (json.dumps(value, separators=(",", ":")) + "\n").encode()

        public_data.fixtures(directory, work, False, compact)
    (work / "bfcl.jsonl").symlink_to((directory / "bfcl.jsonl").resolve(strict=True))


def environment(work):
    return dict(HOME=str(work), TMPDIR=str(work), XDG_CACHE_HOME=str(work), USER="bench", TZ="UTC",
                PATH="/usr/bin:/bin", LC_ALL="C.UTF-8", QSV_NO_UPDATE="1", QSV_NO_NEWS="1")


def polars_root(paths, work):
    """Import only the contents of the two verified wheels, never an existing site-packages tree."""
    source = paths["polars_init"].parents[1]
    root = work / "polars-runtime"
    root.mkdir()
    for key in ("polars_wheel", "runtime_wheel"):
        with zipfile.ZipFile(paths[key]) as wheel:
            for item in wheel.infolist():
                name = Path(item.filename)
                require(not name.is_absolute() and ".." not in name.parts, "unsafe wheel member")
                if item.is_dir():
                    continue
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with wheel.open(item) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
    for key in ("program", "polars_init", "runtime_init"):
        require(file_sha(root / paths[key].relative_to(source)) == file_sha(paths[key]),
                f"wheel differs from {key}")
    return root


def check_version(path, version, work):
    probe = subprocess.run([path, "--version"], cwd=work, env=environment(work), stdin=subprocess.DEVNULL,
                           timeout=10, capture_output=True)
    require(not probe.returncode and not probe.stderr and probe.stdout == f"rjaq {version}\n".encode(),
            "unexpected rjaq executable version")


def prefix(name, tool, paths, work):
    if name == "polars":
        root = paths["polars_init"].parents[1]
        require(paths["program"].parent == paths["runtime_init"].parent
                and paths["runtime_init"].parents[1] == root, "Polars runtime root mismatch")
        return [str(paths["python"]), "-BIS"]
    if name not in LOADER_SUFFIX:
        return [str(paths["program"])]
    # Check the libraries actually resolved at startup. Merely hashing the named loader misses substitutions.
    loader = paths["loader"]
    search = str(loader.parent) + LOADER_SUFFIX[name]
    command = [str(loader), "--library-path", search]
    probe = subprocess.run([*command, "--list", paths["program"]], cwd=work, env=environment(work),
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    require(not probe.returncode and not probe.stderr, f"{name} loader probe failed")
    expected = {paths[k] for k in tool["files"]}
    require(len(expected) == len(tool["files"]), f"aliased libraries for {name}")
    for line in probe.stdout.decode().splitlines():
        if re.fullmatch(r"\s*linux-vdso\.so\.\d+ \(0x[0-9a-f]+\)", line):
            continue
        match = re.fullmatch(r"\s*\S+ => (/.+) \(0x[0-9a-f]+\)", line)
        require(match and Path(match[1]).resolve(strict=True) in expected, f"{name} startup library mismatch")
        expected.remove(Path(match[1]).resolve())
    require(not expected, f"{name} incomplete startup bindings")
    return [*command, str(paths["program"])]


def trial(command, source, transport, work, index):
    output, error, rss = (work / f for f in ("stdout", "stderr", "rss"))
    # SQL tools may spill more than the output size. Bound temporary files separately from the RSS watchdog.
    argv = ["prlimit", "--core=0", "--fsize=1073741824", "--", "/usr/bin/time", "-q", "-f", "%M", "-o", rss,
            "--", *command]
    opts = dict(cwd=work, env=environment(work), start_new_session=True)
    producer = None
    with source.open("rb") as stream, output.open("wb") as out, error.open("wb") as err:
        start = time.perf_counter_ns()
        stdin = stream if transport == "stdin-file" else subprocess.DEVNULL
        if transport == "pipe":
            producer = subprocess.Popen(["/bin/cat", source], stdout=subprocess.PIPE, **opts)
            stdin = producer.stdout
        limit = None
        try:
            with subprocess.Popen(argv, stdin=stdin, stdout=out, stderr=err, **opts) as child:
                if producer:
                    stdin.close()
                try:
                    wait_bounded(child, WALL_NS // 1_000_000_000)
                except ValueError as exc:
                    limit = "memory" if "RSS" in str(exc) else "timeout"
                    if child.poll() is None:
                        os.killpg(child.pid, signal.SIGKILL)
                        child.wait()
                elapsed = time.perf_counter_ns() - start
        finally:
            if producer:
                producer.stdout.close()
                producer.wait(timeout=5)
    if not limit and elapsed > WALL_NS:
        limit = "timeout"
    code = child.returncode or (producer.returncode if producer else 0)
    peak = int(rss.read_text().strip()) if not limit else None
    if peak is not None and peak > MAX_KIB:
        limit = "memory"
    return dict(round=index, wall_ns=elapsed, peak_kib=peak, stdout=file_sha(output),
                stderr=file_sha(error), exit=code, timeout=limit == "timeout", memory_limit=limit == "memory")


def execute(header, tools, paths, fixtures, cpus, work, *, root=ROOT):
    check_inventory(root, header, tools)
    check_programs(tools, paths)
    inputs(fixtures)
    commands = {name: prefix(name, spec, paths[name], work) for name, spec in tools.items()}
    polars_dir = polars_root(paths["polars"], work)
    check_version(paths["rjaq"]["program"], header["rjaq"]["version"], work)
    randomizer = random.Random(header["seed"])
    rows = []
    for group, key, transport, cores, names in schedule(tools):
        os.sched_setaffinity(0, cpus[:cores])
        case = WORKLOADS[key]
        source = fixtures / case["source"]
        planned = {}
        pending = {}
        for name in names:
            spec = task(group, key, transport, cores, name, tools[name])
            planned[name] = (spec, [])
            if tools[name].get("queries", {}).get(key, {}).get("reason"):
                continue
            args = [arg.replace("{input}", source.name).replace("{polars_root}", str(polars_dir)) for arg in spec["args"]]
            pending[name] = [*commands[name], *args]
        for i in range(RUNS + 1):
            order = list(pending)
            randomizer.shuffle(order)
            for name in order:
                cmd = pending[name]
                _, samples = planned[name]
                with tempfile.TemporaryDirectory(dir=work) as isolated:
                    directory = Path(isolated)
                    (directory / source.name).symlink_to(source)
                    samples.append(trial(cmd, source, transport, directory, i))
        for name, (spec, samples) in planned.items():
            summary = summarize(spec, samples, tools[name])
            rows.append(record(spec, samples))
            if name in pending:
                print(group, name, summary["status"], flush=True)
    check_programs(tools, paths)
    inputs(fixtures)
    read_comparison(root, header, tools, rows)
    return rows


def check_host(cpus):
    topology = [Path(f"/sys/devices/system/cpu/cpu{n}/topology") for n in cpus]
    require(len(cpus) == 8 and len({((t / "physical_package_id").read_text(), (t / "core_id").read_text())
                                   for t in topology}) == 8, "select 8 distinct physical cores with taskset")
    require(platform.system() == "Linux" and platform.machine() == "x86_64"
            and "AMD EPYC" in Path("/proc/cpuinfo").read_text(), "unexpected comparison host")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paths", type=Path, required=True, help="private absolute executable and runtime paths")
    parser.add_argument("--identity", type=Path, required=True, help="reviewed rjaq build and release receipt")
    parser.add_argument("--public", type=Path, required=True, help="bfcl.jsonl plus traces.jsonl or cached tool.parquet")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    cpus = sorted(os.sched_getaffinity(0))
    check_host(cpus)
    header = read_json(args.identity.read_bytes())
    require(set(header) == {"rjaq", "channel", "release"}, "identity fields")
    header.update(schema=1, date=datetime.now(timezone.utc).date().isoformat(), platform="Linux x86-64",
                  cpu="AMD EPYC", cores=8, cpus=cpus, seed=SEED, formula_sha256=file_sha(ROOT / "Formula/rjaq.rb"))
    inventory = (ROOT / "docs" / TOOLS).read_bytes()
    tools = read_json(inventory)
    tools["rjaq"] = header["rjaq"]
    paths = read_json(args.paths.read_bytes())
    paths = {k: {f: Path(p).resolve(strict=True) for f, p in v.items()} for k, v in paths.items()}
    for variant, program in (("tq-raised", "tq"), ("duckdb-single", "duckdb"), ("duckdb-eight", "duckdb")):
        if variant in tools:
            paths[variant] = paths[program]
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        public_inputs(args.public, work)
        prepared(work)
        rows = execute(header, tools, paths, work, cpus, work)
    raw = b"".join((json.dumps(row, separators=(",", ":")) + "\n").encode() for row in rows)
    header.update(raw_sha256=sha(raw), tools_sha256=sha(inventory))
    (args.output / Path(RAW).name).write_bytes(raw)
    (args.output / Path(MANIFEST).name).write_text(json.dumps(header, indent=2) + "\n")


if __name__ == "__main__":
    main()
