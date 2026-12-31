"""Offline JSONL worker comparison. Run from the repository root on Linux."""
import argparse
import hashlib
import json
import os
import platform
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path("scripts").resolve()))
import jsonl_first_result as latency


ENDPOINTS = ("stable", "before", "public", "serial", "w1", "w2", "w4", "w8")
IDENTICAL = ("jq", "jaq", "gojq", "qj", "sjq", "zq")
NATIVE = ("qq", "tq", "fq", "yq", "fx", "jello", "mlr", "polars", "duckdb", "qsv",
          "dsq", "sq", "trdsql", "logq", "jsift", "super", "jg", "jdx", "jql", "jp", "jj", "dasel")
QUERIES = dict(field=".n", select="select(.ok) | .n", repeat='"x" * .n',
               length='("x" * .n) | length', multiple=".n, .n", input="input")
SEED = 307
SIZE = 32768
ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C.UTF-8", TZ="UTC", NO_COLOR="1", USER="bench",
           POLARS_MAX_THREADS="8", OMP_NUM_THREADS="8", GOMAXPROCS="8", RAYON_NUM_THREADS="8",
           QSV_NO_NEWS="1", QSV_NO_UPDATE="1", OPENBLAS_NUM_THREADS="1")


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def digest(data):
    return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def fixtures(root, size):
    rows = [dict(n=i % 31 + 1, ok=i % 32 == 0, pad="a" * 48) for i in range(size)]
    records = [compact(r) + "\n" for r in rows]
    numbers = [str(r["n"]) + "\n" for r in rows]
    (root / "rows.jsonl").write_text("".join(records))
    (root / "grow.jsonl").write_bytes(b'{"n":2}\n{"n":1048576}\n{"n":1}\n')
    return dict(field="".join(numbers).encode(), select="".join(numbers[::32]).encode(),
                multiple="".join(n + n for n in numbers).encode(), input="".join(records[1::2]).encode(),
                repeat=b'"xx"\n"' + b"x" * 1048576 + b'"\n"x"\n', length=b"2\n1048576\n1\n")


def source(case):
    return "grow.jsonl" if case in ("repeat", "length") else "rows.jsonl"


def ordinary(case):
    return (["-e"] if case == "input" else []) + ["-c", QUERIES[case], source(case)]


