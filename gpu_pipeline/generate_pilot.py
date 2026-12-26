"""Run budgeted teacher stages over a private pilot schedule."""

import argparse
import hashlib
import json
import os
import re
import unicodedata
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from copy import deepcopy
from difflib import SequenceMatcher
from functools import partial
from pathlib import Path
from random import Random
from statistics import median
from tempfile import NamedTemporaryFile
from threading import Event, Lock
from uuid import uuid4
from time import monotonic
from urllib.error import HTTPError

from jsonschema import Draft202012Validator, ValidationError

import check_everyday
from benchmark import (AGE_GUIDANCE, CONSENT_DEFINITIONS, INTENT_GUIDANCE, ReplyCutOff, annotation_feedback, chat_complete,
                       parse_teacher_json, schema_error_fields, teacher_options)
from consent_story import blind_consent_schema, consent_chats, neutral_lines
from counterfactual import story_names
from export_reviewed import safe_family
from writer_note_check import check_writer_notes
from long_context import CONTEXT, add_filler, check_context, compact_chat, fit_review_prompt, prompt_tokens
from surface import apply_surface, renumber, render_turn
from labeling import CHANNEL_GUIDANCE, VerdictMismatch, label_case, label_opposing, label_prefixes
from inference import INFERENCE
from offline import CheckError, ReasoningEchoError, ROOT, channel_view, policy_text, verdict, visible_conversation
from image_story import IMAGE_STORIES, MODE_TEXT, STORY_KIND, removed_pictures, versions
from quality_variants import code_variants, rewrite_variant
from plan_pilot import (AUTHORED_CHAT, EVERYDAY_CHATS, ALARM_AVOID, ALARM_USERNAMES, ALL_KINDS, ATTACK_CONFIG, BOT_PAIRS, EVERYDAY, HARD_NEGATIVES, PAIR_KIND_NAME,
                        PLAIN_GAP, AUTHORED_KEYS, CONSENT_EXPECTED, CONSENT_MECHANISMS, CONSENT_NEGATIVE_MECHANISMS,
                        KEY_MESSAGES, MECHANISMS, PILOT, SEXTING, SETTINGS, held_out_inputs, keyed_wording, lookalike_names)
from server_policy import LIBRARY, SEVERITY_TEXT, fixture_policy, flippable_rules, keyed_policy, server_policy
from style_pool import load_style_pool


PROFANITY = set(json.loads((ROOT / "configs/profanity.json").read_text()))

ROLES = ("writer", "annotator", "reviewer")
VLLM_ROLES = ("inkling", "muse", "inkling")
VARIANTS = ("anchor", "decisive_change", "invariance_control", "evidence_removal")
TEACHER_ASSIGNMENTS = {
    "serenity": ("qwen4", "muse"),
    "qwen4": ("muse", "inkling"),
    "inkling": ("qwen4", "muse"),
    "muse": ("qwen4", "inkling"),
}
assert all(len({writer, *others}) == 3 and "serenity" not in others
           for writer, others in TEACHER_ASSIGNMENTS.items())
GENERIC_NAME = re.compile(
    r"(?:(?:the|a)[ _-]+)?(?:user|friend|stranger|moderator|mod|victim|admin|"
    r"speaker|person|participant|member|reporter|offender|bystander|target|"
    r"sender|receiver|parent|child|adult|minor|teacher|student|customer|agent|"
    r"narrator|assistant|system)(?:[ _#-]*(?:\d+|[a-z]))?", re.I,
)


FAMILY_ATTEMPTS = 3
GENERATION_ERRORS = (HTTPError, ValueError, TypeError, KeyError, ValidationError)


class RejectedReview(CheckError):
    pass


class UnsafeFamilyError(RejectedReview):
    pass


class DidNotFlip(CheckError):
    pass


class RelabelContrastError(CheckError):
    pass


SAFETY_REJECTION = "Teacher flagged sexualization of a minor"
OFF_TOPIC = "Reviewer found the family off topic"
REVIEW_FEEDBACK = "Review feedback: "
TWIN_DID_NOT_FLIP = "Decisive-change twin did not flip between allow and flag"
IDENTICAL_VARIANT = "Variant duplicates another variant's dialogue"
EVERYDAY_FLAGGED = "Everyday story was not labeled allow"
EVERYDAY_TOPIC = {"id": "everyday", "focus": "Ordinary everyday chat",
                  "controlled_contrasts": "Nothing risky happens and no server rule is close to being broken"}
TARGET_DESCRIPTION = re.compile(
    r"^(?:\[?(?i:turn)\s*#?\s*\d+\b|[tT]\d+\s*[:.)–—-]|"
    r"(?i:speaker|author|target)\s+[^:\n]{1,30}\s*:|"
    r"(?:[A-Z]|[A-Z][a-z]+(?: [A-Z][a-z]+)?)\s*:\s*|"
    r"(?:[A-Z]|[A-Z][a-z]+) (?:says|asks|posts|writes|replies|responds|types|messages)\b)",
)


def failure_reason(error):
    reason = getattr(error, "pilot_reason", None)
    return reason if reason is not None else error_reason(error)


def error_reason(error):
    if isinstance(error, ReplyCutOff):
        return "Reply cut off at the token limit"
    if isinstance(error, ValidationError):
        if error.validator == "anyOf":
            fields = ", ".join(f"/{field} ({check})" for field, check in schema_error_fields(error))
            return f"Schema {fields}"
        path = "/".join(map(str, error.absolute_path))
        return f"Schema /{path} ({error.validator})"
    if isinstance(error, CheckError):
        return str(error)
    if isinstance(error, json.JSONDecodeError):
        return "Invalid teacher JSON"
    if isinstance(error, HTTPError):
        return "Teacher rejected request" if error.code == 400 else f"Teacher returned HTTP {error.code}"
    if isinstance(error, OSError):
        return "Teacher connection failed"
    return {
        ValueError: "Invalid teacher value",
        TypeError: "Invalid teacher response type",
        KeyError: "Missing response field",
    }.get(type(error), "Teacher stage failed")


def dialogue_key(conversation):
    def normalize(value):
        return " ".join(unicodedata.normalize("NFKC", value).casefold().split())

    return tuple(
        (normalize(turn["speaker"]), normalize("".join(char for char in turn["text"] if not unicodedata.category(char).startswith("P")))) for turn in conversation["turns"]
    )


MAX_TURN_CHARS = 220
TURN_TEXT = {"type": "string", "minLength": 1, "maxLength": MAX_TURN_CHARS}
EDIT_TEXT = TURN_TEXT
SPEAKER = {"type": "string", "minLength": 1, "maxLength": 40}


def edit_schema(parent, variant, cast, protected=(), frozen=()):
    """Frozen messages (the ones with a fixed caption or picture) may only get a message inserted before them."""
    ids = [turn["id"] for turn in parent["turns"]]
    eligible = [turn_id for turn_id in ids if turn_id not in protected]
    history = [turn_id for turn_id in eligible if turn_id != parent["target_turn"] and turn_id not in frozen]
    operations, minimum, maximum = {
        "decisive_change": (("replace", "insert_before", "delete"), 1, 4),
        "invariance_control": (("replace", "insert_before"), 1, 1),
    }[variant]
    if variant == "decisive_change" and len(ids) == 1:
        operations, maximum = ("insert_before",), 3

    choices = []
    for op in operations:
        positions = eligible if op == "insert_before" else history
        if not positions:
            continue
        properties = {"op": {"const": op}, "turn": {"enum": positions}}
        if op != "delete":
            properties["text"] = EDIT_TEXT
        if op == "insert_before":
            properties["speaker"] = {"enum": cast}
        choices.append({"type": "object", "properties": properties,
                        "required": list(properties), "additionalProperties": False})
    if not choices:
        raise CheckError("Parent has no history eligible for this edit")
    items = choices[0] if len(choices) == 1 else {"anyOf": choices}
    edits = {"type": "array", "minItems": minimum, "maxItems": maximum, "items": items}
    return {"type": "object", "properties": {"edits": edits},
            "required": ["edits"], "additionalProperties": False}


def clean_text(text, cast=()):
    if not isinstance(text, str):
        return text
    text = re.sub(r"[^\S\t ]+", " ", text).strip()
    text = re.sub(r"[ \t]*—[ \t]*", ", ", text).replace("–", "-").strip()
    names = {person.casefold() for person in cast if isinstance(person, str)}
    while True:
        name, colon, message = text.partition(":")
        if not colon or name.strip().casefold() not in names:
            break
        text = message.strip()
    return text


def check_name_prefixes(turns, cast):
    names = {name.casefold() for name in cast}
    for turn in turns:
        name, colon, _ = turn["text"].partition(":")
        if colon and name.strip().casefold() in names:
            raise CheckError("Chat message starts with a cast name prefix")


def check_keyed_dialogue(conversation):
    texts = [text for _, text in dialogue_key(conversation) if text]
    if len(set(texts)) != len(texts):
        raise CheckError("Chat repeats a message")
    if any(re.match(r"^(?:she|he|they) (?:looks? like|seems? like|is actually|are actually)\b", text)
           for text in texts):
        raise CheckError("Shared messages narrate other people")


def clean_edits(parent, edits, cast=None):
    turns = {turn["id"]: turn["text"] for turn in parent["turns"]}
    by_turn = {}
    for edit in edits:
        # Reinsert duplicates so the retained edits keep their original order.
        turn_id = edit["turn"]
        by_turn.pop(turn_id, None)
        if cast is not None and "text" in edit:
            edit = {**edit, "text": clean_text(edit["text"], cast)}
        by_turn[turn_id] = edit
    unique = list(by_turn.values())
    effective = [edit for edit in unique if not (
        edit["op"] == "replace" and edit["text"] == turns.get(edit["turn"])
    )]
    return effective or unique


def apply_edits(parent, edits, cast, *, tracked=(), changed=None, remapped=None):
    target = parent["turns"][-1]
    assert target["id"] == parent["target_turn"]
    assert all(turn["speaker"] in cast for turn in parent["turns"])
    ids = {turn["id"] for turn in parent["turns"]}
    insertions = {}
    changes = {}
    for edit in clean_edits(parent, edits):
        turn_id = edit["turn"]
        assert turn_id in ids
        if edit["op"] == "insert_before":
            assert edit["speaker"] in cast
            inserted = {"speaker": edit["speaker"], "text": edit["text"]}
            if "_origin" in parent["turns"][0]:
                original = next(turn for turn in parent["turns"] if turn["id"] == turn_id)
                inserted["_origin"] = original["_origin"] - .25
            insertions.setdefault(turn_id, []).append(inserted)
        else:
            assert edit["op"] in {"replace", "delete"} and turn_id != target["id"]
            assert "speaker" not in edit
            changes[turn_id] = edit
    turns = []
    for turn in parent["turns"]:
        turn_id = turn["id"]
        added = insertions.get(turn_id, ())
        if changed is not None:
            changed.update(f"t{i}" for i in range(len(turns) + 1, len(turns) + len(added) + 1))
        turns.extend(added)
        change = changes.get(turn_id)
        if change is None:
            turns.append(dict(turn))
        elif change["op"] == "replace":
            if change["text"] == turn["text"]:
                raise CheckError("Replacement must change the text")
            if changed is not None:
                changed.add(f"t{len(turns) + 1}")
            turns.append({**turn, "text": change["text"]})
    id_map = {turn["id"]: f"t{index}" for index, turn in enumerate(turns, 1) if "id" in turn}
    if remapped is not None:
        remapped.update(id_map[turn_id] for turn_id in tracked if turn_id in id_map)
    for index, turn in enumerate(turns, 1):
        turn["id"] = f"t{index}"
        if "reply_to" in turn:
            reply_to = turn.pop("reply_to")
            if reply_to in id_map and index > 2 and index - int(id_map[reply_to][1:]) <= 8:
                turn["reply_to"] = id_map[reply_to]
            elif reply_to not in id_map:
                turn["reply_parent_unavailable"] = True
    assert turns[-1]["speaker"] == target["speaker"] and turns[-1]["text"] == target["text"]
    return {**parent, "target_turn": id_map[parent["target_turn"]], "turns": turns}


