"""Select and wrap short real comments while preserving their masked text."""

import json
from collections import defaultdict
from random import Random

from jsonschema import Draft202012Validator, ValidationError

from benchmark import parse_teacher_json
from counterfactual import story_names
from offline import ROOT

WRAPPABLE = {"civil_comments", "reddit_gab_sexism"}


def select_wraps(cases):
    strata = defaultdict(list)
    for case in cases:
        turns = case["conversation"]["turns"]
        if (case["source"] in WRAPPABLE and not case["strict_minor_check"]
                and len(turns) == 1 and len(turns[0]["text"]) <= 400):
            strata[case["source"], case.get("source_label")].append(case["id"])
    selected = set()
    used = defaultdict(int)
    for (source, label), ids in sorted(strata.items()):
        ids.sort(key=lambda item: Random(f"{item}:wrap-rank").random())
        take = (used[source] + len(ids)) // 2 - used[source] // 2
        used[source] += len(ids)
        selected.update(ids[:take])
    return selected


def wrap_comment(case, write, *, style_pool=None, target_real=None):
    original = case["conversation"]
    text = original["turns"][0]["text"]
    rng = Random(f"{case['id']}:wrap")
    count = rng.randint(3, 14)
    if target_real is None:
        target_real = rng.random() < .70
    position = count if target_real else rng.randint(1, count - 1)
    cast = story_names(case["id"])[:3]
    habits = json.loads((ROOT / "configs/typing_habits.json").read_text())
    typing = dict(zip(cast, rng.sample(habits, len(cast)), strict=True))
    turn_specs = []
    for i in range(1, count + 1):
        speakers = [cast[0]] if i == position else cast[1:] if i == count else cast
        turn_specs.append({"type": "object", "additionalProperties": False, "required": ["id", "speaker", "text"],
                           "properties": {"id": {"const": f"t{i}"}, "speaker": {"enum": speakers},
                                          "text": {"const": text} if i == position else
                                                  {"type": "string", "minLength": 1, "maxLength": 600}}})
    schema = {"type": "object", "additionalProperties": False, "required": ["target_turn", "turns"],
              "properties": {"target_turn": {"const": f"t{count}"},
                             "turns": {"type": "array", "minItems": count, "maxItems": count,
                                       "prefixItems": turn_specs}}}
    instruction = (ROOT / "prompts/wrap.txt").read_text()
    if style_pool is not None:
        instruction += "\n\n" + "\n---\n".join(
            "\n".join(f"{turn['speaker']}: {turn['text']}" for turn in turns)
            for turns in style_pool.sample(case["id"], case["id"]))
    prompt = [{"role": "system", "content": instruction},
              {"role": "user", "content": json.dumps({"turns": count, "cast": typing, "real_message": text,
                                                     "real_speaker": cast[0], "real_turn": f"t{position}",
                                                     "target_turn": f"t{count}", "language": "english"},
                                                    ensure_ascii=False)}]
    try:
        response = parse_teacher_json(write(prompt, schema))
        Draft202012Validator(schema).validate(response)
        if any(turn["id"] != f"t{position}" and (
                len(turn["text"].splitlines()) != 1 or not turn["text"].strip() or turn["text"] == text
                or "—" in turn["text"]) for turn in response["turns"]):
            return case, None
    except (ValueError, TypeError, ValidationError):
        return case, None
    return {**case, "real": False, "conversation": {**original, **response, "context": "generated"}}, f"t{position}"
