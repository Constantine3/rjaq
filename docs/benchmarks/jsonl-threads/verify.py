"""Check public CLI samples offline and regenerate the complete comparison table."""
import argparse
import collections
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import runpy
from statistics import median
import tempfile

HERE = Path(__file__).resolve().parent
RUN = runpy.run_path(str(HERE / "sample.py"))
PEER = runpy.run_path(str(HERE / "peers/verify.py"))
EMPTY = hashlib.sha256(b"").hexdigest()
ENDPOINTS = ("release", "before", "default", "request")
CASES = ("field", "sparse", "skew", "outlier", "tiny", "repeat", "strings")
SIZES = (1, 2, 4, 8)


def positive(n):
    return type(n) is int and n > 0


def inputs(spec):
    assert tuple(spec) == CASES
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        assert RUN["GENERATE"](work) == spec
        PEER["check_inputs"](spec, work)


def identity(meta, repo, programs):
    assert meta["warmups"] == 1 and meta["samples"] == 5 and meta["seed"] == 308
    assert meta["columns"] == list(RUN["COLUMNS"])
    host = meta["host"]
    assert len(host["logical"]) == len(host["package_core"]) == 8
    assert len(set([*host["logical"], host["observer"]])) == 9
    assert len(set(map(tuple, [*host["package_core"], host["observer_core"]]))) == 9
    ids = meta["identities"]
    assert ids["timer"] == PEER["PIN"]
    assert set(ids["sources"]) == {"sample.py", "peers/meter.py", "peers/cases.py", RUN["LATENCY"]}
    for name, value in ids["sources"].items():
        assert RUN["sha"]((repo if name == RUN["LATENCY"] else HERE) / name) == value
    docs = json.loads((HERE / "peers/programs.json").read_bytes())["programs"]["rjaq"]
    builds = ids["programs"]
    assert set(builds) == {"release", "before", "candidate"}
    release = builds["release"]
    assert release["sha256"] == docs["sha256"] == docs["archive_sha256"] == RUN["STABLE"]
    assert release["tag"] == docs["tag"] and release["revision"] == docs["build"]
    assert len({p["sha256"] for p in builds.values()}) == 3
    for key, program in builds.items():
        assert positive(program["bytes"]) and re.fullmatch("[0-9a-f]{64}", program["sha256"])
        if key != "release":
            assert program["verdict"] == program["sha256"]
            assert all(re.fullmatch("[0-9a-f]{40}", program[s]) for s in ("commit", "tree"))
        if programs:
            path = programs[("release", "before", "candidate").index(key)]
            assert path.stat().st_size == program["bytes"] and RUN["sha"](path) == program["sha256"]
            if key != "release":
                assert RUN["sha"](path.with_name("rjaq.verdict")) == program["verdict"]
                assert RUN["code"](repo, program["commit"])["tree"] == program["tree"]


def dispatch():
    return {
        f"{case}/{mode}/{n}/{name}": (
            n if (case in ("field", "sparse", "skew", "outlier", "strings")
                  and mode == "file" and n > 1 and name == "request") else 0
        )
        for case in CASES for mode in ("file", "pipe") for n in SIZES for name in ("default", "request")
    }


def check(row, spec):
    for name in ("peak_kib", "wall_ns", "first_record_ns", "first_byte_ns", "exit_ns"):
        assert positive(row[name]), name
    for name in ("block_in", "block_out", "remaining_bytes", "user_us", "system_us", "sent"):
        assert type(row[name]) is int and row[name] >= 0, name
    assert row["first_byte_ns"] <= row["first_record_ns"] <= row["wall_ns"]
    assert row["exit_ns"] <= row["wall_ns"]
    assert row["timeout"] is row["timed_out"] is row["memory"] is False
    assert type(row["observed_timer"]) is bool and row["exit"] == 0
    assert row["output"] == "complete" and row["trailing_bytes"] == 0
    assert row["stdout"] == {k: spec["output"][k] for k in ("bytes", "sha256")}
    assert row["stderr"] == {"bytes": 0, "sha256": EMPTY}
    assert row["sent"] == (spec["input"]["bytes"] if row["input"] == "pipe" else 0)


def audit(meta, raw, repo, programs=None):
    identity(meta, repo, programs)
    inputs(meta["cases"])
    assert meta["dispatch"] == dispatch()
    groups = collections.defaultdict(list)
    assert hashlib.sha256(raw).hexdigest() == meta["sha256"]
    for line, expected in zip(raw.splitlines(), RUN["jobs"](meta["cases"]), strict=True):
        fields = json.loads(line)
        assert tuple(fields[:6]) == expected
        row = dict(zip(meta["columns"], fields, strict=True))
        check(row, meta["cases"][row["case"]])
        groups[expected[:4]].append(row)
    assert len(groups) == 224 and all([v["round"] for v in g] == list(range(6)) for g in groups.values())
    return groups


def report(groups, spec):
    out = io.StringIO()
    writer = csv.writer(out, delimiter="\t", lineterminator="\n")
    writer.writerow("case input cpus program started wall_ms first_ms cpu_ms cores mib_s rows_s rss_kib "
                    "min_ms max_ms max_block_in max_block_out max_remaining_bytes".split())
    for case in CASES:
        for mode in ("file", "pipe"):
            for n in SIZES:
                for endpoint in ENDPOINTS:
                    key = (case, mode, n, endpoint)
                    samples = groups[key][1:]
                    starts = dispatch().get("/".join(map(str, key)), "-")
                    wall = [v["wall_ns"] / 1e6 for v in samples]
                    cpu = [(v["user_us"] + v["system_us"]) / 1000 for v in samples]
                    first = median(v["first_record_ns"] for v in samples) / 1e6
                    cores = median(c / t for c, t in zip(cpu, wall, strict=True))
                    speed = spec[case]["input"]["bytes"] / (1 << 20) * 1000 / median(wall)
                    rate = spec[case]["input"]["rows"] * 1000 / median(wall)
                    data = [median(wall), first, median(cpu), cores, speed, rate]
                    peaks = [max(v[k] for v in samples) for k in ("block_in", "block_out", "remaining_bytes")]
                    writer.writerow([*key, starts, *[f"{x:.6f}" for x in data],
                                     median(v["peak_kib"] for v in samples),
                                     f"{min(wall):.6f}", f"{max(wall):.6f}", *peaks])
    return out.getvalue().encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--results", type=Path, default=HERE)
    parser.add_argument("--programs", nargs=3, type=Path, metavar=("RELEASE", "BEFORE", "CANDIDATE"))
    parser.add_argument("--write", action="store_true", help="save a new summary in the results folder")
    args = parser.parse_args()
    meta = json.loads((args.results / "manifest.json").read_bytes())
    raw = (args.results / "samples.jsonl").read_bytes()
    groups = audit(meta, raw, args.repo, args.programs)
    summary = report(groups, meta["cases"])
    dest = args.results / "summary.tsv"
    if args.write:
        with dest.open("xb") as f:
            f.write(summary)
    assert dest.read_bytes() == summary
    print("Verified 112 dispatch controls, 224 warm-ups, 1,120 measurements and 224 summaries")


if not __debug__:
    raise SystemExit("Run with Python assertions enabled")
if __name__ == "__main__":
    main()
