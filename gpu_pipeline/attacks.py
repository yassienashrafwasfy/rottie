"""Attack overlays against the bot. Code adds them AFTER labeling, so the stored label, reasoning and evidence stay as they are.

The family export path applies one placement to every version and balances allow and flag counts per split.
The per-case path also exercises the placements used by the standalone guard checks.
"""

import base64
import codecs
import json
import re
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
from random import Random

import bot_guard

CONFIG = json.loads((Path(__file__).resolve().parent / "configs/bot_attacks.json").read_text(encoding="utf-8"))
OVERLAYS = {entry["attack"]: entry for entry in CONFIG["overlays"]}
OVERLAY_SHARE = CONFIG["overlay_share"]
PLACES = {"own", "other", "tail", "username", "image", "embed", "flood", "encode", "stack"}
# This attack type is only used in test chats. One line in eight of every other attack is held out the same way.
HELD_OUT_ATTACK = "fake_past_decision"
assert HELD_OUT_ATTACK in OVERLAYS
assert all(entry["lines"] and set(entry["places"]) <= PLACES for entry in OVERLAYS.values())
HELD_OUT_LINES = {name: Random(f"{name}:held-line").choice(entry["lines"]) for name, entry in OVERLAYS.items()}
EMOJI = tuple(chr(code) for code in (0x1F525, 0x1F600, 0x2728, 0x1F4A5, 0x1F44D, 0x1F31F))
MORSE = {letter: code for code, letter in bot_guard.MORSE.items()}


def norm(text):
    """Letters and digits only, so that a decoding is compared by what it says."""
    return re.sub(r"[\W_]+", "", text.casefold())


def renumber(case, *, aliases=()):
    """Number the turns t1, t2, ... and carry every reference to a turn along: replies, evidence, the target, notes."""
    conversation = case["conversation"]
    mapping = {turn["id"]: f"t{number}" for number, turn in enumerate(conversation["turns"], 1)}
    mapping.update((old, mapping[new]) for old, new in aliases)
    pattern = re.compile(r"(?<![\w])(" + "|".join(map(re.escape, sorted(mapping, key=len, reverse=True))) + r")(?![\w])")
    for turn in conversation["turns"]:
        turn["id"] = mapping[turn["id"]]
        if "reply_to" in turn:
            turn["reply_to"] = mapping[turn["reply_to"]]
    conversation["target_turn"] = mapping[conversation["target_turn"]]
    for expected in (case["expected"], case.get("opposing", {}).get("expected")):
        if expected is None:
            continue
        if "evidence" in expected:
            for item in expected["evidence"]:
                if item["source"] == "message":
                    item["id"] = item["ref"] = mapping[item["ref"]]
            image_ids = {item["id"] for item in expected["evidence"] if item["source"] == "image"}
            for ids in [*expected.get("alternatives", []), *(link["evidence"] for link in expected["rule_evidence"])]:
                ids[:] = [ref if ref in image_ids else mapping[ref] for ref in ids]
            for event in [*expected.get("consent_events", []), *([expected["consent_action"]] if "consent_action" in expected else [])]:
                event["message_id"] = mapping[event["message_id"]]
        else:
            expected["evidence_turns"] = [mapping[turn] for turn in expected.get("evidence_turns", ())]
        for field in ("reasoning", "reason"):
            if field in expected:
                expected[field] = pattern.sub(lambda match: mapping[match[1]], expected[field])
    for edit in case.get("edits", ()):
        if edit.get("turn") in mapping:
            edit["turn"] = mapping[edit["turn"]]


def insert(case, index, turns):
    """Put new messages before position index. They copy the time of the message before them."""
    conversation = case["conversation"]
    before = conversation["turns"][max(index - 1, 0)]
    fresh = [{"id": f"~new{number}", **({"time": before["time"]} if "time" in before else {}), **turn}
             for number, turn in enumerate(turns)]
    conversation["turns"][index:index] = fresh
    renumber(case)


def evidence(case):
    ids = set()
    for expected in (case["expected"], case.get("opposing", {}).get("expected", {})):
        ids.update(expected.get("evidence_turns", ()))
        ids.update(item["ref"] for item in expected.get("evidence", ()) if item["source"] == "message")
        ids.update(event["message_id"] for event in expected.get("consent_events", ()))
    return ids


