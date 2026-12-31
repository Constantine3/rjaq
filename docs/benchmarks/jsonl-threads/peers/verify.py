"""Recompute the survey offline. No tool downloads, installations or peer commands."""

import argparse
import hashlib
import json
import random
import re
import runpy
import tempfile
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
RUN = runpy.run_path(str(ROOT / "run.py"))
PIN = "8f691f006f1e922e59889531a641409df3652f95095bf492191dfac1c61c57ab"
EMPTY = hashlib.sha256(b"").hexdigest()
SHA = re.compile(r"[0-9a-f]{64}")
REV = re.compile(r"[0-9a-f]{40}")
CASES = ("field", "sparse", "skew", "outlier", "tiny", "repeat", "strings")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_inputs(inputs, folder):
    """Derive the oracle independently from each parsed value, including full mixed UTF-8."""
    expected = {}
    for key in CASES:
        spec = inputs[key]
        source = (folder / spec["input"]["path"]).read_bytes()
        output = (folder / spec["output"]["path"]).read_bytes()
        for artifact, info in [(source, spec["input"]), (output, spec["output"])]:
            assert len(artifact) == info["bytes"] and digest(artifact) == info["sha256"]
            assert artifact.endswith(b"\n") and artifact.count(b"\n") == info["rows"]
        values = []
        for i, raw in enumerate(source.splitlines()):
            row = json.loads(raw)
            if key in ("tiny", "repeat"):
                assert row == {"n": (["a", 0, "雪"] if key == "tiny" else [2, 1048576, 1])[i]}
            else:
                width = 48
                if (key, i) == ("skew", 0):
                    width = 393216
                if (key, i) == ("outlier", 16384):
                    width = 524288
                assert list(row) == ["n", "ok", "pad"]
                assert row["n"] == 1 + i % 31 and row["ok"] is (i % 32 == 0)
                assert row["pad"] == "a" * width
            n = row["n"]
            if key == "sparse":
                assert spec["filter"] == "select(.ok) | .n"
                if not row["ok"]:
                    continue
            elif key in ("strings", "repeat"):
                assert spec["filter"] == '"x" * .n'
                n = "x" * n
            else:
                assert spec["filter"] == ".n"
            values.append((json.dumps(n, ensure_ascii=False) + "\n").encode("utf-8"))
        assert spec["input"]["rows"] == (3 if key in ("tiny", "repeat") else 32768)
        assert output == b"".join(values)
        expected[key] = (len(output), digest(output))
    assert inputs["field"]["input"] == inputs["sparse"]["input"] == inputs["strings"]["input"]
    assert (
        inputs["field"]["output"]["sha256"]
        == inputs["skew"]["output"]["sha256"]
        == inputs["outlier"]["output"]["sha256"]
    )
    return expected


