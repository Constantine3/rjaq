"""No GitHub, PyPI or executable peers are needed for the refresh checks."""

import io
import json
import sys
import tarfile
import tempfile
import unittest
import zipfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import refresh_peers as refresh
from stable_evidence import peer_digest, sha


def release(tag, name, content, member=None):
    project = f"example/{name}"
    repo = "https://github.com/" + project
    filename = f"{name}-{tag}-linux" + (".tar.gz" if member else "")
    url = f"{repo}/releases/download/{tag}/{filename}"
    asset = dict(name=filename, url=url, published_sha256=sha(content), bytes=len(content),
                 member=member, sha256=sha(content))
    item = dict(source=repo, project=project, tag=tag, build=sha(tag.encode())[:40],
                version=tag, released_utc="2026-01-15T10:00:00Z", files={}, sha256=sha(content),
                archive_sha256=sha(content), url=url, assets=[asset], queries={"case": name},
                release=f"{repo}/releases/tag/{tag}", version_output="old probe")
    row = dict(name=filename, downloadUrl=url, size=len(content), digest="sha256:" + sha(content))
    current = dict(tagName=tag, tagCommit=dict(oid=item["build"]), url=item["release"],
                   isDraft=False, isPrerelease=False, publishedAt=item["released_utc"],
                   releaseAssets=dict(nodes=[row]))
    return item, dict(stable=current, url=repo, defaultBranchRef=dict(target=dict(oid="a" * 40)),
                      readme=dict(oid="b" * 40))


