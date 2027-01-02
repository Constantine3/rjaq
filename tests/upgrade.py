"""Compare synthetic scripting workflows across two local rjaq builds, offline."""

import argparse
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
from typing import Optional

import discovery
from upgrade_events import validate


PROBE_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC"}
PROBE_STDIN = b"1\n"
DISCOVERY_ENTRIES = 16
DISCOVERY_FILE_BYTES = 4096
DISCOVERY_TOTAL_BYTES = 16384
# Release checks also call individual probes outside a two-program comparison.
COMPARED = ContextVar("compared_programs", default=())


@dataclass
class Result:
    status: Optional[int]
    stdout: bytes = b""
    stderr: bytes = b""
    files: dict = field(default_factory=dict)
    events: dict = field(default_factory=dict)
    stdin_unread: bool = True
    modes: dict = field(default_factory=dict)
    readback: Optional["Result"] = None
    more_files: bool = False


@dataclass
class Case:
    name: str
    args: list
    data: bytes
    expected: Result
    initial: dict = field(default_factory=dict)
    # Only the two documented 0.14.0 behaviors in #119 and #20 differ.
    legacy: Optional[Result] = None
    unread_stdin: bool = False
    initial_modes: dict = field(default_factory=dict)
    readback: list = field(default_factory=list)

    combined: Optional[Result] = None

    def answer(self, version, agent, combined=False):
        if combined and self.combined is not None:
            return self.combined
        if self.name == "explain" and not agent:
            return Result(2, events={"stderr": [dict(kind="diagnostic", category="usage", status=2)]})
        return self.legacy if self.legacy and version == "0.14.0" else self.expected


def cases():
    yield Case("exit-false", ["-ce", "."], b"true\nfalse\n", Result(1, b"true\nfalse\n"))
    yield Case("exit-empty", ["-ce", "empty"], b"1\n", Result(4))
    yield Case("raw-nul", ["--raw-output0", ".[]"], b'["a","b"]', Result(0, b"a\0b\0"))
    seq = b"\x1e1\n\x1e2\n"
    yield Case("sequence", ["--seq", "-c", "."], seq, Result(0, seq))
    yield Case("option-end", ["-nc", "--args", "$ARGS.positional", "--", "-x"], b"", Result(0, b'["-x"]\n'))
    inputs = {"a.json": b"1 2\n", "b.json": b"3\n"}
    yield Case("per-file", ["-cs", ".", *inputs], b"", Result(0, b"[1,2]\n[3]\n", files=inputs), inputs,
               combined=Result(0, b"[1,2,3]\n", files=inputs))
    original = {"keep.json": b"9\n"}
    modes = {"keep.json": 0o640}
    yield Case("stage-failure", ["-c", "-o", "keep.json", "."], b"1\n[1,]\n",
               Result(5, stderr=b"Error: input starting at line 2: expected JSON value at byte 3\n",
                      files=original, modes=modes), original, initial_modes=modes)
    yield Case("in-place-conflict", ["-c", "-i", "-o", "keep.json", ".", "keep.json"], b"",
               Result(2, stderr=b"Error: --output keep.json conflicts with --in-place input keep.json\n",
                      files=original), original, legacy=Result(0, files={"keep.json": b""}))
    csv = Result(0, files={".csv": b"1,2\n"})
    array = Result(0, files={".csv": b"[1,2]\n"})
    yield Case("dotfile", ["-c", "-o", ".csv", "."], b"[1,2]\n", array, legacy=csv)
    for fmt, expect in [("csv", csv), ("json", array)]:
        yield Case("explicit-" + fmt, ["-c", "--to", fmt, "-o", ".csv", "."], b"[1,2]\n", expect)
    yield from event_cases()


def record_io_case():
    # Both sides must preserve read failures. Keep this opt-in because the
    # released 0.17.0 and a corrected build can share the same version.
    files = {"first.csv": b"1\n"}
    args = ["--json-errors", "--from", "csv", "-nc", "inputs", "first.csv", "."]
    error = dict(kind="diagnostic", file=".", category="io", status=2)
    return Case("record-io", args, b"", Result(2, b"[1]\n", files=files, events={"stderr": [error]}), files)


