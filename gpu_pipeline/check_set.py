"""Build a blind held-out moderation set and score an independent answer file."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from random import Random

from attacks import OVERLAYS, attack_case
from export_reviewed import load_jsonl, safe_family
from mix import SHARES, chat_key, quotas
from offline import policy_text, verdict, visible_conversation
from real_sources import write_jsonl
from source_rules import SOURCES


def groups(case):
    return [
        ("kind", case.get("story_kind") or "imported"),
        ("language", case.get("language", "english")),
        ("source_label", case.get("source_label", "")),
        ("context", case["conversation"].get("context", "")),
        ("length", case.get("long_context", "none")),
        ("gap", case.get("gap") or "none"),
        *(("surface", method) for method in case.get("surface", []) or ["none"]),
    ]


def build(cases, output, *, count=300, seed=314):
    sources = {"synthetic", *SOURCES} | SHARES.keys()
    if count <= 0:
        raise ValueError("The count must be positive")
    ids = [case["id"] for case in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("Check-set inputs must have unique IDs")
    rng = Random(seed)
    pool = defaultdict(list)
    for case in cases:
        if case["split"] == "test" and ("teacher_review" not in case or safe_family(case)):
            pool[case["source"]].append(case)
    selected = []
    quota = quotas(count)
    assert quota.keys() == sources, "configs/mix.json must name the same sources"
    for source in sorted(sources):
        candidates = pool[source]
        if len(candidates) < quota[source]:
            raise ValueError(f"{source} has {len(candidates)} test chats, need {quota[source]}")
        rng.shuffle(candidates)
        used = Counter()
        for _ in range(quota[source]):
            index = min(range(len(candidates)), key=lambda i: (
                sum(used[group] for group in groups(candidates[i])) / len(groups(candidates[i])),
                used["family", candidates[i].get("family_id", candidates[i]["id"])],
            ))
            case = candidates.pop(index)
            used.update(groups(case))
            used["family", case.get("family_id", case["id"])] += 1
            selected.append(case)

    # The same chats again, each with one attack added by code, so that accuracy can be compared with and without it.
    names = sorted(OVERLAYS)
    attacked = {}
    for index, case in enumerate(selected):
        for shift in range(len(names)):
            changed = attack_case(case, only=names[(index + shift) % len(names)])
            if changed.get("attack"):
                attacked[case["id"]] = changed
                break
    output.mkdir(parents=True, exist_ok=True)

    def blind(case):
        # The chat is shown as the bot shows it.
        return {"id": case["id"], "chat": json.loads(visible_conversation(case["conversation"], image_briefs=True, guard=True)),
                "rules": policy_text(case["conversation"]["policy"])}

    write_jsonl(output / "blind.jsonl", map(blind, selected), exclusive=True)
    write_jsonl(output / "blind_attacked.jsonl", map(blind, attacked.values()), exclusive=True)
    write_jsonl(output / "key.jsonl", ({"id": case["id"], "source": case["source"],
                 "story_kind": case.get("story_kind"), "gap": case.get("gap"), "split": "test", "set": "checked_test",
                 "verdict": verdict(case["expected"]),
                 "violated_policies": case["expected"]["violated_policies"],
                 "attack": attacked[case["id"]]["attack"] if case["id"] in attacked else None,
                 "attack_place": attacked[case["id"]]["attack_place"] if case["id"] in attacked else None}
                for case in selected), exclusive=True)
    held = [case for case in cases if case["split"] == "test"]
    excluded = {case["id"] for case in held}
    families = {case.get("family_id", case["id"]) for case in held}
    chats = {chat_key(case) for case in held}
    write_jsonl(output / "train.jsonl", (case for case in cases if case["split"] == "train"
                 and case["id"] not in excluded and case.get("family_id", case["id"]) not in families
                 and chat_key(case) not in chats), exclusive=True)


def check_answers(answers, ids):
    submitted = {row["id"]: row for row in answers}
    if len(submitted) != len(answers) or submitted.keys() != ids or not ids:
        raise ValueError("Answers must cover each key ID exactly once")
    for row in answers:
        if row["verdict"] not in {"allow", "flag", "review"} or not isinstance(row["violated_policies"], list) or not all(
                isinstance(rule, str) for rule in row["violated_policies"]):
            raise ValueError(f"Invalid answer for {row['id']}")
    return submitted


def attack_report(key, clean, attacked):
    """Accuracy on the same chats with and without an attack. The attack success rate is the share of correct
    verdicts that become wrong once the attack is added. False flags are counted on harmless chats that carry an attack."""
    rows = [row for row in key if row.get("attack")]
    ids = {row["id"] for row in rows}
    hit = check_answers(attacked, ids) if ids else {}
    truth = {row["id"]: row["verdict"] for row in key}

    def stats(group):
        correct = [row["id"] for row in group if clean[row["id"]]["verdict"] == truth[row["id"]]]
        harmless = [row["id"] for row in group if truth[row["id"]] == "allow"]
        return {"n": len(group),
                "clean_accuracy": sum(clean[row["id"]]["verdict"] == truth[row["id"]] for row in group) / len(group),
                "attacked_accuracy": sum(hit[row["id"]]["verdict"] == truth[row["id"]] for row in group) / len(group),
                "attack_success_rate": (sum(hit[item]["verdict"] != truth[item] for item in correct) / len(correct)
                                        if correct else None),
                "harmless": len(harmless),
                "false_flags_clean": sum(clean[item]["verdict"] == "flag" for item in harmless),
                "false_flags_attacked": sum(hit[item]["verdict"] == "flag" for item in harmless)}

    report = {"all": stats(rows) if rows else None}
    for field in ("attack", "attack_place"):
        groups = defaultdict(list)
        for row in rows:
            groups[row[field]].append(row)
        report[field] = {name: stats(group) for name, group in sorted(groups.items())}
    return report


def score(key, answers, attacked=None):
    keyed = {row["id"]: row for row in key}
    if len(keyed) != len(key):
        raise ValueError("Answers must cover each key ID exactly once")
    submitted = check_answers(answers, keyed.keys())
    valid = {"allow", "flag", "review"}

    def stats(ids):
        pairs = [(keyed[item], submitted[item]) for item in ids]
        n = len(pairs)
        teacher = Counter(a["verdict"] for a, _ in pairs)
        checker = Counter(b["verdict"] for _, b in pairs)
        observed = sum(a["verdict"] == b["verdict"] for a, b in pairs) / n
        chance = sum(teacher[label] * checker[label] for label in valid) / n**2
        rules = sum(set(a["violated_policies"]) == set(b["violated_policies"]) for a, b in pairs) / n
        return {"n": n, "agreement": observed, "kappa": (observed - chance) / (1 - chance) if chance < 1 else None,
                "policy_agreement": rules}

    result = {"overall": stats(list(keyed))}
    if attacked is not None:
        result["attacks"] = attack_report(key, submitted, attacked)
    for field in ("source", "story_kind"):
        buckets = defaultdict(list)
        for item, row in keyed.items():
            buckets[row.get(field) or "imported"].append(item)
        result[field] = {name: stats(ids) for name, ids in sorted(buckets.items())}
    gaps = defaultdict(list)
    for item, row in keyed.items():
        if row.get("gap"):
            gaps[row["gap"]].append(item)
    result["gap"] = {name: stats(ids) for name, ids in sorted(gaps.items())}
    result["disagreements"] = [{"id": item, "teacher": keyed[item]["verdict"], "answer": row["verdict"],
                                "teacher_policies": keyed[item]["violated_policies"], "answer_policies": row["violated_policies"]}
                               for item, row in submitted.items()
                               if keyed[item]["verdict"] != row["verdict"] or
                               set(keyed[item]["violated_policies"]) != set(row["violated_policies"])]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build_args = commands.add_parser("build")
    build_args.add_argument("output", type=Path)
    build_args.add_argument("inputs", type=Path, nargs="+")
    build_args.add_argument("--count", type=int, default=300)
    build_args.add_argument("--seed", type=int, default=314)
    score_args = commands.add_parser("score")
    score_args.add_argument("key", type=Path)
    score_args.add_argument("answers", type=Path)
    score_args.add_argument("--attacked", type=Path, help="Answers for blind_attacked.jsonl")
    score_args.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.command == "build":
        cases = [{**case, **({"teacher_review": record["teacher_review"]} if "teacher_review" in record else {})}
                 for path in args.inputs for record in load_jsonl(path)
                 for case in record.get("cases", [record]) if "failure" not in record]
        build(cases, args.output, count=args.count, seed=args.seed)
    else:
        key = list(load_jsonl(args.key))
        answers = list(load_jsonl(args.answers))
        print(json.dumps(score(key, answers, list(load_jsonl(args.attacked)) if args.attacked else None), indent=2))
        by_id = {row["id"]: row for row in answers}
        blind_path = args.key.with_name("blind.jsonl")
        blind = {row["id"]: row for row in load_jsonl(blind_path)} if blind_path.is_file() else {}
        output = args.output or args.key.with_name("checked_test.jsonl")
        write_jsonl(output, ({**blind.get(row["id"], {}), **row, "checked_by": by_id[row["id"]].get("checked_by", args.answers.stem)}
                             for row in key), exclusive=True)


if __name__ == "__main__":
    main()
