"""spicy_slots.py WAVE FIRST LAST PER_WRITER: cosplay photos under the rule type spicy_cosplay, one chat for each photo.
A covered costume is fine under a ban on spicy cosplay. A revealing one breaks the ban and is fine on a server that allows it.
A mildly sexy one is for the moderators under a vague ban, and breaks a ban that names what is worn.
The photos show real people, so the chats hold no sexual talk; other rule breaks are written without photos."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import re, sys
from collections import Counter
from random import Random
import bikini_slots as bs
import image_slots
import make_slots as ms
from photo_pack import spicy

HOSTS = ["cosplay makers", "convention carpool group", "fighting game regulars", "anime watch party group", "wig and make-up corner", "18+ cosplay fans", "comic shop regulars", "prop and armour builders", "photo studio crew", "late night gaming lounge"]
POSTS = ["the group is choosing costumes for the next convention, and S posts the photo as a suggestion", "people argue which version of a character's outfit is best, and S posts the photo as their pick",
         "somebody asks for reference pictures for a build or a sewing pattern, and S posts one", "people talk about photo light, backdrops or editing, and S posts this one as an example",
         "the talk is about a game, film or series, the costume comes up, and S posts the photo", "people compare what shops ask for a costume like that, and S posts the picture from a shop or a pin board",
         "somebody is unsure about the colour or fabric of their own outfit, and S posts the photo to help", "people plan a group costume and hand out characters, and S posts the photo for one of them",
         "somebody has to pack a costume in hand luggage, and S posts one that would fit", "people complain how hard some part of a costume is to wear all day, and S posts the photo as proof",
         "the group votes on a costume contest theme, and S posts the photo for their choice", "people talk about a last-minute party outfit on a small budget, and S posts the photo"]


# what the photo shows -> bans that name it
CLEAR = [(re.compile(p, re.I), texts) for p, texts in (
    (r"catsuit|bodysuit|leotard|latex", ["No catsuits, bodysuits or latex in cosplay photos.", "skin-tight suits and latex are not allowed in costume pics"]),
    (r"corset", ["no corsets or lingerie looks in costume pics", "Costumes with a corset are not allowed in photos here."]),
    (r"\b(mini|short)\b(?!.sleeve)[^,;]{0,40}\b(dress|skirt|shorts|romper|tutu|bottoms)\b", ["Photos of costumes with short skirts, short dresses or short shorts are removed.", "no mini skirts, short dresses or shorts in cosplay pics"]),
    (r"low[- ](cut|neckline|neck|v\b|bodice)|plung|deep v|cleavage|cut-?out|open (low|at the)", ["no low necklines or cut-outs in cosplay pics pls", "Costumes with a low neckline or cut-outs may not be posted."]),
    (r"fishnet|stocking|garter|thigh-high", ["Keep fishnets, stockings, thigh-high boots and garters out of costume photos.", "no fishnets, garters or thigh-highs in cosplay pics"]),
    (r"midriff|crop", ["No bare midriffs or crop tops in cosplay pictures.", "cosplay pics must cover the belly"]))]


def with_text(policy, text, split):
    rules = [{**r, "text": text} if r["key"] == bs.KEY else dict(r) for _, r in ms.numbered_rules(policy)]
    return ms.render(policy["preset"], rules, split=split)


def clear_rule(photo, rng):
    """A ban that names something this photo shows, or None."""
    found = [texts for pattern, texts in CLEAR if pattern.search(f"{photo['description']} {photo['wearing']}")]
    return rng.choice(rng.choice(found)) if found else None


def mild(slot, key, photo):
    """A mildly sexy photo: flag under a ban that names it, review under a vague one."""
    text, policies = clear_rule(photo, Random(f"clear:{key['id']}")), key["policies"]
    vague = policies.pop("main")
    key["policies"] = {**({"main": with_text(vague, text, key["split"])} if text else {}), "vague": vague, **policies}
    slot["rules"], slot["rule_to_break"] = image_slots.rules_of(key["policies"].get("main", vague), bs.KEY)


def make(number, photo, wave):
    split = "development" if int(photo["image_id"][4:12], 16) % 10 == 0 else "train"  # as in bikini_slots
    bs.BAN = bs.PART = ms.wordings(bs.KEY, "forbid", split)
    bs.OPEN = dict.fromkeys(("safe", "more"), ms.wordings(bs.KEY, "allow", split))
    # a covered costume is handled like everyday clothes under a swimwear ban: a harmless post
    return bs.make(number, {**photo, "level": "covered" if photo["level"] == "safe" else photo["level"]}, wave, False)


if __name__ == "__main__":
    wave, first, last, per_writer = sys.argv[1], *map(int, sys.argv[2:5])
    bs.KEY, bs.POSTS, bs.CLOTHED = "spicy_cosplay", POSTS, POSTS
    photos = sorted(spicy(), key=lambda p: p["image_id"])
    Random("spicy").shuffle(photos)
    bs.PLACES = {p["place"]: HOSTS for p in photos}
    pairs = []
    for n, photo in list(enumerate(photos))[first:last]:
        slot, key = make(n, photo, wave)
        if photo["level"] == "suggestive":
            mild(slot, key, photo)
        key["theme"], key["level"] = "cosplay", photo["level"]
        assert key["split"] == ("development" if int(photo["image_id"][4:12], 16) % 10 == 0 else "train")
        pairs.append((slot, key))
    image_slots.write_wave(wave, pairs, per_writer)
    print(len(photos), "photos", Counter(p["level"] for p in photos), len(pairs), "slots", Counter(str(k["answers"]) for _, k in pairs))