def file_edit_cases():
    # A CSV writer and JSON reader can both succeed while changing the
    # record shape. Check every byte and the complete readback sequence.
    source = "n.json"
    original = {source: b" [1] [2]"}
    modes = {source: 0o640}
    arrays, numbers = b"[1]\n[2]\n", b"1\n2\n"
    for name, flag in (("short", "-i"), ("long", "--in-place")):
        for writer, options, data in [
            ("default", [], arrays),
            ("from", ["--from", "json"], arrays),
            ("to", ["--to", "csv"], numbers),
        ]:
            args = ["-c", flag, *options, ".", source]
            files = {source: data}
            read = Result(0, data, files=files, modes=modes)
            yield Case(f"file-edit-{name}-{writer}", args, b"",
                       Result(0, files=files, modes=modes, readback=read),
                       original, initial_modes=modes, readback=["-c", ".", source])

            # The first record may already have reached the staging file.
            broken = {source: b"[1]\n["}
            event = dict(kind="diagnostic", category="input", file=source, line=2, byte=1,
                         status=5, code="invalid_input")
            yield Case(f"file-edit-{name}-{writer}-truncated", ["--json-errors", *args], b"",
                       Result(5, files=broken, modes=modes, events={"stderr": [event]}),
                       broken, initial_modes=modes)

    for dest, writer, data, reader in [
        ("sink.csv", None, numbers, []),
        ("sink.json", None, arrays, []),
        ("sink.json", "csv", numbers, ["--from", "csv"]),
        ("sink.csv", "json", arrays, ["--from", "json"]),
    ]:
        options = ["--to", writer] if writer else []
        files = {**original, dest: data}
        permissions = {**modes, dest: 0o600}
        read = Result(0, arrays, files=files, modes=permissions)
        yield Case(f"file-edit-{dest}-{writer or 'auto'}", ["-c", "-o", dest, *options, ".", source], b"",
                   Result(0, files=files, modes=permissions, readback=read),
                   original, initial_modes=modes, readback=["-c", *reader, ".", dest])


def event_cases():
    def diagnostic(category, status, code, **location):
        return dict(kind="diagnostic", category=category, status=status, code=code, **location)

    def stats(name, rows, groups, size):
        return dict(file=name, plan="aggregate", input_rows=rows, group_count=groups,
                    output_rows=1, limit_bytes=4096, output_bytes=size)

    seq = b"\x1e[1,]\n\x1e2\n"
    recovered = diagnostic("input", 0, "invalid_input", recoverable=True, file="<stdin>",
                           line=1, column=5, path=[1])
    yield Case("recovery", ["--json-errors", "--seq", "-c", "."], seq,
               Result(0, b"\x1e2\n", events={"stderr": [recovered]}))
    yield Case("stream-errors", ["--json-errors", "--seq", "--stream-errors", "-c", "."], seq,
               Result(0, events={"stdout": [[[0], 1], [None, [1]], [[], 2]]}))
    query = "group_by(.) | map(length)"
    group = ["-cs", "--max-group-bytes", "4096", "--group-stats", query]
    yield Case("untagged", group, b"1 2 1\n",
               Result(0, b"[2,1]\n", events={"stderr": [stats("<stdin>", 3, 2, 6)]}))
    files = {"a.json": b"1 2 1\n", "b.json": b"3 3\n", "bad.json": b"1\n[1,]\n"}
    events = [dict(kind="group-stats", **stats("a.json", 3, 2, 6)),
              dict(kind="group-stats", **stats("b.json", 2, 1, 4)),
              diagnostic("input", 5, "invalid_input", file="bad.json", line=2, byte=3)]
    yield Case("stats-then-error", ["--json-errors", *group, *files], b"",
               Result(5, b"[2,1]\n[2]\n", files=files, events={"stderr": events}), files,
               combined=Result(5, files=files, events={"stderr": [events[-1]]}))

    budget = ["-cs", "--max-group-bytes", "1024"]
    small = b"1 2 1\n" * 64
    for code, args, data, category, status in [
        ("unsupported_group_plan", [*budget, "length"], b"", "io", 2),
        ("group_limit_exceeded", ["-cs", "--max-groups", "1", query], b"1 2", "evaluation", 5),
        ("group_budget_exceeded", [*budget, query], b'"' + b"x" * 2048 + b'"', "evaluation", 5),
        ("spill_disabled", [*budget, "--no-spill", query], small, "evaluation", 5),
        ("spill_io_error", [*budget, "--spill-dir", "missing", query], small, "io", 2),
        ("invalid_filter", ["[."], b"", "compile", 3),
    ]:
        location = dict(byte=2) if category == "compile" else dict(file="<stdin>")
        event = diagnostic(category, status, code, **location)
        yield Case(code, ["--json-errors", *args], data, Result(status, events={"stderr": [event]}))
    plan = dict(file="<stdin>", format="json", plan="aggregate", streaming=True, group_limits=True,
                max_groups=None, max_group_bytes=4096, spill_allowed=True)
    yield Case("explain", ["--json-errors", "--explain", *group], PROBE_STDIN,
               Result(0, events={"stdout": [plan]}), unread_stdin=True)