def native(tool, case):
    """Return a native regular-file equivalent where one is available."""
    path, query = source(case), QUERIES[case]
    if tool in ("tq", "qq"):
        if tool == "qq" and case != "input":
            query = ".[] | (" + query + ")"
        return ["-i", "jsonl"] + (["-e"] if case == "input" else []) + ["-c", query, path]
    if case == "input":
        return None
    if tool == "fq":
        return ["-c", "-n", "-R", "inputs | fromjson | (" + query + ")", path]
    if tool == "yq":
        return ["-p=json", "-o=json", "-I=0", query, path]
    if tool == "fx":
        js = dict(field=".n", select="x => x.ok ? x.n : skip",
                  repeat="x => JSON.stringify('x'.repeat(x.n))", length="x => 'x'.repeat(x.n).length",
                  multiple="x => x.n+'\\n'+x.n")
        return ["--strict", path, js[case]]
    if tool == "jello":
        expr = dict(field="(x.n for x in _)", select="(x.n for x in _ if x.ok)",
                    repeat="('x' * x.n for x in _)", length="(len('x' * x.n) for x in _)",
                    multiple="(v for x in _ for v in (x.n, x.n))")
        return ["-Scl", expr[case], "-f", path]
    if tool == "mlr":
        repeat = ('s=""; t="x"; i=$n; while (i>0) {if (i % 2 == 1) { s=s.t }; i=i//2; t=t.t}; ')
        expr = dict(field="print $n", select="if ($ok) {print $n}", multiple="print $n; print $n",
                    repeat=repeat + 'print json_stringify(s)', length=repeat + 'print strlen(s)')
        return ["--ijsonl", "put", "-q", expr[case], path]
    if tool == "polars":
        string = 'pl.lit("x").repeat_by(pl.col("n")).list.join("")'
        expr = dict(field='.select("n")', select='.filter(pl.col("ok")).select("n")',
                    multiple='.select(pl.col("n").repeat_by(2).explode())',
                    repeat=f'''.select(pl.lit('"') + {string} + pl.lit('"'))''',
                    length=f'.select({string}.str.len_chars())')
        script = ('import sys,polars as pl; pl.scan_ndjson(sys.argv[1])' + expr[case]
                  + '.collect(engine="streaming").write_csv(sys.stdout,include_header=False,quote_style="never")')
        return ["-c", script, path]
    value = dict(field="n", select="n", multiple="unnest([n,n])",
                 repeat="to_json(repeat('x',n))", length="length(repeat('x',n))")[case]
    suffix = " where ok" if case == "select" else ""
    if tool in ("sq", "dsq", "trdsql"):
        repeat = "replace(hex(zeroblob(n)),'00','x')"
        if case in ("repeat", "length"):
            value = ("json_quote" if case == "repeat" else "length") + "(" + repeat + ")"
        if case == "multiple":
            value, suffix = "n", " cross join (select 1 union all select 2)"
    sql = f"select {value} as n from "
    if tool == "duckdb":
        return ["-batch", "-noheader", "-list", ":memory:", "-c",
                f"set threads=8; {sql}read_ndjson('{path}'){suffix}"]
    if tool == "qsv":
        return ["sqlp", "SKIP_INPUT", f"{sql}read_ndjson('{path}'){suffix}", "--format", "csv",
                "--streaming", "--quiet"]
    if tool == "sq":
        return ["sql", "--csv", "--no-header", sql + "data" + suffix]
    if tool == "trdsql":
        if case == "select":
            suffix = " where ok='true'"
        return ["-ijson", "-oraw", sql + "\x60" + path + "\x60" + suffix]
    if tool == "dsq":
        return [path, sql + "{}" + suffix]
    if tool == "logq":
        if case == "repeat":
            sql = "select repeat('x',n) as n from "
        return ["query", sql + "it" + suffix, "--table", "it:jsonl=" + path, "--output", "csv", "--threads", "8"]
    if tool == "super":
        expr = dict(field="values n", select="where ok | values n", multiple="values n,n",
                    repeat="values repeat('x',n)", length="values len(repeat('x',n))")
        return ["-i", "json", "-j", "-c", expr[case], path]
    if case not in ("field", "select"):
        return None
    if tool == "jsift":
        return ["--file", path, "--format", "tsv", "SELECT", "n"] + (
            ["WHERE", "ok", "eq", "b:true"] if case == "select" else [])
    path_expr = "[?(@.ok)].n" if case == "select" else "[*].n"
    if tool == "jg":
        return ["--porcelain", "-f", "jsonl", path_expr, path] if case == "field" else None
    if tool == "jdx":
        query = ".[ok == true].n" if case == "select" else ".[*].n"
        return ["--non-interactive", "-i", "ndjson", "-o", "ndjson", "-Q", query, path]
    if tool == "jp":
        return ["-c", "-f", path, "[?ok].n" if case == "select" else "[].n"]
    if tool == "jj":
        return ["-n", "-i", path, "..#(ok==true)#.n" if case == "select" else "..#.n"]
    if tool == "jql":
        return ["-s", "-i", '|={"ok"=true}|>"n"' if case == "select" else '"n"', path]
    if tool == "dasel":
        return ["-i", "json", "-o", "json", "--compact", "filter(ok).n" if case == "select" else "n"]
    raise ValueError(tool)


