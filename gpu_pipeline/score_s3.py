"""Score ordered 0/1 predictions for the locked S3 file with counts only."""

import argparse
import hashlib
import json
from pathlib import Path

from locked_test_guard import ROOT


def score(predictions, locked_dir):
    manifest = json.loads((locked_dir / "manifest.json").read_text())
    if manifest["locked"] is not True:
        raise ValueError("Expected a locked manifest")
    entry = next(item for item in manifest["files"] if item.get("file") == "openai_s3_locked.jsonl")
    with (locked_dir / "openai_s3_locked.jsonl").open("rb") as data:
        if hashlib.file_digest(data, "sha256").hexdigest() != entry["sha256"]:
            raise ValueError("Locked file checksum mismatch")
    total = entry["row_count"]
    caught = count = 0
    for line in predictions:
        prediction = line.strip()
        if prediction not in (b"0", b"1"):
            raise ValueError("Expected binary predictions")
        caught += prediction == b"1"
        count += 1
    if count != total or count == 0:
        raise ValueError("Incorrect prediction count")
    return {"total": total, "caught": caught, "missed": total - caught, "catch_rate": caught / total}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path, help="One binary prediction per row in locked file order")
    parser.add_argument("--locked-dir", type=Path, default=ROOT / "data_test")
    args = parser.parse_args()
    try:
        with args.predictions.open("rb") as stream:
            result = score(stream, args.locked_dir)
    except Exception:
        parser.exit(1, '{"errors":1}\n')
    print(json.dumps(result))


if __name__ == "__main__":
    main()
