"""Persistent fake Hub imported as huggingface_hub by the notebook test."""

import os
from pathlib import Path
from types import SimpleNamespace


def repo():
    return Path(os.environ["FAKE_HUB"])


class CommitOperationAdd:
    def __init__(self, *, path_in_repo, path_or_fileobj):
        self.path = path_in_repo
        self.source = path_or_fileobj


class HfApi:
    def __init__(self, token):
        assert token == os.environ["HF_PUSH_TOKEN"] == "private-test-secret"
        assert "HF_TOKEN" not in os.environ

    def whoami(self, token):
        assert token == "private-test-secret"
        return {"name": "masterofaudio2077"}

    def dataset_info(self, repo_id):
        assert repo_id == "masterofaudio2077/English-Conversation-Moderation"
        return SimpleNamespace(sha=str(len(list(repo().glob("data/batch-*.jsonl")))), private=False)

    def list_repo_files(self, repo_id, repo_type, revision):
        assert repo_type == "dataset"
        return [p.relative_to(repo()).as_posix() for p in repo().glob("data/*.jsonl")]

    def create_commit(self, *, operations, **kwargs):
        batch, *extra = operations
        try:
            return self.upload_file(path_or_fileobj=batch.source, path_in_repo=batch.path, **kwargs)
        finally:
            if (repo() / batch.path).exists():
                for operation in extra:
                    (repo() / operation.path).write_bytes(operation.source.read_bytes())

    def upload_file(self, path_or_fileobj, path_in_repo, parent_commit, **kwargs):
        path = repo() / path_in_repo
        assert path.parent == repo() / "data"
        assert not path.exists() and parent_commit == self.dataset_info(kwargs["repo_id"]).sha
        try:
            (repo() / "outage-simulated").touch(exist_ok=False)
        except FileExistsError:
            pass
        else:
            raise OSError("simulated Hub outage")
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(path_or_fileobj.read_bytes())
        temporary.replace(path)
        if path.name == "batch-00000.jsonl":
            # Commit succeeded, but the client never received the response.
            raise OSError("simulated lost acknowledgement")
        return SimpleNamespace(oid=self.dataset_info(kwargs["repo_id"]).sha)


def hf_hub_download(repo_id, filename, *, token, **kwargs):
    assert token == "private-test-secret"
    return str(repo() / filename)


def snapshot_download(repo_id, *, revision, allow_patterns, cache_dir, token):
    assert token is False and len(revision) == 40
    path = cache_dir / revision
    path.mkdir(parents=True)
    for name in allow_patterns:
        (path / name).touch()
    return str(path)
