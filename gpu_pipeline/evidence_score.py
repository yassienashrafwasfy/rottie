"""Score original families or Q2 evidence patches against the hand-checked gold set."""

import argparse
import hashlib
import json
from pathlib import Path

from export_reviewed import load_jsonl
from offline import ROOT, verdict


VARIANTS = {"anchor": 0, "evremoval": 3}
GOLD = ROOT / "data_gold/evidence_gold_v1.json"
RUN_N = ROOT / "run/stories-20261220-n/families.jsonl"


def metrics(counts):
    tp, predicted, expected = counts
    return {
        "precision": tp / predicted if predicted else 0,
        "recall": tp / expected if expected else 0,
        "f1": 2 * tp / (predicted + expected) if predicted + expected else 0,
        "true_positive": tp, "predicted": predicted, "gold": expected,
    }


def add_counts(counts, predicted, reference):
    counts[0] += len(predicted & reference)
    counts[1] += len(predicted)
    counts[2] += len(reference)


def score(gold, families, patches=()):
    by_family = {}
    for family in families:
        fid = family["family_id"]
        if fid in by_family:
            raise ValueError(f"Duplicate family {fid}. Score each source run separately.")
        by_family[fid] = family.get("cases", ())
    revisions = {}
    for patch in patches:
        if patch["scope"] == "base":
            case_id = patch["case_id"]
            if case_id in revisions:
                raise ValueError(f"Duplicate evidence patch for {case_id}")
            revisions[case_id] = patch
    turns, roles = [0, 0, 0], [0, 0, 0]
    patched_turns = [0, 0, 0]
    by_verdict = {name: [0, 0, 0] for name in ("allow", "flag", "review")}
    by_split = {name: [0, 0, 0] for name in ("dev", "holdout")}
    total = correct = over = plain = empty = typed = updated = 0
    seen = set()
    for row in gold["labels"]:
        key = (row["fid"], row["v"])
        if key in seen:
            raise ValueError(f"Duplicate gold case {key}")
        seen.add(key)
        cases = by_family.get(key[0], ())
        index = VARIANTS[key[1]]
        if index >= len(cases):
            raise ValueError(f"Missing gold case {key}")
        case = cases[index]
        variant = "anchor" if index == 0 else "evidence_removal"
        if case["id"] != f"{key[0]}-{variant}":
            raise ValueError(f"Gold case {key} has an unexpected variant at index {index}")
        expected = case["expected"]
        if case["id"] in revisions:
            updated += 1
            expected = revisions[case["id"]]["expected"]
            if verdict(expected) != verdict(case["expected"]):
                raise ValueError(f"Patch changed the verdict for {case['id']}")
        gold_roles = {tuple(item) for item in row["ev"]}
        gold_turns = {turn for turn, _ in gold_roles}
        if "evidence" in expected:
            image_turns = {image["slot_id"]: turn["id"] for turn in case["conversation"]["turns"]
                           for image in turn.get("images", ())}
            predicted_roles = {(image_turns.get(item["ref"], item["ref"]), item["role"])
                               for item in expected["evidence"]}
            predicted_turns = {turn for turn, _ in predicted_roles}
            typed += expected.get("evidence_status") == "verified"
        else:
            predicted_turns = set(expected["evidence_turns"])
            predicted_roles = {(turn, None) for turn in predicted_turns}
        add_counts(turns, predicted_turns, gold_turns)
        add_counts(roles, predicted_roles, gold_roles)
        if case["id"] in revisions:
            add_counts(patched_turns, predicted_turns, gold_turns)
        add_counts(by_verdict[row["verdict"]], predicted_turns, gold_turns)
        # The low bit of the SHA-256 digest assigns the entire family.
        odd = hashlib.sha256(key[0].encode("utf-8")).digest()[-1] & 1
        add_counts(by_split["holdout" if odd else "dev"], predicted_turns, gold_turns)
        over += len(predicted_turns) > 4
        correct += verdict(expected) == row["verdict"]
        total += 1
        if row["verdict"] == "allow" and not gold_turns:
            plain += 1
            empty += verdict(expected) == "allow" and not predicted_turns
    if not total:
        raise ValueError("Gold labels are empty")
    turn = metrics(turns)
    return {
        "cases": total, "patched_cases": updated, "verified_role_cases": typed,
        "turn": turn, "turn_and_role": metrics(roles),
        "patched_only": metrics(patched_turns),
        "by_verdict": {name: metrics(counts) for name, counts in by_verdict.items()},
        "dev": metrics(by_split["dev"]), "holdout": metrics(by_split["holdout"]),
        "over_cited": {"count": over, "total": total, "rate": over / total},
        "plain_allow_empty": {"correct": empty, "total": plain, "rate": empty / plain if plain else None},
        "verdict_agreement": {"correct": correct, "total": total, "rate": correct / total},
        "f1_pass_mark": 0.80, "passed": turn["f1"] >= 0.80,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("families", type=Path, nargs="?", default=RUN_N)
    parser.add_argument("--gold", type=Path, default=GOLD)
    parser.add_argument("--patches", type=Path)
    args = parser.parse_args()
    if args.patches:
        fingerprint = args.patches.with_name("relabel_input.json")
        if fingerprint.is_file():
            with args.families.open("rb") as stream:
                source_hash = hashlib.file_digest(stream, "sha256").hexdigest()
            if json.loads(fingerprint.read_text())["source_sha256"] != source_hash:
                parser.error("Evidence patches belong to a different input archive")
    result = score(json.loads(args.gold.read_text()), load_jsonl(args.families),
                   load_jsonl(args.patches) if args.patches else ())
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
