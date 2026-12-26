"""Linux scale check for a single grouped string larger than the address space."""

import argparse
import json
from pathlib import Path
import resource
import subprocess
import tempfile


CHUNKS = 49152
CHUNK_BYTES = 8192
LIMIT_BYTES = 1 << 20
ADDRESS_MIB = 320
OUTPUT_BYTES = CHUNKS * CHUNK_BYTES + 1
SUMMARY = f"{CHUNKS * CHUNK_BYTES >> 20} MiB response matched under a {ADDRESS_MIB} MiB address space limit"


def valid_stats(stats):
    if not isinstance(stats, dict):
        return False
    counters = {
        "input_rows", "group_count", "output_rows", "limit_bytes", "peak_bytes", "spill_bytes",
        "merge_write_bytes", "encoded_rows", "payload_buffers", "peak_group_rows", "merge_passes",
        "peak_merge_bytes", "peak_accumulator_bytes", "peak_pipeline_bytes", "peak_output_bytes", "output_bytes",
    }
    return (stats.keys() == counters | {"file", "plan", "materialized"}
            and all(type(stats[k]) is int and stats[k] >= 0 for k in counters)
            and stats["file"] == "<stdin>" and stats["plan"] == "aggregate"
            and stats["input_rows"] == stats["encoded_rows"] == CHUNKS
            and stats["group_count"] == stats["output_rows"] == 1
            and stats["limit_bytes"] == LIMIT_BYTES and stats["output_bytes"] == OUTPUT_BYTES
            and 0 < stats["peak_accumulator_bytes"] <= stats["peak_bytes"] <= LIMIT_BYTES
            # Subpeaks may occur at different times. Bound each one independently.
            and all(stats[k] <= stats["peak_bytes"] for k in
                    ("peak_merge_bytes", "peak_pipeline_bytes", "peak_output_bytes"))
            # More than one merge level requires a nonempty intermediate run.
            and 0 < stats["merge_write_bytes"] <= stats["spill_bytes"]
            # io_capacity reserves a quarter of the available budget, rounded
            # down. Direct I/O is possible only with fewer than four bytes free.
            and (stats["peak_merge_bytes"] > 0 or LIMIT_BYTES - stats["peak_bytes"] < 4)
            and stats["peak_group_rows"] <= stats["input_rows"]
            and stats["merge_passes"] > 1 and stats["spill_bytes"] >= OUTPUT_BYTES
            and stats["materialized"] is False)


def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (ADDRESS_MIB << 20, ADDRESS_MIB << 20))


def delta(i):
    # Make both lost fragments and an unstable merge visible in the output.
    return f"delta #{i:05}".ljust(CHUNK_BYTES, "~").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="rjaq-response-") as tmp:
        source = Path(tmp) / "trace.jsonl"
        chunks = CHUNKS
        with source.open("wb") as out:
            for i in range(chunks):
                out.write(b'{"run":1,"delta":"' + delta(i) + b'"}\n')
        cmd = [args.program, "-rs", "--max-group-bytes", str(LIMIT_BYTES), "--group-stats",
               "--spill-dir", tmp, "group_by(.run) | map(map(.delta) | add) | .[]"]
        with source.open("rb") as data, tempfile.TemporaryFile(dir=tmp) as log:
            with subprocess.Popen(cmd, stdin=data, stdout=subprocess.PIPE, stderr=log, preexec_fn=limits) as p:
                for i in range(chunks):
                    if p.stdout.read(CHUNK_BYTES) != delta(i):
                        raise AssertionError(f"response mismatch at chunk {i}")
                assert p.stdout.read(2) == b"\n" and p.wait(timeout=30) == 0
            log.seek(0)
            stats = json.load(log)
        assert valid_stats(stats) and list(Path(tmp).iterdir()) == [source]
        print(SUMMARY, stats)


if __name__ == "__main__":
    main()