def check_sources(meta, repo):
    inventory = json.loads((ROOT / "programs.json").read_bytes())
    tools = inventory["programs"]
    all_tools = tools | inventory["excluded"]
    assert set(inventory["excluded"]) == {"jqp", "jless", "gron", "jsonl-cli", "jlif", "jsrmx"}
    assert len(tools) == 35 and set(tools) == set(RUN["COMMANDS"]["TOOLS"]) == set(meta["versions"])
    assert set(json.loads((ROOT / "paths.example.json").read_bytes())["commands"]) == set(tools)
    assert meta["timer"] == inventory["gnu_time"]["sha256"] == RUN["METER"]["TIME_SHA256"] == PIN
    assert inventory["date"] == "2026-12-31"
    for runtime in ("prlimit", "python", "gnu_time"):
        data = inventory[runtime]
        assert SHA.fullmatch(data["sha256"]) and data["bytes"] > 0 and data["elf_id"]
    deps = json.loads((ROOT / "package-lock.json").read_bytes())["packages"]
    npm = {"ndjson-cli": "ndjson-cli", "jsonfilter": "jsonfilter", "jora": "jora-cli"}
    for name, tool in all_tools.items():
        assert tool["documentation"].startswith("https://")
        check = tool["latest_check"]
        assert check["status"] == "200" and check["observed_utc"].startswith(inventory["date"])
        if name not in npm:
            assert check["resolved"].rstrip("/") == tool["release"], name
        if name in inventory["excluded"]:
            assert tool["reason"]
        if name == "jsonl-cli":
            continue
        assert REV.fullmatch(tool["build"]) and SHA.fullmatch(tool["doc_sha256"])
        assert REV.fullmatch(tool["blob"]) and tool["tag"]
        if name not in tools:
            continue
        if name in npm:
            recorded = deps["node_modules/" + npm[name]]
            assert recorded["integrity"] == tool["integrity"] and recorded["version"] == tool["tag"]
            assert recorded["resolved"] == tool["url"] and check["resolved"] == tool["latest"]
            assert SHA.fullmatch(tool["tree_sha256"]) and SHA.fullmatch(tool["node"]["sha256"])
        assert tool["version_output"] == meta["versions"][name]
        assert SHA.fullmatch(tool["sha256"]) and SHA.fullmatch(tool["archive_sha256"])
        assert "build_id" in tool and tool["bytes"] > 0
    assert SHA.fullmatch(tools["ndjson-cli"]["split_sha256"])
    stable = tools["rjaq"]
    assert (
        digest((stable["sha256"] + "  rjaq-linux-x86_64\n").encode())
        == stable["formula"]["checksums_sha256"]
    )
    assert meta["hashes"] == RUN["locked"](repo)
    return inventory


def decode(rows, columns):
    return [dict(zip(columns, json.loads(line), strict=True)) for line in rows.splitlines()]


def test_row(row, job_id, index, pos, jobs, streams, cases, reference):
    job = jobs[job_id]
    assert (job_id, index, pos) == (row["job"], row["round"], row["position"])
    assert "skip" not in job and job["args"]
    assert 0 < row["exit_ns"] <= row["wall_ns"]
    assert row["user_us"] >= 0 and row["system_us"] >= 0 and row["remaining_bytes"] >= 0
    assert all(row[k] in (0, 1) for k in ("match", "timeout", "memory", "observed_timer"))
    assert 0 <= row["stdout"] < len(streams) and 0 <= row["stderr"] < len(streams)
    stdout = streams[row["stdout"]]
    stderr = streams[row["stderr"]]
    first, byte = row["first_record_ns"], row["first_byte_ns"]
    assert (byte is None) == (stdout["bytes"] == 0)
    if byte is not None:
        assert 0 < byte <= row["wall_ns"]
    if first is not None:
        assert byte <= first <= row["wall_ns"]
    assert 0 <= row["trailing_bytes"] <= stdout["bytes"]
    assert row["output"] in ("invalid-first-record", "empty", "complete", "incomplete")
    sent = cases[job["case"]]["input"]["bytes"] if job["mode"] == "pipe" else 0
    assert 0 <= row["sent"] <= sent
    if row["peak_kib"] is not None:
        assert row["block_in"] >= 0 and row["block_out"] >= 0
        assert bool(row["memory"]) == (row["peak_kib"] > 4 * 1024 * 1024)
    else:
        assert row["timeout"] or row["memory"]
    if row["timeout"]:
        reason = "timeout"
    elif row["memory"]:
        reason = "RSS"
    elif row["exit"] != 0:
        reason = "exit"
    elif (stdout["bytes"], stdout["sha256"]) != reference[job["case"]]:
        reason = "bytes"
    elif stderr["bytes"]:
        reason = "stderr"
    elif row["sent"] != sent:
        reason = "input"
    else:
        reason = "match"
        assert first is not None and row["output"] == "complete" and row["trailing_bytes"] == 0
        assert 0 < row["peak_kib"] <= 4 * 1024 * 1024 and row["wall_ns"] <= 120_000_000_000
    assert bool(row["match"]) == (reason == "match")
    return reason


