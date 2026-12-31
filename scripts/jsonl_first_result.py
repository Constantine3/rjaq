"""Measure a compact JSONL producer on one regular file, locally on Linux.

python3 scripts/jsonl_first_result.py --samples 3 logs.jsonl ./bazel-bin/rjaq -c .n

The file is the last argument. Pass the desired compact-output flags yourself.
Times are observations at the parent, including launch and ordinary buffering.
A fast child can exit before the parent reads its last bytes. Check the full
output digests against an independent expectation before comparing samples.
"""

import argparse
from contextlib import suppress
import hashlib
import json
import math
import os
from pathlib import Path
import selectors
import shutil
import signal
import subprocess
import time


def stop(child):
    with suppress(ProcessLookupError):
        os.killpg(child.pid, signal.SIGKILL)


def observe(child, start, timeout):
    """Watch exit independently of both EOFs. Take at most one chunk per ready pipe."""
    deadline = start + int(timeout * 10**9)
    timed_out = False
    with selectors.DefaultSelector() as ready:
        pidfd = os.pidfd_open(child.pid)
        try:
            ready.register(pidfd, selectors.EVENT_READ, "exit")
            ready.register(child.stdout, selectors.EVENT_READ, "stdout")
            ready.register(child.stderr, selectors.EVENT_READ, "stderr")
            while ready.get_map():
                left = deadline - time.monotonic_ns()
                pending = ready.select(max(0, left) / 10**9)
                observed = time.monotonic_ns()
                if observed >= deadline:
                    if timed_out:
                        # A process outside the group may still own a pipe.
                        raise TimeoutError("pipes still open after killing the process group")
                    stop(child)
                    timed_out = True
                    yield "timeout", observed - start, b""
                    deadline = observed + 10**9
                for key, _ in pending:
                    if key.fd == pidfd:
                        ready.unregister(pidfd)
                        yield "exit", observed - start, b""
                    elif data := os.read(key.fd, 65536):
                        yield key.data, time.monotonic_ns() - start, data
                    else:
                        ready.unregister(key.fd)
        finally:
            os.close(pidfd)


def collect(events):
    digests = {stream: hashlib.sha256() for stream in ("stdout", "stderr")}
    sizes = dict.fromkeys(digests, 0)
    first_byte = first_record = exited = None
    first = bytearray()
    trailing = 0
    timed_out = False
    for kind, elapsed, chunk in events:
        if kind == "exit":
            exited = elapsed
            continue
        if kind == "timeout":
            timed_out = True
            continue
        sizes[kind] += len(chunk)
        digests[kind].update(chunk)
        if kind == "stdout":
            if first_byte is None:
                first_byte = elapsed
            if first_record is None:
                prefix, lf, _ = chunk.partition(b"\n")
                first.extend(prefix)
                if lf:
                    first_record = elapsed
            last = chunk.rfind(b"\n")
            trailing = trailing + len(chunk) if last < 0 else len(chunk) - last - 1

    # Validate only the first line, after draining. Later output is checked by digest.
    if first_record is not None:
        try:
            json.loads(first.decode("utf-8"), parse_int=str, parse_constant=reject_constant)
        except (ValueError, RecursionError):
            first_record = None
            output = "invalid-first-record"
        else:
            output = "incomplete" if trailing else "complete"
    else:
        output = "incomplete" if trailing else "empty"
    return dict(first_byte_ns=first_byte, first_record_ns=first_record, exit_ns=exited,
                output=output, trailing_bytes=trailing, timed_out=timed_out,
                **{name: dict(bytes=sizes[name], sha256=digest.hexdigest()) for name, digest in digests.items()})


def reject_constant(value):
    raise ValueError(value)


def sample(argv, timeout):
    start = time.monotonic_ns()
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          start_new_session=True) as child:
        try:
            result = collect(observe(child, start, timeout))
        except BaseException:
            stop(child)
            raise
        status = child.wait()
    return dict(result, status=status, failed_after_prefix=status != 0 and result["first_record_ns"] is not None)


def identity(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError(f"expected a regular file for {path}")
    with path.open("rb") as f:
        return dict(path=str(path), bytes=os.fstat(f.fileno()).st_size,
                    sha256=hashlib.file_digest(f, "sha256").hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=30, help="seconds per sample")
    parser.add_argument("input", help="regular file appended to the command")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="executable and arguments")
    options = parser.parse_args()
    if options.samples < 1 or not 0 < options.timeout or not math.isfinite(options.timeout):
        parser.error("samples and timeout must be positive and finite")
    if not options.command:
        parser.error("expected a command")
    executable = shutil.which(options.command[0])
    if executable is None:
        parser.error(f"executable not found: {options.command[0]}")
    argv = [*options.command, options.input]
    binary, source = identity(executable), identity(options.input)
    cpus = sorted(os.sched_getaffinity(0))
    samples = [dict(order=i + 1, **sample(argv, options.timeout)) for i in range(options.samples)]
    if (binary != identity(executable) or source != identity(options.input)
            or cpus != sorted(os.sched_getaffinity(0))):
        parser.error("executable, input or affinity changed during the run")
    print(json.dumps(dict(argv=argv, executable=binary, input=source, cpus=cpus, timeout_s=options.timeout,
                          transport="regular file argument, stdout and stderr pipes", samples=samples)))


if __name__ == "__main__":
    main()