def command(tool, case):
    if tool in ("stable", "before", "public", *IDENTICAL):
        return tool, ordinary(case)
    if tool in ENDPOINTS:
        n = "0" if tool == "serial" else tool[1:]
        return "internal", ["run", n, *ordinary(case)]
    return tool, native(tool, case)


def prefix(opts, program):
    if program == "polars":
        return [sys.executable]
    binary = str((opts.bin / program).resolve(strict=True))
    if opts.loader and program in ("qj", "qsv", "jdx", "trdsql", "tq"):
        libraries = [str(opts.loader.parent)]
        if program in ("qsv", "jdx"):
            libraries.extend(opts.extra_lib)
        return [str(opts.loader), "--library-path", ":".join(libraries), binary]
    return [binary]


def environment(opts, root):
    return dict(ENV, HOME=str(root), TMPDIR=str(root), PYTHONPATH=str(opts.bin / "polars"))


def launch(opts, root, tool, case, args, timed=False):
    program = command(tool, case)[0]
    cmd = [*prefix(opts, program), *args]
    source_file = root / source(case) if tool in ("sq", "dasel") else Path(os.devnull)
    env = environment(opts, root)
    with source_file.open("rb") as data:
        if not timed:
            return subprocess.run(cmd, cwd=root, env=env, stdin=data, capture_output=True, timeout=30)
        # GNU time measures RSS after exec. The wait4 CPU times include the
        # wrapper and child. Direct Python wait4 RSS can include the parent.
        cost = root / "cost"
        cost.unlink(missing_ok=True)
        cmd = [str(opts.bin / "time"), "-q", "-o", str(cost), "-f", "%M %I %O", "--", *cmd]
        start = time.monotonic_ns()
        with subprocess.Popen(cmd, cwd=root, env=env, stdin=data, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, start_new_session=True) as child:
            try:
                result = latency.collect(latency.observe(child, start, 30))
                _, status, usage = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
            except BaseException:
                latency.stop(child)
                raise
    if result["timed_out"]:
        rss = reads = writes = None
    else:
        rss, reads, writes = map(int, cost.read_text().split())
    return dict(result, status=child.returncode, rss_kib=rss, user_us=round(usage.ru_utime * 1e6),
                system_us=round(usage.ru_stime * 1e6), block_in=reads, block_out=writes)


def probe(opts, root, tool, case, expected):
    program, args = command(tool, case)
    result = dict(tool=tool, case=case, program=program, args=args, eligible=False)
    if args is None:
        result["reason"] = ("no jq -e and input contract in this native interface" if case == "input"
                            else "no sibling predicate in this path projection" if case == "select"
                            else "projection interface without this expansion")
        return result
    try:
        child = launch(opts, root, tool, case, args)
    except subprocess.TimeoutExpired:
        if tool in ENDPOINTS:
            raise
        return dict(result, reason="30 s timeout")
    match = child.returncode == 0 and child.stdout == expected and not child.stderr
    result.update(status=child.returncode, stdout=digest(child.stdout), stderr=digest(child.stderr), eligible=match)
    if not match:
        result.update(prefix=child.stdout[:96].decode("utf-8", "backslashreplace"),
                      diagnostic=child.stderr[:160].decode("utf-8", "backslashreplace"))
        if tool in ENDPOINTS:
            raise ValueError(result)
    return result


