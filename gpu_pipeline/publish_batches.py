"""Seal batches of finished families and optionally publish them to the Hub."""

import argparse
import json
from fcntl import LOCK_EX, flock
from hashlib import sha256
from pathlib import Path

from export_reviewed import checked_rows, family_cases, load_jsonl, safe_family
from mix import mix_plan
from offline import PENDING_IMAGES, SURFACE_METADATA
from publish import REPO_ID, authenticated_hub, fail_publish, remote_layout, upload_data
from splits import assign_splits


DEFAULT_BATCH_SIZE = 500
# Row columns each schema version of a sealed batch lacks.
# Batches sealed before a column existed keep their bytes, so each schema version knows which columns it lacks.
ATTACK_COLUMNS = ("target_language", "attack", "attack_place")
MISSING_COLUMNS = {1: (*SURFACE_METADATA, "gap", *ATTACK_COLUMNS), 2: ("gap", *ATTACK_COLUMNS), 3: ATTACK_COLUMNS, 4: ()}
SPLIT_SEED = 314
CARD = Path(__file__).with_name("DATASET_CARD.md")


def batch_name(index):
    return f"batch-{index:05d}.jsonl"


def full_size(family):
    # Everyday stories have only an anchor. A hand-written item keeps the versions the labeler agreed on.
    if family.get("story_kind") == "authored_chat":
        return len(family["cases"])
    return 1 if family.get("story_kind") == "everyday" else 4


def atomic_write(path, payload):
    # The state-directory lock also covers recovery of an interrupted write.
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(payload)
    temporary.replace(path)