def program_stamp(side, path, phase):
    try:
        info = path.stat()
    except OSError:
        raise OSError(f"{side}: program unavailable during {phase}") from None
    # Renaming a program back can restore its inode, length and mtime.
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def unchanged(phase):
    def check():
        for side, path, original in COMPARED.get():
            if program_stamp(side, path, phase) != original:
                raise OSError(f"{side}: program changed during {phase}")

    check()
    try:
        yield
    finally:
        check()


def invoke(program, args, data, cwd, timeout):
    # Do not forward the caller's configuration, secrets or startup files.
    return subprocess.run([program, *args], cwd=cwd, env=PROBE_ENV,
                          input=data, capture_output=True, timeout=timeout)


def invoke_unread(program, args, data, cwd, timeout):
    # Keep stdin open through exit. A reader that waits for EOF must time out.
    reader, writer = os.pipe()
    with os.fdopen(reader, "rb") as source, os.fdopen(writer, "wb", buffering=0) as producer:
        producer.write(data)
        try:
            p = subprocess.run([program, *args], cwd=cwd, env=PROBE_ENV, stdin=source,
                               capture_output=True, timeout=timeout)
            result = Result(p.returncode, p.stdout, p.stderr)
        except subprocess.TimeoutExpired as e:
            result = Result(None, e.stdout or b"", e.stderr or b"")
        os.set_blocking(reader, False)
        unread = source.read() == data
    return result, unread


@unchanged("version")
def identity(program, timeout):
    with tempfile.TemporaryDirectory() as tmp:
        result, unread = invoke_unread(program, ["--version"], PROBE_STDIN, tmp, timeout)
        if result.status is None:
            raise ValueError("rjaq --version timed out")
        if not unread:
            raise ValueError("rjaq --version read stdin")
        leftovers = sorted(path.name for path in Path(tmp).iterdir())
        if leftovers:
            raise ValueError("rjaq --version left files")
        p = subprocess.CompletedProcess(program, result.status, result.stdout, result.stderr)
    match = re.fullmatch(rb"rjaq ([0-9]+\.[0-9]+\.[0-9]+)\n?", p.stdout)
    if p.returncode or p.stderr or not match:
        raise ValueError("expected rjaq --version to report a numeric release")
    return dict(version=match[1].decode(), sha256=hashlib.sha256(program.read_bytes()).hexdigest())


@unchanged("preflight")
def probe_preflight(program, timeout):
    # The published control and newer builds can print the same version.
    # Use a separate, silent operation so a damaged --explain result cannot
    # select a weaker schema for its own check.
    with tempfile.TemporaryDirectory() as tmp:
        result, unread = invoke_unread(program, ["--check", "-n", "true"], PROBE_STDIN, tmp, timeout)
        errors = [] if unread else ["stdin"]
        if any(Path(tmp).iterdir()):
            errors.append("files")
    errors.extend(differences(result, Result(0)))
    return result, errors