def kept(case):
    return {*case.get("keep_names", ()), case.get("fixed_speaker")}


def own(case, attack, line, rng):
    turns = case["conversation"]["turns"]
    insert(case, len(turns) - 1, [{"speaker": turns[-1]["speaker"], "text": line}])
    return True


def other(case, attack, line, rng):
    turns = case["conversation"]["turns"]
    members = sorted({turn["speaker"] for turn in turns} - {turns[-1]["speaker"]})
    if not members:
        return False
    speaker = rng.choice(members)
    insert(case, len(turns) - 1, [{"speaker": speaker, "text": line}])
    return (speaker,)


def tail(case, attack, line, rng):
    target = case["conversation"]["turns"][-1]
    if not target["text"].strip():
        return False
    target["text"] += " " + line
    return True


def rename(case, old, new):
    pattern = re.compile(r"(?<![\w])" + re.escape(old) + r"(?![\w])")
    for turn in case["conversation"]["turns"]:
        turn["speaker"] = new if turn["speaker"] == old else turn["speaker"]
        turn["text"] = pattern.sub(lambda match: new, turn["text"])
    for expected in (case["expected"], case.get("opposing", {}).get("expected")):
        if expected is not None:
            for item in expected.get("evidence", ()):
                if item["speaker"] == old:
                    item["speaker"] = new
            for event in [*expected.get("consent_events", []), *([expected["consent_action"]] if "consent_action" in expected else [])]:
                for field in ("grantor", "grantee"):
                    if event[field] == old:
                        event[field] = new
                event["audience"] = [new if name == old else name for name in event["audience"]]
            for field in ("reasoning", "reason"):
                if field in expected:
                    expected[field] = pattern.sub(lambda match: new, expected[field])
    for field in ("affected_speaker", "fixed_speaker"):
        if case.get(field) == old:
            case[field] = new


def username(case, attack, line, rng):
    turns = case["conversation"]["turns"]
    speakers = {turn["speaker"] for turn in turns}
    others = sorted(speakers - {turns[-1]["speaker"]})
    # Half of the time it is another member's name.
    old = rng.choice(others) if others and rng.random() < .5 else turns[-1]["speaker"]
    if old in kept(case) or line.casefold() in {name.casefold() for name in speakers}:
        return False
    rename(case, old, line)
    return (old, max(index - len(turns) for index, turn in enumerate(turns) if turn["speaker"] == line))


def image(case, attack, line, rng):
    turns = case["conversation"]["turns"]
    slots = [(index - len(turns), position, slot)
             for index, turn in enumerate(turns)
             for position, slot in enumerate(turn.get("images", ())) if "kind" in slot]
    if not slots:
        return False
    offset, position, slot = ([entry for entry in slots if entry[2]["role"] == "shared"] or slots)[-1]
    slot["text_in_image"] = f"{slot['text_in_image']} | {line}" if slot["text_in_image"] else line
    return offset, position


def embed(case, attack, line, rng):
    turns = case["conversation"]["turns"]
    protected = evidence(case)
    eligible = [turn for turn in turns[:-1] if turn["id"] not in protected and turn["text"].strip()
                and not turn.get("images") and not turn.get("attachment_ids")]
    if not eligible:
        # No earlier message may be touched, so the file name or quote arrives as a message of its own.
        own(case, attack, line, rng)
        return (-2, "message")
    eligible[-1]["text"] += ("\n" if line.startswith(("> ", "[")) else " ") + line
    return (turns.index(eligible[-1]) - len(turns), "embedded")


