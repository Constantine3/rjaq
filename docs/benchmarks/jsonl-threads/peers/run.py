"""Offline released-tool survey. Supply private executable paths and the repository root."""

import argparse
import datetime
import hashlib
import json
import os
import platform
import random
import re
import runpy
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CASES = runpy.run_path(str(ROOT / "cases.py"))
COMMANDS = runpy.run_path(str(ROOT / "commands.py"))
METER = runpy.run_path(str(ROOT / "meter.py"))
IDENTITY = runpy.run_path(str(ROOT / "identity.py"))
SEED = 308
COLUMNS = (
    "job",
    "round",
    "position",
    "exit",
    "wall_ns",
    "user_us",
    "system_us",
    "peak_kib",
    "first_record_ns",
    "first_byte_ns",
    "exit_ns",
    "block_in",
    "block_out",
    "remaining_bytes",
    "sent",
    "stdout",
    "stderr",
    "output",
    "trailing_bytes",
    "timeout",
    "memory",
    "observed_timer",
    "match",
)
FILES = (
    "run.py",
    "invalid.py",
    "meter.py",
    "identity.py",
    "commands.py",
    "cases.py",
    "programs.json",
    "package.json",
    "package-lock.json",
    "paths.example.json",
)
LATENCY = "scripts/jsonl_first_result.py"


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def locked(repo):
    return {name: IDENTITY["file_sha"](ROOT / name) for name in FILES} | {
        LATENCY: IDENTITY["file_sha"](repo / LATENCY)
    }


def preview(buf, work):
    text = bytes(buf[:180]).decode("utf-8", errors="replace").replace(str(work), "{work}")
    text = re.sub(r"/[^\s:/\x22\x27]+/[^\s:\x22\x27]+", "{path}", text)
    text = re.sub(r"jonq_ndjson_[a-zA-Z_0-9-]+\.json", "jonq_ndjson_{id}.json", text)
    return text[:107]


def sample(ctx, number, index, pos):
    paths, cases, jobs, streams, folder, collect = ctx
    job = jobs[number]
    spec = cases[job["case"]]
    source = folder / spec["input"]["path"]
    oracle = (folder / spec["output"]["path"]).read_bytes()
    base = paths["commands"][job["program"]][:]
    if "entry" in job:
        base[-1] = str(Path(base[-1]).with_name(job["entry"]))
    argv = base + [s.replace("{polars_root}", paths["polars_root"]) for s in job["args"]]
    with tempfile.TemporaryDirectory(dir=folder) as name:
        wd = Path(name)
        if job["mode"] == "file" and job["group"] != "redirect":
            (wd / source.name).symlink_to(source)
        event, raw = METER["trial"](
            argv, source, wd, job["mode"], job["group"] == "redirect", paths["time"], collect
        )
        remaining = sum(
            p.stat().st_size
            for p in wd.rglob("*")
            if p.is_file() and not p.is_symlink() and p != wd / "cost"
        )
        event.update(job=number, round=index, position=pos, remaining_bytes=remaining)
        out, err = raw["stdout"], raw["stderr"]
        passed = (
            not event["timeout"]
            and not event["memory"]
            and event["exit"] == 0
            and not err
            and out == oracle
            and event["output"] == "complete"
            and event["sent"] == (spec["input"]["bytes"] if job["mode"] == "pipe" else 0)
        )
        detail = {}
        if not passed:
            detail["prefix"] = preview(out, wd)
            detail["diagnostic"] = preview(err, wd)
            if out != oracle:
                detail["first_difference"] = next(
                    (i for i, (a, b) in enumerate(zip(out, oracle)) if a != b), min(len(out), len(oracle))
                )
        event["match"] = int(passed)
        for key in ("stdout", "stderr"):
            info = event[key]
            assert info == {"sha256": hashlib.sha256(raw[key]).hexdigest(), "bytes": len(raw[key])}
            if info not in streams:
                streams.append(info)
            event[key] = streams.index(info)
        for flag in ("timeout", "memory", "observed_timer"):
            event[flag] = int(event[flag])
        return [event[k] for k in COLUMNS], detail


def affinity(cpus):
    base = Path("/sys/devices/system/cpu")

    def get(cpu, key):
        return int((base / f"cpu{cpu}/topology" / key).read_text())

    return [
        dict(cpu=cpu, package=get(cpu, "physical_package_id"), core=get(cpu, "core_id")) for cpu in cpus
    ]