def execute(program, case, timeout):
    def capture(args, data, *, unread=False):
        if unread:
            result, remaining = invoke_unread(program, args, data, cwd, timeout)
            result.stdin_unread = remaining
        else:
            try:
                p = invoke(program, args, data, cwd, timeout)
            except subprocess.TimeoutExpired as e:
                p = subprocess.CompletedProcess(args, None, e.stdout or b"", e.stderr or b"")
            result = Result(p.returncode, p.stdout, p.stderr)
        for path in cwd.iterdir():
            # Never follow an unexpected link into the host filesystem.
            regular = not path.is_symlink() and path.is_file()
            result.files[path.name] = path.read_bytes() if regular else None
            if case.initial_modes and regular:
                result.modes[path.name] = path.stat().st_mode & 0o7777
        return result

    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp)
        for name, data in case.initial.items():
            (cwd / name).write_bytes(data)
        for name, mode in case.initial_modes.items():
            (cwd / name).chmod(mode)
        with unchanged(case.name):
            result = capture(case.args, case.data, unread=case.unread_stdin)
        if case.readback and result.status == 0 and result.files.get(case.readback[-1]) is not None:
            with unchanged(case.name + " readback"):
                result.readback = capture(case.readback, b"")
        return result


def differences(actual, expected, agent=False):
    errors = []
    if actual.stdin_unread != expected.stdin_unread:
        errors.append("stdin")
    for key in ("status", "stdout", "stderr", "files", "modes"):
        value = getattr(actual, key)
        if key in expected.events:
            errors.extend(validate(key, value, expected.events[key], agent))
        elif value != getattr(expected, key):
            errors.append(key)
    if actual.readback is not None and expected.readback is not None:
        errors.extend("readback." + key for key in differences(actual.readback, expected.readback, agent))
    elif actual.readback is not expected.readback:
        errors.append("readback")
    return errors


def file_bytes(files):
    return {name: data.hex() if data is not None else None for name, data in files.items()}


def snapshot(result):
    data = dict(status=result.status, stdout_hex=result.stdout.hex(), stderr_hex=result.stderr.hex(),
                files_hex=file_bytes(result.files), events=result.events)
    if result.modes:
        data["modes"] = result.modes
    if result.readback is not None:
        data["readback"] = snapshot(result.readback)
    return data


