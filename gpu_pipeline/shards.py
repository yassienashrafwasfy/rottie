"""Build deterministic, resumable JSONL shards from an ordered SFT stream."""

import json
from itertools import count, islice
from pathlib import Path
from tempfile import NamedTemporaryFile

from locked_test_guard import guard_export


TARGET_ROWS = 1_000_002
SHARD_ROWS = 5_000


def build_shards(rows, directory, *, final=False, target_rows=TARGET_ROWS):
    """Materialize complete shards and optionally flush the last partial shard.

    Resume with the same ordered stream. Existing files must match byte for byte.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    rows = iter(rows)
    existing = set(directory.glob("part-*.jsonl"))
    indices = count() if target_rows is None else range((target_rows + SHARD_ROWS - 1) // SHARD_ROWS)
    for index in indices:
        capacity = SHARD_ROWS if target_rows is None else min(SHARD_ROWS, target_rows - index * SHARD_ROWS)
        batch = list(islice(rows, capacity))
        if (not batch and target_rows is None) or (len(batch) < SHARD_ROWS and not final):
            if existing:
                raise ValueError("The resumed stream omits existing shards")
            return
        if final and target_rows is not None and len(batch) != capacity:
            raise ValueError(f"Final stream ended before the target at shard {index}")
        if index * SHARD_ROWS + len(batch) == target_rows and next(rows, None) is not None:
            raise ValueError("Stream exceeds target")
        for row in batch:
            guard_export(row)
        assert all(row.get("config") != "pending_images" for row in batch)
        path = directory / f"part-{index:05d}.jsonl"
        payload = "".join(
            json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in batch
        ).encode("utf-8")
        if path.exists():
            if path.read_bytes() != payload:
                raise ValueError(f"Existing shard differs from regenerated data: {path}")
        else:
            with NamedTemporaryFile(dir=directory, delete=False) as temporary:
                temporary_path = Path(temporary.name)
                try:
                    temporary.write(payload)
                    temporary.close()
                    try:
                        path.hardlink_to(temporary_path)
                    except FileExistsError:
                        if path.read_bytes() != payload:
                            raise
                finally:
                    temporary_path.unlink(missing_ok=True)
        existing.discard(path)
        yield path
    if existing:
        raise ValueError("Shard directory contains paths outside the release layout")
