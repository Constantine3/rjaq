"""Decode every observed probe, including the original output of rejected commands."""

import hashlib
import json
import re
import runpy
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTROLS = runpy.run_path(str(ROOT / "controls.py"))


def info(data):
    return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def tiny_pilot():
    small = [dict(n=n, ok=ok, pad="a" * 48) for n, ok in ((3, True), (1, False), (3, True))]
    encode = CONTROLS["RUN"]["CASES"]["line"]
    data = b"".join(encode(v) for v in small)
    tiny = b"".join(encode({"n": v}) for v in ["a", 0, "雪"])
    return {
        "field": (data, b"3\n1\n3\n"),
        "sparse": (data, b"3\n3\n"),
        "strings": (data, b'"xxx"\n"x"\n"xxx"\n'),
        "tiny": (tiny, '"a"\n0\n"雪"\n'.encode()),
    }


def fixtures(specs, folder):
    return {
        case: tuple((folder / job[k]["path"]).read_bytes() for k in ("input", "output"))
        for case, job in specs.items()
    }


def diagnostic(name, job, data, detail, phase, day):
    """Restore long messages and the dated pipe diagnostic from its redacted clock time."""
    if name == "tq":
        return b"tq: runtime error: cannot multiply string and number\n" * data.count(b"\n")
    if name == "jql":
        return b"Value " + data.partition(b"\n")[0] + b" is not a JSON array (object)\n"
    if name == "dasel":
        return (
            b"dasel: error: error executing selector: branch execution error when processing "
            b"ast.ChainedExpr: error executing expression: execution error when processing "
            b"ast.FilterExpr: cannot filter over non-array\n"
        )
    if name == "qsv":
        sql = job["args"][2].encode()
        return (
            b"Failed to execute query:\n" + sql + b"\n\nERROR: Polars error: Attached { error: IO "
            b'{ error: Os { code: 19, kind: Uncategorized, message: "No such device" }, msg: None }, '
            b"attachment: SqlLocation(SqlLocation { kind: Statement, start: SqlPosition { line: 1, "
            b'column: 1 }, end: SqlPosition { line: 1, column: 1 }, line: "' + sql + b'" }) }\n'
        )
    if name == "flatjsonl" and job["mode"] == "pipe":
        clock = re.search(r"\d{2}:\d{2}:\d{2}", detail["diagnostic"])[0]
        return f"{day} {clock} /dev/stdin: empty file\n".encode()
    if name == "super" and phase == "pilot" and job["mode"] == "pipe":
        expr = job["args"][4]

        def missing(field, column):
            return (
                f'no such field "{field}": . applied to null at line 1, column {column}:\n'
                f"{expr}\n" + (" " * (column - 1)) + ("~" * len(field)) + "\n"
            )

        if job["case"] == "sparse":
            return (missing("ok", 7) + missing("n", 19)).encode()
        if job["case"] == "strings":
            return (
                f"no such function at line 1, column 8:\n{expr}\n       ~~~~~~~~~~~~~\n" + missing("n", 19)
            ).encode()
    return detail["diagnostic"].encode()