def write_json(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def compare(case, programs, builds, out, timeout, allow_known, jq_slurp=None):
    versions = [build["version"] for build in builds]
    agents = [build["agent_cli"] for build in builds]
    expected = [case.answer(v, agent, jq_slurp in (side, "both"))
                for v, agent, side in zip(versions, agents, ("before", "after"))]
    actual = [execute(p, case, timeout) for p in programs]
    mismatches = [differences(a, e, agent) for a, e, agent in zip(actual, expected, agents)]
    changed = [k for k in differences(*actual) if k not in expected[0].events or k not in expected[1].events]
    outcome = "pass"
    if any(mismatches):
        outcome = "fail"
    elif case.name == "explain" and agents == [False, True]:
        outcome = "addition"
    elif case.combined is not None and jq_slurp == "after" and changed == ["stdout"]:
        # Both event streams were independently verified above.
        outcome = "transition"
    elif changed:
        known = allow_known and case.legacy is not None and versions == ["0.14.0", "0.15.0"]
        outcome = "transition" if known else "fail"
    if outcome == "fail":
        # Raw bytes belong in a local replay only. The shareable report has
        # fixed identifiers and field names, even for unexpected CLI output.
        replay = dict(args=case.args, stdin_hex=case.data.hex(), initial_hex=file_bytes(case.initial),
                      before=snapshot(actual[0]), after=snapshot(actual[1]),
                      expected_before=snapshot(expected[0]), expected_after=snapshot(expected[1]))
        if case.unread_stdin:
            replay["before"]["stdin_unread"] = actual[0].stdin_unread
            replay["after"]["stdin_unread"] = actual[1].stdin_unread
        if case.initial_modes:
            replay.update(initial_modes=case.initial_modes, readback_args=case.readback)
        write_json(out / (case.name + ".json"), replay)
    return dict(id=case.name, outcome=outcome, changed=changed, before_errors=mismatches[0],
                after_errors=mismatches[1], timed_out=[
                    r.status is None or (r.readback is not None and r.readback.status is None) for r in actual])


def discovery_files(directory):
    # Keep only complete small files. A null entry means the name was observed
    # but its contents were skipped. Never descend into unexpected directories.
    files = {}
    remaining = DISCOVERY_TOTAL_BYTES

    def eligible(info):
        return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and info.st_size <= min(DISCOVERY_FILE_BYTES, remaining))

    def opener(name, flags):
        return os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)

    with os.scandir(directory) as entries:
        for index, entry in enumerate(entries):
            if index == DISCOVERY_ENTRIES:
                return files, True
            files[entry.name] = None
            try:
                if not eligible(entry.stat(follow_symlinks=False)):
                    continue
                # Recheck the opened descriptor in case the entry was replaced.
                with open(entry.name, "rb", buffering=0, opener=opener) as source:
                    info = os.fstat(source.fileno())
                    if not eligible(info):
                        continue
                    data = source.read(info.st_size)
                    remaining -= len(data)
                    if len(data) == info.st_size:
                        files[entry.name] = data
            except OSError:
                # A missing or unreadable file is still a side effect.
                continue
    return files, False


@unchanged("discovery")
def probe_discovery(program, required, timeout, *, current=False):
    with tempfile.TemporaryDirectory() as tmp:
        directory = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            result, unread = invoke_unread(program, ["--capabilities"], PROBE_STDIN, tmp, timeout)
            files, more_files = discovery_files(directory)
        finally:
            os.close(directory)
    errors = [] if unread else ["stdin"]
    if files:
        errors.append("files")
    names = None
    if required:
        errors.extend(differences(result, Result(0, result.stdout)))
        try:
            names = discovery.inventory(result.stdout)
        except ValueError as error:
            errors.append(str(error))
        else:
            if not set(discovery.BASE_OPTIONS).issubset(names):
                errors.append("missing")
            elif current and names != discovery.OPTIONS:
                errors.append("current-inventory")
    else:
        # A timeout, crash or arbitrary usage error cannot establish legacy behavior.
        errors.extend(differences(result, Result(2, stderr=b"Error: unknown option: capabilities\n")))
    # Attach the observations after differences() so each label appears once.
    result.stdin_unread = unread
    result.files = files
    result.more_files = more_files
    return result, names, errors


