"""Publish sealed shards with remote byte-level resume checks."""

import argparse
import json
import os
from functools import partial
from pathlib import Path

from locked_test_guard import guard_export
from shards import SHARD_ROWS

CARD = Path(__file__).with_name("DATASET_CARD.md")


OWNER = "masterofaudio2077"
REPO_ID = f"{OWNER}/English-Conversation-Moderation"


def authenticated_hub(api=None, download=None):
    token = os.environ.get("HF_PUSH_TOKEN")
    if not token or not token.strip():
        raise ValueError("HF_PUSH_TOKEN is required to publish data")

    from huggingface_hub import HfApi, hf_hub_download

    api = HfApi(token=token) if api is None else api
    if api.whoami(token=token).get("name") != OWNER:
        raise ValueError(f"HF_PUSH_TOKEN must authenticate as {OWNER}")
    return api, partial(hf_hub_download if download is None else download, token=token)


def fail_publish(parser, error):
    token = os.environ.get("HF_PUSH_TOKEN")
    message = str(error) if isinstance(error, (ValueError, OSError)) else type(error).__name__
    parser.exit(1, (message.replace(token, "[redacted]") if token else message) + "\n")


def remote_layout(api, repo_id, incompatible):
    revision = api.dataset_info(repo_id).sha
    remote = set(api.list_repo_files(repo_id, repo_type="dataset", revision=revision))
    if any(path.startswith(f"data/{incompatible}-") and path.endswith(".jsonl") for path in remote):
        raise ValueError(f"Repository already contains the {incompatible} layout")
    return revision, remote


def upload_data(api, download, repo_id, revision, remote, path, *, card=None, images=None):
    for local in (path, images):
        if local is not None:
            with local.open(encoding="utf-8") as stream:
                for line in stream:
                    guard_export(json.loads(line))
    destination = f"data/{path.name}"
    if destination in remote:
        existing = download(repo_id, destination, repo_type="dataset", revision=revision)
        if Path(existing).read_bytes() != path.read_bytes():
            raise ValueError(f"Published data differs from local file: {destination}")
        if images is not None:
            remote_images = f"data/{images.name}"
            if remote_images not in remote or Path(download(repo_id, remote_images, repo_type="dataset",
                                                            revision=revision)).read_bytes() != images.read_bytes():
                raise ValueError(f"Published images differ from local file: {remote_images}")
        return revision, "already published"

    options = dict(repo_id=repo_id, repo_type="dataset", parent_commit=revision,
                   commit_message=f"Publish {path.name}")
    if card is None and images is None:
        commit = api.upload_file(path_or_fileobj=path, path_in_repo=destination, **options)
    else:
        from huggingface_hub import CommitOperationAdd

        operations = [CommitOperationAdd(path_in_repo=destination, path_or_fileobj=path)]
        if images is not None:
            operations.append(CommitOperationAdd(path_in_repo=f"data/{images.name}", path_or_fileobj=images))
        if card is not None:
            operations.append(CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=card))
        commit = api.create_commit(operations=operations, **options)
    return commit.oid, "published"


def publish(directory, repo_id=REPO_ID, *, final=False, api=None, download=None):
    yield from publish_paths(
        sorted(Path(directory).glob("part-*.jsonl")), repo_id, api=api, download=download,
        pending=Path(directory) / "pending_images.jsonl" if final else None
    )


def publish_paths(paths, repo_id=REPO_ID, *, api=None, download=None, pending=None):
    api, download = authenticated_hub(api, download)
    revision, remote = remote_layout(api, repo_id, "batch")
    paths = list(paths)
    shard_card = CARD.read_bytes().replace(b"data/batch-*.jsonl", b"data/part-*.jsonl")
    for index, path in enumerate(paths):
        if path.name != f"part-{index:05d}.jsonl":
            raise ValueError(f"Unexpected shard sequence at {path}")
        rows = path.read_bytes().count(b"\n")
        if not 0 < rows <= SHARD_ROWS or (index < len(paths) - 1 and rows != SHARD_ROWS):
            raise ValueError(f"Unexpected row count in {path}")
        revision, status = upload_data(api, download, repo_id, revision, remote, path,
                                       card=shard_card if index == 0 else None)
        yield path, status
    if pending is not None and pending.exists() and pending.stat().st_size:
        assert pending.name == "pending_images.jsonl"
        revision, status = upload_data(api, download, repo_id, revision, remote, pending,
                                       card=shard_card if not paths else None)
        yield pending, status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard_dir", type=Path)
    parser.add_argument("--repo", default=REPO_ID)
    parser.add_argument("--final", action="store_true", help="Publish the finalized pending image file")
    args = parser.parse_args()
    try:
        for path, status in publish(args.shard_dir, args.repo, final=args.final):
            print(f"{path.name}: {status}")
    except Exception as error:
        fail_publish(parser, error)


if __name__ == "__main__":
    main()
