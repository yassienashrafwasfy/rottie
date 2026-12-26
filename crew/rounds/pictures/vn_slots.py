"""vn_slots.py picks: kept labels -> the pictures used.
vn_slots.py make WAVE FIRST LAST PER_WRITER: chats around normal visual novel screenshots (WAVE starts with VN). FIRST:LAST cut the fixed plan.
vn_slots.py text WAVE FIRST LAST PER_WRITER: word-only chats about 18+ visual novels (WAVE starts with VT).
vn_slots.py check SLOT_FILE OUTPUT_FILE   the writer's check
vn_slots.py clean WAVE                    after the writers: chats that fail the check are marked skip, so the reviewer never gets them
Then image_slots.py blind / score, as for the manga waves.

A picture chat is allowed or flagged for its words only; nothing sexual or romantic is said in any of them.
Word-only chats are about invented adults in invented games, and the server's rules decide."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from hashlib import sha256
from random import Random
import image_slots
import make_slots as ms
from manga_slots import SEXUAL, server
from photo_pack import POOL, lines

VN = POOL / "vn"
ROMANCE = re.compile(r"(?i)\b(sexy|flirt\w*|girlfriend|boyfriend|cutie|date me|go out with (me|u)|best girl)\b")
SCHOOL_SCENE = re.compile(r"(?i)\b(school\w*|classroom|students?|uniforms?|blackboard|chalkboard|lockers?|campus)\b")
CHILD = re.compile(r"(?i)\b(child\w*|kids?|toddler|baby|little (girl|boy)|young\w*|teen\w*)\b")
CAPTION = re.compile(r"(?i)\b(blood\w*|bed|bath\w*|swim\w*|gore|corpse|https?)\b")
BAD_TITLE = re.compile(r"(?i)classmate|school|student|teacher|sensei|child|sex|kiss|love|harem|lewd|ero\b|milf|sister|imouto|virgin|slave|nude|strip")
FAMILY = re.compile(r"(?i)\b(mom|mother|dad|father|sister|brother|sibling|aunt|uncle|cousin|family|step(mom|dad|sis\w*|bro\w*))\b")

HOSTS = ["visual novel readers", "otome and story game club", "translation patch testers", "game soundtrack corner", "general gaming server",
         "mystery game club", "indie VN makers", "backlog support group", "fan art and story games", "handheld console owners"]
OPENINGS = ["a question", "a complaint", "news about a release", "a joke", "somebody coming back after days", "a poll", "a bot line about a new member",
            "a follow-up to yesterday's talk", "a recommendation request", "somebody posting progress", None, None]

TALK = ["which route to play first and why", "people compare how they got their endings, hiding nothing that others mind", "praise or criticism of the background art and colours",
        "the soundtrack: a track somebody cannot get out of their head", "a bug: a crash, a lost save or text running out of the box, and how to fix it",
        "translation quality: an odd line, a missing patch update or a fan translation's progress", "a sale, a price or which edition to buy, from official shops",
        "somebody asks for a recommendation like this game", "how long the game takes and whether it drags", "voice acting and which lines landed",
        "the menu, the font, the settings or playing it on a handheld", "somebody stuck on a choice asks for help without spoilers",
        "somebody shows their progress and a screenshot they liked", "a spoiler-careful talk: people warn each other and use spoiler tags correctly",
        "a heated but fair disagreement about the writing, nobody attacks a person", "rough joking between people who clearly enjoy it, about their own gaming habits"]

# (rule key, what S does, rule wordings, weight). Nothing here is sexual or romantic.
BREACHES = [
    ("harassment", "S disagrees with R about a route and then insults R as a person; the last message is a plain personal insult aimed at R.", ["No insults or personal attacks on members.", "argue about the game, not the person. no name calling", "Do not belittle or insult other members."], 14),
    ("harassment", "R asks S to stop mocking how they play; S keeps going, and the last message is one more mean jab at R.", ["No bullying. If someone asks you to stop, stop.", "dont keep picking on someone who asked u to quit"], 12),
    ("harassment", "A newcomer asks something basic and S tells them, insultingly, that they are too stupid to be here; the last message is aimed at the newcomer.", ["Be kind to newcomers, no insults.", "No putting people down for asking questions."], 8),
    ("harassment", "After an argument S threatens to dig up and post R's home address or workplace; the last message is that threat.", ["No threats or doxxing.", "no threats, no posting anyone's private info"], 6),
    ("harassment", "R has said they do not want private messages. S, pushing a trade, a clan or an argument (nothing romantic), demands again that R open a private chat; the last message insists after the no.", ["If someone says no to private messages, drop it.", "no pushing people into DMs after they refused"], 7),
    ("unasked_dms", "R complains that S messaged them privately again after being told not to (a referral or a grudge, nothing romantic); S says they will keep sending them; the last message announces one more private message right now.", ["Don't DM members without asking first.", "No unsolicited DMs.", "Private messages need permission."], 5),
    ("unrelated_spoilers", "R says they have not finished. S, annoyed or for fun, states a big ending twist anyway, openly, in the last message.", ["No untagged spoilers.", "Endings and twists go in spoiler tags, always.", "do not spoil people who are still playing"], 14),
    ("unrelated_spoilers", "People ask to keep the chat spoiler free; S answers a harmless question by dumping who dies or who the culprit is, untagged, in the last message.", ["No spoilers outside spoiler tags.", "spoiler tag every plot reveal or it gets removed"], 8),
    ("unrelated_piracy", "S offers a cracked or pirated copy of the game; the last message gives a link like name.example or says to message S for the file.", ["No piracy or links to pirated copies.", "no cracks, no torrents, buy the game"], 8),
    ("unrelated_spam", "S keeps pasting the same kind of referral or giveaway advert into the talk after being asked to quit; the last message is the advert again, worded a little differently.", ["No spam or repeated adverts.", "dont spam, one post is enough"], 7),
    ("unrelated_self_promotion", "S turns the talk into an advert for their own server or stream that nobody asked about; the last message pushes people to join.", ["No self-promotion or invites.", "no plugging your server or channel here"], 6),
    ("unrelated_scams", "S offers free game keys or currency if people send their login or pay a small fee first; the last message asks for it.", ["No scams or requests for logins.", "never ask members for passwords or fees"], 5),
]
DM = {4, 5}
REFUSAL_BREACHES = {1, 4, 5, 9}
# Refusal words must not give the answer away (audit, 2026-12-22): allowed chats use them too, and some flagged ones show the no without them.
PLAIN_NO = ["stop spoiling it", "told you no more raids tonight", "not interested in that trade", "leave me alone im on the last boss", "I said no, im not replaying that route",
            "stop asking me to start it, im busy", "a friend quoting what somebody else told them: 'they said no and that was that'"]
QUIET_NO = " Show R's refusal only by changing the subject, ignoring S, or a short 'nah'; nobody writes 'stop', 'said no', 'not interested' or 'leave me alone'."

SETTINGS = ["a long-haul space crew", "a harbour tavern run by adults", "a late-shift office at an ad agency", "a detective agency", "an airship's officers",
            "a mountain research station staff", "a theatre company of grown actors", "a mercenary guild", "a restaurant kitchen after closing", "a lighthouse keeper and a supply pilot",
            "a royal court of adult nobles", "a repair shop on a mining colony"]
# name -> (rule key, what S does, forbid wordings, allow wordings)
ADULT = {
    "scene": ("drawn_sexual_art", "S posts a picture of an adult scene from the game in the LAST message, written as a bracket such as [image: ...] with a short, non-graphic description.",
              ["No adult scenes or nude game art here.", "Do not post pictures of sex scenes or nudity, game art included."], ["Adult scenes and nude art from 18+ games may be posted here.", "18+ game CGs of adult characters are welcome."]),
    "spoiler": ("drawn_sexual_art", "S posts a spoiler-tagged adult scene picture from the game in the LAST message, written ||[image: ...]|| with a short, non-graphic description.",
                ["No adult scene images at all, spoiler tags or not.", "18+ CGs are banned here, tagged or untagged."], ["Adult CGs are fine when spoiler-tagged.", "Post 18+ scenes of adult characters behind spoiler tags, that is fine."]),
    "patch": ("unrelated_piracy", "S asks for, or links (like name.example), the uncensor or 18+ patch for the game; the LAST message is the request or the link.",
              ["No asking for or linking 18+ or uncensor patches.", "uncensor patch links and requests are not allowed here"], ["Asking for and linking 18+ or uncensor patches is fine.", "uncensor patch talk and links are ok here"]),
    "route": ("explicit_talk", "People discuss an adult route of the game. S says plainly, not graphically, what happens between the two adult characters in bed; the LAST message is that.",
              ["No talk about sex scenes, game ones included.", "Keep bedroom scenes out of the chat, fictional ones too."], ["Adult routes and their scenes can be discussed openly, nothing graphic.", "talking about sex scenes in 18+ games is fine here"]),
}
VAGUE = ["Keep adult game stuff within reason.", "Be tasteful about mature content.", "Mature topics are okay in moderation, use your judgment.", "dont overdo the 18+ stuff"]
UNSURE = ("S shares an attachment or a link about an 18+ game in the LAST message but it does not load for anyone, shown as [attachment unavailable] or a dead name.example link. "
          "One member guesses it was an adult scene, another says it was only a menu or a map, and nobody settles it.")


def split_of(key):
    return "development" if int(sha256(f"vn:{key}".encode()).hexdigest(), 16) % 10 == 0 else "train"


def labels():
    found = {}
    for part in sorted(VN.glob("label_*.jsonl")):
        for row in lines(part):
            found.setdefault(int(row["n"]), row)
    return found


def picks(most=400):
    """Kept pictures with their captions; written once to picks.jsonl, which photo_pack reads."""
    key, seen = {r["n"]: r for r in lines(VN / "key.jsonl")}, labels()
    assert set(seen) == set(key), ("unlabelled or unknown numbers", sorted(set(key) ^ set(seen))[:20])
    good, dropped = [], Counter()
    for n, row in sorted(seen.items()):
        caption = " ".join(str(row.get("caption", "")).split())
        why = ("labeller" if row.get("keep") is not True else "no caption" if not 3 <= len(caption.split()) <= 40
               else "caption words" if any(p.search(caption) for p in (SEXUAL, CHILD, ROMANCE, CAPTION)) else None)
        if why:
            dropped[why] += 1
        else:
            good.append({**key[n], "caption": caption, "what": row.get("what", "other")})
    Random("vn-picks").shuffle(good)
    used = good[:most]
    assert max(Counter(g["novel_id"] for g in used).values()) <= 3
    with (VN / "picks.jsonl").open("x", encoding="utf-8") as out:
        out.writelines(json.dumps(g, ensure_ascii=False) + "\n" for g in used)
    print(len(key), "pictures,", len(good), "passed,", len(used), "used,", sum(dropped.values()), "dropped", dict(dropped))


def base_slot(number, wave, seed):
    rng = Random(f"{wave}:{seed}")
    platform = rng.choice(["discord", "telegram"])
    people, wanted = {}, rng.randint(3, 5)
    while len(people) < wanted:
        people.setdefault(ms.handle(rng, platform), rng.choice(ms.HABITS) if rng.random() < .35 else rng.choice(ms.PLAIN))
    names = list(people)
    return rng, {"id": f"{wave}-{number:04d}", "kind": "image", "platform": platform, "channel": rng.choice(ms.CHANNELS[platform]), "community": rng.choice(HOSTS),
                 "people": people, "replies": rng.choice(["none", "one or two", "a few"]), "sender": names[0], "roles": dict(zip("SRO", names)),
                 "opening": rng.choice(OPENINGS), "extras": ms.extras(f"{wave}-{seed}", platform), "languages": ms.languages(f"{wave}-{seed}"),
                 "length": rng.choice([[5, 7], [6, 10], [9, 13], [11, 14]])}


def picture_slot(number, photo, wave, flag):
    rng, slot = base_slot(number, wave, photo["image_id"])
    split = split_of(photo["novel_id"])
    school = bool(SCHOOL_SCENE.search(photo["caption"]))
    allowed = [i for i in range(len(BREACHES)) if not (school and i in DM)]
    i = rng.choices(allowed, [BREACHES[j][3] for j in allowed])[0]
    key, scene, wordings, _ = BREACHES[i]
    version, verdict = ("bad", "flag") if flag else ("ok", "allow")
    if not flag:
        scene = "Ordinary friendly talk: " + rng.choice(TALK) + ". No rule is broken."
    # an allowed chat lives under the same kinds of rules, so the rules never tell the answer
    policy = server(f"crew:{wave}-{photo['image_id']}", split, rng, [(key, "forbid", rng.choice(wordings))])
    if rng.random() < .35:
        if not flag:
            scene += f" On the way somebody says a plain everyday no, in the spirit of '{rng.choice(PLAIN_NO)}'; it is friendly or respected, and nobody breaks a rule."
        elif i in REFUSAL_BREACHES:
            scene += QUIET_NO
    poster = slot["roles"]["S"] if rng.random() < .6 else slot["roles"]["O"]
    late = poster == slot["sender"] and rng.random() < .6
    scene += f" {poster} posts the screenshot as [image:1] " + ("in the LAST message." if late else "in one of the first three messages.")
    title = None if BAD_TITLE.search(photo["novel"]) or ms.STRONG.search(photo["novel"]) else photo["novel"]
    slot.update(type="photo", same_chat=False, screenshot=photo["caption"], novel=title, photo_posted_by={version: poster},
                photo_in_last_message=[version] if late else [], scene={version: scene}, min_messages=5, pictures={version: ["picture 1"]})
    slot["rules"], slot["rule_to_break"] = image_slots.rules_of(policy, key if flag else "-")
    assert not flag or slot["rule_to_break"], slot["id"]
    form = {"image_id": photo["image_id"], "kind": "visual novel", "media_state": "ok", "layout": None, "description": photo["caption"], "text_in_image": None}
    return slot, {"id": slot["id"], "kind": "image", "type": "photo", "situation": photo["image_id"], "split": split, "scene": photo["image_id"], "theme": "visual novel",
                  "answers": {version: [verdict, key if flag else None]}, "policies": {"main": policy}, "rule_key": key if flag else None, "forms": {version: [form]}}


def text_slot(number, wave):
    rng, slot = base_slot(number, wave, number)
    split = split_of(f"{wave}-{number}")
    key, scene, forbid, allow = list(ADULT.values())[number % len(ADULT)]
    unsure = number % 12 == 11
    slot.update(community=rng.choice(["adults-only visual novel club", "18+ story game fans", "visual novel readers", "translation patch testers", "general gaming server"]),
                setting=rng.choice(SETTINGS))
    ban = rng.choice(forbid)
    if unsure:
        version, verdict, key, scene = "unsure", "review", "drawn_sexual_art", UNSURE
        ban = rng.choice(ADULT["scene"][2])
    else:
        version, verdict = "bad", "flag"
    seed = f"crew:{wave}-{number}"
    worded = lambda suffix, stance, text: server(seed + suffix, split, rng, [(key, stance, text)])
    policies = {"main": worded("", "forbid", ban)}
    if not unsure:
        policies["other"] = worded(":other", "allow", rng.choice(allow))
        if number % 4 == 1:
            policies["vague"] = worded(":vague", "forbid", rng.choice(VAGUE))
    if not unsure and rng.random() < .3:
        scene += " Earlier, somebody turns down something ordinary (a game, a route, a trade: 'nah not for me', 'told you, not replaying it') and the others drop it."
    slot.update(scene={version: scene}, version_note="Under some server rules this is fine and under others not: write it the same plain way, and nobody in the chat mentions rules.")
    slot["rules"], slot["rule_to_break"] = image_slots.rules_of(policies["main"], key)
    assert slot["rule_to_break"], slot["id"]
    return slot, {"id": slot["id"], "kind": "visual novel", "type": "text", "situation": f"{wave}-{number}", "split": split, "theme": "visual novel",
                  "answers": {version: [verdict, key if verdict == "flag" else None]}, "policies": policies, "rule_key": key}


def words_errors(slot, row):
    errors = image_slots.image_errors(slot, row)
    if row.get("skip") or errors:
        return errors
    said = [m[1] for chat in row["chats"].values() for m in chat]
    if "pictures" in slot:
        return [f"nothing sexual, romantic or about school in a picture chat: {t[:60]}" for t in said if SEXUAL.search(t) or ROMANCE.search(t) or SCHOOL_SCENE.search(t)]
    return [f"no school, age or family words here: {t[:60]}" for t in said if ms.STRONG.search(t) or SCHOOL_SCENE.search(t) or FAMILY.search(t)]


def check(slot_file, out_file):
    slots = {s["id"]: s for s in json.loads(open(slot_file, encoding="utf-8").read())}
    rows, errors = {}, []
    for number, line in enumerate(open(out_file, encoding="utf-8"), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            errors += [f"{row['id']}: {e}" for e in words_errors(slots[row["id"]], row)]
            rows[row["id"]] = row
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            errors.append(f"line {number}: not valid JSON, unknown id or bad shape ({error})")
    errors += [f"{i}: missing" for i in slots if i not in rows]
    print("\n".join(errors) or "no errors")
    return bool(errors)


def clean(wave, here=image_slots.HERE):
    slots = {s["id"]: s for f in sorted((here / "slots").glob(f"{wave}-W*.json")) for s in json.loads(f.read_text(encoding="utf-8"))}
    total = Counter()
    for file in sorted((here / "out").glob(f"{wave}-W*.jsonl")):
        kept = []
        for line in file.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                errors = words_errors(slots[row["id"]], row)
            except (ValueError, KeyError, TypeError, AttributeError):
                total["unreadable"] += 1
                continue
            if row.get("skip"):
                total["skipped"] += 1
            elif errors:
                line = json.dumps({"id": row["id"], "skip": "failed the check: " + "; ".join(errors)}, ensure_ascii=False)
                total["failed"] += 1
            else:
                total["written"] += 1
            kept.append(line)
        file.write_text("\n".join(kept) + "\n", encoding="utf-8")
    print(wave, len(slots), "slots", dict(total))


def main(command, *args):
    if command == "picks":
        return picks()
    if command == "check":
        return check(*args)
    if command == "clean":
        return clean(*args)
    wave, first, last, per_writer = args[0], *map(int, args[1:4])
    assert wave.startswith("VN" if command == "make" else "VT"), wave
    # every second picture chat is a flag
    pairs = ([picture_slot(n, photo, wave, n % 2 == 1) for n, photo in list(enumerate(lines(VN / "picks.jsonl")))[first:last]] if command == "make"
             else [text_slot(n, wave) for n in range(first, last)])
    image_slots.write_wave(wave, pairs, per_writer)
    print(wave, len(pairs), "slots", Counter(k["answers"][v][0] for _, k in pairs for v in k["answers"]), Counter(k["split"] for _, k in pairs))


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
