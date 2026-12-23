"""Prepare and verify Linux releases locally. No command publishes or changes tags."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FORMULA = Path("Formula/rjaq.rb")
ASSET = "rjaq-linux-x86_64"
ARCHIVE = "verification.zip"
REPORTS = ("build.txt", "native.txt", "differential.txt", "upstream.jsonl",
           "performance/build.txt", "performance/stream.txt", "performance/response.txt",
           "performance/groups.jsonl", "performance/budgets.jsonl",
           "performance/summaries.jsonl", "performance/traces.jsonl")
TAP = "constantine3/rjaq/rjaq"
DOWNLOAD = "https://github.com/Constantine3/rjaq/releases/download"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def output(*cmd, **kwargs):
    return subprocess.check_output(cmd, text=True, **kwargs).strip()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def version(tag):
    require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag), f"invalid release tag {tag}")
    return tag[1:]


def metadata(tag, digest):
    return dict(url=f"{DOWNLOAD}/{tag}/{ASSET}", version=version(tag), sha256=digest)


def formula_fields(text):
    result = {}
    for key in ("url", "version", "sha256"):
        found = re.findall(rf'^  {key} "([^"]+)"', text, re.M)
        require(len(found) == 1, f"expected one formula {key}")
        result[key] = found[0]
    return result


def check_formula(text, tag, digest):
    fields = formula_fields(text)
    for key, expected in metadata(tag, digest).items():
        require(fields[key] == expected, f"formula {key} mismatch, expected {expected}")


def executable(binary, tag, digest):
    require(sha(binary) == digest, f"checksum mismatch for {binary}")
    require(output(binary, "--version") == f"rjaq {version(tag)}", f"binary version mismatch for {tag}")


def update_formula(tag):
    binary = ROOT / "bazel-bin/rjaq"
    digest = sha(binary)
    executable(binary, tag, digest)
    require(sha(binary.with_suffix(".verdict")) == digest, "build does not match its verdict")
    text = FORMULA.read_text()
    old = formula_fields(text)
    for key, value in metadata(tag, digest).items():
        text = text.replace(f'  {key} "{old[key]}"', f'  {key} "{value}"')
    check_formula(text, tag, digest)
    FORMULA.write_text(text)


def check_assets(stage, tag):
    binary = stage / ASSET
    digest = sha(binary)
    check_formula(FORMULA.read_text(), tag, digest)
    require((stage / "SHA256SUMS").read_bytes() == f"{digest}  {ASSET}\n".encode(),
            "invalid SHA256SUMS or asset name")
    executable(binary, tag, digest)
    return digest


def check_measurements(name, data, candidate):
    rows = [json.loads(line) for line in data.splitlines()]
    for row in rows:
        samples = row.get("samples", [])
        require(samples and all(len(pair) == 2 for pair in samples)
                and len(samples) == len(row.get("throughput_MiB_s", []))
                and {"spill_bytes", "merge_passes"} <= row.get("group_stats", {}).keys(),
                f"incomplete measurements in {name}")
    if name == "performance/groups.jsonl":
        require({r.get("groups") for r in rows} == {200000, 1000000}, "missing group scale results")
    else:
        versions = {"rjaq": candidate, "before": "rjaq 0.10.0"}
        pairs = {(r.get("case"), r.get("program"), r.get("version")) for r in rows}
        cases = {r.get("case") for r in rows}
        expected = {(case, program, value) for case in cases for program, value in versions.items()}
        require(cases and None not in cases and len(pairs) == len(rows) and pairs == expected,
                f"missing comparison in {name}")


def check_reports(files, revision, toolchain, compiler_digest, tag):
    require(all(files.values()), "empty verification report")
    lines = files["build.txt"].decode().splitlines()
    expected = [f"rjaq revision {revision}", f"Rattle revision {toolchain}", f"rjaq {version(tag)}"]
    require(lines[:3] == expected and len(lines) >= 5, "verification revision or version mismatch")
    require(re.fullmatch(r"[0-9a-f]{64}  [.]/bazel-bin/rjaq", lines[3]), "invalid binary digest")
    require(lines[4] == f"{compiler_digest}  .rattle/rattle/build/rattle", "compiler checksum mismatch")
    require(files["performance/build.txt"].decode().splitlines()[:5] == lines[:5],
            "benchmarks used a different build")
    digest = lines[3].split()[0]
    cases = [json.loads(line) for line in files["upstream.jsonl"].splitlines()]
    require(cases and all(c.get("passed") and c.get("binary_sha256") == digest for c in cases),
            "upstream results do not match the verified binary")
    for name, data in files.items():
        if name.startswith("performance/") and name.endswith(".jsonl"):
            check_measurements(name, data, lines[2])
    return digest


def verification(reports, revision, toolchain, compiler_digest, tag, archive, *, fresh=False):
    # Package only the files checked here. Keep local logs and failure inputs private.
    files = {name: (reports / name).read_bytes() for name in REPORTS}
    manifest = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                       for name, data in files.items()).encode()
    marker = reports / "verified.sha256"
    if not fresh:
        require(marker.read_bytes() == manifest, "missing or incomplete verification results")
    digest = check_reports(files, revision, toolchain, compiler_digest, tag)
    files[marker.name] = manifest
    with zipfile.ZipFile(archive, "w") as bundle:
        for name, data in files.items():
            # Use fixed timestamps so repacking the same reports gives the same bytes.
            bundle.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    if fresh:
        marker.write_bytes(manifest)
    return digest


def clean_build(root, revision, rattle, dest):
    # Both the source tree and the Bazel action cache are new for each build.
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        source = work / "source"
        source.mkdir()
        archive = work / "source.tar"
        subprocess.run(["git", "archive", "-o", archive, revision], check=True)
        subprocess.run(["tar", "-xf", archive, "-C", source], check=True)
        (source / ".rattle").symlink_to(rattle)
        subprocess.run(["bazel", "--batch", "--nosystem_rc", "--nohome_rc",
                        f"--output_base={work}/build", "build", "//:rjaq"], cwd=source, check=True)
        binary = source / "bazel-bin/rjaq"
        require(sha(binary) == sha(binary.with_suffix(".verdict")), "clean build failed verdict check")
        shutil.copyfile(binary, dest)
        dest.chmod(0o755)
    print(f"{dest.name} {sha(dest)}", flush=True)


def brew_check(root, template, revision, candidate, previous=None):
    """Run one path in a private copy of a Linux Homebrew installation."""
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        prefix = work / "prefix"
        shutil.copytree(template, prefix, symlinks=True, ignore=shutil.ignore_patterns("rjaq", "homebrew-rjaq"))
        brew = prefix / "bin/brew"
        env = {k: v for k, v in os.environ.items() if not k.startswith("HOMEBREW_")}
        (work / "tmp").mkdir()
        (work / "home").mkdir()
        env.update(HOME=str(work / "home"), XDG_CONFIG_HOME=str(work / "config"),
                   TMPDIR=str(work / "tmp"), PATH=f"{prefix}/bin:{env['PATH']}",
                   HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_ANALYTICS="1",
                   HOMEBREW_NO_INSTALL_CLEANUP="1", HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK="1",
                   HOMEBREW_NO_ENV_HINTS="1", HOMEBREW_CACHE=str(work / "cache"),
                   HOMEBREW_LOGS=str(work / "logs"), HOMEBREW_TEMP=str(work / "tmp"))
        repo = prefix / "Homebrew"
        if (repo / "Library/Taps/homebrew/homebrew-core").is_dir():
            env["HOMEBREW_NO_INSTALL_FROM_API"] = "1"
        require(output(brew, "--prefix", env=env) == str(prefix), "unexpected brew prefix")
        require(output(brew, "--repository", env=env) == str(repo), "unexpected brew repository")
        tap = repo / "Library/Taps/constantine3/homebrew-rjaq"
        subprocess.run(["git", "clone", "-q", "--no-hardlinks", "--no-checkout", ROOT, tap], check=True)

        subprocess.run(["git", "-C", tap, "remote", "set-url", "origin",
                        "https://github.com/Constantine3/rjaq.git"], check=True)
        if (repo / "Library/Homebrew/cmd/trust.rb").exists():
            subprocess.run([brew, "trust", "--formula", TAP], env=env, check=True, cwd=work)

        def install(action, ref, release):
            tag, binary = release
            subprocess.run(["git", "-C", tap, "checkout", "-q", "--detach", ref], check=True)
            digest = sha(binary)
            check_formula((tap / FORMULA).read_text(), tag, digest)
            # Populate the exact cache key for the published URL. The formula
            # and Homebrew's checksum verification stay unchanged.
            cache = Path(output(brew, "--cache", "--build-from-source", TAP, env=env))
            require((work / "cache") in cache.resolve().parents, "unexpected brew download location")
            cache.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(binary, cache)
            subprocess.run([brew, action, TAP], env=env, check=True, cwd=work)
            executable(prefix / "bin/rjaq", tag, digest)
            subprocess.run([brew, "test", TAP], env=env, check=True, cwd=work)

        if previous:
            install("install", previous[0], previous)
        install("upgrade" if previous else "install", revision, candidate)


def toolchain_info():
    rattle = (ROOT / ".rattle").resolve(strict=True)
    toolchain = output("git", "-C", rattle, "rev-parse", "HEAD")
    require(f"revision={toolchain}" in Path("scripts/setup.sh").read_text().splitlines(),
            "Rattle revision differs from scripts/setup.sh")
    require(not output("git", "-C", rattle, "status", "--porcelain", "-uno"), "modified Rattle checkout")
    return rattle, toolchain, sha(rattle / "rattle/build/rattle")


def verify(reports, revision, tag):
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "verified.sha256").write_bytes(b"")
    archive = reports / ARCHIVE
    archive.unlink(missing_ok=True)
    env = dict(os.environ, CI_REPORTS=str(reports.resolve()))
    for job in ("verify", "bench"):
        subprocess.run(["./scripts/ci.sh", job], env=env, check=True)
    require(output("git", "rev-parse", "HEAD") == revision and not output("git", "status", "--porcelain"),
            "checkout changed during verification")
    _, toolchain, compiler_digest = toolchain_info()
    digest = verification(reports, revision, toolchain, compiler_digest, tag, archive, fresh=True)
    print(f"Verified {revision} ({digest}). Reports in {archive}")


def dry_run(args, stage, revision):
    rattle, toolchain, compiler_digest = toolchain_info()
    subprocess.run(["./scripts/ci.sh", "check"], check=True)
    subprocess.run(["python3", "tests/release_checks.py"], check=True)
    previous = output("git", "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", "HEAD^")
    require(tuple(map(int, version(previous).split("."))) < tuple(map(int, version(args.tag).split("."))),
            "expected an upgrade from the previous release")
    previous_formula = output("git", "show", f"{previous}:{FORMULA}")
    prior = formula_fields(previous_formula)
    check_formula(previous_formula, previous, prior["sha256"])
    stage.mkdir(parents=True, exist_ok=True)
    receipt = stage / "release.json"
    receipt.unlink(missing_ok=True)
    archive = stage / ARCHIVE
    digest = verification(args.verification, revision, toolchain, compiler_digest, args.tag, archive)
    report_digest = sha(archive)
    check_formula(FORMULA.read_text(), args.tag, digest)
    with tempfile.TemporaryDirectory(prefix="rjaq-release-") as tmp:
        work = Path(tmp)
        old = args.previous_binary
        if old is None:
            old = work / "previous"
            subprocess.run(["curl", "-fL", "--retry", "3", "-o", old, prior["url"]], check=True)
        require(sha(old) == prior["sha256"], "previous release checksum mismatch")
        builds = [stage / "build-1", stage / "build-2"]
        for binary in builds:
            clean_build(work, revision, rattle, binary)
        require(builds[0].read_bytes() == builds[1].read_bytes(), "clean builds differ, inspect build-1 and build-2")
        require(sha(builds[0]) == digest, "clean builds differ from verified binary")
        shutil.copy(builds[0], stage / ASSET)
        (stage / "SHA256SUMS").write_text(f"{digest}  {ASSET}\n")
        check_assets(stage, args.tag)
        installed = work / "direct/bin/rjaq"
        subprocess.run(["install", "-Dm755", stage / ASSET, installed], check=True)
        executable(installed, args.tag, digest)
        subprocess.run(["python3", "tests/agent_cli.py", installed], check=True)
        candidate = (args.tag, stage / ASSET)
        brew_check(work, args.brew_template, revision, candidate)
        brew_check(work, args.brew_template, revision, candidate, (previous, old))
        require(output("git", "rev-parse", "HEAD") == revision, "HEAD changed during dry run")
        require(not output("git", "status", "--porcelain"), "worktree changed during dry run")
        require(sha(rattle / "rattle/build/rattle") == compiler_digest, "compiler changed during dry run")
        require(sha(archive) == report_digest, "verification archive changed during dry run")
        record = dict(tag=args.tag, source=revision, tree=output("git", "rev-parse", "HEAD^{tree}"),
                      rattle=toolchain, compiler_sha256=compiler_digest, sha256=digest,
                      verification_sha256=report_digest, upgraded_from=previous)
        receipt.write_text(json.dumps(record, indent=2) + "\n")
    print(f"Dry run passed for {args.tag}. Artifacts and build record are in {stage}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["formula", "verify", "dry-run", "check"])
    parser.add_argument("tag")
    parser.add_argument("--verification", type=Path, default=Path(os.getenv("CI_REPORTS") or "out/ci"))
    parser.add_argument("--brew-template", type=Path, help="Linux Homebrew prefix with its dependencies")
    parser.add_argument("--previous-binary", type=Path, help="use a local copy of the previous release")
    args = parser.parse_args()
    os.chdir(ROOT)
    version(args.tag)
    if args.action == "formula":
        update_formula(args.tag)
        return
    require(not output("git", "status", "--porcelain"), "commit changes before verifying a release")
    revision = output("git", "rev-parse", "HEAD")
    stage = ROOT / "out" / args.tag
    if args.action == "verify":
        verify(args.verification, revision, args.tag)
    elif args.action == "dry-run":
        require(args.brew_template and (args.brew_template / "bin/brew").is_file(), "set --brew-template")
        dry_run(args, stage, revision)
    else:
        # A merge commit may have a different ID but must contain the exact tree tested.
        receipt = json.loads((stage / "release.json").read_text())
        require(receipt["tag"] == args.tag and receipt["sha256"] == check_assets(stage, args.tag),
                "staged assets differ from the dry run")
        require(receipt.get("verification_sha256") == sha(stage / ARCHIVE), "verification archive mismatch")
        require(output("git", "rev-parse", f"refs/tags/{args.tag}^{{commit}}") == revision and
                receipt["tree"] == output("git", "rev-parse", "HEAD^{tree}"), "tag or tree mismatch")
        print(f"{args.tag} at {revision} matches the tested tree and staged downloads")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Release check failed: {exc}")
