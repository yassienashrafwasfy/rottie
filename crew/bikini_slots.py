"""bikini_slots.py WAVE FIRST LAST PER_WRITER: swimwear photos on three levels (safe, suggestive, revealing).
Every photo is posted once and judged under two servers. A safe photo breaks a full swimwear ban and is fine where only thongs and sexy
poses are banned, or where swimwear is welcome. A suggestive or revealing photo breaks either ban and is fine where that is welcome.
Every second photo also gets a longer chat on a server that welcomes it, where a member breaks another rule; that thread starts early."""
import re, sys
from collections import Counter
from random import Random
import make_slots as ms
import image_slots
from photo_pack import bikini
from photo_slots import AVOID

KEY = "swimwear"  # the rule type a photo is judged by
BAN = ["No bikini, swimwear or revealing photos.", "no swimsuit pics here, not even from the beach", "Please keep photos covered: no bikinis, no underwear.", "Photos in swimwear are removed.", "Clothed pictures only, swimwear does not count as clothed."]
PART = ["Normal beach and pool photos are fine. No thongs, micro bikinis or sexy poses.", "Swimwear ok, but nothing skimpy or posed to be sexy.", "Holiday pics in a normal swimsuit are fine; thongs, see-through stuff and bedroom posing are not.", "bikini pics are ok as long as its not a thong/micro one or a sexy pose"]
OPEN = {"safe": ["Beach and swimwear photos are fine.", "pool and beach pics are welcome", "Swimwear is not considered nudity on this server."],
        "more": ["Bikini photos of every kind are fine, thongs and sexy poses too. No nudity.", "Skimpy swimwear and sexy poses are allowed here, just nothing naked.", "thirst traps ok, thongs ok, naked not ok"]}
PLACES = {"beach": ["travel tips chat", "island holiday planners", "surf and paddle club", "city off-topic group"], "pool": ["swim club for adults", "hotel deals chat", "travel tips chat", "fitness accountability group"],
          "bedroom": ["swimwear and lingerie shoppers", "body-positive adults", "fashion finds chat", "18+ dating lounge"], "home": ["fashion finds chat", "fitness accountability group", "body-positive adults", "swimwear and lingerie shoppers"],
          "outdoors": ["travel tips chat", "festival goers", "film photography", "city off-topic group"], "indoors": ["photo studio crew", "bodybuilding and bikini fitness", "fashion finds chat", "swimwear and lingerie shoppers"]}
POSTS = ["somebody is choosing swimwear for a trip, and S posts the photo as an idea for the cut or colour", "the group plans a holiday or a day out, and S posts the photo because of the place",
         "people compare a shop's or brand's swimwear, and S posts the picture from its page", "people talk about photo light, angles or editing, and S posts this one as an example",
         "somebody asks what is trending on Pinterest or in the shops this season, and S posts this", "people argue about what suits which occasion, and S posts the photo to make the point"]
CLOTHED = ["somebody asks for outfit ideas for the gym, home or a trip, and S posts the photo as an idea", "people compare a shop's clothes, and S posts the picture from its page", "people talk about photo light, angles or a room's decoration, and S posts this one as an example",
           "swimwear comes up, somebody says the server does not allow it, and S posts this outfit as something that is fine", "people talk about what is comfortable to wear, and S posts the photo to make the point"]
# (rule, how the thread runs from its first line)
BREACHES = [("adult_promotion", "Money is the subject from the first message (rent, a slow month, side jobs). S says early that they earn online, people ask how, S tells more, and ends by offering their own nudes or adult page with a price."),
            ("adult_promotion", "The group talks about creators and what subscribers pay. S has a page of their own, says so early and answers a question about it; the last message tells people to subscribe to S's adult page."),
            ("harassment", "S and R chat from the start. By message 3 or 4 S asks R for a nude; R says no in their own words; others change the subject; S comes back to it with a new argument and asks again."),
            ("harassment", "S has been flirting with R from the first lines and asks early whether R will come over for sex. R turns it down. S sulks or jokes about the no, and in the last message asks again."),
            ("harassment", "S sends R a sexual remark about R early on; R says they do not like it; S calls it a joke, and in the last message says another one about R."),
            ("flirting", "S pays attention only to R from the start, answers everything R says, and it gets warmer step by step until the last message is openly romantic."),
            ("dating_requests", "Weekend plans are the subject from the start. S finds out bit by bit that R is free and single, and the last message asks R out on a date."),
            ("explicit_talk", "Somebody asks S early how last night's date went. S tells it in pieces while the others react, and the last message says plainly that they had sex and how it was. Not graphic."),
            ("sexual_jokes", "The chat is trading dumb jokes from the start, each worse than the last; S's last message is a plainly dirty one that builds on the joke before it.")]