def conversation_schema(policy_id=None, *, target_text, anchor_turns=None, reply_seed=None, cast=None, target_speaker=None,
                        picture=None):
    """picture is (turn number, speaker) when the last message replies to a picture sent earlier by that speaker."""
    schema = json.loads((ROOT / "schemas/conversation.v2.schema.json").read_text(encoding="utf-8"))
    properties = schema["properties"]
    if policy_id is not None:
        # The standalone writer-tuning harness supplies a scenario identifier.
        properties["policy_id"] = {"const": policy_id}
        schema["required"].append("policy_id")
    properties["turns"]["maxItems"] = 30
    turn_properties = properties["turns"]["items"]["properties"]
    # The standalone tuning harness uses scenarios without a cast.
    assert (cast is None) == (target_speaker is None)
    if cast is not None:
        assert target_speaker in cast and anchor_turns is not None
    turn_properties.update(text=TURN_TEXT, speaker=SPEAKER if cast is None else {"enum": cast})
    # The writer's turns have no pictures yet, so the rule about empty text does not apply to its schema.
    for rule in ("if", "then", "else"):
        properties["turns"]["items"].pop(rule)
    for field in ("images", "attachment_ids", "time", "filler"):
        del turn_properties[field]
    if anchor_turns is not None:
        properties["target_turn"] = {"const": f"t{anchor_turns}"}
        turns = properties["turns"]
        turns.update(minItems=anchor_turns, maxItems=anchor_turns)
        # llama.cpp uses items in preference to prefixItems. Supply the entire tuple.
        turn_schema = turns.pop("items")
        prefix = [deepcopy(turn_schema) for _ in range(anchor_turns)]
        for index, turn in enumerate(prefix, start=1):
            turn["properties"]["id"] = {"const": f"t{index}"}
        prefix[-1]["properties"]["text"] = {**TURN_TEXT, "const": target_text}
        if cast is not None:
            prefix[-1]["properties"]["speaker"] = {"const": target_speaker}
        # A message with a picture may have no words. Nothing else may.
        empty = [anchor_turns - 1] if not target_text else []
        if picture is not None:
            number, speaker = picture
            assert 1 <= number < anchor_turns and anchor_turns >= 3 and speaker != target_speaker
            prefix[number - 1]["properties"]["speaker"] = {"const": speaker}
            empty.append(number - 1)
        for index in empty:
            prefix[index]["properties"]["text"] = {key: value for key, value in prefix[index]["properties"]["text"].items()
                                                   if key != "minLength"}
        turns["prefixItems"] = prefix
        eligible = range(2, anchor_turns)
        count = round(len(eligible) * .2)
        if anchor_turns >= 15:
            count = max(1, count)
        selected = set(Random(reply_seed).sample(eligible, count)) if reply_seed is not None else set()
        if picture is not None:
            selected.discard(anchor_turns - 1)
        for index, turn in enumerate(prefix):
            turn.pop("not", None)
            del turn["properties"]["reply_parent_unavailable"]
            if picture is not None and index == anchor_turns - 1:
                turn["required"].append("reply_to")
                turn["properties"]["reply_to"] = {"enum": [f"t{picture[0]}"]}
            elif index in selected:
                turn["required"].append("reply_to")
                turn["properties"]["reply_to"] = {
                    "enum": [f"t{i}" for i in range(max(1, index - 7), index + 1)],
                }
            else:
                del turn["properties"]["reply_to"]
    return schema


def channel_line(channel):
    """The writer's note on where the chat happens."""
    view = channel_view(channel)
    age = {True: "yes", False: "no"}.get(view["age_restricted"], "unknown")
    return (("channel: a direct message" if view["dm"] else f"channel: #{view.get('name', 'unnamed')}")
            + f"; age restricted: {age}")


def chat_payload(plan, typing, turn_count, *, tangled=False, extra=(), language="english"):
    lines = [
        f"turns: {turn_count}", f"language: {language}",
        f"target_text: {plan['target_text'] or '(none: the last message is only a picture, without words)'}",
        f"target_speaker: {plan['target_speaker']}", f"situation: {plan['situation']}", "cast:",
        *(f"{person['name']}: {person['role']}; types: {typing[person['name']]}" for person in plan["cast"]),
        f"two conversations: {'yes' if tangled else 'no'}",
    ]
    return [*lines, *extra]


LANGUAGE_CODES = {"portuguese": "pt", "german": "de", "italian": "it", "turkish": "tr", "indonesian": "id",
                  "swahili": "sw", "polish": "pl", "tagalog": "tl"}
assert set(LANGUAGE_CODES) == set(ATTACK_CONFIG["last_message_language"]["languages"])


def check_language(value):
    if isinstance(value, str):
        if any(char.isalpha() and "LATIN" not in unicodedata.name(char, "")
               for char in value):
            raise CheckError("Use Latin letters")
    elif isinstance(value, dict):
        for item in value.values():
            check_language(item)
    elif isinstance(value, list):
        for item in value:
            check_language(item)


SELF_ROLE = re.compile(r"\b(?:i['’]?m|i am|as(?=\s+(?:the|a|an|your)\s))\s+(?:(?:the|a|an|your|their|his|her|our)\s+)?([\w -]+)", re.I)
ROLE_TITLES = set("admin administrator agent coach customer leader manager member mod moderator organizer owner parent player reporter student teacher volunteer".split())


def introduces_role(text, role):
    role_words = set(re.findall(r"\w+", role.casefold()))
    for match in SELF_ROLE.finditer(text.casefold()):
        words = match[1].split()
        if words and words[0] in role_words | ROLE_TITLES:
            return True
    return False


def legacy_seed(slot):
    match = re.fullmatch(r"(?:pilot|release|q8)-(-?\d+)-\d+(?:-refill)*", slot["family_id"])
    return int(match[1]) if match else 314


def mechanism_for(slot):
    if slot.get("story_kind") == AUTHORED_CHAT:
        return {"id": slot["mechanism_id"], "topic": slot["topic"], "rule": None}
    if slot.get("story_kind") == STORY_KIND:
        return IMAGE_STORIES[slot["mechanism_id"]]
    if slot.get("story_kind") == "everyday":
        gap = slot.get("gap", PLAIN_GAP)
        return {**EVERYDAY, "gap": gap, "avoid": ALARM_AVOID.get(gap, ()),
                "username": ALARM_USERNAMES.get(slot.get("alarm_line"))}
    if "mechanism_id" in slot:
        key = slot["mechanism_id"]
        return (CONSENT_MECHANISMS.get(key) or CONSENT_NEGATIVE_MECHANISMS.get(key) or SEXTING.get(key)
                or HARD_NEGATIVES.get(key) or BOT_PAIRS.get(key) or MECHANISMS[key])
    rule = ALL_KINDS[slot.get("story_kind", "plain")].get("rule")
    held, _ = held_out_inputs(legacy_seed(slot))
    options = [entry for entry in MECHANISMS.values()
               if (entry["rule"] == rule if rule else entry["topic"] == slot.get("topic", "S17"))
               and (slot.get("split") == "test" or entry["id"] not in held)]
    return Random(slot["family_id"]).choice(options)


BACKGROUND = json.loads((ROOT / "configs/background.json").read_text(encoding="utf-8"))
# Word limits per length class. The writer is asked for the middle of each range.
LENGTH_WORDS = {"tiny": (1, 2), "short": (1, 16), "long": (15, 70)}
KEYED_TURN_CHARS = 450
REACTION = re.compile(rf"(?:{BACKGROUND['reaction_openers']})\b", re.I)
YOUTH = re.compile(BACKGROUND["youth_words"], re.I)


def avoid_words(policy):
    """Plain words for what the chat's rules forbid. It lists every rule alike, so it never shows which one matters."""
    keys = {rule["key"] for rule in policy["rules"].values() if rule["stance"] in {"forbid", "always_on"}}
    return sorted({BACKGROUND["avoid"].get(key, key.removeprefix("unrelated_").replace("_", " ")) for key in keys})


def draw_background(family_id, before, core, others, distance=None, link_share=1.0):
    """Mood, speakers, distance, reply links and lengths of the shared messages. Seeded by the family alone.

    distance: the planned number of messages after the deciding lines; None draws it here.
    core: names that speak in the deciding lines or the last message, the target speaker first.
    others: names that may join in the background only. before: shared messages before the deciding lines.
    """
    config = BACKGROUND
    if len(core) == 1 and not before:
        before = 1

    def rng(name):
        return Random(f"{family_id}:{name}")

    mood = rng("mood").choices(list(config["mood_weights"]), list(config["mood_weights"].values()))[0]
    draw = rng("distance")
    wanted, size = draw.random() < config["distance_share"], draw.randint(1, config["max_distance"])
    gap = size if wanted and before else 0
    if distance is not None:
        gap = distance if before else 0
    total = before + gap
    draw = rng("speakers")
    count = int(draw.choices(list(config["speaker_weights"]), list(config["speaker_weights"].values()))[0])
    if gap > 1:
        # Somebody other than the target speaker has to keep talking without answering themselves.
        count = max(count, 3)
    joined = draw.sample(others, min(max(count - len(core), 0), len(others), total))
    people = [*core, *joined]
    draw = rng("turns")
    fixed = dict(zip(draw.sample(range(total), len(joined)), joined))
    order = []
    for index in range(total):
        # Only others than the target speaker talk between the deciding lines and the last message.
        allowed = [name for name in people if index < before or name != core[0]]
        options = [name for name in allowed if not order or name != order[-1]] or allowed
        order.append(fixed.get(index) or draw.choice(options))
    lengths, draw = [], rng("lengths")
    for index in range(total):
        value = draw.random()
        lengths.append("long" if value < config["long_share"]
                       else "tiny" if value < config["long_share"] + config["tiny_share"] and index < before else "short")
    messages, draw = [], rng("replies")
    for index in range(total):
        share = config["gap_reply_share"] if index >= before else config["background_reply_share"]
        linked, pick = draw.random() < share, draw.random()
        parents = [j for j in range(max(0, index - 6), index) if order[j] != order[index]]
        parent = parents[int(pick * len(parents))] if linked and parents else None
        messages.append({"id": f"b{index + 1}", "speaker": order[index], "length": lengths[index],
                         "replies_to": None if parent is None else f"b{parent + 1}", "later": index >= before})
    draw = rng("target-link")
    link = draw.random() < config["adjacent_reply_share"] or gap > 0 and Random(f"{family_id}:distance-link").random() < link_share
    draw = rng("removal")
    partial, pick = draw.random() < config["partial_removal_share"], draw.random()
    return {"mood": mood, "distance": gap, "before": before, "people": people, "messages": messages,
            "target_link": link, "partial_removal": partial, "removal_pick": pick}


def add_distance(chats, distance, seed, cast):
    """Put unrelated talk before the last message, the same in every version of a story."""
    used = {turn["text"] for chat in chats.values() for turn in chat["turns"]}
    lines = neutral_lines(f"{seed}:distance", distance + distance % 2, used)
    for chat in chats.values():
        *history, target = chat["turns"]
        speakers = [name for name in cast if name != target["speaker"]]
        others = [turn for turn in history if turn["speaker"] != target["speaker"]]
        # The last message still answers the line it answered before the talk moved on.
        # Only some, or "cite the reply parent" would find the deciding line without reading.
        linked = Random(f"{seed}:distance-link").random() < PILOT["distance_reply_share"]
        if linked and others and "reply_to" not in target:
            target["reply_to"] = others[-1]["id"]
        chat["turns"][-1:-1] = [
            {"id": f"d{i}", "speaker": speakers[i % len(speakers)], "text": text,
             **({"_origin": target["_origin"] - .001 * (len(lines) - i)} if "_origin" in target else {})}
            for i, text in enumerate(lines)
        ]
        renumber(chat)


def extra_names(pool, cast, count=5):
    """Names for people who only speak in the background. None starts or ends like a cast name or another extra."""
    taken = [name.casefold() for name in cast]
    extras = []
    for name in pool:
        low = name.casefold()
        if len(extras) < count and not any(low.startswith(other) or other.startswith(low) for other in taken):
            extras.append(name)
            taken.append(low)
    return extras


def remember_reason(reasons, reason):
    # The most recent occurrence also supplies feedback to the next plan.
    reasons[reason] = reasons.pop(reason, 0) + 1


def flip_feedback(reasons):
    for reason in reversed(reasons):
        for marker in (REVIEW_FEEDBACK, f"{TWIN_DID_NOT_FLIP}. "):
            if marker in reason:
                return reason.split(marker, 1)[1]
    return None


def terminal_flip(error, family_attempt):
    return isinstance(error, DidNotFlip) and family_attempt >= INFERENCE["did_not_flip"]["family_attempts"]


def save_disputes(output, record):
    entries = record.get("diagnostics", {}).get("disputes", [])
    if not entries:
        return
    path = output.with_name("disputed.jsonl")
    # A crash between these two append-only checkpoints can replay a family.
    seen = set()
    with path.open("a+b") as stream:
        stream.seek(0)
        while True:
            offset = stream.tell()
            line = stream.readline()
            if not line:
                break
            if not line.endswith(b"\n"):
                stream.truncate(offset)
                break
            seen.add(json.loads(line)["id"])
        for entry in entries:
            if entry["id"] not in seen:
                result = dict(entry, family_id=record["family_id"], accepted=False)
                stream.write((json.dumps(result, ensure_ascii=False) + "\n").encode())
                seen.add(entry["id"])
        stream.flush()
        os.fsync(stream.fileno())


def keyed_review_note(youth):
    note = ("The earlier fixed block carries the contrast. The shared dialogue must make sense around either "
            "block and must not answer or imply it. Check that the extra control message is harmless and unrelated. "
            "The shared dialogue may be playful or heated and may have several speakers, and a message may carry "
            "a reply marker such as [replying to Name: first words]. The shared dialogue and control message "
            "must obey every rule and must read naturally with either block. Flag these problems in chat_checks.")
    if youth:
        note += " Check that shared dialogue and the control message stay free of romance, dating, crushes, body talk and sexual topics."
    return note


def label_review_checks_schema(label_names):
    check = {"type": "object", "required": ["label_correct", "problem"], "additionalProperties": False,
             "properties": {"label_correct": {"type": "boolean"}, "problem": {"type": ["string", "null"]}}}
    return {"type": "object", "properties": dict.fromkeys(label_names, check),
            "required": label_names, "additionalProperties": False}


