"""Pinned public fixtures for bench-ai.py. Only --download enables network access."""

import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


SWE = (
    "tool.parquet",
    "SWE-bench/SWE-smith-trajectories/resolve/"
    "08e109b4a59eaeebf80e4675cd125d42e7ac99a4/data/tool-00000-of-00008.parquet",
    "ac76e9efe75978f83d4daec98a55604587dd58b0f1509364893b8778cbf5b487",
)
BFCL = (
    "bfcl.jsonl",
    "gorilla-llm/Berkeley-Function-Calling-Leaderboard/resolve/"
    "61fc0608cfd831fcfbbaa676ebdfef0ed963eeda/BFCL_v3_multi_turn_long_context.json",
    "a7c2b44cfe14e243e66acbb0737970f1085460fed5793bfa0137fb4782ff8fc4",
)


def checked(root, source, download):
    name, path, sha = source
    target = root / name

    def verify(file):
        digest = hashlib.sha256()
        with file.open("rb") as data:
            for block in iter(lambda: data.read(1 << 20), b""):
                digest.update(block)
        if digest.hexdigest() != sha:
            raise ValueError(f"SHA-256 mismatch for {name}")

    if target.exists():
        verify(target)
    elif download:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            staged = Path(tmp) / name
            subprocess.run(["curl", "-fLsS", "--retry", "3", "--proto", "=https",
                            "-o", staged, "https://huggingface.co/datasets/" + path], check=True)
            verify(staged)
            staged.replace(target)
    else:
        raise FileNotFoundError(f"{target} is missing. Pass --download to fetch the pinned files.")
    return target


def fixtures(directory, root, download, compact):
    import duckdb

    shard = checked(directory, SWE, download)
    tasks = checked(directory, BFCL, download)
    traces = root / "traces.jsonl"
    total = 0
    by_model = {}
    # Preserve tool messages and roles. Exclude the separate final patch.
    # Projection, conversion and Python reference results are outside timings.
    with duckdb.connect(config={"threads": 1}) as db, traces.open("wb") as out:
        cursor = db.execute("SELECT instance_id, model, traj_id, resolved, messages "
                            "FROM read_parquet(?)", [str(shard)])
        while row := cursor.fetchone():
            instance, model, trajectory, resolved, encoded = row
            messages = json.loads(encoded)
            total += len(messages)
            summary = by_model.setdefault(model, dict(model=model, attempts=0, solved=0))
            summary["attempts"] += 1
            summary["solved"] += int(resolved)
            out.write(compact(dict(instance_id=instance, model=model, traj_id=trajectory,
                                   resolved=resolved, messages=messages)))
    with tasks.open("rb") as source:
        turns = sum(len(json.loads(line)["question"]) for line in source)
    return [
        ("SWE messages", traces, ["-s", "map(.messages | length) | add"], compact(total)),
        ("SWE outcomes", traces, ["-s", "group_by(.model) | map({model:.[0].model,attempts:length,"
                                   "solved:(map(select(.resolved))|length)})"],
         compact([by_model[k] for k in sorted(by_model)])),
        ("BFCL turns", tasks, ["-s", "map(.question | length) | add"], compact(turns)),
    ]
