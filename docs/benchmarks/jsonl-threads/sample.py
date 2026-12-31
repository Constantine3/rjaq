"""Measure the public CLI on regular files and true stdin pipes on Linux x86-64."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import resource
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
METER = runpy.run_path(str(HERE / "peers/meter.py"))
GENERATE = runpy.run_path(str(HERE / "peers/cases.py"))["generate"]
LATENCY = "scripts/jsonl_first_result.py"
STABLE = "649d7c5bd804411583295a50d10bdac29aca4d632bfb7d2eb65a86ddd3ded4b5"
ENDPOINTS = ("release", "before", "default", "request")
SIZES = (1, 2, 4, 8)
SEED = 308
COLUMNS = (
    "case", "input", "cpus", "program", "round", "position", "exit",
    "wall_ns", "first_record_ns", "first_byte_ns", "exit_ns", "user_us", "system_us",
    "peak_kib", "block_in", "block_out", "remaining_bytes", "sent", "stdout", "stderr",
    "output", "trailing_bytes", "timed_out", "timeout", "memory", "observed_timer",
)


def require(ok, context):
    if not ok:
        raise ValueError(context)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def code(repo, rev):
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()

    require(re.fullmatch(r"[0-9a-f]{40}", rev), rev)
    return dict(commit=git("rev-parse", rev + "^{commit}"), tree=git("rev-parse", rev + "^{tree}"))


def identities(options):
    programs = {}
    for name in ("release", "before", "candidate"):
        path = getattr(options, name)
        item = dict(bytes=path.stat().st_size, sha256=sha(path))
        if name == "release":
            require(item["sha256"] == STABLE, name)
            item["tag"] = "v0.19.0"
            item["revision"] = "6b93175074145b2d890e7037ca9c07d5dcbbdc05"
        else:
            item.update(code(options.repo, getattr(options, name + "_rev")))
            item["verdict"] = sha(path.with_name("rjaq.verdict"))
            require(item["verdict"] == item["sha256"], name)
        programs[name] = item
    sources = {s: sha(HERE / s) for s in ("sample.py", "peers/meter.py", "peers/cases.py")}
    sources[LATENCY] = sha(options.repo / LATENCY)
    return dict(programs=programs, timer=sha(METER["executable"](options.timer)), sources=sources)


def machine(cpus, observer):
    topology = []
    for cpu in [*cpus, observer]:
        root = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology")
        topology.append([int((root / s).read_text()) for s in ("physical_package_id", "core_id")])
    require(len(set(map(tuple, topology))) == 9, "reserve a separate core for the observer")
    model = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                 if line.startswith("model name"))
    for limit in (resource.RLIMIT_DATA, resource.RLIMIT_AS):
        require(resource.getrlimit(limit)[0] == resource.RLIM_INFINITY, "finite process memory limit")
    return dict(cpu=model, logical=cpus, package_core=topology[:8], observer=observer,
                observer_core=topology[8], kernel=platform.release(),
                arch=platform.machine(), python=platform.python_version())


def jobs(spec):
    rng = random.Random(SEED)
    blocks = [(name, mode, n) for name in spec for mode in ("file", "pipe") for n in SIZES]
    for trial in range(6):
        rng.shuffle(blocks)
        for name, mode, n in blocks:
            order = list(ENDPOINTS)
            rng.shuffle(order)
            for pos, endpoint in enumerate(order):
                yield name, mode, n, endpoint, trial, pos


def argv(endpoint, n, mode, spec):
    flags = ["--threads", str(n)] if endpoint == "request" else []
    return flags + ["-c", spec["filter"]] + ([spec["input"]["path"]] if mode == "file" else [])


def launches(command, mode, source, wd, wanted, output):
    """Count real thread starts and exits separately from any timed run."""
    log = wd / "trace"
    wrapper = ["strace", "-f", "-q", "-o", log, "-e", "trace=clone,clone3"]
    data = source.read_bytes() if mode == "pipe" else b""
    p = subprocess.run([*wrapper, *command], input=data, cwd=wd, capture_output=True,
                       env=METER["environment"](wd), timeout=60)
    require((p.returncode, p.stdout, p.stderr) == (0, output, b""), command)
    lines = log.read_text().splitlines()
    count = sum(1 for line in lines if "CLONE_THREAD" in line and re.search(r" = [1-9]\d*$", line))
    exits = sum("+++ exited with 0 +++" in line for line in lines)
    require(count == wanted and exits == count + 1, (command, wanted, count, exits))
    return count


def run(o, folder, manifest, sink):
    collect = runpy.run_path(str(o.repo / LATENCY))["collect"]
    cpus = manifest["host"]["logical"]
    dispatch = {}
    def observe(events):
        # The child already inherited the requested CPU set. Keep the parent
        # that drains stdout and pumps stdin off those cores, even at one CPU.
        os.sched_setaffinity(0, [o.observer])
        return collect(events)

    for key in jobs(manifest["cases"]):
        name, mode, n, endpoint, trial, _ = key
        spec = manifest["cases"][name]
        source = folder / spec["input"]["path"]
        output = (folder / spec["output"]["path"]).read_bytes()
        program = o.candidate if endpoint in ("default", "request") else getattr(o, endpoint)
        command = [str(program), *argv(endpoint, n, mode, spec)]
        os.sched_setaffinity(0, cpus[:n])
        require(os.sched_getaffinity(0) == set(cpus[:n]), key)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            wd = Path(tmp)
            if mode == "file":
                (wd / source.name).symlink_to(source)
            if trial == 0 and endpoint in ("request", "default"):
                enabled = endpoint == "request" and mode == "file" and n > 1 and name not in ("repeat", "tiny")
                dispatch["/".join(map(str, key[:4]))] = launches(
                    command, mode, source, wd, n if enabled else 0, output
                )
                (wd / "trace").unlink()
            event, raw = METER["trial"](command, source, wd, mode, False, o.timer, observe)
            require((event["exit"], raw["stdout"], raw["stderr"]) == (0, output, b""), key)
            require(event["sent"] == (source.stat().st_size if mode == "pipe" else 0), key)
            event["remaining_bytes"] = sum(p.stat().st_size for p in wd.rglob("*")
                                           if p.is_file() and not p.is_symlink() and p != wd / "cost")
            row = [*key, *(event[k] for k in COLUMNS[len(key):])]
            sink.write(json.dumps(row, separators=(",", ":")) + "\n")
    manifest["dispatch"] = dispatch


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "release", "before", "candidate", "timer", "out"):
        ap.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=True)
    for name in ("before", "candidate"):
        ap.add_argument("--" + name + "-rev", required=True)
    ap.add_argument("--cpus", required=True, type=int, nargs=8)
    ap.add_argument("--observer", type=int, required=True)
    o = ap.parse_args()
    affinity = os.sched_getaffinity(0)
    require(set([*o.cpus, o.observer]) <= affinity, "CPU set unavailable")
    o.out.mkdir(parents=True, exist_ok=True)
    require(not any(o.out.iterdir()), "use an empty output folder")
    manifest = dict(started=datetime.now(timezone.utc).isoformat(), seed=SEED, host=machine(o.cpus, o.observer),
                    identities=identities(o), columns=COLUMNS, warmups=1, samples=5)
    raw = o.out / "samples.jsonl"
    try:
        with tempfile.TemporaryDirectory() as tmp, raw.open("x") as sink:
            folder = Path(tmp)
            manifest["cases"] = GENERATE(folder)
            run(o, folder, manifest, sink)
            require(manifest["cases"] == GENERATE(folder), "fixtures changed")
    finally:
        os.sched_setaffinity(0, affinity)
    require(manifest["identities"] == identities(o), "identities changed")
    manifest["sha256"] = sha(raw)
    manifest["finished"] = datetime.now(timezone.utc).isoformat()
    write(o.out / "manifest.json", manifest)


if __name__ == "__main__":
    main()
