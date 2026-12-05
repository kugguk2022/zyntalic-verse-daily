"""No-network tests for the Hub boundary used by the daily workflow."""
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))
from archive_io import ArchiveError, open_archive  # noqa: E402

REPO = "example/archive"
PREFIX = "tracks/rules"


class HttpError(Exception):
    def __init__(self, status):
        super().__init__("private diagnostic should never reach logs")
        self.response = SimpleNamespace(status_code=status)


@pytest.fixture
def hub(tmp_path, monkeypatch):
    folder = tmp_path / "rules"
    shutil.copytree(ROOT / "space/site/sample" / PREFIX, folder)

    api = Mock()
    api.dataset_info.return_value.sha = "before"
    api.get_paths_info.return_value = [SimpleNamespace(tree_id="old-track")]
    api.hf_hub_download.side_effect = lambda repo, path, **kw: folder / Path(path).name
    api.list_repo_tree.return_value = [SimpleNamespace(path=f"{PREFIX}/days/{f.name}")
                                       for f in (folder / "days").glob("*.jsonl")]
    monkeypatch.setattr("huggingface_hub.HfApi", lambda **kw: api)
    return api, folder


def test_preflight_is_read_only_and_resumes_existing_track(hub):
    api, folder = hub
    archive = open_archive(REPO, "rules", "fixture")
    assert archive.state == json.loads((folder / "state.json").read_text())
    api.auth_check.assert_called_once_with(REPO, repo_type="dataset", write=True)
    assert all(c.kwargs["revision"] == "before" for c in api.hf_hub_download.call_args_list)
    assert {c[0] for c in api.method_calls} == {
        "auth_check", "dataset_info", "get_paths_info", "hf_hub_download", "list_repo_tree",
    }


def test_empty_track_only_after_verified_dataset(hub):
    api, _ = hub
    api.get_paths_info.return_value = []
    assert open_archive(REPO, "rules", "fixture").state is None
    api.hf_hub_download.assert_not_called()


def test_missing_token_stops_before_hub_access(hub):
    api, _ = hub
    with pytest.raises(ArchiveError, match="HF_TOKEN is missing"):
        open_archive(REPO, "rules", "")
    assert not api.method_calls


@pytest.mark.parametrize("code", [401, 403, 404, 503])
def test_denied_or_unavailable_archive_never_bootstraps(hub, code):
    api, _ = hub
    api.auth_check.side_effect = HttpError(code)
    with pytest.raises(ArchiveError, match=f"dataset content-write permission check failed .*{code}") as error:
        open_archive(REPO, "rules", "fixture")
    assert "private diagnostic" not in str(error.value)
    api.dataset_info.assert_not_called()
    api.create_commit.assert_not_called()


@pytest.mark.parametrize("problem", ["state missing", "bad JSON", "index mismatch", "orphan day", "missing day"])
def test_track_damage_blocks_restart(hub, problem):
    api, folder = hub
    if problem == "state missing":
        (folder / "state.json").unlink()
    elif problem == "bad JSON":
        (folder / "state.json").write_text("bad")
    elif problem == "index mismatch":
        (folder / "index.json").write_text('{"runs": [], "total_turns": 0}')
    elif problem == "orphan day":
        api.list_repo_tree.return_value.append(SimpleNamespace(path=f"{PREFIX}/days/other.jsonl"))
    else:
        api.list_repo_tree.return_value.pop()
    with pytest.raises(ArchiveError):
        open_archive(REPO, "rules", "fixture")
    api.create_commit.assert_not_called()


@pytest.mark.parametrize("conflict", [409, 412])
def test_checkpoints_update_only_this_run_and_preserve_archive_card(hub, conflict):
    api, folder = hub
    archive = open_archive(REPO, "rules", "fixture")
    day = "days/2026-12-05-run0004.jsonl"
    (folder / day).write_text("{}\n")
    # The first publish races a different track. The second parent has the same
    # track contents and is safe. The next checkpoint must use our new tree.
    heads = iter(["before", "after-other-track", "after-us"])
    api.dataset_info.side_effect = lambda *a, **k: SimpleNamespace(sha=next(heads))
    def paths(repo, names, revision, **kwargs):
        if names == ["README.md"]:
            return [SimpleNamespace(path="README.md")]
        tree = {"before": "old-track", "after-other-track": "old-track",
                "after-us": "new-track", "final": "final-track"}[revision]
        return [SimpleNamespace(tree_id=tree)]
    api.get_paths_info.side_effect = paths
    api.create_commit.side_effect = [HttpError(conflict), SimpleNamespace(oid="after-us"), SimpleNamespace(oid="final")]
    archive.publish(folder, day, "checkpoint", "unused")
    archive.publish(folder, day, "final", "unused")
    assert archive.tree == "final-track"
    assert [c.kwargs["parent_commit"] for c in api.create_commit.call_args_list] == [
        "before", "after-other-track", "after-us",
    ]
    for call in api.create_commit.call_args_list:
        assert {op.path_in_repo for op in call.kwargs["operations"]} == {
            PREFIX + "/state.json", PREFIX + "/index.json", PREFIX + "/" + day,
        }


def test_competing_same_track_cannot_overwrite_history(hub):
    api, folder = hub
    archive = open_archive(REPO, "rules", "fixture")
    api.get_paths_info.return_value = [SimpleNamespace(tree_id="somebody-elses-commit")]
    with pytest.raises(ArchiveError, match="this track changed"):
        archive.publish(folder, "days/2026-12-05-run0004.jsonl", "checkpoint", "unused")
    api.create_commit.assert_not_called()

def test_preexisting_day_cannot_be_replaced_even_if_state_was_mutated(hub):
    api, folder = hub
    archive = open_archive(REPO, "rules", "fixture")
    old_file = archive.state["runs"].pop()["file"]
    with pytest.raises(ArchiveError, match="already belongs to an archived run"):
        archive.publish(folder, old_file, "checkpoint", "unused")
    api.create_commit.assert_not_called()


def test_unrelated_conflict_is_not_retried_on_unchanged_head(hub):
    api, folder = hub
    archive = open_archive(REPO, "rules", "fixture")
    day = "days/2026-12-05-run0004.jsonl"
    (folder / day).write_text("{}\n")
    api.create_commit.side_effect = HttpError(409)
    with pytest.raises(ArchiveError, match="no change to dataset head"):
        archive.publish(folder, day, "checkpoint", "unused")
    assert api.create_commit.call_count == 1
