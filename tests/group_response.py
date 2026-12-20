"""Linux scale check for a single grouped string larger than the address space."""

import argparse
import json
from pathlib import Path
import resource
import subprocess
import tempfile


def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (320 << 20, 320 << 20))


def delta(i):
    # Make both lost fragments and an unstable merge visible in the output.
    return f"delta #{i:05}".ljust(8192, "~").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="rjaq-response-") as tmp:
        source = Path(tmp) / "trace.jsonl"
        chunks = 49152
        with source.open("wb") as out:
            for i in range(chunks):
                out.write(b'{"run":1,"delta":"' + delta(i) + b'"}\n')
        cmd = [args.program, "-rs", "--max-group-bytes", "1048576", "--group-stats",
               "--spill-dir", tmp, "group_by(.run) | map(map(.delta) | add) | .[]"]
        with source.open("rb") as data, tempfile.TemporaryFile(dir=tmp) as log:
            with subprocess.Popen(cmd, stdin=data, stdout=subprocess.PIPE, stderr=log, preexec_fn=limits) as p:
                for i in range(chunks):
                    if p.stdout.read(8192) != delta(i):
                        raise AssertionError(f"response mismatch at chunk {i}")
                assert p.stdout.read(2) == b"\n" and p.wait(timeout=30) == 0
            log.seek(0)
            stats = json.load(log)
        assert stats["output_bytes"] == (384 << 20) + 1
        assert 0 < stats["peak_accumulator_bytes"] <= stats["peak_bytes"] <= 1 << 20
        assert stats["merge_passes"] > 1 and stats["spill_bytes"] >= stats["output_bytes"]
        assert not stats["materialized"] and list(Path(tmp).iterdir()) == [source]
        print("384 MiB response matched under a 320 MiB address space limit", stats)


if __name__ == "__main__":
    main()
