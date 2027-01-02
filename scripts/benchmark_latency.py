"""Read the separate, dated pipe observation without changing the stable timing log."""

from datetime import UTC, date, datetime
from math import isfinite
from pathlib import Path
import random
import re
from statistics import median

from benchmark_history import load_inventory
from stable_evidence import CLI, SEED, WORKLOADS, digest, read_json, require, sha

ACTIVE = Path("scripts/active-latency.txt")
LEGACY = "benchmarks/latency-2026-12-31"
RUNS = 100
ROUNDS = {"regular": RUNS, "pause": 5}
FIELDS = ("version", "url", "sha256", "files")
FIRST_INPUT = "f0fb6b6c3fce041d19ec4a53e9640616cf55c81dbcdcb10fcf9a13d8bc7fe3ff"


def percentiles(values):
    """Use all measured trials. The nearest-rank P95 is the 95th of 100 observations."""
    require(len(values) == RUNS, "Expected all latency trials")
    ordered = sorted(values)
    return median(ordered), ordered[(95 * RUNS + 99) // 100 - 1]


def active_directory(root=Path(".")):
    """A single reviewed path, never a directory scan or newest-file guess."""
    pointer = root / ACTIVE
    require(pointer.is_file() and not pointer.is_symlink() and not pointer.parent.is_symlink(),
            f"Missing or linked {ACTIVE}")
    value = pointer.read_bytes().decode("ascii")
    if value != LEGACY + "\n":
        match = re.fullmatch(r"benchmarks/latency-(\d{4}-\d{2}-\d{2})-[0-9a-f]{12}\n", value)
        require(match and date.fromisoformat(match[1]).isoformat() == match[1], f"Invalid {ACTIVE}")
    return value[:-1]


def directory_for(header):
    binary = header["tools"]["rjaq"]["sha256"]
    observed = date.fromisoformat(header["date"])
    require(digest(binary) and observed.isoformat() == header["date"], "Invalid latency identity")
    return f"benchmarks/latency-{observed}-{binary[:12]}"


def schedule(names=CLI):
    rng = random.Random(SEED)
    for mode, count in ROUNDS.items():
        for index in range(count + 1):
            order = list(names)
            rng.shuffle(order)
            for name in order:
                yield mode, index, name


def expected_output():
    case = WORKLOADS["projection"]
    output = b"".join(f"{i * 37 % 4093}\n".encode() for i in range(case["records"]))
    require(sha(output) == case["output"], "Projection output changed")
    return output


def validate(header, rows, comparison, directory=None):
    if directory is None:
        directory = active_directory()
    case = WORKLOADS["projection"]
    require(comparison["channel"] == "stable" and comparison["highlight"] == "projection",
            "Latency requires a verified stable projection")
    observed = date.fromisoformat(header["date"])
    if directory == LEGACY:
        require(LEGACY.endswith("-" + header["date"]), "Wrong historical survey date")
    else:
        require(directory == directory_for(header), "Latency directory differs from date or program")
    require(re.fullmatch("[0-9a-f]{40}", header["base"]) and header["base"] != "0" * 40
            and date.fromisoformat(comparison["date"]) <= observed <= datetime.now(UTC).date()
            and header["cpu"] == comparison["cpu"] and header["affinity"] == comparison["cpus"]
            and header["seed"] == SEED and header["warmup"] == 1
            and header["rounds"] == ROUNDS, "Unexpected latency conditions")
    require(header["args"] == case["args"] and header["full_input_sha256"] == case["sha256"]
            and header["first_input_sha256"] == FIRST_INPUT and header["full_output_sha256"] == case["output"],
            "Wrong projection input or filter")
    # The locked 2026 study used one more program. Check its original shuffle
    # and observations, then compare only programs in the current cohort.
    names = (*CLI, "zq") if directory == LEGACY else CLI
    require(set(header["tools"]) == set(names), "Unexpected latency tools")
    for name, tool in header["tools"].items():
        if directory == LEGACY and name not in CLI:
            require(digest(tool["sha256"]), "Invalid historical build")
        elif directory == LEGACY and name == "jaq":
            # The two surveys straddle a jaq release. Its separate receipt is
            # pinned by the manifest digest in the reviewed inventory.
            require(digest(tool["sha256"]) and tool["sha256"] != comparison["cli"][name]["sha256"]
                    and tool["files"] == {} and tool["url"] ==
                    f"https://github.com/01mf02/jaq/releases/download/{tool['version']}/jaq-x86_64-unknown-linux-gnu",
                    "Review the jaq build note")
        else:
            stable = comparison["cli"][name]
            require(tool == {k: stable[k] for k in FIELDS},
                    f"Latency program differs from stable {name}, refresh the measurements")

    # Check both modes and every warm-up, but plot only complete regular-file trials.
    expected = {"regular": (case["output"], len(expected_output())), "pause": (sha(b"0\n"), 2)}
    samples = {name: {"first": [], "full": []} for name in CLI}
    rows = iter(rows)
    for mode, index, name in schedule(names):
        row = next(rows, None)
        require(row is not None, "Incomplete latency observations")
        require(type(row["round"]) is int and (row["mode"], row["round"], row["tool"]) == (mode, index, name),
                "Missing, reordered or duplicate latency round")
        if mode == "pause":
            require(type(row["before_close"]) is bool and type(row["within_pause"]) is bool,
                    "Missing latency pause outcome")
        require(row["verified"] is True and row["exit"] == 0 and row["stderr_bytes"] == 0
                and row["stderr_sha256"] == sha(b"")
                and (row["stdout_sha256"], row["stdout_bytes"]) == expected[mode],
                f"Unverified latency output for {name} round {index}")
        first, full = row["first_ms"], row["elapsed_ms"]
        require(all(type(value) in (float, int) and isfinite(value) and value > 0
                    for value in (first, full, row["cpu_ms"])) and first <= full, "Invalid latency timing")
        if mode == "regular" and index and name in samples:
            samples[name]["first"].append(first)
            samples[name]["full"].append(full)
    end = object()
    require(next(rows, end) is end, "Extra latency observations")
    return {"date": header["date"], "samples": samples, "directory": directory}


def load_latency(data, root=Path(".")):
    inventory = load_inventory(root)
    directory = active_directory(root)

    def checked(name):
        path = Path("docs") / directory / name
        entry = inventory[path.as_posix()]
        source = root / path
        require(source.is_file() and not source.is_symlink() and source.resolve() == root.resolve() / path,
                f"Missing or linked latency evidence {path}")
        raw = source.read_bytes()
        require(len(raw) == entry.size and sha(raw) == entry.sha256, f"Unreviewed latency evidence {path}")
        return raw

    try:
        header = read_json(checked("manifest.json"))
        rows = (read_json(line) for line in checked("samples.jsonl").splitlines())
        return validate(header, rows, data, directory)
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"Invalid latency evidence: {error}") from error