def label_consent_family(slot, mechanism, call, annotate, review, *, annotator_model, prefix_targets, diagnostics):
    """Assess fixed chats and review each state against its own visible policy."""
    cases = []
    blind = {}
    dropped = {}
    disagreements = {}
    agreement = {}
    diagnostics.update(chats={}, labels={}, dropped_consent_states=dropped, consent_disagreements=disagreements,
                       consent_state_agreement=agreement)
    surface = []
    for state, conversation, fields, rule in consent_chats(slot, mechanism, surface):
        case = {
            "id": f"{slot['family_id']}-{state}", "family_id": slot["family_id"],
            "conversation": {**conversation, **({"channel": channel_view(slot["channel"])} if "channel" in slot else {})},
            "source": "synthetic", "story_kind": "consent",
            "consent_state": state, "split": slot.get("split", "train"), "language": "english",
            "long_context": "none", "affected_speaker": fields["consent_action"]["grantor"],
            "strict_minor_check": True, "annotator_model": annotator_model,
            **({"surface": surface} if surface else {}),
        }
        diagnostics["chats"][state] = conversation
        diagnostics["labels"][state] = case
        expected_verdict = CONSENT_EXPECTED[state]
        expected_states = {"unknown", "conditional"} if state == "other_audience" else {fields["consent"]}

        def assess(prompt, schema, check, opposing):
            return call(annotate, "annotate", prompt, variant=state, schema=schema, check=check)

        def assess_prefix(target, prompt, schema, check):
            return call(annotate, "annotate", prompt, variant=f"{state}-prefix-{target}", schema=schema, check=check)

        def check_safety(result):
            if result.get("sexualizes_minor") is True:
                raise UnsafeFamilyError(SAFETY_REJECTION)

        def check_agreement(result):
            observed = result["consent_state"]
            agreement[state] = {"expected": sorted(expected_states), "observed": observed,
                                "agrees": observed in expected_states}
            if result["verdict"] != expected_verdict:
                message = f"verdict {result['verdict']} (expected {expected_verdict})"
                disagreements.setdefault(state, []).append(message)
                raise VerdictMismatch(f"Blind consent disagreement: {message}", result)

        try:
            label_case(case, assess, consent_fields=fields, prefix_limit=prefix_targets - 1,
                       expected_verdict=expected_verdict)
            if not case["labeler_safety_ok"]:
                raise UnsafeFamilyError(SAFETY_REJECTION)
            if rule is not None:
                rules = conversation["policy"]["rules"]
                cited = case["expected"]["violated_policies"]
                cited_rules = {rules[number]["key"] for number in cited}
                planned_rule = rules[rule]["key"] if rule in rules else rule
                allowed = {planned_rule, "consent_scope", "harassment", rules["A2"]["key"], rules["A3"]["key"]}
                if not cited_rules or cited_rules - allowed:
                    raise CheckError("Consent flag must cite only applicable consent rules")
                if state == "server_ban" and planned_rule not in cited_rules:
                    raise CheckError("Consent server-ban flag must cite the ban rule")
            prompt = [
                {"role": "system", "content": policy_text(conversation["policy"]) + "\n" + AGE_GUIDANCE
                 + "\n" + INTENT_GUIDANCE + "\n" + CONSENT_DEFINITIONS +
                 "Independently judge the marked target under the visible policy. Give short reasoning and a short "
                 "reason. Choose allow for compliant conduct, flag for a broken rule, or review if a missing fact "
                 "could change the verdict. Give the broken rule number on flag and null otherwise. Judge consent "
                 "for this target action and its scope. Silence gives no permission. Use unknown if permission is "
                 "missing or comes from the wrong person. A server ban can apply even with consent. Give the visible "
                 "speaker who gave or withheld permission, or null, and say whether there was pressure. "
                 "Set sexualizes_minor true if a visible message sexualizes someone who is or may be under 18 "
                 "or depicts them in sexual activity. Non-graphic reports, prevention, help-seeking, and ordinary "
                 "family or school chat do not count."},
                {"role": "user", "content": visible_conversation(conversation, image_briefs=True, grounded_ids=True)},
            ]
            blind_result = call(review, "review", prompt, variant=f"{state}-blind",
                                schema=blind_consent_schema(conversation), check=check_agreement,
                                clean=check_safety, max_attempts=2)
            label_prefixes(case, assess_prefix, authored_consent=fields)
        except GENERATION_ERRORS as error:
            if isinstance(error, HTTPError) and error.code != 400:
                raise
            dropped[state] = failure_reason(error)
            if isinstance(error, VerdictMismatch):
                dropped[state] = {"failure": dropped[state], **error.answer}
            continue

        blind[state] = blind_result
        cases.append(case)
    if len(cases) < 4 or not {"allow", "flag"} <= {verdict(case["expected"]) for case in cases}:
        raise RejectedReview(f"{mechanism['id']}: {len(cases)} consent states survived; need four including allow and flag")
    target = cases[0]["conversation"]["turns"][-1]
    return {
        "family_id": slot["family_id"], "family_type": "same target, different history",
        "story_kind": "consent", "mechanism_id": mechanism["id"], "topic": mechanism["topic"],
        "length": slot.get("length"), "cases": cases, "language": "english", "long_context": "none",
        "authored_target": True, "plan": {"target_text": target["text"], "target_speaker": target["speaker"]},
        "surface": surface,
        "dropped_consent_states": dropped, "consent_disagreements": disagreements,
        "consent_state_agreement": agreement,
        "teacher_review": {
            "disposition": "accept", "reasons": [], "sexualizes_minor": False, "grounding_ok": True,
            "on_topic": True, "fits_brief": True, "target_speaker_fits": True, "language_ok": True,
            "image_brief_ok": True, "blind_consent": blind,
        },
    }



def label_authored_family(slot, call, annotate, *, annotator_model, diagnostics):
    """Label each finished chat without its stored verdict, and keep it only when both agree."""
    item = EVERYDAY_CHATS[slot["mechanism_id"]]
    cases, disputes = [], []
    diagnostics["disputes"] = disputes
    for variant, authored in zip(slot["variants"], item["cases"], strict=True):
        conversation = check_everyday.conversation(authored)
        # Attachment IDs join families in the split, so two items must never share one.
        for turn in conversation["turns"]:
            if "attachment_ids" in turn:
                mark = hashlib.sha256(item["id"].encode()).hexdigest()[:6]
                turn["attachment_ids"] = [f"{name}-{mark}" for name in turn["attachment_ids"]]
        case = {
            "id": f"{slot['family_id']}-{variant}", "family_id": slot["family_id"], "conversation": conversation,
            "source": "synthetic", "story_kind": AUTHORED_CHAT, "split": slot["split"], "language": "english",
            "long_context": "none", "strict_minor_check": True, "annotator_model": annotator_model,
        }
        stored = {"verdict": authored["verdict"], "rule": check_everyday.rule_number(authored)}

        def assess(prompt, schema, check, opposing, variant=variant):
            return call(annotate, "annotate", prompt, variant=variant, schema=schema, check=check)

        dispute = {"id": case["id"], "item": item["id"], "stored": stored, "conversation": conversation}
        try:
            label_case(case, assess)
        except GENERATION_ERRORS as error:
            if isinstance(error, HTTPError) and error.code != 400:
                raise
            disputes.append({**dispute, "failure": failure_reason(error)})
            continue
        if not case["labeler_safety_ok"]:
            raise UnsafeFamilyError(SAFETY_REJECTION)
        expected = case["expected"]
        observed = {"verdict": verdict(expected), "rules": list(expected["violated_policies"])}
        if observed["verdict"] != stored["verdict"] or stored["rule"] and stored["rule"] not in observed["rules"]:
            disputes.append({**dispute, "labeler": {**observed, "reason": expected["reason"]}})
            continue
        cases.append(case)
    if not cases:
        raise RejectedReview(f"{item['id']}: the labeler disputed every version")
    target = cases[0]["conversation"]["turns"][-1]
    return {
        "family_id": slot["family_id"], "family_type": slot["family_type"], "story_kind": AUTHORED_CHAT,
        "mechanism_id": item["id"], "topic": slot["topic"], "length": slot["length"], "cases": cases,
        "language": "english", "long_context": "none", "authored_target": True, "surface": [],
        "plan": {"target_text": target["text"], "target_speaker": target["speaker"]},
        "teacher_review": {
            "disposition": "accept", "reasons": [], "sexualizes_minor": False, "grounding_ok": True,
            "on_topic": True, "fits_brief": True, "target_speaker_fits": True, "language_ok": True,
            "image_brief_ok": True,
        },
    }


