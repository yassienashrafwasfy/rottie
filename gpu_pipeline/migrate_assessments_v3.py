"""Convert archived v2 family labels to unverified v3 without re-annotation."""

import argparse
import itertools
import json
from pathlib import Path

from assessment_v3 import VALIDATOR, recommended_action
from export_reviewed import load_jsonl
from offline import ASSESSMENT, ROOT


def convert_label(assessment, conversation, policy):
    if not ASSESSMENT.is_valid(assessment):
        raise ValueError("Expected a valid v2 assessment")
    speakers = {turn["id"]: turn["speaker"] for turn in conversation["turns"]}
    return {
        **{key: value for key, value in assessment.items() if key not in {"evidence_turns", "consent"}},
        "assessment_version": 3,
        "evidence_status": "unverified",
        "evidence": [{"id": ref, "source": "message", "ref": ref, "speaker": speakers.get(ref),
                      "role": None, "fact": None, "required": None} for ref in assessment["evidence_turns"]],
        "rule_evidence": [],
        "evidence_sufficiency": "unverified",
        "requires_history": None,
        "requires_image": None,
        "requires_ocr": None,
        "allow_basis": None,
        "recommended_action": recommended_action(assessment, policy),
    }


def convert_family(family):
    for case in family.get("cases", ()):
        conversation = case["conversation"]
        case["expected"] = convert_label(case["expected"], conversation, conversation["policy"])
        VALIDATOR.validate(case["expected"])
        if "opposing" in case:
            opposite = case["opposing"]
            opposite["expected"] = convert_label(opposite["expected"], conversation, opposite["policy"])
            VALIDATOR.validate(opposite["expected"])
    return family


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("inputs", nargs="*", type=Path)
    args = parser.parse_args()
    inputs = args.inputs or [ROOT / "run" / f"stories-20261220-{suffix}" / "families.jsonl" for suffix in ("n", "q")]
    if args.output.resolve().is_relative_to((ROOT / "run").resolve()):
        parser.error("Output must be outside run/")
    records = itertools.chain.from_iterable(load_jsonl(path) for path in inputs)
    # Exclusive creation protects every source and any previous conversion.
    with args.output.open("x", encoding="utf-8") as output:
        for family in records:
            output.write(json.dumps(convert_family(family), ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
