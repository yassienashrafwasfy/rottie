"""Build the private, data-only Q6 evaluation set."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from locked_test_guard import BUNDLED_INDEX, ROOT, text_hash
from real_sources import mask


OPENAI = "https://raw.githubusercontent.com/openai/moderation-api-release/main/data/samples-1680.jsonl.gz"
CONTEXT = "https://raw.githubusercontent.com/ipavlopoulos/context_toxicity/master/data/"
X_SENSITIVE = "https://huggingface.co/datasets/cardiffnlp/x_sensitive/resolve/main/test.jsonl"
CAD = "https://zenodo.org/records/4881008/files/data.zip"
CAD_DIR = Path(gettempdir()) / "rottie-cad-dl"
CAD_FILE = "data/cad_v1_1.tsv"
OUTPUT = ROOT / "data_test"
INTENDED = "Locked evaluation only"


def get_data(url, *, token=None):
    request = Request(url)
    if token:
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    for attempt in range(3):
        try:
            with urlopen(request, timeout=60) as response:
                return response.read()
        except HTTPError as error:
            if error.code < 500 or attempt == 2:
                raise
        except OSError:
            if attempt == 2:
                raise


def cad_order(row):
    order = row["info_order"]
    parts = tuple(map(int, re.findall(r"\d+", order)))
    if order.endswith(("-title", "-post")):
        return (*parts, -2 if order.endswith("-title") else -1)
    return parts


def cad_neutral(data):
    threads = defaultdict(list)
    for row in csv.DictReader(io.TextIOWrapper(io.BytesIO(data), encoding="utf-8-sig"), delimiter="\t"):
        threads[row["info_thread.id"]].append(row)
    for key, rows in threads.items():
        if any(row["annotation_Primary"] != "Neutral" for row in rows):
            continue
        test = sorted((row for row in rows if row["split"] == "test"), key=cad_order)
        if test:
            yield {"thread_id": key, "turns": [
                {"id": row["info_id"], "reply_to": row["info_id.parent"], "text": row["meta_text"]}
                for row in test
            ]}


def jsonl(rows):
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode("utf-8")


def build(output, cad_dir=CAD_DIR, *, token=None, download=get_data):
    if output.exists():
        raise FileExistsError("Locked output already exists. Choose a fresh output directory.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".locked-test-", dir=output.parent) as scratch:
        stage = Path(scratch) / "data"
        stage.mkdir(mode=0o700)
        entries, hashes = [], set()

        def index(texts):
            for text in texts:
                if text:
                    hashes.update(filter(None, (text_hash(text), text_hash(mask(text)))))

        def write(name, payload, source, license, rows, intended=INTENDED, **extra):
            path = stage / name
            path.write_bytes(payload)
            path.chmod(0o400)
            entries.append(dict(file=name, source=source, license=license, sha256=hashlib.sha256(payload).hexdigest(),
                                row_count=rows, intended_use=intended, **extra))

        openai = [[], []]
        for line in gzip.decompress(download(OPENAI)).splitlines():
            row = json.loads(line)
            s3 = row.get("S3")
            if "S3" in row and s3 not in (0, 1):
                raise ValueError("Invalid S3 label")
            index((row["prompt"],))
            openai[int(s3 == 1)].append(row)
        for rows, name, use in (
            (openai[0], "openai_moderation.jsonl", INTENDED + " (source labels, missing means unknown)"),
            (openai[1], "openai_s3_locked.jsonl", "Numbers-only S3 catch-rate evaluation"),
        ):
            write(name, jsonl(rows), OPENAI, "MIT", len(rows), use)

        try:
            payload = download(X_SENSITIVE, token=token)
        except HTTPError as error:
            if error.code not in (401, 403):
                raise
            skipped = f"X-Sensitive test skipped: access gate returned HTTP {error.code}."
            print(skipped)
            entries.append(dict(source=X_SENSITIVE, license="CC-BY-2.0 (dataset card), gated terms",
                                row_count=0, status="skipped", message=skipped,
                                intended_use=INTENDED + " (non-commercial, private)"))
        else:
            rows = [json.loads(line) for line in payload.splitlines() if line.strip()]
            index(row["text"] for row in rows)
            write("x_sensitive_test.jsonl", payload, X_SENSITIVE, "CC-BY-2.0 (dataset card), gated terms",
                  len(rows), INTENDED + " (non-commercial, private)")

        for remote, name, license, use in (
            ("CCC.csv", "CCC.csv", "CC0-1.0", "Xenos contextual toxicity"),
            ("CAT_LARGE/gn.csv", "CAT_LARGE_gn.csv", "Apache-2.0 (repository)", "Pavlopoulos without context"),
            ("CAT_LARGE/gc.csv", "CAT_LARGE_gc.csv", "Apache-2.0 (repository)", "Pavlopoulos with context"),
        ):
            payload = download(CONTEXT + remote)
            rows = 0
            with io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    index((row["text"], row["parent"]))
                    rows += 1
            write(name, payload, CONTEXT + remote, license, rows, f"{INTENDED} ({use})")

        extracted = cad_dir / "x" / CAD_FILE
        if extracted.is_file():
            data = extracted.read_bytes()
        else:
            archive = cad_dir / "data.zip"
            payload = archive.read_bytes() if archive.is_file() else download(CAD)
            with ZipFile(io.BytesIO(payload)) as zf:
                data = zf.read(CAD_FILE)
        threads = list(cad_neutral(data))
        for thread in threads:
            index(turn["text"] for turn in thread["turns"])
        write("cad_neutral_test.jsonl", jsonl(threads), CAD, "CC-BY-4.0", len(threads),
              INTENDED + " (false flags on official test entries from wholly Neutral threads)",
              turn_count=sum(len(thread["turns"]) for thread in threads), archive_member=CAD_FILE)

        if not hashes or any(item["row_count"] == 0 for item in entries if "file" in item):
            raise ValueError("Locked test data unexpectedly empty")
        hash_payload = ("\n".join(sorted(hashes)) + "\n").encode()
        (stage / "locked_text.sha256").write_bytes(hash_payload)
        (stage / "locked_text.sha256").chmod(0o400)
        manifest = {"version": 1, "locked": True, "intended_use": INTENDED, "files": entries,
                    "overlap_index": {"file": "locked_text.sha256", "count": len(hashes),
                                      "sha256": hashlib.sha256(hash_payload).hexdigest(),
                                      "normalization": "NFKC, casefold, whitespace collapse, original and PII masked"}}
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        (stage / "manifest.json").chmod(0o400)
        stage.rename(output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--cad-dir", type=Path, default=CAD_DIR)
    args = parser.parse_args()
    try:
        manifest = build(args.output, args.cad_dir, token=os.getenv("HF_TOKEN"))
        from publish_batches import atomic_write

        current = BUNDLED_INDEX.read_bytes().splitlines() if BUNDLED_INDEX.is_file() else []
        incoming = (args.output / "locked_text.sha256").read_bytes().splitlines()
        atomic_write(BUNDLED_INDEX, b"\n".join(sorted(set(current + incoming))) + b"\n")
    except (OSError, ValueError, KeyError, csv.Error, UnicodeError) as error:
        parser.exit(1, f"Locked set build failed ({type(error).__name__}).\n")
    for entry in manifest["files"]:
        if "file" in entry:
            print(f"{entry['file']}: {entry['row_count']:,} rows")


if __name__ == "__main__":
    main()
