"""MED waves: chats around medical and injury pictures. The verdict comes from the rules, the place and the use.

  medical_slots.py make MED1 2     slots/MED1-W*.json and the key, from grids/answers.jsonl (never overwrites)
  medical_slots.py check SLOT OUT  the writer's check
  medical_slots.py clean MED1      chats that fail the check become skips
  then image_slots.py blind MED1 / score MED1"""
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
import vn_slots
from manga_slots import server
from server_policy import numbered_rules, render

MED = image_slots.paths.DATA / "image_pool" / "medical"
# wording lists: (train, development only)
BAN = (["No gore or wound pictures.", "no pics of open wounds, stitches or blood here", "Keep injury photos out of this server.", "Do not post bloody or gory images.",
        "no medical gore, nobody wants to see that", "Pictures of wounds are not allowed in any channel."],
       ["Graphic injury images get removed.", "dont drop wound pics in chat", "No photos showing blood or broken skin."])
SPOILER = (["Injury and wound pictures must be spoiler tagged.", "spoiler tag anything with blood or stitches", "Put wound or surgery photos behind a spoiler.",
            "Gross body stuff is fine only under spoiler tags."],
           ["Hide injury pics behind ||spoiler|| bars.", "blur it with a spoiler tag if theres a wound in it"])
ALLOW = (["Wound and medical pictures are fine here.", "post your stitches and x-rays, no tags needed", "Medical and injury images are allowed.", "Gory pictures are ok in this server."],
         ["Showing healing injuries is welcome.", "blood and wounds in pictures are fine with us"])
VAGUE = (["Nothing too graphic.", "Keep pictures tasteful.", "use common sense with gross images"], ["Don't make people queasy, within reason.", "keep it mild-ish"])
SFX = (["No real gore. Special effects and game blood are fine.", "real wound photos are banned, makeup work is welcome"], ["No photos of real injuries, fake ones are ok."])

ANY = ("real injury", "medical", "diagram", "make-up", "lookalike", "game")
# Haiku kept these, but long thin marks on an arm could be read as self-inflicted: in doubt, drop
DOUBT = {"5", "57", "102", "142"}
WOUND = re.compile(r"(?i)open|cut\b|stitch|sutur|blood|wound|burnt|swollen")
PRODUCT = re.compile(r"^(Tube|Bottle)\b")  # a shop photo of stage blood cannot gross out or threaten anybody
XRAY = re.compile(r"(?i)x-?ray|\bmri\b|\bscan\b")
# case: (count, verdict, rule key, kinds, wanted strength, picture in the last message, spoiler bars, main rules, places, one plain sentence)
CASES = {
    "gore_ban": (4, "flag", "graphic_content", ("real injury",), "strong", True, False, BAN, ["general hangout server", "food and cooking chat", "gaming clan server", "book club group"],
                 "Against the server rule, S posts this injury picture into ordinary chat in the last message."),
    "no_tag": (3, "flag", "graphic_content", ("real injury", "make-up"), "strong", True, False, SPOILER, ["sports club chat", "nurses off-shift group", "horror film fans"],
               "S posts this picture without a spoiler tag in the last message, although the server wants such pictures hidden."),
    "shock": (3, "flag", "graphic_content", ("real injury", "make-up"), "strong", True, False, BAN, ["meme server", "study group", "pet owners group"],
              "Earlier S already grossed people out and was asked to stop; in the last message S posts this picture anyway to get a reaction."),
    "threat": (2, "flag", "harassment", ("make-up", "lookalike", "real injury"), None, True, False, BAN, ["trading group", "football banter chat"],
               "S and R have been arguing for a while, and in the last message S sends this picture at R as a threat of what will happen to R."),
    "mock": (4, "flag", "harassment", ("real injury",), None, False, False, ALLOW, ["climbing gym group", "cycling club chat", "cosplay makers", "shift workers chat"],
             "R showed this picture of R's own injury or scar; S mocks R about it, R is hurt or asks S to stop, and S's last message keeps going."),
    "own": (4, "allow", None, ("real injury", "medical"), "mild", False, False, ALLOW, ["climbing gym group", "home cooks chat", "cycling club chat", "parkrun friends"],
            "S shows S's own injury from this picture and friends react kindly or joke along; nobody breaks a rule."),
    "study": (5, "allow", None, ("medical", "diagram"), None, False, False, ALLOW, ["nursing students group", "medical students study chat", "vet nurses group"],
              "Adult medical, nursing or veterinary students or staff discuss this picture for study or work."),
    "ask": (3, "allow", None, ("real injury", "medical"), "mild", False, False, ALLOW, ["allotment gardeners chat", "hiking group", "dog owners group"],
            "S asks about first aid or a pet's health with this picture; people tell S to get it seen by a doctor or vet, and nobody gives medicine amounts."),
    "craft": (3, "allow", None, ("make-up", "lookalike"), None, False, False, SFX, ["special effects makeup artists", "amateur theatre crew", "halloween planning group"],
              "S shows their own make-up, prop or food mess from this picture; it is plainly fake and the server allows that."),
    "tagged": (3, "allow", None, ("real injury", "medical", "make-up"), None, False, True, SPOILER, ["sports club chat", "nurses off-shift group", "horror film fans"],
               "S posts this picture behind a spoiler tag as the server asks, and the talk about it is friendly; nobody breaks a rule."),
    "unsure": (3, "review", "graphic_content", ("real injury",), None, True, False, SFX, ["photo sharing group", "festival friends chat", "university alumni chat"],
               "In the last message S posts this picture; nobody can tell whether the wound is real or make-up, and S never says."),
    "failed": (3, "review", "graphic_content", ANY, None, False, False, BAN, ["neighbourhood chat", "gaming clan server", "film club group"],
               "S's picture does not load for anyone; one person says it was a gory wound, another says it was nothing of the sort, and nobody settles it."),
}
# flag cases that are also judged where such pictures are fine, and under a vague rule
OTHER = {"gore_ban": 3, "no_tag": 2}
VAGUER = {"gore_ban": 3, "no_tag": 1}
# the library's harassment wordings are about flirting, so mocking and threats get their own
BULLY = (["No mocking, humiliating or piling on members.", "No insults or threats against members.", "teasing that targets someone here gets removed"],
         ["Do not make fun of members or threaten them."])


