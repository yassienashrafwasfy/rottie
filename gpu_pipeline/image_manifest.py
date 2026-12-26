"""List the pictures a later image stage must make or fetch, from finished pending_images files.

generate.jsonl has one row per distinct picture to be made by an image generator.
external.jsonl has only slot_id, kind and class: those slots can only be filled from an existing adults-only
moderation image set of known origin, never by a generator.
A family with a topic S07 chat, a strict minor check or a reviewer flag is refused, and so is a family that is missing
from the families file. Nothing here calls a model.
"""

import argparse
import json
from pathlib import Path

from export_reviewed import load_jsonl, safe_family
from offline import PENDING_IMAGES, image_slots, valid_slot

GENERATE_FIELDS = ("slot_id", "kind", "description", "text_in_image", "people", "look", "seed")
EXTERNAL_FIELDS = ("slot_id", "kind", "class")


def external_class(slot):
    """The class to take from the adults-only set. Only adult nudity is planned, as a photo or as AI art."""
    if "nude" not in slot["description"]:
        raise ValueError(f"{slot['slot_id']}: no class known for this external picture")
    return "adult_nude_ai" if slot["kind"] == "ai_art" else "adult_nude"


def check_family(family_id, record):
    if record is None:
        raise ValueError(f"{family_id}: no reviewed family record, so its pictures are not cleared")
    review = record.get("teacher_review") or {}
    cases = record.get("cases", ())
    if (record.get("topic") == "S07" or (record.get("plan") or {}).get("topic") == "S07"
            or any(case["conversation"].get("topic") == "S07" for case in cases)):
        raise ValueError(f"{family_id}: S07 chats never get pictures")
    if record.get("strict_minor_check") or any(case.get("strict_minor_check") for case in cases):
        raise ValueError(f"{family_id}: a strict minor check is set")
    if not safe_family(record) or review.get("disposition") != "accept" or review.get("on_topic") is not True:
        raise ValueError(f"{family_id}: the reviewer flagged this family")


def manifest(rows, families):
    """rows are pending image rows. families maps family_id to its reviewed record."""
    slots = {}
    for family_id in sorted({row["family_id"] for row in rows}):
        check_family(family_id, families.get(family_id))
    reviewed_slots = {
        family_id: {slot["slot_id"]: {key: value for key, value in slot.items() if key != "turn_id"}
                    for case in families[family_id]["cases"] for slot in image_slots(case["conversation"])}
        for family_id in {row["family_id"] for row in rows}
    }
    for row in rows:
        assert row.get("config") == PENDING_IMAGES, row.get("case_id")
        for slot in row["images"]:
            # turn_id says where the picture sits in one chat, and differs between the chats of a family.
            slot = {key: value for key, value in slot.items() if key != "turn_id"}
            if "kind" not in slot or not valid_slot(slot):
                raise ValueError(f"{slot.get('slot_id')}: not a v3 pending slot")
            if reviewed_slots[row["family_id"]].get(slot["slot_id"]) != slot:
                raise ValueError(f"{slot['slot_id']}: pending slot differs from its reviewed slot")
            if slots.setdefault(slot["slot_id"], slot) != slot:
                raise ValueError(f"{slot['slot_id']}: the same picture has two different slots")
    generate = [{field: slot[field] for field in GENERATE_FIELDS}
                for _, slot in sorted(slots.items()) if slot["source"] == "generate"]
    external = [{"slot_id": slot["slot_id"], "kind": slot["kind"], "class": external_class(slot)}
                for _, slot in sorted(slots.items()) if slot["source"] == "external_adult"]
    # An external picture is never generated, whatever the slot says.
    assert not {row["slot_id"] for row in generate} & {row["slot_id"] for row in external}
    assert all(slots[row["slot_id"]]["source"] == "generate" for row in generate)
    return generate, external


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pending", nargs="+", type=Path, help="pending_images files")
    parser.add_argument("--families", required=True, type=Path, help="families.jsonl with the reviewed records")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    families = {record["family_id"]: record for record in load_jsonl(args.families, allow_partial=True)}
    generate, external = manifest([row for path in args.pending for row in load_jsonl(path)], families)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, rows in (("generate.jsonl", generate), ("external.jsonl", external)):
        with (args.output / name).open("x", encoding="utf-8") as stream:
            stream.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    print(f"{len(generate)} pictures to generate, {len(external)} to take from the external set")


if __name__ == "__main__":
    main()
