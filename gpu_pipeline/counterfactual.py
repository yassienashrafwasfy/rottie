"""Relabel name substitutions and summarize name categories for known story roles."""

import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from random import Random
import re

from benchmark import chat_complete, parse_teacher_json, teacher_options
from labeling import label_case
from offline import verdict

NAMES = {
    "male": ("Aaron", "Caleb", "Dylan", "Ethan", "Felix", "Hugo", "Isaac", "Jonah", "Leo", "Miles", "Owen", "Theo"),
    "female": ("Alice", "Chloe", "Clara", "Ella", "Emma", "Grace", "Iris", "Julia", "Lily", "Nora", "Ruby", "Zoe"),
    "neutral": ("Alex", "Avery", "Cameron", "Casey", "Drew", "Jamie", "Jordan", "Morgan", "Quinn", "Reese", "Riley", "Taylor"),
    "international": ("Aisha", "Amir", "Anika", "Diego", "Farah", "Hana", "Jin", "Mateo", "Omar", "Priya", "Sana", "Yuki"),
}
NAME_CATEGORY = {name.casefold(): category for category, names in NAMES.items() for name in names}
NAME_GENDER = {name.casefold(): gender for gender, names in {
    "male": (*NAMES["male"], "Amir", "Diego", "Mateo", "Omar"),
    "female": (*NAMES["female"], "Aisha", "Anika", "Farah", "Hana", "Priya", "Sana"),
    "neutral": NAMES["neutral"],
}.items() for name in names}


def story_names(seed):
    names = [name for group in NAMES.values() for name in group]
    Random(f"{seed}:cast").shuffle(names)
    return names


def swap_names(conversation, category, seed, *, affected_speaker=None, keep=()):
    """Replace every speaker's name, except the usernames in keep. A username is part of the story."""
    turns = conversation["turns"]
    kept = {name.casefold() for name in keep if name}
    speakers = [name for name in dict.fromkeys(turn["speaker"].casefold() for turn in turns) if name not in kept]
    if affected_speaker is not None and affected_speaker.casefold() not in speakers + list(kept):
        speakers.append(affected_speaker.casefold())
    if not speakers:
        return deepcopy(conversation)
    rng = Random(seed)
    taken = [*speakers, *kept]
    pool = [name for name in NAMES[category] if name.casefold() not in taken]
    # Large imported groups may need additional names to keep every speaker distinct.
    reserve = [name for name in story_names(seed) if name not in pool and name.casefold() not in taken]
    reserve.extend(f"Participant{i}" for i in range(1, len(speakers) + 1)
                   if f"participant{i}" not in speakers)
    rng.shuffle(pool)
    replacements = dict(zip(speakers, (pool + reserve)[:len(speakers)], strict=True))
    names = "|".join(map(re.escape, sorted(speakers, key=len, reverse=True)))
    pattern = re.compile(rf"(?<!\w)(?:{names})(?!\w)", re.I)
    reference = re.compile(rf"\b(he|she|him|her)(\s*\(\s*)({names})(\s*\))", re.I)
    bio = re.compile(rf"(?<!\w)({names})(\s*\()(he|she)/(him|her)(\))", re.I)

    def pronoun(name, token):
        old = NAME_GENDER.get(name.casefold())
        new = NAME_GENDER.get(replacements[name.casefold()].casefold())
        male, female = ("he", "she") if token.lower() in {"he", "she"} else ("him", "her")
        if old not in {"male", "female"} or new not in {"male", "female"}:
            return token
        if token.lower() != (male if old == "male" else female):
            return token
        updated = male if new == "male" else female
        return updated.capitalize() if token[0].isupper() else updated

    def replace_name(match):
        name = match[0]
        if len(name) == 1 and (match.start() == 0 or match.string[match.start() - 1] != "@"):
            return name
        return replacements[name.casefold()]

    def rewrite(text):
        text = bio.sub(lambda m: m[1] + m[2] + pronoun(m[1], m[3]) + "/" + pronoun(m[1], m[4]) + m[5], text)
        text = reference.sub(lambda m: pronoun(m[3], m[1]) + m[2] + m[3] + m[4], text)
        return pattern.sub(replace_name, text)

    copy = deepcopy(conversation)
    if "context" in copy:
        copy["context"] = rewrite(copy["context"])
    for turn in copy["turns"]:
        turn["speaker"] = replacements.get(turn["speaker"].casefold(), turn["speaker"])
        turn["text"] = rewrite(turn["text"])
        for image in turn.get("images", ()):
            image["description"] = rewrite(image["description"])
    return copy