def rejected(job, data, out, row, detail, phase):
    """Generate the observed framing without running the tool or repairing the output."""
    n = job["program"]
    case = job["case"]
    if row["exit"]:
        if n in ("qq", "jonq"):
            return detail["prefix"].encode()
        return b""
    if n == "jonq" and case == "sparse":
        return b""
    if n == "jdx":
        return b"\n".join(
            json.dumps(json.loads(line), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            for line in data.splitlines()
        )
    if n == "jp":
        return b"null\n"
    if n == "jora":
        return b"\n".join(dict.fromkeys(out.splitlines()))
    if n == "jj":
        return b"[" + b",".join(out.splitlines()) + b"]\n"
    if n == "dasel":
        return b"\n\n".join(out.splitlines()) + b"\n"
    if n == "dsq":

        def convert(v):
            return b'"' + v + b'.0"' if case == "tiny" and v.isdigit() else v

        return b"[" + b",\n".join(b'{"n":' + convert(v) + b"}" for v in out.splitlines()) + b"]\n"
    if n in ("polars", "sq") or (phase == "pilot" and n == "trdsql"):
        return b"".join((b'"' + v + b'"' if v.isdigit() else v) + b"\n" for v in out.splitlines())
    if n in ("qsv", "trdsql", "logq", "jsift", "jonq", "flatjsonl"):
        return (b"n\n" if n == "qsv" else b"") + out.replace(b'"', b"")
    raise ValueError((n, case, row))


def inspect(phase, records, failures, streams, jobs, files, date):
    details = {d["job"]: d for d in failures}
    ok = set()
    assert len(details) == len(failures)
    for row in records:
        i = row["job"]
        job = jobs[i]
        name = job["program"]
        data, out = files[job["case"]]
        if row["match"]:
            actual, err = out, b""
            assert row["exit"] == 0
            if "sent" in row:
                assert row["sent"] == (len(data) if job["mode"] == "pipe" else 0)
            ok.add(i)
        else:
            detail = details.pop(i)
            actual = rejected(job, data, out, row, detail, phase)
            err = (
                diagnostic(name, job, data, detail, phase, date[:10].replace("-", "/"))
                if detail["diagnostic"]
                else b""
            )
            assert actual != out or err or row["exit"] != 0
            if phase != "pilot" and actual != out:
                pos = next(
                    (k for k, (a, b) in enumerate(zip(actual, out)) if a != b), min(len(actual), len(out))
                )
                assert pos == detail["first_difference"]
        for key, buf in [("stdout", actual), ("stderr", err)]:
            if streams[row[key]] != info(buf):
                raise ValueError(
                    (phase, i, name, job["case"], job["mode"], key, len(buf), streams[row[key]])
                )
    assert not details
    return ok


def audit(meta, probes, work=None, results=ROOT):
    jobs = meta["jobs"]
    ids = [i for i, j in enumerate(jobs) if "skip" not in j]
    ok = {}
    with tempfile.TemporaryDirectory(dir=work) as d:
        p = Path(d)
        assert CONTROLS["RUN"]["CASES"]["generate"](p) == meta["cases"]
        records = list(probes)
        assert [r["job"] for r in records] == ids
        ok["probe"] = inspect(
            "probe",
            records,
            [d for d in meta["failures"] if d["round"] == -1],
            meta["streams"],
            jobs,
            fixtures(meta["cases"], p),
            meta["started"],
        )
        for phase in ("controls", "pilot"):
            directory = results if phase == "controls" and (results / "controls.json").exists() else ROOT
            source = json.loads((directory / (phase + ".json")).read_bytes())
            rows = [dict(zip(source["columns"], r, strict=True)) for r in source["rows"]]
            commands = jobs.copy()
            if phase == "controls":
                assert source["cases"] == CONTROLS["examples"](p, meta["cases"])
                files = fixtures(source["cases"], p)
            else:
                files = tiny_pilot()
                for index, args in source["overrides"].items():
                    i = int(index)
                    assert jobs[i]["program"] in ("trdsql", "super", "jonq")
                    assert jobs[i]["args"] != args
                    commands[i] = dict(jobs[i], args=args)
            assert [r["job"] for r in rows] == [j for j in ids if jobs[j]["case"] in files]
            ok[phase] = inspect(
                phase,
                rows,
                source["failures"],
                source["streams"],
                commands,
                files,
                source.get("checked", "2026-12-31"),
            )
    if not ok["probe"].issubset(ok["controls"]):
        raise ValueError("A screened command failed the nonperiodic check")
    return dict(
        pilot=len(ok["pilot"]),
        probe=len(ok["probe"]),
        controls=len(ok["controls"]),
        small_only=sorted(ok["controls"] - ok["probe"]),
    )
