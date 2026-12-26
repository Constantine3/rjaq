"""Run the full bench workload on the verified CLI without sealing release evidence."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import release


def check_results(work, version):
    # The two text drivers already verify exact answers, memory and spill bounds.
    streams = (work / "stream.txt").read_text().splitlines()
    scenarios = set()
    for line in streams:
        label, separator, query = line.partition(" MiB peak RSS, ")
        release.require(separator and query and ", " in label, "invalid stream result")
        scenarios.add((label.rsplit(", ", 1)[0], query))
    release.require(len(scenarios) == len(streams) == 16, "expected 16 distinct stream results")
    response = (work / "response.txt").read_text().splitlines()
    release.require(len(response) == 1 and response[0].startswith(
        "384 MiB response matched under a 320 MiB address space limit {"), "missing response result")
    records = samples = 0
    for name in release.MEASUREMENT_REPORTS:
        data = (work / Path(name).name).read_bytes()
        release.check_measurements(name, data, version)
        for _, row in release.report_rows(name, data):
            records += 1
            samples += len(row["samples"])
    print(f"Verified {len(streams)} stream scenarios, one response, {records} records and {samples} samples")


def main():
    candidate = Path("bazel-bin/rjaq")
    digest = release.sha(candidate)
    release.require(release.sha(candidate.with_suffix(".verdict")) == digest, "CLI differs from its verdict")
    version = release.output(candidate, "--version")
    print(f"Scale candidate {version}, SHA-256 {digest}", flush=True)
    with tempfile.TemporaryDirectory(prefix="rjaq-scale-ci-") as tmp:
        work = Path(tmp)
        started = time.monotonic()
        initial = lowest = shutil.disk_usage(work).free
        command = ["bash", "scripts/run-scale.sh", candidate, work, work / "rjaq-0.10.0"]
        with subprocess.Popen(command, env=dict(os.environ, TMPDIR=tmp)) as child:
            while child.poll() is None:
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
                lowest = min(lowest, shutil.disk_usage(work).free)
        print(f"Scale workload took {time.monotonic() - started:.1f} s. Scratch filesystem free space "
              f"started at {initial >> 20} MiB and reached a sampled minimum of {lowest >> 20} MiB.", flush=True)
        if child.returncode:
            raise SystemExit(child.returncode)
        release.require(release.sha(candidate) == digest, "CLI changed during scale checks")
        check_results(work, version)


if __name__ == "__main__":
    main()
