"""Build both working papers on Linux x86-64 with pinned tools and fonts."""
import argparse
from contextlib import contextmanager
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import urljoin

import paper
from release_ci import PAPERS as NAMES
from stable_evidence import load_comparison, require, sha

CACHE = Path("out/paper-tools")
NOTO = ("https://raw.githubusercontent.com/notofonts/noto-cjk/"
        "f8d157532fbfaeda587e826d4cd5b21a49186f7c/Serif/SubsetOTF/SC/")
# Source URLs, reviewed archive digests, and the only executable member to unpack.
TOOLS = (
    ("https://github.com/typst/typst/releases/download/v0.15.1/typst-x86_64-unknown-linux-musl.tar.xz",
     "a6d077d0a95eed5a2eba715b2dae06be954f624ccbf85758a03f389ded33118c",
     "typst-x86_64-unknown-linux-musl/typst"),
    ("https://github.com/jgm/pandoc/releases/download/3.15/pandoc-3.15-linux-amd64.tar.gz",
     "b1b952cf00581713d9141f571b1855bc40fc766061ea97e51bba6f48efa0ddac",
     "pandoc-3.15/bin/pandoc"),
    (NOTO + "NotoSerifSC-Regular.otf", "e8f396decc1f0963a016a989c3d8852e863d1350996f573860a80767c83a1cd3", None),
    (NOTO + "NotoSerifSC-Bold.otf", "24693d48bdb9152f0a06b02af625638a1097abd6de4010ebba027f6e82710527", None),
)


def fetch(cache, url, checksum, offline):
    target = cache / url.rsplit("/", 1)[1]
    if not target.exists():
        require(not offline, f"Missing {target}, populate the cache on a connected machine")
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            source = Path(tmp) / "download"
            subprocess.run(["curl", "-q", "-fsSL", "--proto", "=https", "--retry", "3", "--max-time", "300",
                            "--output", source, url], check=True)
            require(sha(source.read_bytes()) == checksum, f"Unexpected download digest for {url}")
            source.replace(target)
    require(sha(paper.regular(target)) == checksum, f"Unexpected cached digest for {target}")
    return target


@contextmanager
def tools(offline):
    if not offline:
        CACHE.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="rjaq-typeset-") as folder:
        root = Path(folder).resolve()
        fonts = root / "fonts"
        fonts.mkdir()
        for url, checksum, member in TOOLS:
            source = fetch(CACHE, url, checksum, offline)
            if member is None:
                shutil.copyfile(source, fonts / source.name)
                continue
            binary = root / Path(member).name
            with tarfile.open(source) as archive:
                entry = archive.getmember(member)
                require(entry.isfile(), f"Expected a regular archive member at {member}")
                with archive.extractfile(entry) as stream, binary.open("xb") as out:
                    shutil.copyfileobj(stream, out)
            binary.chmod(0o700)
        yield root


def convert(pandoc, text, base):
    """Keep the language switch on GitHub. Resolve relative PDF links at the same revision."""
    title, switch, body = text.split("\n\n", 2)
    body = re.sub(r"(?<=[\u3400-\u9fff，。])\n(?=[\u3400-\u9fff])", "", body)
    require(title.startswith("# ") and "English" in switch and "简体中文" in switch, "Missing paper title or switch")
    pages = body.split("\n<!-- page -->\n")
    require(all(re.search(r"^##+ ", part, re.M) for part in pages), "Review the paper page breaks")
    output = []
    for page in [title + "\n\n" + pages[0], *pages[1:]]:
        typ = subprocess.check_output([pandoc, "--sandbox", "--from=gfm", "--to=typst", "--wrap=none"],
                                      input=page.encode(), timeout=30).decode()
        output.append(re.sub(r'#link\("([^"]+)"\)', lambda m: f'#link("{urljoin(base, m[1])}")', typ))
    body = "\n#pagebreak()\n".join(output)
    # A page with an accidental overflow must be laid out again before publication.
    body += f'\n#context assert.eq(counter(page).final().first(), {len(pages)}, message: "Review paper pagination")\n'
    return title[2:], body


def render(kit, name, zh, tag, tree):
    locale = "zh" if zh else "en"
    suffix = ".zh-CN" if zh else ""
    source = "https://github.com/Constantine3/rjaq/blob/" + (tag or "main") + "/paper/"
    edition = (f"rjaq {tag} · {tree[:12]}" if tag else ("工作稿预览" if zh else "Manuscript preview"))
    title, body = convert(kit / "pandoc", paper.regular(name).decode(), source)
    with tempfile.TemporaryDirectory(dir=kit) as directory:
        work = Path(directory)
        (work / "figures").mkdir()
        chart = f"figures/workers{suffix}.svg"
        (work / chart).write_bytes(paper.regular("paper/" + chart))
        (work / "paper.typ").write_bytes(paper.regular("scripts/paper.typ") + b"\n" + body.encode())
        env = dict(HOME=str(work), LC_ALL="C.UTF-8", TZ="UTC")
        result = subprocess.run([kit / "typst", "compile", "--jobs", "2", "--root", work,
                                 "--ignore-system-fonts", "--font-path", kit / "fonts",
                                 "--creation-timestamp", "0", "--input", f"title={title}",
                                 "--input", f"lang={locale}", "--input", f"edition={edition}",
                                 "--input", "source=" + source + Path(name).name, "paper.typ", "paper.pdf"],
                                cwd=work, env=env, capture_output=True, timeout=90)
        require(result.returncode == 0 and not result.stderr, result.stderr.decode(errors="replace"))
        pdf = (work / "paper.pdf").read_bytes()
        require(pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF"), f"Invalid PDF for {name}")
        return pdf


def build(stage, tag=None, tree=None, *, check=False, offline=False):
    """Stage reproducible PDFs or independently rebuild and compare a staged pair."""
    require((tag is tree is None) or (tag and re.fullmatch(r"v\d+\.\d+\.\d+", tag)
            and tree and re.fullmatch("[0-9a-f]{40}", tree)), "Expected a release tag and tree")
    paper.update(load_comparison(Path.cwd()))
    results = {}
    with tools(offline) as kit:
        for zh, source, name in zip((False, True), paper.PAIRS, NAMES, strict=True):
            first = render(kit, source, zh, tag, tree)
            second = paper.regular(stage / name) if check else render(kit, source, zh, tag, tree)
            require(first == second, f"{name} differs from the rebuilt paper")
            results[name] = first
    require(len(set(results.values())) == len(NAMES), "Papers must be distinct")
    if not check:
        stage.mkdir(exist_ok=True, parents=True)
        for name, pdf in results.items():
            target = stage / name
            require(target.resolve() == target.absolute(), f"Linked paper output {name}")
            target.write_bytes(pdf)
    return {name: sha(pdf) for name, pdf in results.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="require the verified tools in out/paper-tools")
    args = parser.parse_args()
    try:
        for name, digest in build(Path("out/paper"), offline=args.offline).items():
            print(f"{digest}  out/paper/{name}")
    except (ValueError, OSError, subprocess.SubprocessError, tarfile.TarError) as error:
        sys.exit(f"Paper build failed: {error}")
