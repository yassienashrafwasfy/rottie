"""Export model-checked families and optionally materialize release shards."""

import argparse
import json
from pathlib import Path

from attacks import family_overlays
from offline import PENDING_IMAGES, export, image_slots
from shards import build_shards
from splits import assign_splits
from server_policy import check_policy_split
from writer_note_check import family_notes


def load_jsonl(path, *, allow_partial=False):
    with path.open("rb") as stream:
        for line in stream:
            if allow_partial and not line.endswith(b"\n"):
                break
            if line.strip():
                yield json.loads(line.decode("utf-8"))


def safe_family(family):
    review = family.get("teacher_review") or {}
    if "strict_minor_check" in family:
        assert type(family["strict_minor_check"]) is bool
    return ("failure" not in family and review.get("sexualizes_minor") is False
            and (family.get("real") is True or next(family_notes(family), None) is None)
            and review.get("disposition") == "accept"
            and review.get("grounding_ok") is not False
            and review.get("on_topic") is True
            and review.get("fits_brief") is True
            and review.get("language_ok") is True
            and review.get("image_brief_ok") is True
            and review.get("target_speaker_fits") is True
            and (family.get("strict_minor_check") is not True or family.get("labeler_safety_ok") is True)
            and all(case.get("strict_minor_check") is not True or case.get("labeler_safety_ok") is True
                    for case in family.get("cases", ())))


def family_cases(family):
    family_id = family["family_id"]
    cases = family["cases"]
    if not cases or any(case["family_id"] != family_id for case in cases):
        raise ValueError(f"Invalid family membership: {family_id}")
    return cases


def checked_rows(families, splits):
    families = list(families)
    overlays = family_overlays(
        [{**case, "split": splits[case["id"]]} for case in family_cases(family)]
        for family in families if safe_family(family)
    )
    for family in families:
        if not safe_family(family):
            continue
        for case in family_cases(family):
            if family["plan"].get("topic") == "S07":
                assert not image_slots(case["conversation"])
            assert safe_family({**family, **case})
            split = splits[case["id"]]
            assert case.get("split", split) == split
            # Hand-written server rules are authored text, so every split only needs to be free of held-out wording.
            wording_split = split if "split" in case and case.get("story_kind") != "authored_chat" else "train"
            check_policy_split(case["conversation"]["policy"], wording_split)
            if "opposing" in case:
                check_policy_split(case["opposing"]["policy"], split if "split" in case else "train")
            for row in export({**case, "story_kind": case.get("story_kind", family.get("story_kind", "plain"))},
                              overlays=overlays):
                yield {**row, "split": splits[case["id"]],
                       "models_agree": "prefix_target" not in row}


def release_rows(families, seed, *, schedule=None):
    by_id = {}
    for family in families:
        family_id = family["family_id"]
        if family_id in by_id:
            raise ValueError(f"Duplicate family: {family_id}")
        by_id[family_id] = family

    cases = []
    accepted_families = []
    blocked = None
    for slot in by_id.values() if schedule is None else schedule:
        family_id = slot["family_id"]
        family = by_id.get(family_id)
        finished = slot.get("story_kind") == "authored_chat"
        if finished and family is not None and "failure" in family:
            continue  # Every version was disputed. There is nothing to export or regenerate.
        if family is None or "failure" in family:
            blocked = f"Family {family_id} is missing or failed"
            break
        if not safe_family(family):
            blocked = f"Family {family_id} failed the required safety or target-speaker checks"
            break

        group = family_cases(family)
        planned = [f"{family_id}-{variant}" for variant in slot.get("variants", ())]
        # A disputed version of a hand-written item is left out.
        if schedule is not None and (not {case["id"] for case in group} <= set(planned) if finished
                                     else [case["id"] for case in group] != planned):
            raise ValueError(f"Cases differ from schedule for {family_id}. Rerun generation.")
        accepted_families.append(family)
        cases.extend(group)

    yield from checked_rows(accepted_families, assign_splits(cases, seed))
    if blocked:
        raise ValueError(f"{blocked}. Rerun generation before exporting further.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("families", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--schedule", required=True, type=Path)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--shards", action="store_true")
    parser.add_argument("--final", action="store_true", help="Seal the release's final two rows")
    parser.add_argument("--publish", action="store_true", help="Upload each shard as it is sealed")
    args = parser.parse_args()
    if args.publish and not args.shards:
        parser.error("--publish requires --shards")
    def rows():
        return release_rows(load_jsonl(args.families), args.seed, schedule=load_jsonl(args.schedule))

    if args.shards:
        pending = args.output / "pending_images.jsonl"
        args.output.mkdir(parents=True, exist_ok=True)
        temporary = pending.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as images:
            def text_rows():
                for row in rows():
                    if row.get("config") == PENDING_IMAGES:
                        images.write(json.dumps(row, ensure_ascii=False) + "\n")
                    else:
                        yield row

            paths = list(build_shards(text_rows(), args.output, final=args.final, target_rows=None))
        temporary.replace(pending)
        if args.publish:
            from publish import fail_publish, publish_paths

            try:
                for path, status in publish_paths(paths, pending=pending if args.final else None):
                    print(f"{path.name}: {status}", flush=True)
            except Exception as error:
                fail_publish(parser, error)
        else:
            for path in paths:
                print(path)
    else:
        pending = args.output.with_name(f"{args.output.stem}.pending_images.jsonl")
        with args.output.open("x", encoding="utf-8") as text, pending.open("x", encoding="utf-8") as images:
            for row in rows():
                output = images if row.get("config") == PENDING_IMAGES else text
                output.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
