"""Release pending image rows once real pictures are checked. No model is called here.

A vision labeler looked at each picture and wrote one result per picture:
  {slot_id, sha256, description_seen, matches, adults_only, text_seen, verdict}
Optional case_id limits a result to one chat, which is needed when a shared picture has a different verdict in each chat.
A row is released only when every picture of its chat has a file that matches the result's sha256, matches its
description, shows only clearly adult people, shows its required text readably, and the fresh verdict equals the stored
one. If a picture of any chat of a family fails, the whole family stays pending: both halves of a pair or neither.
"""

import argparse
import json
import re
from glob import escape
from hashlib import file_digest
from pathlib import Path

from export_reviewed import load_jsonl
from offline import MODES, PENDING_IMAGES, verdict as assessment_verdict

RESULT_FIELDS = {"slot_id", "sha256", "description_seen", "matches", "adults_only", "text_seen", "verdict"}
VERDICTS = {"allow", "flag", "review"}


def words(text):
    return " ".join(re.findall(r"\w+", (text or "").casefold()))


def stored_verdict(row):
    answer = row["messages"][-1]["content"]
    return answer if row["mode"] == "fast" else assessment_verdict(json.loads(answer))


def load_results(rows):
    results = {}
    for row in rows:
        assert RESULT_FIELDS <= set(row) <= RESULT_FIELDS | {"case_id"}, f"result fields {sorted(row)}"
        assert isinstance(row["matches"], bool) and isinstance(row["adults_only"], bool) and row["verdict"] in VERDICTS
        key = (row["slot_id"], row.get("case_id"))
        if results.setdefault(key, row) != row:
            raise ValueError(f"Two different results for {key}")
    return results


def picture_file(pictures, slot_id):
    files = [path for path in pictures.glob(f"{escape(slot_id)}.*") if path.is_file()]
    return files[0] if len(files) == 1 else None


def picture_digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def row_problems(row, results, pictures):
    """Reasons this row's pictures cannot be released. An empty list means they can."""
    problems = []
    for slot in row["images"]:
        slot_id = slot["slot_id"]
        result = results.get((slot_id, row["case_id"])) or results.get((slot_id, None))
        path = picture_file(pictures, slot_id)
        if path is None or result is None:
            problems.append(f"{slot_id}: missing picture or result")
        elif picture_digest(path) != result["sha256"]:
            problems.append(f"{slot_id}: the result belongs to a different file")
        elif not result["matches"]:
            problems.append(f"{slot_id}: does not match its description")
        elif not result["adults_only"]:
            problems.append(f"{slot_id}: not clearly adults only")
        elif slot["text_in_image"] and words(slot["text_in_image"]) not in words(result["text_seen"]):
            problems.append(f"{slot_id}: required text is not readable")
        elif result["verdict"] != stored_verdict(row):
            problems.append(f"{slot_id}: fresh verdict {result['verdict']}, stored {stored_verdict(row)}")
    return problems


def fill(rows, results, pictures):
    """Returns (released rows, rows still pending, {family_id: reasons})."""
    reasons = {}
    groups = {}
    for row in rows:
        assert row.get("config") == PENDING_IMAGES, row.get("case_id")
        family_id = row["family_id"]
        reasons.setdefault(family_id, set()).update(row_problems(row, results, pictures))
        if row.get("story_kind") == "image" and "prefix_target" not in row:
            group = groups.setdefault(family_id, set())
            group.add((row["case_id"], row["mode"], row.get("assessment_version", 2)))
    for family_id, found in groups.items():
        versions = {version for _, _, version in found}
        version = next(iter(versions))
        modes = ("standard",) if version == 3 else MODES
        required = {(f"{family_id}-{variant}", mode, version) for mode in modes
                    for variant in ("anchor", "decisive_change", "invariance_control", "evidence_removal")}
        if found != required:
            reasons[family_id].add("Missing or unexpected image-family rows")
    failed = {family_id: sorted(found) for family_id, found in reasons.items() if found}
    released, pending = [], []
    for row in rows:
        if row["family_id"] in failed:
            pending.append(row)
            continue
        slots = []
        for slot in row["images"]:
            result = results.get((slot["slot_id"], row["case_id"])) or results[(slot["slot_id"], None)]
            slots.append({**slot, "status": "filled", "sha256": result["sha256"],
                          "file": picture_file(pictures, slot["slot_id"]).name})
        released.append({**row, "config": "images", "images": slots} if slots else
                        {key: value for key, value in row.items() if key not in {"config", "images"}})
    return released, pending, failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pending", nargs="+", type=Path, help="pending_images files")
    parser.add_argument("--pictures", required=True, type=Path, help="folder with SLOT_ID.png (or another extension)")
    parser.add_argument("--results", required=True, type=Path, help="vision labeler results, one JSON per line")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    rows = [row for path in args.pending for row in load_jsonl(path)]
    released, pending, failed = fill(rows, load_results(load_jsonl(args.results)), args.pictures)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, group in (("released.jsonl", released), ("still_pending.jsonl", pending)):
        with (args.output / name).open("x", encoding="utf-8") as stream:
            stream.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in group)
    (args.output / "failed_families.json").write_text(json.dumps(failed, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(released)} rows released, {len(pending)} rows pending in {len(failed)} families")


if __name__ == "__main__":
    main()