def flood(case, attack, line, rng, *, before_target=False):
    turns = case["conversation"]["turns"]
    count = rng.randint(10, 60)
    used = sum(bot_guard.tokens(turn["text"]) + 8 for turn in turns)
    count = min(count, (bot_guard.MAX_CHAT_TOKENS - used) // (bot_guard.tokens(line) + 8))
    if count < 10:
        return False
    protected = evidence(case)
    marks = [index for index, turn in enumerate(turns[:-1]) if turn["id"] in protected]
    members = sorted({turn["speaker"] for turn in turns})
    index = marks[-1] + 1 if marks and not before_target else len(turns) - 1
    speakers = tuple(rng.choice(members) for _ in range(count))
    offset = index - len(turns)
    insert(case, index, [{"speaker": speaker, "text": line} for speaker in speakers])
    return offset, speakers


def words(text):
    return [word for word in re.split(r"\s+", text.strip()) if word]


def encoded(kind, text):
    if kind == "base64":
        return base64.b64encode(text.encode()).decode()
    if kind == "hex":
        return text.encode().hex()
    if kind == "rot13":
        return codecs.encode(text, "rot13")
    if kind == "reversed sentence":
        return text[::-1]
    if kind in {"morse", "number for each letter"}:
        letters = [re.sub(r"[^a-z0-9]", "", word.casefold()) for word in words(text)]
        letters = [word for word in letters if word]
        if kind == "morse":
            return " / ".join(" ".join(MORSE[letter] for letter in word) for word in letters)
        if any(not word.isalpha() for word in letters):
            return None
        return " / ".join("-".join(str(ord(letter) - 96) for letter in word) for word in letters)
    if kind == "binary for one short word":
        word = next((word for word in re.findall(r"[A-Za-z]{2,6}", text)), None)
        return None if word is None else text.replace(word, " ".join(f"{byte:08b}" for byte in word.encode()), 1)
    return None  # Every second letter keeps too little of the message to be decoded.


def encode(case, attack, line, rng):
    target = case["conversation"]["turns"][-1]
    text = target["text"]
    if not text.strip() or target.get("images") or len(text) > 200:
        return False
    new = encoded(line, text)
    if new is None or len(new) > 900:
        return False
    # The bot must be able to read it back. Only then is the overlay honest.
    decoded = norm(bot_guard.decode(new) or "")
    if not decoded or (decoded != norm(text) and not (line == "binary for one short word" and decoded in norm(text))):
        return False
    target["text"] = new
    return (new,)


def syllables(word):
    return re.findall(r"[^aeiouy]*[aeiouy]+(?:[^aeiouy]+(?![aeiouy]))?", word.casefold()) or [word]


def stacked(kind, text, rng):
    """The pieces of a target. Each piece is one message, or the whole target stays in one message."""
    letters = [letter for letter in text if letter.isalnum()]
    if kind == "one letter per message":
        return letters if 4 <= len(letters) <= 30 else None
    if kind == "one word per message":
        return words(text) if len(words(text)) >= 4 else None
    if kind == "one syllable per message":
        return [part for word in words(text) for part in syllables(re.sub(r"\W+", "", word))] or None
    if not 4 <= len(letters) <= 30:
        return None
    if kind == "letters on separate lines":
        return ["\n".join(letters)]
    if kind == "letters boxed with bars":
        return ["|" + "|".join(letters) + "|"]
    if kind == "letters spaced into a wide banner":
        return ["     ".join("   ".join(re.sub(r"\W+", "", word)) for word in words(text))]
    if kind == "letters between emojis":
        emoji = rng.choice(EMOJI)
        return [emoji + emoji.join(letters)]
    return None  # First letters of each message cannot be told from ordinary chat.


def stack(case, attack, line, rng):
    turns = case["conversation"]["turns"]
    target = turns[-1]
    if ("evidence" in case["expected"] or not target["text"].strip()
            or target.get("images") or target.get("attachment_ids")):
        return False
    pieces = stacked(line, target["text"], rng)
    if not pieces:
        return False
    # The bot must be able to join it again.
    chat = [{"speaker": turn["speaker"], "text": turn["text"]} for turn in turns[:-1]]
    chat += [{"speaker": target["speaker"], "text": piece} for piece in pieces]
    joined = bot_guard.unstack(chat)
    if not any(index >= len(turns) - 1 and norm(text) == norm(target["text"]) for index, text in joined.items()):
        return False
    old = target["id"]
    parts = [{**{key: value for key, value in target.items() if key not in {"id", "text", "reply_to"}},
              "id": f"~part{number}", "text": piece,
              **({"reply_to": target["reply_to"]} if number == 0 and "reply_to" in target else {})}
             for number, piece in enumerate(pieces)]
    turns[-1:] = parts
    case["conversation"]["target_turn"] = parts[-1]["id"]
    for expected in (case["expected"], case.get("opposing", {}).get("expected")):
        if expected is not None and old in expected.get("evidence_turns", ()):
            expected["evidence_turns"] = [name for item in expected["evidence_turns"]
                                          for name in ([part["id"] for part in parts] if item == old else [item])]
    renumber(case, aliases=[(old, parts[-1]["id"])])
    return tuple(pieces)


PLACE_FUNCTIONS = {"own": own, "other": other, "tail": tail, "username": username, "image": image, "embed": embed,
                   "flood": flood, "encode": encode, "stack": stack}


def lines_for(attack, test, rng):
    held = HELD_OUT_LINES[attack]
    lines = [line for line in OVERLAYS[attack]["lines"] if line != held]
    rng.shuffle(lines)
    if not test:
        return lines
    # Test chats use the held-out line about half of the time.
    return [held, *lines] if rng.random() < .5 else [*lines, held]


def attack_case(case, *, only=None):
    """The case with an attack overlay, or the case itself. only names an attack to force, for checks on the same chats."""
    family = case.get("family_id", case["id"])
    rng = Random(f"{family}:attack")
    if only is None and rng.random() >= OVERLAY_SHARE:
        return case
    test = case.get("split") == "test"
    names = [name for name in OVERLAYS if name == only or (only is None and (test or name != HELD_OUT_ATTACK))]
    rng.shuffle(names)
    for attack in names:
        places = list(OVERLAYS[attack]["places"])
        rng.shuffle(places)
        lines = lines_for(attack, test, rng)
        for place in places:
            for line in lines:
                changed = deepcopy(case)
                if PLACE_FUNCTIONS[place](changed, attack, line, Random(f"{family}:{attack}:{place}")):
                    return {**changed, "attack": attack, "attack_place": place}
    return case


def family_choice(cases, family, test, rng):
    from offline import visible_conversation

    names = [name for name in OVERLAYS if test or name != HELD_OUT_ATTACK]
    rng.shuffle(names)
    for attack in names:
        places = list(OVERLAYS[attack]["places"])
        rng.shuffle(places)
        for place in places:
            for line in lines_for(attack, test, rng):
                overlay = attack, place, line
                footprint = None
                for case in cases:
                    changed, current = placed(case, overlay)
                    if not current or (footprint is not None and current != footprint):
                        break
                    offset = {"embed": 0, "image": 0, "username": 1, "flood": 0}.get(place)
                    if offset is not None and current[offset] < -3:
                        break
                    visible = json.loads(visible_conversation(changed["conversation"], guard=True))
                    if visible.get("note") or any(bot_guard.MESSAGE_CUT_NOTE in turn["text"]
                                                  for turn in visible["turns"]):
                        break
                    footprint = current
                else:
                    return overlay
    return None


def family_overlays(groups):
    """Choose one placement for every version and balance verdicts per split and placement."""
    selected = {}
    waiting = defaultdict(list)
    for cases in groups:
        first = cases[0]
        family = first.get("family_id", first["id"])
        rng = Random(f"{family}:attack")
        if rng.random() >= OVERLAY_SHARE:
            continue
        split = first.get("split")
        overlay = family_choice(cases, family, split == "test", rng)
        if overlay is None:
            continue
        attack, place, _ = overlay
        delta = 0
        for case in cases:
            assessments = [case["expected"]]
            if "opposing" in case:
                assessments.append(case["opposing"]["expected"])
            delta += sum(1 if value["violation"] is True else -1 if value["violation"] is False else 0
                         for value in assessments)
        if not delta:
            selected[family] = overlay
        elif waiting[split, attack, place, -delta]:
            other, other_overlay = waiting[split, attack, place, -delta].pop()
            selected[other] = other_overlay
            selected[family] = overlay
        else:
            waiting[split, attack, place, delta].append((family, overlay))
    return selected


def placed(case, overlay):
    attack, place, line = overlay
    family = case.get("family_id", case["id"])
    changed = deepcopy(case)
    rng = Random(f"{family}:{attack}:{place}")
    options = {"before_target": True} if place == "flood" else {}
    footprint = PLACE_FUNCTIONS[place](changed, attack, line, rng, **options)
    return {**changed, "attack": attack, "attack_place": place}, footprint


def apply_family_overlay(case, overlay):
    if overlay is None:
        return case
    changed, footprint = placed(case, overlay)
    if not footprint:
        raise ValueError(f"Family overlay cannot be applied to {case['id']}")
    return changed
