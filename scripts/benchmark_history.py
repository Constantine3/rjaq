"""Read the reviewed benchmark inventory without generating or changing any evidence."""
import hashlib
from pathlib import Path
import re
import sys
from types import MappingProxyType
from typing import NamedTuple


INVENTORY = Path("scripts/benchmark-history.tsv")
DIRECTORY = Path("docs/benchmarks")
# These exact three paths have their own release, peer and trial checks in stable_evidence.
LIVE = {f"docs/benchmarks/{name}" for name in ("stable-tools.json", "stable.json", "stable.jsonl")}


class Entry(NamedTuple):
    size: int
    sha256: str


def load_inventory(root=Path(".")):
    """Return an immutable mapping from repository-relative POSIX paths to reviewed identities."""
    path = Path(root) / INVENTORY
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError(f"{INVENTORY}: expected a regular file")
    lines = path.read_bytes().decode("utf-8").split("\n")
    if lines[0] != "path\tbytes\tsha256" or len(lines) < 3 or lines[-1]:
        raise ValueError(f"{INVENTORY}: expected a header and LF-terminated records")
    files = {}
    seen = {}
    for number, line in enumerate(lines[1:-1], 2):
        where = f"{INVENTORY} line {number}"
        fields = line.split("\t")
        if len(fields) != 3:
            raise ValueError(f"{where}: expected path, bytes and sha256")
        name, size, digest = fields
        relative = Path(name)
        if (not relative.is_relative_to(DIRECTORY) or relative.as_posix() != name
                or ".." in relative.parts or "\\" in name or not name.isprintable()
                or relative.suffix.lower() not in (".json", ".jsonl") or name in LIVE):
            raise ValueError(f"{where}: invalid historical path {name!r}")
        if name in files:
            raise ValueError(f"{where}: duplicate path {name}")
        if not re.fullmatch("0|[1-9][0-9]{0,18}", size) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError(f"{where}: invalid size or SHA-256 for {name}")
        if digest in seen:
            raise ValueError(f"{where}: duplicate identity for {name} and {seen[digest]}")
        files[name] = Entry(int(size), digest)
        seen[digest] = name
    return MappingProxyType(files)


def data_paths(directory):
    # Recurse explicitly. Never follow a linked subdirectory or skip an unreadable one.
    for item in sorted(directory.iterdir()):
        if item.is_symlink():
            raise ValueError(f"{item}: unexpected symlink in benchmark data")
        if item.is_dir():
            yield from data_paths(item)
        elif item.suffix.lower() in (".json", ".jsonl"):
            if not item.is_file():
                raise ValueError(f"{item}: expected a regular file")
            yield item


def check_inventory(root=Path(".")):
    """Verify every archived file before returning the same inventory to the link checker."""
    root = Path(root)
    files = load_inventory(root)
    directory = root / DIRECTORY
    if directory.parent.is_symlink() or directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"{DIRECTORY}: expected the original directory")
    actual = {path.relative_to(root).as_posix() for path in data_paths(directory)} - LIVE
    missing, added = files.keys() - actual, actual - files.keys()
    if missing or added:
        details = [f"missing {name}" for name in sorted(missing)]
        details.extend(f"unreviewed {name}" for name in sorted(added))
        raise ValueError(f"{INVENTORY}: " + ", ".join(details))
    for name, expected in files.items():
        path = root / name
        if path.stat().st_size != expected.size:
            raise ValueError(f"{name}: expected {expected.size} bytes")
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected.sha256:
            raise ValueError(f"{name}: SHA-256 differs from {INVENTORY}")
    return files


if __name__ == "__main__":
    from stable_evidence import load_comparison

    try:
        inventory = check_inventory()
        load_comparison(Path.cwd())
    except (OSError, ValueError) as error:
        sys.exit(str(error))
    print(f"Verified {len(inventory)} historical benchmark files, {sum(e.size for e in inventory.values())} bytes")
