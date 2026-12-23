#!/usr/bin/env python3
"""Guard the interpreter's native Rattle dialect, including its test modules."""

from pathlib import Path
import re
import sys


def main():
    root = Path(__file__).resolve().parents[1] / "src"
    files = sorted(root.rglob("*.rt"))
    rejected = list(root.rglob("*.rs"))
    main = root / "main.rt"
    if not main.is_file() or not re.search(
            r"(?m)^[ \t]*#!\s*\[\s*dialect\s*\(\s*Rattle\s*\)\s*\]", main.read_text(encoding="utf-8")):
        print("src/main.rt must declare #![dialect(Rattle)]", file=sys.stderr)
        return 1
    lines = total = ensures = 0
    for path in files:
        source = path.read_text(encoding="utf-8")
        # Plain .rt children inherit the root setting. A local override can
        # switch even an inline module and all its children to Rust.
        if re.search(r"#!\s*\[\s*dialect\s*\(\s*Rust\b", source):
            rejected.append(path)
        lines += len(source.splitlines())
        total += len(re.findall(r"(?m)^\s*#\[total\]", source))
        ensures += len(re.findall(r"(?m)^\s*ensures\b", source))
    if rejected:
        print("Expected only native Rattle source under src/", file=sys.stderr)
        for path in rejected:
            print(path.relative_to(root.parent), file=sys.stderr)
        return 1
    print(f"Native Rattle in src/ including tests: {len(files)} modules, "
          f"{lines} physical lines, {total} #[total] annotations, {ensures} ensures clauses")
    return 0


if __name__ == "__main__":
    sys.exit(main())