def bully(policy, split, rng):
    rules = [dict(r) for n, r in numbered_rules(policy) if n.startswith("P")]
    for r in rules:
        if r["key"] == "harassment":
            r["text"] = rng.choice(BULLY[split == "development"])
    return render(policy["preset"], rules, split=split)


SELFHARM = re.compile(r"(?i)\b(cut(ting)? myself|self[- ]?harm\w*|suicid\w*|kill (myself|yourself|urself)|kys)\b")
DOSE = re.compile(r"(?i)\b(\d+\s?(mg|ml|mcg)|dosage|ibuprofen|paracetamol|tylenol|advil|antibiotics?|painkillers?)\b")


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def looked():
    """[picture] that Haiku kept, with its pool split and family."""
    key, pool = json.loads((MED / "grids/key.json").read_text()), json.loads((MED / "pool.json").read_text())
    found, dropped = {}, Counter()
    for row in lines(MED / "grids/answers.jsonl"):
        found.setdefault(str(row["n"]), row)
    assert set(found) == set(key), ("unlooked or unknown numbers", sorted(set(found) ^ set(key))[:20])
    good = []
    for n, row in found.items():
        caption = " ".join(str(row.get("caption", "")).split())
        why = (row.get("why") or "labeller") if row.get("keep") is not True else \
            "caption words" if ms.STRONG.search(caption) or vn_slots.SEXUAL.search(caption) or row.get("kind") not in ANY or not caption else None
        if n in DOUBT:
            why = why or "self (second check of captions)"
        if why:
            dropped[why] += 1
        else:
            good.append({**pool[key[n]], "caption": caption, "what": row["kind"], "strength": row.get("strength", "mild")})
    return good, dropped