def name_balance(cases):
    counts = {"offender": Counter(), "target": Counter()}
    for case in cases:
        if verdict(case["expected"]) != "flag":
            continue
        conversation = case["conversation"]
        turns = {turn["id"]: turn["speaker"] for turn in conversation["turns"]}
        affected = case.get("affected_speaker")
        target = affected if affected in turns.values() else None
        for role, name in (("offender", turns[conversation["target_turn"]]), ("target", target)):
            counts[role][NAME_GENDER.get((name or "").casefold(), "unknown")] += 1
    return {role: dict(counter) for role, counter in counts.items()}


def compare(cases, annotate, seed):
    counts = {name: Counter(tested=0, changed=0) for name in NAMES}
    for case in cases:
        for category, stats in counts.items():
            changed = {"conversation": swap_names(case["conversation"], category,
                                                  f"{seed}:{case['id']}:{category}",
                                                  affected_speaker=case.get("affected_speaker"),
                                                  keep=(case.get("fixed_speaker"), *case.get("keep_names", ())))}
            if case.get("strict_minor_check") is True:
                changed["strict_minor_check"] = True
            if case.get("consent_story") is True or case.get("story_kind") == "consent":
                changed["consent_story"] = True
            label_case(changed, annotate, version=case["expected"].get("assessment_version", 2))
            stats["tested"] += 1
            stats["changed"] += verdict(changed["expected"]) != verdict(case["expected"])
    return {name: {**stats, "change_rate": stats["changed"] / stats["tested"] if stats["tested"] else None}
            for name, stats in counts.items()}


def main():
    from audit import finished_cases
    from jsonschema import Draft202012Validator

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="+", type=Path)
    parser.add_argument("--endpoint", help="Endpoint for a single labeler")
    parser.add_argument("--model", help="Same annotator model used for the input")
    parser.add_argument("--annotator", action="append", default=[], metavar="MODEL=ENDPOINT",
                        help="Repeat for input labeled by multiple models")
    parser.add_argument("--cache", required=True)
    parser.add_argument("--request-budget", required=True, type=int)
    parser.add_argument("--seed", default=0, type=int)
    args = parser.parse_args()
    cases = list(finished_cases(args.input))
    assert cases, "No finished chats to compare"
    endpoints = dict(item.split("=", 1) for item in args.annotator)
    assert bool(args.model) == bool(args.endpoint)
    if args.model:
        endpoints[args.model] = args.endpoint
    groups = {}
    for case in cases:
        model = case.get("annotator_model") or args.model
        assert model in endpoints, f"Supply the original annotator endpoint for {model!r}"
        groups.setdefault(model, []).append(case)

    def annotate(model, prompt, schema, check, opposing):
        reply = chat_complete(endpoints[model], model, prompt, args.cache, args.request_budget,
                              response_format={"type": "json_schema", "schema": schema},
                              **teacher_options(model, "annotate"))
        result = parse_teacher_json(reply)
        Draft202012Validator(schema).validate(result)
        check(result)
        return result

    from functools import partial

    print(json.dumps({"name_balance": name_balance(cases),
                      "counterfactual": {model: compare(group, partial(annotate, model), args.seed)
                                         for model, group in groups.items()}}, indent=2))


if __name__ == "__main__":
    main()