def build_batches(source, state, batch_size, *, final=False):
    manifest_path = state / "manifest.json"
    manifest = {"version": 2, "batch_size": batch_size, "batches": []}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_bytes())
    assert manifest["version"] == 2
    if manifest["batch_size"] != batch_size:
        raise ValueError("Batch size differs from the existing manifest")

    entries = manifest["batches"]
    fixed = {}
    for entry in entries:
        for family_id, split in entry["families"]:
            if family_id in fixed:
                raise ValueError(f"Duplicate family in manifest: {family_id}")
            fixed[family_id] = split

    data = state / "data"
    data.mkdir(exist_ok=True)
    known = {batch_name(index) for index in range(len(entries))}
    known |= {f"pending_images-{name}" for name in known}
    if {path.name for path in data.glob("*.jsonl")} - known:
        raise ValueError("Batch files exist outside the manifest")

    families = {}
    for family in load_jsonl(source, allow_partial=True):
        if not safe_family(family):
            continue
        family_id = family["family_id"]
        if family_id in families:
            continue
        # The full release schedule ends with one two-case family.
        size = len(family_cases(family))
        if size == full_size(family) or (size == 2 and (final or family_id in fixed)):
            families[family_id] = family
    if fixed.keys() - families.keys():
        raise ValueError("Input is missing safe finished families from the manifest")

    pending = [family_id for family_id in families if family_id not in fixed]
    if not final:
        pending = pending[:len(pending) // batch_size * batch_size]
    groups = [[family_id for family_id, _ in entry["families"]] for entry in entries]
    groups.extend(
        pending[start:start + batch_size]
        for start in range(0, len(pending), batch_size)
    )
    splits = assign_splits(
        (case for family_id in [*fixed, *pending] for case in family_cases(families[family_id])),
        SPLIT_SEED,
        fixed=fixed,
    )

    sealed_count = len(entries)
    paths = []
    for index, group in enumerate(groups):
        batch_families = [families[family_id] for family_id in group]
        text_lines, image_lines = [], []
        schema_version = entries[index].get("row_schema", 1) if index < sealed_count else 4
        if schema_version not in MISSING_COLUMNS:
            raise ValueError(f"Unknown row schema {schema_version}")
        for row in checked_rows(batch_families, splits):
            row = {key: value for key, value in row.items() if key not in MISSING_COLUMNS[schema_version]}
            lines = image_lines if row.get("config") == PENDING_IMAGES else text_lines
            lines.append(json.dumps(row, ensure_ascii=False) + "\n")
        payload = "".join(text_lines).encode("utf-8")
        images = "".join(image_lines).encode("utf-8")
        entry = {
            "families": [
                [family["family_id"], splits[family["cases"][0]["id"]]]
                for family in batch_families
            ],
            "sha256": sha256(payload).hexdigest(),
            "pending_images_sha256": sha256(images).hexdigest(),
            "partial": len(group) < batch_size or any(len(f["cases"]) != full_size(f) for f in batch_families),
        }
        if schema_version >= 2:
            entry["row_schema"] = schema_version
        path = data / batch_name(index)
        if index < sealed_count:
            if entry != entries[index] or (path.exists() and path.read_bytes() != payload):
                raise ValueError(f"Sealed batch differs from regenerated data: {path.name}")
        else:
            entries.append(entry)
            # Record membership first so a crash before the file rename can be replayed.
            atomic_write(manifest_path, (json.dumps(manifest, separators=(",", ":")) + "\n").encode())
        if not path.exists():
            atomic_write(path, payload)
        image_path = data / f"pending_images-{path.name}"
        if image_path.exists():
            if image_path.read_bytes() != images:
                raise ValueError(f"Sealed pending images differ from regenerated data: {image_path.name}")
        elif images:
            atomic_write(image_path, images)
        paths.append((path, entry["partial"]))
    return paths


def upload_batches(paths, repo_id, *, final=False, api=None, download=None):
    api, download = authenticated_hub(api, download)
    revision, remote = remote_layout(api, repo_id, "part")
    remote_batches = {
        path for path in remote if path.startswith("data/batch-") and path.endswith(".jsonl")
    }
    expected = {f"data/{path.name}" for path, _ in paths[:len(remote_batches)]}
    if remote_batches != expected:
        raise ValueError("Hub batches do not match the local manifest sequence")
    for index, (path, incomplete) in enumerate(paths):
        destination = f"data/{path.name}"
        if incomplete and not final and destination not in remote:
            break
        image_path = path.with_name(f"pending_images-{path.name}")
        revision, status = upload_data(
            api, download, repo_id, revision, remote, path, card=CARD if index == 0 else None,
            images=image_path if image_path.exists() else None,
        )
        yield path, status
        if image_path.exists():
            yield image_path, status


def run(source, state, *, batch_size=DEFAULT_BATCH_SIZE, repo_id=REPO_ID,
        publish=False, final=False, api=None, download=None):
    if batch_size < 1:
        raise ValueError("Batch size must be positive")
    state.mkdir(parents=True, exist_ok=True)
    with (state / ".lock").open("a") as lock:
        flock(lock, LOCK_EX)
        paths = build_batches(source, state, batch_size, final=final)
        if publish:
            yield from upload_batches(paths, repo_id, final=final, api=api, download=download)
        else:
            for path, _ in paths:
                yield path, "sealed locally"
                image_path = path.with_name(f"pending_images-{path.name}")
                if image_path.exists():
                    yield image_path, "sealed locally"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("families_jsonl", type=Path)
    parser.add_argument("state_dir", type=Path)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--repo", default=REPO_ID)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--final", action="store_true", help="Seal and allow uploading the remainder")
    args = parser.parse_args()
    try:
        for path, status in run(args.families_jsonl, args.state_dir, batch_size=args.batch_size,
                                repo_id=args.repo, publish=args.publish, final=args.final):
            print(f"{path.name}: {status}", flush=True)
        labels = len({row["case_id"] for path in (args.state_dir / "data").glob("batch-*.jsonl")
                      for row in load_jsonl(path)})
        print(f"Sealed synthetic text labels: {labels}. {mix_plan(labels)}")
    except Exception as error:
        fail_publish(parser, error)


if __name__ == "__main__":
    main()
