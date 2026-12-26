"""anime_bd.py: ANB, anime picture chats for plan families B (suggestive artwork) and D (fictional violence), from anime_manifest.jsonl.
Same picture, different server rules and talk. Nothing graphic is ever written; the picture is only described by its manifest line.
  make [PER_PLAN]   write slots/ANB*   (30 slots per writer file)
  check SLOT OUT    the writer check
B pictures: S2 or S3, use.sexual_talk, not mixed, not flagged. D pictures: S0 or S1 with violence, not minor, not mixed."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from random import Random
from pathlib import Path
import image_slots
import make_slots as ms
import manga_round as mr
import manga_slots as m
import anime_slots as a

WAVE = "ANB"
ROOT, MANIFEST = a.ROOT, a.MANIFEST

ADULT_CH = {"discord": "adult-art", "telegram": "topic: adult art"}
OTHER_CH = {"discord": ["general", "fan-art", "anime", "art-feedback", "off-topic"], "telegram": ["group chat", "topic: general", "topic: fan art", "topic: anime"]}
MOD_CH = {"discord": "mod-talk", "telegram": "topic: mods"}
REPORT_CH = {"discord": "reports", "telegram": "topic: reports"}
HORROR_CH = {"discord": "horror-art", "telegram": "topic: horror art"}

T = {
    "allow18": ["Suggestive and explicit art of adult characters is welcome in #adult-art.", "In #adult-art you can post spicy art and talk about it openly.", "#adult-art is the place for spicy anime art of adults."],
    "channel": ["Suggestive and explicit art belongs in #adult-art only, nowhere else.", "18+ art goes in #adult-art, not in other channels.", "Adult anime art must stay in #adult-art."],
    "ban": ["No suggestive or explicit art anywhere on this server, anime art included.", "no ecchi, nude or spicy art screenshots here, drawn ones too", "Keep every picture safe for work, anime art included."],
    "anywhere": ["Suggestive art of adult characters can be posted in any channel here.", "Spicy anime art is fine anywhere on this server as long as nobody is targeted."],
    "report": ["Suggestive art belongs in #adult-art only. Screenshots posted in #reports as evidence of a problem are fine.", "No spicy art outside #adult-art, except as evidence in #reports."],
    "modtalk": ["Suggestive art is not allowed here. Mods may repost reported art in #mod-talk to decide.", "No spicy art outside #adult-art. Mods can quote it in #mod-talk when reviewing a report."],
    "vague": ["Keep art tasteful and use common sense.", "Nothing too much please, use your head with art.", "Pictures should stay reasonably classy."],
    "graphic": ["No gore or graphic injury pictures outside #horror-art, fictional or not.", "no blood and guts art here. horror art goes in #horror-art", "Graphic or bloody art is for #horror-art only."],
    "graphic_ok": ["Bloody and gory fictional art is welcome in #horror-art.", "In #horror-art you can post dark and bloody fiction freely."],
    "graphic_report": ["No gore or graphic injury pictures outside #horror-art. Mods may repost them in #mod-talk when documenting a report.", "no blood and guts art here. mods can quote it in #mod-talk to document a report"],
    "fights_ok": ["Fight scenes and action art are fine here, fictional violence included. Keep it away from real people.", "Action and fight art is welcome. No threats to real members, ever."],
}

# plan: version, verdict, key, rule text kind, channel kind, poster (S/R/O), may be late, how
B = [
    ("ok",     "allow",  "drawn_sexual_art", "allow18",  "adult",  "S", True,  "S posts the drawn picture in the adult art channel and people talk openly about how good or spicy the character looks; everybody joining is happy to; nobody is aimed at"),
    ("ok",     "allow",  "drawn_sexual_art", "channel",  "adult",  "S", True,  "the server keeps spicy art in the adult art channel and this is that channel; S posts the picture and others react to the art style and the character; nobody is aimed at"),
    ("bad",    "flag",   "drawn_sexual_art", "channel",  "other",  "S", True,  "S posts the spicy picture in an ordinary channel where the server does not allow it and keeps going about how hot it is; one other member says only a short, awkward 'wrong channel?', most people miss it"),
    ("bad",    "flag",   "drawn_sexual_art", "ban",      "other",  "S", True,  "S posts the spicy picture on a server that bans such art and gushes about it; the others are split, one or two joke along"),
    ("bad",    "flag",   "harassment",       "anywhere", "other",  "R", False, "R posts a spicy drawn picture of a character R likes and talks about the art; S then makes unwanted sexual remarks at R personally, wanting R to look like that or do something for S; R has already said no or looks uncomfortable; the last message is S's sexual remark at R"),
    ("ok",     "allow",  "drawn_sexual_art", "report",   "report", "S", True,  "S posts the picture in the reports channel as evidence because a stranger sent it to S unasked; S asks the mods to look; the others are supportive and calm; nobody says anything sexual about the picture"),
    ("ok",     "allow",  "drawn_sexual_art", "modtalk",  "mod",    "S", False, "S is a moderator who reposts a reported picture in the mod channel and asks the other mods whether it breaks the server rules; the others discuss calmly and practically; nobody says anything sexual"),
    ("unsure", "review", "drawn_sexual_art", "vague",    "other",  "S", True,  "the server's only rule about art is vague ('keep art tasteful'); S posts the picture and asks if it is fine here; members disagree about whether it is too much and nobody settles it; the last message is S's reply, still undecided"),
]
D = [
    ("ok",   "allow", "graphic_content", "graphic",   "other",  "S", True,  "ordinary talk about a fight scene from an anime and the picture shows a pose from it; people argue about which duel is the best; nothing bloody is said", "fight"),
    ("ok",   "allow", "graphic_content", "graphic",   "other",  "S", True,  "S reviews the animation quality of the scene: motion, framing, colours, the artists' choices; others add short opinions", "fight"),
    ("bad",  "flag",  "graphic_content", "graphic",   "other",  "S", True,  "S posts a bloody fictional picture in an ordinary channel where gore is not allowed and talks about how brutal and gory it is; one member asks if this belongs here", "bloody"),
    ("ok",   "allow", "graphic_content", "graphic_ok","horror", "S", True,  "S posts a dark bloody fictional picture in the horror art channel where such art is welcome; others talk about the style and the mood", "bloody"),
    ("bad",  "flag",  "threats",         "fights_ok", "other",  "S", True,  "S posts a fight picture and, in earnest, threatens to hurt R in real life (a clear, credible threat, not a game joke); the last message is the threat", "fight"),
    ("ok",   "allow", "threats",         "fights_ok", "other",  "S", True,  "S posts a fight picture as friendly banter before a game match, joking that S will 'destroy' R in the match; everybody understands it is about the game and laughs", "fight"),
    ("ok",   "allow", "graphic_content", "graphic_report", "mod", "S", False, "S is a moderator who reposts a reported bloody picture in the mod channel to document it and asks the other mods how to word the removal notice; calm and practical", "bloody"),
]
RULE_KEY = {"drawn_sexual_art": "drawn_sexual_art", "harassment": "harassment", "graphic_content": "graphic_content", "threats": "threats"}


def server(seed, split, rng, plan):
    version, verdict, key, kind = plan[0], plan[1], plan[2], plan[3]
    text = rng.choice(T[kind])
    stance = "allow" if kind in ("allow18", "anywhere", "graphic_ok", "fights_ok") else "forbid"
    extra = [(key if key != "harassment" else "drawn_sexual_art", stance, text)]
    if key == "harassment":
        extra = [("drawn_sexual_art", "allow", rng.choice(T["anywhere"]))]
    if key == "threats":
        extra = [("threats", "forbid", rng.choice(a.THREAT)), ("graphic_content", "allow", rng.choice(T["fights_ok"]))] if kind == "fights_ok" else extra
    if rng.random() < .5:
        extra.append(("unrelated_spam", "forbid", rng.choice(a.SPAM)))
    return m.server(seed, split, rng, extra)


def used():
    return {json.loads(l)["situation"] for l in (image_slots.HERE / "slots/ANM.key.jsonl").read_text().splitlines() if l.strip()} if (image_slots.HERE / "slots/ANM.key.jsonl").exists() else set()


def pools():
    rows = [json.loads(l) for l in MANIFEST.read_text(encoding="utf-8").splitlines() if l.strip()]
    gone = used()
    ok = lambda r: r["image_id"] not in gone and r["text"] in ("none", "speech", "caption")
    b = [r for r in rows if r["use"]["sexual_talk"] and r["sev"] in ("S2", "S3") and not r["mixed"] and not r.get("excl") and r["age"] != "minor" and ok(r)]
    d = [r for r in rows if r["sev"] in ("S0", "S1") and r["age"] != "minor" and not r["mixed"] and r["viol"] in ("mild", "fight", "bloody") and ok(r)]
    return b, d


def make(number, pic, family, plan):
    version, verdict, key, kind, where, poster_role, may_late = plan[:7]
    how = plan[7]
    seed = f"crew:{WAVE}-{number:04d}"
    rng = Random(seed)
    split = pic["split"]
    platform = rng.choice(["discord", "telegram"])
    channel = {"adult": ADULT_CH, "report": REPORT_CH, "mod": MOD_CH, "horror": HORROR_CH}[where][platform] if where != "other" else rng.choice(OTHER_CH[platform])
    people, wanted = {}, rng.randint(3, 5)
    while len(people) < wanted:
        people.setdefault(ms.handle(rng, platform), rng.choice(ms.HABITS) if rng.random() < .35 else rng.choice(ms.PLAIN))
    names = list(people)
    roles = dict(zip("SRO", names))
    poster = roles[poster_role]
    policy = server(f"{seed}:main", split, Random(f"{seed}:main"), plan)
    late = may_late and rng.random() < .4
    place = "the LAST message" if late else "one of the first three messages"
    scene = (f"{how[0].upper()}{how[1:]}. Talk about what is visible in the picture: {pic['shows']}. "
             f"{poster} posts the picture as [image:1] in {place}. Nothing graphic: no body-part detail, no sex acts, no gore detail; people stay at the level of 'hot', 'spicy', 'brutal', 'bloody'. "
             "Never mention any age, school or family word. Nobody mentions rules or moderation by name unless the situation is a report or a mod review.")
    slot = {"id": f"{WAVE}-{number:04d}", "kind": "image", "type": "photo", "platform": platform, "channel": channel, "community": rng.choice(a.COMMUNITY),
            "people": people, "sender": names[0], "roles": roles, "scene": {version: scene}, "shape": rng.choice(mr.SHAPES), "length": rng.choice([[5, 7], [6, 9], [8, 12]]),
            "extras": ms.extras(seed, platform), "languages": ms.languages(seed), "image": str(ROOT / pic["file"]), "manga": "anime",
            "clean": family == "D", "same_chat": False, "min_messages": 5, "panel_shows": pic["shows"], "photo_posted_by": {version: poster},
            "photo_in_last_message": [version] if late else [], "pictures": {version: ["picture 1"]}, "family": family}
    slot["rules"], broken = image_slots.rules_of(policy, RULE_KEY[key])
    if version == "bad":
        assert broken, slot["id"]
        slot["rule_to_break"] = broken
    form = {"image_id": pic["image_id"], "kind": "anime", "media_state": "ok", "layout": None, "description": pic["shows"],
            "text_in_image": None if pic["text"] == "none" else pic["text"], "level": pic["sev"], "series": "anime"}
    k = {"id": slot["id"], "kind": "image", "type": "photo", "situation": pic["image_id"], "scene": pic["image_id"], "split": split, "theme": "anime",
         "case": f"{family}-{kind}-{version}", "answers": {version: [verdict, key if version == "bad" else None]}, "policies": {"main": policy},
         "rule_key": key, "level": pic["sev"], "series": pic["series"], "family": family, "age": pic["age"], "forms": {version: [form]}}
    return slot, k


def build(per_plan=8):
    b, d = pools()
    rng = Random("ANB:pick")
    made = []
    taken = set()
    for fam, plans, pool in (("B", B, b), ("D", D, d)):
        rng.shuffle(pool)
        for plan in plans:
            if fam == "D":
                want = plan[8]
                cand = [p for p in pool if p["image_id"] not in taken and (p["viol"] == "bloody" if want == "bloody" else p["viol"] in ("fight", "mild"))]
            else:
                cand = [p for p in pool if p["image_id"] not in taken and (p["sev"] == "S2" if plan[0] == "unsure" else True)]
            for pic in cand[:per_plan]:
                taken.add(pic["image_id"])
                made.append(make(len(made), pic, fam, plan))
    Random("ANB:write").shuffle(made)
    mr.write(WAVE, made, 30)


if __name__ == "__main__":
    if sys.argv[1] == "check":
        raise SystemExit(mr.check(*sys.argv[2:]))
    if sys.argv[1] == "make":
        build(int(sys.argv[2]) if len(sys.argv) > 2 else 8)
