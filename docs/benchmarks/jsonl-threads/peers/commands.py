"""Direct argv for each published program, transport and query."""

IDENTICAL = ("rjaq", "jq", "jaq", "gojq", "qj", "sjq", "zq")
OPT_IN = ("qj-8", "sjq-8")
NATIVE = (
    "qq",
    "tq",
    "fq",
    "yq",
    "fx",
    "jello",
    "mlr",
    "polars",
    "duckdb",
    "qsv",
    "dsq",
    "sq",
    "trdsql",
    "logq",
    "jsift",
    "super",
    "jg",
    "jdx",
    "jql",
    "jp",
    "jj",
    "dasel",
    "nu",
    "jonq",
    "flatjsonl",
    "ndjson-cli",
    "jsonfilter",
    "jora",
)
TOOLS = IDENTICAL + NATIVE
PROFILES = IDENTICAL + OPT_IN + NATIVE
REDIRECT = {"sq", "dasel", "ndjson-cli", "jsonfilter"}
TRANSPORTS = ("file", "pipe")


def group(name, transport):
    if name in IDENTICAL:
        return "identical"
    if name in OPT_IN:
        return "explicit"
    if transport == "file" and name in REDIRECT:
        return "redirect"
    return "native"


def command(name, transport, case):
    """Return the tool arguments or an explicit exclusion for this operation."""
    filename = case["input"]["path"]
    pipe = transport == "pipe"
    tail = [] if pipe else [filename]
    source = "/dev/stdin" if pipe else filename
    query = case["filter"]
    sparse = query.startswith("select")
    repeat = query.startswith('"x"')
    if name in IDENTICAL:
        return ["-c", query, *tail]
    if name in OPT_IN:
        return ["--threads", "8", "-c", query, *tail]
    if name in ("qq", "tq", "fq"):
        decode = ["-d", "jsonl"] if name == "fq" else ["-i", "jsonl"]
        expr = query if name == "tq" else ".[] | (" + query + ")"
        return [*decode, "-c", expr, *tail]
    if name == "yq":
        return ["-p=json", "-o=json", "-I=0", query, *tail]
    if name == "fx":
        expr = "'x'.repeat(x.n)" if repeat else "x.n"
        gate = "x.ok ? " if sparse else ""
        end = " : skip" if sparse else ""
        return ["--strict", *tail, f"x => {gate}JSON.stringify({expr}){end}"]
    if name == "jello":
        gate = " if x.ok" if sparse else ""
        expr = "'x' * x.n" if repeat else "x.n"
        return ["-Scl", f"({expr} for x in _{gate})", *([] if pipe else ["-f", filename])]
    if name == "mlr":
        expr = "print json_stringify($n)"
        if sparse:
            expr = "if ($ok) {" + expr + "}"
        if repeat:
            expr = (
                's=""; t="x"; i=$n; while (i>0) { if (i % 2 == 1) { s=s.t }; '
                "i=i//2; t=t.t }; print json_stringify(s)"
            )
        return ["--ijsonl", "put", "-q", expr, *tail]
    if name == "polars":
        src = "sys.stdin.buffer" if pipe else "sys.argv[2]"
        gate = '.filter(pl.col("ok"))' if sparse else ""
        expr = 'pl.lit("x").repeat_by(pl.col("n")).list.join("")' if repeat else 'pl.col("n")'
        script = (
            "import sys; sys.path.insert(0,sys.argv[1]); import polars as pl; "
            f"pl.scan_ndjson({src},credential_provider=None){gate}.select({expr})"
            '.collect(engine="streaming").write_csv(sys.stdout,include_header=False,quote_style="non_numeric")'
        )
        return ["-c", script, "{polars_root}", *tail]
    gate = " WHERE ok" if sparse else ""
    scalar = "repeat('x',n)" if repeat else "n"
    if name == "duckdb":
        sql = f"SET threads=8; SELECT to_json({scalar}) FROM read_ndjson('{source}'){gate}"
        return ["-batch", "-noheader", "-list", ":memory:", "-c", sql]
    if name == "qsv":
        sql = f"SELECT {scalar} AS n FROM read_ndjson('{source}'){gate}"
        return ["sqlp", "SKIP_INPUT", sql, "--format", "csv", "--streaming", "--quiet"]
    if name == "logq":
        input_name = "stdin" if pipe else filename
        return [
            "query",
            f"SELECT {scalar} AS n FROM it{gate}",
            "--table",
            "it:jsonl=" + input_name,
            "--output",
            "csv",
            "--threads",
            "8",
        ]
    if name in ("dsq", "sq", "trdsql"):
        value = "replace(hex(zeroblob(n)),'00','x')" if repeat else "n"
        if name == "sq":
            return ["sql", "--text", "--no-header", f"SELECT json_quote({value}) FROM data{gate}"]
        if name == "dsq":
            return [*(["-s", "jsonl"] if pipe else tail), f"SELECT {value} AS n FROM {{}}{gate}"]
        operand = "stdin" if pipe else chr(96) + filename + chr(96)
        where = " WHERE ok='true'" if sparse else ""
        encoded = f"json_quote({value})" if repeat else value
        return ["-ijson", "-oraw", f"SELECT {encoded} AS n FROM {operand}{where}"]
    if name == "super":
        prefix = "where ok | " if sparse else ""
        expr = 'repeat("x",n)' if repeat else "n"
        return ["-i", "json", "-j", "-c", prefix + "values " + expr, *(["-"] if pipe else tail)]
    if name == "nu":
        read = "$in" if pipe else "open --raw " + filename
        gate = " | where ok" if sparse else ""
        expr = '(1..$r.n | each { "x" } | str join)' if repeat else "$r.n"
        nu = (
            f"{read} | from json --objects --strict{gate} | "
            "each {|r| " + expr + " | to json --raw | print } | ignore"
        )
        return ["--no-config-file", *(["--stdin"] if pipe else []), "--commands", nu]
    if name == "ndjson-cli":
        if sparse:
            return ["d.ok ? [d.n] : []"]
        return ["'x'.repeat(d.n)" if repeat else "d.n"]
    if repeat:
        return "repeat"
    if name == "jsift":
        return [
            *([] if pipe else ["--file", filename]),
            "--format",
            "tsv",
            "SELECT",
            "n",
            *(["WHERE", "ok", "eq", "b:true"] if sparse else []),
        ]
    if name == "jg":
        if sparse:
            return "sibling"
        return ["--porcelain", "-f", "jsonl", "[*].n", *tail]
    if name == "jdx":
        expr = ".[ok == true].n" if sparse else ".[*].n"
        return ["--non-interactive", "-i", "ndjson", "-o", "ndjson", "-Q", expr, *tail]
    if name == "jql":
        return ["-s", "-i", '|={"ok"=true}|>"n"' if sparse else '"n"', *tail]
    if name == "jp":
        return ["-c", *([] if pipe else ["-f", filename]), "[?ok].n" if sparse else "[].n"]
    if name == "jj":
        return ["-n", *([] if pipe else ["-i", filename]), "..#(ok==true)#.n" if sparse else "..#.n"]
    if name == "dasel":
        return ["-i", "json", "-o", "json", "--compact", "filter(ok).n" if sparse else "n"]
    if name == "jonq":
        return ["-" if pipe else filename, "select n if ok" if sparse else "select n", "--ndjson", "-r"]
    if name == "flatjsonl":
        if sparse:
            return "sibling"
        return ["-input", source, "-raw", "/dev/stdout", "-get-key", ".n", "-verbosity", "0"]
    if name == "jsonfilter":
        return "sibling" if sparse else ["n"]
    if name == "jora":
        return [
            *([] if pipe else ["-i", filename]),
            "-e",
            "jsonl",
            "-q",
            ".[ok].map(=>n)" if sparse else "map(=>n)",
        ]
    raise KeyError(name)


def jobs(cases):
    """Store the public arguments once, preserving the order of the matrix."""
    for name in PROFILES:
        for transport in TRANSPORTS:
            for case, spec in cases.items():
                tool = name.removesuffix("-8")
                row = dict(
                    profile=name, program=tool, mode=transport, case=case, group=group(name, transport)
                )
                if tool == "ndjson-cli" and case == "sparse":
                    row["entry"] = "ndjson-split"
                expr = command(name, transport, spec)
                if isinstance(expr, str):
                    row["skip"] = expr
                else:
                    row["args"] = expr
                yield row
