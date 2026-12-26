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


def response_bounds():
    """Bounds for this single sorter in src/aggregate/spill.rt, not arbitrary group plans."""
    fan_in = 8
    # A buffered row owns at least its delta plus a nonempty record slot.
    # Even two full layers of runs cannot hold all the rows. If x runs
    # terminate at depth one and y at depth two, 8*x + y <= 63 because
    # one slot must continue. Their saving over three reads per row is
    # at most (2*x + y) * per_run. Count the shared slots only once.
    per_run = (LIMIT_BYTES - 1) // CHUNK_BYTES
    assert fan_in**2 * per_run < CHUNKS <= fan_in**3 * per_run
    savings = (fan_in**2 - 1) * per_run

    # enqueue carries equal levels in base eight, so a level k costs 8**k
    # nonempty initial runs. visit adds the last buffer, then combines tails
    # of eight until the final merge. Each tail reaches a higher original
    # level than the previous tail (at most seven per level plus the buffer).
    # Reaching depth d before the final result needs either a level d-1
    # carry or a tail starting at level d-2 with another run at least that
    # high outside it. Either way we need at least 2 * 8**(d-2) runs.
    bounds = {}
    depth = 3
    while 2 * (leaves := fan_in ** (depth - 2)) <= CHUNKS:
        # A full carry has fan_in * leaves rows at depth d or deeper.
        carry = 3 * CHUNKS - savings + (depth - 3) * fan_in * leaves
        # Otherwise at least 'leaves' rows reach d inside the merged
        # tail. At d >= 5 all other final inputs reach at least four
        # reads. Only the tail can save reads, with the same two layers
        # of shallow slots inside it as above the three-read baseline.
        baseline = 4 if depth >= 5 else 3
        tail = baseline * CHUNKS - savings + (depth - baseline) * leaves
        bounds[depth] = min(carry, tail)
        depth += 1
    return bounds


MIN_READS = response_bounds()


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
            # Initial spills also contain the deltas, outside any rewrites.
            and stats["merge_write_bytes"] + CHUNKS * CHUNK_BYTES <= stats["spill_bytes"]
            # io_capacity reserves a quarter of the available budget, rounded
            # down. Direct I/O is possible only with fewer than four bytes free.
            and (stats["peak_merge_bytes"] > 0 or LIMIT_BYTES - stats["peak_bytes"] < 4)
            and stats["peak_group_rows"] <= stats["input_rows"]
            and stats["merge_passes"] in MIN_READS
            # Each encoded row is read once per merge on its path, even
            # with direct I/O. This sorter always has a final buffered run
            # alongside earlier spills, so the last merge counts as a pass.
            and MIN_READS[stats["merge_passes"]] <= stats["payload_buffers"] <= CHUNKS * stats["merge_passes"]
            # Every read except the final one per chunk emits an encoded
            # row to an intermediate run. Ignore key and framing overhead.
            and (stats["payload_buffers"] - CHUNKS) * CHUNK_BYTES <= stats["merge_write_bytes"]
            and stats["spill_bytes"] >= OUTPUT_BYTES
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
