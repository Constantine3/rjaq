"""Trace the verified CLI and its threads on synthetic local workloads."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile


def audit(program, root):
    trace = root / "syscalls"
    env = {"LC_ALL": "C.UTF-8", "RJAQ_SAMPLE": "synthetic"}

    # Keep the observation file private. A failure reports only call names.
    def check(name, args, expected, *, data=b"", status=0, threads=False, edits=0):
        result = subprocess.run(
            ["strace", "-qq", "-f", "-e", "trace=%network,clone,clone3,renameat2",
             "-e", "signal=none", "-o", trace, "--", program, *args],
            cwd=root, env=env, input=data, capture_output=True, timeout=30)
        if result.returncode != status or result.stdout != expected:
            raise ValueError(f"{name} failed its output check, status {result.returncode}")
        calls = []
        workers = 0
        for line in trace.read_text().splitlines():
            found = re.fullmatch(r"\s*\d+\s+(?:<\.\.\. (\w+) resumed>.*|(\w+)\(.*)", line)
            if not found:
                raise ValueError(f"{name} produced an unknown trace record")
            call = found[1] or found[2]
            if call not in ("clone", "clone3", "renameat2"):
                raise ValueError(f"{name} made a network call ({call})")
            if found[2]:
                calls.append(call)
            if call in ("clone", "clone3") and re.search(r"= [1-9][0-9]*$", line):
                workers += 1
        if workers != int(threads):
            raise ValueError(f"{name} started {workers} workers")
        if calls.count("renameat2") != edits:
            raise ValueError(f"{name} made an unexpected number of rename attempts")
        print(f"{name} passed")
        return result.stderr

    a, b = root / "a.json", root / "b.json"
    a.write_bytes(b'{"x":1}\n')
    b.write_bytes(b'{"x":2}\n')
    check("inspect", ["--shape", "-c", a, b],
          b'{"path":[],"type":"object","count":2}\n{"path":["x"],"type":"number","count":2}\n')
    check("serial", ["-c", ".x", a, b], b"1\n2\n")
    check("workers", ["--jobs", "2", "-c", ".x", a, b], b"1\n2\n", threads=True)
    (root / "filter.jq").write_text("[env, $ENV, input_line_number, .x]\n")
    check("local filter", ["--no-env", "-c", "-f", "filter.jq", a], b"[{},{},1,1]\n")
    warning = check("recovery", ["--skip-invalid", "-c", "[input_line_number,.x]"],
                    b"[2,1]\n", data=b"broken\n" + a.read_bytes())
    if not warning:
        raise ValueError("missing recovery diagnostic")
    spill = root / "spill"
    spill.mkdir()
    stats = check("spill", ["-sc", "--max-group-bytes", "2048", "--group-stats", "--spill-dir", spill,
                            "group_by(.k) | length"], b"256\n",
                  data=b"".join(b'{"k":%d}\n' % n for n in range(256)))
    if json.loads(stats)["spill_bytes"] <= 0 or any(spill.iterdir()):
        raise ValueError("expected a real spill and cleanup")
    check("replace", ["-ci", ".x", a], b"", edits=1)
    if a.read_bytes() != b"1\n":
        raise ValueError("missing replacement")
    before = b.read_bytes() + b'{"x":0}\n'
    b.write_bytes(before)
    check("reject", ["-ci", "2/.x", b], b"", status=5)
    if b.read_bytes() != before:
        raise ValueError("unexpected replacement")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        audit(args.program.resolve(strict=True), Path(tmp))
