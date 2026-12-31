"""Validate every recorded row and regenerate the numerical breakdown. Run from the repository root."""
import hashlib
import json
from pathlib import Path
import random
from statistics import median

from sample import EMPTY, SCOPE, DEVEL, fixtures, jobs, output, probes, file_sha
from boundaries import cases, check, wire

HERE = Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / "programs.json").read_bytes())
PROFILES = MANIFEST["profiles"]
_, EXPECTED, INPUTS = fixtures()
ERRORS = {
    "disabled/high": (5, "spill_disabled"),
    "max-groups/two": (5, "group_limit_exceeded"),
    "unavailable/high": (2, "spill_io_error"),
    "late/late": (5, "invalid_input"),
}


def validate(job, sample):
    family, case, name, spec = job
    assert sample["job"] == "/".join(job[:3])
    answer = output(name, EXPECTED[case])
    assert sample["expected"] == hashlib.sha256(answer).hexdigest()
    assert sample["wall_ns"] > 0
    assert (sample["stdout"] == EMPTY) == (sample["bytes"] == 0)
    assert (sample["stderr"] == EMPTY) == (sample["error_bytes"] == 0)
    event = sample.get("event", {})
    key = f"{family}/{case}"
    if key in ERRORS:
        assert name in DEVEL and not sample["timeout"] and not sample["memory_limit"]
        assert (sample["exit"], sample["bytes"]) == (event["status"], 0)
        assert (event["status"], event["code"]) == ERRORS[key]
        if case == "late":
            assert (event["line"], event["byte"]) == (2049, 12)
        return "expected-error"
    if case == "late":
        assert family == "scope" and sample["match"] is None
        return "reject-empty" if sample["exit"] and not sample["bytes"] and not (
            sample["timeout"] or sample["memory_limit"]) else "other"
    complete = (sample["exit"] == 0 and not sample["timeout"] and not sample["memory_limit"]
                and sample["stdout"] == sample["expected"] and sample["bytes"] == len(answer))
    if spec.get("limit"):
        assert complete and event["kind"] == "group-stats" and not event["materialized"]
        assert event["input_rows"] == INPUTS[case][2] and event["group_count"] == len(EXPECTED[case])
        assert event["output_rows"] == 1 and event["output_bytes"] == len(answer)
        assert 0 < event["peak_bytes"] <= event["limit_bytes"] == spec["limit"]
        spills = family == "minimum" or case == "high"
        for field in ("spill_bytes", "merge_write_bytes", "merge_passes"):
            assert (event[field] > 0) == spills
    else:
        complete = complete and not sample["error_bytes"]
    assert sample["match"] == complete
    if complete:
        assert sample["peak_kib"] > 0
        return "match"
    if sample["timeout"]:
        return "timeout"
    if sample["memory_limit"]:
        return "rss-limit"
    return "error" if sample["exit"] else "different"


def read(label, untimed=False):
    log = HERE / (label + ".jsonl")
    info = json.loads((HERE / (label + ".json")).read_bytes())
    assert file_sha(log) == info["samples"]
    assert file_sha(HERE / "sample.py") == info["sampler"]
    assert file_sha(HERE / "programs.json") == info["programs"]
    assert {k: list(v) for k, v in INPUTS.items()} == info["inputs"]
    assert info["seed"] == 617 and len(set(info["cpus"])) == (8 if label == "eight" else 1)
    rounds = [-1] if untimed else range(6)
    schedule = list(probes(PROFILES) if untimed else jobs(PROFILES))
    assert info["jobs"] == len(schedule) == len(set(j[:3] for j in schedule))
    rng = random.Random(info["seed"])
    lines = iter(log.read_text().splitlines())
    for index in rounds:
        rng.shuffle(schedule)
        for job in schedule:
            row = json.loads(next(lines))
            assert row["round"] == index
            yield row, validate(job, row)
    assert next(lines, None) is None


def summarize(label):
    rows = {}
    for row, verdict in read(label):
        rows.setdefault(row["job"], []).append((verdict, row))
    summary = {}
    for key, samples in sorted(rows.items()):
        assert len(samples) == 6 and samples[0][1]["round"] == 0
        outcomes = [verdict for verdict, _ in samples]
        if not all(v == "match" for v in outcomes):
            summary[key] = dict(outcomes=outcomes)
            continue
        data = [row for _, row in samples[1:]]
        summary[key] = {metric: median(x[metric] for x in data) for metric in ("wall_ns", "peak_kib")}
        if "event" in data[0]:
            for metric in ("peak_bytes", "spill_bytes", "merge_write_bytes", "merge_passes"):
                values = {x["event"][metric] for x in data}
                assert len(values) == 1
                summary[key][metric], = values
    return summary


def survey():
    observations = {s["job"]: dict(result=v, status=s["exit"], bytes=s["bytes"])
                    for s, v in read("pilot", True)}
    out = {}
    for name, spec in PROFILES.items():
        scope = {case: observations[f"scope/{case}/{name}"] for case in SCOPE}
        qualified = all(scope[k]["result"] == "match" for k in ("boolean", "escaped"))
        assert qualified == (not spec["exclusion"])
        out[name] = dict(observed=MANIFEST["programs"][spec["program"]].get("observed", "2026-12-31"),
                         decision=spec["exclusion"] or "time-boolean-workloads",
                         framing=spec["framing"], probes=scope)
    return out


def boundaries():
    lines = iter((HERE / "boundaries.jsonl").read_text().splitlines())
    counts = {}
    for name in DEVEL:
        done = 0
        for label, keys, amount, broken in cases():
            answer = wire([dict(id=k, n=keys.count(k), t=0) for k in dict.fromkeys(keys)])
            for direct in (True, False):
                row = json.loads(next(lines))
                assert (row["program"], row["case"], row["budget"], row["malformed"], row["mode"]) == (
                    name, label, amount, broken, "stdout" if direct else "file")
                check(name, label, amount, broken, direct, row["status"], row["stdout"].encode(),
                      None if row["dest"] is None else row["dest"].encode(), row["stderr"], answer, len(keys))
                done += 1
        counts[name] = done
    assert next(lines, None) is None
    return counts


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    result = dict(boundaries=boundaries(), survey=survey(), single=summarize("single"), eight=summarize("eight"))
    print(json.dumps(result, indent=2, ensure_ascii=False))