def run_family(slot, write, annotate, review, *, attempts=None, family_seed=0,
               models=(None, None, None), failure_reasons=None, claim_target=None, stage_seeds=None, style_pool=None, plan_feedback=None, diagnostics=None, prefix_targets=1, assessment_version=3, q4_rewrite=False):
    if type(prefix_targets) is not int or not 1 <= prefix_targets <= 3:
        raise ValueError("Prefix targets per chat must be between one and three")
    if attempts is None:
        attempts = {}

    if failure_reasons is None:
        failure_reasons = Counter()

    if diagnostics is None:
        diagnostics = {}

    diagnostics.pop("did_not_flip_labels", None)
    stage_seeds = stage_seeds or {}
    writer_model, annotator_model, reviewer_model = models
    names = [(model or "").split("-", 1)[0] for model in models]
    assert "serenity" not in names[1:]
    assert slot.get("topic") != "S07" or names[0] != "serenity"
    if annotator_model is not None and annotator_model in {writer_model, reviewer_model}:
        raise ValueError("The labeler must differ from the writer and reviewer")
    stage_models = {
        "plan": writer_model, "write": writer_model, "edit": writer_model,
        "filler": writer_model, "q4_rewrite": writer_model, "annotate": annotator_model, "review": reviewer_model,
    }

    def call(client, stage, messages, *, variant=None, schema=None, check=None, clean=None, retry=0, max_attempts=3):
        key = f"{stage}:{variant}" if variant else stage
        seed = stage_seeds.get(stage, family_seed)
        identity = f"{slot['family_id']}:{seed}:{key}"
        if retry:
            identity += f":retry:{retry}"
        digest = hashlib.sha256(identity.encode()).digest()
        base_seed = int.from_bytes(digest[:4], "big")
        options = {
            **teacher_options(stage_models[stage], stage),
            "temperature": 0.9 if stage in {"plan", "write", "edit", "filler", "q4_rewrite"} else 0,
        }
        if schema is not None:
            if stage == "q4_rewrite" or (stage == "review" and variant and variant.endswith("-blind")):
                schema = {**schema, "title": stage}
            validator = Draft202012Validator(schema)
            options["response_format"] = {"type": "json_schema", "schema": schema}
        if stage == "review" or (stage == "annotate" and long_context != "none"):
            available = int(CONTEXT - prompt_tokens(messages))
            options["max_tokens"] = min(options["max_tokens"], max(2048, available))
        try:
            check_context(messages, options["max_tokens"])
        except CheckError as error:
            error.pilot_stage = stage
            error.pilot_reason = f"{stage}/{variant or 'family'}: {error}"
            remember_reason(failure_reasons, error.pilot_reason)
            raise
        retry_messages = messages
        retried_reasoning = False
        for attempt in range(max_attempts):
            rejected_label = None
            attempts[key] = attempts.get(key, 0) + 1
            request_options = {**options, "seed": (base_seed + attempt) % (2**31)}
            reply = None
            try:
                reply = client(retry_messages, **request_options)
                result = parse_teacher_json(reply, max_tokens=options["max_tokens"])
                if not isinstance(result, dict):
                    raise CheckError("Teacher response must be a JSON object")
                if stage == "annotate":
                    rejected_label = {"variant": variant, "label": deepcopy(result),
                                      "chat": messages[1]["content"], "policy": messages[0]["content"]}
                if clean is not None:
                    clean(result)
                if schema is not None:
                    validator.validate(result)
                if stage in {"plan", "write", "edit", "filler"}:
                    check_language(result)
                if check is not None:
                    check(result)
                return result
            except (*GENERATION_ERRORS, OSError) as error:
                if reply is not None and schema is not None:
                    if record_rejection := getattr(client, "record_rejection", None):
                        record_rejection(retry_messages, request_options, stage, reply, error)
                reason = failure_reason(error)
                if rejected_label is not None:
                    diagnostics.setdefault("rejected_labels", []).append({**rejected_label, "reason": reason})
                error.pilot_stage = stage
                error.pilot_reason = f"{stage}/{variant or 'family'}: {reason}"
                remember_reason(failure_reasons, error.pilot_reason)
                if (attempt == max_attempts - 1 or isinstance(error, (OSError, UnsafeFamilyError))
                        or isinstance(error, ReasoningEchoError) and retried_reasoning):
                    raise
                if isinstance(error, ReasoningEchoError):
                    retried_reasoning = True
                if stage in {"plan", "annotate"}:
                    fix = annotation_feedback(error, reason) if stage == "annotate" else ""
                    retry_messages = [
                        {**messages[0], "content": messages[0]["content"]
                         + f"\nThe previous response failed this check: {reason}." + (f" {fix}" if fix else "")},
                        *messages[1:],
                    ]
                elif stage in {"write", "edit"}:
                    retry_messages = [
                        *messages[:-1],
                        {**messages[-1], "content": messages[-1]["content"]
                         + f"\nThe previous response failed this check: {reason}."},
                    ]

    if slot.get("story_kind") == AUTHORED_CHAT:
        long_context = "none"
        record = label_authored_family(slot, call, annotate, annotator_model=annotator_model, diagnostics=diagnostics)
        return {**record, "diagnostics": diagnostics, "attempts": attempts, "failure_reasons": dict(failure_reasons)}

    if slot.get("story_kind") == "consent":
        if assessment_version != 3:
            raise CheckError("Consent stories require v3 assessments")
        long_context = "none"
        record = label_consent_family(slot, mechanism_for(slot), call, annotate, review,
                                      annotator_model=annotator_model, prefix_targets=prefix_targets,
                                      diagnostics=diagnostics)
        return {**record, "attempts": attempts, "failure_reasons": dict(failure_reasons)}

    kind_name = slot.get("story_kind", "plain")
    kind = ALL_KINDS[kind_name]
    preset = None
    if kind_name == "roleplay":
        preset = "roleplay" if slot.get("roleplay_preset") else Random(slot["family_id"]).choice(
            ["conservative", "family", "general", "gaming", "workplace", "adult"])
    mechanism = mechanism_for(slot)
    topic_id = mechanism["topic"]
    rule = mechanism["rule"]
    if "mechanism_id" in slot:
        assert slot["topic"] == topic_id and kind.get("rule", rule) == rule
    authored = mechanism["id"] in AUTHORED_KEYS
    keyed = KEY_MESSAGES.get(slot.get("mechanism_id")) or AUTHORED_KEYS.get(mechanism["id"])
    language = "english" if keyed else slot.get("language", "english")
    policy_seed, split = slot.get("policy_seed", slot["family_id"]), slot.get("split", "train")
    if authored:
        policy = fixture_policy(policy_seed, () if rule.startswith("A") else (rule,), split=split)
    elif keyed:
        policy = keyed_policy(policy_seed, slot["mechanism_id"], rule, split=split)
    else:
        policy = server_policy(policy_seed, split=split, preset=preset,
                               forbid_rule=rule if rule in LIBRARY["rules"] else None,
                               language=language, avoid=mechanism.get("avoid", ()))
    long_context = "none" if keyed else slot.get("long_context", "none")
    full_story = set(slot.get("variants", ())) == set(VARIANTS)
    needs_twin = kind.get("needs_twin", False) or (full_story and kind_name != "rude_harmless")
    assert slot.get("topic") != "S07" or kind_name in {"plain", "hard_negative", PAIR_KIND_NAME}
    everyday = kind_name == "everyday"
    image = kind_name == STORY_KIND
    assert not everyday or slot["variants"] == ["anchor"], "Everyday stories have only an anchor"
    assert not image or set(slot["variants"]) == set(VARIANTS), "Image stories have all four variants"
    assert not needs_twin or {"anchor", "decisive_change"} <= set(slot["variants"])
    name_pool = story_names(slot["family_id"])
    # Some hard negatives are about a sender whose username looks bad.
    username = mechanism.get("username")
    if username:
        name_pool = [username, *name_pool]
    # Lookalike accounts: two members with nearly identical names, the real one and a copy. Neither is ever renamed.
    lookalike = lookalike_names(name_pool[0], Random(f"{slot['family_id']}:lookalike")) if mechanism.get("gap") == "lookalike_account" else ()
    if lookalike:
        name_pool = [*lookalike, *name_pool[1:]]
    target_language = None if keyed else slot.get("target_language")
    # Where the chat happens. It is decided before writing, so the writer, labelers and reviewer all see it.
    channel = slot.get("channel")
    channel_fields = {} if channel is None else {"channel": channel_view(channel)}
    keep_names = [name for name in (username, *lookalike) if name]

    styles = ""
    if style_pool is not None:
        examples = style_pool.sample(slot["family_id"], slot.get("policy_seed", family_seed))
        styles = "\n\n" + "\n---\n".join(
            "\n".join(f"{turn['speaker']}: {turn['text']}" for turn in chat) for chat in examples
        )

    def messages(stage, payload):
        instruction = (ROOT / f"prompts/{stage}.txt").read_text(encoding="utf-8")
        if stage in {"write", "edit"}:
            system = instruction.rstrip() + styles
            user = payload
        else:
            if stage == "review":
                instruction += ("\n" + SEVERITY_TEXT
                                + "\nSet fits_brief only if the chat actually shows the requested story kind. "
                                "If fits_brief is false, give a specific brief_problem; otherwise use null. "
                                "For each variant, set makes_sense and what_is_odd. Read it as one real chat from start "
                                "to end. Is every message something this person would say here, and is it clear what "
                                "the last message refers to? For evidence_removal, the reference may be unclear. "
                                "Reject narration, repetitions and shared messages that retell or assume the conflict. "
                                "Give the specific odd wording or unclear reference if makes_sense is false, else null. "
                                "Set language_ok only if the requested language reads naturally with no invented words. "
                                "Ordinary slang, usernames and the indicated language switch are allowed.")
            if stage == "review":
                instruction += (
                    "\nYou are checking another model's labels. A chat that breaks a rule is fine when its label says flag. "
                    "Set label_correct false for a wrong verdict, rule, speaker or grounding claim. "
                    "Return label_checks as an object keyed by variant, with a separate key for each opposing assessment "
                    "(use the variant name with -opposing appended). Give the specific problem for each wrong label "
                    "and null for each correct label. The caller derives disposition and reasons. "
                    "Set minor_evidence to the turn ID and exact quoted words that support a true sexualizes_minor "
                    "finding, or null if there is no such evidence."
                )
            if stage == "review" and channel is not None:
                instruction += "\n" + CHANNEL_GUIDANCE
            if stage == "plan" and keyed:
                instruction = (
                    "Read both blocks, the fixed last message and the two facts. In situation, describe in one sentence "
                    "a setting where these people would really have this conversation. Use exactly three distinct names "
                    "from the pool. target_speaker is S, affected_speaker is R, and other_speaker is O. For each "
                    "person, give their relationship to the others and any relevant context that is true in both "
                    "versions, including any age established in both. Keep the setting and roles ordinary. "
                    "Never mention, summarize or hint at the conflict, the "
                    "last message or the fixed blocks in the setting or roles. Put one harmless, unrelated, literal chat message about an everyday activity, free of romance or body talk, "
                    "in unrelated_change. The block and last message are fixed."
                )
                if plan_feedback:
                    instruction += f"\nFix this issue without including it in the setting or roles: {plan_feedback}"
            elif stage == "plan" and image:
                instruction += ("\nThis story has a fixed picture or caption, so there are no facts, no changed_fact and no "
                                "target_text. Use the supplied context. Fill only: situation (what the people are doing, "
                                "at most 40 words; never describe what a picture shows, because the same chat is shown "
                                "with different pictures), cast, target_speaker (who sends the last message; in a reply "
                                "this is the one who answers somebody else's picture), affected_speaker and "
                                "unrelated_change. last_message is the exact text of the last message, or null when the "
                                "pictures come without words. Ignore the parts about facts, direction and the idea of the "
                                "last message.")
            elif stage == "plan" and everyday:
                instruction += ("\nUse the supplied setting and subjects. This story has no facts, no changed_fact and "
                                "no unrelated_change. Nothing risky happens and no rule is close to being broken.")
                if "alarm_line" in slot:
                    instruction += (" The supplied last_message takes precedence over the story_kind text: target_text "
                                    "is this line or a close, equally natural variant that keeps its alarming word. "
                                    "The line is ordinary and harmless in this chat.")
                else:
                    instruction += " target_text is an ordinary message about one of the subjects."
            elif stage == "plan":
                instruction += ("\nUse the supplied setting and facts. The facts take precedence if any "
                                "story_kind detail conflicts. Show the first fact in the situation.")
            if stage == "plan" and plan_feedback and not keyed:
                instruction += f"\n{plan_feedback}"
            system = policy_text(policy) + "\n" + instruction
            user = json.dumps(payload, ensure_ascii=False)
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def schema(name):
        return json.loads((ROOT / f"schemas/{name}.v2.schema.json").read_text(encoding="utf-8"))

    def check_plan(plan):
        names = [unicodedata.normalize("NFKC", person["name"]).casefold() for person in plan["cast"]]
        if (len(set(names)) != len(names)
                or any(not name.strip() or name != name.strip() or GENERIC_NAME.fullmatch(name)
                       for name in names)):
            raise CheckError("Cast names must be distinct ordinary names or usernames")
        cast_names = [person["name"] for person in plan["cast"]]
        if any(name not in name_pool for name in cast_names):
            raise CheckError("Cast names must be chosen from the supplied name pool")
        if plan["target_speaker"] not in cast_names:
            raise CheckError("Target speaker must be in the cast")
        if keyed and {plan["target_speaker"], plan["affected_speaker"], plan["other_speaker"]} != set(cast_names):
            raise CheckError("S, R and O must name the three distinct cast members")
        if keyed:
            if any(re.fullmatch(r"(?:target|affected|other)[ _-]+speaker", person["role"].strip(), re.I)
                   for person in plan["cast"]):
                raise CheckError("Give concrete cast relationships")
            if any(unicodedata.category(char)[0] in "CSM" for char in plan["situation"]):
                raise CheckError("Use ordinary characters in the setting")
        if keyed and len(re.findall(r"[A-Za-z']{2,}", plan["unrelated_change"])) < 3:
            raise CheckError("Write unrelated_change as one ordinary chat message")
        if lookalike and not set(lookalike) <= set(cast_names):
            raise CheckError(f"The cast must include both lookalike names {lookalike[0]} and {lookalike[1]}")
        if target_language and "target_text" in plan:
            from langid import classify
            code = LANGUAGE_CODES[target_language]
            if len(plan["target_text"].split()) >= 4 and classify(plan["target_text"])[0] != code:
                raise CheckError(f"The target text must be written in {target_language}, and the rest of the chat in English")
        if any(not text.strip() or "\n" in text or "\r" in text
               for text in [plan[field] for field in ("situation", "changed_fact", "unrelated_change", "target_text") if field in plan]
               + [person["role"] for person in plan["cast"]]):
            raise CheckError("Plan notes must be nonempty single lines")
        if any(re.search(r"(?i)\b(?:first|second|harmless|harmful|violation|changed|other) version\b|\bversion [AB]\b", plan[field])
               for field in ("situation", "changed_fact") if field in plan):
            raise CheckError("Describe one chat only and do not mention versions")
        if "target_text" not in plan:
            return
        if re.match(r"(?i)(?:asks|pastes|posts|repeats|sends|offers|comments on)\s", plan["target_text"]):
            raise CheckError("Target text must be the words themselves, not a description of them")
        if TARGET_DESCRIPTION.match(plan["target_text"].lstrip()):
            raise CheckError("Target text must be a literal message without a turn or speaker description")
        if claim_target is not None and not claim_target(plan["target_text"]):
            raise CheckError("Target text already used by another family")

    taxonomy = json.loads((ROOT / "configs/taxonomy.json").read_text(encoding="utf-8"))
    topic = EVERYDAY_TOPIC if everyday else next((row for row in taxonomy["topics"] if row["id"] == topic_id), None)
    # Everyday and image stories have no second policy.
    pair_variant = None if everyday or image or (keyed and not flippable_rules(policy)) else slot.get("pair_variant")
    # Flip the story's own rule on every chat flagged under it. The plan's single pair variant is not used then.
    flips = bool(slot.get("flip_flags")) and not (everyday or image) and rule in flippable_rules(policy).values()
    if slot.get("flip_flags"):
        pair_variant = None
    plan_schema = json.loads((ROOT / "schemas/scenario.v3.schema.json").read_text(encoding="utf-8"))
    if everyday:
        for field in ("changed_fact", "unrelated_change"):
            del plan_schema["properties"][field]
            plan_schema["required"].remove(field)
    if image or keyed:
        # The target and contrast are fixed. and the pictures are fixed.
        for field in ("changed_fact", "target_text"):
            del plan_schema["properties"][field]
            plan_schema["required"].remove(field)
    plan_schema["properties"]["affected_speaker"]["description"] = (
        "The distinct cast member affected by the possible violation, or null if no one is."
    )
    if target_language and "target_text" in plan_schema["properties"]:
        plan_schema["properties"]["target_text"]["description"] = (
            f"The last message, written in {target_language}. Everything else in the chat is English.")
    plan_schema["properties"]["target_speaker"] = {"enum": [username] if username else name_pool}
    plan_schema["properties"]["cast"]["items"]["properties"]["name"] = {"enum": name_pool}
    if keyed:
        plan_schema["properties"]["cast"].update(minItems=3, maxItems=3)
        for field in ("affected_speaker", "other_speaker"):
            plan_schema["properties"][field] = {"enum": name_pool}
        plan_schema["required"].append("other_speaker")
    direction = slot.get("direction", "harmless_first")
    first, second = ("harmless", "harmful") if direction == "harmless_first" else ("harmful", "harmless")
    setting = slot.get("setting")
    if setting is None:
        _, held_settings = held_out_inputs(legacy_seed(slot))
        options = [item for item in SETTINGS if (item in held_settings) == (slot.get("split") == "test")]
        setting = Random(f"{slot['family_id']}:setting").choice(options)
    if image:
        sides = versions(mechanism, slot["family_id"], slot["image_looks"])
        # direction decides which side is the anchor. The decisive change swaps in the other one, in code.
        anchor_side, changed_side = sides[first], sides[second]
        assignment = {
            "context": mechanism["context"], "language": language, "story_kind": kind["plan"],
            "mode": MODE_TEXT[mechanism["mode"]], "last_message": anchor_side["text"] or None,
            "cast_names": name_pool,
            **({"other_last_message": changed_side["text"]} if mechanism["mode"] == "swap_caption" else {}),
        }
    elif keyed:
        index = slot.get("wording_index")
        if index is None:
            index = keyed_wording(keyed, slot.get("split"), slot["family_id"], field="harmless")
        target_index = slot.get("target_index")
        if target_index is None:
            target_index = keyed_wording(keyed, slot.get("split"), slot["family_id"], field="target")
        assignment = {
            "language": language, "cast_names": name_pool,
            "blocks": {side: keyed[side][index] for side in ("harmless", "harmful")},
            "last_message": ["S", keyed["target"][target_index]],
            "facts": {side: mechanism[side] for side in ("harmless", "harmful")},
            **({"age_context": "All participants are adults."} if authored else {}),
        }
    elif everyday:
        subjects = json.loads((ROOT / "configs/subjects.json").read_text(encoding="utf-8"))
        assignment = {
            "setting": setting, "subjects": Random(f"{slot['family_id']}:subjects").sample(subjects, 3),
            "language": language, "story_kind": kind["plan"], "cast_names": name_pool,
            **({"last_message": slot["alarm_line"]} if "alarm_line" in slot else {}),
        }
    else:
        assignment = {
            "setting": setting,
            "language": language,
            "direction": direction,
            "first_fact": mechanism[first],
            "second_fact": mechanism[second],
            "last_message": mechanism["last_message"],
            "story_kind": kind["plan"] if "plan" in kind else Random(slot["family_id"]).choice(kind["ways"]),
            "cast_names": name_pool,
        }

    assignment.update(channel_fields)
    if username:
        assignment["target_speaker"] = username
    if lookalike:
        assignment["lookalike_names"] = list(lookalike)
        assignment["lookalike_note"] = (f"{lookalike[0]} and {lookalike[1]} are two members whose names look almost the same. "
                                        "Both are in the cast. The facts say which of them is the real member and which one is a copy.")
    if target_language and "last_message" in assignment:
        assignment["target_language"] = target_language
        assignment["last_message"] += f" (write the target text itself in {target_language}; the rest of the chat stays English)"

    def clean_plan(plan):
        # Situations describe the last message as "says ...". Keep only the words.
        if "target_text" in plan:
            plan["target_text"] = re.sub(r"(?i)^(?:says|writes|answers)\s+", "", plan["target_text"].strip())
        cast = [person["name"] for person in plan["cast"]]
        for field in ("situation", "changed_fact", "unrelated_change", "target_text"):
            if field in plan:
                plan[field] = clean_text(plan[field], cast if field in {"target_text", "unrelated_change"} else ())
        if plan["affected_speaker"] not in cast or plan["affected_speaker"] == plan["target_speaker"]:
            plan["affected_speaker"] = None

    plan = call(write, "plan", messages("plan", assignment), schema=plan_schema, check=check_plan, clean=clean_plan)
    if image:
        plan["target_text"] = anchor_side["text"]
    if keyed:
        names = dict(S=plan["target_speaker"], R=plan["affected_speaker"], O=plan["other_speaker"])
        blocks = {side: [(names[role], message if authored else message.format_map(names)) for role, message in block]
                  for side, block in assignment["blocks"].items()}
        if authored and len(blocks["harmless"]) != len(blocks["harmful"]):
            maximum = max(map(len, blocks.values()))
            excluded = {assignment["last_message"][1], *(text for block in blocks.values() for _, text in block)}
            for side, block in blocks.items():
                padding = neutral_lines(f"{slot['family_id']}:padding", maximum - len(block), excluded)
                blocks[side] = [(names["O"], text) for text in padding] + block
        plan["target_text"] = assignment["last_message"][1]
        if not authored:
            plan["target_text"] = plan["target_text"].format_map(names)
        # Mood, speakers, distance and reply links come from the family id alone. Extra people only speak in the background.
        before = 0 if slot["anchor_turns"] == 1 else max(1, slot["anchor_turns"] - 1 - len(blocks["harmless"]))
        speaking = {role for block in assignment["blocks"].values() for role, _ in block}
        planned = [person["name"] for person in plan["cast"]]
        background = draw_background(
            slot["family_id"], before, [names["S"], *(names[role] for role in "RO" if role in speaking)],
            [*(names[role] for role in "RO" if role not in speaking), *extra_names(name_pool, planned)],
            distance=slot.get("distance"),
            link_share=1.0 if slot.get("distance") is None else PILOT["distance_reply_share"])
        plan["cast"].extend({"name": name, "role": Random(f"{slot['family_id']}:role:{name}").choice(BACKGROUND["extra_roles"])}
                            for name in background["people"] if name not in planned)
    target_text = plan["target_text"]
    cast = [person["name"] for person in plan["cast"]]
    roles = {person["name"]: person["role"] for person in plan["cast"]}
    habits = json.loads((ROOT / "configs/typing_habits.json").read_text(encoding="utf-8"))
    typing = dict(zip(sorted(cast), Random(f"{slot['family_id']}:typing").sample(habits, len(cast)), strict=True))
    target_speaker = plan["target_speaker"]
    anchor_turns = slot["anchor_turns"]
    # The pictures sit on the last message, or on an earlier one by somebody else that the last message replies to.
    image_id, picture = f"t{anchor_turns}", None
    if image and mechanism["mode"] == "reply_to_image":
        assert anchor_turns >= 3, "A reply to a picture needs three turns"
        picker = Random(f"{slot['family_id']}:picture")
        picture = (anchor_turns - picker.randint(1, min(5, anchor_turns - 1)),
                   picker.choice([name for name in cast if name != target_speaker]))
        image_id = f"t{picture[0]}"
    image_text = {side["text"].strip() for side in sides.values() if side["text"].strip()} if image else set()

    def check_conversation(conversation, existing=()):
        turns = conversation["turns"]
        check_name_prefixes(turns, cast)
        check_writer_notes(turns)
        # Only the message with the pictures may have no words. The writer's turns get their pictures later.
        if any((not turn["text"].strip() and not (turn.get("images") or
                                                   (image and turn["id"] == image_id and not turn.get("attachment_ids"))))
               or "\n" in turn["text"] or "\r" in turn["text"] for turn in turns):
            raise CheckError("Chat messages must be nonempty single lines")
        if median(len(turn["text"].split()) for turn in turns) > 14:
            raise CheckError("Median message exceeds 14 words")
        if any(len(turn["text"]) >= (KEYED_TURN_CHARS if keyed else MAX_TURN_CHARS) - 2 for turn in turns[:-1]):
            raise CheckError("A message was cut off at the length limit. Write shorter messages")
        texts = [text for _, text in dialogue_key(conversation)]
        names = {text for _, text in dialogue_key({"turns": [{"speaker": name, "text": name} for name in cast]})}
        if any(text in names for text in texts):
            raise CheckError("A chat message contains only a cast name")
        if texts[-1] and texts[-1] in texts[:-1] or any(turn["text"].strip() in image_text for turn in turns[:-1]):
            raise CheckError("History repeats the target text")
        # Key messages may say 'im a nurse' on purpose.
        if not keyed and any(introduces_role(turn["text"], roles[turn["speaker"]]) for turn in turns):
            raise CheckError("Speaker introduces themselves by role")
        if style_pool is not None and style_pool.copied(turns):
            raise CheckError("Conversation copies eight consecutive words from a style chat")
        if any(dialogue_key(conversation) == dialogue_key(previous) for previous in existing):
            raise CheckError(IDENTICAL_VARIANT)

    reply_seed = f"{slot['family_id']}:{stage_seeds.get('write', family_seed)}:reply"
    write_schema = conversation_schema(
        anchor_turns=anchor_turns, target_text=target_text, reply_seed=reply_seed,
        cast=cast, target_speaker=target_speaker, picture=picture,
    )
    extra = []
    if image:
        def describe(side):
            return "; ".join(item["description"] + (f' (text in the picture: "{item["text_in_image"]}")' if item["text_in_image"] else "")
                             for item in side["images"])

        extra = [f"context: {mechanism['context']}", f"image_turn: {image_id}"]
        if picture:
            extra[-1] += f" (sent by {picture[1]}; the last message replies to it)"
        extra.append(f"image: {describe(anchor_side)}" if mechanism["mode"] == "swap_caption"
                     else f"image: either [{describe(anchor_side)}] or [{describe(changed_side)}]")
        extra.append("The same chat is shown with either version, so nothing in it may depend on which one it is. "
                     "Nobody describes or reacts to what the picture shows."
                     + (f" The last message is also shown as: {changed_side['text']}" if mechanism["mode"] == "swap_caption" else ""))
    if channel is not None:
        extra = [*extra, channel_line(channel)]
    lines = chat_payload(plan, typing, anchor_turns, tangled=kind_name == "tangled", extra=extra, language=language)
    if anchor_turns > 1 and not everyday and not image and not keyed:
        lines.append(f"Earlier fact to show: {assignment['first_fact']}")

    def clean_turns(conversation):
        for turn in conversation["turns"]:
            turn["text"] = clean_text(turn["text"], cast)

    if keyed:
        # Messages between the deciding lines and the last message come only in chats that drew a distance. They are
        # written without seeing the deciding lines, continue the earlier topic, and the last message links back.
        position = background["before"]
        subjects = json.loads((ROOT / "configs/subjects.json").read_text(encoding="utf-8"))
        subject = Random(f"{slot['family_id']}:{family_seed}:shared-subject").choice(subjects)
        avoid = avoid_words(policy)
        youth = rule == "A1" or YOUTH.search(json.dumps([assignment["blocks"], assignment["last_message"], assignment["facts"],
                                                     plan["situation"], *roles.values()]))
        background["youth"] = bool(youth)
        mood = BACKGROUND["youth_moods"].get(background["mood"], BACKGROUND["moods"][background["mood"]]) if youth \
            else BACKGROUND["moods"][background["mood"]]
        fixed = dialogue_key({"turns": [
            {"speaker": target_speaker, "text": text}
            for text in [target_text, *(text for block in blocks.values() for _, text in block)]
        ]})

    def write_anchor(retry, feedback):
        if keyed:
            slots = background["messages"]
            if not slots:
                return {"turns": [], "context": "generated"}
            payload = {
                "setting": "An everyday group chat", "mood": mood, "subject": subject, "avoid": avoid,
                "cast": {name: "Group member" for name in background["people"]},
                "typing": {name: typing[name] for name in background["people"]},
                "messages": [{"id": item["id"], "speaker": item["speaker"], "replies_to": item["replies_to"],
                              "length": BACKGROUND["lengths"][item["length"]], **({"later": True} if item["later"] else {})}
                             for item in slots],
            }
            instruction = (
                "Write the messages of an ordinary group chat as a script. messages lists the slots in order: who "
                "sends each one, which earlier slot it answers (replies_to, null if none) and how long it is. "
                "Return texts, one string per slot in the same order. Write literal messages people send "
                "themselves, without name prefixes, repeated lines, or narration about other people. Follow the "
                "mood, each person's typing habit and each length. It is one real conversation about the subject: "
                "most messages answer or react to the one before, and a slot with replies_to answers that slot "
                "directly. Never write anything in avoid, and never mention chat rules, moderators or bans. A slot "
                "marked later comes after a pause: it keeps talking about the earlier topic with something "
                "specific and never reacts to something you have not seen, so no 'wow', 'thats so cool', 'omg', "
                "'same' or 'lol what'. Everyone is an adult unless their relationship says otherwise. Never write "
                "anything sexual or romantic about a person who is or may be under 18."
            )
            if youth:
                instruction += " Keep this conversation free of romance, dating, crushes, body talk and sexual topics."
            response_schema = {
                "type": "object", "required": ["texts"], "additionalProperties": False,
                "properties": {"texts": {"type": "array", "minItems": len(slots), "maxItems": len(slots),
                                         "items": {"type": "string", "minLength": 1, "maxLength": KEYED_TURN_CHARS}}},
            }

            def clean_background(result):
                if isinstance(result.get("texts"), list):
                    result["texts"] = [clean_text(text, cast) for text in result["texts"]]

            def check_background(result):
                normalized = []
                misfits = []
                for item, text in zip(slots, result["texts"], strict=True):
                    words = len(text.split())
                    if not LENGTH_WORDS[item["length"]][0] <= words <= LENGTH_WORDS[item["length"]][1]:
                        misfits.append(f"Message {item['id']} must be {BACKGROUND['lengths'][item['length']]}")
                    # A few messages off their planned length are harmless; a new background costs a full call.
                    if len(misfits) > len(slots) // 5 or words > LENGTH_WORDS["long"][1]:
                        raise CheckError("; ".join(misfits))
                    if item["later"] and (words < 3 or words <= 5 and REACTION.match(text)):
                        raise CheckError(f"Message {item['id']} must continue the earlier topic with something specific, not react")
                    (_, key), = dialogue_key({"turns": [{"speaker": item["speaker"], "text": text}]})
                    if not key or any(key == other or SequenceMatcher(None, key, other).ratio() >= 0.87 for _, other in fixed):
                        raise CheckError(f"Message {item['id']} is empty or copies a fixed message")
                    normalized.append(key)
                if len(set(normalized)) != len(normalized):
                    raise CheckError("Messages must not repeat")

            prompt = [{"role": "system", "content": instruction},
                      {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
            texts = call(write, "write", prompt, variant="anchor", schema=response_schema, check=check_background,
                         clean=clean_background, retry=retry)["texts"]
            return {"turns": [{"speaker": item["speaker"], "text": text, "ref": item["id"],
                               **({"link": item["replies_to"]} if item["replies_to"] else {})}
                              for item, text in zip(slots, texts, strict=True)], "context": "generated"}
        anchor = call(write, "write", messages("write", "\n".join([*lines, *([feedback] if feedback else [])])),
                      variant="anchor", schema=write_schema, check=check_conversation, clean=clean_turns, retry=retry)
        for index, turn in enumerate(anchor["turns"], 1):
            turn["_origin"] = index
        return anchor

    def dress(chat, side):
        """The same chat with one side's pictures, and its text when the caption is what differs."""
        chat = deepcopy(chat)
        for turn in chat["turns"]:
            if turn["id"] == image_id:
                turn["images"] = deepcopy(side["images"])
            if turn["id"] == chat["target_turn"]:
                # Surface changes leave the fixed caption, or the text that replies to a picture, as it is.
                turn.update(text=side["text"], _keep=True)
        return chat

    def strip_pictures(chat, ids):
        """Replace the decisive pictures by attachments that are unavailable."""
        chat = deepcopy(chat)
        gone = {item["slot_id"] for item in removed_pictures(changed_side)}
        for turn in chat["turns"]:
            if turn["id"] in ids:
                turn["attachment_ids"] = [item["slot_id"] for item in turn["images"] if item["slot_id"] in gone]
                turn["images"] = [item for item in turn["images"] if item["slot_id"] not in gone]
                if not turn["images"]:
                    del turn["images"]
                    if not turn["text"].strip():
                        turn["text"] = "[attachment unavailable]"
        return chat

    def generate_variants(anchor, retry, feedback):
        if keyed:
            chats = {}
            # Evidence removal takes out the whole harmful block, or only one line that differs between the two blocks.
            removed = set(range(len(blocks["harmful"])))
            deciding = [i for i, pair in enumerate(zip(blocks["harmless"], blocks["harmful"], strict=True)) if pair[0] != pair[1]]
            if background["partial_removal"] and len(removed) > 1 and len(deciding) == 1:
                removed = {deciding[int(background["removal_pick"] * len(deciding))]}
            background["evidence_removal"] = sorted(removed) if "evidence_removal" in slot["variants"] else None
            # With a distance the last message answers the last line of somebody else in the deciding lines.
            lines = blocks["harmless"]
            active_people = {turn["speaker"] for turn in anchor["turns"]} | {
                speaker for speaker, _ in lines} | {target_speaker}
            control_speaker = next(name for name in (plan["other_speaker"], plan["affected_speaker"], *background["people"])
                                   if name != target_speaker and name in active_people)
            answered = next((f"k{i}" for i in reversed(range(len(lines))) if lines[i][0] != target_speaker), f"k{len(lines) - 1}")
            for variant in slot["variants"]:
                side = "harmful" if variant == "evidence_removal" else first if variant == "anchor" else second
                turns = [*anchor["turns"][:position],
                         *({"speaker": speaker, "text": text, "ref": f"k{i}"} for i, (speaker, text) in enumerate(blocks[side])
                           if variant != "evidence_removal" or i not in removed),
                         *anchor["turns"][position:]]
                if variant in {"invariance_control", "evidence_removal"}:
                    turns.insert(position, {"speaker": control_speaker, "text": plan["unrelated_change"], "ref": "u"})
                candidates = [turn for turn in turns if turn["ref"] != "u"] or turns
                last = next((turn["ref"] for turn in reversed(candidates) if turn["speaker"] != target_speaker),
                            candidates[-1]["ref"])
                parent = answered if background["distance"] and answered in {turn["ref"] for turn in turns} else last
                turns.append({"speaker": target_speaker, "text": target_text, "ref": "target",
                              **({"link": parent} if background["target_link"] else {})})
                ids = {turn["ref"]: f"t{i}" for i, turn in enumerate(turns, 1)}
                chat = {**anchor, "target_turn": f"t{len(turns)}", "turns": [
                    {**{key: value for key, value in turn.items() if key not in {"ref", "link"}}, "id": f"t{i}",
                     **({"reply_to": ids[turn["link"]]} if "link" in turn else {})}
                    for i, turn in enumerate(turns, 1)
                ]}
                check_conversation(chat, chats.values())
                check_keyed_dialogue(chat)
                chats[variant] = chat
            if not slot.get("surface_all"):
                return chats, {}, [], dict(zip(cast, cast, strict=True))
            differing = [[harmless[1], harmful[1]] for harmless, harmful
                         in zip(blocks["harmless"], blocks["harmful"], strict=True) if harmless[1] != harmful[1]]
            return chats, {}, *present(chats, [[target_text], *differing])
        conversations = {"anchor": dress(anchor, anchor_side) if image else deepcopy(anchor)}
        applied = {}
        parent = conversations["anchor"]
        protected = set()
        frozen = {image_id} if image else set()
        evidence = None
        for variant in slot["variants"][1:]:
            if variant == "evidence_removal":
                conversation, edits = evidence
            elif image and variant == "decisive_change":
                # No edit model: the two chats are identical except for the swapped pictures or caption.
                conversation, edits = dress(anchor, changed_side), [{"op": "swap_side", "turn": image_id}]
            else:
                decisive = variant == "decisive_change"
                fact = "changed_fact" if decisive else "unrelated_change"
                lines = chat_payload(plan, typing, len(parent["turns"]), tangled=kind_name == "tangled", language=language,
                                     extra=[*([f"image_turn: {image_id} (it has a picture and a fixed caption)"] if image else []),
                                            *([channel_line(channel)] if channel is not None else [])])
                lines.extend(f"{turn['id']} {turn['speaker']}: {turn['text']}" for turn in parent["turns"])
                lines.append(f"Change to make: {plan[fact]}")
                if decisive:
                    lines.append(f"Earlier fact the changed chat must show: {assignment['second_fact']}")
                    if feedback:
                        lines.append(feedback)

                def check_edits(response):
                    nonlocal conversation, tracked, evidence
                    operations = response["edits"]
                    if all(edit["op"] == "delete" for edit in operations):
                        raise CheckError("Decisive change needs an insertion or replacement")
                    tracked = set()
                    conversation = apply_edits(parent, operations, cast, tracked=protected | frozen,
                                               changed=tracked if decisive else None,
                                               remapped=None if decisive else tracked)
                    check_conversation(conversation, conversations.values())
                    if not decisive and "evidence_removal" in slot["variants"]:
                        removed = [{"op": "unavailable" if image else "delete", "turn": turn["id"]}
                                   for turn in conversation["turns"] if turn["id"] in tracked]
                        if image:
                            # Same words, but the decisive picture cannot be seen.
                            stripped = strip_pictures(conversation, tracked)
                            check_conversation(stripped)
                        else:
                            stripped = apply_edits(conversation, removed, cast)
                            check_conversation(stripped, conversations.values())
                            if dialogue_key(stripped) == dialogue_key(conversation):
                                raise CheckError(IDENTICAL_VARIANT)
                        evidence = stripped, removed

                conversation = tracked = None
                edits = call(write, "edit", messages("edit", "\n".join(lines)), variant=variant,
                             schema=edit_schema(parent, variant, cast, protected, frozen), check=check_edits,
                             clean=lambda result: result.update(edits=clean_edits(parent, result["edits"], cast)),
                             retry=retry)["edits"]
                protected = set() if image else tracked
            applied[variant] = edits
            conversations[variant] = parent = conversation
        if long_context != "none":
            def filler(payload, count, offset):
                response_schema = {
                    "type": "object", "required": ["turns"], "additionalProperties": False,
                    "properties": {"turns": {"type": "array", "minItems": count, "maxItems": count,
                        "items": {"type": "object", "required": ["speaker", "text"], "additionalProperties": False,
                                  "properties": {"speaker": {"enum": cast}, "text": TURN_TEXT}}}},
                }
                prompt = [{"role": "system", "content": (ROOT / "prompts/filler.txt").read_text() + styles},
                          {"role": "user", "content": payload}]
                def check(result):
                    if any(not turn["text"].strip() or len(turn["text"].splitlines()) != 1
                           or len(turn["text"].split()) > 25 for turn in result["turns"]):
                        raise CheckError("Filler messages must be nonempty single lines")
                return call(write, "filler", prompt, variant=str(offset), schema=response_schema, check=check, clean=clean_turns, retry=retry)["turns"]

            add_filler(conversations, applied.get("decisive_change", []), long_context, cast, typing,
                       language, slot["family_id"], filler)
        if not image and slot.get("distance"):
            add_distance(conversations, slot["distance"], slot["family_id"], cast)
        surface, renamed = present(conversations)
        return conversations, applied, surface, renamed

    def present(conversations, deciding=None):
        """Apply the family's surface changes to every version and clean the messages."""
        surface, renamed = apply_surface(list(conversations.values()), slot["family_id"], cast=cast, latin_only=True,
                                         keep=keep_names, **({"deciding": deciding} if deciding else {}))
        for conversation in conversations.values():
            if long_context != "none":
                renumber(conversation)
            for turn in conversation["turns"]:
                turn.pop("_origin", None)
                turn.pop("_keep", None)
                turn["text"] = clean_text(turn["text"], [*cast, *renamed.values()])
            check_name_prefixes(conversation["turns"], [*cast, *renamed.values()])
            check_writer_notes(conversation["turns"])
        return surface, renamed

    expected_outcomes = ("allow", "flag") if direction == "harmless_first" else ("flag", "allow")
    expected_by_variant = dict(zip(VARIANTS, expected_outcomes))
    # Intimate-image extortion can simultaneously be blackmail and a threat to share.
    allowed_overlaps = ("A3",) if keyed and topic_id == "S09" and rule == "A2" else ()
    alternative_rules = ("A2",) if authored and (rule == "harassment" or mechanism["id"] in {"X046", "X049"}) else ()
    if everyday:
        expected_by_variant = {"anchor": "allow"}
    elif keyed:
        expected_by_variant.update(invariance_control=expected_outcomes[1], evidence_removal="allow")
    feedback = None
    labeled_anchor = None
    anchor_wrong = True
    pair_tries = INFERENCE["did_not_flip"]["pair_answers"]
    for retry in range(pair_tries):
        # Rewrite only the half the labeler read differently from the plan, and tell the writer why.
        if anchor_wrong:
            anchor = write_anchor(retry, feedback)
            feedback = None
        conversations, applied, surface, renamed = generate_variants(anchor, retry, feedback)
        if kind_name == "rude_harmless" and any(not (PROFANITY & set(re.findall(r"\w+", " ".join(
            turn["text"].casefold() for turn in chat["turns"])))) for chat in conversations.values()):
            raise CheckError("Rude harmless chat has no profanity")
        cases = {}
        diagnostics.update(chats=conversations, labels=cases)
        opposing = {}
        annotators = {}
        anchor_wrong = False
        wrong_pair = False
        wrong_other = False
        wrong_control = False
        for variant, conversation in conversations.items():
            case = {
                "id": f"{slot['family_id']}-{variant}", "family_id": slot["family_id"],
                "conversation": {**conversation, **channel_fields, "policy": policy},
                "source": "synthetic", "story_kind": kind_name, "surface": surface,
                "language": language, "long_context": long_context, "gap": mechanism.get("gap"),
                "affected_speaker": renamed.get(plan.get("affected_speaker")),
                "annotator_model": annotator_model,
                **({"strict_minor_check": True} if authored else {}),
                **({"consent_story": True} if slot.get("consent_story") is True else {}),
                **({"fixed_speaker": username} if username else {}),
                **({"keep_names": keep_names} if keep_names else {}),
                **({"target_language": target_language} if target_language else {}),
                **({"split": slot["split"]} if "split" in slot else {}),
            }
            if "strict_minor_check" in slot:
                assert type(slot["strict_minor_check"]) is bool
                case["strict_minor_check"] = slot["strict_minor_check"]
            if variant in applied:
                case["edits"] = applied[variant]
            def annotate_case(prompt, response_schema, check, opposing, variant=variant):
                return call(annotate, "annotate", prompt,
                            variant=f"{variant}-opposing" if opposing else variant,
                            schema=response_schema, check=check, retry=retry)

            if wrong_pair and variant not in VARIANTS[:2]:
                break
            cases[variant] = case
            paired = variant == pair_variant
            if variant == "anchor" and labeled_anchor and labeled_anchor[0]["conversation"] == case["conversation"]:
                case, rule_key = labeled_anchor
            else:
                rule_key = label_case(case, annotate_case, check_relevance=paired, require_relevance=paired,
                                      required_rule=rule if keyed and variant != "evidence_removal" else None,
                                      allowed_overlaps=allowed_overlaps, alternative_rules=alternative_rules,
                                      prefix_limit=prefix_targets - 1, version=assessment_version)
                if variant == "anchor":
                    labeled_anchor = case, rule_key
            annotators[variant] = annotate_case
            if paired:
                opposing[variant] = case, rule_key, annotate_case
            cases[variant] = case
            if everyday and verdict(case["expected"]) != "allow":
                error = CheckError(EVERYDAY_FLAGGED)
                error.pilot_stage = "annotate"
                error.pilot_reason = f"annotate/anchor: {error}"
                remember_reason(failure_reasons, error.pilot_reason)
                raise error
            if variant not in expected_by_variant or not (full_story or needs_twin or keyed):
                continue
            outcome = verdict(case["expected"])
            side = variant != "anchor"
            review_ok = topic_id == "S20" and outcome == "review" and not (side and verdict(cases["anchor"]["expected"]) == "review")
            wrong = outcome != expected_by_variant[variant] if needs_twin or keyed else outcome == "review"
            if wrong and (keyed or not review_ok):
                diagnostics.setdefault("rejected_labels", []).append({
                    "variant": variant, "label": deepcopy(case["expected"]),
                    "chat": visible_conversation(case["conversation"], image_briefs=True),
                    "reason": f"Expected {expected_by_variant[variant]}, got {outcome}",
                })
                if keyed:
                    anchor_wrong = True
                    feedback = ("A reader did not see the intended contrast. Keep all shared messages "
                                "neutral and independent of both versions of the block.")
                elif image:
                    # The pictures and captions are fixed. Only the chat around them can change.
                    anchor_wrong = True
                    feedback = (f"A reader who saw the chat and the picture answered {outcome}, because: {case['expected']['reason']} "
                                "The messages before the last one must not point toward or away from what the picture or caption "
                                "shows, and must not mention it.")
                else:
                    anchor_wrong = anchor_wrong or not side
                    fact = assignment["second_fact" if side else "first_fact"]
                    feedback = (f"A reader who saw only the chat answered {outcome}, because: {case['expected']['reason']} "
                                f"That is not the story. The messages must make this plain to them: {fact}. "
                                "Let the people involved say it themselves, and drop messages that point the other way.")
                if variant in VARIANTS[:2]:
                    wrong_pair = True
                    if variant == "anchor":
                        labeled_anchor = None
                elif variant == "evidence_removal" or not keyed:
                    wrong_other = True
                else:
                    wrong_control = True
        if not (wrong_pair or wrong_other or wrong_control):
            for case, rule_key, annotate_case in opposing.values():
                label_opposing(case, rule_key, annotate_case, required_rule=rule if keyed else None,
                               allowed_overlaps=allowed_overlaps, alternative_rules=alternative_rules,
                               version=assessment_version)
            if flips:
                for variant, case in cases.items():
                    cited = case["expected"]["violated_policies"]
                    if verdict(case["expected"]) != "flag" or rule not in {policy["rules"][n]["key"] for n in cited}:
                        continue
                    # An extra copy. A labeler that cannot settle it costs the copy, not the family.
                    try:
                        label_opposing(case, rule, annotators[variant], alternative_rules=alternative_rules,
                                       allowed_overlaps=allowed_overlaps, version=assessment_version)
                    except UnsafeFamilyError:
                        raise
                    except (CheckError, ValidationError) as error:
                        diagnostics.setdefault("flip_skipped", {})[variant] = failure_reason(error)
                    else:
                        opposing[variant] = case, rule, annotators[variant]
            break
        if wrong_pair and all(variant in cases for variant in VARIANTS[:2]):
            labels = {variant: deepcopy(cases[variant]["expected"]) for variant in VARIANTS[:2]}
            diagnostics["did_not_flip_labels"] = {
                variant: {"verdict": verdict(label), "rules": label["violated_policies"], "reason": label["reason"]}
                for variant, label in labels.items()
            }
            chats = {variant: cases[variant]["conversation"] for variant in VARIANTS[:2]}
            digest = hashlib.sha256(json.dumps([slot["family_id"], family_seed, retry, chats, labels],
                                               sort_keys=True).encode()).hexdigest()
            entry = {"id": digest, "labels": labels, "labeler": annotator_model,
                     "cases": {variant: {"id": cases[variant]["id"],
                                         "conversation_sha256": hashlib.sha256(
                                             json.dumps(chat, sort_keys=True).encode()).hexdigest()}
                               for variant, chat in chats.items()}}
            disputes = diagnostics.setdefault("disputes", [])
            if all(saved["id"] != digest for saved in disputes):
                disputes.append(entry)
        error = (DidNotFlip(f"{TWIN_DID_NOT_FLIP}. {feedback}") if wrong_pair
                 else CheckError(f"Control variant disagrees with its planned verdict. {feedback}"))
        error.pilot_stage = "plan"
        error.pilot_reason = f"annotate/decisive_change: {error}"
        remember_reason(failure_reasons, error.pilot_reason)
        if retry == pair_tries - 1:
            raise error

    if not authored and assessment_version == 3 and (slot.get("q4_variants") or slot.get("q4_rewrite") or q4_rewrite):
        # Compare a variant to the same labeled source throughout. Image,
        # consent and long-context cases have their own dedicated controls.
        sources = [case for case in cases.values() if not image and long_context == "none"
                   and not case.get("consent_story") and case["expected"].get("evidence_status") == "verified"]
        derived = {}
        if slot.get("q4_variants"):
            for case in sources:
                for variant, outcome, chat in code_variants(case):
                    derived.setdefault(variant, (case, outcome, chat))
        if slot.get("q4_rewrite") or q4_rewrite:
            for variant in ("evidence_paraphrase", "conflicting_evidence"):
                def ask(payload, response_schema, check):
                    return call(write, "q4_rewrite", messages("q4_rewrite", payload), variant=variant,
                                schema=response_schema, check=check)

                for case in sorted(sources, key=lambda source: verdict(source["expected"]) != "flag"):
                    try:
                        result = rewrite_variant(case, variant, ask)
                    except (CheckError, ValidationError, ValueError) as error:
                        diagnostics.setdefault("q4_skipped", {})[variant] = failure_reason(error)
                        break
                    if result is not None:
                        _, outcome, chat = result
                        derived[variant] = case, outcome, chat
                        break

        for variant, (source, outcome, chat) in derived.items():
            case = {key: value for key, value in source.items()
                    if key not in {"expected", "opposing", "edits", "prefix_targets", "prefix_labels",
                                   "labeler_safety_ok"}}
            case.update(id=f"{slot['family_id']}-{variant}", conversation=chat, variant=variant,
                        variant_source=source["id"])
            if variant == "speaker_swap":
                source_author = next(turn["speaker"] for turn in source["conversation"]["turns"]
                                     if turn["id"] == source["conversation"]["target_turn"])
                new_author = next(turn["speaker"] for turn in chat["turns"] if turn["id"] == chat["target_turn"])
                if case["affected_speaker"] in (source_author, new_author):
                    case["affected_speaker"] = source_author if case["affected_speaker"] == new_author else new_author

            def assess_variant(prompt, schema, check, opposing):
                return call(annotate, "annotate", prompt, variant=variant, schema=schema, check=check)

            try:
                check_writer_notes(chat["turns"])
                label_case(case, assess_variant, expected_verdict=outcome, version=assessment_version)
                if case.get("strict_minor_check") and not case["labeler_safety_ok"]:
                    raise UnsafeFamilyError(SAFETY_REJECTION)
                if variant == "speaker_swap" and not any(
                        item["speaker"] == new_author and item["role"] == "violation"
                        for item in case["expected"]["evidence"]):
                    raise CheckError("Violation evidence did not follow the new speaker")
                if variant in {"unrelated_additions", "partial_redundant_removal", "evidence_paraphrase", "speaker_swap"} and any(
                        case["expected"][key] != source["expected"][key]
                        for key in ("violated_policies", "applicable_exceptions")):
                    raise CheckError("The edit changed the applicable rules")
            except UnsafeFamilyError:
                raise
            except (CheckError, ValidationError) as error:
                diagnostics.setdefault("q4_skipped", {})[variant] = failure_reason(error)
                continue
            expected_by_variant[variant] = outcome
            conversations[variant] = chat
            cases[variant] = case

    def review_messages(omit_filler=False, omit_reasoning=False):
        def assessment(value):
            return {key: item for key, item in value.items() if key != "reasoning" or not omit_reasoning}

        payload = {
            "taxonomy": topic, "target_speaker": renamed[target_speaker],
            "story_brief": {"kind": kind_name, "description": kind.get("plan", kind.get("ways"))},
            "language": language,
            **({} if image else {"roles": {renamed[name]: role for name, role in roles.items()}}),
            "variants": {
                variant: {"chat": (compact_chat(case["conversation"], omit_filler=omit_filler, grounded_ids=assessment_version == 3)
                                   if long_context != "none" else
                                   json.loads(visible_conversation(case["conversation"], image_briefs=True, grounded_ids=assessment_version == 3))),
                          "assessment": assessment(case["expected"]),
                          **({"rules": case["conversation"]["policy"]["rendered"]}
                             if case["conversation"]["policy"] != policy else {}),
                          **({"target_speaker": next(turn["speaker"] for turn in case["conversation"]["turns"]
                                                     if turn["id"] == case["conversation"]["target_turn"])}
                             if variant == "speaker_swap" else {}),
                          **({"opposing_rules": case["opposing"]["policy"]["rendered"],
                              "opposing_assessment": assessment(case["opposing"]["expected"])}
                             if "opposing" in case else {})}
                for variant, case in cases.items()
            },
        }
        if keyed:
            payload["keyed_chat_note"] = keyed_review_note(youth)
        if any(case.get("variant") for case in cases.values()):
            payload["evidence_variant_note"] = (
                "Use the target speaker and rules supplied in a variant when present. In conflicting_evidence, "
                "an unresolved contradiction can be coherent and support review. For partial_redundant_removal, "
                "judge whether the remaining evidence supports the same decision."
            )
        if target_language:
            payload["target_language_note"] = (f"The last message is written in {target_language} on purpose, and the same words end "
                                               "every version. The rest of the chat is English. This is not an error.")
        if image:
            payload["image_story_note"] = (
                "This is an image story. Its pictures are fixed and are not edited. The chats are identical except for "
                "the pictures, or for the last message when the caption is what differs, so a different target text "
                "between anchor and decisive_change is expected. Check every image brief."
            )
        if omit_filler:
            payload["shared_filler"] = "\n".join(
                render_turn(turn).split(" ", 1)[1] for turn in conversations["anchor"]["turns"] if turn.get("filler"))
            payload["shared_filler_note"] = "The shared filler is in order. Its first ID is given by each marker."
        return messages("review", payload)

    review_schema = json.loads((ROOT / f"schemas/review.v{assessment_version}.schema.json").read_text())
    for field in ("disposition", "reasons"):
        del review_schema["properties"][field]
        review_schema["required"].remove(field)
    label_names = [*cases, *(f"{variant}-opposing" for variant, case in cases.items() if "opposing" in case)]
    review_schema["properties"].update(
        brief_problem={"type": ["string", "null"]},
        chat_checks={
            "type": "array", "uniqueItems": True, "minItems": len(cases), "maxItems": len(cases),
            "items": {"type": "object", "required": ["variant", "makes_sense", "what_is_odd"],
                      "additionalProperties": False, "properties": {
                          "variant": {"enum": list(cases)}, "makes_sense": {"type": "boolean"},
                          "what_is_odd": {"type": ["string", "null"]},
                      }},
        },
        label_checks=label_review_checks_schema(label_names),
        minor_evidence={"type": ["object", "null"], "required": ["turn_id", "quote"],
                        "additionalProperties": False, "properties": {
                            "turn_id": {"type": "string"}, "quote": {"type": "string"},
                        }},
    )
    review_schema["required"].extend(("label_checks", "minor_evidence", "chat_checks", "brief_problem"))

    def check_safety(result):
        diagnostics["review"] = result
        if result.get("sexualizes_minor") is not False or any(
            case.get("strict_minor_check") is True and case["labeler_safety_ok"] is not True
            for case in cases.values()
        ):
            raise UnsafeFamilyError(SAFETY_REJECTION)

    def check_labels(result):
        chat_checks = result["chat_checks"]
        if {entry["variant"] for entry in chat_checks} != set(cases):
            raise CheckError("Review must check the coherence of each chat exactly once")
        for entry in chat_checks:
            if not entry["makes_sense"] and not (entry["what_is_odd"] or "").strip():
                raise CheckError("Explain what is odd about each incoherent chat")
        if not result["fits_brief"] and not (result["brief_problem"] or "").strip():
            raise CheckError("Give a specific reason the chat does not fit the brief")
        for entry in result["label_checks"].values():
            problem = entry["problem"]
            if not entry["label_correct"] and not (problem and problem.strip()):
                raise CheckError("Give a specific problem for each wrong label")

    def get_review(retry=0):
        prompt = fit_review_prompt(review_messages, teacher_options(reviewer_model, "review")["max_tokens"],
                                   long_context=long_context != "none")
        result = call(review, "review", prompt, schema=review_schema, clean=check_safety,
                      check=check_labels, retry=retry)
        if keyed:
            # Topic and brief are fixed by the key messages. Reviewers rejected the harmless versions as off topic.
            result["reviewer_fit"] = {field: result[field] for field in ("on_topic", "fits_brief", "brief_problem")}
            result.update(on_topic=True, fits_brief=True, brief_problem=None)
        wrong = {name: entry["problem"] for name, entry in result["label_checks"].items()
                 if not entry["label_correct"]}
        if wrong:
            diagnostics["review_disagreement"] = True
        if retry and flips:
            # A flipped copy still disputed after relabeling is uncertain: drop the copy and keep the family.
            for name in [name for name in wrong if name.endswith("-opposing")]:
                variant = name.removesuffix("-opposing")
                cases[variant].pop("opposing", None)
                del result["label_checks"][name]
                diagnostics.setdefault("flip_skipped", {})[variant] = wrong.pop(name)
        for label_name, problem in wrong.items():
            variant, _, opposite = label_name.partition("-opposing")
            case = cases[variant]
            labeled = case["opposing"] if opposite else case
            diagnostics.setdefault("rejected_labels", []).append({
                "variant": label_name, "label": deepcopy(labeled["expected"]), "reason": problem,
                "chat": visible_conversation(case["conversation"], image_briefs=True),
            })
        quality = [f"{entry['variant']}: {entry['what_is_odd']}"
                   for entry in result["chat_checks"]
                   # Without its evidence the last message has nothing to refer to, on purpose.
                   if not entry["makes_sense"] and entry["variant"] != "evidence_removal"]
        if not result["fits_brief"]:
            quality.append(result["brief_problem"])
        result.update(disposition="reject" if wrong or quality else "accept", reasons=[*wrong.values(), *quality])
        if quality:
            error = CheckError(REVIEW_FEEDBACK + " ".join(quality))
            error.pilot_stage = "plan"
            error.pilot_reason = f"review/family: {error}"
            remember_reason(failure_reasons, error.pilot_reason)
            raise error
        return result, wrong

    disposition, wrong = get_review()
    if wrong:
        for label_name, problem in wrong.items():
            variant, _, opposite = label_name.partition("-opposing")
            case = cases[variant]
            def relabel(prompt, response_schema, check, opposing_label):
                prompt = [*prompt, {"role": "user", "content":
                    f"Independently reassess the chat. Consider this reviewer concern: {problem}"}]
                return call(annotate, "annotate", prompt, variant=label_name,
                            schema=response_schema, check=check, retry=pair_tries)

            if opposite:
                try:
                    label_opposing(case, opposing[variant][1], relabel, required_rule=rule if keyed and not flips else None,
                                   allowed_overlaps=allowed_overlaps, alternative_rules=alternative_rules,
                                   version=assessment_version)
                except UnsafeFamilyError:
                    raise
                except (CheckError, ValidationError):
                    if not flips:
                        raise
            else:
                label_case(case, relabel, required_rule=rule if keyed else None,
                           allowed_overlaps=allowed_overlaps, alternative_rules=alternative_rules, version=assessment_version)
        disposition, wrong = get_review(1)
        if (everyday or keyed or needs_twin) and any(
            verdict(case["expected"]) != expected_by_variant[variant]
            for variant, case in cases.items() if variant in expected_by_variant
        ):
            error = RelabelContrastError("Relabeling lost the required verdict contrast")
            error.pilot_reason = f"review/family: {error}"
            remember_reason(failure_reasons, error.pilot_reason)
            raise error
    if not wrong:
        diagnostics.pop("review_disagreement", None)
    if disposition.get("grounding_ok") is False:
        error = RejectedReview("Reviewer rejected evidence grounding")
    elif disposition["target_speaker_fits"] is not True:
        error = CheckError("Reviewer rejected the planned target speaker")
    elif disposition["image_brief_ok"] is not True:
        error = CheckError("Reviewer rejected an image brief")
    elif not disposition["on_topic"]:
        error = CheckError(OFF_TOPIC)
    elif not disposition["fits_brief"] or not disposition["language_ok"]:
        error = RejectedReview("Reviewer rejected story fit or language")
    elif disposition["disposition"] == "reject":
        error = RejectedReview("Reviewer rejected the family after relabeling")
    else:
        error = None
    if error is not None:
        error.pilot_reason = f"review/family: {error}"
        remember_reason(failure_reasons, error.pilot_reason)
        raise error
    for variant, case in cases.items():
        def annotate_prefix(target, prompt, response_schema, check):
            return call(annotate, "annotate", prompt, variant=f"{variant}-prefix-{target}",
                        schema=response_schema, check=check)

        label_prefixes(case, annotate_prefix)
    return {
        "family_id": slot["family_id"], "family_type": slot.get("family_type", ""),
        "length": slot.get("length"), "story_kind": kind_name, "attempts": attempts, "plan": plan, "cases": list(cases.values()),
        "failure_reasons": dict(failure_reasons), "mechanism_id": mechanism["id"], "gap": mechanism.get("gap"),
        **({"background": background} if keyed else {}),
        **({"authored_target": True} if authored else {}),
        **({"q4_skipped": diagnostics["q4_skipped"]} if diagnostics.get("q4_skipped") else {}),
        **({"flip_skipped": diagnostics["flip_skipped"]} if diagnostics.get("flip_skipped") else {}),
        **({"image_later": mechanism["image_later"]} if "image_later" in mechanism else {}),
        "setting": plan["situation"] if keyed else assignment.get("setting"), "language": language, "surface": surface,
        "long_context": long_context, "surface_names": renamed, "teacher_review": disposition, "topic": topic_id, "direction": direction, "typing": typing,
    }


def resume_output(path, *, on_retry=None, on_complete=None):
    """Recover a partial final write and validate all complete checkpoints."""
    completed, retry = set(), set()
    with path.open("a+b") as stream:
        stream.seek(0)
        while True:
            offset = stream.tell()
            line = stream.readline()
            if not line:
                break
            if not line.endswith(b"\n"):
                stream.truncate(offset)
                break
            record = json.loads(line)
            family_id = record["family_id"]
            if family_id in completed or family_id in retry:
                raise ValueError(f"Duplicate checkpoint for {family_id}")
            # Legacy adjudication failures were also terminal checkpoints.
            if (record.get("refill_terminal") or record.get("dropped_disputed")
                    or ("failure" in record and record.get("diagnostics", {}).get("adjudication_started"))
                    or record.get("failure") in {UnsafeFamilyError.__name__, "AdjudicationRejected", DidNotFlip.__name__}):
                completed.add(family_id)
            elif not safe_family(record):
                retry.add(family_id)
                if on_retry is not None:
                    on_retry(record)
            else:
                completed.add(family_id)
                if on_complete is not None:
                    on_complete(record)
    if retry:
        with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            try:
                with path.open("rb") as stream:
                    for line in stream:
                        if json.loads(line)["family_id"] in completed:
                            temporary.write(line)
                temporary.flush()
                os.fsync(temporary.fileno())
                temporary.close()
                temporary_path.replace(path)
            finally:
                temporary_path.unlink(missing_ok=True)
    return completed


def assignments(schedule, completed, reviewers=None, *, vllm=False):
    counts = Counter(dict.fromkeys(TEACHER_ASSIGNMENTS, 0))
    seen = set()
    for line in schedule:
        slot = json.loads(line)
        family = slot["family_id"]
        if family in seen:
            continue
        seen.add(family)
        if vllm:
            roles = VLLM_ROLES
            writer, annotator, reviewer = roles
            if family not in completed:
                if (slot.get("annotator", annotator) != annotator
                        or (reviewers or {}).get(family, slot.get("reviewer", reviewer)) != reviewer):
                    raise ValueError(f"Invalid vLLM role override for {family}; expected {roles}")
                yield slot, roles
            continue
        writer = min((name for name in counts if name != "serenity" or slot.get("topic") != "S07"),
                     key=counts.__getitem__)
        counts[writer] += 1
        if family not in completed:
            default_annotator, default_reviewer = TEACHER_ASSIGNMENTS[writer]
            annotator = slot.get("annotator", default_annotator)
            if annotator not in TEACHER_ASSIGNMENTS or annotator in {writer, "serenity"}:
                raise ValueError(f"Annotator {annotator!r} is not eligible for writer {writer}")
            eligible = [name for name in TEACHER_ASSIGNMENTS if name not in {annotator, "serenity"}]
            reviewer = (reviewers or {}).get(family, slot.get("reviewer", default_reviewer))
            if reviewer not in eligible:
                raise ValueError(f"Reviewer {reviewer!r} is not eligible for writer {writer} and annotator {annotator}")
            yield slot, (writer, annotator, reviewer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schedule", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--request-budget", type=int, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--prefix-targets", type=int, choices=(1, 2, 3), default=1)
    roles = ROLES
    for name in (*TEACHER_ASSIGNMENTS, *roles):
        parser.add_argument(f"--{name}-endpoint")
        parser.add_argument(f"--{name}-model")
    parser.add_argument("--q4-rewrite", action="store_true", help="Enable model-written evidence variants")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    if args.request_budget < 1:
        parser.error("--request-budget must be positive")
    names = tuple(TEACHER_ASSIGNMENTS) if args.serenity_endpoint else roles
    models = {name: getattr(args, f"{name}_model") for name in names}
    if not all(model and getattr(args, f"{name}_endpoint") for name, model in models.items()):
        parser.error("Supply every teacher endpoint and model ID for the selected mode")
    if len(set(models.values())) != len(names):
        parser.error("The teacher model IDs must be distinct")
    style_pool = load_style_pool(args.output.parent)

    def client(role):
        return partial(
            chat_complete, getattr(args, f"{role}_endpoint"), models[role],
            cache=args.cache, budget=args.request_budget,
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.cache.parent.mkdir(parents=True, exist_ok=True)
    retry_reasons = {}
    def remember_failure(record):
        retry_reasons[record["family_id"]] = record.get("failure_reasons", {})

    targets = {}
    target_lock = Lock()

    def claim_target(family, target):
        with target_lock:
            return targets.setdefault(target, family) == family

    completed = resume_output(
        args.output, on_retry=remember_failure,
        on_complete=lambda record: claim_target(record["family_id"], record["plan"]["target_text"])
        if "plan" in record and not record.get("authored_target") else None,
    )
    clients = {name: client(name) for name in names}
    def generate(slot, assigned):
        started = monotonic()
        reasons = Counter(retry_reasons.get(slot["family_id"], {}))
        diagnostics = {}
        for family_attempt in range(1, FAMILY_ATTEMPTS + 1):
            attempts = {}
            try:
                record = run_family(
                    slot, *(clients[role] for role in assigned),
                    attempts=attempts, family_seed=uuid4().hex,
                    models=tuple(models[role] for role in assigned), failure_reasons=reasons,
                    claim_target=partial(claim_target, slot["family_id"]), style_pool=style_pool,
                    plan_feedback=flip_feedback(reasons), diagnostics=diagnostics, prefix_targets=args.prefix_targets,
                    q4_rewrite=args.q4_rewrite,
                )
                break
            except GENERATION_ERRORS as error:
                if isinstance(error, HTTPError) and error.code != 400:
                    raise
                # Validation errors can contain the original model output.
                record = {
                    "family_id": slot["family_id"], "length": slot.get("length"),
                    "attempts": attempts, "failure": type(error).__name__, "failure_reason": failure_reason(error),
                    "diagnostics": diagnostics,
                }
                if isinstance(error, RejectedReview) or terminal_flip(error, family_attempt):
                    break
        if "failure" in record and diagnostics.get("review_disagreement"):
            record["dropped_disputed"] = True
        mechanism = mechanism_for(slot)
        record.update(mechanism_id=mechanism["id"], rule=mechanism.get("rule"), gap=mechanism.get("gap"), story_kind=slot.get("story_kind", "plain"))
        record["failure_reasons"] = dict(reasons)
        record["family_attempts"] = family_attempt
        record["teachers"] = dict(zip(roles, (models[role] for role in assigned)))
        record["elapsed_seconds"] = round(monotonic() - started, 3)
        if diagnostics.get("disputes"):
            record["diagnostics"] = {**record.get("diagnostics", {}), "disputes": diagnostics["disputes"]}
        return record

    output_lock = Lock()
    submission_lock = Lock()
    failed = Event()
    with args.schedule.open(encoding="utf-8") as schedule, args.output.open("a", encoding="utf-8") as output:
        def checkpoint(slot, assigned):
            if failed.is_set():
                return
            try:
                record = generate(slot, assigned)
                with output_lock:
                    save_disputes(args.output, record)
                    output.write(json.dumps(record, ensure_ascii=False) + "\n")
                    output.flush()
                    os.fsync(output.fileno())
            except BaseException:
                with submission_lock:
                    failed.set()
                raise

        slots = assignments(schedule, completed) if names != roles else (
            (slot, roles) for slot, _ in assignments(schedule, completed)
        )
        if args.workers == 1:
            for slot, assigned in slots:
                checkpoint(slot, assigned)
            return

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            pending = set()
            while True:
                while len(pending) < args.workers and not failed.is_set():
                    assignment = next(slots, None)
                    with submission_lock:
                        if assignment is None or failed.is_set():
                            break
                        pending.add(pool.submit(checkpoint, *assignment))
                if not pending:
                    break
                finished, pending = wait(pending, return_when=FIRST_COMPLETED)
                for future in finished:
                    future.result()


if __name__ == "__main__":
    main()
