"""Recheck conditional counts with local, identified programs and a pinned SWE fixture."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import shutil
import subprocess
import re
import zipfile
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = ["docs/benchmarks/conditional-counts", "scripts"]
from cases import CASES, CLI, QUERY, fixtures, output
from stable_trials import environment, trial, file_sha

DEVEL = ("before", "after")
SCOPE = ("boolean", "escaped", "missing", "truthy", "late")
EMPTY = hashlib.sha256(b"").hexdigest()


def verify_support(paths, manifest):
    wheel_paths = [Path(f) for f in paths["polars_wheels"]]
    if sorted(map(file_sha, wheel_paths)) != sorted(manifest["programs"]["polars"]["wheels"]):
        raise ValueError("Polars wheel mismatch")
    root = Path(paths["polars_root"])
    contents = set()
    for wheel in wheel_paths:
        with zipfile.ZipFile(wheel) as dist:
            for item in dist.infolist():
                if not item.filename.startswith(("polars/", "_polars_runtime_")) or item.is_dir():
                    continue
                installed = root / item.filename
                if hashlib.sha256(dist.read(item)).hexdigest() != file_sha(installed):
                    raise ValueError("installed wheel content mismatch")
                contents.add(installed.relative_to(root))
    installed = {f.relative_to(root) for pkg in ("polars", "_polars_runtime_32")
                 for f in (root / pkg).rglob("*") if f.is_file() and "__pycache__" not in f.parts}
    if not contents or installed != contents:
        raise ValueError("unexpected files in Polars")
    stable = manifest["programs"]["rjaq"]
    formula = Path("Formula/rjaq.rb").read_text()
    if f'url "{stable["url"]}"' not in formula or f'sha256 "{stable["sha256"]}"' not in formula:
        raise ValueError("release and formula differ")
    for name, spec in manifest["programs"].items():
        if "loader" not in spec:
            continue
        cmd = paths["commands"][name]
        with tempfile.TemporaryDirectory() as tmp:
            probe = subprocess.run([*cmd[:-1], "--list", cmd[-1]], check=True, capture_output=True,
                                   text=True, cwd=tmp, timeout=10, env=environment(Path(tmp)))
        libraries = [Path(cmd[0])]
        for line in probe.stdout.splitlines():
            if re.fullmatch(r"\s*(?:linux-vdso\.so\.\d+ )?\(0x[0-9a-f]+\)", line):
                continue
            library = re.fullmatch(r"\s*\S+ => (/.+?) \(0x[0-9a-f]+\)", line)
            if not library:
                raise ValueError(f"unexpected loader output for {name}")
            dep = Path(library[1])
            if dep.resolve(strict=True) != libraries[0].resolve(strict=True):
                libraries.append(dep)
        digests = {lib.name: file_sha(lib) for lib in libraries}
        if probe.stderr or len(digests) != len(libraries) or digests != spec["loader"]:
            raise ValueError(f"dependency mismatch for {name}")


def programs(paths):
    manifest = json.loads((HERE / "programs.json").read_bytes())
    commands = paths["commands"]
    for name, identity in manifest["programs"].items():
        cmd = commands[name]
        program = Path(cmd[-1])
        if name == "polars":
            program, = Path(paths["polars_root"]).glob("_polars_runtime*/*.so")
            if file_sha(Path(cmd[0])) != identity["python"]:
                raise ValueError("Python interpreter mismatch")
        if file_sha(program) != identity["sha256"]:
            raise ValueError(f"program mismatch for {name}")
        if "loader" in identity:
            if len(cmd) != 4 or cmd[1] != "--library-path":
                raise ValueError(f"loader command for {name}")
            loader = Path(cmd[0])
            if file_sha(loader) != identity["loader"][loader.name]:
                raise ValueError(f"loader mismatch for {name}")
    verify_support(paths, manifest)
    return manifest["profiles"]


def jobs(profiles):
    for case in CASES:
        for name, spec in profiles.items():
            if spec["exclusion"]:
                continue
            family = ("framed" if spec["framing"] != "exact" else
                      "identical" if name in CLI or name in DEVEL else "native-" + spec["transport"])
            yield family, case, name, spec
            if name in (*DEVEL, "rjaq"):
                yield "native-file", case, name, dict(spec, args=spec["args"] + ["{input}"], transport="file")
        for name in DEVEL:
            for group, flags in (("bounded", []), ("stats-off", []), ("disabled", ["--no-spill"])):
                yield group, case, name, budget(profiles[name], 65536, flags, group != "stats-off")
    for name in DEVEL:
        for group, amount in (("minimum", 1024), ("roomy", 16 << 20)):
            yield group, "two", name, budget(profiles[name], amount, [])


def budget(profile, limit, flags, stats=True):
    diagnostic = ["--group-stats", "--json-errors"] if stats else []
    args = ["-cs", *diagnostic, "--max-group-bytes", str(limit), *flags, QUERY]
    return dict(profile, args=args, limit=limit if stats else None)


def probes(profiles):
    for name, profile in profiles.items():
        for case in SCOPE + (CASES if name in ("jsift", "zq") else ()):
            yield "scope", case, name, profile
    for name in DEVEL:
        for group, case, flags in (("late", "late", ["--no-spill"]),
                                   ("unavailable", "high", ["--spill-dir", "missing"]),
                                   ("max-groups", "two", ["--max-groups", "1"])):
            yield group, case, name, budget(profiles[name], 65536, flags)


def sample(job, work, paths, expected, inputs, index):
    family, case, name, spec = job
    key = "/".join((family, case, name))
    with tempfile.TemporaryDirectory(dir=work) as scratch:
        wd = Path(scratch)
        source = wd / "status.jsonl"
        os.link(work / case, source)
        argv = paths["commands"][spec["program"]] + [
            x.replace("{input}", source.name).replace("{polars_root}", paths["polars_root"]) for x in spec["args"]]
        obs = trial(argv, source, spec["transport"], wd, index)
        out, err = wd / "stdout", wd / "stderr"
        answer = output(name, expected[case])
        obs.update(job=key, bytes=out.stat().st_size, error_bytes=err.stat().st_size,
                   expected=hashlib.sha256(answer).hexdigest())
        if spec.get("limit") and 0 < obs["error_bytes"] < 4096:
            obs["event"] = json.loads(err.read_bytes())
        valid = (not obs["exit"] and not obs["timeout"] and not obs["memory_limit"]
                 and obs["stdout"] == obs["expected"] and obs["bytes"] == len(answer))
        if spec.get("limit"):
            e = obs.get("event", {})
            valid = (valid and e.get("limit_bytes") == spec["limit"] and 0 < e["peak_bytes"] <= spec["limit"]
                     and e["output_bytes"] == len(answer) and e["output_rows"] == 1
                     and e["group_count"] == len(expected[case]) and not e["materialized"]
                     and e["input_rows"] == inputs[case][2]
                     and (e["spill_bytes"] > 0) == (family == "minimum" or case == "high"))
        else:
            valid = valid and obs["stderr"] == EMPTY
        obs["match"] = valid if case != "late" else None
        if not valid and not spec.get("limit") and obs["error_bytes"]:
            with err.open("rb") as src:
                obs["diagnostic"] = src.read(128).decode(errors="replace").replace(str(wd), "{work}")
        return obs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path)
    parser.add_argument("traces", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("cpus", type=int, nargs="+")
    parser.add_argument("--probes", action="store_true")
    args = parser.parse_args()
    paths = json.loads(args.paths.read_bytes())
    profiles = programs(paths)
    os.sched_setaffinity(0, args.cpus)
    if len(args.cpus) not in (1, 8) or sorted(os.sched_getaffinity(0)) != sorted(args.cpus):
        raise ValueError("expected one or eight available CPUs")
    data, expected, inputs = fixtures()
    seed = 617
    start = datetime.now(timezone.utc).isoformat()
    randomizer = random.Random(seed)
    runs = list(probes(profiles) if args.probes else jobs(profiles))
    with tempfile.TemporaryDirectory(dir=args.destination.parent) as scratch, args.destination.open("x") as log:
        work = Path(scratch)
        for case, (sha, size, _) in inputs.items():
            source = work / case
            if case == "public":
                shutil.copyfile(args.traces, source)
            else:
                source.write_bytes(data[case])
            if source.stat().st_size != size or file_sha(source) != sha:
                raise ValueError(f"fixture mismatch for {case}")
            source.chmod(0o400)
        for index in ([-1] if args.probes else range(6)):
            # All jobs get one warm-up (round zero), then five measurements.
            randomizer.shuffle(runs)
            for job in runs:
                row = sample(job, work, paths, expected, inputs, index)
                print(json.dumps(row, separators=(",", ":"), ensure_ascii=False), file=log, flush=True)
                if not row["match"] or job[1] == "public":
                    print(row["job"], index, row["exit"], row["match"], row["wall_ns"], flush=True)
        for case, (sha, _, _) in inputs.items():
            if file_sha(work / case) != sha:
                raise ValueError(f"changed fixture {case}")
    programs(paths)
    support = ["Formula/rjaq.rb", "scripts/stable_trials.py", "scripts/stable_evidence.py",
               "scripts/release_bench.py", "docs/benchmarks/conditional-counts/cases.py",
               "docs/benchmarks/repeated-counts/plan.py"]
    cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
               if line.startswith("model name"))
    info = dict(cpu=cpu, support={f: file_sha(Path(f)) for f in support},
                gnu_time=file_sha(Path(paths.get("time", "/usr/bin/time"))), start=start, end=datetime.now(timezone.utc).isoformat(), system=platform.uname().system,
                kernel=platform.release(), arch=platform.machine(), python=platform.python_version(),
                seed=seed, cpus=args.cpus, jobs=len(runs), inputs=inputs, samples=file_sha(args.destination),
                programs=file_sha(HERE / "programs.json"), sampler=file_sha(Path(__file__)))
    args.destination.with_suffix(".json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
