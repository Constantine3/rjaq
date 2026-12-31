"""Measure both views in a private staging directory with no repository writes."""

from datetime import UTC, datetime
import json
import os
from pathlib import Path
import subprocess
import tempfile

import latency_trials
import stable_trials
from release_ci import ASSET
from stable_evidence import MANIFEST, RAW, SEED, check_inventory, peer_digest, require, sha


def write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)


def encode(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode()


def sample(state, output, identity, revision, peers, programs, survey, cpus):
    """Keep candidate files and peer identities out of the active comparison until review."""
    require(peer_digest(peers) == survey["peer_digest"], "Peer selection changed since review")
    stable_trials.check_host(cpus)
    root = output / "inputs"
    for name in ("Formula/rjaq.rb", "src/main.rt"):
        write(root / name, subprocess.check_output(["git", "show", f"{revision}:{name}"]))
    write(root / "scripts/stable-peers.sha256", (survey["peer_digest"] + "\n").encode())
    inventory = encode(peers)
    write(output / "stable-tools.json", inventory)
    write(output / "survey.json", encode(survey))
    header = dict(identity, schema=1, date=datetime.now(UTC).date().isoformat(), platform="Linux x86-64",
                  cpu="AMD EPYC", cores=8, cpus=cpus, seed=SEED,
                  formula_sha256=stable_trials.file_sha(root / "Formula/rjaq.rb"), tools_sha256=sha(inventory))
    tools = dict(peers, rjaq=header["rjaq"])
    check_inventory(root, header, tools)
    paths = {k: {key: Path(p).resolve(strict=True) for key, p in row.items()}
             for k, row in programs.items() if k != "rjaq"}
    paths["rjaq"] = {"program": (output / ASSET).resolve(strict=True)}
    for name, base in (("tq-raised", "tq"), ("duckdb-single", "duckdb"), ("duckdb-eight", "duckdb")):
        if name in tools:
            paths[name] = paths[base]
    affinity = os.sched_getaffinity(0)
    try:
        require(set(cpus) <= affinity, "Comparison CPUs not available")
        os.sched_setaffinity(0, cpus)
        # Latency is an independent run with a reader draining a pipe.
        latency_trials.collect(header, tools, paths, output / "latency", revision)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            stable_trials.public_inputs(state / "public", work)
            stable_trials.prepared(work)
            rows = stable_trials.execute(header, tools, paths, work, cpus, work, root=root)
    finally:
        os.sched_setaffinity(0, affinity)
    raw = b"".join((json.dumps(row, separators=(",", ":")) + "\n").encode() for row in rows)
    write(output / Path(RAW).name, raw)
    write(output / Path(MANIFEST).name, encode(dict(header, raw_sha256=sha(raw))))
