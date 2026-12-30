"""Read-only, pinned snapshots of the Verse archive and their integrity manifests.

Nothing here writes to the Hub. A snapshot is always one full commit SHA, every
downloaded file is checked against the digest the Hub lists for that commit, and
the manifest lets a later review prove that already-reviewed day files did not change.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

FULL_SHA = re.compile(r"[a-f0-9]{40}")
EVIDENCE = re.compile(r"tracks/[a-z0-9_-]+/(state\.json|index\.json|days/[^/]+\.jsonl)")
DAY_FILE = re.compile(r"tracks/[a-z0-9_-]+/days/[^/]+\.jsonl")


def require_revision(revision: str) -> str:
    if not isinstance(revision, str) or not FULL_SHA.fullmatch(revision):
        raise ValueError("revision must be a full 40-character commit SHA, never a branch or short id")
    return revision


def git_blob_sha1(data: bytes) -> str:
    """The id git (and the Hub tree API) gives a regular file with this content."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def resolve_head(api, repo: str) -> str:
    """Current dataset head as a full SHA. Record it; do not re-resolve within one review."""
    return require_revision(api.dataset_info(repo, expand=["sha"]).sha)


def fetch(api, repo: str, revision: str, dest: Path) -> dict:
    """Download tracks/ at one pinned revision into dest and return its manifest."""
    require_revision(revision)
    dest = Path(dest)
    if (dest / "tracks").exists():
        # Leftovers from another revision would be audited as if they were pinned. Nothing is removed here.
        raise ValueError("fetch needs an empty folder: this one already holds tracks/")
    files = {}
    listed = api.list_repo_tree(repo, path_in_repo="tracks", recursive=True, revision=revision, repo_type="dataset")
    for item in sorted((i for i in listed if EVIDENCE.fullmatch(i.path)), key=lambda i: i.path):
        local = Path(api.hf_hub_download(repo, item.path, repo_type="dataset", revision=revision, local_dir=dest))
        data = local.read_bytes()
        lfs = getattr(item, "lfs", None)
        matches = (hashlib.sha256(data).hexdigest() == lfs.sha256) if lfs else (git_blob_sha1(data) == item.blob_id)
        if len(data) != item.size or not matches:
            raise ValueError(f"download differs from the pinned revision: {item.path}")
        files[item.path] = {"size": len(data), "oid": git_blob_sha1(data)}
    if not files:
        raise ValueError("the pinned revision holds no track evidence")
    return {"repo": repo, "revision": revision, "files": files}


def local_manifest(root: Path) -> dict:
    """Digests of the evidence files already on disk under root."""
    root = Path(root)
    files = {}
    for path in sorted(root.glob("tracks/*/**/*")):
        rel = path.relative_to(root).as_posix()
        if path.is_file() and EVIDENCE.fullmatch(rel):
            data = path.read_bytes()
            files[rel] = {"size": len(data), "oid": git_blob_sha1(data)}
    return {"files": files}


def compare(prior: dict, current: dict) -> dict:
    """Day files are immutable once reviewed: report any that changed or disappeared.

    state.json and index.json advance with every run, so they are not compared.
    """
    altered, missing, unchanged = [], [], 0
    days = sorted(p for p in prior["files"] if DAY_FILE.fullmatch(p))
    for path in days:
        now = current["files"].get(path)
        if now is None:
            missing.append(path)
        elif now["oid"] != prior["files"][path]["oid"]:
            altered.append(path)
        else:
            unchanged += 1
    return {"prior_revision": prior.get("revision"), "checked": len(days), "unchanged": unchanged,
            "altered": altered, "missing": missing}
