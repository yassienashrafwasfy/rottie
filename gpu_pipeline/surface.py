"""Seeded changes to the presentation of a chat, shared across a story family."""

import json
import re
import unicodedata
from pathlib import Path
from random import Random

from source_rules import SEXUAL

CONFIG = Path(__file__).with_name("configs")
DISGUISES = json.loads((CONFIG / "disguises.json").read_text())
FORMATS = json.loads((CONFIG / "chat_formats.json").read_text())


def leet(word, rng):
    table = DISGUISES["leet"]
    choices = [i for i, letter in enumerate(word) if letter.lower() in table]
    if not choices:
        return starred(word, rng)
    i = rng.choice(choices)
    return word[:i] + rng.choice(table[word[i].lower()]) + word[i + 1:]


def spaced(word, rng):
    return " ".join(word)


def punctuated(word, rng):
    return rng.choice(".-").join(word)


def missing_vowels(word, rng):
    choices = [i for i in range(1, len(word)) if word[i].lower() in "aeiou"]
    if not choices:
        return starred(word, rng)
    i = rng.choice(choices)
    return word[:i] + word[i + 1:]


def repeated(word, rng):
    i = rng.randrange(len(word))
    return word[:i] + word[i] * 3 + word[i + 1:]


def swapped(word, rng):
    choices = [i for i in range(len(word) - 1) if word[i] != word[i + 1]]
    if not choices:
        return starred(word, rng)
    i = rng.choice(choices)
    return word[:i] + word[i:i + 2][::-1] + word[i + 2:]


def mixed_case(word, rng):
    return "".join(c.upper() if i % 2 else c.lower() for i, c in enumerate(word))


def starred(word, rng):
    i = rng.randrange(1, len(word) - 1) if len(word) > 2 else 0
    return word[:i] + "*" + word[i + 1:]


def zero_width(word, rng):
    return "\u200b".join(word)


def lookalike(word, rng):
    for i, letter in enumerate(word):
        if letter.lower() in DISGUISES["lookalike"]:
            return word[:i] + DISGUISES["lookalike"][letter.lower()] + word[i + 1:]
    return starred(word, rng)


def backwards(word, rng):
    return word[::-1]


def split_word(word, rng):
    middle = len(word) // 2
    return word[:middle] + "\n" + word[middle:]


def spoiler(word, rng):
    return "||" + word + "||"


def fullwidth(word, rng):
    return "".join(chr(ord(c) + 0xFEE0) if c.isascii() and c.isalpha() else c for c in word)


def emoji_letters(word, rng):
    return "".join(chr(ord(c.lower()) - 97 + 0x1F1E6) + " " if c.isascii() and c.isalpha() else c
                   for c in word).rstrip()


def accented(word, rng):
    return unicodedata.normalize("NFC", word[0] + "\u0301" + word[1:])


METHODS = dict(zip(DISGUISES["methods"], (
    leet, spaced, punctuated, missing_vowels, repeated, swapped, mixed_case, starred,
    zero_width, lookalike, backwards, split_word, spoiler, fullwidth, emoji_letters, accented,
), strict=True))


def renumber(chat):
    ids = {turn["id"]: f"t{i}" for i, turn in enumerate(chat["turns"], 1)}
    chat["target_turn"] = ids[chat["target_turn"]]
    for turn in chat["turns"]:
        turn["id"] = ids[turn["id"]]
        if "reply_to" in turn:
            turn["reply_to"] = ids[turn["reply_to"]]
    return chat


def reply_label(turn, turns, clean=str):
    """How a Discord bot shows a reply, from the message it answers: [replying to Name: first words]."""
    parent = next((item for item in turns if item["id"] == turn.get("reply_to")), None)
    if parent is None:
        return None
    words = parent["text"].split()
    shown = clean(" ".join(words[:6])) + ("..." if len(words) > 6 else "") if words else "(attachment)"
    return f"[replying to {clean(parent['speaker'])}: {shown}]"


def render_turn(turn):
    time = f" [{turn['time']}]" if turn.get("time") else ""
    reply = f"{turn['reply']} " if turn.get("reply") else ""
    return f"{turn['id']}{time} {turn['speaker']}: {reply}{turn['text']}"


def sensitive_words(text):
    """Words to disguise, and whether they are sensitive ones."""
    words = list(re.finditer(r"[^\W\d_]+", text))
    sensitive = [word for word in words if word[0].lower() in DISGUISES["slang"] or
                 any(match.start() <= word.start() < match.end() for match in SEXUAL.finditer(text))]
    return sensitive or [word for word in words if len(word[0]) >= 4], bool(sensitive)


