"""No-network tests for pinned archive snapshots and their integrity manifests."""
import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))
import archive_snapshot as snap  # noqa: E402

REV = "a" * 40
FILES = {
    "tracks/free/state.json": b'{"version": 1}',
    "tracks/free/index.json": b'{"runs": []}',
    "tracks/free/days/2027-01-01-run0001.jsonl": '{"i": 1, "raw": "ż\u00f3łw"}\n'.encode(),
    "README.md": b"not evidence",
}


def blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class FakeHub:
    """Serves FILES at REV. `served` lets a test hand back different bytes than the tree lists."""

    def __init__(self, served=None, lfs=()):
        self.served = {**FILES, **(served or {})}
        self.lfs = set(lfs)
        self.revisions = []

    def dataset_info(self, repo, expand=None):
        return SimpleNamespace(sha=REV)

    def list_repo_tree(self, repo, path_in_repo=None, recursive=False, revision=None, repo_type=None):
        self.revisions.append(revision)
        for path, data in FILES.items():
            if not path.startswith(path_in_repo + "/"):
                continue
            lfs = SimpleNamespace(sha256=hashlib.sha256(data).hexdigest()) if path in self.lfs else None
            yield SimpleNamespace(path=path, size=len(data), lfs=lfs,
                                  blob_id="f" * 40 if lfs else blob(data))
        yield SimpleNamespace(path="tracks/free/days", tree_id="0" * 40)   # a folder, no blob

    def hf_hub_download(self, repo, filename, repo_type=None, revision=None, local_dir=None):
        self.revisions.append(revision)
        out = Path(local_dir) / filename
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(self.served[filename])
        return str(out)


def test_git_blob_digest_matches_git():
    # `printf 'hello\n' | git hash-object --stdin`
    assert snap.git_blob_sha1(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"


@pytest.mark.parametrize("revision", ["main", "5838523", "A" * 40, ""])
def test_fetch_refuses_anything_but_a_full_commit_sha(tmp_path, revision):
    hub = FakeHub()
    with pytest.raises(ValueError, match="revision"):
        snap.fetch(hub, "example/archive", revision, tmp_path)
    assert hub.revisions == []          # nothing was requested


def test_fetch_downloads_tracks_at_the_pinned_revision_and_records_digests(tmp_path):
    hub = FakeHub()
    manifest = snap.fetch(hub, "example/archive", REV, tmp_path)
    assert set(hub.revisions) == {REV}
    assert manifest["revision"] == REV and manifest["repo"] == "example/archive"
    day = "tracks/free/days/2027-01-01-run0001.jsonl"
    assert manifest["files"][day] == {"size": len(FILES[day]), "oid": blob(FILES[day])}
    assert set(manifest["files"]) == {p for p in FILES if p.startswith("tracks/")}
    assert (tmp_path / day).read_bytes() == FILES[day]


def test_fetch_rejects_a_download_that_differs_from_the_hub_tree(tmp_path):
    hub = FakeHub(served={"tracks/free/state.json": b'{"version": 2}'})
    with pytest.raises(ValueError, match="tracks/free/state.json"):
        snap.fetch(hub, "example/archive", REV, tmp_path)


def test_fetch_checks_lfs_files_by_sha256(tmp_path):
    day = "tracks/free/days/2027-01-01-run0001.jsonl"
    ok = snap.fetch(FakeHub(lfs=[day]), "example/archive", REV, tmp_path / "ok")
    assert ok["files"][day]["oid"] == blob(FILES[day])     # manifest always holds the content digest
    with pytest.raises(ValueError, match=day):
        snap.fetch(FakeHub(lfs=[day], served={day: b"tampered"}), "example/archive", REV, tmp_path / "bad")


def test_resolve_head_returns_the_full_sha():
    assert snap.resolve_head(FakeHub(), "example/archive") == REV


def test_local_manifest_reads_the_same_digests_from_disk(tmp_path):
    fetched = snap.fetch(FakeHub(), "example/archive", REV, tmp_path)
    assert snap.local_manifest(tmp_path)["files"] == fetched["files"]


def entry(data):
    return {"size": len(data), "oid": blob(data)}


def test_compare_reports_altered_and_missing_day_files():
    prior = {"revision": "1" * 40, "files": {
        "tracks/free/days/a.jsonl": entry(b"one"),
        "tracks/free/days/b.jsonl": entry(b"two"),
        "tracks/free/days/c.jsonl": entry(b"three"),
        "tracks/free/state.json": entry(b"old state"),
    }}
    current = {"revision": "2" * 40, "files": {
        "tracks/free/days/a.jsonl": entry(b"one"),
        "tracks/free/days/b.jsonl": entry(b"TWO"),
        "tracks/free/days/d.jsonl": entry(b"new day"),
        "tracks/free/state.json": entry(b"new state"),      # state is expected to move
    }}
    assert snap.compare(prior, current) == {
        "prior_revision": "1" * 40, "checked": 3, "unchanged": 1,
        "altered": ["tracks/free/days/b.jsonl"], "missing": ["tracks/free/days/c.jsonl"]}


def test_compare_of_identical_manifests_is_clean():
    m = {"revision": "1" * 40, "files": {"tracks/rules/days/a.jsonl": entry(b"x")}}
    assert snap.compare(m, m) == {"prior_revision": "1" * 40, "checked": 1, "unchanged": 1,
                                  "altered": [], "missing": []}


def test_fetch_refuses_a_folder_that_already_holds_tracks(tmp_path):
    # Files left over from another revision would be read as if they belonged to this one.
    stale = tmp_path / "tracks/free/state.json"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b'{"version": 1, "from": "an older revision"}')
    hub = FakeHub()
    with pytest.raises(ValueError, match="empty"):
        snap.fetch(hub, "example/archive", REV, tmp_path)
    assert hub.revisions == [] and stale.exists()      # nothing downloaded, nothing removed