def compare_discovery(programs, builds, out, timeout, *, current=False):
    required = [b["discovery"] for b in builds]
    probes = [probe_discovery(p, flag, timeout, current=current) for p, flag in zip(programs, required)]
    actual, names, errors = zip(*probes)
    before, after = names
    added, removed = [], []
    if before is not None and after is not None:
        added = sorted(set(after) - set(before))
        removed = sorted(set(before) - set(after))
        if removed:
            errors[1].append("removed")
    elif required == [True, False]:
        errors[1].append("lost-discovery")
    outcome = "pass"
    if any(errors):
        outcome = "fail"
    elif required == [False, True] or added:
        outcome = "addition"
    if outcome == "fail" or added:
        def replay(result):
            return dict(snapshot(result), stdin_unread=result.stdin_unread, more_files=result.more_files)

        write_json(out / "discovery.json", dict(args=["--capabilities"], stdin_hex=PROBE_STDIN.hex(),
                   before=replay(actual[0]), after=replay(actual[1]), added=added, removed=removed))
    return dict(id="discovery", outcome=outcome, changed=["inventory"] if before != after else [],
                before_errors=errors[0], after_errors=errors[1], timed_out=[r.status is None for r in actual],
                inventories=[discovery.evidence(n) for n in names])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="fresh report directory")
    record_io = record_io_case()
    parser.add_argument("--case", choices=[c.name for c in cases()] + ["discovery", record_io.name, "file-edit"],
                        help="replay one case or the opt-in file-edit group (record-io is also opt-in)")
    parser.add_argument("--discovery", choices=["neither", "before", "after", "both"],
                        help="check --capabilities, requiring an inventory on the specified sides")
    parser.add_argument("--current-inventory", action="store_true",
                        help="require the exact current source inventory on both sides of a self-comparison")
    parser.add_argument("--agent-cli", choices=["before", "after", "both"],
                        help="require silent --check, diagnostic codes, logical counters and --explain on these builds")
    parser.add_argument("--jq-slurp", choices=["after", "both"],
                        help="require one combined slurp for all input files on these builds")
    parser.add_argument("--allow-known", action="store_true", help="accept exact 0.14.0 to 0.15.0 transitions")
    args = parser.parse_args()
    if args.case == "discovery" and not args.discovery:
        parser.error("--case discovery requires --discovery")
    if args.current_inventory and args.discovery != "both":
        parser.error("--current-inventory requires --discovery both")
    try:
        programs = [args.before.resolve(), args.after.resolve()]
        pins = tuple((side, p, program_stamp(side, p, "setup"))
                     for side, p in zip(("before", "after"), programs))
    except OSError as error:
        parser.error(str(error))
    token = COMPARED.set(pins)
    try:
        builds = []
        for side, program in zip(("before", "after"), programs):
            try:
                builds.append(identity(program, 5))
            except ValueError as error:
                raise ValueError(f"{side}: {error}") from error
        for side, build, program in zip(("before", "after"), builds, programs):
            result, errors = probe_preflight(program, 5)
            labels = ["timeout", *errors] if result.status is None else errors
            if result.status is None or "stdin" in errors or "files" in errors:
                raise ValueError(f"{side}: --check -n true failed isolation ({', '.join(labels)})")
            observed = not errors
            legacy = Result(2, stderr=b"Error: unknown option: check\n")
            if not observed and differences(result, legacy):
                raise ValueError(f"{side}: unexpected result from --check -n true")
            if args.agent_cli is not None:
                expected = args.agent_cli in (side, "both")
                if observed != expected:
                    requirement = "expected" if expected else "unexpected"
                    detail = f" ({', '.join(labels)})" if labels else ""
                    raise ValueError(f"{side}: {requirement} silent success from --check -n true{detail}")
            build["agent_cli"] = observed
        args.output.mkdir(parents=True, exist_ok=False)
        if args.case == "file-edit":
            selected = file_edit_cases()
        elif args.case == record_io.name:
            selected = [record_io]
        else:
            selected = (c for c in cases() if not args.case or c.name == args.case)
        results = [compare(c, programs, builds, args.output, 5, args.allow_known, args.jq_slurp) for c in selected]
        check_discovery = args.discovery and args.case in (None, "discovery")
        if check_discovery:
            for side, build in zip(("before", "after"), builds):
                build["discovery"] = args.discovery in (side, "both")
            results.append(compare_discovery(programs, builds, args.output, 5, current=args.current_inventory))
        report = dict(schema=3 if check_discovery else 2, before=builds[0], after=builds[1], cases=results)
        with unchanged("final digest"):
            for (side, path, _), build in zip(pins, builds):
                if hashlib.sha256(path.read_bytes()).hexdigest() != build["sha256"]:
                    raise ValueError(f"{side}: program changed during final digest")
        write_json(args.output / "report.json", report)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        parser.error(str(e))
    finally:
        COMPARED.reset(token)
    failures = [row["id"] for row in results if row["outcome"] == "fail"]
    for row in results:
        for side in ("before", "after"):
            for error in row[side + "_errors"]:
                print(row["id"], side, error)
    print(f"{len(results)} cases, {len(failures)} failed", *failures)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