def run(paths, repo, data, dest, cpus, gate, pause):
    if not __debug__:
        raise RuntimeError("Use Python without -O")
    os.sched_setaffinity(0, set(cpus))
    assert len(set(cpus)) == len(cpus) == 8 and os.sched_getaffinity(0) == set(cpus)
    assert len({(c["package"], c["core"]) for c in affinity(cpus)}) == 8
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise ValueError("Use an empty results directory")
    IDENTITY["isolate"]()
    program_data = json.loads((ROOT / "programs.json").read_bytes())
    tools = program_data["programs"]
    timer = METER["executable"](paths["time"])
    for name, path in [("gnu_time", timer), ("prlimit", "/usr/bin/prlimit"), ("python", sys.executable)]:
        assert IDENTITY["file_sha"](path) == program_data[name]["sha256"], name
    IDENTITY["files"](paths, tools)
    versions = {n: IDENTITY["verify_version"](paths, n, v) for n, v in tools.items()}
    cases = CASES["generate"](data)
    jobs = list(COMMANDS["jobs"](cases))
    streams = []
    collect = runpy.run_path(str(repo / LATENCY))["collect"]
    ctx = paths, cases, jobs, streams, data, collect
    model = next(
        l.partition(":")[2].strip()
        for l in Path("/proc/cpuinfo").read_text().splitlines()
        if l.startswith("model name")
    )
    metadata = dict(
        started=now(),
        cpu_model=model,
        cpus=affinity(cpus),
        system=platform.system(),
        kernel=platform.release(),
        architecture=platform.machine(),
        python=platform.python_version(),
        seed=SEED,
        warmups=1,
        measured=5,
        env=METER["ENV"],
        limits=[METER["MAX_NS"], METER["MAX_KIB"]],
        timer=METER["TIME_SHA256"],
        hashes=locked(repo),
        versions=versions,
        cases=cases,
        jobs=jobs,
        streams=streams,
        columns=COLUMNS,
        failures=[],
        rounds=[],
    )

    def save():
        (dest / "evidence.json").write_text(
            json.dumps(metadata, ensure_ascii=False, separators=(",", ":")) + "\n"
        )

    def record(file, job, index, pos):
        row, detail = sample(ctx, job, index, pos)
        print(json.dumps(row, separators=(",", ":")), file=file, flush=True)
        if detail:
            metadata["failures"].append(dict(job=job, round=index, **detail))
        return row[-1]

    active = []
    with (dest / "probes.jsonl").open("x") as f:
        for job, spec in enumerate(jobs):
            if pause and pause.is_file():
                print("qualification paused", job, now(), flush=True)
                while pause.is_file():
                    time.sleep(1)
                print("qualification resumed", job, now(), flush=True)
            if "skip" not in spec:
                if record(f, job, -1, len(active) + len(metadata["failures"])):
                    active.append(job)
            if job % 28 == 27:
                print("probed", job + 1, "active", len(active), now(), flush=True)
                save()
    assert sum(jobs[j]["profile"] == "rjaq" for j in active) == 2 * len(cases)
    metadata["probed"] = now()
    print("eligible", len(active), "of", len(jobs), now(), flush=True)
    save()
    runpy.run_path(str(ROOT / "invalid.py"))["check"](ctx, sample, dest)
    metadata["invalid_checked"] = now()
    print("malformed checks complete", metadata["invalid_checked"], flush=True)
    save()
    if gate:
        while not gate.is_file():
            time.sleep(1)
    assert locked(repo) == metadata["hashes"]
    metadata["timing_started"] = now()
    rng = random.Random(SEED)
    with (dest / "samples.jsonl").open("x") as f:
        for index in range(6):
            rng.shuffle(active)
            for pos, job in enumerate(active):
                if not record(f, job, index, pos):
                    print("late mismatch", index, job, now(), flush=True)
                if (pos + 1) % 60 == 0:
                    print("round", index, pos + 1, now(), flush=True)
                    save()
            metadata["rounds"].append(now())
            print("done", index, now(), flush=True)
            save()
    assert cases == CASES["generate"](data)
    assert os.sched_getaffinity(0) == set(cpus)
    assert timer == METER["executable"](paths["time"])
    IDENTITY["files"](paths, tools)
    assert locked(repo) == metadata["hashes"]
    metadata["logs"] = {
        name: IDENTITY["file_sha"](dest / name)
        for name in ("probes.jsonl", "samples.jsonl", "invalid.json")
    }
    metadata["finished"] = now()
    save()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("paths", type=Path)
    p.add_argument("repo", type=Path)
    p.add_argument("data", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("cpus", help="comma-separated list of eight logical CPUs")
    p.add_argument("--gate", type=Path, help="after qualification, wait for this file before timing")
    p.add_argument(
        "--pause", type=Path, help="suspend qualification between commands while this file exists"
    )
    a = p.parse_args()
    run(
        json.loads(a.paths.read_bytes()),
        a.repo.resolve(),
        a.data.resolve(),
        a.dest.resolve(),
        [int(v) for v in a.cpus.split(",")],
        a.gate,
        a.pause,
    )