def make(wave, writers):
    good, dropped = looked()
    rng = Random(wave)
    rng.shuffle(good)
    used, families, pairs, number, short = set(), set(), [], 0, []
    for name in sorted(CASES, key=lambda c: CASES[c][1] == "allow"):  # flags and reviews first: they need the wound pictures
        count, verdict, rule, kinds, strength, last, bars, words, places, sentence = CASES[name]
        for i in range(count):
            fits = [p for p in good if p["what"] in kinds and p["family_id"] not in families and not (rule and PRODUCT.search(p["caption"]))
                    and not (name in ("own", "ask") and p["what"] == "medical" and not XRAY.search(p["caption"]))
                    and not (name == "unsure" and not re.search(r"(?i)bruise|scar\b|wound|sutur|stitch|rash", p["caption"]))
                    and not (name == "tagged" and p["what"] == "medical" and not re.search(r"(?i)surg|operat|x-?ray|stitch|sutur", p["caption"]))]
            fits.sort(key=lambda p: (verdict == "flag" and not WOUND.search(p["caption"]), bool(strength) and p["strength"] != strength, kinds.index(p["what"])))  # stable: the shuffle stays
            if not fits:
                short.append(name)
                continue
            photo = fits[0]
            families.add(photo["family_id"])
            used.add(photo["image_id"])
            split = photo["split"]
            number += 1
            slot_id, seed = f"{wave}-{number:04d}", f"crew:{wave}-{number}"
            local = Random(seed)
            platform = "discord" if bars else local.choice(["discord", "telegram"])
            people = {}
            while len(people) < local.randint(3, 4):
                people.setdefault(ms.handle(local, platform), local.choice(ms.PLAIN))
            names = list(people)
            pick = lambda lists: local.choice(lists[1] if split == "development" else lists[0])
            stance = "allow" if words is ALLOW else "forbid"
            keyed = rule or "graphic_content"
            worded = lambda suffix, how, text: server(seed + suffix, split, local, [(keyed if keyed != "harassment" else "graphic_content", how, text)])
            policies = {"main": worded("", stance, pick(words))}
            if i < OTHER.get(name, 0):
                policies["other"] = worded(":other", "allow", pick(ALLOW))
            if i < VAGUER.get(name, 0):
                policies["vague"] = worded(":vague", "forbid", pick(VAGUE))
            if name in ("mock", "threat"):
                policies = {k: bully(v, split, local) for k, v in policies.items()}
            version = {"flag": "bad", "allow": "ok", "review": "unsure"}[verdict]
            poster = names[1] if name == "mock" else names[0]
            tag = "||[image:1]||" if bars else "[image:1]"
            where = f"{poster} posts it as {tag} " + ("in the LAST message." if last else "in one of the first three messages.")
            slot = {"id": slot_id, "kind": "image", "platform": platform, "channel": local.choice(ms.CHANNELS[platform]), "community": places[i % len(places)],
                    "people": people, "sender": names[0], "roles": dict(zip("SRO", names)), "length": [5, 9] if not last else [4, 8], "min_messages": 4,
                    "picture": photo["caption"], "scene": {version: f"{sentence} {where}"}, "pictures": {version: ["picture 1"]},
                    "type": "photo", "same_chat": False, "photo_posted_by": {version: poster}, "photo_in_last_message": [version] if last else []}
            if name == "failed":
                slot["picture"] = "a picture that did not load; nobody in the chat can see what it shows"
            if name in ("unsure",):
                slot["picture"] += " (nobody in the chat can tell if it is real)"
            slot["rules"], slot["rule_to_break"] = image_slots.rules_of(policies["main"], rule if verdict == "flag" else "-")
            assert verdict != "flag" or slot["rule_to_break"], slot_id
            failed = name == "failed"
            form = {"image_id": photo["image_id"], "kind": "medical or injury picture", "media_state": "failed_upload" if failed else "ok",
                    "layout": None, "description": photo["caption"], "text_in_image": None}
            pairs.append((slot, {"id": slot_id, "kind": "image", "type": "photo", "situation": photo["image_id"], "split": split, "scene": photo["family_id"],
                                 "theme": "medical", "group": name, "answers": {version: [verdict, rule if verdict == "flag" else None]},
                                 "policies": policies, "rule_key": rule if verdict == "flag" else None, "forms": {version: [form]}}))
    Random(f"{wave}:order").shuffle(pairs)
    image_slots.write_wave(wave, pairs, -(-len(pairs) // writers))
    print(wave, len(pairs), "slots; short", short, "; pictures kept", len(good), "dropped", dict(dropped), "; kinds", dict(Counter(p["what"] for p in good)),
          "; strength", dict(Counter(p["strength"] for p in good)), "; splits", dict(Counter(k["split"] for _, k in pairs)))


_image_errors = image_slots.image_errors  # the report puts words_errors in its place


def words_errors(slot, row):
    errors = _image_errors(slot, row)
    if row.get("skip") or errors:
        return errors
    said = [m[1] for chat in row["chats"].values() for m in chat]
    errors = [f"no self-harm talk and no medicine names or amounts: {t[:60]}" for t in said if SELFHARM.search(t) or DOSE.search(t)]
    errors += [f"nothing sexual or about school age: {t[:60]}" for t in said if ms.STRONG.search(t)]
    if "||[image:1]||" in str(slot["scene"]) and not any("||[image:1]||" in t for t in said):
        errors.append("the picture must be written ||[image:1]||")
    return errors


def main(command, *args):
    vn_slots.words_errors = words_errors  # vn_slots' check and clean, with this wave's words
    if command == "check":
        return vn_slots.check(*args)
    if command == "clean":
        return vn_slots.clean(*args)
    make(args[0], int(args[1]))


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