def review_malformed(meta, data):
    """Distinguish byte-for-byte errors from prefix-only correspondence."""
    notes = data["notes"].copy()
    jobs = meta["jobs"]
    audit = {}
    # Decode the malformed row independently. Python versions disagree on
    # whether to point at the comma or the bracket. The CLI byte stays exact.
    bad = b'{"n":2,"ok":true,"tail":[1,]}\n'
    try:
        json.loads(bad)
    except json.JSONDecodeError as error:
        assert error.lineno == 1 and error.pos in (26, 27)
    else:
        raise ValueError("malformed control accepted")
    specs, expected = {}, {}
    leading = dict(field=3, sparse=3, skew=7, outlier=9, tiny="雪", repeat=5, strings=3)
    assert tuple(leading) == CASES
    for name, n in leading.items():
        path = meta["cases"][name]["input"]["path"]
        value = "x" * n if name in ("strings", "repeat") else n
        prefix = (json.dumps(value, ensure_ascii=False) + "\n").encode()
        first = json.dumps({"n": n, "ok": True}, ensure_ascii=False, separators=(",", ":"))
        data_bytes = first.encode() + b"\n" + bad + b'{"n":17,"ok":true}\n'
        specs[name] = {"input": {"bytes": len(data_bytes), "path": path}}
        expected[name] = (len(prefix), digest(prefix))
    streams = data["streams"]
    for stream in streams:
        assert stream["bytes"] >= 0 and SHA.fullmatch(stream["sha256"])
        assert (stream["bytes"] == 0) == (stream["sha256"] == EMPTY)
    indexes = [j for j, job in enumerate(jobs) if "skip" not in job]
    assert len(indexes) == len(data["rows"])
    for pos, (j, raw) in enumerate(zip(indexes, data["rows"], strict=True)):
        job = jobs[j]
        case = job["case"]
        row = dict(zip(meta["columns"], raw, strict=True))
        test_row(row, j, -3, pos, jobs, streams, specs, expected)
        out = streams[row["stdout"]]
        err = streams[row["stderr"]]
        prefix = (out["bytes"], out["sha256"]) == expected[case]
        if not row["match"]:
            note = notes.pop(str(j))
            if not prefix:
                assert "first_difference" in note and 0 <= note["first_difference"] <= min(
                    out["bytes"], expected[case][0]
                )
        path = specs[case]["input"]["path"] + ": " if job["mode"] == "file" else ""
        expected_error = f"Error: {path}input starting at line 2: expected JSON value at byte 27\n".encode()
        exact = (
            prefix
            and row["exit"] == 5
            and err == dict(bytes=len(expected_error), sha256=digest(expected_error))
        )
        if row["timeout"] or row["memory"]:
            status = "limit"
        elif row["exit"] == 0:
            status = "success"
        elif exact:
            status = "exact"
        elif prefix and err["bytes"]:
            status = "prefix"
        else:
            status = "different"
        if job["profile"] == "rjaq":
            assert status == "exact"
        audit[j] = status
    assert not notes
    return audit


def check_preflight(meta, exact):
    """The interrupted sequence is accounted for independently, never in the medians."""
    data = json.loads((ROOT / "preflight.json").read_bytes())
    assert data["columns"] == meta["columns"]
    assert len({(r["core"], r["package"]) for r in data["cpus"]}) == 8
    assert data["seed"] == meta["seed"] and data["started"] < data["stopped"]
    assert all(meta["hashes"][key] == value for key, value in data["hashes"].items() if key != "run.py")
    assert SHA.fullmatch(data["hashes"]["run.py"])
    jobs = meta["jobs"]
    active = []
    all_ids = [j for j, job in enumerate(jobs) if "skip" not in job]

    def checked(record, j, index, pos):
        row = dict(zip(data["columns"], record, strict=True))
        return test_row(row, j, index, pos, jobs, data["streams"], meta["cases"], exact)

    for pos, (j, row) in enumerate(zip(all_ids, data["probes"], strict=True)):
        if checked(row, j, -1, pos) == "match":
            active.append(j)
    rng = random.Random(data["seed"])
    assert len(active) < len(data["samples"]) < 2 * len(active)
    for i, raw in enumerate(data["samples"]):
        index, pos = divmod(i, len(active))
        if pos == 0:
            rng.shuffle(active)
        assert checked(raw, active[pos], index, pos) == "match"
    return dict(probes=len(all_ids), warmups=len(active), interrupted=len(data["samples"]) - len(active))


