"""Seal a local training batch from pre-reviewed case streams, one per source in configs/mix.json.

Each NAME=PATH JSONL contains offline.export cases with source, split and
teacher_review on each case. Attach accepted family reviews to generated cases
before calling this tool. Imported cases also need an expected assessment.
Cases with strict_minor_check also need the labeler's independent safety verdict.
The quota is the total of text labels. Each source gets its share of it from configs/mix.json.
"""

import argparse
import json
from pathlib import Path

from attacks import family_overlays
from export_reviewed import load_jsonl, safe_family
from offline import PENDING_IMAGES, export, image_slots, prefix_cases
from real_sources import digest, quota_counts, write_jsonl
from server_policy import check_policy_split

SHARES = json.loads((Path(__file__).resolve().parent / "configs/mix.json").read_text(encoding="utf-8"))["shares"]


def quotas(total, shares=SHARES):
    """Exact label counts per source: largest remainder over the shares."""
    return quota_counts(shares, total) if total else dict.fromkeys(shares, 0)


def mix_plan(synthetic_labels):
    """Describe the batch that a supply of synthetic text labels can fill."""
    total = int(synthetic_labels / SHARES["synthetic"])
    while quotas(total)["synthetic"] > synthetic_labels:
        total -= 1
    return f"Mix plan: {total} text labels ({', '.join(f'{name} {count}' for name, count in quotas(total).items())})"


def chat_key(case):
    turns = case["conversation"]["turns"]
    speakers = {}
    return digest([(speakers.setdefault(t["speaker"], len(speakers)), t["text"]) for t in turns])


def seal_batch(sources, total, output, shares=SHARES):
    assert sources.keys() == shares.keys() and type(total) is int and total > 0
    quota = quotas(total, shares)
    assert not output.exists(), "Batch is already sealed"
    held_out_ids = set()
    held_out_chats = set()
    held_out_families = set()
    for path in sources.values():
        for case in load_jsonl(path):
            assert case["split"] in {"train", "test"}
            if case["split"] == "test":
                held_out_ids.add(case["id"])
                held_out_families.add(case.get("family_id", case["id"]))
                held_out_chats.add(chat_key(case))

    cases = []
    pending = []
    seen = set(held_out_ids)
    for name, path in sources.items():
        chosen = []
        count = 0
        for case in load_jsonl(path):
            assert case["source"] == name
            if (case["split"] != "train" or case["id"] in seen or chat_key(case) in held_out_chats
                    or case.get("family_id", case["id"]) in held_out_families):
                continue
            check_policy_split(case["conversation"]["policy"], "train")
            if "opposing" in case:
                check_policy_split(case["opposing"]["policy"], "train")
            has_images = case.get("story_kind") == "image" or bool(image_slots(case["conversation"]))
            prefixes = list(prefix_cases(case))
            labels = 1 + int("opposing" in case) + len(prefixes)
            if not has_images and count + labels > quota[name]:
                continue
            review = case.get("teacher_review") or {}
            assert safe_family({**case, "strict_minor_check": False}) and review.get("disposition") == "accept" and review.get("on_topic") is True, (
                f"Case {case['id']} needs an accepted, on-topic review with sexualizes_minor == false"
            )
            if "strict_minor_check" in case and type(case["strict_minor_check"]) is not bool:
                raise ValueError(f"Case {case['id']} needs a boolean strict_minor_check")
            if case.get("strict_minor_check") is True:
                if case.get("labeler_safety_ok") is not True:
                    raise ValueError(f"Case {case['id']} needs sexualizes_minor == false from both teachers")
            if has_images:
                pending.append(case)
                seen.add(case["id"])
                continue
            chosen.append(case)
            seen.add(case["id"])
            count += labels
        assert count == quota[name], f"{name} has only {count} of {quota[name]} required text labels"
        cases.append(chosen)

    families = {}
    for group in [*cases, pending]:
        for case in group:
            families.setdefault(case.get("family_id", case["id"]), []).append(case)
    overlays = family_overlays(families.values())

    def records(group):
        for case in group:
            metadata = {"source": case["source"], "split": "train"}
            if "strict_minor_check" in case:
                metadata["strict_minor_check"] = case["strict_minor_check"]
            for row in export(case, overlays=overlays):
                yield {**row, **metadata}

    # Spread each source evenly through the batch.
    spread = sorted(((index + .5) / len(rows), position, row)
                    for position, group in enumerate(cases) for rows in [list(records(group))]
                    for index, row in enumerate(rows))
    text_rows = [row for _, _, row in spread]
    image_rows = list(records(pending))
    assert all(row.get("config") == PENDING_IMAGES for row in image_rows)
    pending_path = output.with_name(f"{output.stem}.pending_images.jsonl")
    assert not pending_path.exists()
    write_jsonl(output, text_rows, exclusive=True)
    write_jsonl(pending_path, image_rows, exclusive=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--quota", required=True, type=int, help="Total text labels in the batch")
    parser.add_argument("--mix", type=Path, help="Shares file to use instead of configs/mix.json")
    parser.add_argument("sources", nargs="+", metavar="NAME=PATH")
    args = parser.parse_args()
    sources = {name: Path(path) for name, path in (entry.split("=", 1) for entry in args.sources)}
    shares = json.loads(args.mix.read_text(encoding="utf-8"))["shares"] if args.mix else SHARES
    seal_batch(sources, args.quota, args.output, shares)


if __name__ == "__main__":
    main()