def inspect_workers(opts, root, n, case, expected):
    child = launch(opts, root, "w" + str(n), case, ["probe", str(n), *ordinary(case)])
    fields = "started joined active scheduled evaluated committed offset slots reply_capacity full".split()
    stats = child.stderr.decode().strip().split()
    if len(stats) != len(fields) + 1 or child.returncode or child.stdout != expected:
        raise ValueError((case, n, stats))
    if stats[-1] not in ("true", "false"):
        raise ValueError((case, n, stats))
    facts = dict(zip(fields, map(int, stats[:-1])), resumed=stats[-1] == "true")
    if case in ("field", "select"):
        if not (facts["started"] == facts["active"] == facts["slots"] == n
                and facts["scheduled"] == facts["evaluated"] == facts["committed"] == opts.size
                and facts["full"] and not facts["resumed"]):
            raise ValueError((case, n, facts))
    elif case in ("repeat", "length"):
        if not (facts["started"] == n and facts["active"] == 1 and facts["scheduled"] == 3
                and facts["evaluated"] == 2 and facts["committed"] == 1 and facts["offset"] == 7
                and facts["resumed"]):
            raise ValueError((case, n, facts))
    elif any(facts.values()):
        raise ValueError((case, n, facts))
    if facts['started'] != facts['joined'] or facts['slots'] > n or facts['reply_capacity'] * n > 524288:
        raise ValueError((case, n, facts))
    return dict(case=case, workers=n, **facts)


def file_effects(opts):
    """Check both streams, status, names, modes and contents in fresh directories."""
    cases = dict(field=[".n"], status_input=["-e", "input"], input=["input"], exit=["-e", ".n"],
                 inplace=["-i", ".n"], named=["-o", "dest.jsonl", ".n"], overwrite=["-o", "rows.jsonl", ".n"],
                 alias_inplace=["-i", "-o", "./rows.jsonl", ".n"],
                 diagnostic=["--json-errors", "-i", "-o", "./rows.jsonl", ".n"],
                 separate=["-ie", "-o", "dest.jsonl", ".n"], expansion=["-c", ".n,.n"],
                 tail=["-ec", "select(.ok) | .n"], bad=["--json-errors", "-c", ".n"],
                 errors=["--json-errors", "-c", ".n"], bad_dest=["--json-errors", "-o", "dest.jsonl", ".n"])
    normal = '{"n":1,"ok":true}\n{"n":false,"ok":true}\n{}\n{}\n'
    bad = '{"n":1}\n{"n":2}\n{"n":3,"a":]}\n'
    errors = '{"n":1}\n4\n8\n{"n":7}\n'
    commands = {name: [opts.bin / name] for name in ("stable", "before", "public")}
    commands["serial"] = [opts.bin / "internal", "run", "0"]
    for mode in ("run", "late"):
        for n in (1, 2, 4, 8):
            commands[f"{mode}-{n}"] = [opts.bin / "internal", mode, str(n)]

    def invoke(command, args, data):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "rows.jsonl").write_text(data)
            (root / "dest.jsonl").write_text("original\n")
            child = subprocess.run([*command, *args, "rows.jsonl"], cwd=root, stdin=subprocess.DEVNULL,
                                   env=environment(opts, root), capture_output=True, timeout=10)
            files = {f.name: dict(data=f.read_bytes().decode(), mode=oct(f.stat().st_mode & 0o777))
                     for f in sorted(root.iterdir())}
            return dict(status=child.returncode, stdout=child.stdout.decode(), stderr=child.stderr.decode(), files=files)

    observed = []
    for name, args in cases.items():
        data = bad if name.startswith("bad") else errors if name == "errors" else normal
        record = None
        for tool, command in commands.items():
            result = invoke(command, args, data)
            if record is None:
                record = result
            if result != record:
                raise ValueError((tool, args, record, result))
        observed.append(dict(case=name, argv=[*args, "rows.jsonl"], source=data, **record))
    return dict(matched=list(commands), observations=observed)


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identities(opts):
    programs = {command(name, "field")[0] for name in opts.tools}
    paths = {name: opts.bin / name for name in programs if name != "polars"}
    if opts.measure:
        paths["time"] = opts.bin / "time"
    if opts.loader and programs.intersection(("qj", "qsv", "jdx", "trdsql", "tq")):
        paths["loader"] = opts.loader
    if "polars" in programs:
        paths["polars"] = next((opts.bin / "polars").glob("_polars_runtime_32/*.so"))
        paths["python"] = Path(sys.executable)
    return {name: checksum(paths[name]) for name in sorted(paths)}