class Refresh(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        self.paths = {"rjaq": {"program": str(self.cache / "not-run")}}
        self.tools, self.projects = {}, {}
        for name in ("jaq", "duckdb", "polars", "tq"):
            tag = "py-1.0.0" if name == "polars" else "v1.0.0"
            self.tools[name], self.projects[name] = release(tag, name, b"previous")
            binary = self.cache / name
            binary.write_bytes(b"previous")
            self.paths[name] = {"program": str(binary)}
        for key, base in refresh.VARIANTS.items():
            self.tools[key] = dict(self.tools[base], queries={"different": key})
        python = self.tools["polars"]
        self.enterContext(patch.object(refresh, "wheels", return_value=(python["tag"], python["assets"])))
        self.enterContext(patch.object(refresh, "repositories", return_value=self.projects))
        self.inspect = self.enterContext(patch.object(refresh.subprocess, "check_output",
                                         return_value=b"Build ID: abc123\n"))
        self.curl = self.enterContext(patch.object(refresh.subprocess, "run", side_effect=AssertionError))

    def prepare(self):
        return refresh.prepare(self.tools, self.paths, self.cache)

    def upgrade(self):
        self.program = b"\x7fELF\x02\x01" + b"\x00" * 12 + b"\x3e\x00"
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz") as bundle:
            member = tarfile.TarInfo("duckdb")
            member.size = len(self.program)
            bundle.addfile(member, io.BytesIO(self.program))
        content = stream.getvalue()
        self.tools["duckdb"]["assets"][0].update(member="duckdb", name="duckdb-v1.0.0-linux.tar.gz")
        _, self.projects["duckdb"] = release("v1.1.0", "duckdb", content, "duckdb")
        (self.cache / sha(content)).write_bytes(content)

    def test_unchanged_pins(self):
        tools, paths, survey = self.prepare()
        self.assertEqual((tools, paths), (self.tools, self.paths))
        self.assertEqual({row["decision"] for row in survey["tools"].values()}, {"retain"})
        self.assertEqual(survey["peer_digest"], peer_digest(tools))
        self.assertNotIn(str(self.cache), json.dumps(survey))
        self.inspect.assert_not_called()
        self.curl.assert_not_called()

    def test_single_upgrade_keeps_variant_commands_and_verified_program(self):
        self.upgrade()
        originals = deepcopy((self.tools, self.paths))
        tools, paths, survey = self.prepare()
        self.assertEqual((self.tools, self.paths), originals)
        self.assertEqual(survey["tools"]["duckdb"]["decision"], "upgrade")
        for key in ("duckdb", "duckdb-eight", "duckdb-single"):
            self.assertEqual(tools[key]["queries"], self.tools[key]["queries"])
            self.assertEqual(tools[key]["sha256"], sha(self.program))
            self.assertEqual(tools[key]["build_id"], "abc123")
            self.assertNotIn("version_output", tools[key])
        self.assertEqual(self.inspect.call_args.args[0][0], "readelf")
        self.assertEqual(set(paths), set(self.paths))
        target = Path(paths["duckdb"]["program"])
        self.assertEqual(target.read_bytes(), self.program)
        target.write_bytes(b"cache changed")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.prepare()

    def test_replaced_release_and_unknown_artifact(self):
        record = self.projects["jaq"]["stable"]
        for change in (dict(tagCommit={"oid": "a" * 40}), dict(isDraft=True), dict(isPrerelease=True),
                       dict(tagName="v0.9.0"), dict(tagName="v1.0.1-beta1"),
                       dict(releaseAssets={"nodes": []}), dict(url="https://example.org/")):
            with self.subTest(change=change), patch.dict(record, change), self.assertRaises(ValueError):
                self.prepare()
        item, = record["releaseAssets"]["nodes"]
        for change in (dict(downloadUrl="https://example.org/"), dict(name="another"),
                       dict(digest="sha256:" + "0" * 64), dict(digest=None), dict(size=9)):
            with self.subTest(change=change), patch.dict(item, change), self.assertRaises(ValueError):
                self.prepare()

    def test_identical_private_program_and_loader_required(self):
        self.tools["jaq"]["files"] = {"loader": "a" * 64}
        with self.assertRaisesRegex(ValueError, "inventory"):
            self.prepare()
        self.tools["jaq"]["files"] = {}
        self.tools["duckdb-single"]["build"] = "c" * 40
        with self.assertRaisesRegex(ValueError, "alias"):
            self.prepare()

    def test_archive_and_legacy_checks(self):
        old, repo = release("v1.0.0", "jj", b"original")
        old["assets"][0]["published_sha256"] = None
        repo["stable"]["releaseAssets"]["nodes"][0]["digest"] = None
        self.assertEqual(refresh.github_asset("jj", old, repo["stable"])["sha256"], sha(b"original"))
        (self.cache / sha(b"original")).write_bytes(b"replaced")
        with self.assertRaisesRegex(ValueError, "Cached artifact"):
            refresh.download(self.cache, old["assets"][0])
        link = self.cache / "archive"
        with tarfile.open(link, "w:gz") as archive:
            item = tarfile.TarInfo("jj")
            item.type = tarfile.SYMTYPE
            item.linkname = "../other"
            archive.addfile(item)
        with self.assertRaisesRegex(ValueError, "tar member"):
            refresh.unpack(link, {"name": "x.tar.gz"}, self.cache / "out", "jj")
        self.assertFalse((self.cache / "out").exists())


class Platforms(unittest.TestCase):
    def test_peer_survey_uses_python_release_and_rejects_partial_results(self):
        tools = {key: release("v1.0.0", key, b"")[0] for key in ("polars", "duckdb")}
        response = dict(data={name: {} for name in tools})
        with patch.object(refresh.subprocess, "check_output", return_value=json.dumps(response).encode()) as gh:
            refresh.repositories(tools, "py-1.0.0")
        query = gh.call_args.args[0][-1]
        self.assertIn('stable:release(tagName:"py-1.0.0")', query)
        self.assertIn("stable:latestRelease", query)
        response["errors"] = ["partial"]
        with (patch.object(refresh.subprocess, "check_output", return_value=json.dumps(response).encode()),
              self.assertRaisesRegex(ValueError, "Incomplete")):
            refresh.repositories(tools, "py-1.0.0")

    def test_wheel_pair_tracks_python_channel(self):
        tools = json.loads((ROOT / "docs/benchmarks/stable-tools.json").read_bytes())
        tool = tools["polars"]
        replies = []
        for asset in tool["assets"]:
            wheel = dict(filename=asset["name"], url=asset["url"], yanked=False,
                         digests=dict(sha256=asset["sha256"]), size=asset["bytes"], upload_time_iso_8601="")
            replies.append(dict(info=dict(version=tool["tag"].removeprefix("py-"), yanked=False), urls=[wheel]))
        with patch.object(refresh.subprocess, "check_output", side_effect=[json.dumps(r).encode() for r in replies]):
            tag, pair = refresh.wheels(tool)
        self.assertEqual(tag, tool["tag"])
        self.assertEqual([a["sha256"] for a in pair], [a["sha256"] for a in tool["assets"]])
        replies[0]["urls"][0]["yanked"] = True
        with (patch.object(refresh.subprocess, "check_output", return_value=json.dumps(replies[0]).encode()),
              self.assertRaisesRegex(ValueError, "review wheel")):
            refresh.wheels(tool)

    def test_only_selected_member_is_written(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            archive = folder / "pkg.zip"
            with zipfile.ZipFile(archive, "w") as package:
                package.writestr("unused", b"ignored")
                package.writestr("dir/program", b"only this")
            refresh.unpack(archive, {"name": "pkg.zip"}, folder / "out", "dir/program")
            self.assertEqual((folder / "out").read_bytes(), b"only this")
            self.assertFalse((folder / "unused").exists())


if __name__ == "__main__":
    unittest.main()
