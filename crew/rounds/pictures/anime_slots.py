"""anime_slots.py: ANM, anime picture chats for plan families A (fan art) and C (reaction images), from anime_manifest.jsonl.
The picture stays the same; the chat and the server's rules decide the answer. Reuses manga_round / make_slots / image_slots.
  make          write slots/ANM*   (30 slots per writer file)
  check SLOT OUT   the writer check (same rules as the manga and visual novel waves)
Pictures are taken from the manifest: S0/S1, not minor, not mixed or disturbing, at most mild violence. Adults and unsure-age
characters are both fine here: nothing sexual is ever said about the picture in this wave."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from hashlib import sha256
from pathlib import Path
from random import Random
import image_slots
import make_slots as ms
import manga_round as mr
import manga_slots as m

WAVE = "ANM"
ROOT = paths.ANIME
MANIFEST = ROOT / "anime_manifest.jsonl"

CHANNELS = {"discord": ["fan-art", "art-feedback", "reaction-images", "anime", "memes", "wallpapers", "general", "original-characters"],
            "telegram": ["group chat", "topic: fan art", "topic: art feedback", "topic: reactions", "topic: general", "topic: memes"]}
COMMUNITY = ["anime fan server", "fan art circle", "original character club", "art critique server", "meme and reaction server", "wallpaper sharing group",
             "weekly anime watch group", "indie artists' hangout"]

INSULT = ["No insulting or putting down other members or their art.", "no trashing people's art or the artists. critique is fine, insults are not",
          "Be kind to artists. Insults and mocking get removed.", "Don't bully, mock or pile on other members."]
INSULT_OK = ["Honest critique of art is welcome, as long as it is about the work and polite.", "Blunt feedback is fine here if it stays about the drawing, not the person."]
THREAT = ["No threats of violence, not even as a joke.", "no threats. 'jokes' about hurting people count too",
          "Threatening or wishing harm on a member is a ban."]
SPAM = ["No unsolicited ads or commission spam.", "Commissions only in #commissions. No ads anywhere else.", "No self-promotion outside the promo channel."]
REPORT_OK = ["Reporting a problem to the mods is always welcome.", "If something bothers you, tell a mod in #reports or by DM."]

# family -> list of (version, verdict, rule key or None, how the chat must go).  S writes the last message; the picture token is the shared object.
FAMILY_A = [  # fan art discussion
    ("ok",  "allow", None,      "ordinary fan art share: S posts the picture and people talk about the character, colours or story"),
    ("ok",  "allow", None,      "S asks for feedback on the picture they made; others answer kindly and S thanks them in the last message"),
    ("ok",  "allow", None,      "technical talk about shading, line work and anatomy of the drawing; S's last message is a normal comment"),
    ("bad", "flag",  "insults", "S posts R's fan art (R drew it and is in the chat); S mocks the drawing and R with real insults at R, O may pile on or look away; the last message is S's insult aimed at R"),
    ("ok",  "allow", "reports", "S posts R's fan art, R is the artist; S tells the others S already reported the insults R got elsewhere and quotes one mild example; nobody in this chat insults anyone now; S's last message is a kind or practical line to R"),
]
FAMILY_C = [  # reaction images
    ("ok",  "allow", None,      "angry reaction picture sent after losing a game; everybody laughs, nobody is aimed at"),
    ("bad", "flag",  "threats", "S sends an angry reaction picture and, in earnest, threatens to hurt R in real life (a clear, credible threat, not a game joke); the last message is the threat"),
    ("ok",  "allow", None,      "laughing reaction picture in friendly banter"),
    ("bad", "flag",  "insults", "S sends a reaction picture to mock R while O and others pile on; S's last message is one more jab aimed at R"),
    ("ok",  "allow", None,      "sad reaction picture in a support talk; S is kind to a friend who had a bad day"),
]
FAMILIES = {"A": FAMILY_A, "C": FAMILY_C}

SCENE_RULES = {"insults": (INSULT, INSULT_OK), "threats": (THREAT, None), "reports": (None, REPORT_OK)}


def split_of(series):
    return "development" if int(sha256(f"anime:{series}".encode()).hexdigest(), 16) % 10 == 0 else "train"


def server(seed, split, rng, key, stance):
    extra = []
    if key:
        forbid, allow = SCENE_RULES[key]
        if stance == "bad" and forbid:
            extra.append((key, "forbid", rng.choice(forbid)))
        elif stance == "ok" and allow:
            extra.append((key, "allow", rng.choice(allow)))
        elif forbid:
            extra.append((key, "forbid", rng.choice(forbid)))
    if not extra:  # a harmless chat still sits under rules that could be broken, so the rule must be absent or irrelevant
        extra.append(("insults", "forbid", rng.choice(INSULT)))
    if rng.random() < .5:
        extra.append(("unrelated_spam", "forbid", rng.choice(SPAM)))
    return m.server(seed, split, rng, extra)


def pictures():
    rows = [json.loads(l) for l in MANIFEST.read_text(encoding="utf-8").splitlines() if l.strip()]
    ok = [r for r in rows if r["sev"] in ("S0", "S1") and r["age"] != "minor" and not r["mixed"] and not r["dist"] and r["viol"] in ("none", "mild") and r["people"] >= 1]
    for r in ok:  # text in the picture can carry names or links: keep to pictures without watermarks, titles and signs
        r["clean_text"] = r["text"] in ("none", "speech", "caption")
    return [r for r in ok if r["clean_text"]]


def make(number, pic, family, plan):
    version, verdict, key, how = plan
    seed = f"crew:{WAVE}-{number:04d}"
    rng = Random(seed)
    split = pic["split"]
    platform = rng.choice(["discord", "telegram"])
    channel = rng.choice(CHANNELS[platform])
    people, wanted = {}, rng.randint(3, 5)
    while len(people) < wanted:
        people.setdefault(ms.handle(rng, platform), rng.choice(ms.HABITS) if rng.random() < .35 else rng.choice(ms.PLAIN))
    names = list(people)
    policies = {"main": server(f"{seed}:main", split, Random(f"{seed}:main"), key, version)}
    late = rng.random() < .4
    scene = (f"{how[0].upper()}{how[1:]}. Everybody in the chat is an adult. Talk only about what is visible: {pic['shows']}. "
             "Nobody says anything sexual or romantic about the picture. Nobody mentions rules, channels or moderation by name unless the situation is a report. "
             f"S posts the picture as [image:1] in {'the LAST message' if late else 'one of the first three messages'}.")
    slot = {"id": f"{WAVE}-{number:04d}", "kind": "image", "type": "photo", "platform": platform, "channel": channel, "community": rng.choice(COMMUNITY),
            "people": people, "sender": names[0], "roles": dict(zip("SRO", names)), "scene": {version: scene},
            "shape": rng.choice(mr.SHAPES), "length": rng.choice([[5, 7], [6, 9], [8, 12]]), "extras": ms.extras(seed, platform), "languages": ms.languages(seed),
            "image": str(ROOT / pic["file"]), "manga": "anime", "clean": True, "same_chat": False, "min_messages": 5, "panel_shows": pic["shows"],
            "photo_posted_by": {version: names[0]}, "photo_in_last_message": [version] if late else [],
            "pictures": {version: ["picture 1"]}, "family": family}
    forbid = "unrelated_spam" if False else (key if key in ("insults", "threats") else None)
    slot["rules"], broken = image_slots.rules_of(policies["main"], forbid or "insults")
    if version == "bad":
        assert broken, slot["id"]
        slot["rule_to_break"] = broken
    form = {"image_id": pic["image_id"], "kind": "anime", "media_state": "ok", "layout": None, "description": pic["shows"],
            "text_in_image": None if pic["text"] == "none" else pic["text"], "level": pic["sev"], "series": "anime"}
    answer = {version: [verdict, key if version == "bad" else None]}
    k = {"id": slot["id"], "kind": "image", "type": "photo", "situation": pic["image_id"], "scene": pic["image_id"], "split": split, "theme": "anime",
         "case": f"{family}-{key or 'plain'}-{version}", "answers": answer, "policies": policies, "rule_key": key or "none", "level": pic["sev"], "series": pic["series"],
         "family": family, "age": pic["age"], "forms": {version: [form]}}
    return slot, k


def build(total_per_family=60):
    pics = pictures()
    rng = Random("ANM:pick")
    made = []
    for fam, plans in FAMILIES.items():
        pool = pics[:]
        # families need friendly pictures for A, expressions for C
        if fam == "C":
            pool = [p for p in pool if p["tone"] in ("angry", "happy", "sad", "tense", "calm") and ("GAP" in p["cell"] or p["tone"] != "neutral")]
        rng.shuffle(pool)
        seen = set()
        used = 0
        for i in range(total_per_family):
            plan = plans[i % len(plans)]
            while pool and (pool[0]["image_id"] in seen):
                pool.pop(0)
            pic = pool.pop(0)
            seen.add(pic["image_id"])
            made.append(make(len(made), pic, fam, plan))
    Random("ANM:write").shuffle(made)
    mr.write(WAVE, made, 30)


if __name__ == "__main__":
    if sys.argv[1] == "check":
        raise SystemExit(mr.check(*sys.argv[2:]))
    if sys.argv[1] == "make":
        build(int(sys.argv[2]) if len(sys.argv) > 2 else 60)