def topology():
    with open("/proc/cpuinfo") as stream:
        name = next(line.partition(":")[2].strip() for line in stream if line.startswith("model name"))
    cores = []
    for cpu in sorted(os.sched_getaffinity(0)):
        topo = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology")
        cores.append([cpu, int((topo / "physical_package_id").read_text()), int((topo / "core_id").read_text())])
    return dict(model=name, cpu_socket_core=cores)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, required=True)
    parser.add_argument("--loader", type=Path, help="optional alternate glibc for qj, qsv, jdx, trdsql, tq")
    parser.add_argument("--extra-lib", action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--size", type=int, default=SIZE)
    programs = [*ENDPOINTS, *IDENTICAL, *NATIVE]
    parser.add_argument("--tools", nargs="+", default=programs, choices=programs)
    parser.add_argument("--measure", action="store_true")
    opts = parser.parse_args()
    if opts.size < 512 or opts.size % 2 or len(set(opts.tools)) != len(opts.tools):
        parser.error("use a positive even size of at least 512 and distinct tools")
    opts.output.mkdir(parents=True, exist_ok=False)
    opts.bin = opts.bin.resolve(strict=True)
    if opts.loader:
        opts.loader = opts.loader.resolve(strict=True)
        opts.extra_lib = [str(Path(d).resolve(strict=True)) for d in opts.extra_lib]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        expected = fixtures(root, opts.size)
        data = dict(seed=SEED, rows=opts.size, cpus=sorted(os.sched_getaffinity(0)), environment=ENV,
                    python=platform.python_version(), kernel=platform.release(),
                    hardware=topology(), executable_sha256=identities(opts),
                    inputs={p.name: digest(p.read_bytes()) for p in sorted(root.glob("*.jsonl"))},
                    outputs={case: digest(raw) for case, raw in expected.items()})
        if "w8" in opts.tools:
            data['controls'] = [inspect_workers(opts, root, n, case, raw)
                                for n in (1, 2, 4, 8) for case, raw in expected.items()]
        if set(ENDPOINTS).issubset(opts.tools):
            data["file_effects"] = file_effects(opts)
        data["tools"] = opts.tools
        (opts.output / "controls.json").write_text(json.dumps(data, indent=2) + "\n")
        pairs = []
        with (opts.output / "probes.jsonl").open("w") as f:
            for tool in opts.tools:
                passed = []
                for case in QUERIES:
                    row = probe(opts, root, tool, case, expected[case])
                    print(compact(row), file=f, flush=True)
                    if row["eligible"]:
                        pairs.append((tool, case))
                        passed.append(case)
                print(tool, *passed, flush=True)
        if not opts.measure:
            return
        rng = random.Random(SEED)
        with (opts.output / "samples.jsonl").open("w") as f:
            for iteration in range(6):
                order = pairs.copy()
                rng.shuffle(order)
                for position, (tool, case) in enumerate(order):
                    row = launch(opts, root, tool, case, command(tool, case)[1], timed=True)
                    if (row["status"] or row["timed_out"] or row["stderr"] != digest(b"")
                            or row["stdout"] != data["outputs"][case] or row["output"] != "complete"
                            or row["rss_kib"] <= 0 or row["first_record_ns"] is None):
                        if tool in ENDPOINTS:
                            raise ValueError((iteration, tool, case, row))
                        # Preserve all peer failures. One failure disqualifies the pair in every round.
                        row["invalid"] = True
                        print("exclude", iteration, tool, case, flush=True)
                    print(compact(dict(iteration=iteration, position=position, tool=tool, case=case, **row)),
                          file=f, flush=True)
                print("warm-up" if iteration == 0 else "round", iteration, len(order), flush=True)
        if data["executable_sha256"] != identities(opts):
            raise ValueError("an executable changed between screening and measurement")


if __name__ == "__main__":
    main()
