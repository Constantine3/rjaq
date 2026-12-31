"""Check the supplied local runtimes against the recorded release inventory."""

import ctypes
import errno
import hashlib
import json
import re
import runpy
import socket
import subprocess as sp
import tempfile
import zipfile
from pathlib import Path

METER = runpy.run_path(str(Path(__file__).with_name("meter.py")))
TIME_SHA256, environment = METER["TIME_SHA256"], METER["environment"]
TOOLS = runpy.run_path(str(Path(__file__).with_name("commands.py")))["TOOLS"]


HERE = Path(__file__).resolve().parent


def file_sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def tree_sha(root):
    cleaned = {
        str(p.relative_to(root)): file_sha(p)
        for p in Path(root).rglob("*")
        if p.is_file()
        and not p.is_symlink()
        and "__pycache__" not in p.parts
        and p.name != ".package-lock.json"
    }
    return hashlib.sha256(json.dumps(cleaned, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def isolate():
    # Same socket restrictions as the paired JSON probes in the rjaq repository.
    so = Path("/lib64/libseccomp.so.2")
    c = ctypes
    lib = c.CDLL(str(so) if so.is_file() else "libseccomp.so.2")
    lib.seccomp_init.argtypes = [c.c_uint32]
    lib.seccomp_init.restype = c.c_void_p
    lib.seccomp_load.argtypes = lib.seccomp_release.argtypes = [c.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes = [c.c_char_p]
    lib.seccomp_rule_add.argtypes = [c.c_void_p, c.c_uint32, c.c_int, c.c_uint]
    ctx = lib.seccomp_init(0x7FFF0000)
    if not ctx:
        raise RuntimeError("seccomp_init failed")
    try:
        for name in (b"socket", b"connect", b"sendmsg", b"sendmmsg", b"io_uring_setup"):
            n = lib.seccomp_syscall_resolve_name(name)
            if n < 0 or lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, n, 0):
                raise RuntimeError("seccomp_rule_add failed")
        if lib.seccomp_load(ctx):
            raise RuntimeError("seccomp_load failed")
    finally:
        lib.seccomp_release(ctx)
    try:
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).close()
    except PermissionError:
        return
    raise RuntimeError("network restriction inactive")


def files(paths, identities):
    assert set(TOOLS) == set(identities) == set(paths["commands"])
    timer = Path(paths["time"]).resolve(strict=True)
    assert file_sha(timer) == TIME_SHA256
    assert timer.samefile(paths["time"])
    formula = Path(paths["formula"])
    r = identities["rjaq"]
    assert file_sha(formula) == r["formula"]["sha256"]
    for key in ("sha256", "url"):
        assert r[key] in formula.read_text()
    for name, v in identities.items():
        cmd = paths["commands"][name]
        path = Path(cmd[-1])
        if name == "polars":
            (path,) = Path(paths["polars_root"]).glob("_polars_runtime*/*.so")
            assert file_sha(cmd[0]) == v["python"]
        if name == "jonq":
            assert file_sha(cmd[0]) == v["runtime"]["python"]["sha256"]
            assert file_sha(path.parent / "jq") == v["runtime"]["jq"]["sha256"]
        if name in ("ndjson-cli", "jsonfilter", "jora"):
            if name == "ndjson-cli":
                assert file_sha(path.with_name("ndjson-split")) == v["split_sha256"]
            assert file_sha(cmd[0]) == v["node"]["sha256"]
            root = path.parents[2 if name == "jora" else 1]
            assert tree_sha(root) == v["tree_sha256"]
        assert file_sha(path) == v["sha256"], name
        if "loader" in v:
            assert len(cmd) == 4 and cmd[1] == "--library-path"
            assert file_sha(cmd[0]) == v["loader"][Path(cmd[0]).name]
            with tempfile.TemporaryDirectory(dir=HERE) as wd:
                ls = sp.run(
                    cmd[:-1] + ["--list", cmd[-1]],
                    cwd=wd,
                    env=environment(wd),
                    capture_output=True,
                    check=True,
                    text=True,
                )
            assert not ls.stderr
            libs = [Path(cmd[0])]
            for line in ls.stdout.splitlines():
                if re.fullmatch(r"\s*(?:linux-vdso\.so\.\d+ )?\(0x[0-9a-f]+\)", line):
                    continue
                m = re.fullmatch(r"\s*\S+ => (/.+?) \(0x[0-9a-f]+\)", line)
                assert m, (name, line)
                dep = Path(m[1])
                if dep.resolve() != libs[0].resolve():
                    libs.append(dep)
            assert {lib.name: file_sha(lib) for lib in libs} == v["loader"], name
    for name in ("polars", "jonq"):
        wheels = paths[name + "_wheels"]
        root = (
            Path(paths["polars_root"])
            if name == "polars"
            else Path(paths["commands"]["jonq"][-1]).parents[1] / "site"
        )
        assert sorted(map(file_sha, wheels)) == sorted(identities[name]["wheels"])
        expected = {}
        for wheel in wheels:
            with zipfile.ZipFile(wheel) as dist:
                for item in dist.infolist():
                    if item.is_dir():
                        continue
                    if name == "polars" and not item.filename.startswith(("polars/", "_polars_runtime_")):
                        continue
                    expected[item.filename] = hashlib.sha256(dist.read(item)).hexdigest()
        checked = [root] if name == "jonq" else [root / "polars", root / "_polars_runtime_32"]
        actual = {
            f.relative_to(root).as_posix(): file_sha(f)
            for d in checked
            for f in d.rglob("*")
            if f.is_file() and "__pycache__" not in f.parts
        }
        assert actual == expected, name


def verify_version(paths, name, v):
    cmd = paths["commands"][name]
    if name == "jsonfilter":
        argv = [
            cmd[0],
            "-p",
            "require(process.argv[1]).version",
            str(Path(cmd[-1]).parent / "package.json"),
        ]
    else:
        opts = {
            "polars": [
                "-c",
                "import sys; sys.path.insert(0,sys.argv[1]); import polars; print(polars.__version__)",
                paths["polars_root"],
            ],
            "dasel": ["version"],
            "jello": ["-v"],
            "trdsql": ["-version"],
            "super": ["-version"],
            "flatjsonl": ["-version"],
        }
        argv = cmd + opts.get(name, ["--version"])
    with tempfile.TemporaryDirectory(dir=HERE) as wd:
        p = sp.run(argv, capture_output=True, cwd=wd, env=environment(wd), timeout=20)
    text = (p.stdout + p.stderr).decode(errors="replace").strip()
    if name == "jello":
        text = "\n".join(text.splitlines()[:2])
    if name == "qsv":
        text = text.split(";")[0]
    assert p.returncode == 0 and text == v["version_output"], (
        name,
        p.returncode,
        text[:180],
        v["version_output"],
    )
    return text
