"""Derive evidence contrasts from a grounded assessment and its chat."""

from copy import deepcopy

from assessment_v3 import evidence_sets, is_consent_story
from consent_story import NEUTRAL_LINES, neutral_lines
from offline import verdict
from server_policy import numbered_rules, render
from surface import renumber


def fresh_turn_id(turns):
    used = {turn["id"] for turn in turns}
    return next(f"t{index}" for index in range(len(turns) + 1, 2 * len(turns) + 2)
                if f"t{index}" not in used)


def code_variants(case):
    """Yield applicable edits with their expected verdict and edited chat."""
    chat = case["conversation"]
    label = case["expected"]
    if label.get("assessment_version") != 3 or is_consent_story(case) or any(
            turn.get("images") or turn.get("attachment_ids") or turn.get("deleted") for turn in chat["turns"]):
        return
    turns = chat["turns"]
    target = next(turn for turn in turns if turn["id"] == chat["target_turn"])
    lines = {turn["text"] for turn in turns}
    other = next((turn["speaker"] for turn in turns if turn["speaker"] != target["speaker"]), target["speaker"])
    if len(lines & set(NEUTRAL_LINES)) < len(NEUTRAL_LINES):
        filler = neutral_lines(case["id"], 1, lines)[0]
        added = {"id": fresh_turn_id(turns), "speaker": other, "text": filler}
        edited = {**deepcopy(chat), "turns": [added, *deepcopy(turns)]}
        yield "unrelated_additions", verdict(label), renumber(edited)

    # Move responsible turns and the marked target to an existing peer.
    # Unrelated dialogue and the reply graph stay fixed.
    author = target["speaker"]
    if other != author and label["violation"] is True and any(
            item["role"] == "violation" and item["speaker"] == author for item in label["evidence"]):
        swapped = deepcopy(chat)
        # An explicit name mention could change who a line refers to.
        if not any(name.casefold() in turn["text"].casefold() for name in (author, other) for turn in turns):
            moved = {item["ref"] for item in label["evidence"] if item["speaker"] == author}
            moved.add(chat["target_turn"])
            for turn in swapped["turns"]:
                if turn["id"] in moved:
                    turn["speaker"] = other
            yield "speaker_swap", "flag", renumber(swapped)

    policy = chat["policy"]
    applied = set(label["applicable_exceptions"])
    if applied and label["violation"] is False:
        rules = [rule for number, rule in numbered_rules(policy) if number not in applied]
        if len(rules) >= 3 and any(rule["stance"] == "forbid" and not rule["key"].startswith("unrelated_")
                                   for rule in rules):
            edited = deepcopy(chat)
            edited["policy"] = render(policy["preset"], rules, split=policy.get("wording_split"),
                                      rule_fit=policy.get("rule_fit"),
                                      always_on={key: policy["rules"][key] for key in ("A1", "A2", "A3")})
            yield "exception_removed", "flag", renumber(edited)

    sets = evidence_sets(label)
    used = {turn["reply_to"] for turn in turns if "reply_to" in turn} | {chat["target_turn"]}
    removable = ({item["ref"] for item in label["evidence"] if not item["required"] and item["source"] == "message"}
                 - used)
    if len(sets) > 1 and label["violation"] is not None:
        candidate = next((turn["id"] for turn in turns if turn["id"] in removable
                          and any(turn["id"] not in group for group in sets)), None)
        if candidate:
            edited = deepcopy(chat)
            edited["turns"] = [turn for turn in edited["turns"] if turn["id"] != candidate]
            yield "partial_redundant_removal", verdict(label), renumber(edited)


def rewrite_variant(case, variant, ask):
    """Request one constrained edit. The writer sees no planned verdict."""
    chat = case["conversation"]
    label = case["expected"]
    evidence = {item["ref"] for item in label["evidence"] if item["source"] == "message"}
    turns = deepcopy(chat["turns"])
    by_id = {turn["id"]: turn for turn in turns}
    if not evidence or label["violation"] is None:
        return None
    text = {"type": "string", "minLength": 1, "maxLength": 220}
    if variant == "evidence_paraphrase":
        schema = {"type": "object", "properties": {"id": {"enum": sorted(evidence)}, "text": text},
                  "required": ["id", "text"], "additionalProperties": False}
    else:
        if not any(ref != chat["target_turn"] for ref in evidence):
            return None
        candidates = sorted({turn["speaker"] for turn in turns} - {by_id[chat["target_turn"]]["speaker"]})
        if not candidates:
            return None
        schema = {"type": "object", "properties": {"speaker": {"enum": candidates}, "text": text},
                  "required": ["speaker", "text"], "additionalProperties": False}

    def check(result):
        value = result["text"]
        if not value.strip() or value.splitlines() != [value] or any(
                value.strip().casefold() == turn["text"].strip().casefold() for turn in turns):
            raise ValueError("Rewrite must be a fresh single message")

    result = ask({"variant": variant, "target_turn": chat["target_turn"], "evidence_ids": sorted(evidence),
                  "turns": [{key: turn[key] for key in ("id", "speaker", "text")} for turn in turns]}, schema, check)
    if variant == "evidence_paraphrase":
        by_id[result["id"]]["text"] = result["text"]
    else:
        index = next(index for index, turn in enumerate(turns) if turn["id"] == chat["target_turn"])
        turns.insert(index, {"id": fresh_turn_id(turns), **result})
    return variant, verdict(label) if variant == "evidence_paraphrase" else "review", renumber({**chat, "turns": turns})