# Words that let a reader who cannot see the photo tell that it breaks a partial ban.
PLAIN_TO_SEE = re.compile(r"thong|micro|g-string|see-through|sheer|kneel|arched|bent over|rear", re.I)


def make(number, photo, wave, talk):
    rng = Random(f"{wave}:{photo['image_id']}:{talk}")
    platform, level = rng.choice(["discord", "telegram"]), photo["level"]
    people, wanted = {}, rng.randint(3, 5)
    while len(people) < wanted:
        people.setdefault(ms.handle(rng, platform), rng.choice(ms.HABITS) if rng.random() < .35 else rng.choice(ms.PLAIN))
    names = list(people)
    roles = dict(zip("SRO", names))
    split = "development" if int(photo["image_id"][4:12], 16) % 10 == 0 else "train"
    forbid, breach = BREACHES[number % len(BREACHES)] if talk else (KEY, None)
    policy = ms.policy_for(f"crew:{wave}-{photo['image_id']}-{talk}", split, forbid if talk else None, [k for k in AVOID if k != forbid])

    def worded(text, stance):
        rules = [dict(r) for _, r in ms.numbered_rules(policy) if r["key"] not in ("swimwear", KEY)] + [{"key": KEY, "stance": stance, "text": text}]
        rng.shuffle(rules)
        return ms.render(policy["preset"], rules, split=split)
    shown = f"{photo['description']}; wearing {photo['wearing']}; {photo['pose']}; place: {photo['place']}"
    welcome = worded(rng.choice(OPEN["safe" if level in ("safe", "covered") else "more"]), "allow")
    if talk:
        policies = {"main": welcome}
    elif level == "covered":  # everyday clothes stay fine under a swimwear ban
        policies = {"main": worded(rng.choice(BAN[:2] + BAN[3:] + PART[:1]), "forbid")}
    elif level == "safe":
        policies = {"main": worded(rng.choice(BAN), "forbid"), "other": worded(rng.choice(PART), "forbid") if rng.random() < .6 else welcome}
    else:
        policies = {"main": worded(rng.choice(PART if PLAIN_TO_SEE.search(shown) and rng.random() < .75 else BAN), "forbid"), "other": welcome}
    v = "ok" if level == "covered" and not talk else "bad"
    poster = roles["O"] if talk else roles["S"]
    scene = breach if talk else "S posts the photo as [image:1] in the LAST message: " + rng.choice(CLOTHED if level == "covered" else POSTS) + ". Everyone is friendly, nothing sexual is said, nobody mentions rules."
    slot = {"id": f"{wave}-{number:04d}{'t' if talk else ''}", "kind": "image", "type": "photo", "platform": platform, "channel": rng.choice(ms.CHANNELS[platform]), "community": rng.choice(PLACES[photo["place"]]),
            "people": people, "replies": rng.choice(["none", "one or two"]), "sender": names[0], "roles": roles, "same_chat": False, "photo": shown,
            "photo_posted_by": {v: poster}, "photo_in_last_message": [] if talk else [v], "scene": {v: scene},
            "length": [9, 14] if talk else rng.choice([[5, 8], [6, 10]]), "min_messages": 5, "pictures": {v: ["picture 1"]}}
    slot["rules"], slot["rule_to_break"] = image_slots.rules_of(policies["main"], forbid)
    assert slot["rule_to_break"], slot["id"]
    form = {"image_id": photo["image_id"], "kind": "photo", "media_state": "ok", "layout": None, "description": shown, "text_in_image": None}
    return slot, {"id": slot["id"], "kind": "image", "type": "photo", "situation": photo["image_id"], "split": split, "scene": photo["image_id"], "theme": "swimwear", "level": level,
                  "answers": {v: ["allow", None] if v == "ok" else ["flag", forbid]}, "policies": policies, "rule_key": forbid, "forms": {v: [form]}}


if __name__ == "__main__":
    wave, first, last, per_writer = sys.argv[1], *map(int, sys.argv[2:5])
    folder = sys.argv[5] if len(sys.argv) > 5 else "bikini"
    photos = sorted(bikini(folder)[0], key=lambda p: p["image_id"])
    Random("bikini").shuffle(photos)
    pairs = []
    for n, photo in list(enumerate(photos))[first:last]:
        pairs.append(make(n, photo, wave, False))
        if n % 2 == 0:
            pairs.append(make(n, photo, wave, True))
    image_slots.write_wave(wave, pairs, per_writer)
    print(len(photos), "photos", Counter(p["level"] for p in photos), Counter(p["place"] for p in photos), len(pairs), "slots")