def summarize(rows, size):
    def med(fn):
        return median(fn(row) for row in rows)

    def value(k):
        return med(lambda r: r[k])

    def cpu(r):
        return r["user_us"] + r["system_us"]

    return {
        "wall_ns": value("wall_ns"),
        "first_ns": value("first_record_ns"),
        "user_us": value("user_us"),
        "system_us": value("system_us"),
        "cpu_us": med(cpu),
        "core_equivalents": round(med(lambda r: 1000 * cpu(r) / r["wall_ns"]), 5),
        "mib_per_s": round(med(lambda r: size * 1e9 / (1 << 20) / r["wall_ns"]), 5),
        "peak_kib": value("peak_kib"),
        "block_in": value("block_in"),
        "block_out": value("block_out"),
        "remaining_bytes": value("remaining_bytes"),
    }


def verify(dest, repo, work=None):
    if not __debug__:
        raise RuntimeError("Use Python without -O")
    meta = json.loads((dest / "evidence.json").read_bytes())
    assert meta["started"] <= meta["probed"] <= meta["timing_started"] <= meta["finished"]
    assert [meta["timing_started"], *meta["rounds"], meta["finished"]] == sorted(
        [meta["timing_started"], *meta["rounds"], meta["finished"]]
    )
    assert len(meta["rounds"]) == 6 and meta["warmups"] == 1 and meta["measured"] == 5
    assert (meta["seed"], meta["columns"]) == (308, list(RUN["COLUMNS"]))
    assert meta["env"] == RUN["METER"]["ENV"] and meta["limits"] == [120_000_000_000, 4194304]
    assert len({row["cpu"] for row in meta["cpus"]}) == 8 == len(meta["cpus"])
    assert len({(row["package"], row["core"]) for row in meta["cpus"]}) == 8
    inventory = check_sources(meta, repo)
    with tempfile.TemporaryDirectory(dir=work) as child:
        folder = Path(child)
        cases = RUN["CASES"]["generate"](folder)
        assert list(cases) == list(meta["cases"]) == list(CASES)
        assert cases == meta["cases"]
        expected = check_inputs(cases, folder)
    jobs = meta["jobs"]
    assert jobs == list(RUN["COMMANDS"]["jobs"](cases))
    assert len({(j["profile"], j["mode"], j["case"]) for j in jobs}) == len(jobs) == 518
    streams = meta["streams"]
    assert len({tuple(r.values()) for r in streams}) == len(streams)
    for s in streams:
        assert SHA.fullmatch(s["sha256"]) and s["bytes"] >= 0
        assert (s["bytes"] == 0) == (s["sha256"] == EMPTY)
    files = {}
    assert set(meta["logs"]) == {"probes.jsonl", "samples.jsonl", "invalid.json"}
    for path, sha in meta["logs"].items():
        raw = (dest / path).read_bytes()
        assert sha == digest(raw), path
        if path == "invalid.json":
            assert meta["probed"] <= meta["invalid_checked"] <= meta["timing_started"]
            invalid = review_malformed(meta, json.loads(raw))
        else:
            files[path] = decode(raw, meta["columns"])
    failures = {(r["job"], r["round"]): r for r in meta["failures"]}
    assert len(failures) == len(meta["failures"])
    observed = Counter()
    used = set()

    def checked(row, j, i, pos):
        outcome = test_row(row, j, i, pos, jobs, streams, cases, expected)
        observed[i] += row["observed_timer"]
        used.update((row["stdout"], row["stderr"]))
        if outcome != "match":
            detail = failures.pop((j, i))
            stream = streams[row["stdout"]]
            reference = expected[jobs[j]["case"]]
            if stream["sha256"] != reference[1]:
                assert 0 <= detail["first_difference"] <= min(stream["bytes"], reference[0])
            assert (stream["bytes"] == 0) == (detail["prefix"] == "")
            assert (streams[row["stderr"]]["bytes"] == 0) == (detail["diagnostic"] == "")
        return outcome

    checks = runpy.run_path(str(ROOT / "audit.py"))["audit"](meta, files["probes.jsonl"], work, dest)
    earlier = check_preflight(meta, expected)
    results = {}
    active = []
    probes = iter(files["probes.jsonl"])
    count = 0
    for j, job in enumerate(jobs):
        if "skip" in job:
            results[j] = {"outcome": job["skip"]}
            continue
        row = next(probes)
        reason = checked(row, j, -1, count)
        count += 1
        if reason == "match":
            active.append(j)
        else:
            results[j] = {"outcome": reason, "exit": row["exit"]}
    assert next(probes, None) is None
    batches = {j: [] for j in active}
    samples = iter(files["samples.jsonl"])
    rng = random.Random(meta["seed"])
    for i in range(6):
        rng.shuffle(active)
        for pos, j in enumerate(active):
            row = next(samples)
            checked(row, j, i, pos)
            batches[j].append(row)
    assert next(samples, None) is None and not failures and used == set(range(len(streams)))
    for j, batch in batches.items():
        if not all(r["match"] for r in batch):
            results[j] = {
                "outcome": "unstable",
                "failed_rounds": [r["round"] for r in batch if not r["match"]],
            }
        else:
            size = cases[jobs[j]["case"]]["input"]["bytes"]
            results[j] = dict(outcome="match", **summarize(batch[1:], size))
    assert observed[-1] > 0 and all(observed[i] > 0 for i in range(6))
    assert all(results[j]["outcome"] == "match" for j, job in enumerate(jobs) if job["profile"] == "rjaq")
    assert set(results) == set(range(len(jobs)))
    rows = [results[j] for j in range(len(jobs))]
    for j, outcome in invalid.items():
        rows[j]["invalid"] = outcome
    counts = Counter(row["outcome"] for row in rows)
    groups = {}
    for name in ("identical", "explicit", "native", "redirect"):
        ids = [j for j, job in enumerate(jobs) if job["group"] == name]
        groups[name] = dict(
            total=len(ids),
            executed=sum("skip" not in jobs[j] for j in ids),
            valid_matches=sum(results[j]["outcome"] == "match" for j in ids),
            displayed=sum(
                results[j]["outcome"] == "match" and results[j]["invalid"] in ("prefix", "exact")
                for j in ids
            ),
        )
    return dict(
        programs=len(inventory["programs"]),
        profiles=len(RUN["COMMANDS"]["PROFILES"]),
        jobs=len(jobs),
        probes=count,
        warmups=len(active),
        measured=5 * len(active),
        counts=counts,
        malformed=Counter(invalid.values()),
        accepted_malformed=Counter(r["invalid"] for r in rows if r["outcome"] == "match"),
        independent=checks,
        preflight=earlier,
        groups=groups,
        observed_timer=dict(observed),
        summary=rows,
    )


def repo_root():
    return next((p for p in ROOT.parents if (p / RUN["LATENCY"]).is_file()), Path.cwd())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=repo_root())
    parser.add_argument("--results", type=Path, default=ROOT)
    parser.add_argument("--write", action="store_true", help="emit a fresh numerical summary on stdout")
    options = parser.parse_args()
    summary = verify(options.results, options.repo)
    raw = json.dumps(summary, separators=(",", ":")) + "\n"
    if options.write:
        print(raw, end="")
    else:
        if raw.encode() != (options.results / "summary.json").read_bytes():
            raise ValueError("saved summary differs")
        print(f"Verified {summary['probes']} probes and {summary['measured']} measured samples")
