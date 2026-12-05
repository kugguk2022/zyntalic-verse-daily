"""Read-only archive preflight and atomic, track-scoped checkpoints."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from huggingface_hub import HfApi


class ArchiveError(RuntimeError):
    """Safe diagnostic that may be printed in workflow logs."""


def _status(exc):
    return getattr(getattr(exc, "response", None), "status_code", None)


def _error(action, exc):
    code = _status(exc)
    return ArchiveError(f"archive: {action} failed" + (f" (HTTP {code})" if code else ""))


def _head(api, repo):
    revision = api.dataset_info(repo, expand=["sha"]).sha
    if not revision:
        raise ArchiveError("archive: could not identify the dataset revision")
    return revision


def _tree_id(api, repo, prefix, revision):
    paths = api.get_paths_info(repo, [prefix], revision=revision, repo_type="dataset")
    if not paths:
        return None  # The snapshot exists and has no path for this track.
    if not getattr(paths[0], "tree_id", None):
        raise ArchiveError("archive: expected the track to be a directory")
    return paths[0].tree_id


def _read_track(api, repo, prefix, revision):
    def read(name):
        file = api.hf_hub_download(repo, f"{prefix}/{name}", repo_type="dataset", revision=revision)
        return json.loads(Path(file).read_text(encoding="utf-8"))

    state, index = read("state.json"), read("index.json")
    runs = state["runs"]
    if (not isinstance(runs, list) or not isinstance(state["total_turns"], int)
            or runs != index["runs"] or state["total_turns"] != index["total_turns"]):
        raise ArchiveError("archive: state and index disagree; inspect track history before resuming")

    # An unindexed day could otherwise be overwritten by the next run.
    paths = api.list_repo_tree(repo, path_in_repo=prefix, recursive=True, revision=revision, repo_type="dataset")
    days = {p.path for p in paths if p.path.startswith(prefix + "/days/") and p.path.endswith(".jsonl")}
    recorded_days = {f"{prefix}/{r['file']}" for r in runs}
    if len(recorded_days) != len(runs) or recorded_days != days:
        raise ArchiveError("archive: day files and run history disagree; inspect the track before resuming")
    return state


@dataclass
class TrackArchive:
    api: HfApi
    repo: str
    prefix: str
    tree: str | None
    state: dict | None
    archived_days: frozenset[str]

    def check_new_day(self, day_file: str):
        if day_file in self.archived_days:
            raise ArchiveError("archive: this day file already belongs to an archived run")

    def publish(self, folder: Path, day_file: str, message: str, readme: str):
        from huggingface_hub import CommitOperationAdd

        self.check_new_day(day_file)
        conflicting_parent = None
        # Four tracks share main. Accept intervening commits to other tracks, but
        # never replace a track that changed since we read it or last checkpointed.
        try:
            for _ in range(4):
                head = _head(self.api, self.repo)
                if head == conflicting_parent:
                    raise ArchiveError("archive: checkpoint conflict with no change to dataset head")
                if _tree_id(self.api, self.repo, self.prefix, head) != self.tree:
                    raise ArchiveError("archive: this track changed during the run; refusing to replace it")
                files = [CommitOperationAdd(path_in_repo=f"{self.prefix}/{name}", path_or_fileobj=folder / name)
                         for name in ("state.json", "index.json", day_file)]
                if not self.api.get_paths_info(self.repo, ["README.md"], revision=head, repo_type="dataset"):
                    files.append(CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=readme.encode()))
                try:
                    commit = self.api.create_commit(repo_id=self.repo, repo_type="dataset", operations=files,
                                                    commit_message=message, parent_commit=head)
                except Exception as exc:
                    if _status(exc) not in (409, 412):
                        raise
                    conflicting_parent = head
                    continue
                self.tree = _tree_id(self.api, self.repo, self.prefix, commit.oid)
                if not self.tree:
                    raise ArchiveError("archive: checkpoint tree could not be verified")
                return
        except ArchiveError:
            raise
        except Exception as exc:
            raise _error("checkpoint", exc) from None
        raise ArchiveError("archive: dataset advanced during all checkpoint attempts")


def open_archive(repo: str, track: str, token: str) -> TrackArchive:
    """Check content-write permission without writing; read and verify one pinned track."""
    if not token.strip():
        raise ArchiveError("archive: HF_TOKEN is missing")
    from huggingface_hub import HfApi

    api = HfApi(token=token)
    try:
        # The Hub checks the effective token against this dataset using HTTP GET.
        api.auth_check(repo, repo_type="dataset", write=True)
    except Exception as exc:
        raise _error("dataset content-write permission check", exc) from None
    prefix = f"tracks/{track}"
    try:
        revision = _head(api, repo)
        tree = _tree_id(api, repo, prefix, revision)
        state = _read_track(api, repo, prefix, revision) if tree is not None else None
        archived_days = frozenset(run["file"] for run in state["runs"]) if state is not None else frozenset()
        return TrackArchive(api, repo, prefix, tree, state, archived_days)
    except ArchiveError:
        raise
    except Exception as exc:
        raise _error("reading track history", exc) from None