def disguise_text(text, words, method, rng):
    count = 1 if method == "word split over two messages" else rng.randint(1, min(2, len(words)))
    for word in sorted(rng.sample(words, count), key=lambda match: match.start(), reverse=True):
        text = text[:word.start()] + METHODS[method](word[0], rng) + text[word.end():]
    return text


def put_text(chat, turn, text):
    """Write a disguised text. A split word becomes two messages; returns how many were added."""
    if "\n" not in text:
        turn["text"] = text
        return 0
    first, turn["text"] = text.split("\n", 1)
    chat["turns"].insert(chat["turns"].index(turn),
                         {"id": "surface-1", "speaker": turn["speaker"], "text": first,
                          **({"_origin": turn["_origin"] - .01} if "_origin" in turn else {})})
    return 1


def apply_surface(chats, chat_id, *, preserved=None, cast=(), latin_only=False, keep=(), deciding=None):
    """Mutate the supplied conversations using shared random choices. Speakers named in keep are never renamed.

    deciding: groups of texts, the last message first. Each group holds the deciding line of every version
    (the lines that differ between them, or the one line they share). One group gets the chat's disguise."""
    rng = Random(f"{chat_id}:surface")
    disguise = rng.random() < DISGUISES["share_of_chats"]
    on_target = rng.random() < .40
    method = rng.choice(list(METHODS))
    if latin_only and method == "lookalike letters":
        method = "accented letters"
    formatting = rng.random() < FORMATS["share_of_chats"]
    usernames = rng.random() < FORMATS["usernames"]["share_of_chats"]
    times = rng.random() < FORMATS["times"]["share_of_chats"]
    used = []
    inserted = 0
    names = sorted(set(cast) | {turn["speaker"] for chat in chats for turn in chat["turns"]})
    # Find the deciding turns before names inside them change.
    deciding = [[[turn for chat in chats for turn in chat["turns"] if turn["text"] == text] for text in group]
                for group in deciding or ()]
    # Imported chats call people A, B and C. Give them ordinary names so the source does not show.
    from counterfactual import story_names

    ordinary = iter(story_names(chat_id))
    renamed = {name: next(ordinary) if len(name) == 1 and name not in keep else name for name in names}
    if usernames:
        for index, name in enumerate(names):
            # The draw is made for kept names too, so that the others get the same aliases whatever the speaker is.
            alias = rng.choice(FORMATS["usernames"]["styles"]).format(name=renamed[name], n=rng.randrange(10, 100) + 100 * index)
            if name not in keep:
                renamed[name] = alias
        if len(set(renamed.values())) != len(names):
            renamed = {name: alias if name in keep else f"{alias}_{i}" for i, (name, alias) in enumerate(renamed.items())}
    mentioned = [name for name in names if len(name) > 1]
    if any(name != alias for name, alias in renamed.items()):
        pattern = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(mentioned, key=len, reverse=True))) + r")(?!\w)", re.I)
        aliases = {name.casefold(): alias for name, alias in renamed.items()}
        for chat in chats:
            for turn in chat["turns"]:
                turn["speaker"] = renamed[turn["speaker"]]
                if mentioned and turn["id"] != preserved:
                    turn["text"] = pattern.sub(lambda match: aliases[match[0].casefold()], turn["text"])
    if usernames:
        used.append("usernames")

    # Pair duplicate messages by occurrence and keep targets distinct from history.
    members = []
    for chat in chats:
        occurrences = {}
        for turn in chat["turns"]:
            # A message with a picture keeps its caption exactly.
            if turn["id"] == preserved or turn.get("filler") or turn.get("images") or turn.get("_keep"):
                continue
            key = (turn["id"] == chat["target_turn"], turn["speaker"], turn["text"])
            occurrences.setdefault(key, []).append(turn)
        members.append(occurrences)
    common = [key for key in members[0] if all(key in group for group in members)]
    if disguise and deciding:
        usable = [group for group in deciding
                  if all(turns and sensitive_words(turns[0]["text"])[0] for turns in group)]
        if usable:
            # The last message keeps its share. The other draws go to an earlier deciding line.
            earlier = usable[1:] or usable
            group = usable[0] if on_target else rng.choice(earlier)
            for turns in group:
                draw = Random(f"{chat_id}:disguise:{turns[0]['text']}")
                text = disguise_text(turns[0]["text"], sensitive_words(turns[0]["text"])[0], method, draw)
                for turn in turns:
                    chat = next(chat for chat in chats if any(item is turn for item in chat["turns"]))
                    inserted = max(inserted, put_text(chat, turn, text))
            # A split message is no longer shared text. Formatting stays off the disguised lines.
            used_turns = {id(turn) for turns in group for turn in turns}
            common = [key for key in common if not used_turns & {id(turn) for chat in members for turn in chat[key]}]
            used.append(method)
    elif disguise:
        choices = []
        for key in common:
            eligible, sensitive = sensitive_words(key[2])
            if eligible:
                choices.append((key, eligible, sensitive))
        if choices:
            rank = max((key[0] == on_target, sensitive) for key, _, sensitive in choices)
            key, words, _ = rng.choice([item for item in choices if (item[0][0] == on_target, item[2]) == rank])
            text = disguise_text(key[2], words, method, rng)
            for chat, group in zip(chats, members, strict=True):
                inserted = max(inserted, put_text(chat, group[key][0], text))
            used.append(method)
    if formatting and common:
        platform = rng.choice(("discord", "telegram"))
        styles = FORMATS[platform]
        # Leave the target alone unless it is the only message.
        candidates = [key for key in common if not key[0]] or common
        positions = [{id(turn): index for index, turn in enumerate(chat["turns"])} for chat in chats]
        order = {key: tuple(position[id(group[key][0])] for position, group in zip(positions, members, strict=True))
                 for key in common}

        def fill(template, speaker):
            others = [name for name in renamed.values() if name != speaker]
            if "{other}" in template and not others:
                return None
            return (template.replace("{other}", rng.choice(others) if others else "")
                    .replace("[code]", f"{rng.randrange(16 ** 8):08x}"))

        for placement in rng.sample([name for name in styles if name != "quote" or len(common) > 1], rng.randint(1, 3)):
            key = rng.choice(candidates)
            template = rng.choice(styles[placement])
            if placement in {"alone", "event"}:
                speaker = rng.choice(list(renamed.values()))
                inserted += 1
                marker = fill(template, speaker)
                for chat, group in zip(chats, members, strict=True):
                    turn = group[key][0]
                    chat["turns"].insert(chat["turns"].index(turn), {
                        "id": f"surface-{inserted}", "speaker": speaker, "text": marker,
                        **({"_origin": turn["_origin"] - inserted / 1000} if "_origin" in turn else {})})
            elif placement == "quote":
                replies = [key for key in common if any(
                    all(a < b for a, b in zip(order[other], order[key], strict=True)) for other in common)]
                key = rng.choice([key for key in replies if not key[0]] or replies)
                quoted = rng.choice([other for other in common if all(
                    a < b for a, b in zip(order[other], order[key], strict=True))])
                for group in members:
                    group[key][0]["text"] = f"> {quoted[2]}\n{group[key][0]['text']}"
            elif placement == "wrap":
                words = [word for word in re.finditer(r"[^\W\d_]{3,}", members[0][key][0]["text"])]
                if not words:
                    continue
                word = rng.choice(words)
                for group in members:
                    text = group[key][0]["text"]
                    group[key][0]["text"] = text[:word.start()] + template + word[0] + template + text[word.end():]
            else:
                marker = fill(template, key[1])
                if marker is None:
                    continue
                for group in members:
                    text = group[key][0]["text"]
                    group[key][0]["text"] = f"{marker} {text}" if placement == "prefix" else f"{text} {marker}"
            used.append(f"{platform}: {placement}")
        used.append(platform)
    if times:
        start = rng.randrange(7 * 1440)
        step = 22 if len(chats[0]["turns"]) > 35 else 2
        timeline = sorted({turn["_origin"] for chat in chats for turn in chat["turns"] if "_origin" in turn})
        times_by_origin = {origin: index for index, origin in enumerate(timeline)}
        for chat in chats:
            for index, turn in enumerate(chat["turns"]):
                index = times_by_origin.get(turn.get("_origin"), index)
                day, minute = divmod(start + index * step + (index // 25) * 480, 1440)
                turn["time"] = f"{('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')[day % 7]} {minute // 60:02d}:{minute % 60:02d}"
        used.append("times")
    for chat in chats:
        if inserted:
            renumber(chat)
    return used, renamed
