"""Linux release check for a single long JSON string. Use TMPDIR on a large disk."""

import argparse
from pathlib import Path
import resource
import subprocess
import tempfile


def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (320 << 20, 320 << 20))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--mib", type=int, default=1024)
    args = parser.parse_args()
    if args.mib < 1:
        parser.error("--mib must be positive")
    cases = [
        ("--stream", 'select(length == 2 and .[0] == ["usage","total_tokens"]) | .[1]', b"314\n"),
        ("--stream", 'select(length == 2 and .[0] == ["prompt"]) | (.[1] | length)',
         f"{args.mib << 20}\n".encode()),
        ("--stream", '.[0]', b'["prompt"]\n["usage","total_tokens"]\n["usage","total_tokens"]\n["usage"]\n'),
        ("--stream", 'select(.[0][-1] == "total_tokens" and length == 2) | .[1]', b"314\n"),
        ("--stream-errors", 'select(.[0] | type == "string") | .[1]', b""),
    ]
    with tempfile.TemporaryDirectory(prefix="rjaq-scale-") as tmp:
        source = Path(tmp) / "one.json"
        rss = Path(tmp) / "peak"
        with source.open("wb") as out:
            out.write(b'{"prompt":"')
            block = b"0123456789abcdef" * 65536
            for _ in range(args.mib):
                out.write(block)
            out.write(b'","usage":{"total_tokens":314}}\n')
        for flag, query, expected in cases:
            with source.open("rb") as data:
                cmd = ["/usr/bin/time", "-f", "%M", "-o", rss, args.program, "-c", flag, query]
                p = subprocess.run(cmd, stdin=data, capture_output=True, timeout=120, preexec_fn=limits)
            if p.returncode or p.stderr or p.stdout != expected:
                raise AssertionError((query, p.returncode, p.stdout[:100], p.stderr[:100]))
            peak = int(rss.read_text()) / 1024
            print(f"{args.mib} MiB string, {peak:.2f} MiB peak RSS, {flag} {query}")
            if peak >= 8:
                raise AssertionError("streaming projection reached 8 MiB RSS")


if __name__ == "__main__":
    main()
