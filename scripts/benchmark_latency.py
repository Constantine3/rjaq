"""Read the separate, dated pipe observation without changing the stable timing log."""

from datetime import UTC, date, datetime
from math import isfinite
from pathlib import Path

from benchmark_history import load_inventory
from stable_evidence import CLI, SEED, WORKLOADS, digest, read_json, require, sha

# These original files are pinned in benchmark-history.tsv. A new release needs a
# reviewed observation of its own. Never retarget the previous bytes to a new CLI.
DIRECTORY = "benchmarks/latency-2026-12-31"
MANIFEST = f"{DIRECTORY}/manifest.json"
RAW = f"{DIRECTORY}/samples.jsonl"
RUNS = 100


def validate(header, rows, comparison):
    case = WORKLOADS["projection"]
    require(comparison["channel"] == "stable" and comparison["highlight"] == "projection",
            "Latency requires a verified stable projection")
    observed = date.fromisoformat(header["date"])
    require(DIRECTORY.endswith("-" + header["date"])
            and date.fromisoformat(comparison["date"]) <= observed <= datetime.now(UTC).date()
            and header["cpu"] == comparison["cpu"] and header["affinity"] == comparison["cpus"]
            and header["seed"] == SEED and header["warmup"] == 1
            and header["rounds"] == {"regular": RUNS, "pause": 5}, "Unexpected latency conditions")
    require(header["args"] == case["args"] and header["full_input_sha256"] == case["sha256"]
            and header["full_output_sha256"] == case["output"], "Wrong projection input or filter")
    require(set(header["tools"]) == set(CLI), "Unexpected latency tools")
    for name, tool in header["tools"].items():
        if name == "jaq":
            # The two surveys straddle a jaq release. Its separate receipt is
            # pinned by the manifest digest in the reviewed inventory.
            require(digest(tool["sha256"]) and tool["sha256"] != comparison["cli"][name]["sha256"]
                    and tool["files"] == {} and tool["url"] ==
                    f"https://github.com/01mf02/jaq/releases/download/{tool['version']}/jaq-x86_64-unknown-linux-gnu",
                    "Review the jaq build note")
        else:
            stable = comparison["cli"][name]
            require(tool == {k: stable[k] for k in ("version", "url", "sha256", "files")},
                    f"Latency program differs from stable {name}, refresh the measurements")

    # Check both modes and every warm-up, but plot only complete regular-file trials.
    output = b"".join(f"{i * 37 % 4093}\n".encode() for i in range(case["records"]))
    require(sha(output) == case["output"], "Projection output changed")
    expected = {"regular": (case["output"], len(output)), "pause": (sha(b"0\n"), 2)}
    samples = {name: {"first": [], "full": []} for name in CLI}
    counts = {(mode, name): 0 for mode in expected for name in CLI}
    for row in rows:
        mode, name, index = row["mode"], row["tool"], row["round"]
        key = mode, name
        require(type(index) is int and key in counts and counts[key] == index, "Missing or duplicate latency round")
        counts[key] += 1
        require(row["verified"] is True and row["exit"] == 0 and row["stderr_bytes"] == 0
                and row["stderr_sha256"] == sha(b"")
                and (row["stdout_sha256"], row["stdout_bytes"]) == expected[mode],
                f"Unverified latency output for {name} round {index}")
        first, full = row["first_ms"], row["elapsed_ms"]
        require(all(type(value) in (float, int) and isfinite(value) and value > 0
                    for value in (first, full, row["cpu_ms"])) and first <= full, "Invalid latency timing")
        if mode == "regular" and index:
            samples[name]["first"].append(first)
            samples[name]["full"].append(full)
    require(all(count == header["rounds"][mode] + 1 for (mode, _), count in counts.items()),
            "Incomplete latency observations")
    return {"date": header["date"], "samples": samples}


def load_latency(data, root=Path(".")):
    inventory = load_inventory(root)

    def checked(name):
        path = Path("docs") / name
        entry = inventory[path.as_posix()]
        source = root / path
        require(source.is_file() and not source.is_symlink(), f"Missing latency evidence {path}")
        raw = source.read_bytes()
        require(len(raw) == entry.size and sha(raw) == entry.sha256, f"Unreviewed latency evidence {path}")
        return raw

    try:
        header = read_json(checked(MANIFEST))
        return validate(header, (read_json(line) for line in checked(RAW).splitlines()), data)
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"Invalid latency evidence: {error}") from error
