"""Exercise the PR job in an isolated tree with deliberately broken inputs."""

from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix="rjaq-checks-") as tmp:
        work = Path(tmp)
        for directory in ("src", "scripts", "docs"):
            shutil.copytree(ROOT / directory, work / directory, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("README.md", "README.zh-CN.md"):
            shutil.copy(ROOT / name, work)

        def check(code, diagnostic):
            run = subprocess.run(["./scripts/ci.sh", "check"], cwd=work, text=True, capture_output=True)
            log = run.stdout + run.stderr
            if run.returncode != code or diagnostic not in log:
                raise AssertionError(f"expected {code} and {diagnostic!r}, got {run.returncode}\n{log}")

        check(0, "Benchmark charts are up to date")
        main = work / "src/main.rt"
        source = main.read_text()
        main.write_text(source.replace("#![dialect(Rattle)]", "// missing dialect"))
        check(1, "src/main.rt must declare")
        main.write_text(source)
        roadmap = work / "docs/roadmap.zh-CN.md"
        roadmap.write_text(roadmap.read_text() + "\n999999\n")
        check(1, "Mismatch in docs/roadmap")
    print("The check job passed and rejected both broken fixtures")


if __name__ == "__main__":
    main()
