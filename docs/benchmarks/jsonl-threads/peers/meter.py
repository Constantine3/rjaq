"""Measure a direct executable with a regular file or a pipe. Linux, Python 3.11+."""

import hashlib
import os
import selectors
import signal
import subprocess
import time
from contextlib import suppress
from pathlib import Path

TIME_SHA256 = "8f691f006f1e922e59889531a641409df3652f95095bf492191dfac1c61c57ab"
MAX_KIB = 4 << 20
MAX_NS = 120_000_000_000
ENV = dict(
    PATH="/usr/bin:/bin",
    USER="bench",
    LC_ALL="C.UTF-8",
    TZ="UTC",
    NO_COLOR="1",
    QSV_NO_UPDATE="1",
    QSV_NO_NEWS="1",
    POLARS_MAX_THREADS="8",
    OMP_NUM_THREADS="8",
    GOMAXPROCS="8",
    RAYON_NUM_THREADS="8",
    OPENBLAS_NUM_THREADS="1",
)


def environment(work):
    return dict(ENV, HOME=str(work), TMPDIR=str(work), XDG_CACHE_HOME=str(work))


def executable(timer):
    resolved = Path(timer).resolve(strict=True)
    if not resolved.samefile(timer) or hashlib.sha256(resolved.read_bytes()).hexdigest() != TIME_SHA256:
        raise ValueError("GNU time executable changed")
    return resolved


def process(wrapper):
    """Find GNU time's single direct child on kernels without task/children."""
    with os.scandir("/proc") as entries:
        for entry in entries:
            if entry.name.isdecimal():
                pid = int(entry.name)
                with suppress(ProcessLookupError, FileNotFoundError):
                    if pid != wrapper and os.getpgid(pid) == wrapper:
                        fields = Path(entry.path, "stat").read_bytes().rsplit(b") ", 1)[1].split()
                        if int(fields[1]) == wrapper:
                            return pid
    return None


def stop(child):
    with suppress(ProcessLookupError):
        os.killpg(child.pid, signal.SIGKILL)


def events(child, source, start, stats, timer):
    """Pump one chunk per ready descriptor. The output observer checks the first JSON LF."""
    pidfd = os.pidfd_open(child.pid)
    page = os.sysconf("SC_PAGE_SIZE")
    pid = None
    queued = b""
    deadline = start + MAX_NS
    check = start + 50_000_000
    stopped = False
    try:
        with selectors.DefaultSelector() as ready:
            ready.register(pidfd, selectors.EVENT_READ, "exit")
            ready.register(child.stdout, selectors.EVENT_READ, "stdout")
            ready.register(child.stderr, selectors.EVENT_READ, "stderr")
            if child.stdin:
                os.set_blocking(child.stdin.fileno(), False)
                ready.register(child.stdin, selectors.EVENT_WRITE, "input")
            while ready.get_map():
                now = time.monotonic_ns()
                if now >= deadline or now >= check:
                    if stopped and now >= deadline:
                        raise TimeoutError("pipe remained open after kill")
                    if not stopped:
                        stats["timeout"] = now >= deadline
                        with suppress(ProcessLookupError, FileNotFoundError, PermissionError):
                            if not stats["observed_timer"]:
                                stats["observed_timer"] = Path(f"/proc/{child.pid}/exe").samefile(timer)
                            pid = pid or process(child.pid)
                            if pid is not None:
                                rss = int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * page
                                stats["memory"] = rss > MAX_KIB * 1024
                        if stats["timeout"] or stats["memory"]:
                            stop(child)
                            stopped = True
                            deadline = now + 1_000_000_000
                    check = now + 50_000_000
                for key, _ in ready.select(max(0, min(check, deadline) - now) / 1e9):
                    if key.data == "input":
                        if not queued:
                            queued = source.read(65536)
                        if queued:
                            try:
                                n = os.write(key.fd, queued)
                            except BlockingIOError:
                                continue
                            except BrokenPipeError:
                                pass
                            else:
                                queued = queued[n:]
                                stats["sent"] += n
                                continue
                        ready.unregister(key.fd)
                        child.stdin.close()
                    elif key.data == "exit":
                        ready.unregister(pidfd)
                        yield "exit", time.monotonic_ns() - start, b""
                    else:
                        data = os.read(key.fd, 65536)
                        if data:
                            yield key.data, time.monotonic_ns() - start, data
                        else:
                            ready.unregister(key.fd)
    finally:
        os.close(pidfd)


def trial(argv, source, cwd, mode, redirect, timer, collect):
    """Whole-process nanoseconds and parent-observed LF timing. Check timer on each side."""
    target = executable(timer)
    inode = target.stat()
    command = [
        "/usr/bin/prlimit",
        "--core=0",
        "--fsize=1073741824",
        "--",
        str(target),
        "-q",
        "-o",
        "cost",
        "-f",
        "%M %I %O",
        "--",
        *argv,
    ]
    state = dict(timeout=False, memory=False, sent=0, observed_timer=False)
    streams = {"stdout": bytearray(), "stderr": bytearray()}

    def tee(pump):
        for kind, elapsed, data in pump:
            if kind in streams:
                streams[kind].extend(data)
            yield kind, elapsed, data

    with source.open("rb") as src:
        stdin = subprocess.PIPE if mode == "pipe" else src if redirect else subprocess.DEVNULL
        env = environment(cwd)
        start = time.monotonic_ns()
        with subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        ) as child:
            try:
                result = collect(tee(events(child, src, start, state, target)))
                _, status, usage = os.wait4(child.pid, 0)
                done = time.monotonic_ns() - start
                child.returncode = os.waitstatus_to_exitcode(status)
            except BaseException:
                stop(child)
                raise
    if executable(timer) != target or not os.path.samestat(inode, target.stat()):
        raise ValueError("timer identity changed during execution")
    peak = reads = writes = None
    if not (state["timeout"] or state["memory"]):
        peak, reads, writes = map(int, (cwd / "cost").read_text().split())
        state["memory"] = peak > MAX_KIB
    state["timeout"] |= done > MAX_NS
    result.update(
        state,
        wall_ns=done,
        exit=child.returncode,
        user_us=round(usage.ru_utime * 1e6),
        system_us=round(usage.ru_stime * 1e6),
        peak_kib=peak,
        block_in=reads,
        block_out=writes,
    )
    return result, streams
